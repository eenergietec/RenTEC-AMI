# Guide de Passage en Production Nationale (Utility-Grade)

Ce document décrit les procédures techniques strictes pour élever la plateforme **RenTEC AMI v4.0** à un niveau de préparation national opérationnel. Il détaille l'abandon des processus simulés (Docker local, DLMS émulé, KMS logiciel) au profit d'infrastructures physiques et de normes industrielles lourdes.

---

## 1. Clôturer les Composants de Haute Disponibilité Serveur (Kubernetes)

Pour supporter une volumétrie nationale (millions de compteurs, centaines de requêtes par seconde), l'architecture locale `docker-compose` doit être remplacée par un cluster d'orchestration Kubernetes (K8s).

### 1.1. Topologie du Cluster K8s (Multi-AZ)
L'architecture doit être déployée sur plusieurs zones de disponibilité pour garantir une tolérance aux pannes (Disaster Recovery) :
*   **Control Plane Node(s)** : Minimum 3 nœuds (Quorum etcd) pour garantir la disponibilité du cerveau du cluster.
*   **Worker Nodes (Stateless)** : Nœuds auto-scalables pour héberger les pods `Gunicorn/Flask` (API) et les workers `Celery` (Gestion asynchrone).
*   **Bases de Données (Stateful)** : PostgreSQL et InfluxDB doivent être configurés via des opérateurs Kubernetes ou migrés vers des services Database-as-a-Service (DbaaS) d'entreprise pour gérer la réplication synchrone.

### 1.2. Diagramme d'Architecture Kubernetes

```mermaid
graph TD
    classDef secure fill:#f9d0c4,stroke:#333,stroke-width:2px;
    classDef worker fill:#d4e6f1,stroke:#333,stroke-width:1px;
    classDef db fill:#fcf3cf,stroke:#333,stroke-width:1px;

    subgraph "External Security"
        WAF[Web Application Firewall]:::secure
    end
    subgraph "Kubernetes Cluster"
        Ingress[NGINX Ingress Controller]
        subgraph "API Tier (Auto-scaled HPA)"
            API1[Flask Pod 1]:::worker
            API2[Flask Pod 2]:::worker
            APIX[Flask Pod N]:::worker
        end
        subgraph "Async Worker Tier"
            W1[Celery Worker 1]:::worker
            W2[Celery Worker 2]:::worker
        end
        subgraph "Stateful Services"
            Redis[Redis HA Cache]:::db
            DB[PostgreSQL Patroni/BDR]:::db
            TSDB[InfluxDB Cluster]:::db
        end
    end
    WAF --> Ingress
    Ingress --> API1
    Ingress --> API2
    Ingress --> APIX
    API1 & API2 & APIX --> Redis
    API1 & API2 & APIX --> DB
    W1 & W2 --> Redis
    W1 & W2 --> DB
    W1 & W2 --> TSDB
```

### 1.3. Actions de Migration Prioritaires
1.  **Rédaction des manifestes (Helm Charts)** : Convertir le `docker-compose.yml` en ressources Kubernetes (Deployments, Services, ConfigMaps).
2.  **Ingress Controller** : Configurer un contrôleur Ingress (ex: Nginx Ingress) couplé à un WAF (Web Application Firewall) pour la sécurité périmétrique de l'API HES.
3.  **Auto-Scaling (HPA)** : Implémenter le `Horizontal Pod Autoscaler` basé sur la charge CPU ou la longueur de la file d'attente Redis pour les workers de relève.

---

## 2. Brancher un Module Matériel de Sécurité (HSM)

Pour qu'un réseau national soit conforme aux normes (NIGELEC 2026, STS Association), la cryptographie logicielle actuelle doit être externalisée vers un HSM physique certifié FIPS 140-2 Level 3 (ex: Thales payShield ou Utimaco).

### 2.1. Rôle du HSM dans l'écosystème AMI
*   **Génération STS** : Signature et chiffrement des jetons de recharge (Tokens à 20 chiffres) de manière inaltérable.
*   **Gestion des clés (KMS - Key Management System)** : Stockage physique des *Base Keys* constructeur, *Supply Meter Keys (SMK)*, et certificats TLS.
*   **Chiffrement de bout en bout (HLS)** : Signature cryptographique des requêtes de configuration (fermeture de relais, MAJ firmware).

### 2.2. Mode d'Intégration
1.  **Interface PKCS#11** : Développer une couche d'abstraction (Wrapper Python) permettant au backend (Flask/Celery) d'envoyer des requêtes RPC au boîtier HSM via l'API PKCS#11.
2.  **Audit Inaltérable** : Brancher les journaux matériels du HSM sur un SIEM pour tracer toutes les opérations de génération de tokens, rendant la fraude interne pratiquement impossible.

### 2.3. Exemple de Connexion HSM (PyKCS11)

