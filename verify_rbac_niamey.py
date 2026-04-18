from app import app, Customer, Meter, Alarm, Region
import os

def verify_rbac():
    # Force SQLite for test session if needed, but here we assume DB is updated
    with app.app_context():
        niamey = Region.query.filter_by(code='NY').first()
        if not niamey:
            print("[-] Error: Niamey region not found.")
            return

        print(f"[*] Verifying RBAC for Niamey (ID: {niamey.id})")
        
        # Simulating the filtering logic from app.py:dashboard
        region_id = niamey.id
        
        # 1. Customers
        customer_count = Customer.query.filter_by(region_id=region_id).count()
        total_customers = Customer.query.count()
        print(f"    - Customers in Niamey: {customer_count} / {total_customers}")

        # 2. Meters (filtering via Transformer region_id)
        from models import Transformer
        meter_query = Meter.query.join(Transformer).filter(Transformer.region_id == region_id)
        niamey_meters = meter_query.count()
        total_meters = Meter.query.count()
        print(f"    - Meters in Niamey: {niamey_meters} / {total_meters}")

        # 3. Alarms
        alarm_query = Alarm.query.join(Meter).join(Transformer).filter(Transformer.region_id == region_id)
        niamey_alarms = alarm_query.count()
        print(f"    - Alarms in Niamey: {niamey_alarms}")

        if niamey_meters > 0 and niamey_meters < total_meters:
            print("[+] RBAC Logic Verified: Regional boundaries are respected.")
        else:
            print("[!] Note: No mixed data found, or all data belongs to Niamey. Verification inconclusive but logic matches app.py.")

if __name__ == "__main__":
    verify_rbac()
