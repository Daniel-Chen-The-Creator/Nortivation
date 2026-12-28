"""Optional offline smoke checks. Run with Playwright and a local Chromium."""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
URL = "http://127.0.0.1:8765"


@contextmanager
def running(home):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(
            ("NORTIVATION_", "NORTHWEEK_", "GOOGLE_", "CANVAS_", "CALENDAR_FEED")
        )
    }
    env.update(
        HOME=str(home),
        USERPROFILE=str(home),
        NORTIVATION_HOME=str(home / "profile"),
        NORTIVATION_NO_BROWSER="1",
        PYTHON_DOTENV_DISABLED="1",
    )
    with socket.socket() as test:
        test.bind(("127.0.0.1", 8765))
    proc = subprocess.Popen([sys.executable, "run.py"], env=env, cwd=ROOT)
    try:
        for _ in range(150):
            if proc.poll() is not None:
                raise RuntimeError("Test server could not start")
            try:
                with socket.create_connection(("127.0.0.1", 8765), timeout=0.3):
                    break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("Local test listener unavailable")
        yield
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=20)


def check_school(page):
    data = {
        "status": "Paused",
        "enabled": False,
        "remember": True,
        "expires": 1999999900,
    }

    def school(route):
        response = route.fetch()
        state = response.json()
        state.update(canvas=True, developer=data, lastSync=42, launch="source")
        if data["status"] == "Keychain unavailable":
            state["error"] = (
                "Unlock your Mac Keychain and allow access, then choose Sync now."
            )
        if data["status"] == "Connected":
            state["lastSync"] = 1800000000
        route.fulfill(response=response, json=state)

    page.route("**/api/state", school)
    page.goto(URL)
    page.locator('#tools [data-act="settings"]').click()
    card = page.locator(".schoolPanel")
    expect(card).to_contain_text("Personal testing is off")
    expect(card).to_contain_text("project .env")
    expect(page.locator('[data-act="sync"]')).to_have_count(0)
    for status in ("Rechecking", "Keychain unavailable", "Connected"):
        data["status"] = status
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(card.locator(".connectionState")).to_have_text(status)
        expect(card).not_to_contain_text("Personal testing is off")
        if status == "Keychain unavailable":
            expect(card).to_contain_text("Unlock")
            expect(card.locator('[data-act="sync"]')).to_be_visible()
    expect(card).not_to_contain_text("Unlock")
    expect(card).to_contain_text("2027-01-15")
    page.unroute("**/api/state", school)


def main():
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM") or shutil.which("chromium")
        )
        home = Path(folder)
        errors = []
        with running(home):
            for width in (1280, 390):
                page = browser.new_page(viewport={"width": width, "height": 850})
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.route(
                    "**/*",
                    lambda route: (
                        route.continue_()
                        if route.request.url.startswith(URL + "/")
                        else route.abort()
                    ),
                )
                check_school(page)
                page.close()
                print("Verified Quercus recovery at", width)
        browser.close()
        assert not errors, errors


if __name__ == "__main__":
    main()
