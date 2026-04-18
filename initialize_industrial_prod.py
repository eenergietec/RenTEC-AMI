from app import app, db, User, Region, Tariff, TariffTier, Customer, Transformer, DCU
from werkzeug.security import generate_password_hash
import random

def seed_data():
    with app.app_context():
        # 1. Initialize Niger Regions
        print("[*] Initializing Regions...")
        regions_list = [
            ("Niamey", "NY"), ("Agadez", "AG"), ("Diffa", "DF"), 
            ("Dosso", "DS"), ("Maradi", "MR"), ("Tahoua", "TH"), 
            ("Tillabéri", "TL"), ("Zinder", "ZR")
        ]
        for name, code in regions_list:
            if not Region.query.filter_by(code=code).first():
                db.session.add(Region(name=name, code=code))
        db.session.commit()

        # 2. Initialize NIGELEC Official Tariffs (Phase Industrialisation)
        print("[*] Initializing NIGELEC Tariffs...")
        # Clear old tiers if we are re-seeding to avoid duplicates
        # But only if we want a fresh start. 
        # For now, let's just check if 'BT Social' exists.
        if not Tariff.query.filter_by(name='BT Social').first():
            nigelec_tariffs = [
                {
                    'name': 'BT Social', 'category': 'BT', 'price_kwh': 59.45, 
                    'fixed_charge': 250, 'power_kw': 1, 
                    'description': 'Tarif social (0-50 kWh)', 'is_system': True,
                    'tiers': [{'min_kwh': 0, 'max_kwh': 50, 'price_kwh': 59.45}]
                },
                {
                    'name': 'BT Domestique 3kW', 'category': 'BT', 'price_kwh': 72.0, 
                    'fixed_charge': 1278, 'power_kw': 3, 
                    'description': 'Ménages standard', 'is_system': True,
                    'tiers': [
                        {'min_kwh': 0, 'max_kwh': 150, 'price_kwh': 72.0},
                        {'min_kwh': 150, 'max_kwh': 300, 'price_kwh': 98.0},
                        {'min_kwh': 300, 'max_kwh': None, 'price_kwh': 112.0}
                    ]
                },
                {
                    'name': 'BT Général 6kW', 'category': 'BT', 'price_kwh': 85.0, 
                    'fixed_charge': 2556, 'power_kw': 6, 
                    'description': 'Commerces et PME', 'is_system': True,
                    'tiers': [
                        {'min_kwh': 0, 'max_kwh': 150, 'price_kwh': 85.0},
                        {'min_kwh': 150, 'max_kwh': 300, 'price_kwh': 105.0},
                        {'min_kwh': 300, 'max_kwh': None, 'price_kwh': 120.0}
                    ]
                },
                {
                    'name': 'MT Général', 'category': 'MT', 'price_kwh': 76.0, 
                    'fixed_charge': 6151, 'power_kw': None, 
                    'description': 'Industries (MT)', 'is_system': True,
                    'tiers': [{'min_kwh': 0, 'max_kwh': None, 'price_kwh': 76.0}]
                }
            ]
            for td in nigelec_tariffs:
                tiers_data = td.pop('tiers')
                tariff = Tariff(**td)
                db.session.add(tariff)
                db.session.flush()
                for tier in tiers_data:
                    db.session.add(TariffTier(tariff_id=tariff.id, **tier))
            db.session.commit()

        # 3. Create/Update Agent Niamey (RBAC Demo)
        print("[*] Setting up Agent Niamey...")
        niamey = Region.query.filter_by(code='NY').first()
        if niamey:
            user = User.query.filter_by(username='agent_niamey').first()
            if not user:
                user = User(
                    username='agent_niamey',
                    password_hash=generate_password_hash('agent123'),
                    role='director',
                    region_id=niamey.id
                )
                db.session.add(user)
            else:
                user.region_id = niamey.id
                user.role = 'director'
            db.session.commit()

        # 4. Backfill Customer Account IDs
        print("[*] Backfilling Customer Account IDs...")
        customers = Customer.query.filter(Customer.account_id == None).all()
        for c in customers:
            new_id = f"CUS-{random.randint(100000, 999999)}"
            while Customer.query.filter_by(account_id=new_id).first():
                new_id = f"CUS-{random.randint(100000, 999999)}"
            c.account_id = new_id
        db.session.commit()

        # 5. Ensure Regional Data for Niamey
        print("[*] Ensuring demo data for Niamey...")
        t_niamey = Transformer.query.filter_by(region_id=niamey.id).first()
        if not t_niamey:
            t_niamey = Transformer(name="POSTE NIAMEY-SUD", location="Niamey Sud", capacity_kva=400, region_id=niamey.id)
            db.session.add(t_niamey)
            db.session.commit()
            
            dcu_niamey = DCU(name="DCU-NY-SUD-01", ip_address="10.10.1.1", protocol="PLC", region_id=niamey.id, transformer_id=t_niamey.id)
            db.session.add(dcu_niamey)
            db.session.commit()

        print("[+] Industrialization initialization complete.")

if __name__ == "__main__":
    seed_data()
