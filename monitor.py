"""Independent CloudPulse observer. Run separately from the operator process."""
import json
import os
import time
from urllib.request import build_opener, HTTPRedirectHandler, Request
from http.client import HTTPException


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(url, key=None, payload=None):
    headers = {"Authorization": "Bearer " + key} if key else {}
    body = None
    if payload:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode()
    req = Request(url, data=body, headers=headers)
    with build_opener(NoRedirect).open(req, timeout=5) as response:
        return json.load(response)


def notify(message):
    print(message, flush=True)
    token = os.getenv("PULSE_BOT_TOKEN")
    if token:
        result = request(f"https://api.telegram.org/bot{token}/sendMessage",
                         payload={"chat_id": os.environ["PULSE_CHAT_ID"], "text": message})
        if not result.get("ok"):
            raise ValueError("Telegram rejected message")


class Observer:
    def __init__(self):
        self.failures = 0
        self.down = False
        self.last_id = None
        self.active = set()

    def update(self, snapshot, send=notify):
        if snapshot is None:
            self.failures += 1
            if self.failures >= 2 and not self.down:
                send("CloudPulse | Two consecutive health checks failed. Check the server and observer credentials.")
                self.down = True
            return
        self.failures = 0
        if self.down:
            send("CloudPulse | Health checks recovered")
            self.down = False
        real = {s["id"] for s in snapshot["services"] if not s["demo"]}
        issues = sorted(snapshot["incidents"], key=lambda i: i["id"])
        if self.last_id is None:
            # Ignore historical resolutions on first contact.
            self.last_id = max((i["id"] for i in issues if i["resolved"] is not None), default=0)
        for i in issues:
            if i["service"] not in real:
                continue
            iid = i["id"]
            label = f"CloudPulse | {i['name']} #{iid}"
            if iid not in self.active and (iid > self.last_id or i["resolved"] is None):
                send(f"{label} opened | {i['reason']}")
                self.active.add(iid)
            if iid in self.active and i["resolved"] is not None:
                send(f"{label} recovered")
                self.active.remove(iid)
            self.last_id = max(self.last_id, iid)


def poll(base, key):
    try:
        if request(base + "/healthz").get("status") != "ok":
            return None
        return request(base + "/api/overview", key)
    except (OSError, HTTPException, ValueError):
        return None


if __name__ == "__main__":
    if bool(os.getenv("PULSE_BOT_TOKEN")) != bool(os.getenv("PULSE_CHAT_ID")):
        raise SystemExit("Set both Telegram variables or neither")
    key = os.environ["PULSE_KEY"]
    base = "http://127.0.0.1:" + str(int(os.getenv("PORT", "8000")))
    observer = Observer()
    print("Observer running with " + ("Telegram" if os.getenv("PULSE_BOT_TOKEN") else "console alerts"), flush=True)
    while True:
        try:
            observer.update(poll(base, key))
        except (OSError, HTTPException, ValueError):
            print("Alert delivery failed. Retrying on the next poll.", flush=True)
        time.sleep(10)
