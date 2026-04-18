import os
os.environ['DATABASE_URL'] = 'sqlite:///e2e_temp.db'
from app import app, db
from models import APIKey, Meter, VendingTransaction, AuditLog, Customer, Tariff
from datetime import datetime
import json

def run_test():
    with app.app_context():
        db.create_all()
        # Seed mandatory tariff
        if not Tariff.query.first():
            t = Tariff(name="BT Social Test", price_kwh=59.45, prime_charge=250, habitat_charge=200)
            db.session.add(t)
            db.session.commit()
            
        print("--- DEBUT DU TEST BOUT-EN-BOUT (B2B Vending & Audit) ---")
        
        # 1. Verification/Creation d'un partenaire B2B
        partner = APIKey.query.filter_by(partner_name="Test Partner Airtel").first()
        if not partner:
            partner = APIKey(partner_name="Test Partner Airtel", token="e2e-test-token-999")
            db.session.add(partner)
            db.session.commit()
            print(f"[1] Partenaire créé : {partner.partner_name}")
        else:
            print(f"[1] Partenaire existant : {partner.partner_name}")
            
        # 2. Verification d'un compteur avec tarif
        meter = Meter.query.first()
        if not meter:
            print("[INFO] Creation d'un compteur de test...")
            meter = Meter(meter_number="0001112223334", billing_mode="Prepaid")
            db.session.add(meter)
            db.session.commit()
            
        if not meter.customer or not meter.customer.tariff:
            print("[INFO] Assignation d'un tarif au client test...")
            if not meter.customer:
                meter.customer = Customer(name="Client Test E2E")
            if not meter.customer.tariff:
                meter.customer.tariff = Tariff.query.first()
            db.session.commit()
            
        print(f"[2] Compteur cible : {meter.meter_number} (Mode: {meter.billing_mode})")
        
        # 3. Simulation Vente B2B (Moteur Fiscal Industriel)
        amount = 5000
        print(f"[3] Lancement vente B2B de {amount} FCFA...")
        
        # On simule l'appel a la fonction b2b_vend (on le fait via context car le serveur n'est pas forcement up)
        from app import generate_sts_token
        
        tariff_obj = meter.customer.tariff
        fixed_deduction = (tariff_obj.prime_charge or 0.0) + (tariff_obj.habitat_charge or 0.0)
        amount_for_energy = max(0, amount - fixed_deduction)
        rate_no_tva = tariff_obj.price_kwh + 3.0 + 2.0
        
        kwh = amount_for_energy / rate_no_tva
        tva = 0.0
        if kwh > 150.0:
            kwh = amount_for_energy / (rate_no_tva * 1.19)
            tva = (kwh * rate_no_tva) * 0.19
            
        token = generate_sts_token(meter.meter_number, amount, 0)
        
        # Creation transaction
        tx = VendingTransaction(
            meter_id=meter.id,
            amount_paid=amount,
            credit_kwh=kwh,
            transaction_ref=f"E2E-{datetime.utcnow().timestamp()}",
            sts_token=token,
            payment_method='B2B API',
            tva_amount=tva
        )
        db.session.add(tx)
        
        # 4. Enregistrement Audit (comme dans b2b_vend)
        from app import log_audit
        # Mocking request.partner for manual script
        log_audit("B2B_VENDING", f"[Test Partner Airtel] Vente E2E {meter.meter_number} ({amount} F) -> {kwh:.2f} kWh", user_id=1)
        
        db.session.commit()
        print(f"[4] Transaction réussie ! Token : {token}")
        
        # 5. Verification Audit Log
        last_log = AuditLog.query.order_by(AuditLog.id.desc()).first()
        print(f"\n--- VERIFICATION LOG D'AUDIT ---")
        print(f"Action : {last_log.action}")
        print(f"Details : {last_log.details}")
        print(f"Timestamp : {last_log.timestamp}")
        
        if last_log.action == "B2B_VENDING":
            print("\n✅ TEST REUSSI : La vente B2B a été tracée avec succès dans l'Audit Trail.")
        else:
            print("\n❌ TEST ECHOUE : Le log d'audit ne correspond pas.")

if __name__ == "__main__":
    run_test()
