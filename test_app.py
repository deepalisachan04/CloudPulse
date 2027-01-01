import concurrent.futures
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import create_app
from engine import metrics, tick, transaction

KEY = "local-test-operator-only"
AUTH = {"Authorization": "Bearer " + KEY}


class Monitoring(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = folder.name + "/test.db"
        self.client = self.enterContext(TestClient(create_app(self.path, KEY, False)))

    def overview(self):
        return self.client.get("/api/overview", headers=AUTH).json()

    def add(self, name="Orders"):
        response = self.client.post("/api/services", headers=AUTH, json={"name": name})
        self.assertEqual(response.status_code, 201)
        return response.json()

    def report(self, item, ok, ms=23):
        return self.client.post(f"/api/services/{item['id']}/report", json={"ok": ok, "ms": ms},
                                headers={"Authorization": "Bearer " + item["token"]})

    def test_auth_and_isolation(self):
        a, b = self.add(), self.add("Cart")
        self.assertEqual(self.client.get("/api/overview").status_code, 401)
        self.assertEqual(self.report({**b, "token": a["token"]}, True).status_code, 401)
        self.assertEqual(self.report({**a, "token": KEY}, True).status_code, 401)
        self.assertNotIn(a["token"], str(self.overview()))
        self.assertNotIn("digest", str(self.overview()))
        self.assertEqual(self.overview()["services"][0]["history"], [])

    def test_rotation(self):
        old = self.add()
        self.report(old, True)
        new = self.client.post("/api/services/1/rotate", headers=AUTH).json()
        self.assertEqual(self.report(old, False).status_code, 401)
        self.assertEqual(self.report(new, True).status_code, 200)
        self.assertEqual(len(self.overview()["services"][0]["history"]), 2)

    def test_input_validation(self):
        item = self.add()
        for value in [{"name": "   "}, {"name": "Test","period": 1}, {"name":"Test","extra":1}]:
            self.assertEqual(self.client.post("/api/services", headers=AUTH, json=value).status_code, 422)
        self.assertEqual(self.client.post("/api/services", headers=AUTH, json={"name":"orders"}).status_code, 409)
        self.assertEqual(self.report(item, "false").status_code, 422)
        self.assertEqual(self.report(item, True, -1).status_code, 422)
        self.assertEqual(self.client.put("/api/services/1/drill", headers=AUTH, json={"broken":True}).status_code, 404)

    def test_lifecycle(self):
        item = self.add()
        for value in (True, False, False):
            self.assertEqual(self.report(item, value).status_code, 200)
        self.assertEqual(len(self.overview()["incidents"]), 1)
        for _ in range(2):
            self.assertEqual(self.client.put("/api/incidents/1/ack", headers=AUTH).status_code, 200)
        self.client.post("/api/incidents/1/notes", headers=AUTH, json={"body":"Rollback"})
        self.assertIsNone(self.overview()["incidents"][0]["resolved"])
        self.report(item, True)
        issue = self.overview()["incidents"][0]
        self.assertEqual(issue["notes"][0]["body"], "Rollback")
        self.assertIsNotNone(issue["resolved"])
        self.assertEqual(self.client.put("/api/incidents/1/ack", headers=AUTH).status_code, 409)
        self.report(item, False)
        self.assertEqual(len(self.overview()["incidents"]), 2)

    def test_watchdog_boundary(self):
        self.add()
        with transaction(self.path) as db:
            due = db.execute("SELECT due FROM services").fetchone()[0]
        with patch("engine.time.time", return_value=due - 1):
            tick(self.path)
        self.assertFalse(self.overview()["incidents"])
        with patch("engine.time.time", return_value=due):
            tick(self.path)
            tick(self.path)
        self.assertEqual(len(self.overview()["services"][0]["history"]), 1)
        self.assertEqual(self.overview()["incidents"][0]["reason"], "Heartbeat overdue")

    def test_late_report_before_tick(self):
        item = self.add()
        with transaction(self.path) as db:
            db.execute("UPDATE services SET due=1")
        self.report(item, True)
        self.assertIsNotNone(self.overview()["incidents"][0]["resolved"])

    def test_concurrent_failures(self):
        item = self.add()
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            responses = list(pool.map(lambda _: self.report(item, False), range(12)))
        self.assertEqual([r.status_code for r in responses], [200] * 12)
        self.assertEqual(len(self.overview()["incidents"]), 1)
        self.assertEqual(len(self.overview()["services"][0]["history"]), 12)

    def test_retention_and_restart(self):
        item = self.add()
        for i in range(122):
            self.report(item, True, i)
        with TestClient(create_app(self.path, KEY, False)) as second:
            service = second.get("/api/overview", headers=AUTH).json()["services"][0]
        self.assertEqual(len(service["history"]), 120)
        self.assertEqual(service["history"][0]["ms"], 2)
        self.assertEqual(service["p95"], 115)

    def test_metrics(self):
        self.assertEqual(metrics([]), {"success": None, "p95": None})
        values = [{"ok":True,"ms":i} for i in range(1,21)] + [{"ok":False,"ms":999}]
        self.assertEqual(metrics(values), {"success":95.24,"p95":19})
