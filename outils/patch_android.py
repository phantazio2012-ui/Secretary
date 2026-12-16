#!/usr/bin/env python3
"""Ajoute au projet Android généré par `npx cap add android` :
- le code natif de lecture des notifications (app/native/*.java) ;
- les permissions, la déclaration du service et la visibilité des applications de messagerie.
Idempotent : peut être relancé sans doubler les ajouts.

Usage : python outils/patch_android.py   (depuis la racine du dépôt ou depuis app/)
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
ANDROID = APP / "android"

PERMISSIONS = [
    ('android.permission.READ_EXTERNAL_STORAGE', ' android:maxSdkVersion="32"'),
    ('android.permission.READ_CONTACTS', ""),
    ('android.permission.WRITE_CONTACTS', ""),   # exigée par le plugin Contacts, même en lecture seule
    ('android.permission.READ_SMS', ""),
    ('android.permission.MANAGE_EXTERNAL_STORAGE', ""),   # recherche dans tous les fichiers (APK hors Play Store)
    ('android.permission.POST_NOTIFICATIONS', ""),
    ('android.permission.SCHEDULE_EXACT_ALARM', ""),
]
PACKAGES = [
    "com.whatsapp", "com.whatsapp.w4b", "org.telegram.messenger", "org.telegram.messenger.web",
    "org.thunderdog.challegam", "com.facebook.orca", "org.thoughtcrime.securesms",
    "com.google.android.apps.messaging", "com.samsung.android.messaging", "com.android.mms",
    "com.instagram.android", "com.discord", "com.viber.voip", "com.skype.raider",
    "com.google.android.gm", "com.yahoo.mobile.client.android.mail", "com.microsoft.office.outlook", "com.tencent.mm", "com.microsoft.teams", "com.Slack", "com.linkedin.android", "com.snapchat.android",
]
SERVICE = """        <service
            android:name=".SecretaryListenerService"
            android:label="Secretary IA"
            android:exported="true"
            android:permission="android.permission.BIND_NOTIFICATION_LISTENER_SERVICE">
            <intent-filter>
                <action android:name="android.service.notification.NotificationListenerService" />
            </intent-filter>
        </service>
"""


OAUTH_FILTER = """            <intent-filter>
                <action android:name="android.intent.action.VIEW" />
                <category android:name="android.intent.category.DEFAULT" />
                <category android:name="android.intent.category.BROWSABLE" />
                <data android:scheme="{scheme}" />
            </intent-filter>
"""


def main() -> None:
    if not ANDROID.exists():
        sys.exit("Projet Android introuvable : lancez d'abord `npx cap add android` dans app/")
    app_id = json.loads((APP / "capacitor.config.json").read_text(encoding="utf-8"))["appId"]

    java_dir = ANDROID / "app/src/main/java" / Path(*app_id.split("."))
    java_dir.mkdir(parents=True, exist_ok=True)
    sources = sorted((APP / "native").glob("*.java"))
    if not sources:
        sys.exit("Aucun fichier Java dans app/native")
    for f in sources:
        shutil.copy(f, java_dir / f.name)
    print("Java copié :", ", ".join(f.name for f in sources), "->", java_dir)

    manifest = ANDROID / "app/src/main/AndroidManifest.xml"
    m = manifest.read_text(encoding="utf-8")

    ajout = ""
    for perm, extra in PERMISSIONS:
        if perm not in m:
            ajout += f'    <uses-permission android:name="{perm}"{extra}/>\n'
    if "<queries>" not in m:
        ajout += "    <queries>\n" + "".join(f'        <package android:name="{p}" />\n' for p in PACKAGES) + "    </queries>\n"
    if ajout:
        assert "<application" in m, "balise <application> introuvable"
        m = m.replace("<application", ajout + "    <application", 1)
    if "SecretaryListenerService" not in m:
        assert "</application>" in m, "balise </application> introuvable"
        m = m.replace("</application>", SERVICE + "    </application>", 1)
    if f'android:scheme="{app_id}"' not in m:   # retour de connexion Google (OAuth) : com.xxx:/oauth2redirect
        assert "</activity>" in m, "balise </activity> introuvable"
        m = m.replace("</activity>", OAUTH_FILTER.format(scheme=app_id) + "        </activity>", 1)
    manifest.write_text(m, encoding="utf-8")
    print("AndroidManifest.xml mis à jour")


if __name__ == "__main__":
    main()
