# Guide d'Intégration de Compteurs Réels (Hexing, Futurise, Itron)

Ce guide technique explique comment passer de la simulation DLMS actuelle à une intégration physique de compteurs communicants réels sur la plateforme **RenTEC AMI**.

## 1. Architecture de Communication

Pour intégrer un compteur réel, le HES (votre plateforme) doit établir un lien de communication bidirectionnel :

### A. Connexion Directe (GPRS/3G/4G)
- Le compteur possède une carte SIM et une pile TCP/IP.
- **Action** : Configurer l'adresse IP et le port (généralement `4059`) dans le module *Devices* de RenTEC.

### B. Connexion via Gateway (PLC/RF Mesh)
- Les compteurs communiquent entre eux via Courant Porteur (PLC) ou Radio Fréquence vers un **DCU** (Data Concentrator Unit).
- **Action** : Le DCU agit comme un proxy. Le HES communique avec l'IP du DCU en spécifiant l'ID du compteur cible.

---

## 2. Implémentation du Protocole DLMS/COSEM (IEC 62056)

La simulation actuelle dans `tasks.py` doit être remplacée par une véritable **Stack DLMS**.

### Étapes d'Intégration :
1. **Choisir une Librairie Industrielle** :
   - **Gurux.DLMS.Python** (Recommandé : Open Source et complet).
   - **LibDLMS** (C/C++ pour haute performance).
2. **Configuration de l'Association** :
   - Définir le **Client SAP** (ex: `0x01` pour Management Client).
   - Définir le **Server SAP** (calculé à partir du numéro de série du compteur).
   - Choisir le mécanisme de sécurité : **LS** (Low Security - mot de passe) ou **HLS** (High Level Security - GMAC/SHA256).

---

## 3. Mapping des Codes OBIS (Object Identification System)

Chaque fabricant (Hexing, Futurise) peut avoir des variations, mais les standards IEC sont :

| Donnée | Code OBIS (COSEM) | Classe IC | Attribut |
| :--- | :--- | :--- | :--- |
| **Index Énergie Active Import** | `1.0.1.8.0.255` | 3 (Register) | 2 (Value) |
| **Tension Phase A** | `1.0.32.7.0.255` | 3 (Register) | 2 (Value) |
| **Courant Phase A** | `1.0.31.7.0.255` | 3 (Register) | 2 (Value) |
| **Profil de Charge** | `1.0.99.1.0.255` | 7 (Profile Generic) | 2 (Buffer) |

---

## 4. Gestion de la Sécurité (KMS)

Pour les compteurs réels, la sécurité est primordiale :
1. **LLC (Logical Link Control)** : Paramétrage des timeouts et frames HDLC.
2. **Chiffrement** : Utilisation d'**AES-128 GCM** pour les messages DLMS.
3. **Clés de Transport** : Les fichiers d'installation fournis par le fabricant (ex: Hexing) contiennent les clés de chiffrement uniques par compteur qu'il faut importer dans la base RenTEC.

---

## 5. Exemple de Code d'Intégration (Gurux)

```python
from gurux_dlms.GXDLMSClient import GXDLMSClient

# Simulation d'une connexion réelle vers un compteur Hexing
client = GXDLMSClient()
client.useLogicalNameReferencing = True
client.interfaceType = InterfaceType.WRAPPER # Pour TCP/IP

# Connexion
client.clientAddress = 0x10
client.serverAddress = 0x01

# Lecture de l'index d'énergie (OBIS 1.0.1.8.0.255)
# [Appel vers la pile réseau TCP/IP de RenTEC]
```

## 6. Roadmap d'Intégration Physique
1. **Lab Test** : Connecter 1 compteur en local via un convertisseur Optical Eye (USB) ou Ethernet.
2. **Parsing** : Valider que la trame binaire reçue est correctement décodée en JSON.
3. **Scalabilité** : Déployer 10 compteurs sur le terrain et vérifier la stabilité du worker Celery.
