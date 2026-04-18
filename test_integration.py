from app import app, db, Meter, MeterReading, send_notification
from datetime import datetime
import json
from urllib.request import Request, urlopen

with app.app_context():
    meter = Meter.query.get(1)
    if meter:
        print(f"Adding reading for meter {meter.meter_number}...")
        reading = MeterReading(
            meter_id=meter.id,
            timestamp=datetime.utcnow(),
            active_import_kwh=150.0,
            index_hp=50.0,
            index_hc=30.0,
            index_pointe=20.0
        )
        db.session.add(reading)
        db.session.commit()
        print("Reading added.")

        # Now call the API
        print("Triggering invoice generation via API...")
        try:
            req = Request('http://localhost:5000/api/v1/billing/generate', 
                          data=json.dumps({'meter_id': 1}).encode(), 
                          headers={'Content-Type': 'application/json'})
            res = urlopen(req)
            print(f"API Response: {res.read().decode()}")
        except Exception as e:
            print(f"API Error: {e}")
