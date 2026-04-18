import paho.mqtt.client as mqtt
import json
import time
import sys

# Simulation d'un DCU envoyant une alerte au HES
BROKER = sys.argv[3] if len(sys.argv) > 3 else "mqtt"
PORT = 1883
TOPIC = "rentec/alerts/dcu_01"

def send_alert(meter_number, event):
    client = mqtt.Client()
    try:
        client.connect(BROKER, PORT, 60)
        payload = {
            "meter_number": meter_number,
            "event": event,
            "timestamp": time.strftime('%Y-%m-%dT%H:%M:%SZ')
        }
        client.publish(TOPIC, json.dumps(payload))
        print(f"[*] Alerte envoyée pour {meter_number}: {event}")
        client.disconnect()
    except Exception as e:
        print(f"[!] Erreur: {e}")

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python simulate_dcu_mqtt.py <meter_number> <event>")
        sys.exit(1)
        
    send_alert(sys.argv[1], sys.argv[2])
