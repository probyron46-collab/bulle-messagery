# Bulle — Application de messagerie mobile

Application de messagerie temps réel installable sur téléphone (**Android** et **iPhone** en PWA), permettant à chaque personne inscrite de discuter en privé ou dans le **Salon Général** avec tous les autres membres.

## Fonctionnalités
- **Inscription & Connexion** sécurisées (mots de passe hachés PBKDF2-SHA256, sessions persistantes SQLite).
- **Annuaire complet des membres** : voyez toutes les personnes inscrites et leur statut **En ligne / Hors ligne** en temps réel.
- **Messages privés (1-à-1)** + **Salon Général** commun à tous les utilisateurs.
- **Temps réel par WebSockets** : livraison instantanée, indicateur « en train d'écrire… », compteurs de messages non lus et confirmations de lecture (`✓` / `✓✓`).
- **Profil personnalisable** : nom affiché, bio et couleur d'avatar.
- **Installable sur téléphone (PWA)** : interface pensée pour le tactile avec mode plein écran.

## Lancer l'application

```powershell
python run.py
```

Le terminal affiche deux adresses :
- **Sur ce PC** : `http://localhost:8000`
- **Sur votre téléphone** : `http://<adresse-IP-Wi-Fi>:8000` (connectez le téléphone au même réseau Wi-Fi).

## Installer sur l'écran d'accueil du téléphone
- **Android (Chrome)** : ouvrez l'adresse → appuyez sur **Installer** (ou menu `⋮` → *Installer l'application*).
- **iPhone (Safari)** : ouvrez l'adresse → bouton **Partager** → *Sur l'écran d'accueil*.

## Utilisation partout (hors Wi-Fi local)
Pour que n'importe qui puisse s'inscrire et discuter depuis la 4G/5G partout dans le monde, déployez ce dossier sur un hébergeur Python (Render, Railway ou Fly.io) avec la commande de démarrage :

```bash
uvicorn server:app --host 0.0.0.0 --port $PORT
```
