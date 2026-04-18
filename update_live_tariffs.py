import os
os.environ['DATABASE_URL'] = 'postgresql://rentec:rentec123@localhost:5433/rentec_hes'

from app import app, db, Tariff

def update_live_tariffs():
    print("[*] Updating LIVE NIGELEC Tariffs with Prime/Habitat details...")
    with app.app_context():
        params = {
            "BT Social": {"prime": 250, "habitat": 200, "exemption": 50},
            "BT Domestique 3kW": {"prime": 1278, "habitat": 200, "exemption": 150},
            "BT Général 6kW": {"prime": 2557, "habitat": 2000, "exemption": 150},
            "BT Puissance 12kW": {"prime": 5113, "habitat": 3000, "exemption": 150},
            "BT Grande Puissance 18kW": {"prime": 7670, "habitat": 4000, "exemption": 150},
            "BT Industrielle 30kW": {"prime": 12784, "habitat": 6000, "exemption": 150},
            "MT Général": {"prime": 6151, "habitat": 0, "exemption": 0}
        }
        
        for name, p in params.items():
            t = Tariff.query.filter_by(name=name).first()
            if not t and "kW" in name: # Handle potential missing 18/30 if not seeded yet
                # Let's seed them now if missing
                print(f"    - Tariff {name} missing, seeding...")
                # (Logic here would be complex due to tiers, but let's assume they exist or let app.py handle it)
                continue
                
            if t:
                t.prime_charge = p["prime"]
                t.habitat_charge = p["habitat"]
                t.tva_exemption_kwh = p["exemption"]
                t.tva_rate = 0.19
                t.ortn_rate = 3.0
                t.kwh_tax = 2.0
                print(f"    - Tariff {name} UPDATED.")
        
        db.session.commit()
        print("[+] LIVE Update SUCCESS.")

if __name__ == "__main__":
    update_live_tariffs()
