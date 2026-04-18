from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()

class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default='admin') # admin, cashier, operator
    region_id = db.Column(db.Integer, db.ForeignKey('regions.id'), nullable=True) # None = National

class Tariff(db.Model):
    __tablename__ = 'tariffs'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    category = db.Column(db.String(10), default='BT')  # BT = Basse Tension, MT = Moyenne Tension
    price_kwh = db.Column(db.Float, nullable=False)  # Prix moyen / par défaut (1ère tranche)
    fixed_charge = db.Column(db.Float, default=0.0)  # Legacy total (sum of prime + habitat)
    prime_charge = db.Column(db.Float, default=0.0)
    habitat_charge = db.Column(db.Float, default=0.0)
    power_kw = db.Column(db.Float, nullable=True)
    
    # Taxes
    tva_rate = db.Column(db.Float, default=0.19)
    tva_exemption_kwh = db.Column(db.Float, default=150.0)
    ortn_rate = db.Column(db.Float, default=3.0) # FCFA / kWh
    kwh_tax = db.Column(db.Float, default=2.0)   # FCFA / kWh
    
    description = db.Column(db.String(200), nullable=True)
    is_system = db.Column(db.Boolean, default=False)
    tiers = db.relationship('TariffTier', backref='tariff', lazy=True, cascade='all, delete-orphan',
                            order_by='TariffTier.min_kwh')

class TariffTier(db.Model):
    __tablename__ = 'tariff_tiers'
    id = db.Column(db.Integer, primary_key=True)
    tariff_id = db.Column(db.Integer, db.ForeignKey('tariffs.id'), nullable=False)
    min_kwh = db.Column(db.Float, default=0.0)  # Début de la tranche
    max_kwh = db.Column(db.Float, nullable=True)  # Fin de tranche (None = illimité)
    price_kwh = db.Column(db.Float, nullable=False)  # Prix pour cette tranche

class Customer(db.Model):
    __tablename__ = 'customers'
    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.String(50), unique=True, nullable=True) # N° Client généré
    name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20))
    address = db.Column(db.String(200))
    region_id = db.Column(db.Integer, db.ForeignKey('regions.id'), nullable=True) # None = National
    billing_cycle_day = db.Column(db.Integer, default=1) # Jour du mois (1-28)
    
    tariff_id = db.Column(db.Integer, db.ForeignKey('tariffs.id'), nullable=True)
    tariff = db.relationship('Tariff', backref='customers')
    meters = db.relationship('Meter', backref='customer', lazy=True)

class Meter(db.Model):
    __tablename__ = 'meters'
    id = db.Column(db.Integer, primary_key=True)
    meter_number = db.Column(db.String(20), unique=True, nullable=False)
    payment_mode = db.Column(db.String(50), default='Prepaid') # Legacy field
    billing_mode = db.Column(db.String(50), default='Prepaid') # Prepaid, Postpaid
    status = db.Column(db.Boolean, default=True) # True = Connecté, False = Coupé
    balance = db.Column(db.Float, default=0.0) # kWh balance
    total_consumption = db.Column(db.Float, default=0.0) # Consommation cumulée en kWh
    last_billing_date = db.Column(db.DateTime, nullable=True)
    
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=True)
    transformer_id = db.Column(db.Integer, db.ForeignKey('transformers.id'), nullable=True)
    dcu_id = db.Column(db.Integer, db.ForeignKey('dcus.id'), nullable=True)
    pole_id = db.Column(db.Integer, db.ForeignKey('poles.id'), nullable=True)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    
    transactions = db.relationship('VendingTransaction', backref='meter', lazy=True)
    alarms = db.relationship('Alarm', backref='meter', lazy=True)
    transformer = db.relationship('Transformer', backref='meters')

