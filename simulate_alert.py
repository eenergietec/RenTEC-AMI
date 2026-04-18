import json
import paho.mqtt.client as mqtt
from app import app
from models import db, Meter

def trigger_fraud_alert():
    with app.app_context():
        # Trouver un compteur valide dans la base
        meter = Meter.query.first()
        if not meter:
            print("Aucun compteur trouvé dans la base de données pour le test.")
            return
        
        meter_number = meter.meter_number
        print(f"[*] Simulation d'alerte pour le compteur : {meter_number}")

        # Payload de l'alerte
        payload = {
            "meter_number": meter_number,
            "event": "TAMPER_DETECTION_COVER_OPEN",
            "details": "Tentative d'ouverture physique du capot détectée."
        }

        # Publier sur le broker local
        client = mqtt.Client()
        try:
            client.connect("localhost", 1883, 60)
            client.publish("rentec/alerts/security", json.dumps(payload))
            print(f"[✅] Message MQTT envoyé avec succès sur 'rentec/alerts/security'")
            client.disconnect()
        except Exception as e:
            print(f"[❌] Erreur MQTT : {e}")

if __name__ == "__main__":
    trigger_fraud_alert()
