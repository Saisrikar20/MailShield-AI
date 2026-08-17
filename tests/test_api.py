import unittest
from fastapi.testclient import TestClient
from app import app

class TestAPI(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health_endpoint(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["service"], "mailshield-ai")

    def test_security_headers(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(response.headers.get("X-Frame-Options"), "DENY")
        self.assertIn("X-Request-ID", response.headers)

    def test_stats_endpoint(self):
        response = self.client.get("/api/stats")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("stats", data)
        self.assertIn("total_processed", data)

    def test_config_masked_email(self):
        response = self.client.get("/api/config")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("email", data)
        self.assertIn("***", data["email"])

    def test_test_classify_endpoint(self):
        payload = {
            "subject": "CAT-1 Timetable and Guidelines",
            "sender": "coe@rajalakshmi.edu.in",
            "body": "Dear Students, CAT-1 timetable is attached."
        }
        response = self.client.post("/api/test-classify", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["label"], "IMPORTANT")
        self.assertTrue(data["is_priority_sender"])

if __name__ == "__main__":
    unittest.main()
