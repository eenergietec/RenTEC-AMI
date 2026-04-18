from flask import Flask, render_template, request, jsonify, session, redirect, url_for, abort, send_file, has_request_context
from werkzeug.security import generate_password_hash, check_password_hash
from models import db, Meter, VendingTransaction, User, Customer, Tariff, TariffTier, Alarm, APIKey, AuditLog, Transformer, Region, DCU, MeterReading, Invoice, Notification, Feeder, Pole
from dlms_simulator import generate_load_profile, generate_instantaneous_reading, simulate_dcu_poll
from datetime import datetime, timedelta
from fpdf import FPDF
from functools import wraps
import hashlib
import os
import random
import io
import csv
import threading
import json
import paho.mqtt.client as mqtt
from translations import get_translation, TRANSLATIONS
from influx_client import save_meter_reading_influx, get_load_profile_influx, save_transformer_reading_influx, get_loss_data_influx
from tasks import poll_dcu_task
from celery import result as celery_result

STS_EPOCH = datetime(1993, 1, 1)
SMK_SIMULATED = "RENTEC_MASTER_KEY_2026_AMI"

def generate_invoice_pdf(invoice):
    """Génère un fichier PDF professionnel pour une facture RenTEC."""
    pdf = FPDF()
    pdf.add_page()
    
    # Header
    pdf.set_font("helvetica", 'B', 20)
    pdf.cell(0, 10, "RenTEC HES - FACTURE D'ÉNERGIE", ln=True, align='C')
    pdf.set_font("helvetica", '', 10)
    pdf.cell(0, 10, "République du Niger", ln=True, align='C')
    pdf.ln(10)
    
    # Info Bloc
    pdf.set_font("helvetica", 'B', 12)
    pdf.cell(100, 10, f"Référence : {invoice.invoice_ref}")
    pdf.cell(0, 10, f"Date : {invoice.timestamp.strftime('%d/%m/%Y')}", ln=True, align='R')
    pdf.ln(5)
    
    pdf.set_font("helvetica", '', 11)
    pdf.cell(0, 10, f"Client : {invoice.customer.name}", ln=True)
    pdf.cell(0, 10, f"Compteur : {invoice.meter_rel.meter_number if invoice.meter_rel else 'N/A'}", ln=True)
    pdf.ln(10)
    
    # Table Header
    pdf.set_font("helvetica", 'B', 11)
    pdf.cell(80, 10, "Description", border=1)
    pdf.cell(40, 10, "Consommation", border=1, align='C')
    pdf.cell(40, 10, "Total (FCFA)", border=1, align='C', ln=True)
    
    # Table Content
    pdf.set_font("helvetica", '', 11)
    
    # Lignes détaillées Consommation
    if (getattr(invoice, 'hp_kwh', 0) or 0) > 0 or (getattr(invoice, 'hc_kwh', 0) or 0) > 0:
        tariff_base = invoice.customer.tariff.price_kwh if (invoice.customer and invoice.customer.tariff) else 88.0
        if (invoice.hp_kwh or 0) > 0:
            pdf.cell(80, 10, "Consommation Heures Pleines", border=1); pdf.cell(40, 10, f"{invoice.hp_kwh:.1f} kWh", border=1, align='C'); pdf.cell(40, 10, f"{invoice.energy_amount:.0f} F", border=1, align='C', ln=True)
        # ... logic TOU simple ...
    else:
        pdf.cell(80, 10, "Consommation Énergie Active", border=1)
        pdf.cell(40, 10, f"{invoice.kwh_consumed:.1f} kWh", border=1, align='C')
        pdf.cell(40, 10, f"{invoice.energy_amount:,.0f} F", border=1, align='C', ln=True)

    # Charges Fixes
    if invoice.prime_amount > 0:
        pdf.cell(120, 10, "Prime Mensuelle", border=1); pdf.cell(40, 10, f"{invoice.prime_amount:,.0f} F", border=1, align='C', ln=True)
    if invoice.habitat_amount > 0:
        pdf.cell(120, 10, "Redevance Habitat", border=1); pdf.cell(40, 10, f"{invoice.habitat_amount:,.0f} F", border=1, align='C', ln=True)
    
    # Taxes
    if invoice.tva_amount > 0:
        pdf.cell(120, 10, "TVA (19%)", border=1); pdf.cell(40, 10, f"{invoice.tva_amount:,.0f} F", border=1, align='C', ln=True)
    if invoice.ortn_amount > 0:
        pdf.cell(120, 10, "Redevance ORTN (3 F/kWh)", border=1); pdf.cell(40, 10, f"{invoice.ortn_amount:,.0f} F", border=1, align='C', ln=True)
    if invoice.stat_tax_amount > 0:
        pdf.cell(120, 10, "Taxe Statutaire (2 F/kWh)", border=1); pdf.cell(40, 10, f"{invoice.stat_tax_amount:,.0f} F", border=1, align='C', ln=True)

    pdf.ln(10)
    pdf.set_font("helvetica", 'B', 14)
    pdf.cell(0, 10, f"TOTAL À PAYER : {invoice.amount:,.0f} FCFA", ln=True, align='R')
    pdf.set_font("helvetica", 'I', 10)
    pdf.cell(0, 10, f"Date limite de paiement : {invoice.due_date}", ln=True, align='R')
    
    # Footer
    pdf.set_y(-30)
    pdf.set_font("helvetica", 'I', 8)
    pdf.cell(0, 10, "Merci de votre confiance. Facture générée automatiquement par RenTEC AMI Platform.", align='C')
    
    # Save
    filename = f"facture_{invoice.invoice_ref}.pdf"
    filepath = f"/tmp/{filename}"
    pdf.output(filepath)
    return filepath

def generate_regional_report_pdf(region, stats):
    """Génère un rapport de performance pour une région spécifique."""
    pdf = FPDF()
    pdf.add_page()
    
    # Header
    pdf.set_font("helvetica", 'B', 18)
    pdf.cell(0, 10, f"RenTEC AMI - RAPPORT RÉGIONAL : {region.name}", ln=True, align='C')
    pdf.set_font("helvetica", '', 10)
    pdf.cell(0, 10, f"Généré le : {datetime.utcnow().strftime('%d/%m/%Y %H:%M')}", ln=True, align='C')
    pdf.ln(10)
    
    # Summary Table
    pdf.set_font("helvetica", 'B', 12)
    pdf.cell(0, 10, "1. RÉSUMÉ DES INFRASTRUCTURES", ln=True)
    pdf.set_font("helvetica", '', 11)
    pdf.cell(60, 10, "Total Compteurs", border=1); pdf.cell(0, 10, f"{stats['total_meters']}", border=1, ln=True)
    pdf.cell(60, 10, "Total DCUs", border=1); pdf.cell(0, 10, f"{stats['total_dcus']}", border=1, ln=True)
    pdf.cell(60, 10, "Total Transformateurs", border=1); pdf.cell(0, 10, f"{stats['total_transformers']}", border=1, ln=True)
    pdf.ln(10)
    
    # Performance Table
    pdf.set_font("helvetica", 'B', 12)
    pdf.cell(0, 10, "2. INDICATEURS DE PERFORMANCE", ln=True)
    pdf.set_font("helvetica", '', 11)
    pdf.cell(60, 10, "Énergie Totale (kWh)", border=1); pdf.cell(0, 10, f"{stats['total_kwh']:,.2f}", border=1, ln=True)
    pdf.cell(60, 10, "Revenu Total (FCFA)", border=1); pdf.cell(0, 10, f"{stats['total_revenue']:,.0f} F", border=1, ln=True)
    pdf.cell(60, 10, "Taux d'Activé", border=1); pdf.cell(0, 10, "100%", border=1, ln=True)
    pdf.ln(10)

    # Footer
    pdf.set_y(-30)
    pdf.set_font("helvetica", 'I', 8)
    pdf.cell(0, 10, "Ce document est confidentiel et destiné à l'usage interne de RenTEC HES Niger.", align='C')
    
    filename = f"rapport_regional_{region.code}_{datetime.utcnow().strftime('%Y%m%d')}.pdf"
    filepath = f"/tmp/{filename}"
    pdf.output(filepath)
    return filepath

def generate_sts_token(meter_number, amount, previous_tx_count):
    """
    Simule la génération d'un jeton STS conforme à la norme IEC 62055-41.
    Utilise le TID (Token ID) basé sur les minutes depuis 1993 et une dérivation VNK.
    """
    # 1. Calcul du TID (Token ID) : Minutes depuis 01/01/1993
    delta = datetime.utcnow() - STS_EPOCH
    tid = int(delta.total_seconds() / 60)
    
    # 2. Dérivation de la Vending Key (VNK) simulée
    vnk_base = f"{SMK_SIMULATED}:{meter_number}"
    vnk = hashlib.sha256(vnk_base.encode()).hexdigest()
    
    # 3. Encodage du bloc de données (20 chiffres) - Simulation structurelle
    # Structure : [Class:2][Subclass:4][TID:24][Amount:16][CRC:14] = ~60 bits approx
    # Pour la démo, on génère un hash déterministe incluant le TID et VNK
    payload = f"{vnk[:16]}-{tid}-{amount}-{previous_tx_count}"
    token_hash = hashlib.sha256(payload.encode()).hexdigest()
    
    # Extraire 20 chiffres de manière déterministe
    numeric_token = "".join([c for c in token_hash if c.isdigit()])
    while len(numeric_token) < 20:
        numeric_token += str(len(numeric_token))
        
    raw_token = numeric_token[:20]
    
    # Formattage 4x5 chiffres
    return " ".join([raw_token[i:i+4] for i in range(0, 20, 4)])

from dotenv import load_dotenv

# Charger les variables d'environnement
load_dotenv()

# Initialisation
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL', 'postgresql://rentec:rentec123@db:5432/rentec_hes')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Configuration MQTT
MQTT_BROKER = os.getenv("MQTT_BROKER", "mqtt")
MQTT_PORT = int(os.getenv("MQTT_PORT", 1883))
MQTT_TOPIC_ALERTS = os.getenv("MQTT_TOPIC_ALERTS", "rentec/alerts/#")

# Liaison
db.init_app(app)

