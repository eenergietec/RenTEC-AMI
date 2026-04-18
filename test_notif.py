from app import app, db, Notification, send_notification
with app.app_context():
    print("Manually triggering notification...")
    res = send_notification(1, "SYSTEM", "TEST DEBUG", "This is a test notification from script.")
    print(f"Result: {res}")
    print(f"Notifications count now: {Notification.query.count()}")
