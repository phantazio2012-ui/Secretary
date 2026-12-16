# Secretary IA — secrétaire personnelle intelligente (Gmail + WhatsApp → Gemini → Firebase → App Android)

```
branding/  logo.svg, logo-512.png (logo Secretary IA)
outils/    generer_qr.py (QR de téléchargement), generer_icones.py (icônes Android)
backend/   agent_perso.py, contacts.csv, requirements.txt, .env.example
firebase/  database.rules.json
app/       projet Capacitor (www/index.html, thème anthracite et cuivre)
```

## 1. Firebase (une fois)
1. Créez un projet Firebase, activez **Realtime Database**.
2. **Authentication** → activez *E-mail/mot de passe* → créez votre utilisateur → copiez son **UID**.
3. Collez l'UID dans `firebase/database.rules.json` puis publiez ces règles (onglet Règles).
   Seul votre compte lit `/agent_point` ; seul le backend (compte de service) écrit.
4. Paramètres du projet → Comptes de service → générez une clé JSON → `backend/service-account.json`.
5. Notez la **clé API web** et l'**URL de la base** : à mettre dans `app/www/index.html` (bloc `CONFIG`) et dans `backend/.env`.

## 2. Backend
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # puis remplissez-le
python agent_perso.py
```
- **Plusieurs adresses e-mail** : copiez `comptes.example.json` en `comptes.json` et listez vos comptes.
  - Gmail / Google Workspace : `{"nom":"travail","type":"gmail"}`, puis autorisez chaque compte une fois avec `python agent_perso.py --ajouter-compte travail` (un `token_travail.json` est créé).
  - Outlook, Yahoo, mail professionnel : `"type":"imap"` avec `hote`, `utilisateur` et `mot_de_passe_env` (nom de la variable de `.env` qui contient le **mot de passe d'application**). Lecture seule, sans brouillon automatique.
- **Gmail** : Google Cloud Console → activez l'API Gmail → identifiants OAuth « Application de bureau » → `credentials.json`. Au premier lancement, un navigateur s'ouvre pour autoriser `gmail.readonly` + `gmail.compose`. Lancez-le une première fois sur un PC avant de le déployer sur un VPS (copiez ensuite `token.json`).
- **WhatsApp** : dans Evolution API, webhook = `https://VOTRE-SERVEUR/webhook/whatsapp?secret=VOTRE_WEBHOOK_SECRET` (événement `MESSAGES_UPSERT`). Test local :
  ```bash
  curl -X POST "http://localhost:5000/webhook/whatsapp?secret=changez-moi" \
    -H "Content-Type: application/json" \
    -d '{"data":{"key":{"remoteJid":"2250700000000@s.whatsapp.net","fromMe":false},"pushName":"Test","message":{"conversation":"Bonjour, pouvez-vous me rappeler pour le devis ?"}}}'
  ```
- Un brouillon Gmail n'est créé que pour les mails de priorité HAUTE qui demandent une réponse.

## 3. Application Android (.apk)
Prérequis : Node 18+, JDK 17, Android Studio (SDK).
```bash
cd app
npm install
npx cap add android
npx cap sync android
cd android && ./gradlew assembleDebug
# APK : android/app/build/outputs/apk/debug/app-debug.apk
```
Dans `android/app/src/main/AndroidManifest.xml`, ajoutez avant `<application>` :
```xml
<uses-permission android:name="android.permission.READ_EXTERNAL_STORAGE" android:maxSdkVersion="32"/>
<uses-permission android:name="android.permission.WRITE_EXTERNAL_STORAGE" android:maxSdkVersion="32"/>
<uses-permission android:name="android.permission.READ_CONTACTS"/>
<uses-permission android:name="android.permission.POST_NOTIFICATIONS"/>
<uses-permission android:name="android.permission.SCHEDULE_EXACT_ALARM"/>
```

