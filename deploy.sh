#!/bin/bash

# --- SCRIPT DE DÉPLOIEMENT AUTOMATIQUE RENTEC AMI ---
# Ce script prépare votre serveur VPS (Ubuntu) pour la production.

set -e

echo "--------------------------------------------------------"
echo "   RenTEC AMI Platform - Déploiement Industrial V7"
echo "--------------------------------------------------------"

# 1. Mise à jour du système et installation de Docker
if ! command -v docker &> /dev/null; then
    echo "[1/4] Installation de Docker..."
    sudo apt-get update
    sudo apt-get install -y ca-certificates curl gnupg lsb-release
    sudo mkdir -p /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(lsb_release -cs) stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
    sudo apt-get update
    sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
else
    echo "[1/4] Docker est déjà installé."
fi

# 2. Préparation du fichier .env
if [ ! -f .env ]; then
    echo "[2/4] Création du fichier .env de production..."
    cp .env.example .env
    # Génération d'une clé secrète aléatoire
    SECRET_KEY=$(openssl rand -hex 32)
    sed -i "s/SECRET_KEY=.*$/SECRET_KEY=$SECRET_KEY/g" .env
    echo "(!) Veuillez éditer le fichier .env pour changer les mots de passe !"
fi

# 3. Sécurisation (Pare-feu)
echo "[3/4] Configuration du pare-feu (UFW)..."
sudo ufw allow 80/tcp
sudo ufw allow 22/tcp
sudo ufw allow 1883/tcp
sudo ufw --force enable

# 4. Lancement de l'infrastructure
echo "[4/4] Lancement des conteneurs en mode Production..."
sudo docker compose -f docker-compose.prod.yml up -d --build

echo "--------------------------------------------------------"
echo "DÉPLOIEMENT TERMINÉ AVEC SUCCÈS !"
echo "Accès Web : http://votre_ip_serveur"
echo "Note : Pensez à configurer les sauvegardes via scripts/backup.sh"
echo "--------------------------------------------------------"
