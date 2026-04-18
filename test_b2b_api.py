import requests
import json

# Configuration de la simulation B2B
API_URL = "http://127.0.0.1:5000/api/v1/b2b/vend"
AUTH_TOKEN = "b2b-airtel-test-key-001"
METER_NUMBER = "0128244430210" # Compteur de test ajouté précédemment
AMOUNT = 2500

def test_b2b_vending():
    print(f"--- SIMULATION PARTENAIRE B2B (ex: Airtel Money) ---")
    print(f"Tentative d'achat de jeton pour le compteur {METER_NUMBER}...")
    
    headers = {
        "Authorization": f"Bearer {AUTH_TOKEN}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "meter_number": METER_NUMBER,
        "amount": AMOUNT
    }
    
    try:
        response = requests.post(API_URL, headers=headers, json=payload)
        
        if response.status_code == 200:
            data = response.json()
            print("\n[SUCCESS] Connexion B2B etablie !")
            print(f"Partenaire identifie : {data['partner']}")
            print(f"Reference Transaction : {data['data']['transaction_ref']}")
            print(f"Jeton STS Genere : {data['data']['sts_token']}")
            print(f"Energie Creditee : {data['data']['credit_kwh']} kWh")
        else:
            print(f"\n[ERROR] Le serveur a repondu : {response.status_code}")
            print(response.text)
            
    except Exception as e:
        print(f"\n[ERROR NETWORK] Impossible de joindre le serveur HES : {e}")
        print("Assurez-vous que 'python app.py' est bien en cours d'execution.")

if __name__ == "__main__":
    test_b2b_vending()
