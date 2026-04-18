from app import app, db, Notification, Invoice
with app.app_context():
    print(f"Notifications count: {Notification.query.count()}")
    print(f"Invoices count: {Invoice.query.count()}")