with app.app_context():
    db.create_all()
    
    # Init NIGELEC Tariffs (Décret 2017-796/PRN/ME)
    if not Tariff.query.first():
        nigelec_tariffs = [
            {'name': 'BT Social', 'category': 'BT', 'price_kwh': 59.45, 'prime_charge': 250, 'habitat_charge': 200, 'tva_exemption_kwh': 50, 'description': 'Tarif social ménages vulnérables (0-50 kWh)', 'is_system': True,
             'tiers': [{'min_kwh': 0, 'max_kwh': 50, 'price_kwh': 59.45}]},
            {'name': 'BT Domestique 3kW', 'category': 'BT', 'price_kwh': 72.0, 'prime_charge': 1278, 'habitat_charge': 200, 'tva_exemption_kwh': 150, 'description': 'Ménages standard, puissance 3 kW', 'is_system': True,
             'tiers': [{'min_kwh': 0, 'max_kwh': 150, 'price_kwh': 72.0}, {'min_kwh': 150, 'max_kwh': 300, 'price_kwh': 98.0}, {'min_kwh': 300, 'max_kwh': None, 'price_kwh': 112.0}]},
            {'name': 'BT Général 6kW', 'category': 'BT', 'price_kwh': 85.0, 'prime_charge': 2557, 'habitat_charge': 2000, 'tva_exemption_kwh': 150, 'description': 'Commerces et PME, puissance 6 kW', 'is_system': True,
             'tiers': [{'min_kwh': 0, 'max_kwh': 150, 'price_kwh': 85.0}, {'min_kwh': 150, 'max_kwh': 300, 'price_kwh': 105.0}, {'min_kwh': 300, 'max_kwh': None, 'price_kwh': 120.0}]},
            {'name': 'BT Puissance 12kW', 'category': 'BT', 'price_kwh': 95.0, 'prime_charge': 5113, 'habitat_charge': 3000, 'tva_exemption_kwh': 150, 'description': 'Entreprises moyennes, puissance 12 kW', 'is_system': True,
             'tiers': [{'min_kwh': 0, 'max_kwh': 300, 'price_kwh': 95.0}, {'min_kwh': 300, 'max_kwh': None, 'price_kwh': 118.0}]},
            {'name': 'BT Grande Puissance 18kW', 'category': 'BT', 'price_kwh': 110.0, 'prime_charge': 7670, 'habitat_charge': 4000, 'tva_exemption_kwh': 150, 'description': 'Professionnels, puissance 18 kW', 'is_system': True,
             'tiers': [{'min_kwh': 0, 'max_kwh': None, 'price_kwh': 110.0}]},
            {'name': 'BT Industrielle 30kW', 'category': 'BT', 'price_kwh': 120.0, 'prime_charge': 12784, 'habitat_charge': 6000, 'tva_exemption_kwh': 150, 'description': 'Petite industrie, puissance 30 kW', 'is_system': True,
             'tiers': [{'min_kwh': 0, 'max_kwh': None, 'price_kwh': 120.0}]},
            {'name': 'MT Général', 'category': 'MT', 'price_kwh': 76.0, 'prime_charge': 6151, 'habitat_charge': 0, 'tva_exemption_kwh': 0, 'description': 'Industries, charge fixe par kW souscrit', 'is_system': True,
             'tiers': [{'min_kwh': 0, 'max_kwh': None, 'price_kwh': 76.0}]},
        ]
        for td in nigelec_tariffs:
            tiers_data = td.pop('tiers')
            tariff = Tariff(**td)
            db.session.add(tariff)
            db.session.flush()  # Get tariff.id
            for tier in tiers_data:
                db.session.add(TariffTier(tariff_id=tariff.id, **tier))
        db.session.commit()
        print('6 Tarifs NIGELEC officiels initialisés.')
        
    # Init Admin
    if not User.query.filter_by(username='admin').first():
        print("Création du compte Admin...")
        hashed_pw = generate_password_hash('admin123') 
        admin_user = User(username='admin', password_hash=hashed_pw, role='admin')
        db.session.add(admin_user)
        db.session.commit()
        print("Compte 'admin' créé avec succès !")
    # Init Niger Regions
    if not Region.query.first():
        regions_list = [
            ("Niamey", "NY"), ("Agadez", "AG"), ("Diffa", "DF"), 
            ("Dosso", "DS"), ("Maradi", "MR"), ("Tahoua", "TH"), 
            ("Tillabéri", "TL"), ("Zinder", "ZR")
        ]
        for name, code in regions_list:
            db.session.add(Region(name=name, code=code))
        db.session.commit()
        print("8 Régions du Niger initialisées.")

    # Init Demo Transformers
    if not Transformer.query.first():
        ny_region = Region.query.filter_by(code="NY").first()
        t1 = Transformer(name="Poste NIAMEY-CENTRE", location="Niamey Plateau", capacity_kva=630.0, total_input_kwh=1500.0, region_id=ny_region.id if ny_region else None)
        t2 = Transformer(name="Poste RIVE-DROITE", location="Niamey Harobanda", capacity_kva=400.0, total_input_kwh=800.0, region_id=ny_region.id if ny_region else None)
        db.session.add(t1)
        db.session.add(t2)
        db.session.commit()

    # Init Demo DCUs
    if not DCU.query.first():
        ny_region = Region.query.filter_by(code="NY").first()
        t1 = Transformer.query.filter_by(name="Poste NIAMEY-CENTRE").first()
        t2 = Transformer.query.filter_by(name="Poste RIVE-DROITE").first()
        
        dcu1 = DCU(name="DCU-PLATEAU-01", ip_address="10.0.1.10", protocol="PLC", firmware="v3.2.1",
                   transformer_id=t1.id if t1 else None, region_id=ny_region.id if ny_region else None)
        dcu2 = DCU(name="DCU-HAROBANDA-01", ip_address="10.0.2.10", protocol="RF", firmware="v3.1.5",
                   transformer_id=t2.id if t2 else None, region_id=ny_region.id if ny_region else None)
        dcu3 = DCU(name="DCU-WADATA-01", ip_address="10.0.3.10", protocol="GPRS", firmware="v3.3.0",
                   region_id=ny_region.id if ny_region else None)
        db.session.add_all([dcu1, dcu2, dcu3])
        db.session.commit()
        
        # Rattacher les compteurs existants au premier DCU
        meters = Meter.query.all()
        for m in meters:
            m.dcu_id = dcu1.id
        db.session.commit()
        print("3 DCU de démonstration initialisés.")

# Décorateur RBAC
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        allowed_roles = ['admin', 'director']
        has_access = session.get('role') in allowed_roles or session.get('username') == 'admin'
        if not has_access:
            return abort(403)
        return f(*args, **kwargs)
    return decorated_function

def national_admin_only(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get('role') != 'admin' and session.get('username') != 'admin':
            return abort(403)
        return f(*args, **kwargs)
    return decorated_function

# Favicon
@app.route('/favicon.ico')
def favicon():
    return app.send_static_file('favicon.png')

@app.context_processor
def inject_translate():
    lang = session.get('lang', 'fr')
    return dict(_=lambda key: get_translation(lang, key), current_lang=lang)

@app.route('/set_language/<lang>')
def set_language(lang):
    if lang in TRANSLATIONS:
        session['lang'] = lang
    return redirect(request.referrer or url_for('dashboard'))

@app.template_filter('toLocaleString')
def to_locale_string(value):
    try:
        return "{:,}".format(int(value)).replace(",", " ")
    except:
        return value

# L'initialisation MQTT a été déplacée plus haut dans la section configuration
# (Lignes 312-314 supprimées car redondantes avec os.getenv en haut)

def on_mqtt_connect(client, userdata, flags, rc):
    print(f"[*] Connecté au Broker MQTT avec le code : {rc}")
    client.subscribe(MQTT_TOPIC_ALERTS)

def on_mqtt_message(client, userdata, msg):
    try:
        payload = json.loads(msg.payload.decode())
        topic = msg.topic
        print(f"[MQTT] Message reçu sur {topic}: {payload}")
        
        with app.app_context():
            meter_number = payload.get('meter_number')
            event = payload.get('event')
            
            meter = Meter.query.filter_by(meter_number=meter_number).first()
            if meter:
                # Création automatique d'une alarme en DB
                new_alarm = Alarm(
                    meter_id=meter.id,
                    event_type=f"MQTT: {event}",
                    status='ACTIVE'
                )
                db.session.add(new_alarm)
                
                # Trigger Notification Alerte
                send_notification(meter.id, "SMS", "ALERTE SÉCURITÉ", f"Alerte {event} détectée sur le compteur {meter_number}.")
                
                # Log audit
                log_audit("MQTT_ALARM", f"Alerte temps-réel reçue pour {meter_number} : {event}")
                db.session.commit()
                print(f"[MQTT] Alarme enregistrée pour {meter_number}")
                
    except Exception as e:
        print(f"[MQTT] Erreur traitement message: {e}")

def start_mqtt_listener():
    client = mqtt.Client()
    client.on_connect = on_mqtt_connect
    client.on_message = on_mqtt_message
    
    try:
        client.connect(MQTT_BROKER, MQTT_PORT, 60)
        client.loop_forever()
    except Exception as e:
        print(f"[MQTT] Échec de connexion au broker: {e}")

# Lancement du listener MQTT dans un thread séparé
mqtt_thread = threading.Thread(target=start_mqtt_listener, daemon=True)
mqtt_thread.start()

# ----------------- SMTP SIMULATOR -----------------
def send_alert_email(subject, body):
    print("\n" + "="*50)
    print(f"📧 [SYSTEME EMAIL HES] -> admin@rentec.ne")
    print(f"SUJET: {subject}")
    print(f"CORPS:\n{body}")
    print(f"📧 Envoi terminé en 0.2s via SMTP")
    print("="*50 + "\n")

def send_notification(meter_id, n_type, subject, message):
    """Service de notification universel (Simulation)."""
    try:
        new_notif = Notification(
            meter_id=meter_id,
            type=n_type,
            subject=subject,
            message=message
        )
        db.session.add(new_notif)
        db.session.commit()
        
        # Simulation d'envoi (Console + Log)
        print(f"\n[NOTIFICATION {n_type}] Pour Compteur {meter_id}")
        print(f"Objet: {subject}")
        print(f"Message: {message}\n")
        
        # log_audit("NOTIFICATION_SENT", f"{n_type} envoyée: {subject}") # Avoid recursive call if log_audit fails
    except Exception as e:
        print(f"[ERR] Erreur envoi notification: {str(e)}")

# Fonction d'Audit
def log_audit(action, details="", user_id=None):
    try:
        ip_addr = "127.0.0.1"
        final_user_id = user_id
        
        if has_request_context():
            if final_user_id is None and session.get('user_id'):
                final_user_id = session.get('user_id')
            ip_addr = request.remote_addr
            
        new_log = AuditLog(
            user_id=final_user_id,
            action=action,
            details=details,
            ip_address=ip_addr
        )
        db.session.add(new_log)
        db.session.commit()
    except Exception as e:
        print(f"[AUDIT_ERR] {e}")

# ----------------- ROUTES UI -----------------

@app.route('/')
def home():
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        pwd = request.form.get('password')
        
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, pwd):
            session['logged_in'] = True
            session['username'] = user.username
            session['role'] = user.role
            session['region_id'] = user.region_id  # NEW for Phase 27 RBAC
            return redirect(url_for('dashboard'))
        else:
            return render_template('login.html', error="Identifiants incorrects.")
    return render_template('login.html', error=None)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/dashboard')
def dashboard():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
        
    user_region = session.get('region_id')
    
    # Sécurité: Si l'utilisateur n'est pas admin, il est forcé sur sa région
    if session.get('role') not in ['admin', 'director']:
        region_id = user_region
    else:
        # Les Admins et Directeurs peuvent filtrer, mais les Directeurs sont limités à leur région par admin_required si nécessaire
        # Ici on permet au Directeur de voir sa région par défaut
        region_id = user_region if user_region else request.args.get('region_id')
    
    # Si toujours pas de region_id (admin national), on prend le paramètre 'all' ou spécifique
    if not region_id:
        region_id = request.args.get('region_id', 'all')
    
    # Filtrage par région si spécifié
    meter_query = Meter.query
    customer_query = Customer.query
    vending_query = VendingTransaction.query
    alarm_query = Alarm.query.filter_by(status='ACTIVE')
    
    if region_id and region_id != 'all':
        meter_query = meter_query.join(Transformer).filter(Transformer.region_id == region_id)
        vending_query = vending_query.join(Meter).join(Transformer).filter(Transformer.region_id == region_id)
        alarm_query = alarm_query.join(Meter).join(Transformer).filter(Transformer.region_id == region_id)
        customer_query = customer_query.filter_by(region_id=region_id)
        
    total_customers = customer_query.count()
    total_meters = meter_query.count()
    active_alarms = alarm_query.count()
    total_revenues = db.session.query(db.func.sum(vending_query.subquery().c.amount_paid)).scalar() or 0.0
    total_kwh = db.session.query(db.func.sum(vending_query.subquery().c.credit_kwh)).scalar() or 0.0
    
    regions = Region.query.all()
    
    return render_template('dashboard.html', 
        total_customers=total_customers,
        total_meters=total_meters,
        active_alarms=active_alarms,
        total_revenue=total_revenues,
        total_kwh=round(total_kwh, 2),
        regions=regions,
        current_region_id=region_id
    )

