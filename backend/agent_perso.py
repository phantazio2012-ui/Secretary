#!/usr/bin/env python3
"""Agent IA personnel : Gmail + WhatsApp -> Gemini -> Firebase Realtime Database.

Lancement :  python agent_perso.py
- Thread 1 : surveillance périodique de Gmail (non lus), brouillons de réponse.
- Thread 2 : webhook Flask POST /webhook/whatsapp (Evolution API ou JSON équivalent).
Chaque message analysé est : journalisé (dernier_point.json), poussé vers
Firebase (/agent_point) et, si HAUTE, notifié sur Telegram.
"""
from __future__ import annotations

import base64
import csv
import hmac
import json
import logging
import os
import re
import threading
import time
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import parseaddr
from pathlib import Path
from typing import Literal, Optional

import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, request
from pydantic import BaseModel, Field

load_dotenv()

# ----------------------------------------------------------------- Configuration
BASE = Path(__file__).resolve().parent
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
FIREBASE_DB_URL = os.getenv("FIREBASE_DB_URL", "").rstrip("/")
FIREBASE_SA = os.getenv("FIREBASE_SERVICE_ACCOUNT", "service-account.json")
GMAIL_CREDENTIALS = os.getenv("GMAIL_CREDENTIALS", "credentials.json")
COMPTES_FILE = BASE / os.getenv("COMPTES_FILE", "comptes.json")
GMAIL_POLL = int(os.getenv("GMAIL_POLL_SECONDS", "120"))
GMAIL_MAX = int(os.getenv("GMAIL_MAX_PER_CYCLE", "10"))
WEBHOOK_PORT = int(os.getenv("WEBHOOK_PORT", "5000"))
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
IGNORE_GROUPS = os.getenv("IGNORE_GROUPS", "true").lower() == "true"
TG_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TG_CHAT = os.getenv("TELEGRAM_CHAT_ID", "")
CONTACTS_FILE = BASE / os.getenv("CONTACTS_FILE", "contacts.csv")
JOURNAL_FILE = BASE / "dernier_point.json"
PROCESSED_FILE = BASE / "mails_traites.json"
JOURNAL_MAX = 200

GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
]

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("agent")
_lock = threading.Lock()

# ----------------------------------------------------------------- Schéma IA
Categorie = Literal["Emploi", "Réponse à demande", "Particulier", "Abonnement", "Autre"]
Priorite = Literal["HAUTE", "MOYENNE", "BASSE"]


class AnalyseMessage(BaseModel):
    categorie: Categorie
    priorite: Priorite
    resume: str = Field(description="Résumé en 1 à 2 phrases, en français")
    expediteur_deduit: str = Field(
        default="", description="Identité ou rôle probable de l'expéditeur s'il est inconnu"
    )
    necessite_reponse: bool
    reponse_suggeree: str = Field(
        default="", description="Brouillon de réponse courte et polie, vide si inutile"
    )
    rappel_type: Literal["appel", "message", "rendez-vous", "autre", "aucun"] = Field(
        default="aucun", description="Type de rappel utile à programmer, 'aucun' sinon"
    )
    rappel_date: str = Field(
        default="",
        description="Date/heure ISO 8601 (YYYY-MM-DDTHH:MM) du rappel ou du rendez-vous "
                    "mentionné ou raisonnable ; vide si aucune",
    )


SYSTEM_PROMPT = (
    "Tu es l'assistant personnel de Cyrille, basé à Abidjan (Côte d'Ivoire). "
    "Il dirige des activités dans l'informatique et les enquêtes de terrain. "
    "Analyse le message reçu : classe-le (Emploi, Réponse à demande, Particulier, "
    "Abonnement, Autre), donne une priorité (HAUTE si urgent, personnel important, "
    "opportunité ou client ; BASSE pour newsletters/promotions), résume en français, "
    "et propose une réponse courte et professionnelle si une réponse est utile. "
    "Si l'expéditeur est inconnu, déduis son rôle probable. "
    "Si le message demande un appel, une réponse différée ou fixe un rendez-vous, "
    "renseigne rappel_type et rappel_date (calculée à partir de la date actuelle fournie, "
    "heure d'Abidjan) ; sinon rappel_type='aucun' et rappel_date vide."
)

_genai_client = None


