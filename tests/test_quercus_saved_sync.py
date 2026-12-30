"""One-click Mac recovery using only synthetic accounts, files and school responses."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from nortivation import app, startup, store
from nortivation import connections as conn

URL = "/api/quercus/saved-sync"
PROFILE = "/api/v1/users/self/profile"
COURSES = "/api/v1/courses"
ASSIGNMENTS = "/api/v1/courses/21/assignments"


class SavedSync(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "HOME", self.home))
        self.enterContext(patch.object(conn, "CANVAS", conn.QUERCUS))
        self.enterContext(patch.object(conn, "DEV", False))
        self.enterContext(patch.object(conn, "DEV_SWITCH", None))
        self.enterContext(patch.object(conn, "RESTORE_SAVED", False))
        self.enterContext(patch.object(conn, "_session", {}))
        self.policy = self.enterContext(
            patch.object(conn, "mac_sync_policy", return_value="allowed")
        )
        self.vault = self.enterContext(patch.object(conn, "mac_vault")).return_value
        self.enterContext(patch.object(app.updates, "request"))
        self.secret = "simulated-keychain-value"
        self.vault.get_password.return_value = self.secret
        self.saved = dict(
            user="18235",
            developer=True,
            host=conn.QUERCUS,
            remember=True,
            expires=int(time.time()) + 6000,
            slot="offline-slot",
            vaultVersion=2,
        )
        self.headers = {"X-Nortivation": "1", "Origin": conn.ORIGIN}
        self.client = TestClient(app.app, base_url=conn.ORIGIN)
        self.addCleanup(self.client.close)
        self.school_user = int(self.saved["user"])
        self.calls = []
        self.on_read = None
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
        with store.db() as s:
            s["auth"]["canvas"] = self.saved.copy()
            s["baseline"] = conn.source_id(s)
            s["lastSync"] = 1234
            s["error"] = app.LEGACY_PAUSE
            s["focus"]["history"] = [{"seconds": 99}]
            s["tasks"]["canvas-21-12"] = dict(
                id="canvas-21-12",
                course="ABC123",
                title="Old",
                due=None,
                checked=True,
                done=True,
                submitted=False,
                source="Canvas",
                weekPicks={"2027-01-11": True},
            )

    def reply(self, request):
        self.calls.append(request.url.path)
        self.assertEqual(request.method, "GET")
        self.assertEqual(request.url.host, "q.utoronto.ca")
        self.assertEqual(request.url.scheme, "https")
        self.assertEqual(request.headers["authorization"], "Bearer " + self.secret)
        self.assertNotIn(self.secret, str(request.url))
        if self.on_read:
            result = self.on_read(request)
            if result is not None:
                return result
        return httpx.Response(
            200,
            json={
                PROFILE: {"id": self.school_user},
                COURSES: [{"id": 21, "course_code": "ABC123"}],
                ASSIGNMENTS: [{"id": 12, "name": "Revised"}],
            }[request.url.path],
        )

    def state(self):
        res = self.client.get("/api/state", headers=self.headers)
        res.raise_for_status()
        for private in (self.saved["slot"], self.secret, "resumeOnMac"):
            self.assertNotIn(private, res.text)
        return res.json()

    def change(self, action="resume", generation=0, code=200):
        res = self.client.post(
            URL,
            headers=self.headers,
            json=dict(action=action, generation=generation, confirm=True),
        )
        self.assertEqual(res.status_code, code, res.text)
        self.assertNotIn(self.secret, res.text)
        return res.json().get("status")

    def test_existing_connection_only_one_click_real_pull_and_restart(self):
        self.assertEqual(app.sync(scheduled=True), "blocked")
        old = self.state()
        self.assertEqual(
            old["developer"]["macSync"], {"action": "resume", "generation": 0}
        )
        self.vault.get_password.assert_not_called()
        self.assertEqual(self.change(), "synced")
        self.assertEqual(self.calls, [PROFILE, COURSES, ASSIGNMENTS])
        self.assertEqual(self.state()["developer"]["macSync"]["action"], "pause")
        current = self.state()
        self.assertEqual(current["developer"]["status"], "Connected")
        self.assertFalse(current["developer"]["enabled"])
        self.assertGreater(current["lastSync"], 1234)
        self.assertFalse(current["error"])
        self.assertIsNone(current["schoolFailure"])
        row = current["tasks"]["canvas-21-12"]
        self.assertEqual(row["title"], "Revised")
        self.assertTrue(row["checked"])
        self.assertEqual(row["weekPicks"], {"2027-01-11": True})
        self.assertEqual(current["focus"], old["focus"])
        # The fixture expires in under two hours. Keep the one expiry reminder.
        self.assertEqual([a["task"] for a in current["alerts"]], ["quercus-access"])
        self.vault.get_password.assert_called_once_with(
            conn.KEYCHAIN_SERVICE, self.saved["slot"]
        )
        self.vault.set_password.assert_not_called()
        self.vault.delete_password.assert_not_called()
        self.assertEqual(
            self.client.post(
                "/api/dev/quercus", headers=self.headers, json={}
            ).status_code,
            404,
        )
        self.change(code=409)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(app.sync(scheduled=True), "synced")
        self.assertEqual(self.calls.count(PROFILE), 1)
        conn._session.clear()
        self.assertEqual(self.state()["developer"]["status"], "Rechecking")
        self.assertEqual(app.sync(scheduled=True), "synced")
        self.assertEqual(self.calls.count(PROFILE), 2)
        self.assertEqual(self.state()["alerts"], current["alerts"])
        self.assertNotIn(
            self.secret.encode(), (self.home / "planner.sqlite3").read_bytes()
        )
        self.assertFalse((self.home / ".env").exists())

    def test_pause_preserves_cached_work_and_keychain_and_rejects_old_tab(self):
        self.assertEqual(self.change(), "synced")
        synced = self.state()
        self.change("pause", 0, 409)
        self.assertEqual(self.change("pause", 1), "paused")
        self.assertFalse(conn._session)
        self.assertEqual(app.sync(scheduled=True), "blocked")
        self.assertEqual(self.state()["tasks"], synced["tasks"])
        self.assertEqual(self.state()["lastSync"], synced["lastSync"])
        self.vault.delete_password.assert_not_called()
        self.assertEqual(self.state()["developer"]["status"], "Paused")
        self.assertEqual(
            self.state()["developer"]["macSync"], {"action": "resume", "generation": 2}
        )
        self.change(code=409)
        self.assertEqual(self.change(generation=2), "synced")
        self.assertEqual(self.vault.get_password.call_count, 2)
        self.assertEqual(self.calls.count(ASSIGNMENTS), 2)

    def test_no_grant_when_not_eligible_or_user_explicitly_disabled(self):
        for changes in (
            {"remember": False},
            {"rejected": True},
            {"expires": 1},
            {"host": "https://example.org"},
            {"developer": False},
            {"slot": ""},
        ):
            with self.subTest(changes=changes):
                with store.db() as s:
                    s["auth"]["canvas"] = dict(self.saved, **changes)
                self.change(code=409)
        with store.db() as s:
            s["auth"]["canvas"] = self.saved.copy()
        for policy in (None, "disabled", "unsafe", "restart", "school"):
            self.policy.return_value = policy
            self.change(code=409)
        self.policy.return_value = "allowed"
        for key, value in [
            ("CANVAS", "https://example.org"),
            ("DEV_SWITCH", "0"),
            ("DEV", True),
            ("RESTORE_SAVED", True),
        ]:
            with patch.object(conn, key, value):
                self.change(code=409)
        with store.db() as s:
            s["auth"].clear()
        self.change(code=409)
        self.vault.get_password.assert_not_called()
        self.assertEqual(self.calls, [])

    def test_replacement_or_explicit_disable_cannot_reuse_grant(self):
        self.assertEqual(self.change(), "synced")
        self.calls.clear()
        conn._session.clear()
        with store.db() as s:
            original = s["auth"]["canvas"].copy()
        for changes in (
            {"slot": "replacement"},
            {"user": "88"},
            {"vaultVersion": 1},
            {"expires": original["expires"] + 1},
        ):
            with store.db() as s:
                s["auth"]["canvas"] = dict(original, **changes)
            self.assertEqual(app.sync(), "blocked")
        with store.db() as s:
            s["auth"]["canvas"] = original
        self.policy.return_value = "disabled"
        self.assertEqual(app.sync(), "blocked")
        self.assertFalse(self.calls)
        self.assertEqual(self.vault.get_password.call_count, 1)

    def test_strict_local_consent_and_update_guard(self):
        body = dict(action="resume", generation=0, confirm=True)
        for headers in (
            {"X-Nortivation": "1"},
            {"Origin": conn.ORIGIN},
            dict(self.headers, Origin="https://example.org"),
            dict(self.headers, Host="example.org"),
            dict(self.headers, **{"Content-Type": "text/plain"}),
        ):
            self.assertEqual(
                self.client.post(URL, headers=headers, json=body).status_code, 403
            )
        for override in (
            {"confirm": False},
            {"confirm": 1},
            {"action": "other"},
            {"generation": False},
            {"flag": self.secret},
            {"extra": self.secret * 40},
        ):
            res = self.client.post(URL, headers=self.headers, json={**body, **override})
            self.assertEqual(res.status_code, 422)
            self.assertNotIn(self.secret, res.text)
        with patch.object(
            app.releases, "public", return_value=dict(status="installing")
        ):
            self.change(code=409)
        with app.sync_lock:
            self.assertEqual(self.change(), "busy")
        self.vault.get_password.assert_not_called()
        self.assertFalse(self.calls)
        self.assertEqual(self.state()["developer"]["status"], "Paused")

    def test_wrong_keychain_account_never_reads_courses(self):
        self.school_user += 1
        self.assertEqual(self.change(), "failed")
        self.assertEqual(self.state()["developer"]["status"], "Account mismatch")
        self.assertEqual(self.state()["lastSync"], 1234)
        self.assertFalse(conn._session)
        self.assertEqual(app.sync(scheduled=True), "blocked")
        self.assertEqual(self.calls, [PROFILE])

    def test_locked_vault_gets_one_prompt_and_a_manual_retry(self):
        self.vault.get_password.side_effect = RuntimeError(self.secret)
        self.assertEqual(self.change(), "failed")
        self.assertEqual(self.state()["developer"]["status"], "Keychain unavailable")
        self.assertEqual(self.state()["lastSync"], 1234)
        self.assertEqual(app.sync(scheduled=True), "blocked")
        self.assertEqual(self.vault.get_password.call_count, 1)
        self.assertFalse(self.calls)
        self.vault.get_password.side_effect = None
        self.assertEqual(app.manual_sync()["status"], "synced")
        self.assertFalse(self.state()["error"])

    def test_revoked_keychain_connection_stops(self):
        self.on_read = lambda req: httpx.Response(401, text=self.secret)
        self.assertEqual(self.change(), "failed")
        self.assertEqual(self.state()["developer"]["status"], "Rejected")
        self.assertIsNone(self.state()["developer"]["macSync"])
        self.assertEqual(app.sync(), "blocked")
        self.change(generation=1, code=409)
        self.assertEqual(self.calls, [PROFILE])
        self.assertEqual(self.state()["lastSync"], 1234)

    def test_rate_limit_survives_pause_resume(self):
        self.on_read = lambda req: httpx.Response(429, headers={"Retry-After": "900"})
        self.assertEqual(self.change(), "failed")
        retry = self.state()["schoolRetryAfter"]
        self.assertGreater(retry, time.time())
        self.assertEqual(self.change("pause", 1), "paused")
        self.assertEqual(self.change(generation=2), "waiting")
        self.assertEqual(app.sync(), "waiting")
        self.assertEqual(self.calls, [PROFILE])
        self.on_read = None
        with patch.object(time, "time", return_value=retry + 1):
            self.assertEqual(app.sync(scheduled=True), "synced")
        self.assertGreater(self.state()["lastSync"], 1234)

    def test_pause_while_keychain_is_open_does_not_start_a_request(self):
        def unlock(*args):
            app.change_saved_sync("pause", 1)
            return self.secret

        self.vault.get_password.side_effect = unlock
        self.assertEqual(self.change(), "discarded")
        self.assertEqual(self.state()["developer"]["status"], "Paused")
        self.assertFalse(self.calls)
        self.assertFalse(conn._session)

    def test_pause_during_identity_check_or_final_page_discards_result(self):
        for index, target in enumerate((PROFILE, ASSIGNMENTS)):

            def on_read(req, target=target, index=index):
                if req.url.path == target:
                    app.change_saved_sync("pause", 2 * index + 1)

            self.on_read = on_read
            self.assertEqual(self.change(generation=2 * index), "discarded")
            self.assertEqual(self.state()["lastSync"], 1234)
            self.assertEqual(self.state()["tasks"]["canvas-21-12"]["title"], "Old")
            self.assertFalse(conn._session)
        self.assertEqual(self.calls, [PROFILE, PROFILE, COURSES, ASSIGNMENTS])

    def test_legacy_slot_kept_and_disconnect_forgets_choice(self):
        with store.db() as s:
            del s["auth"]["canvas"]["vaultVersion"]
        self.assertEqual(self.change(), "synced")
        self.vault.get_password.assert_called_once_with(
            conn.LEGACY_SERVICE, self.saved["slot"]
        )
        app.disconnect("canvas")
        self.assertFalse(self.state()["canvas"])
        self.assertIsNone(self.state()["developer"])
        self.change("resume", 1, 409)
        self.vault.delete_password.assert_called_once_with(
            conn.LEGACY_SERVICE, self.saved["slot"]
        )


@unittest.skipUnless(os.name == "posix", "Mac file ownership and permissions")
class Preferences(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.profile = self.home / ".nortivation"
        self.profile.mkdir(mode=0o700)
        self.db = self.profile / "planner.sqlite3"
        self.db.touch(mode=0o600)
        self.file = self.profile / ".env"
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.launch = SimpleNamespace(
            platform="darwin", frozen=True, argv=["Nortivation"]
        )
        self.enterContext(patch.object(startup, "sys", self.launch))

    def policy(self):
        return startup.mac_sync_policy(self.profile, conn.QUERCUS)

    def test_absent_or_unrelated_file_and_explicit_overrides(self):
        self.assertEqual(self.policy(), "allowed")
        self.file.write_text("UNRELATED=other\nCANVAS_BASE=https://q.utoronto.ca/\n")
        self.assertEqual(self.policy(), "allowed")
        self.assertNotIn("UNRELATED", os.environ)
        for key in startup.FLAGS:
            with patch.dict(os.environ, {key: "0"}):
                self.assertEqual(self.policy(), "disabled")
            self.file.write_text(key + "=0\n")
            self.assertEqual(self.policy(), "restart")
        self.file.write_text("CANVAS_BASE=https://example.org\n")
        self.assertEqual(self.policy(), "school")
        self.launch.frozen = False
        self.assertIsNone(self.policy())
        self.launch.frozen = True
        self.launch.argv.append("--smoke-test")
        self.assertIsNone(self.policy())

    def test_no_recovery_for_untrusted_profile_or_settings(self):
        self.file.write_text("NORTIVATION_QUERCUS_DEV=0\nNORTIVATION_QUERCUS_DEV=1\n")
        self.assertEqual(self.policy(), "unsafe")
        self.file.write_text("IGNORED=fixture\n")
        self.file.chmod(0o666)
        self.assertEqual(self.policy(), "unsafe")
        self.file.unlink()
        self.file.symlink_to(self.home / "absent")
        self.assertEqual(self.policy(), "unsafe")
        self.file.unlink()
        self.db.chmod(0o666)
        self.assertEqual(self.policy(), "unsafe")
        self.db.chmod(0o600)
        self.profile.chmod(0o777)
        self.assertEqual(self.policy(), "unsafe")
