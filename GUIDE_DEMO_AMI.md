# Guide de Démonstration Technique : RenTEC AMI v4.0

Ce document est un script opérationnel pour réaliser une démonstration "sans faute" de la plateforme RenTEC AMI à un client institutionnel ou un auditeur technique.

---

## 🛠️ 1. Pré-Requis et Accès

Avant de commencer la session, assurez-vous que l'environnement est "Stable & Warm" :
- **URL Publique** : `https://preview-comics-llc-locally.trycloudflare.com`
- **Identifiants** : `admin` / `admin123`
- **État des Services** : Backend SSL actif, Moteur de tarification NIGELEC initialisé.

---

## 🗺️ 2. Scénario I : Exploration de la Topologie Réseau
**Objectif :** Démontrer l'organisation hiérarchique complexe du réseau nigérien.

1.  **Navigation** : Dans la barre latérale, cliquez sur **Topologie Réseau**.
2.  **Démonstration** :
    - Montrez les **Postes Source (Transformateurs)**.
    - Développez un poste pour voir ses **Départs (Feeders)**.
    - Montrez le lien vers les **Poteaux / Appuis** où les compteurs sont rattachés.
3.  **Point d'Attention** : Soulignez qu'un compteur n'est jamais "volant" ; il est physiquement localisé dans la hiérarchie pour le calcul des pertes en ligne.

---

## 🚨 3. Scénario II : Incident et Investigation de Fraude
**Objectif :** Prouver la réactivité du HES face aux événements asynchrones.

1.  **Action** : Exécutez le script simulateur (voir Annexe) pour envoyer une alerte "Power Outage" ou "Cover Open".
2.  **Démonstration** :
    - Allez dans la section **Notifications / NOC**.
    - Montrez l'alerte apparaître en temps réel avec le numéro du compteur concerné.
3.  **Audit Trail** : Naviguez vers le **Security Center** pour montrer que l'incident a été gravé de manière immuable dans le journal d'audit, même si personne n'était connecté.

---

## ⚡ 4. Scénario III : Vending et Fiscalité NIGELEC 2026
**Objectif :** Démontrer la précision fiscale et la robustesse de la vente d'énergie.

1.  **Navigation** : Allez sur le module **Vending**.
2.  **Démonstration** :
    - Sélectionnez un compteur de démo (ex: `0128244430210`).
    - Saisissez un montant de **5000 FCFA**.
    - **Le Moment "Wow"** : Montrez le détail du calcul fiscal (TVA 19%, ORTN, Taxe Statistique).
3.  **Validation** : Cliquez sur acheter, montrez le **Token STS** généré et téléchargez le reçu PDF officiel.

---

## 🛡️ 5. Scénario IV : Gouvernance et Centre de Sécurité
**Objectif :** Rassurer sur la souveraineté des données et le contrôle des partenaires.

1.  **Navigation** : Cliquez sur **Centre de Sécurité**.
2.  **Démonstration** :
    - Montrez la liste des **Clés API** (Airtel Money, Moov, etc.).
    - Expliquez comment une clé peut être révoquée instantanément en cas de compromission.
3.  **Vérification** : Montrez le journal d'audit filtré par IP et par type d'action.

---

## 📄 ANNEXE : Scripts Utiles pour la Démo

### A. Simuler une Alerte Fraude (MQTT)
Lancez cette commande dans un terminal séparé pour "choquer" le système pendant la démo :
```powershell
python simulate_dcu_mqtt.py 0128244430210 "TAMPER_ALERTE_OUVERTURE"
```

### B. Tester l'API B2B (Partenaire Mobile Money)
Pour montrer l'intégration avec les tiers sans passer par l'UI :
```powershell
python test_b2b_api.py
```

---

*Note : Ce guide est complémentaire au "Guide de Présentation Stratégique".*
