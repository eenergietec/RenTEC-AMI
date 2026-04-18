from app import app, db, Notification, Meter, MeterReading
from flask import session

with app.app_context():
    with app.test_client() as client:
        # Simulate login
        with client.session_transaction() as sess:
            sess['logged_in'] = True
            sess['user_id'] = 1
            sess['role'] = 'admin'
        
        print("Triggering invoice generation via test_client...")
        response = client.post('/api/v1/billing/generate', 
                               json={'meter_id': 1})
        print(f"Status: {response.status_code}")
        print(f"Data: {response.get_data(as_text=True)}")
        
        print(f"Notifications count now: {Notification.query.count()}")
        for n in Notification.query.order_by(Notification.timestamp.desc()).limit(1).all():
            print(f"Last NOTIF: [{n.timestamp}] {n.subject} - {n.message}")
