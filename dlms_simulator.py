"""
dlms_simulator.py — Simulateur DLMS/COSEM pour RenTEC HES Platform
Génère des données réalistes de compteurs AMI (profils de charge, lectures instantanées,
index de facturation) reproduisant le comportement réel d'un réseau HES.

Protocole simulé : IEC 62056 (DLMS/COSEM)
OBIS Codes conformes à la norme IEC 62056-61
"""

import hashlib
import math
import random
from datetime import datetime, timedelta


def _seed_for(meter_number, day_offset=0):
    """Génère une graine déterministe pour un compteur et un jour donné"""
    seed_str = f"{meter_number}-{day_offset}-RENTEC-DLMS-2026"
    return int(hashlib.md5(seed_str.encode()).hexdigest()[:8], 16)


def _base_load_kw(hour, meter_number):
    """
    Courbe de charge type Niger (résidentiel) en kW.
    - Creux nocturne (00h-06h) : 0.1 - 0.3 kW (veille, réfrigérateur)
    - Matin (06h-08h) : montée 0.5 - 1.2 kW
    - Journée (08h-17h) : base 0.3 - 0.8 kW (climatisation/ventilateur)
    - Pic soir (18h-22h) : 1.5 - 3.0 kW (éclairage, cuisine, TV, clim)
    - Descente nuit (22h-00h) : 0.5 - 1.0 kW
    """
    rng = random.Random(_seed_for(meter_number, hour))
    noise = rng.uniform(-0.1, 0.15)  # Bruit aléatoire
    
    if 0 <= hour < 6:
        base = 0.15 + rng.uniform(0, 0.15)
    elif 6 <= hour < 8:
        # RenTEC AMI DCU Simulator
        t = (hour - 6) / 2
        base = 0.2 + t * 0.8 + rng.uniform(0, 0.3)
    elif 8 <= hour < 12:
        base = 0.5 + rng.uniform(0, 0.5)  # Climatisation matinée
    elif 12 <= hour < 14:
        base = 0.7 + rng.uniform(0, 0.4)  # Pause déjeuner
    elif 14 <= hour < 17:
        base = 0.4 + rng.uniform(0, 0.5)  # Après-midi
    elif 17 <= hour < 19:
        # Montée pic soir
        t = (hour - 17) / 2
        base = 0.6 + t * 1.5 + rng.uniform(0, 0.5)
    elif 19 <= hour < 22:
        base = 1.8 + rng.uniform(0, 1.2)  # Plein pic : éclairage + cuisine + TV
    else:  # 22-24
        t = (hour - 22) / 2
        base = 1.5 - t * 1.0 + rng.uniform(0, 0.3)
    
    return max(0.05, round(base + noise, 3))


def generate_load_profile(meter_number, date=None):
    """
    Génère un profil de charge 24h avec intervalles de 15 minutes.
    Retourne une liste de 96 points { timestamp, power_kw, energy_kwh }.
    Conforme à OBIS 1.0.99.1.0 (Load Profile).
    """
    if date is None:
        date = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    
    profile = []
    cumul_kwh = 0.0
    
    for slot in range(96):  # 96 intervalles de 15 min
        hour = slot // 4
        minute = (slot % 4) * 15
        ts = date.replace(hour=hour, minute=minute)
        
        # Puissance pour ce créneau de 15 min
        base = _base_load_kw(hour, meter_number)
        # Micro-variation intra-horaire
        rng = random.Random(_seed_for(meter_number, slot + 1000))
        variation = rng.uniform(-0.05, 0.05) * base
        power = max(0.01, round(base + variation, 3))
        
        # Énergie = puissance × temps (0.25h)
        energy = round(power * 0.25, 4)
        cumul_kwh += energy
        
        profile.append({
            "timestamp": ts.strftime("%Y-%m-%d %H:%M"),
            "power_kw": power,
            "energy_kwh": round(energy, 4),
            "cumul_kwh": round(cumul_kwh, 2)
        })
    
    return profile


