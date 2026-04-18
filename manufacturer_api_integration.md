# Intégration des APIs de Fabricants (Hexing, Futurise, etc.)

Dans un écosystème AMI, vous pouvez soit communiquer directement en DLMS avec les compteurs, soit passer par les **APIs Northbound** fournies par les fabricants (ex: Hexing NexP, Futurise API Gateway).

## 1. Architecture par "Connecteurs" (Adapter Pattern)

Pour intégrer ces APIs dans RenTEC, nous utilisons une architecture modulaire où chaque fabricant possède son propre connecteur.

### Flux de données :
`Compteur Réel` -> `Cloud Fabricant` -> **`Connecteur RenTEC`** -> `Base de données (Postgres/InfluxDB)`

---

## 2. Exemple d'Intégration API Hexing (NexP)

Hexing propose généralement une API REST pour la lecture et le contrôle. Voici comment l'implémenter dans le backend RenTEC.

### A. Configuration du Connecteur (`connectors/hexing.py`)
```python
import requests

class HexingConnector:
    def __init__(self, api_key, base_url):
        self.api_key = api_key
        self.base_url = base_url

    def get_meter_reading(self, meter_id):
        # Appel à l'API Northbound de Hexing
        headers = {"Authorization": f"Bearer {self.api_key}"}
        response = requests.get(f"{self.base_url}/v1/meters/{meter_id}/reading", headers=headers)
        
        if response.status_code == 200:
            data = response.json()
            # Transformation du format Hexing vers le format interne RenTEC
            return {
                "voltage": data['instantaneous']['u_a'],
                "current": data['instantaneous']['i_a'],
                "energy": data['registers']['active_import']
            }
        return None
```

---

## 3. Gestion des Webhooks (Push vers RenTEC)

Au lieu de poller l'API du fabricant, il est plus efficace que le fabricant **pousse** les données vers RenTEC via un Webhook.

### Implémentation dans `app.py` :
```python
@app.route('/api/v1/webhooks/hexing', methods=['POST'])
def hexing_webhook():
    data = request.json
    # Validation de la signature pour la sécurité
    if not verify_hexing_signature(request):
        abort(401)
        
    # Extraction et sauvegarde dans InfluxDB
    meter_id = data['device_id']
    save_meter_reading_influx(meter_id, data['payload'])
    
    return jsonify({"status": "received"}), 200
```

---

## 4. Avantages de l'intégration API Fabricant

1. **Simplicité** : Pas besoin de gérer la pile DLMS/COSEM binaire complexe; le fabricant s'en occupe.
2. **Infrastructure** : Utile si les compteurs sont déjà déployés sur le cloud propriétaire du fabricant.
3. **Fonctions Avancées** : Accès direct aux fonctions spécifiques du fabricant (ex: configuration de seuils de charge) via leurs endpoints dédiés.

---

## 5. Recommandation pour RenTEC

- **Adapter Pattern** : Créez une classe abstraite `BaseConnector` dans RenTEC pour garantir que tous les connecteurs (Hexing, Futurise, Itron) renvoient les données dans le même format JSON vers votre moteur de facturation.
- **Sécurité** : Utilisez toujours des **API Keys** et des secrets stockés dans votre fichier `.env` pour les communications inter-systèmes.