Ce snippet (en Python) démontre comment ouvrir une session sécurisée au boîtier matériel afin d'effectuer le chiffrement d'un token STS. La **clé privée (SMK) ne quitte à aucun moment l'enceinte sécurisée du HSM**.

```python
from PyKCS11 import *

# Chemin vers la librairie dynamique fournie par le constructeur du HSM (ex: Thales, Safenet)
PKCS11_LIB_PATH = "/opt/hsm/lib/libpkcs11.so"
PIN_CODE = "12345678"  # PIN du slot HSM (Idéalement géré via HashiCorp Vault)

def generate_sts_token_hsm(payload_bytes, key_label):
    pkcs11 = PyKCS11Lib()
    pkcs11.load(PKCS11_LIB_PATH)
    
    # Ouvrir une session de lecture/écriture sur le Slot 0 du module HSM
    slot = pkcs11.getSlotList(tokenPresent=True)[0]
    session = pkcs11.openSession(slot, CKF_SERIAL_SESSION | CKF_RW_SESSION)
    
    try:
        session.login(PIN_CODE)
        
        # Retrouver la Supply Meter Key (SMK) préchargée via son identifiant (label)
        keys = session.findObjects([(CKA_CLASS, CKO_SECRET_KEY), (CKA_LABEL, key_label)])
        if not keys:
            raise Exception(f"Clé critique introuvable dans le HSM pour: {key_label}")
            
        meter_key = keys[0]
        
        # Opération de cryptographie : le HSM applique le mécanisme AES 
        # directement dans son microprocesseur sécurisé
        mechanism = Mechanism(CKM_AES_ECB, None)
        encrypted_token = session.encrypt(meter_key, payload_bytes, mechanism)
        
        return encrypted_token
        
    finally:
        session.logout()
        session.closeSession()
```

---

## 3. Finaliser la Communication Native DLMS avec les Compteurs Réels

La simulation Python (`dlms_simulator.py`) doit être désactivée au profit d'une stack réseau réelle pour dialoguer avec les concentrateurs de données (DCU) ou directement avec les compteurs IoT (Cat-M1, GPRS).

### 3.1. Remplacement de la Stack Réseau
L'implémentation doit utiliser une librairie industrielle (ex: `Gurux.DLMS` ou pile native C++) pour interpréter la complexité du standard IEC 62056 :
*   **Mise en place des couches HDLC & TCP/IP** : Permettre au protocole DLMS d'être transporté via TCP aux passerelles terrain.
*   **Security Context** : Basculer les connexions en mode `High Level Security` (HLS), nécessitant un échange de challenge/réponse protégé par le HSM défini à l'étape 2.

### 3.2. Architecture Réseau DLMS Field-to-HES

```mermaid
sequenceDiagram
    participant Celery as Celery Worker (HES)
    participant HSM as Module Matériel (HSM)
    participant DCU as Concentrateur (DCU)
    participant Meter as Compteur (Field)

    Celery->>HSM: Demande session HLS (High Level Security)
    HSM-->>Celery: Retourne GMAC / Challenge
    Celery->>DCU: [TCP/IP] Requête SNRM + Challenge (Port 4059)
    DCU->>Meter: [PLC/RF Mesh] Relai de la requête SNRM
    Meter-->>DCU: [PLC/RF] Réponse UA + Challenge Compteur
    DCU-->>Celery: [TCP] Trame PDU UA
    Celery->>HSM: Vérification cryptographique du Challenge
    HSM-->>Celery: Authentification validée (AARQ Auth)
    Celery->>DCU: GetRequest : Action (OBIS: 1.0.1.8.0.255)
    DCU->>Meter: Lecture du registre Énergie Active
    Meter-->>DCU: Value (ex: 1540.2 kWh)
    DCU-->>Celery: GetResponse : Normal Data
    Celery->>Database: Ingestion horodatée InfluxDB
```

### 3.3. Parcours Critique d'Intégration Matérielle
1.  **Dictionnaire OBIS (Object Identification System)** : Mettre à jour la base de données avec le mapping OBIS spécifique des fournisseurs réels (Hexing, Itron, Landis+Gyr) pour les index (`1.0.1.8.0.255`), la puissance (`1.0.1.7.0.255`) et le statut des relais (`0.0.96.3.10.255`).
2.  **Tâches Asynchrones (Workers Polling)** : Scripter l'exécution massive de relèves. Au lieu de simuler des données, les workers Celery devront ouvrir des sockets TCP vers les modems intégrés et extraire les trames `Parse PDU`.
3.  **Gestion des Timelines InfluxDB** : Brancher les données de terrain (qui arriveront parfois avec des estampilles temporelles désynchronisées) dans les séries temporelles existantes, tout en gérant les paquets perdus du réseau GPRS.