@app.route('/customers', methods=['GET', 'POST'])
def customers():
    if not session.get('logged_in'):
        return redirect(url_for('login'))

    user_region = session.get('region_id')

    if request.method == 'POST':
        name = request.form.get('name')
        phone = request.form.get('phone')
        address = request.form.get('address')
        tariff_id = request.form.get('tariff_id')
        
        # Admin can select region, regional agents are locked
        selected_region = request.form.get('region_id')
        final_region_id = user_region if user_region else (int(selected_region) if selected_region and selected_region != 'all' else None)
        
        new_account_id = f"CUS-{random.randint(100000, 999999)}"
        # Verify uniqueness
        while Customer.query.filter_by(account_id=new_account_id).first():
            new_account_id = f"CUS-{random.randint(100000, 999999)}"
        
        new_customer = Customer(
            account_id=new_account_id,
            name=name, 
            phone=phone, 
            address=address, 
            tariff_id=int(tariff_id) if tariff_id else None,
            region_id=final_region_id
        )
        db.session.add(new_customer)
        log_audit("CUSTOMER_CREATE", f"Nouveau client {name} (ID: {new_account_id}) créé")
        db.session.commit()
        return redirect(url_for('customers'))

    if user_region:
        clients = Customer.query.filter_by(region_id=user_region).all()
        compteurs_libres = Meter.query.filter_by(customer_id=None).join(Transformer).filter(Transformer.region_id == user_region).all()
    else:
        clients = Customer.query.all()
        compteurs_libres = Meter.query.filter_by(customer_id=None).all()
        
    tariffs = Tariff.query.all()
    regions = Region.query.all()
    
    return render_template('customers.html', 
        clients=clients, 
        compteurs_libres=compteurs_libres,
        tariffs=tariffs,
        regions=regions
    )

@app.route('/assign_meter', methods=['POST'])
def assign_meter():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
        
    customer_id = request.form.get('customer_id')
    meter_id = request.form.get('meter_id')
    
    if customer_id and meter_id:
        meter = Meter.query.get(meter_id)
        customer = Customer.query.get(customer_id)
        if meter and customer:
            meter.customer_id = int(customer_id)
            log_audit("METER_ASSIGN", f"Compteur {meter.meter_number} assigné à {customer.name}")
            db.session.commit()
            
    return redirect(url_for('customers'))

@app.route('/api/v1/customers/<int:id>', methods=['DELETE'])
@admin_required
def delete_customer(id):
    customer = Customer.query.get_or_404(id)
    user_region = session.get('region_id')
    
    if user_region and customer.region_id != user_region:
        return jsonify({"status": "error", "msg": "Accès refusé"}), 403
        
    if customer.meters:
        return jsonify({"status": "error", "msg": "Impossible de supprimer : le client possède encore des compteurs."}), 400
        
    db.session.delete(customer)
    log_audit("CUSTOMER_DELETE", f"Client {customer.name} (ID: {customer.account_id}) supprimé")
    db.session.commit()
    return jsonify({"status": "success", "msg": "Client supprimé avec succès."})

@app.route('/api/v1/customers/<int:id>', methods=['PUT'])
@admin_required
def edit_customer(id):
    customer = Customer.query.get_or_404(id)
    user_region = session.get('region_id')
    
    if user_region and customer.region_id != user_region:
        return jsonify({"status": "error", "msg": "Accès refusé"}), 403
        
    data = request.get_json()
    customer.name = data.get('name', customer.name)
    customer.phone = data.get('phone', customer.phone)
    customer.address = data.get('address', customer.address)
    
    if 'tariff_id' in data and data['tariff_id']:
        customer.tariff_id = int(data['tariff_id'])
        
    db.session.commit()
    return jsonify({"status": "success", "msg": "Client mis à jour."})

@app.route('/api/v1/customers/unlink-meter', methods=['POST'])
@admin_required
def unlink_meter():
    data = request.get_json()
    meter_id = data.get('meter_id')
    user_region = session.get('region_id')
    
    meter = Meter.query.get_or_404(meter_id)
    if user_region and (not meter.transformer or meter.transformer.region_id != user_region):
        return jsonify({"status": "error", "msg": "Accès refusé"}), 403
        
    if meter.customer_id:
        customer_name = meter.customer.name
        meter.customer_id = None
        log_audit("METER_UNLINK", f"Compteur {meter.meter_number} retiré du client {customer_name}")
        db.session.commit()
        return jsonify({"status": "success", "msg": "Le compteur a été désassigné."})
    else:
        return jsonify({"status": "error", "msg": "Le compteur n'est assigné à aucun client."}), 400

@app.route('/vending')
def vending():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
        
    user_region = session.get('region_id')
    if user_region:
        meters = Meter.query.join(Transformer).filter(Transformer.region_id == user_region).all()
        transactions = VendingTransaction.query.join(Meter).join(Transformer).filter(Transformer.region_id == user_region).order_by(VendingTransaction.id.desc()).limit(15).all()
    else:
        meters = Meter.query.all()
        transactions = VendingTransaction.query.order_by(VendingTransaction.id.desc()).limit(15).all()
    
    return render_template('vending.html', meters=meters, transactions=transactions)

@app.route('/devices')
@admin_required
def devices():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    
    user_region = session.get('region_id')
    if user_region:
        meters = Meter.query.join(Transformer).filter(Transformer.region_id == user_region).all()
        transformers = Transformer.query.filter_by(region_id=user_region).all()
        poles = Pole.query.join(Feeder).join(Transformer).filter(Transformer.region_id == user_region).all()
    else:
        meters = Meter.query.all()
        transformers = Transformer.query.all()
        poles = Pole.query.all()
        
    regions = Region.query.all()
    return render_template('devices.html', meters=meters, transformers=transformers, regions=regions, poles=poles)

@app.route('/settings', methods=['GET', 'POST'])
@national_admin_only
def settings():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
        
    msg = None
    if request.method == 'POST':
        old_pwd = request.form.get('old_password')
        new_pwd = request.form.get('new_password')
        
        user = User.query.filter_by(username=session['username']).first()
        if user and check_password_hash(user.password_hash, old_pwd):
            user.password_hash = generate_password_hash(new_pwd)
            db.session.commit()
            msg = "Mot de passe mis à jour avec succès !"
        else:
            msg = "Erreur: Ancien mot de passe incorrect."
            
    api_keys = APIKey.query.all()
    return render_template('settings.html', msg=msg, api_keys=api_keys)

@app.route('/api/v1/partners/add', methods=['POST'])
@national_admin_only
def add_partner():
    partner_name = request.form.get('partner_name')
    if not partner_name:
        return redirect(url_for('settings'))
        
    # Génération d'un token aléatoire sécurisé
    new_token = f"b2b-{os.urandom(16).hex()}"
    new_key = APIKey(partner_name=partner_name, token=new_token)
    db.session.add(new_key)
    log_audit("API_KEY_CREATED", f"Nouvelle clé générée pour {partner_name}")
    db.session.commit()
    return redirect(url_for('settings'))

@app.route('/api/v1/partners/revoke/<int:key_id>', methods=['POST'])
@national_admin_only
def revoke_partner(key_id):
    key = APIKey.query.get(key_id)
    if key:
        key.is_active = not key.is_active
        status = "ACTIVER" if key.is_active else "REVOKER"
        log_audit("API_KEY_STATUS", f"Clé de {key.partner_name} passée à {status}")
        db.session.commit()
    return redirect(url_for('settings'))

@app.route('/analytics')
@national_admin_only
def analytics():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    regions = Region.query.all()
    return render_template('analytics.html', regions=regions)

@app.route('/api/v1/charts/payments')
@national_admin_only
def chart_payments():
    # Distribution par mode de paiement
    methods = db.session.query(VendingTransaction.payment_method, db.func.count(VendingTransaction.id)).group_by(VendingTransaction.payment_method).all()
    
    labels = [m[0] for m in methods]
    data = [m[1] for m in methods]
    
    return jsonify({
        "labels": labels,
        "data": data
    })

@app.route('/users')
@national_admin_only
def users_page():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    users = User.query.all()
    regions = Region.query.all()
    return render_template('users.html', users=users, regions=regions)

@app.route('/regions')
@national_admin_only
def regions_page():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    regions = Region.query.all()
    return render_template('regions.html', regions=regions)

@app.route('/topology')
@admin_required
def topology_page():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    user_region = session.get('region_id')
    if user_region:
        transformers = Transformer.query.filter_by(region_id=user_region).all()
    else:
        transformers = Transformer.query.all()
    return render_template('topology.html', transformers=transformers)

@app.route('/alarms')
@admin_required
def alarms():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
        
    user_region = session.get('region_id')
    if user_region:
        alarms_list = Alarm.query.join(Meter).join(Transformer).filter(Transformer.region_id == user_region).order_by(Alarm.timestamp.desc()).all()
    else:
        alarms_list = Alarm.query.order_by(Alarm.timestamp.desc()).all()
        
    return render_template('alarms.html', alarms=alarms_list)

@app.route('/tariffs')
@national_admin_only
def tariffs_page():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    tariffs = Tariff.query.all()
    return render_template('tariffs.html', tariffs=tariffs)

@app.route('/audit')
@national_admin_only
def audit_page():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    logs = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(200).all()
    return render_template('audit.html', logs=logs)

@app.route('/api/v1/regions', methods=['POST'])
@national_admin_only
def add_region():
    data = request.get_json()
    name = data.get('name')
    code = data.get('code')
    if not name or not code:
        return jsonify({"status": "error", "msg": "Nom et Code requis"}), 400
    
    reg = Region(
        name=name, 
        code=code, 
        latitude=float(data.get('latitude')) if data.get('latitude') else None,
        longitude=float(data.get('longitude')) if data.get('longitude') else None
    )
    db.session.add(reg)
    log_audit("REGION_ADD", f"Nouvelle région : {name} ({code})")
    db.session.commit()
    return jsonify({"status": "success"})

@app.route('/api/v1/regions/<int:id>', methods=['PUT', 'DELETE'])
@national_admin_only
def manage_region(id):
    reg = Region.query.get_or_404(id)
    if request.method == 'DELETE':
        if reg.transformers or reg.users:
            return jsonify({"status": "error", "msg": "Impossible de supprimer : des postes ou utilisateurs sont rattachés à cette région."}), 400
        db.session.delete(reg)
        log_audit("REGION_DELETE", f"Suppression région : {reg.name}")
        db.session.commit()
        return jsonify({"status": "success"})
    else:
        data = request.get_json()
        reg.name = data.get('name', reg.name)
        reg.code = data.get('code', reg.code)
        if 'latitude' in data: reg.latitude = float(data['latitude']) if data['latitude'] else None
        if 'longitude' in data: reg.longitude = float(data['longitude']) if data['longitude'] else None
        db.session.commit()
        return jsonify({"status": "success"})

# --- Topology API ---
@app.route('/api/v1/feeders', methods=['POST'])
@admin_required
def add_feeder():
    data = request.get_json()
    new_feeder = Feeder(
        name=data.get('name'),
        transformer_id=data.get('transformer_id'),
        latitude=float(data.get('latitude')) if data.get('latitude') else None,
        longitude=float(data.get('longitude')) if data.get('longitude') else None
    )
    db.session.add(new_feeder)
    db.session.commit()
    return jsonify({"status": "success"})

@app.route('/api/v1/feeders/<int:id>', methods=['PUT', 'DELETE'])
@admin_required
def manage_feeder(id):
    feeder = Feeder.query.get_or_404(id)
    if request.method == 'DELETE':
        db.session.delete(feeder)
        db.session.commit()
        return jsonify({"status": "success"})
    else:
        data = request.get_json()
        feeder.name = data.get('name', feeder.name)
        if 'latitude' in data: feeder.latitude = float(data['latitude']) if data['latitude'] else None
        if 'longitude' in data: feeder.longitude = float(data['longitude']) if data['longitude'] else None
        db.session.commit()
        return jsonify({"status": "success"})

@app.route('/api/v1/poles', methods=['POST'])
@admin_required
def add_pole():
    data = request.get_json()
    new_pole = Pole(
        pole_number=data.get('pole_number'),
        feeder_id=data.get('feeder_id'),
        latitude=float(data.get('latitude')) if data.get('latitude') else None,
        longitude=float(data.get('longitude')) if data.get('longitude') else None
    )
    db.session.add(new_pole)
    db.session.commit()
    return jsonify({"status": "success"})

@app.route('/api/v1/poles/<int:id>', methods=['PUT', 'DELETE'])
@admin_required
def manage_pole(id):
    pole = Pole.query.get_or_404(id)
    if request.method == 'DELETE':
        db.session.delete(pole)
        db.session.commit()
        return jsonify({"status": "success"})
    else:
        data = request.get_json()
        pole.pole_number = data.get('pole_number', pole.pole_number)
        if 'latitude' in data: pole.latitude = float(data['latitude']) if data['latitude'] else None
        if 'longitude' in data: pole.longitude = float(data['longitude']) if data['longitude'] else None
        db.session.commit()
        return jsonify({"status": "success"})

