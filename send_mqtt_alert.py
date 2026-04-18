import json
import paho.mqtt.client as mqtt

def send_alert():
    meter_number = "020002000882"
    payload = {
        "meter_number": meter_number,
        "event": "TAMPER_DETECTION_COVER_OPEN",
        "details": "Simulation d'une fraude : Ouverture du capot compteur."
    }

    client = mqtt.Client()
    try:
        # On utilise localhost car le broker est exposé localement
        client.connect("localhost", 1883, 60)
        client.publish("rentec/alerts/security", json.dumps(payload))
        print(f"SUCCESS: MQTT message sent for meter {meter_number}")
        client.disconnect()
    except Exception as e:
        print(f"ERROR: MQTT send failed: {e}")

if __name__ == "__main__":
    send_alert()
