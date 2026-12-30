"""Exercise the real Settings action, database and restart with an offline Mac fixture."""

import os
import runpy
import shutil
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from playwright.sync_api import expect, sync_playwright

from checks.browser import URL, capture, running

FAKE = "mock-only-quercus-value"
SLOT = "fixture-only-slot"
PROFILE = "/api/v1/users/self/profile"


def server():
    home = Path.home()
    if (
        os.getenv("PYTHON_DOTENV_DISABLED") != "1"
        or os.getenv("NORTIVATION_HOME") != str(home / "profile")
        or not (home / "quercus-fixture").is_file()
        or (home / ".nortivation" / ".env").exists()
    ):
        raise SystemExit("Only run inside the temporary Quercus fixture.")
    from nortivation import startup

    # Start each subprocess from scratch, as an installed Mac copy would.
    # Never enable the real Keychain or import a project .env.
    del os.environ["PYTHON_DOTENV_DISABLED"], os.environ["NORTIVATION_HOME"]
    startup.sys = SimpleNamespace(platform="darwin", frozen=True, argv=["Nortivation"])
    from nortivation import app, store
    from nortivation import connections as conn

    app.sys = startup.sys
    assert store.HOME == home / ".nortivation" and not conn.DEV
    with store.db() as s:
        if not s["auth"]:
            s["auth"]["canvas"] = dict(
                user="18235",
                developer=True,
                host=conn.QUERCUS,
                remember=True,
                expires=int(time.time()) + 24 * 86400,
                slot=SLOT,
                vaultVersion=2,
            )
            s.update(
                baseline=conn.source_id(s),
                lastSync=int(time.time()) - 3 * 86400,
                error=app.LEGACY_PAUSE,
                canvasCourses=[dict(id=21, code="ABC123")],
            )
            s["tasks"]["canvas-21-12"] = dict(
                id="canvas-21-12",
                title="Saved report",
                course="ABC123",
                source="Canvas",
                due=None,
                checked=False,
                done=False,
                submitted=False,
            )

    def record(action):
        with (home / "access").open("a") as f:
            print(action, file=f)

    def unlock(service, slot):
        assert slot == SLOT
        record("keychain")
        return None if (home / "locked").exists() else FAKE

    def reply(request):
        path = request.url.path
        record(path)
        assert request.method == "GET" and request.url.host == "q.utoronto.ca"
        assert request.headers["Authorization"] == "Bearer " + FAKE
        if path == PROFILE:
            deadline = time.monotonic() + 12
            while (home / "hold").exists() and time.monotonic() < deadline:
                time.sleep(0.04)
        return httpx.Response(
            200,
            json={
                PROFILE: {"id": 18235},
                "/api/v1/courses": [{"id": 21, "course_code": "ABC123"}],
                "/api/v1/courses/21/assignments": [
                    {"id": 12, "name": "Updated report"}
                ],
            }[path],
        )

    real = httpx.Client
    vault = SimpleNamespace(get_password=unlock)
    with (
        patch.object(conn, "mac_vault", return_value=vault),
        patch.object(
            httpx,
            "Client",
            side_effect=lambda **kw: real(transport=httpx.MockTransport(reply), **kw),
        ),
    ):
        runpy.run_module("run", run_name="__main__")


def state(page):
    response = page.request.get(URL + "/api/state", headers={"X-Nortivation": "1"})
    assert response.ok
    assert not any(k in response.text() for k in (SLOT, FAKE, "resumeOnMac"))
    return response.json()


