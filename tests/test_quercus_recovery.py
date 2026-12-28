"""Offline launches and recovery of an already verified Quercus account."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from email.utils import formatdate
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
from fastapi.testclient import TestClient

from desktop import launcher
from nortivation import app as server
from nortivation import connections as conn
from nortivation import store


class Launches(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.personal = self.home / ".nortivation"
        self.personal.mkdir()
        self.env = self.personal / ".env"

    def launch(self, desktop=False, **overrides):
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(
                ("NORTIVATION_", "NORTHWEEK_", "CANVAS_", "CALENDAR_FEED")
            )
        }
        env.update(HOME=str(self.home), USERPROFILE=str(self.home), **overrides)
        # A fresh interpreter ensures dotenv and the session cache really are reset.
        code = """
import json, sys
from pathlib import Path
sys.frozen = %r
sys.path.insert(0, %r)
from nortivation import connections as c
from unittest.mock import patch
with patch.object(sys, "platform", "darwin"):
    print(json.dumps([c.DEV, c.mac_restore_preference(), c.CANVAS, c.FEED]))
""" % (desktop, str(store.ROOT))
        out = subprocess.check_output(
            [sys.executable, "-c", code], cwd=self.home, env=env, text=True
        )
        return json.loads(out)

    @unittest.skipUnless(os.name == "posix", "Mac source fallback")
    def test_flag_survives_source_desktop_and_relaunch_without_importing_other_settings(
        self,
    ):
        self.env.write_text(
            "NORTIVATION_QUERCUS_DEV=1\nCALENDAR_FEED=https://example.org/a.ics\n"
        )
        (self.home / ".env").write_text("CANVAS_BASE=https://example.org\n")
        self.assertEqual(self.launch(), [False, True, conn.QUERCUS, ""])
        self.assertEqual(
            self.launch(True), [True, False, conn.QUERCUS, "https://example.org/a.ics"]
        )
        self.assertTrue(self.launch()[1])
        self.env.unlink()
        self.assertFalse(self.launch()[1])

    @unittest.skipUnless(os.name == "posix", "Mac source fallback")
    def test_only_this_profile_and_school_and_explicit_off_wins(self):
        self.env.write_text("NORTIVATION_QUERCUS_DEV=1\n")
        for override in [
            {"NORTIVATION_QUERCUS_DEV": "0"},
            {"NORTHWEEK_QUERCUS_DEV": "0"},
            {"CANVAS_BASE": "https://example.org"},
            {"NORTIVATION_HOME": str(self.home / "another")},
        ]:
            self.assertFalse(any(self.launch(**override)[:2]))
        self.env.write_text("NORTHWEEK_QUERCUS_DEV=1\n")
        self.assertTrue(self.launch()[1])
        self.env.write_text("NORTIVATION_QUERCUS_DEV=0\nNORTHWEEK_QUERCUS_DEV=1\n")
        self.assertFalse(self.launch()[1])
        self.env.write_text(
            "NORTIVATION_QUERCUS_DEV=1\nCANVAS_BASE=https://example.org\n"
        )
        self.assertFalse(self.launch()[1])


class Recovery(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "HOME", self.home))
        self.enterContext(patch.object(conn, "CANVAS", conn.QUERCUS))
        self.enterContext(patch.object(conn, "DEV", True))
        self.enterContext(patch.object(conn, "_session", {}))
        self.enterContext(patch.object(conn, "RESTORE_SAVED", False))
        self.vault = MagicMock()
        self.enterContext(patch.object(conn, "mac_vault", return_value=self.vault))
        self.client = TestClient(
            server.app,
            base_url=conn.ORIGIN,
            headers={"X-Nortivation": "1", "Origin": conn.ORIGIN},
        )
        self.addCleanup(self.client.close)
        self.secret = "synthetic-temporary-fixture"
        with store.db() as s:
            s["auth"]["canvas"] = dict(
                developer=True,
                user="7",
                host=conn.QUERCUS,
                expires=int(time.time()) + 6000,
                remember=True,
                vaultVersion=2,
                slot=self.id(),
            )
            s["baseline"] = conn.source_id(s)
            s["lastSync"] = 123
            s["tasks"]["canvas-1-2"] = dict(
                id="canvas-1-2",
                course="ABC",
                source="Canvas",
                title="Lab",
                due=None,
                submitted=False,
                checked=True,
                done=True,
            )
        self.rows = self.enterContext(patch.object(conn, "CourseRows", return_value=[]))

    def state(self):
        result = self.client.get("/api/state")
        self.assertNotIn(self.secret, result.text)
        self.assertNotIn(self.id(), result.text)
        return result.json()

    def prepare_notices(self):
        with store.db() as s:
            s["term"] = dict(
                name="Winter",
                start="2027-01-04",
                end="2027-04-25",
                skip=[],
                meetings=[
                    dict(
                        code="ABC123",
                        section="TUT0101",
                        day=3,
                        start="10:00",
                        end="11:00",
                        room="SS",
                        repeat=1,
                    )
                ],
            )
            s["canvasCourses"] = [dict(id=1, code="ABC123", termName="Winter 2027")]

    def test_cold_notice_worker_defers_unlock_to_the_assignment_sync(self):
        self.prepare_notices()
        self.vault.get_password.return_value = self.secret
        with patch.object(
            server.updates, "read_source", return_value=([], False)
        ) as read:
            server.updates.scan(force=True)
            self.vault.get_password.assert_not_called()
            read.assert_not_called()

    def test_slot_replaced_during_unlock_cannot_issue_a_request_or_repopulate_cache(
        self,
    ):
        def get_password(*args):
            with store.db() as s:
                s["auth"]["canvas"]["slot"] = "replacement"
                s["schoolGeneration"] = 1
            return self.secret

        self.vault.get_password.side_effect = get_password
        self.assertEqual(server.sync(), "discarded")
        self.assertNotIn(self.id(), conn._session)
        self.rows.assert_not_called()
        self.assertEqual(self.state()["lastSync"], 123)

    def test_current_expiry_during_pull_does_not_overwrite_history(self):
        def fetch(*args):
            with store.db() as s:
                s["auth"]["canvas"]["expires"] = int(time.time()) - 1
            return []

        with patch.object(conn, "pull", side_effect=fetch):
            self.assertEqual(server.sync(), "discarded")
        state = self.state()
        self.assertEqual(state["developer"]["status"], "Expired")
        self.assertIn("canvas-1-2", state["tasks"])
        self.assertEqual(state["lastSync"], 123)

    def test_notice_retry_after_applies_to_same_account_assignment_requests(self):
        self.prepare_notices()
        conn._session[self.id()] = self.secret
        error = httpx.HTTPStatusError(
            "throttled",
            request=httpx.Request("GET", conn.QUERCUS),
            response=httpx.Response(429, headers={"Retry-After": "600"}),
        )
        with patch.object(server.updates, "read_source", side_effect=error) as read:
            server.updates.scan(force=True)
            server.updates.scan(force=True)
            read.assert_called_once()
        with patch.object(conn, "pull", return_value=[]) as fetch:
            self.assertEqual(server.manual_sync()["status"], "waiting")
            fetch.assert_not_called()
            with patch.object(time, "time", return_value=time.time() + 650):
                self.assertEqual(server.sync(scheduled=True), "synced")
        self.assertEqual(fetch.call_count, 1)
        self.assertFalse(self.state()["error"])

    def test_forbidden_optional_resource_waits_for_a_manual_check(self):
        self.prepare_notices()
        conn._session[self.id()] = self.secret
        denied = httpx.HTTPStatusError(
            "restricted",
            request=httpx.Request("GET", conn.QUERCUS),
            response=httpx.Response(403),
        )
        with patch.object(server.updates, "read_source", side_effect=denied) as read:
            server.updates.scan()
            first = read.call_count
            self.assertGreater(first, 0)
            with patch.object(time, "time", return_value=time.time() + 1800):
                server.updates.scan()
                self.assertEqual(read.call_count, first)
                server.updates.scan(force=True)
                self.assertEqual(read.call_count, 2 * first)
        self.assertFalse(self.state()["error"])
        self.assertIn("canvas-1-2", self.state()["tasks"])

    def test_cold_keychain_failure_is_actionable_no_repeated_prompts_then_manual_retry(
        self,
    ):
        self.vault.get_password.side_effect = RuntimeError(self.secret)
        before = self.state()
        self.vault.get_password.assert_not_called()
        for _ in range(4):
            server.sync(scheduled=True)
        err = self.state()
        self.assertEqual(err["developer"]["status"], "Keychain unavailable")
        self.assertEqual(err["tasks"], before["tasks"])
        self.assertEqual(err["lastSync"], 123)
        self.vault.get_password.assert_called_once()
        self.rows.assert_not_called()
        self.vault.get_password.side_effect = None
        self.vault.get_password.return_value = self.secret
        self.client.post("/api/sync").raise_for_status()
        after = self.state()
        self.assertEqual(after["developer"]["status"], "Connected")
        self.assertFalse(after["error"])
        self.assertGreater(after["lastSync"], 123)
        self.assertEqual(self.vault.get_password.call_count, 2)
        server.sync()
        self.assertEqual(self.vault.get_password.call_count, 2)
        self.assertNotIn(
            self.secret.encode(), (self.home / "planner.sqlite3").read_bytes()
        )

    def test_missing_entry_requires_explicit_recovery(self):
        self.vault.get_password.return_value = None
        server.sync()
        self.assertEqual(self.state()["developer"]["status"], "Keychain unavailable")
        self.assertEqual(self.state()["lastSync"], 123)
        self.rows.assert_not_called()

    def test_explicit_pause_never_reads_keychain_or_erases_the_last_snapshot(self):
        with patch.object(conn, "DEV", False):
            for _ in range(3):
                server.sync()
            state = self.state()
            self.assertEqual(state["developer"]["status"], "Paused")
            self.assertEqual(state["lastSync"], 123)
            self.assertIn("canvas-1-2", state["tasks"])
            self.vault.get_password.assert_not_called()
            self.rows.assert_not_called()

    def test_wrong_school_cannot_use_a_saved_personal_credential(self):
        with patch.object(conn, "CANVAS", "https://example.org"):
            server.sync()
            self.vault.get_password.assert_not_called()
            self.rows.assert_not_called()
            self.assertFalse(self.state()["developer"]["enabled"])
            self.assertEqual(self.state()["lastSync"], 123)

    def test_stale_success_and_error_never_touch_same_user_replacement(self):
        for failure in (True, False):

            def replace(*args, failure=failure):
                with store.db() as state:
                    state["auth"]["canvas"]["slot"] += "-new"
                    state["lastSync"] += 1
                if failure:
                    raise httpx.HTTPStatusError(
                        "fixture",
                        request=httpx.Request("GET", conn.QUERCUS),
                        response=httpx.Response(401),
                    )
                return []

            with patch.object(conn, "pull", side_effect=replace):
                self.assertEqual(server.sync(), "discarded")
            self.assertIn("canvas-1-2", self.state()["tasks"])
            self.assertFalse(self.state()["error"])

    def test_disconnect_during_pull(self):
        def disconnect(*args):
            server.disconnect("canvas")
            return []

        with patch.object(conn, "pull", side_effect=disconnect):
            self.assertEqual(server.sync(), "discarded")
        self.assertFalse(self.state()["canvas"])
        self.assertEqual(self.state()["lastSync"], 0)

    def test_forbidden_and_retry_after_backoff(self):
        def http(status, retry=""):
            return httpx.HTTPStatusError(
                "fixture",
                request=httpx.Request("GET", conn.QUERCUS),
                response=httpx.Response(status, headers={"Retry-After": retry}),
            )

        stamp = int(time.time())
        for error, label in [
            (http(403), "Access denied"),
            (http(429, "720"), "Rate limited"),
            (
                http(503, formatdate(stamp + 720, usegmt=True)),
                "Temporarily unavailable",
            ),
            (httpx.ConnectError("network"), "Offline"),
        ]:
            with store.db() as state:
                state.pop("schoolFailure", None)
            with patch.object(conn, "pull", side_effect=error) as pull:
                server.sync(scheduled=True)
                self.assertEqual(self.state()["schoolFailure"]["label"], label)
                self.assertIn("canvas-1-2", self.state()["tasks"])
                server.sync(scheduled=True)
                if label in ("Rate limited", "Temporarily unavailable"):
                    self.assertEqual(server.manual_sync()["status"], "waiting")
                    self.assertGreaterEqual(
                        self.state()["schoolFailure"]["retryAfter"], stamp + 720
                    )
                pull.assert_called_once()
            with (
                patch.object(
                    conn, "pull", return_value=list(self.state()["tasks"].values())
                ),
                patch.object(time, "time", return_value=stamp + 750),
            ):
                if label == "Access denied":
                    self.assertEqual(server.sync(scheduled=True), "blocked")
                    server.manual_sync()
                else:
                    self.assertEqual(server.sync(scheduled=True), "synced")
                self.assertFalse(self.state()["error"])
                self.assertIsNone(self.state()["schoolFailure"])

    def test_header_and_existing_service_identification(self):
        self.assertEqual(self.client.get("/").headers["X-Nortivation-Launch"], "source")
        with patch.object(launcher.http.client, "HTTPConnection") as connect:
            reply = connect.return_value.getresponse.return_value
            reply.status = 200
            reply.read.return_value = (
                b'<title>Nortivation</title><script src="/app.js"></script>'
            )
            for value, expected in [
                ("source", "source"),
                ("desktop", "desktop"),
                (None, "unknown"),
                ("nonsense", "unknown"),
            ]:
                reply.getheader.return_value = value
                self.assertEqual(launcher.existing_planner(), expected)
            reply.read.return_value = b"<title>Other service</title>"
            self.assertFalse(launcher.existing_planner())