## 4. Utilisation de l'app
- **Recherche** : un mot-clé, puis choisissez les sources (messages synchronisés, contacts du téléphone, fichiers). Depuis un contact : 📞, 💬 WhatsApp ou ⏰ Rappel.
- **Rappels** : appel, message, rendez-vous ou autre, avec notification Android à l'heure choisie et boutons Appeler / WhatsApp / SMS. Sur chaque message, ⏰ Rappel préremplit le formulaire ; l'IA propose un type et une date quand le message en contient (« rappelez-moi demain à 10h »). Les rappels sont aussi sauvegardés dans Firebase (`/rappels/<uid>`) et retrouvés après réinstallation.

## Limites
- La recherche locale couvre les dossiers accessibles à l'app (Documents, stockage de l'app, données, cache). Android interdit l'accès aux données privées de WhatsApp/Gmail.
- La recherche de messages porte sur les 150 derniers messages chargés. Sur Android 12+, l'utilisateur doit autoriser « Alarmes et rappels » pour que les notifications partent à l'heure exacte.
- Premier appel Gemini : vérifiez le quota de votre clé. En cas d'échec, le message est quand même enregistré (résumé dégradé, priorité MOYENNE).
- `GEMINI_API_KEY`, `service-account.json`, `credentials.json`, `token.json` et `.env` ne doivent jamais être publiés.

