import tempfile
import time
import unittest
from unittest.mock import patch, Mock
from fastapi.testclient import TestClient
from app import create_app
from monitor import Observer, notify, poll


class Alerts(unittest.TestCase):
    def setUp(self):
        self.observer = Observer()
        self.log = []
        self.snap = {"services": [{"id": 1, "demo": 0}, {"id": 2, "demo": 1}], "incidents": []}

    def check(self):
        self.observer.update(self.snap, self.log.append)

    def test_outage_and_recovery(self):
        for state in [None, self.snap, None, None, None, self.snap, self.snap]:
            self.observer.update(state, self.log.append)
        self.assertEqual(len(self.log), 2)
        self.assertIn("recovered", self.log[1])

    def test_short_and_long_incidents(self):
        issue = dict(id=1, service=1, name="Orders", reason="Heartbeat overdue", resolved=5)
        self.snap["incidents"] = [issue, dict(issue, id=2, service=2, resolved=None)]
        self.check()
        self.assertFalse(self.log)
        self.snap["incidents"] += [dict(issue, id=3), dict(issue, id=4, resolved=None)]
        self.check()
        self.check()
        self.assertEqual(len(self.log), 3)
        self.snap["incidents"][-1]["resolved"] = 10
        self.check()
        self.check()
        self.assertEqual(len(self.log), 4)
        self.assertIn("#4 recovered", self.log[-1])

    def test_retry(self):
        self.snap["incidents"] = [dict(id=1, service=1, name="Orders", reason="Failed", resolved=None)]
        with self.assertRaises(OSError):
            self.observer.update(self.snap, Mock(side_effect=OSError))
        self.check()
        self.assertEqual(len(self.log), 1)

    @patch.dict("os.environ", PULSE_BOT_TOKEN="fake", PULSE_CHAT_ID="123")
    @patch("monitor.request", return_value={"ok": True})
    def test_telegram(self, request):
        notify("test")
        request.assert_called_once_with("https://api.telegram.org/botfake/sendMessage",
                                        payload={"chat_id":"123", "text":"test"})

    @patch("monitor.request", side_effect=TimeoutError)
    def test_timeout(self, request):
        self.assertIsNone(poll("http://localhost", "key"))

    def test_watchdog(self):
        with tempfile.TemporaryDirectory() as folder:
            with TestClient(create_app(folder+"/db", "operator-key-testing")) as c:
                for _ in range(30):
                    if c.get("/healthz").status_code == 200:
                        break
                    time.sleep(.05)
                self.assertEqual(c.get("/healthz").json(), {"status":"ok"})
            with patch("app.time.monotonic", return_value=time.monotonic()+30):
                self.assertEqual(c.get("/healthz").status_code, 503)
