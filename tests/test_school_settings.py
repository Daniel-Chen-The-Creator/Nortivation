"""Exercise the shared calendar and school-approved OAuth controls entirely offline."""

import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from fastapi.testclient import TestClient

from nortivation import app, store
from nortivation import calendar_assist as assist
from nortivation import calendar_link as link
from nortivation import connections as conn

URL = conn.QUERCUS + "/feeds/calendars/user_testonly.ics"
EVENT = b"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:one
DTSTART:20271221T180000Z
SUMMARY:Review [ABC123]
END:VEVENT
END:VCALENDAR
"""
SETUP = "/api/quercus/calendar-setup"
SAVED = "/api/quercus/saved-sync"


class SchoolSettings(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.vault = Mock()
        self.vault.get_password.return_value = URL
        self.platform = SimpleNamespace(platform="darwin")
        self.dpapi = Mock()
        self.dpapi.protect.return_value = b"protected"
        self.dpapi.unprotect.return_value = URL
        for mod, name, value in [
            (store, "HOME", self.home),
            (conn, "FEED", ""),
            (conn, "CANVAS", conn.QUERCUS),
            (conn, "DEV", False),
            (conn, "mac_vault", lambda: self.vault),
            (link, "sys", self.platform),
            (link, "_cache", {}),
            (link, "dpapi", lambda: self.dpapi),
            (assist, "_active", None),
            (app, "flows", {}),
            (app, "wake", Mock()),
            (app.updates, "request", Mock()),
        ]:
            self.enterContext(patch.object(mod, name, value))
        self.headers = {"X-Nortivation": "1", "Origin": conn.ORIGIN}
        self.client = TestClient(app.app, base_url=conn.ORIGIN, headers=self.headers)
        self.addCleanup(self.client.close)
        self.calls = []
        self.response = None
        real = httpx.Client
        self.enterContext(
            patch.object(
                httpx,
                "Client",
                side_effect=lambda **kw: real(
                    transport=httpx.MockTransport(self.reply), **kw
                ),
            )
        )

    def reply(self, req):
        self.calls.append(req.url.path)
        self.assertEqual(req.method, "GET")
        self.assertEqual(req.url.host, "q.utoronto.ca")
        if self.response:
            return self.response(req)
        if req.url.path == "/api/v1/courses":
            self.assertEqual(req.headers["Authorization"], "Bearer fake")
            return httpx.Response(200, json=[{"id": 1, "course_code": "ABC123"}])
        if req.url.path == "/api/v1/courses/1/assignments":
            return httpx.Response(200, json=[{"id": 5, "name": "Report"}])
        self.assertNotIn("authorization", req.headers)
        self.assertEqual(str(req.url), URL)
        return httpx.Response(200, content=EVENT)

    def state(self):
        r = self.client.get("/api/state")
        r.raise_for_status()
        for word in (
            "user_testonly",
            "calendarLink",
            "protected",
            "oauth-refresh",
            "calendarUrl",
        ):
            self.assertNotIn(word, r.text)
        return r.json()

    def post(self, path, code=200, **body):
        r = self.client.post(path, json=body)
        self.assertNotIn("user_testonly", r.text)
        self.assertEqual(r.status_code, code, r.text)
        return r.json()

    def change(self, action, generation, code=200):
        return self.post(
            SAVED, code, action=action, generation=generation, confirm=True
        ).get("status")

    def connect(self, generation=0, url=URL, code=200):
        return self.post(
            "/api/feed", code, url=url, generation=generation, confirm=True
        ).get("status")

    def verify_subscription(self):
        self.assertEqual(self.state()["schoolSync"]["kind"], "none")
        self.assertEqual(self.connect(), "synced")
        first = self.state()
        self.assertGreater(first["lastSync"], 0)
        self.assertEqual(first["schoolSync"]["kind"], "calendar")
        self.assertEqual(first["schoolSync"]["action"], "pause")
        self.assertEqual(len(first["tasks"]), 1)
        self.assertTrue(first["customFeed"])
        self.assertNotIn(URL.encode(), (self.home / "planner.sqlite3").read_bytes())
        self.assertEqual(self.change("pause", 1), "paused")
        self.assertFalse(link._cache)
        self.change("resume", 1, 409)
        self.assertEqual(app.sync(scheduled=True), "blocked")
        self.assertEqual(app.manual_sync()["status"], "blocked")
        self.assertEqual(self.calls, [httpx.URL(URL).path])
        self.assertEqual(self.state()["schoolSync"]["action"], "resume")
        self.assertEqual(self.change("resume", 2), "synced")
        link._cache.clear()
        self.assertEqual(app.sync(scheduled=True), "synced")
        self.assertEqual(first["tasks"], self.state()["tasks"])
        self.assertEqual(self.connect(3, ""), "removed")
        self.assertEqual(self.state()["schoolSync"]["kind"], "none")
        self.assertFalse(self.state()["tasks"])
        self.assertFalse(link._cache)

    def test_mac_resume_after_restart_and_remove(self):
        self.verify_subscription()
        self.vault.set_password.assert_called_once()
        self.vault.delete_password.assert_called_once()
        self.assertEqual(self.vault.get_password.call_count, 3)

    def test_windows_resume_after_restart_and_remove(self):
        self.platform.platform = "win32"
        self.verify_subscription()
        self.dpapi.protect.assert_called_once_with(URL)
        self.assertEqual(self.dpapi.unprotect.call_count, 2)
        self.vault.set_password.assert_not_called()

    def test_origin_consent_generation_and_no_leaky_validation_error(self):
        for path, params in (
            ("/api/feed", dict(url=URL)),
            (SETUP, dict(action="start")),
        ):
            body = dict(confirm=True, generation=0, **params)
            for bad in (
                dict(confirm=1),
                dict(confirm=False),
                dict(generation=True),
                dict(extra=URL),
            ):
                self.post(path, 422, **{**body, **bad})
            for headers in (
                {"Origin": "https://example.com"},
                {"Content-Type": "text/plain"},
            ):
                self.assertEqual(
                    self.client.post(path, json=body, headers=headers).status_code, 403
                )
        for url in (
            "https://q.utoronto.ca.other/user_testonly.ics",
            URL + "#a",
            URL + "\\x",
            "http://q.utoronto.ca/user_testonly.ics",
            URL.replace(".ics", ".txt"),
        ):
            self.connect(url=url, code=422)
        self.connect(1, code=409)
        self.assertFalse(self.calls)
        self.assertFalse(self.state()["feed"])

    def test_automatic_setup_uses_same_commit_path_and_never_exposes_link(self):
        def start(generation, save):
            return dict(
                id="local", status=save(URL, generation, lambda: False), active=False
            )

        with (
            patch.object(assist, "available", return_value=True),
            patch.object(assist, "start", side_effect=start) as run,
        ):
            args = dict(confirm=True, action="start", generation=0)
            self.assertEqual(self.post(SETUP, **args)["status"], "synced")
            self.post(SETUP, 409, **args)
            run.assert_called_once()
        self.assertEqual(
            app.save_portal_calendar(conn.QUERCUS + "/random.ics", 1, lambda: False),
            "failed",
        )
        self.assertEqual(self.state()["schoolSync"]["action"], "pause")

    def test_no_replacement_or_network_on_unrelated_calendar(self):
        self.connect()
        old = self.state()
        other = URL.replace("testonly", "other")
        self.assertEqual(app.save_calendar(other, 1), "changed")
        self.connect(1, other, 409)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.state()["tasks"], old["tasks"])
        self.assertEqual(self.state()["lastSync"], old["lastSync"])

    def test_locked_storage_one_attempt_then_explicit_retry(self):
        self.connect()
        link._cache.clear()
        self.vault.get_password.return_value = URL.replace("testonly", "other")
        self.assertEqual(app.sync(scheduled=True), "failed")
        self.assertEqual(app.sync(scheduled=True), "blocked")
        self.assertEqual(self.state()["schoolFailure"]["label"], "Calendar locked")
        self.assertEqual(len(self.calls), 1)
        self.vault.get_password.return_value = URL
        self.assertEqual(app.manual_sync()["status"], "synced")
        self.assertIsNone(self.state()["schoolFailure"])

    def test_no_fallback_to_plaintext_after_secure_storage_failure(self):
        self.vault.set_password.side_effect = RuntimeError(URL)
        self.connect(code=409)
        self.assertFalse(self.state()["feed"])
        self.assertNotIn(URL.encode(), (self.home / "planner.sqlite3").read_bytes())

    def test_cancelled_or_invalid_calendar_and_rate_limit(self):
        self.assertEqual(app.save_calendar(URL, 0, lambda: True), "discarded")
        self.assertFalse(self.calls)
        self.response = lambda r: httpx.Response(200, text="School login")
        self.assertEqual(app.save_calendar(URL, 0), "failed")
        self.response = lambda r: httpx.Response(
            302, headers={"Location": "https://example.com/"}
        )
        self.assertEqual(app.save_calendar(URL, 0), "failed")
        self.response = lambda r: httpx.Response(429, headers={"Retry-After": "600"})
        self.assertEqual(app.save_calendar(URL, 0), "waiting")
        self.assertEqual(app.save_calendar(URL, 0), "waiting")
        self.assertEqual(len(self.calls), 3)
        self.vault.set_password.assert_not_called()
        self.assertFalse(self.state()["lastSync"])

    def test_pause_during_pull_ignores_late_result_and_keeps_tasks(self):
        self.connect()
        before = self.state()

        def slow(req):
            self.assertEqual(app.change_saved_sync("pause", 1)["status"], "paused")
            return httpx.Response(200, content=EVENT.replace(b"Review", b"Discard me"))

        self.response = slow
        self.assertEqual(app.sync(), "discarded")
        self.assertEqual(self.state()["tasks"], before["tasks"])
        self.assertEqual(self.state()["schoolSync"]["action"], "resume")

    def test_old_subscription_and_selected_week_survive_upgrade(self):
        with store.db() as s:
            s["calendarUrl"] = URL
            store.reconcile(
                s, list(conn.calendar_rows(EVENT, s["zone"])), conn.source_id(s), 100
            )
            item = next(iter(s["tasks"].values()))
            item.update(checked=True, done=True, weekPicks={"2027-12-20": True})
        self.change("pause", 0)
        self.assertEqual(self.change("resume", 1), "synced")
        current = self.state()
        item = next(iter(current["tasks"].values()))
        self.assertTrue(item["done"])
        self.assertEqual(item["weekPicks"], {"2027-12-20": True})
        self.assertEqual(self.connect(2), "synced")
        with store.db() as s:
            self.assertNotIn("calendarUrl", s)
            self.assertIn("calendarLink", s)
        self.assertEqual(current["tasks"], self.state()["tasks"])

    def auth(self, user="1"):
        return dict(
            user=user,
            host=conn.CANVAS,
            access="fake",
            expires=time.time() + 9000,
            refresh="oauth-refresh",
            courseUpdates=True,
        )

    def oauth(self, user="1"):
        with (
            patch.object(conn, "enabled", return_value=True),
            patch.object(conn, "exchange", return_value=self.auth(user)),
        ):
            self.client.post("/api/connect/canvas").raise_for_status()
            key = app.flows["canvas"][0]
            return self.client.get(
                "/callback/canvas",
                params=dict(state=key, code="fake"),
                follow_redirects=False,
            ).headers["location"]

    def test_oauth_reconnect_pause_resume_and_account_guard(self):
        self.assertEqual(self.oauth(), "/#connected")
        self.assertIn("canvas-1-5", self.state()["tasks"])
        self.assertEqual(self.state()["schoolSync"]["kind"], "oauth")
        self.assertEqual(self.oauth("2"), "/#failed")
        gen = self.state()["schoolSync"]["generation"]
        self.assertEqual(self.change("pause", gen), "paused")
        self.assertEqual(app.sync(scheduled=True), "blocked")
        with self.assertRaises(conn.DevelopmentPaused):
            conn.token("canvas")
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.change("resume", gen + 1), "synced")
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(self.oauth(), "/#connected")
        self.assertIn("canvas-1-5", self.state()["tasks"])

    def test_removed_calendar_is_not_recreated_by_a_late_repair(self):
        self.connect()

        def remove(req):
            app.remove_calendar(1)
            return httpx.Response(200, content=EVENT)

        self.response = remove
        self.assertEqual(app.save_calendar(URL, 1), "discarded")
        self.vault.set_password.assert_called_once()
        self.vault.delete_password.assert_called_once()
        self.assertFalse(self.state()["feed"])
        self.assertFalse(link._cache)

    def test_pause_during_oauth_refresh_keeps_rotation_without_reading_courses(self):
        with store.db() as s:
            s["auth"]["canvas"] = dict(self.auth(), expires=1)

        def rotate(*a, **kw):
            app.change_saved_sync("pause", 0)
            return dict(access="fake", refresh="rotated", expires=time.time() + 1000)

        with patch.object(conn, "exchange", side_effect=rotate):
            self.assertEqual(app.sync(), "discarded")
        self.assertFalse(self.calls)
        with store.db() as s:
            self.assertEqual(s["auth"]["canvas"]["refresh"], "rotated")
            self.assertTrue(conn.school_paused(s))
        self.assertEqual(self.change("resume", 1), "synced")

    def test_failed_oauth_does_not_clear_calendar(self):
        self.connect()
        before = self.state()
        self.response = lambda r: httpx.Response(403)
        self.assertEqual(self.oauth(), "/#failed")
        self.assertEqual(self.state()["tasks"], before["tasks"])
        self.assertEqual(self.state()["schoolSync"]["kind"], "calendar")


@unittest.skipUnless(sys.platform == "win32", "Windows storage API")
class WindowsStorage(unittest.TestCase):
    def test_native_round_trip(self):
        agent = link.dpapi()
        encrypted = agent.protect(URL)
        self.assertNotIn(URL.encode(), encrypted)
        self.assertEqual(agent.unprotect(encrypted), URL)
