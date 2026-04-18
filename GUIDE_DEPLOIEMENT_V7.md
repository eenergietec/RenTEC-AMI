# Guide de Déploiement Industriel : RenTEC AMI (V7)

Ce guide résume les étapes pour mettre votre projet en ligne sur un serveur VPS (Hetzner ou DigitalOcean) avec un budget de 5-10€.

## 1. Préparation de l'Outil de Déploiement
L'architecture de production utilise les fichiers suivants :
- **app.py** : Sécurisé pour la production (chargement `.env`).
- **docker-compose.prod.yml** : Configuration optimisée pour le serveur.
- **deploy.sh** : Votre assistant d'installation automatique.
- **nginx/production.conf** : Proxy inverse optimisé.

## 2. Procédure de Déploiement sur le VPS

### Étape A : Commander votre serveur
1. Allez sur **Hetzner** ou **DigitalOcean**.
2. Choisissez un serveur **Ubuntu 22.04 LTS**.
3. Sélectionnez le modèle à environ **5€/mois** (CPX11 chez Hetzner ou $6 Droplet chez DO).

### Étape B : Transférer votre code
Une fois le serveur prêt, utilisez une commande comme `SCP`, `SFTP` ou `Git` pour envoyer le dossier `Projet_RenTEC` sur le serveur.

### Étape C : Lancer l'installation rapide
Connectez-vous à votre serveur via SSH et lancez simplement :
```bash
chmod +x deploy.sh
./deploy.sh
```

## 3. Sécurisation et Sauvegardes
> [!IMPORTANT]
> **Sauvegardes Automatiques** : J'ai ajouté un script `scripts/backup.sh`. Pour qu'il s'exécute chaque nuit à 3h du matin, ajoutez cette ligne à votre `crontab` sur le serveur :
> `0 3 * * * /chemin/vers/Projet_RenTEC/scripts/backup.sh`

## 4. Accès à la Plateforme
Puisque vous n'avez pas encore de nom de domaine, votre plateforme sera accessible directement via :
- **URL** : `http://VOTRE_IP_DU_SERVEUR`
- **Identifiants par défaut** : `admin` / `admin123` (À changer immédiatement dans l'onglet "Utilisateurs").

---
© 2026 RenTEC Technologies - Déploiement Phase 7 (Full Industrial Ready)
