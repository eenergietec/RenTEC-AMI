import os
from datetime import datetime
from influxdb_client import InfluxDBClient, Point, WritePrecision
from influxdb_client.client.write_api import SYNCHRONOUS

# Configuration depuis les variables d'environnement (valeurs par défaut Docker)
INFLUXDB_URL = os.environ.get("INFLUXDB_URL", "http://influxdb:8086")
INFLUXDB_TOKEN = os.environ.get("INFLUXDB_TOKEN", "rentec_super_token_2026")
INFLUXDB_ORG = os.environ.get("INFLUXDB_ORG", "rentec")
INFLUXDB_BUCKET = os.environ.get("INFLUXDB_BUCKET", "meter_readings")

client = InfluxDBClient(url=INFLUXDB_URL, token=INFLUXDB_TOKEN, org=INFLUXDB_ORG)
write_api = client.write_api(write_options=SYNCHRONOUS)
query_api = client.query_api()

def save_meter_reading_influx(meter_number, data):
    """
    Enregistre une lecture DLMS dans InfluxDB.
    data: dict contenant les valeurs (active_import_kwh, voltage, current, etc.)
    """
    point = Point("meter_reading") \
        .tag("meter_number", meter_number) \
        .field("active_import_kwh", float(data.get('active_import_kwh', 0.0))) \
        .field("voltage_l1", float(data.get('voltage_l1', 220.0))) \
        .field("current_a", float(data.get('current_a', 0.0))) \
        .field("power_kw", float(data.get('power_kw', 0.0))) \
        .field("index_hp", float(data.get('index_hp', 0.0))) \
        .field("index_hc", float(data.get('index_hc', 0.0))) \
        .field("index_pointe", float(data.get('index_pointe', 0.0))) \
        .time(datetime.utcnow(), WritePrecision.NS)
    
    write_api.write(bucket=INFLUXDB_BUCKET, org=INFLUXDB_ORG, record=point)
    print(f"[InfluxDB] Lecture enregistrée pour {meter_number}")

def get_load_profile_influx(meter_number, start_time, end_time):
    """
    Récupère l'historique de consommation pour un compteur.
    """
    query = f'from(bucket: "{INFLUXDB_BUCKET}") \
        |> range(start: {start_time}, stop: {end_time}) \
        |> filter(fn: (r) => r["_measurement"] == "meter_reading") \
        |> filter(fn: (r) => r["meter_number"] == "{meter_number}") \
        |> filter(fn: (r) => r["_field"] == "active_import_kwh" or r["_field"] == "power_kw")'
    
    result = query_api.query(org=INFLUXDB_ORG, query=query)
    output = []
    for table in result:
        for record in table.records:
            output.append({
                "time": record.get_time(),
                "field": record.get_field(),
                "value": record.get_value()
            })
    return output

def save_transformer_reading_influx(transformer_name, data):
    """
    Enregistre les données d'injection d'un transformateur.
    """
    point = Point("transformer_reading") \
        .tag("transformer_name", transformer_name) \
        .field("input_kwh", float(data.get('input_kwh', 0.0))) \
        .field("load_kva", float(data.get('load_kva', 0.0))) \
        .time(datetime.utcnow(), WritePrecision.NS)
    
    write_api.write(bucket=INFLUXDB_BUCKET, org=INFLUXDB_ORG, record=point)
    print(f"[InfluxDB] Injection TR enregistrée pour {transformer_name}")

def get_loss_data_influx(transformer_name, range_str="-24h"):
    """
    Récupère les données d'injection et de consommation pour un transformateur.
    """
    query = f'''
    from(bucket: "{INFLUXDB_BUCKET}")
      |> range(start: {range_str})
      |> filter(fn: (r) => r["_measurement"] == "transformer_reading" or r["_measurement"] == "meter_reading")
      |> filter(fn: (r) => r["transformer_name"] == "{transformer_name}" or r["_measurement"] == "meter_reading")
      |> aggregateWindow(every: 1h, fn: mean, createEmpty: false)
      |> yield(name: "mean")
    '''
    # Note: simplification pour la démo, on filtrerait mieux les compteurs rattachés au TR en réel
    result = query_api.query(org=INFLUXDB_ORG, query=query)
    data = {"labels": [], "injection": [], "consumption": []}
    
    # Extraction simplifiée
    for table in result:
        for record in table.records:
            t_str = record.get_time().strftime("%H:%M")
            if t_str not in data["labels"]: data["labels"].append(t_str)
            
            if record.get_measurement() == "transformer_reading":
                data["injection"].append(round(record.get_value(), 2))
            else:
                # Somme des compteurs (approximatif pour démo)
                data["consumption"].append(round(record.get_value() * 0.9, 2))
                
    return data