class VendingTransaction(db.Model):
    __tablename__ = 'vending_transactions'
    id = db.Column(db.Integer, primary_key=True)
    transaction_ref = db.Column(db.String(100), unique=True, nullable=False)
    meter_id = db.Column(db.Integer, db.ForeignKey('meters.id'), nullable=False)
    amount_paid = db.Column(db.Float, nullable=False)
    credit_kwh = db.Column(db.Float, nullable=False)
    sts_token = db.Column(db.String(25), nullable=True)
    payment_method = db.Column(db.String(30), default='Cash')
    status = db.Column(db.String(20), default='COMPLETED')
    
    # NIGELEC Tax & Charge Breakdown
    prime_amount = db.Column(db.Float, default=0.0)
    habitat_amount = db.Column(db.Float, default=0.0)
    tva_amount = db.Column(db.Float, default=0.0)
    ortn_amount = db.Column(db.Float, default=0.0)
    stat_tax_amount = db.Column(db.Float, default=0.0)
    
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

class Alarm(db.Model):
    __tablename__ = 'alarms'
    id = db.Column(db.Integer, primary_key=True)
    meter_id = db.Column(db.Integer, db.ForeignKey('meters.id'), nullable=False)
    event_type = db.Column(db.String(50), nullable=False) # Tamper, Overvoltage, Bypass
    status = db.Column(db.String(20), default='ACTIVE') # ACTIVE, ACKNOWLEDGED
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

class APIKey(db.Model):
    __tablename__ = 'api_keys'
    id = db.Column(db.Integer, primary_key=True)
    partner_name = db.Column(db.String(100), nullable=False)
    token = db.Column(db.String(255), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_active = db.Column(db.Boolean, default=True)

class AuditLog(db.Model):
    __tablename__ = 'audit_logs'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    action = db.Column(db.String(50), nullable=False)
    details = db.Column(db.Text)
    ip_address = db.Column(db.String(45))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    
    user = db.relationship('User', backref='logs')

class Notification(db.Model):
    __tablename__ = 'notifications'
    id = db.Column(db.Integer, primary_key=True)
    meter_id = db.Column(db.Integer, db.ForeignKey('meters.id'), nullable=True)
    type = db.Column(db.String(20)) # EMAIL, SMS, PUSH
    subject = db.Column(db.String(100))
    message = db.Column(db.Text)
    status = db.Column(db.String(20), default='SENT')
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    
    meter = db.relationship('Meter', backref='notifications')

class Transformer(db.Model):
    __tablename__ = 'transformers'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    location = db.Column(db.String(200))
    capacity_kva = db.Column(db.Float)
    total_input_kwh = db.Column(db.Float, default=0.0) # Énergie totale injectée mesurée
    region_id = db.Column(db.Integer, db.ForeignKey('regions.id'), nullable=True)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)

class Region(db.Model):
    __tablename__ = 'regions'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    code = db.Column(db.String(10), unique=True)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    transformers = db.relationship('Transformer', backref='region', lazy=True)
    users = db.relationship('User', backref='region', lazy=True)

class DCU(db.Model):
    """Data Concentrator Unit — relaie les compteurs vers le HES via PLC/RF/GPRS"""
    __tablename__ = 'dcus'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    ip_address = db.Column(db.String(50))
    protocol = db.Column(db.String(10), default='PLC')  # PLC, RF, GPRS
    status = db.Column(db.String(20), default='ONLINE')  # ONLINE, OFFLINE, MAINTENANCE
    firmware = db.Column(db.String(50), default='v3.2.1')
    transformer_id = db.Column(db.Integer, db.ForeignKey('transformers.id'), nullable=True)
    region_id = db.Column(db.Integer, db.ForeignKey('regions.id'), nullable=True)
    last_poll = db.Column(db.DateTime, nullable=True)
    
    transformer = db.relationship('Transformer', backref='dcus')
    region = db.relationship('Region', backref='dcus')
    meters = db.relationship('Meter', backref='dcu', lazy=True)

class Feeder(db.Model):
    """Départ Basse Tension rattaché à un transformateur"""
    __tablename__ = 'feeders'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    transformer_id = db.Column(db.Integer, db.ForeignKey('transformers.id'), nullable=False)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    
    poles = db.relationship('Pole', backref='feeder', lazy=True, cascade="all, delete-orphan")

