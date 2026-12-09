# Mettre Bulle en ligne 24h/24 (gratuitement)

Ce guide permet de mettre **Bulle** sur internet en 5 minutes pour que tout le monde puisse discuter en **4G/5G ou sur n'importe quel Wi-Fi**, même quand votre PC est éteint.

---

## Étape 1 — Mettre le dossier sur GitHub (gratuit)

1. Créez un compte gratuit sur **https://github.com** (si vous n'en avez pas encore).
2. Cliquez sur **« + »** en haut à droite → **New repository**.
3. Nommez-le `bulle-messagerie`, laissez en **Public** ou **Private**, puis cliquez sur **Create repository**.
4. Sur la page du dépôt, cliquez sur **uploading an existing file**.
5. Glissez-déposez les fichiers de votre dossier `projet apli` :
   - `server.py`, `database.py`, `run.py`, `requirements.txt`, `render.yaml`, `Dockerfile`, `.gitignore`
   - et le dossier complet `static/`
   *(Ne mettez pas `bulle.db` ni `__pycache__`.)*
6. Cliquez sur **Commit changes**.

---

## Étape 2 — Créer la base de données gratuite permanente (Neon)

Sur l'offre gratuite de Render, le disque local est réinitialisé lors des redémarrages. Brancher une base PostgreSQL gratuite sur **Neon** garantit que **les comptes et les messages ne sont jamais perdus**.

1. Allez sur **https://neon.tech** et connectez-vous avec votre compte GitHub.
2. Cliquez sur **Create a project** (nom : `bulle`, région Europe : **Frankfurt**).
3. Cliquez sur **Connect** et copiez le lien **`DATABASE_URL`** qui commence par `postgresql://...`.

---

## Étape 3 — Déployer l'application sur Render (gratuit)

1. Allez sur **https://render.com** et connectez-vous avec votre compte GitHub.
2. Cliquez sur **New +** → **Web Service**.
3. Sélectionnez votre dépôt GitHub `bulle-messagerie`.
4. Vérifiez les réglages (normalement remplis automatiquement grâce à `render.yaml`) :
   - **Runtime** : `Python 3`
   - **Build Command** : `pip install -r requirements.txt`
   - **Start Command** : `uvicorn server:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips="*"`
   - **Instance Type** : **Free**
5. Dans **Environment Variables**, ajoutez :
   - **Key** : `DATABASE_URL`
   - **Value** : collez votre lien `postgresql://...` copié depuis Neon à l'étape 2.
6. Cliquez sur **Deploy Web Service**.

---

## Étape 4 — Installer sur les téléphones

Au bout de 2 minutes, Render vous donne un lien permanent du type :
`https://bulle-messagerie.onrender.com`

Partagez ce lien à tous vos amis :
- **Android (Chrome)** : ouvrir le lien → appuyer sur **Installer l'application**.
- **iPhone (Safari)** : ouvrir le lien → **Partager** → **Sur l'écran d'accueil**.

> **Note sur l'offre gratuite Render :** si personne n'utilise l'appli pendant 15 minutes, le serveur se met en veille et met ~30 secondes à se réveiller à la reconnexion suivante. Tous vos messages et comptes restent intactes grâce à Neon.