## 5. Développement avec GitHub
1. Créez un dépôt **privé** sur GitHub et poussez ce dossier (`git init`, `git add .`, `git commit`, `git push`). Le `.gitignore` exclut les clés et jetons.
2. Dépôt → Settings → Secrets and variables → Actions : créez `FIREBASE_API_KEY` et `FIREBASE_DB_URL`.
3. Chaque push sur `main` qui touche `app/` lance le workflow **Build APK Android** (ou lancez-le à la main depuis l'onglet Actions).
4. Téléchargez `app-debug.apk` dans les artefacts du run, copiez-le sur le téléphone et installez-le (sources inconnues autorisées).
5. Cycle de travail : modifier `app/www/index.html` → commit → push → nouvel APK. Pour le backend, testez en local puis déployez sur un VPS (`git pull` + service systemd).

## 6. Code QR de téléchargement et mises à jour automatiques
**Une seule fois — créer la clé de signature** (indispensable : Android refuse une mise à jour signée avec une autre clé) :
```bash
keytool -genkeypair -v -keystore secretary-ia.jks -alias secretaryia -keyalg RSA -keysize 2048 -validity 10000
base64 -w0 secretary-ia.jks     # (macOS : base64 -i secretary-ia.jks)
```
Gardez `secretary-ia.jks` en lieu sûr (hors du dépôt) : si vous le perdez, plus aucune mise à jour possible. Ajoutez 4 secrets GitHub en plus des deux premiers :
`KEYSTORE_BASE64` (sortie de base64), `KEYSTORE_PASSWORD`, `KEY_ALIAS` (`secretaryia`), `KEY_PASSWORD`.

**Ensuite, à chaque push sur `main`** : le workflow compile, signe, publie une *Release* `vN` avec `secretary-ia.apk` et `qr-telechargement.png`.
- QR : il pointe vers `https://github.com/PROPRIETAIRE/DEPOT/releases/latest/download/secretary-ia.apk`, lien stable à imprimer ou partager. Pour le générer à la main : `python outils/generer_qr.py PROPRIETAIRE/DEPOT`.
- Mise à jour : au démarrage (et à l'actualisation), l'app compare son numéro de build à la dernière release et affiche « Mise à jour disponible » ; un toucher télécharge le nouvel APK, l'utilisateur l'ouvre et Android installe par-dessus en gardant les données.
- Le dépôt doit être **public** pour que le QR et la vérification fonctionnent sans connexion GitHub (il ne contient aucun secret grâce au `.gitignore` ; la clé API web Firebase n'est pas confidentielle, vos données sont protégées par les règles et l'authentification).
- Limite Android : l'installation silencieuse est impossible hors Play Store ; l'utilisateur doit toucher « Installer » (et autoriser les sources inconnues pour son navigateur la première fois).

## 7. Logo, icônes et code QR (Secretary IA)
- **Logo** : `branding/logo.svg` (source) et `branding/logo-512.png` : une secrétaire avec casque-micro et une étincelle « IA ».
- **Icônes Android** : générées automatiquement par le workflow (`outils/generer_icones.py`) : icône du lanceur, icône adaptative et écran de démarrage anthracite. Rien à faire à la main.
- **Code QR** : `outils/generer_qr.py PROPRIETAIRE/DEPOT` produit une carte anthracite et cuivre « Secretary IA » avec le logo au centre. Le workflow la génère pour vous à chaque version : elle est jointe à la Release (`qr-telechargement.png`) et embarquée dans l'app (bouton 📲 en haut : on y montre le QR pour équiper un autre téléphone).
- Le QR pointe vers `releases/latest/download/secretary-ia.apk` : il ne change jamais, même après des mises à jour.

## 8. Version simplifiée de la signature (un seul secret)
- La clé de signature est dans le dépôt : `signature/secretary-ia.jks.b64` (chiffrée par son mot de passe).
- Seul secret à créer : **`KEYSTORE_PASSWORD`** (Settings > Secrets and variables > Actions > Secrets > New repository secret). L'alias (`secretaryia`) et le mot de passe de la clé en découlent automatiquement.
- La clé API web Firebase est écrite dans `app/www/index.html` (elle est publique par conception). Renseignez aussi `dbUrl` à cet endroit, ou créez le secret `FIREBASE_DB_URL`.
- Ne publiez jamais le mot de passe dans le dépôt : sans lui, le fichier de clé est inutilisable pour un tiers.

## 9. WhatsApp, Telegram, SMS et autres messageries (lecture des notifications)

Secretary IA lit les **notifications** du téléphone (WhatsApp, WhatsApp Business, Telegram, Messenger, Signal, SMS, Discord, Viber, Teams, Slack, LinkedIn…) et les analyse avec Gemini : résumé, priorité HAUTE/MOYENNE/BASSE, réponse suggérée, rappel proposé. Tout apparaît dans l'onglet **Messages**, avec un filtre par source (puces en haut).

**Activation (une fois, sur le téléphone)**
1. Installez l'APK, ouvrez l'app, allez dans **⚙️ Réglages**.
2. Collez votre **clé Gemini** (elle reste uniquement sur le téléphone, jamais dans le dépôt).
3. Touchez **Autoriser l'accès aux notifications** et activez Secretary IA.
4. Android 13 et plus, APK installé hors Play Store : si l'option est grisée, ouvrez *Paramètres > Applications > Secretary IA > ⋮ > Autoriser les paramètres restreints*, puis recommencez l'étape 3.
5. Choisissez les applications à suivre et, si besoin, les contacts/mots à ignorer. Les groupes sont ignorés par défaut.

**Limites**
- Seuls les **nouveaux** messages reçus après l'activation sont captés (pas d'historique) ; le texte peut être tronqué par la notification.
- L'analyse se fait quand l'app est ouverte ; les messages reçus entre-temps sont mis en file (300 max) puis analysés à l'ouverture.
- Une alerte locale est émise pour les messages HAUTE priorité.
- **Confidentialité** : le texte des messages retenus est envoyé à Google Gemini pour analyse. Retirez les applications sensibles dans Réglages si vous ne le souhaitez pas.
- Le module natif (`app/native/*.java`, `outils/patch_android.py`) est injecté automatiquement par le workflow GitHub ; rien à faire à la main.
- Pour lire aussi l'historique ou répondre automatiquement, il faudrait une passerelle serveur (Evolution API pour WhatsApp, API utilisateur pour Telegram) : option B, possible plus tard.

## 10. Mises à jour automatiques

- **Interface** (écrans, réglages, analyse) : téléchargée toute seule depuis GitHub à l'ouverture de l'app et appliquée au démarrage suivant, sans réinstaller. Si la nouvelle interface ne démarre pas, l'app revient automatiquement à celle de l'APK.
- **Partie native** (permissions, lecture des notifications) : nécessite un nouvel APK ; le bandeau « Mise à jour disponible » le propose.
- **Installation bloquée par Google Play Protect** : touchez « Plus de détails » puis « Installer quand même », ou désactivez temporairement l'analyse des applis dans Play Store > Play Protect.

## 11. Connecter Gmail dans l'application

1. Google Cloud Console > nouveau projet > **API et services > Bibliothèque** > activer **Gmail API**.
2. **Écran de consentement OAuth** : type Externe, état **Test**, ajoutez votre adresse Gmail dans « Utilisateurs de test », puis l'étendue `gmail.readonly`.
3. **Identifiants > Créer des identifiants > ID client OAuth > Android** : nom de package `com.cyrille.secretaryia`, empreinte SHA-1 de la clé de signature (voir `signature/`).
4. Dans l'app : Réglages > Comptes de messagerie > collez l'identifiant client > **Ajouter un compte Gmail**.

Lecture seule (`gmail.readonly`). En mode Test, Google invalide la connexion tous les 7 jours : l'app affiche « reconnexion nécessaire ». Seul un passage en production vérifié par Google supprime cette limite. Les e-mails relevés (boîte de réception, hors promotions/réseaux sociaux, 3 derniers jours) sont analysés par Gemini comme les messages.

## 12. Outlook / Hotmail et identifiants intégrés au build

- **Outlook / Hotmail** : portail Azure > Inscriptions d'applications > nouvelle inscription (comptes personnels autorisés) > *Authentification* > ajouter la plateforme « Applications mobiles et de bureau » avec l'URI de redirection `com.cyrille.secretaryia:/oauth2redirect` > *Autorisations d'API* : `Mail.Read`, `User.Read`. Copiez l'ID d'application (client).
- **Identifiants intégrés** : GitHub > Settings > Secrets and variables > Actions > onglet **Variables** : créez `GOOGLE_CLIENT_ID` et `MS_CLIENT_ID`. Le build les intègre : plus rien à coller dans l'app.
- Sinon, collez-les dans l'app : Comptes > Configuration avancée.

## 13. Le plus simple : tout par les notifications

Gmail, Outlook/Hotmail, Yahoo, WhatsApp, WhatsApp Business, Telegram et SMS sont lus via leurs notifications. Il suffit d'autoriser l'accès aux notifications une fois et de coller la clé Gemini : aucun identifiant Google/Microsoft, aucune reconnexion hebdomadaire, tous les comptes déjà configurés dans les applications Gmail/Outlook sont couverts. La connexion directe aux boîtes (sections 11 et 12) reste disponible en option avancée pour récupérer plus d'e-mails.

## 14. Recherche dans les données du téléphone

- **Fichiers** : recherche native dans tout le stockage (Téléchargements, Documents, WhatsApp…), par nom et dans le contenu des fichiers texte (txt, md, csv, json, html, xml, vcf…). Au premier usage, autorisez « Accès à tous les fichiers » (bouton dans la recherche).
- **SMS du téléphone** : recherche dans la boîte SMS (autorisation de lecture des SMS demandée au premier usage).
- **Contacts** : recherche insensible aux accents et à la casse, plusieurs mots possibles.
- Ces fonctions utilisent du code natif : installez le nouvel APK une fois.

## 15. Contacter et ajouter un compte simplement

- **↩️ Répondre / 💬 Contacter** : sur chaque message, contact ou SMS, une fenêtre propose **SMS, WhatsApp, Telegram ou Appel**. L'indicatif pays est présélectionné (Côte d'Ivoire +225 par défaut, mémorisé), ou tapez directement `+221…`. Le contact est retrouvé automatiquement par son nom. Le zéro initial est géré selon le pays (conservé en Côte d'Ivoire et au Bénin).
- **➕ Ajouter un compte** : par e-mail (Gmail, Outlook/Hotmail, Yahoo reconnus) ou par numéro (WhatsApp, Business, Telegram, SMS). Les comptes e-mail qui reçoivent des notifications sont aussi détectés automatiquement.
