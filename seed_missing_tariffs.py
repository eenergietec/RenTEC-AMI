import os
os.environ['DATABASE_URL'] = 'postgresql://rentec:rentec123@localhost:5433/rentec_hes'

from app import app, db, Tariff, TariffTier

def seed_missing_tariffs():
    print("[*] Seeding MISSING NIGELEC Tariffs (18kW & 30kW)...")
    with app.app_context():
        missing = [
            {
                'name': 'BT Grande Puissance 18kW', 
                'category': 'BT', 
                'price_kwh': 110.0, 
                'prime_charge': 7670, 
                'habitat_charge': 4000, 
                'tva_exemption_kwh': 150, 
                'description': 'Professionnels, puissance 18 kW', 
                'is_system': True,
                'tiers': [{'min_kwh': 0, 'max_kwh': None, 'price_kwh': 110.0}]
            },
            {
                'name': 'BT Industrielle 30kW', 
                'category': 'BT', 
                'price_kwh': 120.0, 
                'prime_charge': 12784, 
                'habitat_charge': 6000, 
                'tva_exemption_kwh': 150, 
                'description': 'Petite industrie, puissance 30 kW', 
                'is_system': True,
                'tiers': [{'min_kwh': 0, 'max_kwh': None, 'price_kwh': 120.0}]
            }
        ]
        
        for td in missing:
            if not Tariff.query.filter_by(name=td['name']).first():
                tiers_data = td.pop('tiers')
                tariff = Tariff(**td)
                db.session.add(tariff)
                db.session.flush()
                for tier in tiers_data:
                    db.session.add(TariffTier(tariff_id=tariff.id, **tier))
                print(f"    - Tariff {tariff.name} SEEDED.")
            else:
                print(f"    - Tariff {td['name']} already exists.")
        
        db.session.commit()
        print("[+] Seeding SUCCESS.")

if __name__ == "__main__":
    seed_missing_tariffs()
