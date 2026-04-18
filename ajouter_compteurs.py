import argparse
import sys
from app import app
from models import db, Meter

def register_meters(meters_list):
    with app.app_context():
        success_count = 0
        for number in meters_list:
            if len(number) < 13:
                print(f"[ERREUR] Le numéro {number} est trop court (min 13 chiffres).")
                continue
            
            existing = Meter.query.filter_by(meter_number=number).first()
            if existing:
                print(f"[INFO] Le compteur {number} existe déjà dans la base.")
                continue
            
            new_meter = Meter(meter_number=number, payment_mode="Prepaid")
            db.session.add(new_meter)
            success_count += 1
            print(f"[SUCCÈS] Compteur {number} ajouté avec succès.")
        
        if success_count > 0:
            db.session.commit()
            print(f"\nTerminé : {success_count} compteurs ont été enregistrés dans la base HES.")
        else:
            print("\nErreur : Aucun nouveau compteur n'a été ajouté.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Outil CLI pour importer des compteurs réels dans la plateforme HES.")
    parser.add_argument('meters', metavar='N', type=str, nargs='*', help='Numéros des compteurs à ajouter (ex: 1400000000001)')
    
    args = parser.parse_args()
    
    if not args.meters:
        print("Usage: python ajouter_compteurs.py <numero1> <numero2> ...")
        print("Exemple: python ajouter_compteurs.py 0128244430210 0128244430228")
        sys.exit(1)
        
    register_meters(args.meters)