class Pole(db.Model):
    """Poteau ou point de branchement rattaché à un départ (Feeder)"""
    __tablename__ = 'poles'
    id = db.Column(db.Integer, primary_key=True)
    pole_number = db.Column(db.String(50), unique=True, nullable=False)
    feeder_id = db.Column(db.Integer, db.ForeignKey('feeders.id'), nullable=False)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    
    meters = db.relationship('Meter', backref='pole', lazy=True)

class MeterReading(db.Model):
    """Lectures DLMS/COSEM horodatées pour chaque compteur"""
    __tablename__ = 'meter_readings'
    id = db.Column(db.Integer, primary_key=True)
    meter_id = db.Column(db.Integer, db.ForeignKey('meters.id'), nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    
    # OBIS Registers (IEC 62056)
    active_import_kwh = db.Column(db.Float, default=0.0)    # 1.0.1.8.0 - Énergie active importée
    active_export_kwh = db.Column(db.Float, default=0.0)    # 1.0.2.8.0 - Énergie active exportée
    reactive_import_kvarh = db.Column(db.Float, default=0.0) # 1.0.3.8.0 - Énergie réactive
    
    # Valeurs instantanées
    voltage_l1 = db.Column(db.Float, default=220.0)   # 1.0.32.7.0 - Tension Phase L1
    voltage_l2 = db.Column(db.Float, nullable=True)    # 1.0.52.7.0 - Tension Phase L2
    voltage_l3 = db.Column(db.Float, nullable=True)    # 1.0.72.7.0 - Tension Phase L3
    current_a = db.Column(db.Float, default=0.0)       # 1.0.31.7.0 - Courant (A)
    power_kw = db.Column(db.Float, default=0.0)        # 1.0.1.7.0  - Puissance active (kW)
    frequency_hz = db.Column(db.Float, default=50.0)   # 1.0.14.7.0 - Fréquence (Hz)
    power_factor = db.Column(db.Float, default=0.92)   # 1.0.13.7.0 - Facteur de puissance
    
    # Index de facturation
    index_hp = db.Column(db.Float, default=0.0)  # Heures Pleines
    index_hc = db.Column(db.Float, default=0.0)  # Heures Creuses
    index_pointe = db.Column(db.Float, default=0.0)  # Heures de Pointe
    
    meter = db.relationship('Meter', backref='readings')

class Invoice(db.Model):
    """Factures mensuelles pour les clients Postpayés"""
    __tablename__ = 'invoices'
    id = db.Column(db.Integer, primary_key=True)
    invoice_ref = db.Column(db.String(50), unique=True, nullable=False)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False)
    meter_id = db.Column(db.Integer, db.ForeignKey('meters.id'), nullable=True)
    amount = db.Column(db.Float, nullable=False) # Total TTC
    kwh_consumed = db.Column(db.Float, nullable=False)
    
    # NIGELEC Tax & Charge Breakdown
    energy_amount = db.Column(db.Float, default=0.0)
    prime_amount = db.Column(db.Float, default=0.0)
    habitat_amount = db.Column(db.Float, default=0.0)
    tva_amount = db.Column(db.Float, default=0.0)
    ortn_amount = db.Column(db.Float, default=0.0)
    stat_tax_amount = db.Column(db.Float, default=0.0)
    
    # TOU Breakdown (optional if total only)
    hp_kwh = db.Column(db.Float, default=0.0)
    hc_kwh = db.Column(db.Float, default=0.0)
    pointe_kwh = db.Column(db.Float, default=0.0)
    
    period_start = db.Column(db.Date)
    period_end = db.Column(db.Date)
    due_date = db.Column(db.Date)
    status = db.Column(db.String(20), default='UNPAID') # UNPAID, PAID, OVERDUE, CANCELLED
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    
    customer = db.relationship('Customer', backref='invoices')
    meter_rel = db.relationship('Meter', backref='invoices') # using meter_rel to avoid conflict if any