def exercise(browser, home, width):
    home.mkdir()
    errors = []
    posts = []
    zh = width < 500
    ctx = browser.new_context(
        viewport={"width": width, "height": 850},
        locale="zh-CN" if zh else "en-CA",
        has_touch=zh,
    )

    def local_only(route):
        req = route.request
        if not req.url.startswith(URL + "/"):
            errors.append("Unexpected request")
            return route.abort()
        if req.url.endswith("/api/quercus/saved-sync"):
            posts.append(req.post_data_json)
        route.continue_()

    ctx.route("**/*", local_only)
    ctx.on("weberror", lambda e: errors.append(str(e.error)))
    page = ctx.new_page()
    page.set_default_timeout(8000)
    panel = page.locator(".schoolPanel")
    badge = panel.locator(".connectionState")
    resume = panel.locator('[data-act="resumeQuercus"]')
    settings = page.locator('#tools [data-act="settings"]')
    access = home / "access"
    with running(home, quercus=True):
        page.goto(URL)
        old = state(page)
        assert old["launch"] == "desktop"
        assert old["developer"]["status"] == "Paused"
        (page.locator('#banner [data-id="quercus"]') if zh else settings).click()
        expect(badge).to_have_text("Paused")
        expect(resume).to_be_in_viewport(ratio=1)
        expect(resume).to_contain_text("恢复同步")
        expect(panel.locator('[data-act="disconnect"]')).to_be_hidden()
        expect(panel.locator('[data-act="sync"]')).to_have_count(0)
        expect(panel).not_to_contain_text("QUERCUS_DEV")
        expect(panel.locator('[data-act="testQuercus"]')).to_have_count(0)
        capture(page, "quercus-paused")
        assert not access.exists()
        (home / ("locked" if zh else "hold")).touch()
        resume.click()
        if zh:
            expect(badge).to_have_text("Keychain unavailable")
            expect(panel).to_contain_text("钥匙串")
            expect(panel).not_to_contain_text("已开启自动同步")
            expect(panel.locator(".savedSchool")).to_contain_text("请解锁")
            assert state(page)["lastSync"] == old["lastSync"]
            assert access.read_text().splitlines() == ["keychain"]
            capture(page, "quercus-locked")
            (home / "locked").unlink()
            panel.locator('[data-act="sync"]').click()
        else:
            expect(panel.locator(".busy")).to_be_visible()
            expect(resume).to_have_count(0)
            capture(page, "quercus-checking")
            (home / "hold").unlink()
        expect(badge).to_have_text("Connected")
        expect(panel.locator(".savedSchool.active")).to_be_visible()
        expect(panel).to_contain_text(
            "已开启自动同步" if zh else "Automatic sync is on"
        )
        assert posts == [dict(action="resume", confirm=True, generation=0)]
        current = state(page)
        assert not current["error"] and not current["developer"]["enabled"]
        assert current["lastSync"] > old["lastSync"]
        assert current["tasks"]["canvas-21-12"]["title"] == "Updated report"
        capture(page, "quercus-connected")
        page.goto("about:blank")
    assert access.read_text().splitlines().count(PROFILE) == 1
    with running(home, quercus=True):
        page.goto(URL)
        settings.click()
        expect(badge).to_have_text("Connected")
        expect(panel.locator(".savedSchool.active")).to_be_visible()
        assert access.read_text().splitlines().count(PROFILE) == 2
        panel.locator('[data-act="pauseQuercus"]').click()
        expect(resume).to_be_visible()
        expect(badge).to_have_text("Paused")
        assert posts[1:] == [dict(action="pause", confirm=True, generation=1)]
        page.goto("about:blank")
    history = access.read_text()
    with running(home, quercus=True):
        page.goto(URL)
        settings.click()
        expect(resume).to_be_in_viewport(ratio=1)
        assert state(page)["tasks"]["canvas-21-12"]["title"] == "Updated report"
        ctx.close()
    assert access.read_text() == history
    assert not (home / ".nortivation" / ".env").exists()
    assert FAKE.encode() not in (home / ".nortivation" / "planner.sqlite3").read_bytes()
    assert not errors, errors
    print(
        f"Verified Quercus resume, automatic restart and persistent pause at {width}",
        flush=True,
    )


def main():
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM") or shutil.which("chromium")
        )
        for width in (1280, 390, 320):
            exercise(browser, Path(temp) / str(width), width)
        browser.close()


if __name__ == "__main__":
    if sys.argv[1:] == ["--server"]:
        server()
    else:
        main()
