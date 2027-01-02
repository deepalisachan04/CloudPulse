from contextlib import closing
import unittest
from fastapi.testclient import TestClient
from demo import app


class Sandbox(unittest.TestCase):
    def test_guide(self):
        with TestClient(app, base_url="https://testserver") as client:
            for route in ("/", "/index.html"):
                html = client.get(route).text
                self.assertIn("How to finish the drill", html)
                self.assertIn('id="login" hidden', html)
                self.assertIn('data-demo', html)

    def test_isolation_and_reset(self):
        with TestClient(app, base_url="https://testserver") as client:
            self.assertIn("data-demo", client.get("/").text)
            self.assertEqual(client.get("/healthz").status_code, 200)
            route = "/api/services/1/drill"
            view = "/api/overview"
            self.assertEqual(client.put(route, json={"broken":True}).status_code, 409)
            client.get(view)
            client.put(route, json={"broken":True})
            issue = client.get(view).json()["incidents"][0]
            url = f"/api/incidents/{issue['id']}"
            self.assertEqual(client.put(url+"/ack").status_code, 200)
            self.assertEqual(client.post(url+"/notes",json={"body":"Test"}).status_code, 201)
            with closing(TestClient(app, base_url="https://testserver")) as other:
                self.assertEqual(len(other.get(view).json()["incidents"]), 2)
            self.assertEqual(len(client.get(view).json()["incidents"]), 3)
            client.put(route, json={"broken":False})
            self.assertTrue(client.get(view).json()["incidents"][0]["resolved"])
            client.post("/api/reset")
            self.assertEqual(len(client.get(view).json()["incidents"]), 2)
            for path in ["/api/services","/api/services/1/report","/api/services/1/rotate"]:
                self.assertIn(client.post(path).status_code, (404,405))
