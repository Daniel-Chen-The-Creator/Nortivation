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
        if os.name != "nt":
            test.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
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


def api(page, path, payload):
    response = page.request.post(
        URL + "/api/" + path,
        headers={"X-Nortivation": "1", "Origin": URL},
        data=payload,
    )
    assert response.ok, (path, response.status)
    return response.json()


def capture(page, name):
    w = page.viewport_size["width"]
    assert page.locator("body").evaluate("el=>el.scrollWidth<=window.innerWidth+1"), (
        name
    )
    if page.locator("dialog[open]").count():
        assert page.locator("dialog").evaluate(
            "el=>el.scrollWidth<=el.clientWidth+1"
        ), name
    folder = os.getenv("BROWSER_SHOTS")
    if folder:
        path = Path(folder)
        path.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(path / f"{name}-{w}.png"))


def check_mail(page):
    page.set_default_timeout(6000)
    page.add_init_script("sessionStorage.weekDate='2027-01-11'")
    page.goto(URL)
    expect(page.locator("#focusTask option")).to_have_count(1)
    expect(page.locator("#inlineFile")).to_have_count(1)
    page.locator('#tools [data-act="settings"]').click()
    page.locator('#outlookCard [data-act="mail-connect"]').click()
    expect(page.locator("#dialog")).to_contain_text("app ID")
    capture(page, "setup")
    page.locator('#dialog [data-act="mail-paste"]').click()
    page.locator("#mailPaste [name=course]").fill("ABC123")
    page.locator("#mailPaste textarea").fill("Tutorial moved to Friday.")
    page.locator("#mailPaste .primary").click()
    expect(page.locator("#mailResults")).to_contain_text("Needs review")
    expect(page.locator("#focusTask option")).to_have_count(1)
    page.locator("#dialog [data-act=close]").click()
    api(page, "outlook/clear", {})
    term = dict(
        name="Winter 2027",
        start="2027-01-04",
        end="2027-04-25",
        skip=[],
        meetings=[
            dict(
                code="ABC123",
                section=section,
                day=day,
                start="10:00",
                end="11:00",
                room="SS 101",
                repeat=1,
            )
            for section, day in [("TUT0101", 3), ("TUT0201", 4), ("LEC0101", 2)]
        ],
    )
    api(page, "term", term)
    page.reload()
    page.locator("#tools [data-act=settings]").click()
    page.locator("#outlookCard [data-act=mail-paste]").click()
    msg = "ABC123 TUT0101 on Jan 14 moves to BA 1200. Problem Set 2 is now due Jan 15 at 5 pm Toronto time."
    page.locator("#mailPaste [name=sent]").fill("2027-01-11T09:00")
    page.locator("#mailPaste textarea").fill(msg)
    capture(page, "paste")
    page.locator("#mailPaste .primary").click()
    expect(page.locator("#mailResults .mailRow")).to_have_count(2)
    capture(page, "review")
    page.locator("#mailFilters [name=kind]").select_option("Room change")
    expect(page.locator("#mailResults .mailRow")).to_have_count(1)
    page.locator("#mailResults .mailRow").click()
    expect(page.locator("dialog")).to_contain_text("SS 101")
    expect(page.locator("[data-date='2027-01-14'] .courseBadge")).to_have_count(0)
    page.locator("#mailEdit .primary").click()
    expect(page.locator("dialog .mailTag")).to_have_text("Confirmed")
    page.locator("#dialog [data-act=close]").click()
    target = page.locator("[data-act=meeting][data-date='2027-01-14']")
    expect(target).to_contain_text("Room change")
    expect(
        page.locator("[data-act=meeting][data-date='2027-01-15'] .courseBadge")
    ).to_have_count(0)
    target.click()
    expect(page.locator(".mailBrief")).to_contain_text("BA 1200")
    capture(page, "class")
    page.locator("#dialog [data-act=close]").click()
    expect(page.locator("#focusTask option")).to_have_count(1)
    page.locator("#tools [data-act=alerts]").click()
    page.locator("#dialog [data-act=mail-review]").click()
    page.locator("#mailResults .mailRow").filter(has_text="Problem Set 2").click()
    expect(page.locator("#mailEdit [name=due]")).to_have_value("2027-01-15T17:00")
    capture(page, "evidence")
    page.locator("#mailEdit .primary").click()
    expect(page.locator("dialog .mailTag")).to_have_text("Confirmed")
    page.locator("#dialog [data-act=close]").click()
    page.locator("#suggestedTasks [data-act=mail-add]").scroll_into_view_if_needed()
    capture(page, "suggestions")
    page.locator("#suggestedTasks [data-act=mail-add]").click()
    expect(page.locator("#myWeekTasks")).to_contain_text("Problem Set 2")
    expect(page.locator("#focusTask option")).to_have_count(2)
    page.locator("#timer .focusSearch").click()
    expect(page.locator("#focusMatches")).to_contain_text("General study")
    page.locator("#focusQuery").fill("problem set")
    expect(page.locator("#focusMatches button")).to_have_count(1)
    page.locator("#focusMatches button").click()
    page.locator("#timer [data-act=start]").click()
    expect(page.locator("#timer .currentFocus")).to_contain_text("Problem Set 2")
    page.locator("#timer [data-act=finish]").click()
    expect(page.locator("#focusTask")).to_be_visible()
    page.locator("#myWeekTasks .mine").hover()
    page.locator("#myWeekTasks .pickRemove").click()
    expect(page.locator("#focusTask option")).to_have_count(1)
    page.locator("#suggestedTasks [data-act=mail-add]").click()
    expect(page.locator("#focusTask option")).to_have_count(2)
    capture(page, "picked")
    assert "Problem Set" not in page.evaluate(
        "JSON.stringify([localStorage,sessionStorage])"
    )
    assert "BA 1200" not in page.evaluate(
        "JSON.stringify([localStorage,sessionStorage])"
    )
    print(
        "Verified review, class, week, focus and undo at",
        page.viewport_size["width"],
        flush=True,
    )


def check_restart(page):
    page.reload()
    expect(page.locator("#myWeekTasks")).to_contain_text("Problem Set 2")
    expect(page.locator("#focusTask option")).to_have_count(2)
    page.locator("#timer [data-act=history]").click()
    expect(page.locator("dialog")).to_contain_text("Problem Set 2")


def main():
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM") or shutil.which("chromium")
        )
        home = Path(folder)
        errors = []
        for width in (1280, 390):
            folder = home / str(width)
            folder.mkdir()
            with running(folder):
                page = browser.new_page(
                    viewport={"width": width, "height": 850}, has_touch=width < 500
                )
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
                print("Verified Quercus recovery at", width, flush=True)
                check_mail(page)
            with running(folder):
                check_restart(page)
            page.close()
            print("Verified restart and timer history at", width, flush=True)
        browser.close()
        assert not errors, errors


if __name__ == "__main__":
    main()