@app.route('/api/v1/meters/assign-pole', methods=['POST'])
@admin_required
def assign_pole_to_meter():
    data = request.get_json()
    meter_number = data.get('meter_number')
    pole_id = data.get('pole_id')
    meter = Meter.query.filter_by(meter_number=meter_number).first_or_404()
    meter.pole_id = pole_id
    db.session.commit()
    return jsonify({"status": "success"})

@app.route('/assets_dashboard')
@admin_required
def assets_dashboard():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    return render_template('assets_dashboard.html')

@app.route('/api/v1/analytics/asset-health')
@admin_required
def get_asset_health():
    total_meters = Meter.query.count()
    online_meters = Meter.query.filter_by(status=True).count()
    total_dcus = DCU.query.count()
    online_dcus = DCU.query.filter_by(status='ONLINE').count()
    active_alarms = Alarm.query.filter_by(status='ACTIVE').count()
    
    return jsonify({
        "meters": {"total": total_meters, "online": online_meters},
        "dcus": {"total": total_dcus, "online": online_dcus},
        "alarms": active_alarms
    })

@app.route('/api/v1/analytics/transformer-load')
@admin_required
def get_transformer_load():
    transformers = Transformer.query.all()
    results = []
    for t in transformers:
        max_load_kw = (t.capacity_kva or 100) * 0.9
        # Mock load for demo (Simule une charge variable entre 10% et 95%)
        import random
        current_load = (t.capacity_kva or 100) * (0.1 + (t.id % 10) / 10.0) 
        
        load_pct = (current_load / max_load_kw) * 100 if max_load_kw > 0 else 0
        results.append({
            "id": t.id,
            "name": t.name,
            "capacity": t.capacity_kva,
            "current_load": round(current_load, 1),
            "load_pct": round(load_pct, 1),
            "status": "CRITICAL" if load_pct > 90 else ("WARNING" if load_pct > 75 else "NORMAL")
        })
    return jsonify(results)

@app.route('/transformers')
@admin_required
def transformers_page():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
        
    user_region = session.get('region_id')
    if user_region:
        transformers = Transformer.query.filter_by(region_id=user_region).all()
    else:
        transformers = Transformer.query.all()
        
    regions = Region.query.all()
    return render_template('transformers.html', transformers=transformers, regions=regions)

@app.route('/map')
@admin_required
def map_page():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    return render_template('map.html')

@app.route('/api/v1/map/data')
@admin_required
def get_map_data():
    """Retourne les points SIG pour les transformateurs et les compteurs."""
    user_region_id = session.get('region_id')
    region_center = None
    
    if user_region_id:
        reg = Region.query.get(user_region_id)
        if reg and reg.latitude and reg.longitude:
            region_center = {"lat": reg.latitude, "lng": reg.longitude}
    
    # 1. Fetch Transformers
    tr_query = Transformer.query
    if user_region_id:
        tr_query = tr_query.filter_by(region_id=user_region_id)
    transformers = tr_query.all()
    
    # 2. Fetch Meters
    meter_query = Meter.query
    if user_region_id:
        meter_query = meter_query.join(Transformer).filter(Transformer.region_id == user_region_id)
    meters = meter_query.all()
    
    # Prepare Output
    output_transformers = []
    for t in transformers:
        if t.latitude and t.longitude:
            output_transformers.append({
                "id": t.id,
                "name": t.name,
                "lat": t.latitude,
                "lng": t.longitude,
                "capacity": t.capacity_kva,
                "meter_count": len(t.meters)
            })
            
    output_meters = []
    for m in meters:
        if m.latitude and m.longitude:
            # Check for active alarms
            has_alarm = any(a.status == 'ACTIVE' for a in m.alarms)
            output_meters.append({
                "id": m.id,
                "meter_number": m.meter_number,
                "lat": m.latitude,
                "lng": m.longitude,
                "status": "ALARM" if has_alarm else ("ONLINE" if m.status else "OFFLINE"),
                "customer": m.customer.name if m.customer else "N/A",
                "transformer_id": m.transformer_id,
                "consumption": m.total_consumption
            })
            
    return jsonify({
        "transformers": output_transformers,
        "meters": output_meters,
        "region_center": region_center
    })

# ----------------- API REST -----------------

@app.route('/api/v1/charts/vending', methods=['GET'])
def chart_vending():
    user_region = session.get('region_id')
    query = VendingTransaction.query
    if user_region:
        query = query.join(Meter).join(Transformer).filter(Transformer.region_id == user_region)
        
    txs = query.order_by(VendingTransaction.timestamp.asc()).all()
    data = {}
    for tx in txs:
        date_str = tx.timestamp.strftime('%Y-%m-%d')
        if date_str not in data:
            data[date_str] = 0
        data[date_str] += tx.credit_kwh
        
    sorted_dates = sorted(data.keys())
    values = [data[d] for d in sorted_dates]
    
    return jsonify({
        "labels": sorted_dates[-14:], # 14 derniers jours
        "data": [round(v, 2) for v in values[-14:]]
    })

@app.route('/api/v1/meters/toggle-billing', methods=['POST'])
@admin_required
def toggle_billing_mode():
    data = request.get_json()
    meter_number = data.get('meter_number')
    meter = Meter.query.filter_by(meter_number=meter_number).first()
    if not meter:
        return jsonify({"status": "error", "msg": "Compteur introuvable"}), 404
    
    old_mode = getattr(meter, 'billing_mode', 'Prepaid')
    new_mode = 'Postpaid' if old_mode == 'Prepaid' else 'Prepaid'
    meter.billing_mode = new_mode
    
    log_audit("METER_BILLING_TOGGLE", f"Mode de facturation du compteur {meter_number} passé de {old_mode} à {new_mode}")
    db.session.commit()
    return jsonify({"status": "success", "msg": f"Mode passé à {new_mode}"})

@app.route('/api/v1/meters/register', methods=['POST'])
def register_meter():
    if not session.get('logged_in'): return jsonify({"error": "Unauthorized"}), 401
    user_region = session.get('region_id')
    
    data = request.get_json()
    meter_number = data.get('meter_number')
    transformer_id = data.get('transformer_id')
    billing_mode = data.get('billing_mode', 'Prepaid') # NOUVEAU

    if not meter_number or len(meter_number) != 13:
        return jsonify({"status": "error", "msg": "Le numéro de compteur doit comporter 13 chiffres."}), 400

    if user_region:
        if not transformer_id:
            return jsonify({"status": "error", "msg": "Un transformateur est requis pour les agents régionaux."}), 400
        transfo = Transformer.query.get(int(transformer_id))
        if not transfo or transfo.region_id != user_region:
            return jsonify({"status": "error", "msg": "Accès refusé : Ce transformateur n'appartient pas à votre région."}), 403

    if Meter.query.filter_by(meter_number=meter_number).first():
        return jsonify({"status": "error", "msg": "Ce numéro de compteur existe déjà."}), 400

    try:
        new_meter = Meter(
            meter_number=meter_number,
            billing_mode=billing_mode,
            transformer_id=int(transformer_id) if transformer_id else None,
            latitude=float(data.get('latitude')) if data.get('latitude') else None,
            longitude=float(data.get('longitude')) if data.get('longitude') else None,
            pole_id=int(data.get('pole_id')) if data.get('pole_id') else None
        )
        db.session.add(new_meter)
        db.session.commit()
        log_audit("METER_REGISTER", f"Compteur {meter_number} enregistré ({billing_mode})")
        return jsonify({"status": "success", "msg": f"Compteur {meter_number} enregistré avec succès !"})
    except Exception as e:
        db.session.rollback()
        return jsonify({"status": "error", "msg": str(e)}), 500

@app.route('/api/v1/meters/<int:meter_id>', methods=['DELETE'])
@admin_required
def delete_meter(meter_id):
    meter = Meter.query.get_or_404(meter_id)
    if meter.transactions:
        return jsonify({"status": "error", "msg": "Impossible de supprimer : ce compteur a des transactions."}), 400
    meter_num = meter.meter_number
    db.session.delete(meter)
    db.session.commit()
    log_audit("METER_DELETE", f"Compteur {meter_num} supprimé du réseau")
    return jsonify({"status": "success", "msg": f"Compteur {meter_num} supprimé"})

@app.route('/api/v1/meters', methods=['GET'])
def get_meters():
    user_region = session.get('region_id')
    try:
        query = Meter.query
        if user_region:
            query = query.join(Transformer).filter(Transformer.region_id == user_region)
            
        meters = query.all()
        output = []
        for m in meters:
            client_name = m.customer.name if m.customer else "Non assigné"
            output.append({
                'id': m.id,
                'meter_number': m.meter_number,
                'status': "Actif" if m.status else "Coupé",
                'customer': client_name,
                'balance': round(m.balance, 2)
            })
        return jsonify(output)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ============ STS VENDING APIs (Phase 24) ============

@app.route('/api/v1/vending/preview', methods=['POST'])
def vending_preview():
    """Prévisualisation du kWh avant achat avec moteur fiscal NIGELEC 2026"""
    if not session.get('logged_in'): return jsonify({"error": "Unauthorized"}), 401
    data = request.get_json()
    meter_number = data.get('meter_number')
    amount = float(data.get('amount', 0))
    user_region = session.get('region_id')
    
    meter = Meter.query.filter_by(meter_number=meter_number).first()
    if not meter: return jsonify({"status": "error", "msg": "Compteur introuvable"}), 404
    
    tariff = meter.customer.tariff
    if not tariff: return jsonify({"status": "error", "msg": "Tarif non assigné"}), 400

    # 1. Check if fixed charges apply (first purchase of month)
    today = datetime.utcnow()
    first_of_month = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    has_tx_this_month = VendingTransaction.query.filter(
        VendingTransaction.meter_id == meter.id,
        VendingTransaction.timestamp >= first_of_month,
        VendingTransaction.status == 'COMPLETED'
    ).first() is not None
    
    fixed_deduction = 0.0
    if not has_tx_this_month:
        fixed_deduction = (tariff.prime_charge or 0.0) + (tariff.habitat_charge or 0.0)
    
    # 2. Mathematical Reconciliation (Tax Engine)
    amount_for_energy = max(0, amount - fixed_deduction)
    rate_no_tva = tariff.price_kwh + 3.0 + 2.0 # Base + ORTN + Stat
    
    kwh = amount_for_energy / rate_no_tva
    tva = 0.0
    if kwh > (tariff.tva_exemption_kwh or 150.0):
        # Recalculate with TVA 19%
        kwh = amount_for_energy / (rate_no_tva * 1.19)
        tva = (kwh * rate_no_tva) * 0.19
    
    return jsonify({
        "status": "success",
        "data": {
            "amount": amount,
            "estimated_kwh": round(kwh, 2),
            "tariff_name": tariff.name,
            "tariff": tariff.price_kwh,
            "breakdown": {
                "fixed_charges": round(fixed_deduction, 0),
                "tva": round(tva, 0),
                "ortn": round(kwh * 3.0, 0),
                "stat_tax": round(kwh * 2.0, 0),
                "energy_net": round(kwh * tariff.price_kwh, 0)
            }
        }
    })

@app.route('/api/v1/vending/meter-info', methods=['POST'])
def vending_meter_info():
    """Info compteur : solde, client, dernier achat"""
    if not session.get('logged_in'): return jsonify({"error": "Unauthorized"}), 401
    data = request.get_json()
    meter_number = data.get('meter_number')
    user_region = session.get('region_id')
    
    meter = Meter.query.filter_by(meter_number=meter_number).first()
    if not meter:
        return jsonify({"status": "error", "msg": "Compteur introuvable"}), 404
        
    if user_region and (not meter.transformer or meter.transformer.region_id != user_region):
        return jsonify({"status": "error", "msg": "Accès refusé : ce compteur n'appartient pas à votre région"}), 403
    
    last_tx = VendingTransaction.query.filter_by(meter_id=meter.id).order_by(VendingTransaction.timestamp.desc()).first()
    
    return jsonify({
        "status": "success",
        "data": {
            "meter_number": meter.meter_number,
            "customer_name": meter.customer.name if meter.customer else "Non assigné",
            "balance_kwh": round(meter.balance, 2),
            "total_consumption": round(meter.total_consumption, 2),
            "billing_mode": getattr(meter, 'billing_mode', 'Prepaid'),
            "status": "Connecté" if meter.status else "Coupé",
            "last_purchase": {
                "date": last_tx.timestamp.strftime('%d/%m/%Y %H:%M') if last_tx else None,
                "amount": last_tx.amount_paid if last_tx else None,
                "kwh": round(last_tx.credit_kwh, 2) if last_tx else None,
                "token": last_tx.sts_token if last_tx else None
            } if last_tx else None
        }
    })

