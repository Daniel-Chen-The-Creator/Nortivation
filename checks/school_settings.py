"""Ordinary desktop user, no developer flag. Run offline with python -m checks.school_settings."""

import os
import runpy
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from playwright.sync_api import expect, sync_playwright

from checks.browser import URL, capture, running
from checks.quercus_resume import state

FEED = "https://q.utoronto.ca/feeds/calendars/user_private_fixture.ics"
ICS = b"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:school-1
DTSTART:20270107T180000Z
SUMMARY:Midterm [ABC123]
END:VEVENT
END:VCALENDAR
"""


def server():
    home = Path.home()
    if (
        os.getenv("NORTIVATION_HOME") != str(home / "profile")
        or os.getenv("PYTHON_DOTENV_DISABLED") != "1"
        or not (home / "calendar-fixture").is_file()
    ):
        raise SystemExit("Run only in the offline fixture")
    from nortivation import app, calendar_assist, calendar_link
    from nortivation import connections as conn

    def reply(req):
        assert str(req.url) == FEED and req.method == "GET"
        with (home / "reads").open("a") as log:
            print("read", file=log)
        return httpx.Response(200, content=ICS)

    def portal():
        return [sys.executable, str(home / "demo.py")]

    real = httpx.Client
    storage = SimpleNamespace(
        protect=lambda value: b"test", unprotect=lambda value: FEED
    )
    with (
        patch.object(calendar_assist, "available", return_value=True),
        patch.object(calendar_assist, "command", side_effect=portal),
        patch.object(calendar_link, "sys", SimpleNamespace(platform="win32")),
        patch.object(calendar_link, "dpapi", return_value=storage),
        patch.object(conn, "mac_vault", return_value=None),
        patch.object(app, "sys", SimpleNamespace(frozen=True)),
        patch.object(
            httpx,
            "Client",
            side_effect=lambda **kw: real(transport=httpx.MockTransport(reply), **kw),
        ),
    ):
        runpy.run_module("run", run_name="__main__")


def exercise(browser, home, width):
    home.mkdir()
    manual = width < 400
    errors = []
    ctx = browser.new_context(
        viewport={"width": width, "height": 850},
        locale="zh-CN" if width < 800 else "en-CA",
        has_touch=manual,
    )
    ctx.on("weberror", lambda event: errors.append(str(event.error)))

    def local(route):
        if not route.request.url.startswith(URL + "/"):
            errors.append("External request")
            return route.abort()
        route.continue_()

    ctx.route("**/*", local)
    page = ctx.new_page()
    page.set_default_timeout(9000)
    settings = page.locator('#tools [data-act="settings"]')
    panel = page.locator(".schoolPanel")
    badge = panel.locator(".connectionState")
    start = panel.locator('[data-act="setupCalendar"]')
    resume = panel.locator('[data-act="resumeQuercus"]')
    pause = panel.locator('[data-act="pauseQuercus"]')
    demo = home / "demo.py"
    with running(home, calendar=True):
        page.goto(URL)
        settings.click()
        expect(start).to_be_in_viewport(ratio=1)
        expect(panel.locator('[data-act="testQuercus"]')).to_have_count(0)
        capture(page, "school-start")
        assert not (home / "reads").exists()
        if not manual:
            demo.write_text(
                'import sys\ninput()\nprint("signin",flush=True)\nsys.stdin.read()\n'
            )
            start.click()
            panel.locator('[data-act="cancelCalendar"]').click()
            expect(start).to_be_visible()
            assert not (home / "reads").exists()
        outcome = "unavailable" if manual else "feed " + FEED
        demo.write_text(
            'input()\nprint("signin",flush=True)\nprint(' + repr(outcome) + ")\n"
        )
        start.click()
        if manual:
            field = panel.locator("#feedForm input")
            expect(field).to_be_visible()
            expect(field).to_have_attribute("type", "password")
            capture(page, "school-fallback")
            field.fill(FEED)
            panel.locator("#feedForm button").click()
        expect(badge).to_have_text("Calendar feed active")
        expect(panel.locator(".savedSchool.active")).to_be_visible()
        assert (home / "reads").read_text().splitlines() == ["read"]
        assert FEED not in page.content()
        assert FEED not in page.evaluate(
            "JSON.stringify([localStorage,sessionStorage])"
        )
        saved = state(page)
        assert (
            saved["developer"] is None and saved["lastSync"] and FEED not in str(saved)
        )
        assert next(iter(saved["tasks"].values()))["title"] == "Midterm"
        capture(page, "school-on")
        pause.click()
        expect(resume).to_be_visible()
        expect(badge).to_have_text("Paused")
        capture(page, "school-resume")
        page.goto("about:blank")
    with running(home, calendar=True):
        page.goto(URL)
        settings.click()
        expect(resume).to_be_in_viewport(ratio=1)
        assert (home / "reads").read_text().splitlines() == ["read"]
        resume.click()
        expect(badge).to_have_text("Calendar feed active")
        expect(pause).to_be_visible()
        assert state(page)["tasks"] == saved["tasks"]
        page.goto("about:blank")
    with running(home, calendar=True):
        page.goto(URL)
        settings.click()
        expect(badge).to_have_text("Calendar feed active")
        assert (home / "reads").read_text().splitlines() == ["read"] * 3
        panel.locator(".schoolManage summary").click()
        page.once("dialog", lambda d: d.accept())
        panel.locator('[data-act="removeFeed"]').click()
        expect(start).to_be_visible()
        assert not state(page)["feed"]
        ctx.close()
    assert not errors, errors
    print(
        "Verified desktop calendar setup, pause, resume, restart and removal at",
        width,
        flush=True,
    )


def main():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        with pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM") or shutil.which("chromium")
        ) as browser:
            for width in (1280, 390):
                exercise(browser, Path(tmp) / str(width), width)


if __name__ == "__main__":
    if sys.argv[1:] == ["--server"]:
        server()
    else:
        main()