def generate_instantaneous_reading(meter_number):
    """
    Simule une lecture DLMS instantanée.
    Renvoie les registres OBIS conformes IEC 62056.
    """
    now = datetime.utcnow()
    hour = now.hour
    
    power_kw = _base_load_kw(hour, meter_number)
    rng = random.Random(_seed_for(meter_number, now.minute))
    
    # Tension réseau Niger : 220V nominal, ±5% réaliste
    voltage_l1 = round(220 + rng.uniform(-11, 11), 1)
    
    # Courant dérivé de P = V × I × cos φ
    power_factor = round(rng.uniform(0.85, 0.97), 2)
    current_a = round((power_kw * 1000) / (voltage_l1 * power_factor), 2)
    
    # Fréquence : 50 Hz nominal ±0.1%
    frequency = round(50 + rng.uniform(-0.05, 0.05), 2)
    
    # Index cumulés (simulation basée sur le compteur)
    seed_total = _seed_for(meter_number, 999)
    rng_total = random.Random(seed_total)
    base_consumption = rng_total.uniform(200, 5000)  # kWh historique
    
    # Répartition HP/HC/Pointe (typique NIger)
    index_hp = round(base_consumption * 0.55, 2)     # 55% heures pleines
    index_hc = round(base_consumption * 0.30, 2)     # 30% heures creuses
    index_pointe = round(base_consumption * 0.15, 2)  # 15% pointe
    
    return {
        "timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
        "meter_number": meter_number,
        "obis_registers": {
            "1.0.1.8.0": {"name": "Active Import (Total)", "value": round(base_consumption, 2), "unit": "kWh"},
            "1.0.2.8.0": {"name": "Active Export", "value": 0.0, "unit": "kWh"},
            "1.0.3.8.0": {"name": "Reactive Import", "value": round(base_consumption * 0.12, 2), "unit": "kVARh"},
            "1.0.32.7.0": {"name": "Voltage L1", "value": voltage_l1, "unit": "V"},
            "1.0.31.7.0": {"name": "Current L1", "value": current_a, "unit": "A"},
            "1.0.1.7.0": {"name": "Active Power", "value": power_kw, "unit": "kW"},
            "1.0.14.7.0": {"name": "Frequency", "value": frequency, "unit": "Hz"},
            "1.0.13.7.0": {"name": "Power Factor", "value": power_factor, "unit": ""},
        },
        "instantaneous": {
            "voltage_l1": voltage_l1,
            "current_a": current_a,
            "power_kw": power_kw,
            "frequency_hz": frequency,
            "power_factor": power_factor,
        },
        "billing_indexes": {
            "hp_kwh": index_hp,
            "hc_kwh": index_hc,
            "pointe_kwh": index_pointe,
            "total_kwh": round(index_hp + index_hc + index_pointe, 2)
        }
    }


def simulate_dcu_poll(dcu_protocol, meter_count):
    """
    Simule une interrogation DCU avec latence réseau réaliste.
    PLC  : ~200-800ms/compteur, fiabilité 95%
    RF   : ~50-200ms/compteur, fiabilité 98%
    GPRS : ~100-500ms/compteur, fiabilité 97%
    """
    rng = random.Random()
    
    config = {
        "PLC": {"latency_min": 200, "latency_max": 800, "success_rate": 0.95, "label": "Power Line Carrier"},
        "RF":  {"latency_min": 50,  "latency_max": 200, "success_rate": 0.98, "label": "Radio Fréquence 868MHz"},
        "GPRS": {"latency_min": 100, "latency_max": 500, "success_rate": 0.97, "label": "GPRS/3G Cellulaire"},
    }
    
    cfg = config.get(dcu_protocol, config["PLC"])
    
    meters_ok = 0
    meters_fail = 0
    total_latency_ms = 0
    
    for i in range(meter_count):
        latency = rng.randint(cfg["latency_min"], cfg["latency_max"])
        success = rng.random() < cfg["success_rate"]
        total_latency_ms += latency
        if success:
            meters_ok += 1
        else:
            meters_fail += 1
    
    avg_latency = round(total_latency_ms / max(meter_count, 1))
    total_time_s = round(total_latency_ms / 1000, 1)
    
    return {
        "protocol": dcu_protocol,
        "protocol_label": cfg["label"],
        "total_meters": meter_count,
        "meters_ok": meters_ok,
        "meters_fail": meters_fail,
        "success_rate": round((meters_ok / max(meter_count, 1)) * 100, 1),
        "avg_latency_ms": avg_latency,
        "total_time_s": total_time_s,
        "timestamp": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    }