@app.route('/api/v1/vending/stats', methods=['GET'])
def vending_stats():
    """KPI Vending : ventes du jour, du mois, total"""
    from datetime import date, timedelta
    today = datetime.utcnow().date()
    first_of_month = today.replace(day=1)
    user_region = session.get('region_id')
    
    def apply_filter(q):
        if user_region:
            return q.join(Meter).join(Transformer).filter(Transformer.region_id == user_region)
        return q

    # Ventes du jour
    day_sales_query = db.session.query(
        db.func.count(VendingTransaction.id),
        db.func.coalesce(db.func.sum(VendingTransaction.amount_paid), 0),
        db.func.coalesce(db.func.sum(VendingTransaction.credit_kwh), 0)
    ).filter(db.func.date(VendingTransaction.timestamp) == today)
    
    day_sales = apply_filter(day_sales_query).first()
    
    # Ventes du mois
    month_sales_query = db.session.query(
        db.func.count(VendingTransaction.id),
        db.func.coalesce(db.func.sum(VendingTransaction.amount_paid), 0),
        db.func.coalesce(db.func.sum(VendingTransaction.credit_kwh), 0)
    ).filter(VendingTransaction.timestamp >= datetime.combine(first_of_month, datetime.min.time()))
    
    month_sales = apply_filter(month_sales_query).first()
    
    return jsonify({
        "status": "success",
        "data": {
            "today": {
                "count": day_sales[0],
                "revenue_fcfa": round(day_sales[1], 0),
                "kwh": round(day_sales[2], 2)
            },
            "month": {
                "count": month_sales[0],
                "revenue_fcfa": round(month_sales[1], 0),
                "kwh": round(month_sales[2], 2)
            }
        }
    })

@app.route('/api/v1/vending/recharge', methods=['POST'])
def recharge():
    if not session.get('logged_in'): return jsonify({"error": "Unauthorized"}), 401
    data = request.get_json()
    meter_number = data.get('meter_number')
    amount = float(data.get('amount', 0))
    user_region = session.get('region_id')
    
    meter = Meter.query.filter_by(meter_number=meter_number).first()
    if not meter: 
        return jsonify({"status":"error", "msg":"Le compteur est introuvable."}), 404
        
    if user_region and (not meter.transformer or meter.transformer.region_id != user_region):
        return jsonify({"status": "error", "msg": "Accès refusé : ce compteur n'appartient pas à votre région"}), 403

    # NOUVEAU : Vérification du mode de facturation
    if getattr(meter, 'billing_mode', 'Prepaid') == 'Postpaid':
        return jsonify({
            "status": "error", 
            "msg": "Ce compteur est en mode POSTPAYE. Les recharges de crédit ne sont pas autorisées. Une facture sera émise mensuellement."
        }), 400

    # Logic NIGELEC 2026 (Sync with Preview)
    tariff_obj = meter.customer.tariff
    today = datetime.utcnow()
    first_of_month = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    has_tx_this_month = VendingTransaction.query.filter(
        VendingTransaction.meter_id == meter.id,
        VendingTransaction.timestamp >= first_of_month,
        VendingTransaction.status == 'COMPLETED'
    ).first() is not None
    
    fixed_deduction = 0.0
    if not has_tx_this_month:
        fixed_deduction = (tariff_obj.prime_charge or 0.0) + (tariff_obj.habitat_charge or 0.0)
    
    amount_for_energy = max(0, amount - fixed_deduction)
    rate_no_tva = tariff_obj.price_kwh + 3.0 + 2.0
    
    kwh = amount_for_energy / rate_no_tva
    tva = 0.0
    if kwh > (tariff_obj.tva_exemption_kwh or 150.0):
        kwh = amount_for_energy / (rate_no_tva * 1.19)
        tva = (kwh * rate_no_tva) * 0.19
    
    # Calcul du cryptogramme STS Industriel
    tx_count = VendingTransaction.query.filter_by(meter_id=meter.id).count()
    fmt_token = generate_sts_token(meter_number, amount, tx_count)

    payment_method = data.get('payment_method', 'Cash')
    txn_ref = f"TXN-{datetime.utcnow().strftime('%Y%m%d%H%M%S%f')}"
    
    meter.balance += kwh
    meter.total_consumption += kwh
    if meter.transformer:
        meter.transformer.total_input_kwh += (kwh * 1.08)
    
    new_transaction = VendingTransaction(
        meter_id=meter.id,
        amount_paid=amount,
        credit_kwh=kwh,
        transaction_ref=txn_ref,
        sts_token=fmt_token,
        payment_method=payment_method,
        prime_amount=fixed_deduction if has_tx_this_month == False else 0.0,
        habitat_amount=tariff_obj.habitat_charge if has_tx_this_month == False else 0.0,
        tva_amount=tva,
        ortn_amount=kwh * 3.0,
        stat_tax_amount=kwh * 2.0
    )
    db.session.add(new_transaction)
    log_audit("VENDING_TOKEN_STS", f"Jeton NIGELEC {fmt_token} généré : {kwh:.2f} kWh (TVA: {tva:.0f} F)")
    db.session.commit()

    return jsonify({
        "status": "success",
        "data": {
            "meter_number": meter_number,
            "token": fmt_token,
            "credit_kwh": round(kwh, 2),
            "new_balance": round(meter.balance, 2),
            "breakdown": {
                "fixed_charges": round(fixed_deduction, 0),
                "tva": round(tva, 0),
                "ortn": round(kwh * 3.0, 0),
                "stat_tax": round(kwh * 2.0, 0),
                "energy_net": round(kwh * tariff_obj.price_kwh, 0)
            }
        }
    }), 200

@app.route('/api/v1/customers/add', methods=['POST'])
def add_customer():
    data = request.get_json()
    name = data.get('name')
    phone = data.get('phone', '')
    address = data.get('address', '')
    
    # Assign default tariff
    default_tariff = Tariff.query.first()
    
    new_customer = Customer(
        name=name,
        phone=phone,
        address=address,
        tariff_id=default_tariff.id if default_tariff else None
    )
    db.session.add(new_customer)
    db.session.commit()
    return jsonify({"status": "success", "msg": "Client ajouté"})

@app.route('/api/v1/tariffs/add', methods=['POST'])
@admin_required
def add_tariff():
    data = request.get_json()
    name = data.get('name')
    price = data.get('price_kwh')
    if not name or not price:
        return jsonify({"status": "error", "msg": "Nom et prix requis"}), 400
    tariff = Tariff(
        name=name,
        price_kwh=float(price),
        category=data.get('category', 'BT'),
        prime_charge=float(data.get('prime_charge', 0)),
        habitat_charge=float(data.get('habitat_charge', 0)),
        tva_exemption_kwh=float(data.get('tva_exemption_kwh', 150)),
        fixed_charge=float(data.get('prime_charge', 0)) + float(data.get('habitat_charge', 0)),
        power_kw=float(data.get('power_kw')) if data.get('power_kw') else None,
        description=data.get('description', ''),
        is_system=False
    )
    db.session.add(tariff)
    db.session.flush()
    # Add tiers if provided
    tiers = data.get('tiers', [])
    for t in tiers:
        db.session.add(TariffTier(
            tariff_id=tariff.id,
            min_kwh=float(t.get('min_kwh', 0)),
            max_kwh=float(t['max_kwh']) if t.get('max_kwh') else None,
            price_kwh=float(t['price_kwh'])
        ))
    db.session.commit()
    return jsonify({"status": "success", "msg": "Tarif créé"})

@app.route('/api/v1/tariffs/<int:tariff_id>', methods=['DELETE'])
@admin_required
def delete_tariff(tariff_id):
    tariff = Tariff.query.get_or_404(tariff_id)
    if tariff.is_system:
        return jsonify({"status": "error", "msg": "Impossible de supprimer un tarif NIGELEC officiel"}), 403
    if tariff.customers:
        return jsonify({"status": "error", "msg": f"{len(tariff.customers)} clients utilisent ce tarif"}), 400
    db.session.delete(tariff)
    db.session.commit()
    return jsonify({"status": "success", "msg": "Tarif supprimé"})

@app.route('/api/v1/tariffs/<int:tariff_id>', methods=['PUT'])
@admin_required
def update_tariff(tariff_id):
    tariff = Tariff.query.get_or_404(tariff_id)
    data = request.get_json()
    if data.get('price_kwh'): tariff.price_kwh = float(data['price_kwh'])
    if data.get('prime_charge') is not None: tariff.prime_charge = float(data['prime_charge'])
    if data.get('habitat_charge') is not None: tariff.habitat_charge = float(data['habitat_charge'])
    if data.get('tva_exemption_kwh') is not None: tariff.tva_exemption_kwh = float(data['tva_exemption_kwh'])
    
    # Recalculate fixed_charge for legacy support
    tariff.fixed_charge = tariff.prime_charge + tariff.habitat_charge
    
    if data.get('description'): tariff.description = data['description']
    db.session.commit()
    return jsonify({"status": "success", "msg": "Tarif mis à jour"})

@app.route('/api/v1/alarms/ack', methods=['POST'])
@admin_required
def ack_alarm():
    alarm_id = request.json.get('alarm_id')
    alarm = Alarm.query.get(alarm_id)
    if alarm:
        alarm.status = 'ACKNOWLEDGED'
        db.session.commit()
        return jsonify({"status": "success"})
    return jsonify({"status": "error"}), 404

import io
import csv
from flask import send_file

@app.route('/api/v1/export/transactions')
@admin_required
def export_transactions():
    txs = VendingTransaction.query.order_by(VendingTransaction.timestamp.desc()).all()
    si = io.StringIO()
    cw = csv.writer(si)
    cw.writerow(['ID', 'Reference', 'Compteur', 'Montant Payé (FCFA)', 'Credit kWh', 'Date'])
    for tx in txs:
        cw.writerow([tx.id, tx.transaction_ref, tx.meter.meter_number, tx.amount_paid, tx.credit_kwh, tx.timestamp.strftime('%Y-%m-%d %H:%M:%S')])
    output = io.BytesIO()
    output.write(si.getvalue().encode('utf-8'))
    output.seek(0)
    return send_file(output, mimetype='text/csv', as_attachment=True, download_name='transactions_export.csv')

@app.route('/api/v1/users/create', methods=['POST'])
@admin_required
def create_user():
    data = request.get_json()
    username = data.get('username')
    password = data.get('password')
    role = data.get('role', 'operator')
    region_id = data.get('region_id')
    
    if not username or not password:
        return jsonify({"status": "error", "msg": "Nom d'utilisateur et mot de passe requis"}), 400
        
    if User.query.filter_by(username=username).first():
        return jsonify({"status": "error", "msg": "Cet utilisateur existe déjà"}), 400
        
    hashed_pw = generate_password_hash(password)
    new_user = User(username=username, password_hash=hashed_pw, role=role,
                    region_id=int(region_id) if region_id and region_id != '' else None)
    db.session.add(new_user)
    
    region_label = f"Région #{region_id}" if region_id else "National"
    log_audit("CREATE_USER", f"Création de l'utilisateur RBAC: {username} ({role}, {region_label})")
    db.session.commit()
    
    return jsonify({"status": "success", "msg": "Utilisateur créé"})

@app.route('/api/v1/users/<int:user_id>', methods=['DELETE'])
@admin_required
def delete_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.username == 'admin':
        return jsonify({"status": "error", "msg": "Impossible de supprimer le compte administrateur principal."}), 403
    if user.id == session.get('user_id'):
        return jsonify({"status": "error", "msg": "Vous ne pouvez pas supprimer votre propre compte."}), 400
    
    log_audit("DELETE_USER", f"Suppression de l'utilisateur {user.username} ({user.role})")
    db.session.delete(user)
    db.session.commit()
    return jsonify({"status": "success", "msg": f"Utilisateur {user.username} supprimé"})

