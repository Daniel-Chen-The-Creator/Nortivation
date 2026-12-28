"""Personal Mac opt-in, explicit stop and retry. No credentials or network."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from nortivation import app, store
from nortivation import connections as conn


@unittest.skipUnless(os.name == "posix", "Mac file ownership checks")
class MacFlag(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = root / ".nortivation" / ".env"
        self.file.parent.mkdir(mode=0o700)
        self.enterContext(patch.object(Path, "home", return_value=root))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch.object(sys, "platform", "darwin"))
        self.enterContext(patch.object(conn, "CANVAS", conn.QUERCUS))

    def test_only_the_one_flag(self):
        self.assertFalse(conn.mac_restore_preference())
        self.file.write_text("GOOGLE_CLIENT_ID=example\nNORTIVATION_QUERCUS_DEV=1\n")
        self.assertTrue(conn.mac_restore_preference())
        self.assertNotIn("GOOGLE_CLIENT_ID", os.environ)
        for name in (
            "NORTHWEEK_QUERCUS_DEV",
            "NORTIVATION_QUERCUS_DEV",
            "NORTIVATION_HOME",
            "NORTHWEEK_HOME",
            "PYTHON_DOTENV_DISABLED",
        ):
            with patch.dict(os.environ, {name: "0"}):
                self.assertFalse(conn.mac_restore_preference())
        with patch.object(sys, "frozen", True, create=True):
            self.assertFalse(conn.mac_restore_preference())
        with patch.object(sys, "platform", "linux"):
            self.assertFalse(conn.mac_restore_preference())

    def test_private_path_and_host(self):
        for prefix in ("CANVAS_BASE=https://example.org\n", ""):
            self.file.write_text(prefix + "NORTIVATION_QUERCUS_DEV=1\n")
            self.assertEqual(conn.mac_restore_preference(), not prefix)
        self.file.chmod(0o666)
        self.assertFalse(conn.mac_restore_preference())
        self.file.chmod(0o600)
        moved = self.file.rename(self.file.with_name("other"))
        self.file.symlink_to(moved)
        self.assertFalse(conn.mac_restore_preference())


class Recovery(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "HOME", root))
        self.enterContext(patch.object(conn, "_session", {}))
        self.enterContext(patch.object(conn, "DEV", False))
        self.enterContext(patch.object(conn, "RESTORE_SAVED", True))
        self.enterContext(patch.object(conn, "CANVAS", conn.QUERCUS))
        self.vault = self.enterContext(patch.object(conn, "mac_vault")).return_value
        self.vault.get_password.return_value = "mock-secret"
        self.enterContext(patch.object(app.updates, "request"))
        self.enterContext(
            patch.object(httpx.Client, "send", side_effect=AssertionError)
        )
        self.auth = dict(
            developer=True,
            host=conn.QUERCUS,
            remember=True,
            slot="mock",
            user="fake",
            expires=int(time.time()) + 300,
        )
        with store.db() as s:
            s["auth"]["canvas"] = self.auth
            s["lastSync"] = 9
            s["error"] = app.LEGACY_PAUSE
            s["baseline"] = conn.source_id(s)
            s["tasks"]["old"] = dict(
                id="old",
                title="Cached",
                course="XYZ123",
                done=False,
                checked=False,
                submitted=False,
                due=None,
                source="Canvas",
            )
            s["focus"]["history"] = [{"seconds": 23}]

    def test_saved_only(self):
        self.assertEqual(conn.dev_status(self.auth, 1), "Connected")
        self.assertFalse(conn.DEV)
        with self.assertRaises(app.HTTPException) as caught:
            app.dev_connect("fixture", self.auth["expires"], True)
        self.assertEqual(caught.exception.status_code, 404)
        self.assertEqual(conn.dev_status(dict(self.auth, remember=False), 1), "Paused")
        self.assertEqual(
            conn.dev_status(dict(self.auth, host="https://example.org"), 1), "Paused"
        )
        with patch.object(conn, "CANVAS", "https://example.org"):
            self.assertEqual(conn.dev_status(self.auth, 1), "Paused")
        self.vault.get_password.assert_not_called()

    def test_off_rejected_and_expired_never_pull(self):
        with (
            patch.object(conn, "RESTORE_SAVED", False),
            patch.object(conn, "pull") as fetch,
        ):
            for change, reason in (
                ({}, "Paused"),
                ({"rejected": True}, "Rejected"),
                ({"expires": 1}, "Expired"),
            ):
                with store.db() as s:
                    s["auth"]["canvas"] = dict(self.auth, **change)
                app.sync()
                state = app.state()
                self.assertEqual(state["developer"]["status"], reason)
                self.assertEqual(state["lastSync"], 9)
                self.assertIn("old", state["tasks"])
            fetch.assert_not_called()
            self.vault.get_password.assert_not_called()

    def test_retry_keychain_then_sync_clears_old_issue(self):
        self.assertEqual(app.state()["developer"]["status"], "Rechecking")
        self.vault.get_password.return_value = None
        app.sync()
        state = app.state()
        self.assertEqual(state["developer"]["status"], "Keychain unavailable")
        self.assertEqual(state["lastSync"], 9)
        self.assertIn("old", state["tasks"])
        self.vault.get_password.return_value = "mock-secret"
        with patch.object(
            conn, "CourseRows", return_value=[dict(state["tasks"]["old"])]
        ) as rows:
            app.manual_sync()
            rows.assert_called_once()
        state = app.state()
        self.assertGreater(state["lastSync"], 9)
        self.assertEqual(state["developer"]["status"], "Connected")
        self.assertEqual(state["error"], "")
        self.assertNotIn("mock-secret", str(state))
        self.assertEqual(state["focus"]["history"], [{"seconds": 23}])

    def test_offline_retry_and_access_denied(self):
        for status in (429, 503, 403, 401):
            exc = httpx.HTTPStatusError(
                "mock",
                request=httpx.Request("GET", conn.QUERCUS),
                response=httpx.Response(status),
            )
            with patch.object(conn, "pull", side_effect=exc):
                app.sync()
            state = app.state()
            self.assertIn("old", state["tasks"])
            self.assertEqual(state["lastSync"], 9)
            if status == 401:
                self.assertEqual(state["developer"]["status"], "Rejected")
            else:
                self.assertIn(str(status), state["error"])
                self.assertNotIn("paused", state["error"].lower())

    def test_expiry_while_waiting_for_response(self):
        with (
            patch.object(app, "now", side_effect=[1, self.auth["expires"]]),
            patch.object(conn, "pull", return_value=[]),
        ):
            app.sync()
        with store.db() as s:
            self.assertEqual(s["lastSync"], 9)
            self.assertIn("old", s["tasks"])
            self.assertIn("expired", s["error"])
