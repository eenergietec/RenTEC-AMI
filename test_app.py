import unittest
from app import app, db
from models import Meter, User, Customer

class HESTestCase(unittest.TestCase):
    def setUp(self):
        app.config['TESTING'] = True
        app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
        self.client = app.test_client()
        with app.app_context():
            db.create_all()
            
    def tearDown(self):
        with app.app_context():
            db.session.remove()
            db.drop_all()

    def test_register_meter_api(self):
        response = self.client.post('/api/v1/meters/register', json={
            'meter_number': '1234567890123'
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'success', response.data)

    def test_recharge_api_deterministic(self):
        with app.app_context():
            meter = Meter(meter_number='0128244430210')
            db.session.add(meter)
            db.session.commit()

        # Recharge 1
        res1 = self.client.post('/api/v1/vending/recharge', json={
            'meter_number': '0128244430210',
            'amount': 5000
        })
        self.assertEqual(res1.status_code, 200)
        
        # Check token logic (Tokens shouldn't be identical for 2 different transactions)
        res2 = self.client.post('/api/v1/vending/recharge', json={
            'meter_number': '0128244430210',
            'amount': 5000
        })
        self.assertNotEqual(res1.json['data']['token'], res2.json['data']['token'])
        
        # Check balance increased
        with app.app_context():
            m = Meter.query.first()
            self.assertTrue(m.balance > 0)

    def test_ui_routes_protected(self):
        # Protected without login should redirect 302
        res = self.client.get('/vending')
        self.assertEqual(res.status_code, 302)
        
        # Test auth bypass & accessing routes
        with self.client.session_transaction() as sess:
            sess['logged_in'] = True
            
        self.assertEqual(self.client.get('/vending').status_code, 200)
        self.assertEqual(self.client.get('/analytics').status_code, 200)
        self.assertEqual(self.client.get('/devices').status_code, 200)
        self.assertEqual(self.client.get('/settings').status_code, 200)

if __name__ == '__main__':
    unittest.main()
