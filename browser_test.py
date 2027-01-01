"""Exercise a live Uvicorn process, real HTTP probe and Chromium."""
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import sync_playwright, expect
from agent import probe, send


def exercise(url, key):
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        page = browser.new_page(viewport={"width":1280,"height":860})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_default_timeout(5000)
        page.goto(url)
        def click(name):
            page.get_by_role("button", name=name).click()
        def visible(text):
            expect(page.get_by_text(text, exact=True).first).to_be_visible()

        page.locator("#key").fill(key)
        click("Open dashboard")
        visible("5 / 5")
        if os.getenv("CAPTURE"):
            page.screenshot(path="docs/dashboard.png", full_page=True)
        click("API Gateway")
        click("Simulate outage")
        visible("4 / 5")
        click("Incidents")
        click("API Gateway")
        click("Acknowledge")
        visible("Acknowledged")
        click("API Gateway")
        page.locator("#body").fill("<b>Rollback</b>")
        click("Save note")
        expect(page.locator("dialog")).not_to_be_visible()
        click("API Gateway")
        expect(page.locator("dialog")).to_contain_text("<b>Rollback</b>")
        click("View service")
        click("Restore service")
        visible("5 / 5")
        expect(page.locator("[data-i]").first).to_contain_text("Resolved")
        click("Services")
        click("Add service")
        page.locator("#name").fill("Orders")
        page.locator("#period").fill("5")
        click("Create service")
        token = page.locator("#token").input_value()
        endpoint = url + "/api/services/6/report"
        click("Done")
        visible("Waiting")
        failed = probe(url + "/nonexistent")
        assert not failed["ok"]
        assert send(endpoint, token, failed)["accepted"]
        expect(page.locator("[data-s='6']")).to_contain_text("Down", timeout=8000)
        assert send(endpoint, token, probe(url))["accepted"]
        expect(page.locator("[data-s='6']")).to_contain_text("Healthy", timeout=8000)
        page.set_viewport_size({"width":390,"height":844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        click("Orders")
        visible("Recent checks")
        click("Close")
        expect(page.locator("[data-s='6']")).to_contain_text("Down", timeout=18000)
        click("Incidents")
        visible("Heartbeat overdue")
        click("Sign out")
        visible("Operator key")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        key = secrets.token_urlsafe(24)
        url = f"http://127.0.0.1:{port}"
        env = dict(os.environ, PULSE_KEY=key, PULSE_DB=str(Path(folder)/"test.db"),
                   PORT=str(port), PULSE_DEMO="1")
        server = subprocess.Popen([sys.executable, "app.py"], env=env, stdout=subprocess.DEVNULL)
        try:
            for _ in range(100):
                try:
                    urlopen(url, timeout=1).close()
                    break
                except OSError:
                    time.sleep(.1)
            exercise(url, key)
            print("Browser scenario passed")
        finally:
            server.terminate()
            server.wait(timeout=10)