def analyser(canal: str, expediteur: str, infos_contact: str, sujet: str, contenu: str) -> AnalyseMessage:
    """Appelle Gemini avec une sortie contrainte par le schéma AnalyseMessage."""
    global _genai_client
    from google import genai
    from google.genai import types

    if _genai_client is None:
        _genai_client = genai.Client(api_key=GEMINI_API_KEY)
    prompt = (
        f"Date et heure actuelles (Abidjan) : {datetime.now(timezone.utc):%Y-%m-%d %H:%M}\n"
        f"Canal : {canal}\nExpéditeur : {expediteur}\n"
        f"Contact connu : {infos_contact or 'inconnu'}\nObjet : {sujet or '-'}\n"
        f"Contenu :\n{contenu[:4000]}"
    )
    try:
        resp = _genai_client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_schema=AnalyseMessage,
                temperature=0.3,
            ),
        )
        if resp.parsed is not None:
            return resp.parsed
        return AnalyseMessage.model_validate_json(resp.text)
    except Exception as exc:  # réseau, quota, JSON invalide…
        log.error("Analyse Gemini échouée : %s", exc)
        return AnalyseMessage(
            categorie="Autre", priorite="MOYENNE",
            resume="Analyse IA indisponible : " + contenu[:140].replace("\n", " "),
            necessite_reponse=False,
        )


# ----------------------------------------------------------------- Contacts
def charger_contacts() -> list[dict]:
    if not CONTACTS_FILE.exists():
        log.warning("contacts.csv introuvable (%s)", CONTACTS_FILE)
        return []
    with CONTACTS_FILE.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _chiffres(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def chercher_contact(telephone: str = "", email: str = "") -> Optional[dict]:
    tel, mail = _chiffres(telephone), (email or "").strip().lower()
    for c in charger_contacts():
        ct = _chiffres(c.get("telephone", ""))
        if tel and ct and (tel.endswith(ct[-8:]) and len(ct) >= 8):
            return c
        if mail and mail == (c.get("email") or "").strip().lower():
            return c
    return None


def decrire_contact(c: Optional[dict]) -> str:
    return f"{c.get('nom', '')} (profil {c.get('profil', '')})" if c else ""


# ----------------------------------------------------------------- Firebase / journal / alertes
_fb_creds = None


def _firebase_token() -> Optional[str]:
    """Jeton OAuth du compte de service pour écrire dans la base (règles côté serveur)."""
    global _fb_creds
    try:
        from google.auth.transport.requests import Request
        from google.oauth2 import service_account

        if _fb_creds is None:
            _fb_creds = service_account.Credentials.from_service_account_file(
                str(BASE / FIREBASE_SA),
                scopes=[
                    "https://www.googleapis.com/auth/firebase.database",
                    "https://www.googleapis.com/auth/userinfo.email",
                ],
            )
        if not _fb_creds.valid:
            _fb_creds.refresh(Request())
        return _fb_creds.token
    except Exception as exc:
        log.error("Jeton Firebase indisponible : %s", exc)
        return None


def pousser_firebase(entree: dict) -> bool:
    if not FIREBASE_DB_URL:
        log.warning("FIREBASE_DB_URL non défini : push ignoré")
        return False
    token = _firebase_token()
    if not token:
        return False
    try:
        r = requests.post(
            f"{FIREBASE_DB_URL}/agent_point.json",
            params={"access_token": token}, json=entree, timeout=15,
        )
        r.raise_for_status()
        return True
    except requests.RequestException as exc:
        log.error("Push Firebase échoué : %s", exc)
        return False


def journaliser(entree: dict) -> None:
    with _lock:
        try:
            data = json.loads(JOURNAL_FILE.read_text(encoding="utf-8")) if JOURNAL_FILE.exists() else []
        except json.JSONDecodeError:
            data = []
        data.append(entree)
        JOURNAL_FILE.write_text(
            json.dumps(data[-JOURNAL_MAX:], ensure_ascii=False, indent=2), encoding="utf-8"
        )


def alerter(entree: dict) -> None:
    texte = (
        f"🔴 PRIORITÉ HAUTE ({entree['canal']})\n{entree['expediteur']}\n"
        f"{entree['resume']}"
    )
    log.info(texte.replace("\n", " | "))
    if TG_TOKEN and TG_CHAT:
        try:
            requests.post(
                f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                json={"chat_id": TG_CHAT, "text": texte}, timeout=10,
            )
        except requests.RequestException as exc:
            log.error("Telegram échoué : %s", exc)


def traiter(canal: str, expediteur: str, contact_info: str, sujet: str, contenu: str,
            extra: Optional[dict] = None) -> dict:
    a = analyser(canal, expediteur, contact_info, sujet, contenu)
    entree = {
        "canal": canal,
        "expediteur": expediteur,
        "identite": contact_info or a.expediteur_deduit,
        "sujet": sujet,
        "categorie": a.categorie,
        "priorite": a.priorite,
        "resume": a.resume,
        "necessite_reponse": a.necessite_reponse,
        "reponse_suggeree": a.reponse_suggeree,
        "rappel_type": a.rappel_type,
        "rappel_date": a.rappel_date,
        "horodatage": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **(extra or {}),
    }
    journaliser(entree)
    pousser_firebase(entree)
    if a.priorite == "HAUTE":
        alerter(entree)
    return entree


# ----------------------------------------------------------------- Comptes e-mail (Gmail + IMAP)
def charger_comptes() -> list[dict]:
    """Lit comptes.json ; sans fichier, un seul compte Gmail 'principal'."""
    if COMPTES_FILE.exists():
        try:
            comptes = json.loads(COMPTES_FILE.read_text(encoding="utf-8"))
            return [c for c in comptes if c.get("nom")]
        except json.JSONDecodeError as exc:
            log.error("comptes.json invalide : %s", exc)
            return []
    return [{"nom": "principal", "type": "gmail"}]


def gmail_service(compte: str):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    creds = None
    token_path = BASE / f"token_{compte}.json"
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), GMAIL_SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(BASE / GMAIL_CREDENTIALS), GMAIL_SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.write_text(creds.to_json())
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _charger_traites() -> set[str]:
    try:
        return set(json.loads(PROCESSED_FILE.read_text()))
    except (OSError, json.JSONDecodeError):
        return set()