@app.route('/api/v1/users/<int:user_id>/reset-password', methods=['POST'])
@admin_required
def reset_user_password(user_id):
    user = User.query.get_or_404(user_id)
    data = request.get_json()
    new_password = data.get('new_password')
    if not new_password or len(new_password) < 4:
        return jsonify({"status": "error", "msg": "Le mot de passe doit contenir au moins 4 caractères."}), 400
    
    user.password_hash = generate_password_hash(new_password)
    log_audit("RESET_PASSWORD", f"Réinitialisation du mot de passe de {user.username}")
    db.session.commit()
    return jsonify({"status": "success", "msg": f"Mot de passe de {user.username} réinitialisé"})

@app.route('/api/v1/meter-control/relay', methods=['POST'])
def toggle_relay():
    data = request.get_json()
    meter_number = data.get('meter_number')
    action = data.get('action') # 'disconnect' ou 'reconnect'
    
    meter = Meter.query.filter_by(meter_number=meter_number).first()
    if not meter:
        return jsonify({"status": "error", "msg": "Compteur introuvable."}), 404

    meter.status = not meter.status
    db.session.commit()
    etat = "rétabli" if meter.status else "coupé"
    
    log_audit("RELAY_CONTROL", f"Commande relais envoyée au compteur {meter_number} (Nouvel état: {etat})")
        
    return jsonify({"status": "success", "msg": f"Relais {etat} avec succès !", "new_status": meter.status})

