"""Probe a trusted HTTP health URL and report the outcome to CloudPulse."""
import json
from http.client import HTTPException
import os
import time
from urllib.request import Request, urlopen


def probe(url):
    start = time.monotonic()
    try:
        with urlopen(url, timeout=3) as response:
            ok = 200 <= response.status < 300
    except (OSError, HTTPException):
        ok = False
    return {"ok": ok, "ms": round((time.monotonic() - start) * 1000)}


def send(endpoint, token, sample):
    request = Request(endpoint, data=json.dumps(sample).encode(), headers={
        "Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urlopen(request, timeout=3) as response:
        return json.load(response)


if __name__ == "__main__":
    target = os.environ["HEALTH_URL"]
    endpoint = os.environ["REPORT_URL"]
    token = os.environ["SERVICE_TOKEN"]
    period = int(os.getenv("PERIOD", "30"))
    if not 5 <= period <= 3600:
        raise ValueError("PERIOD must be 5–3600")
    while True:
        start = time.monotonic()
        sample = probe(target)
        try:
            send(endpoint, token, sample)
            print("Sent", sample, flush=True)
        except (OSError, HTTPException) as error:
            print("Report failed", type(error).__name__, flush=True)
        time.sleep(max(0, period - (time.monotonic() - start)))