_traites: set[str] = _charger_traites()


def deja_traite(cle: str) -> bool:
    with _lock:
        return cle in _traites


def marquer_traite(cle: str) -> None:
    with _lock:
        _traites.add(cle)
        PROCESSED_FILE.write_text(json.dumps(sorted(_traites)[-5000:]))


def _texte_html(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def _corps_texte(payload: dict) -> str:
    """Extrait le texte brut (ou HTML nettoyé) d'un message Gmail."""
    def decode(data: str) -> str:
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")

    texte, html = "", ""
    stack = [payload]
    while stack:
        p = stack.pop()
        stack.extend(p.get("parts", []) or [])
        data = (p.get("body") or {}).get("data")
        if not data:
            continue
        if p.get("mimeType") == "text/plain":
            texte += decode(data)
        elif p.get("mimeType") == "text/html":
            html += decode(data)
    return texte if texte.strip() else _texte_html(html)


def creer_brouillon(svc, thread_id: str, destinataire: str, sujet: str, corps: str) -> None:
    m = EmailMessage()
    m["To"] = destinataire
    m["Subject"] = sujet if sujet.lower().startswith("re:") else f"Re: {sujet}"
    m.set_content(corps)
    raw = base64.urlsafe_b64encode(m.as_bytes()).decode()
    svc.users().drafts().create(
        userId="me", body={"message": {"raw": raw, "threadId": thread_id}}
    ).execute()


def cycle_gmail(svc, compte: str) -> int:
    res = svc.users().messages().list(
        userId="me", q="is:unread in:inbox", maxResults=GMAIL_MAX
    ).execute()
    n = 0
    for ref in res.get("messages", []):
        cle = f"{compte}:{ref['id']}"
        if deja_traite(cle):
            continue
        try:
            msg = svc.users().messages().get(userId="me", id=ref["id"], format="full").execute()
            h = {x["name"].lower(): x["value"] for x in msg["payload"].get("headers", [])}
            nom, adresse = parseaddr(h.get("from", ""))
            sujet = h.get("subject", "(sans objet)")
            contenu = _corps_texte(msg["payload"]) or msg.get("snippet", "")
            contact = chercher_contact(email=adresse)
            entree = traiter(
                "Gmail", f"{nom or adresse} <{adresse}>", decrire_contact(contact), sujet, contenu,
                {"message_id": ref["id"], "compte": compte, "email": adresse},
            )
            if entree["priorite"] == "HAUTE" and entree["necessite_reponse"] \
                    and entree["reponse_suggeree"]:
                creer_brouillon(svc, msg["threadId"], adresse, sujet, entree["reponse_suggeree"])
            marquer_traite(cle)
            n += 1
        except Exception as exc:
            log.error("[%s] mail %s ignoré : %s", compte, ref.get("id"), exc)
    return n


def cycle_imap(cfg: dict) -> int:
    """Boîte IMAP (Outlook, Yahoo, domaine pro…) : lecture seule, pas de brouillon."""
    import email
    import imaplib
    from email import policy

    compte = cfg["nom"]
    mdp = os.getenv(cfg.get("mot_de_passe_env", ""), "")
    n = 0
    with imaplib.IMAP4_SSL(cfg["hote"], int(cfg.get("port", 993))) as imap:
        imap.login(cfg["utilisateur"], mdp)
        imap.select("INBOX", readonly=True)
        _, data = imap.uid("search", None, "UNSEEN")
        for uid in data[0].split()[-GMAIL_MAX:]:
            cle = f"{compte}:{uid.decode()}"
            if deja_traite(cle):
                continue
            try:
                _, parts = imap.uid("fetch", uid, "(BODY.PEEK[])")
                msg = email.message_from_bytes(parts[0][1], policy=policy.default)
                nom, adresse = parseaddr(str(msg.get("From", "")))
                sujet = str(msg.get("Subject", "(sans objet)"))
                corps = msg.get_body(preferencelist=("plain", "html"))
                contenu = corps.get_content() if corps else ""
                if corps is not None and corps.get_content_type() == "text/html":
                    contenu = _texte_html(contenu)
                contact = chercher_contact(email=adresse)
                traiter(
                    "Email", f"{nom or adresse} <{adresse}>", decrire_contact(contact), sujet, contenu,
                    {"message_id": cle, "compte": compte, "email": adresse},
                )
                marquer_traite(cle)
                n += 1
            except Exception as exc:
                log.error("[%s] mail %s ignoré : %s", compte, uid, exc)
    return n


def boucle_compte(cfg: dict) -> None:
    """Un thread par compte : une erreur sur l'un n'arrête pas les autres."""
    compte, svc = cfg["nom"], None
    if cfg.get("type", "gmail") == "gmail":
        try:
            svc = gmail_service(compte)
        except Exception as exc:
            log.error("[%s] Gmail désactivé (autorisation manquante ? "
                      "lancez : python agent_perso.py --ajouter-compte %s) : %s", compte, compte, exc)
            return
    while True:
        try:
            n = cycle_gmail(svc, compte) if svc else cycle_imap(cfg)
            if n:
                log.info("[%s] %d nouveau(x) message(s)", compte, n)
        except Exception as exc:
            log.error("[%s] cycle en erreur : %s", compte, exc)
        time.sleep(GMAIL_POLL)


# ----------------------------------------------------------------- WhatsApp (webhook)
app = Flask(__name__)


def extraire_whatsapp(payload: dict) -> Optional[dict]:
    """Accepte le format Evolution API ou un JSON simple {from, text, fromMe, isGroup, name}."""
    d = payload.get("data", payload)
    if isinstance(d, list):
        d = d[0] if d else {}
    key = d.get("key", {})
    jid = key.get("remoteJid") or d.get("from") or ""
    msg = d.get("message") or {}
    texte = (
        msg.get("conversation")
        or (msg.get("extendedTextMessage") or {}).get("text")
        or (msg.get("imageMessage") or {}).get("caption")
        or d.get("text")
        or d.get("body")
        or ""
    )
    return {
        "jid": jid,
        "numero": jid.split("@")[0],
        "groupe": jid.endswith("@g.us") or bool(d.get("isGroup")),
        "from_me": bool(key.get("fromMe") or d.get("fromMe")),
        "nom": d.get("pushName") or d.get("name") or "",
        "texte": texte.strip(),
    }


@app.post("/webhook/whatsapp")
def webhook_whatsapp():
    if WEBHOOK_SECRET:
        recu = request.headers.get("X-Webhook-Secret") or request.args.get("secret", "")
        if not hmac.compare_digest(recu, WEBHOOK_SECRET):
            return jsonify(error="non autorisé"), 401
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="JSON invalide"), 400
    m = extraire_whatsapp(payload)
    if not m or not m["texte"]:
        return jsonify(status="ignoré", raison="pas de texte"), 200
    if m["from_me"]:
        return jsonify(status="ignoré", raison="message sortant"), 200
    if m["groupe"] and IGNORE_GROUPS:
        return jsonify(status="ignoré", raison="groupe"), 200
    contact = chercher_contact(telephone=m["numero"])
    expediteur = f"{m['nom'] or m['numero']} (+{m['numero']})"
    entree = traiter("WhatsApp", expediteur, decrire_contact(contact), "", m["texte"],
                     {"numero": m["numero"]})
    return jsonify(status="ok", priorite=entree["priorite"]), 200


@app.get("/sante")
def sante():
    return jsonify(status="ok")


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser(description="Agent IA personnel")
    ap.add_argument("--ajouter-compte", metavar="NOM",
                    help="autoriser un compte Gmail déclaré dans comptes.json (ouvre le navigateur)")
    args = ap.parse_args()
    if args.ajouter_compte:
        gmail_service(args.ajouter_compte)
        print(f"Compte Gmail '{args.ajouter_compte}' autorisé (token_{args.ajouter_compte}.json).")
        return
    if not GEMINI_API_KEY:
        log.warning("GEMINI_API_KEY absent : l'analyse IA utilisera le mode dégradé")
    for compte in charger_comptes():
        threading.Thread(target=boucle_compte, args=(compte,), daemon=True).start()
    log.info("Webhook WhatsApp sur le port %d (/webhook/whatsapp)", WEBHOOK_PORT)
    app.run(host="0.0.0.0", port=WEBHOOK_PORT)


if __name__ == "__main__":
    main()