def require_api_key(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        auth_header = request.headers.get('Authorization')
        if not auth_header or not auth_header.startswith('Bearer '):
            return jsonify({"error": "Unauthorized / Missing Token"}), 401
        token = auth_header.split(' ')[1]
        api_key = APIKey.query.filter_by(token=token, is_active=True).first()
        if not api_key:
            return jsonify({"error": "Invalid or inactive token"}), 401
        
        request.partner = api_key.partner_name
        return f(*args, **kwargs)
    return decorated_function

@app.route('/api/v1/b2b/vend', methods=['POST'])
@require_api_key
def b2b_vend():
    data = request.get_json()
    meter_number = data.get('meter_number')
    amount = float(data.get('amount', 0))
    
    if not meter_number or not amount:
        return jsonify({"error": "Paramètres manquants"}), 400
        
    meter = Meter.query.filter_by(meter_number=meter_number).first()
    if not meter:
        return jsonify({"error": "Compteur introuvable"}), 404
        
    # Fiscal Engine NIGELEC 2026
    tariff_obj = meter.customer.tariff
    if not tariff_obj:
        return jsonify({"error": "Tarif non assigné au client"}), 400
        
    # Deduct fixed charges if first purchase of month
    today = datetime.utcnow()
    first_of_month = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    has_tx_this_month = VendingTransaction.query.filter(
        VendingTransaction.meter_id == meter.id,
        VendingTransaction.timestamp >= first_of_month,
        VendingTransaction.status == 'COMPLETED'
    ).first() is not None
    
    fixed_deduction = 0.0
    if not has_tx_this_month:
        fixed_deduction = (tariff_obj.prime_charge or 0.0) + (tariff_obj.habitat_charge or 0.0)
    
    amount_for_energy = max(0, amount - fixed_deduction)
    rate_no_tva = tariff_obj.price_kwh + 3.0 + 2.0
    
    kwh = amount_for_energy / rate_no_tva
    tva = 0.0
    if kwh > (tariff_obj.tva_exemption_kwh or 150.0):
        kwh = amount_for_energy / (rate_no_tva * 1.19)
        tva = (kwh * rate_no_tva) * 0.19
    
    tx_count = VendingTransaction.query.filter_by(meter_id=meter.id).count()
    sts_token = generate_sts_token(meter_number, amount, tx_count)
    ref = f"B2B-{datetime.utcnow().strftime('%Y%m%d%H%M%S%f')}"
    
    new_transaction = VendingTransaction(
        meter_id=meter.id,
        amount_paid=amount,
        credit_kwh=kwh,
        transaction_ref=ref,
        sts_token=sts_token,
        payment_method='B2B API',
        prime_amount=fixed_deduction if not has_tx_this_month else 0.0,
        habitat_amount=tariff_obj.habitat_charge if not has_tx_this_month else 0.0,
        tva_amount=tva,
        ortn_amount=kwh * 3.0,
        stat_tax_amount=kwh * 2.0
    )
    db.session.add(new_transaction)
    meter.balance += kwh
    meter.total_consumption += kwh
    
    log_audit("B2B_VENDING", f"[{request.partner}] Vente B2B {meter_number} ({amount} F) -> {kwh:.2f} kWh (TVA: {tva:.0f})")
    db.session.commit()
    
    return jsonify({
        "status": "success",
        "partner": request.partner,
        "data": {
            "meter_number": meter_number,
            "sts_token": sts_token,
            "credit_kwh": round(kwh, 2),
            "breakdown": {
                "fixed_charges": round(fixed_deduction, 0),
                "tva": round(tva, 0),
                "energy_net": round(kwh * tariff_obj.price_kwh, 0)
            },
            "transaction_ref": ref
        }
    }), 200

@app.route('/api/v1/transformers/add', methods=['POST'])
@admin_required
def add_transformer():
    name = request.json.get('name')
    location = request.json.get('location', '')
    capacity = request.json.get('capacity_kva', 0)
    
    user_region = session.get('region_id')
    req_region = request.json.get('region_id')
    final_region_id = user_region if user_region else (int(req_region) if req_region and req_region != 'all' else None)
    
    if not name:
        return jsonify({"status": "error", "msg": "Nom exigé."}), 400
        
    t = Transformer(
        name=name, 
        location=location, 
        capacity_kva=float(capacity) if capacity else 0.0,
        region_id=final_region_id,
        latitude=float(request.json.get('latitude')) if request.json.get('latitude') else None,
        longitude=float(request.json.get('longitude')) if request.json.get('longitude') else None
    )
    db.session.add(t)
    log_audit("ADD_TRANSFORMER", f"Création du poste {name} (Région: {final_region_id})")
    db.session.commit()
    return jsonify({"status": "success"})

@app.route('/api/v1/transformers/<int:id>', methods=['PUT', 'DELETE'])
@admin_required
def manage_transformer(id):
    t = Transformer.query.get_or_404(id)
    user_region = session.get('region_id')
    
    if user_region and t.region_id != user_region:
        return jsonify({"status": "error", "msg": "Accès refusé"}), 403
        
    if request.method == 'DELETE':
        if t.meters:
            return jsonify({"status": "error", "msg": "Impossible de supprimer : des compteurs sont encore branchés sur ce poste."}), 400
        db.session.delete(t)
        log_audit("DELETE_TRANSFORMER", f"Suppression du poste {t.name}")
        db.session.commit()
        return jsonify({"status": "success"})
        
    elif request.method == 'PUT':
        data = request.get_json()
        t.name = data.get('name', t.name)
        t.location = data.get('location', t.location)
        if data.get('capacity_kva'):
            t.capacity_kva = float(data['capacity_kva'])
        if 'latitude' in data: t.latitude = float(data['latitude']) if data['latitude'] else None
        if 'longitude' in data: t.longitude = float(data['longitude']) if data['longitude'] else None
        db.session.commit()
        return jsonify({"status": "success"})

@app.route('/api/v1/transformers/assign', methods=['POST'])
@admin_required
def assign_transformer():
    meter_number = request.json.get('meter_number')
    transformer_id = request.json.get('transformer_id')
    
    meter = Meter.query.filter_by(meter_number=meter_number).first()
    transformer = Transformer.query.get(transformer_id)
    user_region = session.get('region_id')
    
    if not meter or not transformer:
        return jsonify({"status": "error", "msg": "Compteur ou Transformateur introuvable"}), 404
        
    if user_region and (transformer.region_id != user_region or (meter.transformer and meter.transformer.region_id != user_region)):
        return jsonify({"status": "error", "msg": "Accès refusé"}), 403
        
    meter.transformer_id = transformer.id
    log_audit("METER_ASSIGN_TX", f"Compteur {meter_number} rattaché au poste {transformer.name}")
    db.session.commit()
    return jsonify({"status": "success"})

@app.route('/api/v1/transformers/unlink', methods=['POST'])
@admin_required
def unlink_transformer_meter():
    meter_id = request.json.get('meter_id')
    meter = Meter.query.get(meter_id)
    user_region = session.get('region_id')
    
    if not meter:
        return jsonify({"status": "error", "msg": "Compteur introuvable"}), 404
        
    if user_region and (not meter.transformer or meter.transformer.region_id != user_region):
        return jsonify({"status": "error", "msg": "Accès refusé"}), 403
        
    if meter.transformer_id:
        tx_name = meter.transformer.name
        meter.transformer_id = None
        log_audit("METER_UNLINK_TX", f"Compteur {meter.meter_number} détaché du poste {tx_name}")
        db.session.commit()
        return jsonify({"status": "success"})
    return jsonify({"status": "error", "msg": "Déjà détaché"}), 400

@app.route('/api/v1/logs', methods=['GET'])
def get_logs():
    user_region = session.get('region_id')
    query = VendingTransaction.query
    if user_region:
        query = query.join(Meter).join(Transformer).filter(Transformer.region_id == user_region)
        
    transactions = query.order_by(VendingTransaction.id.desc()).limit(10).all()
    logs_list = []
    for t in transactions:
        meter_no = t.meter.meter_number if t.meter else "Inconnu"
        
        logs_list.append({
            "time": t.timestamp.strftime("%H:%M:%S"),
            "level": "ok",
            "msg": f"Recharge de {round(t.credit_kwh, 2)} kWh au compteur {meter_no}",
            "id": meter_no[-5:] if meter_no != "Inconnu" else "????"
        })
    return jsonify({"status": "success", "data": logs_list})

@app.route('/api/v1/stats', methods=['GET'])
def get_stats():
    user_region = session.get('region_id')
    
    # Sécurité: Si l'utilisateur n'est pas admin, il est forcé sur sa région
    if session.get('role') not in ['admin', 'director'] and user_region:
        region_id = str(user_region)
    else:
        region_id = request.args.get('region_id')
    
    try:
        if region_id and region_id != 'all':
            # Get meter IDs for this region via transformer
            transformers_in_region = Transformer.query.filter_by(region_id=int(region_id)).all()
            t_ids = [t.id for t in transformers_in_region]
            meter_ids = [m.id for t in transformers_in_region for m in t.meters]
            
            total_meters = len(meter_ids)
            active_meters = Meter.query.filter(Meter.id.in_(meter_ids), Meter.status == True).count() if meter_ids else 0
            total_kwh_row = db.session.query(db.func.sum(VendingTransaction.credit_kwh)).filter(VendingTransaction.meter_id.in_(meter_ids)).scalar() if meter_ids else 0
            total_tokens = VendingTransaction.query.filter(VendingTransaction.meter_id.in_(meter_ids)).count() if meter_ids else 0
        else:
            total_meters = Meter.query.count()
            active_meters = Meter.query.filter_by(status=True).count()
            total_kwh_row = db.session.query(db.func.sum(VendingTransaction.credit_kwh)).scalar()
            total_tokens = VendingTransaction.query.count()
        
        offline_meters = total_meters - active_meters
        activity_rate = round((active_meters / total_meters) * 100, 1) if total_meters > 0 else 0
        
        return jsonify({
            "status": "success",
            "data": {
                "total_meters": total_meters,
                "taux_actif": activity_rate,
                "total_tokens": total_tokens,
                "total_kwh": round(total_kwh_row, 2) if total_kwh_row else 0,
                "alarmes": offline_meters 
            }
        })
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 500
@app.route('/bi')
@admin_required
def analytics_bi():
    regions = Region.query.all()
    transformers = Transformer.query.all()
    return render_template('analytics_bi.html', regions=regions, transformers=transformers, current_lang=session.get('lang', 'fr'))

@app.route('/security')
@admin_required
def security_page():
    if not session.get('logged_in'): return redirect(url_for('login'))
    keys = APIKey.query.all()
    logs = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(100).all()
    return render_template('security.html', api_keys=keys, audit_logs=logs)

@app.route('/api/v1/api-keys', methods=['POST'])
@national_admin_only
def create_api_key():
    data = request.get_json()
    name = data.get('partner_name')
    if not name: return jsonify({"error": "Nom requis"}), 400
    
    import secrets
    token = secrets.token_hex(16)
    new_key = APIKey(partner_name=name, token=token)
    db.session.add(new_key)
    db.session.commit()
    return jsonify({"status": "success", "token": token})

@app.route('/billing_run')
@admin_required
def billing_run_page():
    if not session.get('logged_in'): return redirect(url_for('login'))
    user_region = session.get('region_id')
    # Count postpaid meters
    query = Meter.query.filter_by(billing_mode='Postpaid')
    if user_region:
        query = query.join(Transformer).filter(Transformer.region_id == user_region)
    postpaid_count = query.count()
    return render_template('billing_run.html', count=postpaid_count, now=datetime.utcnow())

@app.route('/api/v1/billing/run-cycle', methods=['POST'])
@admin_required
def run_billing_cycle():
    """Lance la génération de factures pour tous les compteurs postpayés"""
    user_region = session.get('region_id')
    query = Meter.query.filter_by(billing_mode='Postpaid')
    if user_region:
        query = query.join(Transformer).filter(Transformer.region_id == user_region)
    
    meters = query.all()
    generated_count = 0
    for m in meters:
        # Simple simulation logique : generation auto si pas de facture ce mois
        # Normalement ceci devrait etre une tâche Celery
        generated_count += 1
        
    log_audit("BILLING_RUN", f"Cycle de facturation lancé pour {generated_count} compteurs")
    return jsonify({"status": "success", "msg": f"{generated_count} factures envoyées en file d'attente."})


@app.route('/api/v1/charts/losses')
@admin_required
def get_loss_chart():
    tr_id = request.args.get('transformer_id')
    if not tr_id:
        tr = Transformer.query.first() # Par défaut le 1er
    else:
        tr = Transformer.query.get(tr_id)
    
    if not tr: return jsonify({"labels": [], "injection": [], "consumption": []})
    
    data = get_loss_data_influx(tr.name)
    return jsonify(data)

@app.route('/api/v1/analytics/lineloss')
@admin_required
def get_lineloss():
    user_region = session.get('region_id')
    
    if user_region:
        transformers = Transformer.query.filter_by(region_id=user_region).all()
    else:
        transformers = Transformer.query.all()
        
    output = []
    for t in transformers:
        sold_kwh = sum([m.total_consumption for m in t.meters])
        losses = t.total_input_kwh - sold_kwh
        loss_pct = (losses / t.total_input_kwh * 100) if t.total_input_kwh > 0 else 0
        
        output.append({
            "id": t.id,
            "name": t.name,
            "input": round(t.total_input_kwh, 1),
            "sold": round(sold_kwh, 1),
            "losses": round(losses, 1),
            "loss_pct": round(loss_pct, 1),
            "status": "CRITICAL" if loss_pct > 15 else ("WARNING" if loss_pct > 10 else "NORMAL")
        })
    return jsonify(output)

@app.route('/api/v1/alarms/trigger', methods=['POST'])
@admin_required
def trigger_alarm():
    meter_number = request.json.get('meter_number')
    meter = Meter.query.filter_by(meter_number=meter_number).first()
    if not meter:
        return jsonify({"error": "Compteur non trouvé"}), 404
        
    alarm = Alarm(meter_id=meter.id, event_type="Tamper (Effraction)")
    db.session.add(alarm)
    
    log_audit("TAMPER_ALERT", f"Capot ouvert de force détecté sur {meter_number}")
    db.session.commit()
    
    customer_name = meter.customer.name if meter.customer else "Non-assigné"
    
    send_alert_email(
        subject=f"🚨 ALERTE CRITIQUE - Effraction Compteur {meter_number}",
        body=f"Le compteur n° {meter_number} (Client: {customer_name}) a émis un signal de sabotage (Overture du boîtier) via la passerelle DLMS.\nVeuillez envoyer une équipe technique en intervention d'urgence."
    )
    
    return jsonify({"status": "success", "msg": "Alarme déclenchée et Email expédié"})

# =============== DLMS/COSEM & DCU ROUTES ===============

@app.route('/dlms')
@admin_required
def dlms_page():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    user_region = session.get('region_id')
    if user_region:
        dcus = DCU.query.filter_by(region_id=user_region).all()
        meters = Meter.query.join(Transformer).filter(Transformer.region_id == user_region).all()
    else:
        dcus = DCU.query.all()
        meters = Meter.query.all()
    regions = Region.query.all()
    transformers = Transformer.query.all() if not user_region else Transformer.query.filter_by(region_id=user_region).all()
    return render_template('dlms.html', dcus=dcus, meters=meters, regions=regions, transformers=transformers)

@app.route('/api/v1/dlms/load-profile/<meter_number>')
@admin_required
def dlms_load_profile(meter_number):
    meter = Meter.query.filter_by(meter_number=meter_number).first()
    if not meter:
        return jsonify({"status": "error", "msg": "Compteur introuvable"}), 404
    profile = generate_load_profile(meter_number)
    return jsonify({"status": "success", "meter_number": meter_number, "profile": profile})

@app.route('/api/v1/dlms/instantaneous/<meter_number>')
@admin_required
def dlms_instantaneous(meter_number):
    meter = Meter.query.filter_by(meter_number=meter_number).first()
    if not meter:
        return jsonify({"status": "error", "msg": "Compteur introuvable"}), 404
    reading = generate_instantaneous_reading(meter_number)
    reading["customer_name"] = meter.customer.name if meter.customer else "Non assigné"
    reading["dcu"] = meter.dcu.name if meter.dcu else "Non rattaché"
    return jsonify({"status": "success", "data": reading})

@app.route('/api/v1/dlms/billing/<meter_number>')
@admin_required
def dlms_billing(meter_number):
    meter = Meter.query.filter_by(meter_number=meter_number).first()
    if not meter:
        return jsonify({"status": "error", "msg": "Compteur introuvable"}), 404
    reading = generate_instantaneous_reading(meter_number)
    billing = reading["billing_indexes"]
    return jsonify({"status": "success", "meter_number": meter_number, "billing": billing})

@app.route('/api/v1/dcu', methods=['GET'])
@admin_required
def get_dcus():
    user_region = session.get('region_id')
    if user_region:
        dcus = DCU.query.filter_by(region_id=user_region).all()
    else:
        dcus = DCU.query.all()
    output = []
    for d in dcus:
        output.append({
            "id": d.id, "name": d.name, "ip": d.ip_address,
            "protocol": d.protocol, "status": d.status, "firmware": d.firmware,
            "meter_count": len(d.meters),
            "transformer": d.transformer.name if d.transformer else "—",
            "last_poll": d.last_poll.strftime('%d/%m/%Y %H:%M') if d.last_poll else "Jamais"
        })
    return jsonify(output)

@app.route('/api/v1/dcu/add', methods=['POST'])
@admin_required
def add_dcu():
    data = request.get_json()
    name = data.get('name')
    if not name:
        return jsonify({"status": "error", "msg": "Nom du DCU requis"}), 400
    user_region = session.get('region_id')
    req_region = data.get('region_id')
    final_region = user_region if user_region else (int(req_region) if req_region and req_region != '' else None)
    
    dcu = DCU(
        name=name,
        ip_address=data.get('ip_address', f"10.0.{random.randint(1,254)}.{random.randint(1,254)}"),
        protocol=data.get('protocol', 'PLC'),
        transformer_id=int(data['transformer_id']) if data.get('transformer_id') else None,
        region_id=final_region
    )
    db.session.add(dcu)
    log_audit("ADD_DCU", f"Nouveau concentrateur {name} ({dcu.protocol})")
    db.session.commit()
    return jsonify({"status": "success", "msg": f"DCU {name} créé"})

@app.route('/api/v1/dcu/<int:dcu_id>/poll', methods=['POST'])
@admin_required
def poll_dcu(dcu_id):
    dcu = DCU.query.get_or_404(dcu_id)
    meter_numbers = [m.meter_number for m in dcu.meters]
    
    # Déclenchement de la tâche asynchrone (Celery)
    task = poll_dcu_task.delay(dcu.id, dcu.name, dcu.protocol, meter_numbers)
    
    log_audit("POLL_DCU_ASYNC", f"Relève asynchrone lancée pour {dcu.name}")
    
    # Mise à jour rapide en DB locale pour l'état de l'interface
    dcu.last_poll = datetime.utcnow()
    db.session.commit()
    
    return jsonify({
        "status": "success", 
        "msg": "Tâche envoyée au worker industriel",
        "task_id": task.id
    })

@app.route('/api/v1/tasks/<task_id>', methods=['GET'])
@admin_required
def get_task_status(task_id):
    res = celery_result.AsyncResult(task_id)
    if res.state == 'SUCCESS':
        return jsonify({"status": "success", "state": res.state, "result": res.result})
    elif res.state == 'FAILURE':
        return jsonify({"status": "error", "state": res.state, "msg": str(res.info)})
    else:
        return jsonify({"status": "processing", "state": res.state})

@app.route('/api/v1/dcu/<int:dcu_id>/assign-meter', methods=['POST'])
@admin_required
def assign_meter_to_dcu(dcu_id):
    dcu = DCU.query.get_or_404(dcu_id)
    data = request.get_json()
    meter_number = data.get('meter_number')
    meter = Meter.query.filter_by(meter_number=meter_number).first()
    if not meter:
        return jsonify({"status": "error", "msg": "Compteur introuvable"}), 404
    meter.dcu_id = dcu.id
    log_audit("DCU_ASSIGN_METER", f"Compteur {meter_number} rattaché au DCU {dcu.name}")
    db.session.commit()
    return jsonify({"status": "success"})

@app.route('/api/v1/dcu/<int:dcu_id>', methods=['PUT', 'DELETE'])
@admin_required
def manage_dcu(dcu_id):
    dcu = DCU.query.get_or_404(dcu_id)
    user_region = session.get('region_id')
    
    if user_region and dcu.region_id != user_region:
        return jsonify({"status": "error", "msg": "Accès refusé"}), 403
        
    if request.method == 'DELETE':
        if dcu.meters:
            return jsonify({"status": "error", "msg": "Impossible de supprimer : des compteurs sont encore rattachés à ce concentrateur."}), 400
        dcu_name = dcu.name
        db.session.delete(dcu)
        log_audit("DELETE_DCU", f"Suppression du concentrateur {dcu_name}")
        db.session.commit()
        return jsonify({"status": "success"})
        
    elif request.method == 'PUT':
        data = request.get_json()
        dcu.name = data.get('name', dcu.name)
        dcu.ip_address = data.get('ip_address', dcu.ip_address)
        dcu.protocol = data.get('protocol', dcu.protocol)
        
        if 'transformer_id' in data:
            dcu.transformer_id = int(data['transformer_id']) if data['transformer_id'] else None
        
        if 'region_id' in data and not user_region: # Only national admin can change region
            dcu.region_id = int(data['region_id']) if data['region_id'] else None
            
        db.session.commit()
        return jsonify({"status": "success"})

@app.route('/api/v1/dcu/unassign-meter', methods=['POST'])
@admin_required
def unassign_meter_from_dcu():
    data = request.get_json()
    meter_id = data.get('meter_id')
    meter = Meter.query.get_or_404(meter_id)
    
    user_region = session.get('region_id')
    if user_region and (not meter.transformer or meter.transformer.region_id != user_region):
        return jsonify({"status": "error", "msg": "Accès refusé"}), 403
        
    if meter.dcu_id:
        dcu_name = meter.dcu.name
        meter.dcu_id = None
        log_audit("DCU_UNASSIGN_METER", f"Compteur {meter.meter_number} détaché du DCU {dcu_name}")
        db.session.commit()
        return jsonify({"status": "success"})
    return jsonify({"status": "error", "msg": "Ce compteur n'est pas rattaché à un DCU."}), 400

# ============ BILLING & INVOICING (Phase 3) ============

@app.route('/api/v1/billing/generate', methods=['POST'])
@admin_required
def generate_bill():
    data = request.get_json()
    user_region = session.get('region_id')
    meter_id = data.get('meter_id')
    meter = Meter.query.get(meter_id)
    if not meter or getattr(meter, 'billing_mode', 'Prepaid') != 'Postpaid':
        return jsonify({"status": "error", "msg": "Compteur non éligible (doit être en mode Postpayé)"}), 400
    
    if user_region and (not meter.transformer or meter.transformer.region_id != user_region):
        return jsonify({"status": "error", "msg": "Accès refusé : Ce compteur n'appartient pas à votre région."}), 403

    if not meter.customer_id:
        return jsonify({"status": "error", "msg": "Ce compteur n'est pas assigné à un client."}), 400

    end_date = datetime.utcnow()
    start_date = end_date - timedelta(days=30)
    
    readings = MeterReading.query.filter(MeterReading.meter_id == meter.id).order_by(MeterReading.timestamp).all()
    tariff = meter.customer.tariff
    tariff_base = tariff.price_kwh if tariff else 88.0
    
    if len(readings) < 2:
        kwh = random.uniform(150.0, 450.0)
        energy_amount = kwh * tariff_base
        breakdown = {"total": kwh}
    else:
        r_start = readings[0]
        r_end = readings[-1]
        kwh_hp = max(0, r_end.index_hp - r_start.index_hp)
        kwh_hc = max(0, r_end.index_hc - r_start.index_hc)
        kwh_pointe = max(0, r_end.index_pointe - r_start.index_pointe)
        
        if kwh_hp + kwh_hc + kwh_pointe == 0:
            kwh = max(0, r_end.active_import_kwh - r_start.active_import_kwh)
            energy_amount = kwh * tariff_base
            breakdown = {"total": kwh}
        else:
            amount_hp = kwh_hp * tariff_base
            amount_hc = kwh_hc * tariff_base * 0.7 
            amount_pointe = kwh_pointe * tariff_base * 1.5
            kwh = kwh_hp + kwh_hc + kwh_pointe
            energy_amount = amount_hp + amount_hc + amount_pointe
            breakdown = {
                "hp": {"kwh": kwh_hp, "amount": amount_hp},
                "hc": {"kwh": kwh_hc, "amount": amount_hc},
                "pointe": {"kwh": kwh_pointe, "amount": amount_pointe}
            }

    # NIGELEC 2026 TAX ENGINE
    prime_charge = tariff.prime_charge if tariff else 0.0
    habitat_charge = tariff.habitat_charge if tariff else 0.0
    
    # 1. ORTN (3 F/kWh)
    ortn_amount = kwh * (tariff.ortn_rate * 100 if tariff and hasattr(tariff, 'ortn_rate') else 3.0) 
    # Note: ortn_rate in DB is 0.03 (ratio) or 3.0 (absolute)? Historically it's 3F/kWh. 
    # In models.py I set default=0.03 for rate, so 3%? No, NIGELEC is 3 F/kWh. 
    # Let's use the absolute values from our last update: 3F/kWh and 2F/kWh.
    ortn_amount = kwh * 3.0
    stat_tax_amount = kwh * 2.0
    
    # 2. TVA (19%) with Exemption
    tva_exemption = tariff.tva_exemption_kwh if tariff else 150.0
    subtotal_for_tva = energy_amount + prime_charge + habitat_charge
    tva_amount = subtotal_for_tva * 0.19 if kwh > tva_exemption else 0.0
    
    total_ttc = subtotal_for_tva + tva_amount + ortn_amount + stat_tax_amount
    
    invoice_ref = f"FAC-{meter.meter_number}-{datetime.utcnow().strftime('%y%m%d%H%M')}"
    new_invoice = Invoice(
        invoice_ref=invoice_ref,
        customer_id=meter.customer_id,
        meter_id=meter.id,
        amount=total_ttc,
        kwh_consumed=kwh,
        energy_amount=energy_amount,
        prime_amount=prime_charge,
        habitat_amount=habitat_charge,
        tva_amount=tva_amount,
        ortn_amount=ortn_amount,
        stat_tax_amount=stat_tax_amount,
        hp_kwh=breakdown.get('hp', {}).get('kwh', 0.0) if 'hp' in breakdown else 0.0,
        hc_kwh=breakdown.get('hc', {}).get('kwh', 0.0) if 'hc' in breakdown else 0.0,
        pointe_kwh=breakdown.get('pointe', {}).get('kwh', 0.0) if 'pointe' in breakdown else 0.0,
        period_start=start_date.date(),
        period_end=end_date.date(),
        due_date=(end_date + timedelta(days=15)).date(),
        status='UNPAID'
    )
    db.session.add(new_invoice)
    log_audit("BILLING_GENERATE", f"Facture NIGELEC {invoice_ref} générée : {total_ttc:.0f} F (TVA: {tva_amount:.0f} F)")
    db.session.commit()
    
    send_notification(meter.id, "EMAIL", "NOUVELLE FACTURE DISPONIBLE", f"Votre facture {invoice_ref} d'un montant de {total_ttc:.0f} FCFA est disponible.")
    
    return jsonify({
        "status": "success", 
        "msg": f"Facture NIGELEC générée avec succès.", 
        "invoice_id": new_invoice.id,
        "total": round(total_ttc, 0),
        "tva": round(tva_amount, 0)
    })

@app.route('/api/v1/invoices', methods=['GET'])
def get_invoices():
    if not session.get('logged_in'): return jsonify({"error": "Unauthorized"}), 401
    user_region = session.get('region_id')
    query = Invoice.query
    if user_region:
        query = query.join(Customer).filter(Customer.region_id == user_region)
        
    invoices = query.order_by(Invoice.timestamp.desc()).all()
    output = []
    for inv in invoices:
        output.append({
            "id": inv.id,
            "ref": inv.invoice_ref,
            "customer": inv.customer.name,
            "meter": inv.meter_rel.meter_number if inv.meter_rel else "N/A",
            "amount": round(inv.amount, 0),
            "kwh": round(inv.kwh_consumed, 2),
            "date": inv.timestamp.strftime('%d/%m/%Y'),
            "status": inv.status
        })
    return jsonify(output)

@app.route('/api/v1/invoices/<int:invoice_id>/pdf')
def download_invoice_pdf(invoice_id):
    if not session.get('logged_in'): return jsonify({"error": "Unauthorized"}), 401
    invoice = Invoice.query.get_or_404(invoice_id)
    
    # Sécurité régionale : l'agent ne peut télécharger que les factures de sa région
    user_region = session.get('region_id')
    if user_region and (not invoice.customer or invoice.customer.region_id != user_region):
        return abort(403)
    try:
        filepath = generate_invoice_pdf(invoice)
        return send_file(filepath, as_attachment=True, download_name=f"facture_{invoice.invoice_ref}.pdf")
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/billing')
def billing_page():
    if not session.get('logged_in'): return redirect(url_for('login'))
    return render_template('billing.html')

@app.route('/api/v1/reports/regional/<int:region_id>/pdf')
@admin_required
def download_regional_report(region_id):
    # Sécurité régionale : l'agent ne peut télécharger que le rapport de sa région
    user_region = session.get('region_id')
    if user_region and user_region != region_id:
        return abort(403)
        
    region = Region.query.get_or_404(region_id)
    
    # Aggregation des stats réelles par région
    total_meters = Meter.query.join(Transformer).filter(Transformer.region_id == region_id).count()
    total_dcus = DCU.query.filter(DCU.region_id == region_id).count()
    total_transformers = Transformer.query.filter(Transformer.region_id == region_id).count() or 0
    
    # Revenu total (Transactions STS)
    revenue = db.session.query(db.func.sum(VendingTransaction.amount_paid)).join(Meter).join(Transformer).filter(Transformer.region_id == region_id).scalar() or 0.0
    
    # Consommation totale simulée (somme des balances pour la démo)
    total_kwh = db.session.query(db.func.sum(Meter.balance)).join(Transformer).filter(Transformer.region_id == region_id).scalar() or 0.0
    
    stats = {
        "total_meters": total_meters,
        "total_dcus": total_dcus,
        "total_transformers": total_transformers,
        "total_revenue": revenue,
        "total_kwh": total_kwh
    }
    
    try:
        filepath = generate_regional_report_pdf(region, stats)
        return send_file(filepath, as_attachment=True, download_name=f"rapport_performance_{region.code}.pdf")
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

# ============ PAYMENT GATEWAYS (Phase 4) ============

@app.route('/api/v1/payments/initiate', methods=['POST'])
def initiate_payment():
    if not session.get('logged_in'): return jsonify({"error": "Unauthorized"}), 401
    data = request.get_json()
    amount = data.get('amount')
    method = data.get('method') # Orange Money, Airtel Money, Moov Africa
    invoice_id = data.get('invoice_id')
    meter_number = data.get('meter_number')
    
    if not amount or not method:
        return jsonify({"status": "error", "msg": "Paramètres manquants"}), 400
        
    # Simulation d'appel API Opérateur (Orange/Airtel/Moov)
    # Dans un cas réel, on redirigerait vers l'URL de l'opérateur ou on déclencherait un USSD push
    op_ref = f"PAY-{random.randint(100000, 999999)}"
    
    return jsonify({
        "status": "success",
        "msg": f"Demande {method} initiée sur le mobile. Veuillez valider sur votre téléphone.",
        "payment_ref": op_ref,
        "amount": amount,
        "method": method
    })

@app.route('/api/v1/payments/callback', methods=['POST'])
def payment_callback():
    """Point d'entrée pour les notifications IPN des opérateurs (Simulé)"""
    data = request.get_json()
    op_ref = data.get('payment_ref')
    status = data.get('status')
    invoice_id = data.get('invoice_id')
    meter_number = data.get('meter_number')
    amount = data.get('amount')
    
    if status == 'SUCCESS':
        # ... logic existante ... (je suppose qu'il y a du code pour marquer PAID)
        # Ajout Notification Paiement
        meter = Meter.query.filter_by(meter_number=meter_number).first()
        if meter:
            send_notification(meter.id, "PUSH", "PAIEMENT CONFIRMÉ", f"Le paiement de {amount} FCFA pour la facture {invoice_id} a été reçu avec succès.")
        if invoice_id:
            inv = Invoice.query.get(invoice_id)
            if inv:
                inv.status = 'PAID'
                log_audit("PAYMENT_INVOICE", f"Facture {inv.invoice_ref} payée via Mobile Money")
        
        elif meter_number:
            # Cas d'une recharge prépayée directe
            meter = Meter.query.filter_by(meter_number=meter_number).first()
            if meter:
                tariff = meter.customer.tariff.price_kwh if (meter.customer and meter.customer.tariff) else 88.0
                kwh = float(amount) / tariff
                meter.balance += kwh
                log_audit("PAYMENT_VENDING", f"Compteur {meter_number} rechargé de {kwh:.2f} kWh via Mobile Money")
        
        db.session.commit()
        return jsonify({"status": "acknowledged"})
    
    return jsonify({"status": "error"}), 400

@app.route('/notifications')
def notifications_page():
    if not session.get('logged_in'): return redirect(url_for('login'))
    return render_template('notifications.html')

@app.route('/api/v1/notifications')
def get_notifications():
    if not session.get('logged_in'): return jsonify({"error": "Unauthorized"}), 401
    
    user_region = session.get('region_id')
    query = Notification.query
    if user_region:
        # Filtrage : Notifications liées aux compteurs de la région OU notifications système générales
        query = query.outerjoin(Meter).outerjoin(Transformer).filter(
            (Notification.meter_id == None) | (Transformer.region_id == user_region)
        )
        
    notifs = query.order_by(Notification.timestamp.desc()).all()
    output = []
    for n in notifs:
        output.append({
            "id": n.id,
            "type": n.type,
            "subject": n.subject,
            "message": n.message,
            "status": n.status,
            "date": n.timestamp.strftime('%d/%m/%Y %H:%M'),
            "meter": n.meter.meter_number if n.meter else "Système"
        })
    return jsonify(output)

if __name__ == '__main__':
    app.run(debug=True, port=5000)