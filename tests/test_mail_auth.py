"""Fake issuer, real MSAL serialization, and isolated protected-cache backends."""

import json
import os
import threading
from unittest.mock import Mock, patch

import msal
from test_mail_extract import RULE, SENT
from test_mail_workflow import MailCase

from desktop.registration import write_registration
from nortivation import mail_auth as auth
from nortivation import mail_store as mail
from nortivation import mail_vault as vault
from nortivation import store

CLIENT = "11111111-1111-4111-8111-111111111111"
TENANT = "22222222-2222-4222-8222-222222222222"
OTHER = "33333333-3333-4333-8333-333333333333"
ACCOUNT = dict(
    home_account_id="student.school",
    realm="organizations",
    local_account_id="student",
    username="student@example.org",
)
CLAIMS = {"tid": TENANT, "oid": "student", "sub": "example-student"}
GRANT = {
    "access_token": "synthetic-access",
    "scope": "Mail.Read",
    "id_token_claims": CLAIMS,
}


class LoginCase(MailCase):
    def setUp(self):
        super().setUp()
        self.enterContext(
            patch.dict(
                os.environ,
                NORTIVATION_OUTLOOK_CLIENT_ID=CLIENT,
                NORTIVATION_OUTLOOK_PERSONAL="",
            )
        )
        self.enterContext(patch.object(auth, "pending", None))
        self.enterContext(patch.object(vault, "memory", {}))
        self.protected = {}
        self.write = self.enterContext(
            patch.object(vault, "native_write", side_effect=self.protected.__setitem__)
        )
        self.enterContext(
            patch.object(vault, "native_read", side_effect=self.protected.__getitem__)
        )
        self.enterContext(
            patch.object(
                vault,
                "native_delete",
                side_effect=lambda k: self.protected.pop(k, None),
            )
        )
        self.issuer = Mock()
        self.issuer.get_accounts.return_value = [
            dict(ACCOUNT, local_account_id="other"),
            ACCOUNT,
        ]
        self.issuer.acquire_token_interactive.return_value = GRANT
        self.issuer.acquire_token_silent_with_error.return_value = GRANT

        def fake_client(client_id, *, token_cache, authority, **kw):
            if not token_cache.has_state_changed and not list(
                token_cache.search("Account")
            ):
                token_cache.add(
                    dict(
                        client_id=client_id,
                        token_endpoint=authority + "/oauth2/v2.0/token",
                        grant_type="authorization_code",
                        scope=["Mail.Read"],
                        response=dict(GRANT, refresh_token="synthetic-refresh"),
                    )
                )
            return self.issuer

        self.ctor = self.enterContext(
            patch.object(msal, "PublicClientApplication", side_effect=fake_client)
        )
        self.jobs = []

        def started(**params):
            thread = threading.Thread(**params)
            self.jobs.append(thread)
            return thread

        self.enterContext(patch.object(auth, "threading", Mock(Thread=started)))
        self.addCleanup(self.finish)

    def finish(self):
        for thread in self.jobs:
            thread.join(3)
            self.assertFalse(thread.is_alive())

    def view(self):
        return self.call("overview")

    def login(self):
        self.call("connect", consent=True, binding=self.view()["binding"])
        self.finish()
        return self.view()

    def configure(self, **changes):
        self.call(
            "configure",
            **dict(dict(binding=self.view()["binding"], rules=[RULE]), **changes),
        )
        return self.view()

    def connection(self):
        with store.db() as s:
            return s.outlook["connection"]


class Consent(LoginCase):
    def test_publisher_preset_is_public_only_and_can_be_disabled_or_replaced(self):
        env = dict(
            NORTIVATION_BUILD_OUTLOOK_CLIENT_ID=CLIENT,
            NORTIVATION_BUILD_OUTLOOK_PERSONAL="1",
            NORTIVATION_OUTLOOK_CLIENT_ID=OTHER,
            CLIENT_SECRET="must never be included",
        )
        path = write_registration(self.home, env)
        self.assertEqual(
            json.loads(path.read_text()), dict(client=CLIENT, personal=True)
        )
        with patch.object(auth, "__file__", str(self.home / "mail_auth.py")):
            self.assertIsNone(auth.bundled_registration())
            with patch.object(auth.sys, "frozen", True, create=True):
                preset = auth.bundled_registration()
                self.assertEqual(preset, auth.Registration(CLIENT, True))
                path.write_text('{"client":"wrong","personal":true}')
                self.assertIsNone(auth.bundled_registration())
                write_registration(self.home, {})
                self.assertIsNone(auth.bundled_registration())
        with patch.object(auth, "BUNDLED", preset):
            os.environ.pop("NORTIVATION_OUTLOOK_CLIENT_ID")
            self.assertEqual(auth.registration(), preset)
            self.assertTrue(self.view()["personal"])
            os.environ["NORTIVATION_OUTLOOK_CLIENT_ID"] = ""
            self.assertFalse(self.view()["configured"])
            os.environ["NORTIVATION_OUTLOOK_CLIENT_ID"] = OTHER
            self.assertEqual(auth.registration(), auth.Registration(OTHER, False))
        self.ctor.assert_not_called()
        for value in ("invalid", "00000000-0000-0000-0000-000000000000", ""):
            with self.assertRaises(ValueError):
                write_registration(
                    self.home, dict(env, NORTIVATION_BUILD_OUTLOOK_CLIENT_ID=value)
                )

    def test_zero_calls_on_read_paste_invalid_input_or_no_client(self):
        self.paste()
        self.call("connect", 422, consent=False)
        self.call("connect", 422, consent=True, token="synthetic")
        for value in ("", "bad id", "http://example.org"):
            os.environ["NORTIVATION_OUTLOOK_CLIENT_ID"] = value
            self.assertFalse(self.view()["configured"])
            self.call("connect", 409, consent=True)
        self.ctor.assert_not_called()

    def test_public_client_no_secret_read_only_pkce_and_silent_exact_account(self):
        result = self.login()
        self.assertEqual(result["account"], ACCOUNT["username"])
        self.assertTrue(result["durable"])
        self.assertFalse(result["sourceCount"])
        self.assertNotIn("synthetic", json.dumps(result))
        self.assertNotIn("student@", json.dumps(self.state()))
        self.assertNotIn(
            b"synthetic-refresh", (self.home / "planner.sqlite3").read_bytes()
        )
        opts = self.ctor.call_args.kwargs
        self.assertNotIn("client_credential", opts)
        self.assertEqual(
            opts["authority"], "https://login.microsoftonline.com/organizations"
        )
        self.issuer.acquire_token_interactive.assert_called_once_with(
            scopes=["Mail.Read"], prompt="select_account", timeout=180, port=0
        )
        vault.memory.clear()
        profile = self.connection()
        secret = auth.read(profile)
        self.assertIn("synthetic-refresh", secret.cache)
        self.assertEqual(auth.renew(profile, secret, force=True)[0], "synthetic-access")
        self.issuer.acquire_token_silent_with_error.assert_called_once_with(
            ["Mail.Read"], account=ACCOUNT, force_refresh=True
        )
        self.assertTrue(self.ctor.call_args.kwargs["authority"].endswith("/" + TENANT))
        self.issuer.get_accounts.return_value = [dict(ACCOUNT, home_account_id="other")]
        with self.assertRaisesRegex(auth.Issue, "reconnect"):
            auth.renew(profile, secret)
        self.issuer.acquire_token_interactive.assert_called_once()
        self.issuer.acquire_token_silent_with_error.assert_called_once()

    def test_bound_to_tenant_client_and_actual_authority(self):
        self.login()
        profile = self.connection()
        secret = auth.read(profile)
        self.issuer.acquire_token_silent_with_error.return_value = dict(
            GRANT, id_token_claims=dict(CLAIMS, tid=OTHER)
        )
        with self.assertRaisesRegex(auth.Issue, "reconnect"):
            auth.renew(profile, secret)
        self.issuer.get_accounts.return_value = [dict(ACCOUNT, realm=OTHER)]
        with self.assertRaisesRegex(auth.Issue, "reconnect"):
            auth.renew(profile, secret)
        os.environ["NORTIVATION_OUTLOOK_CLIENT_ID"] = OTHER
        self.assertEqual(self.view()["authorization"], "registration")
        with self.assertRaisesRegex(auth.Issue, "registration"):
            auth.renew(profile, secret)
        self.issuer.acquire_token_silent_with_error.assert_called_once()

    def test_personal_requires_explicit_registration(self):
        self.issuer.acquire_token_interactive.return_value = dict(
            GRANT, id_token_claims=dict(CLAIMS, tid=auth.CONSUMER)
        )
        self.issuer.get_accounts.return_value = [dict(ACCOUNT, realm="common")]
        self.assertEqual(self.login()["loginIssue"], "denied")
        os.environ["NORTIVATION_OUTLOOK_PERSONAL"] = "1"
        self.assertTrue(self.login()["connected"])
        self.assertTrue(self.ctor.call_args.kwargs["authority"].endswith("/common"))
        os.environ["NORTIVATION_OUTLOOK_PERSONAL"] = ""
        self.assertEqual(self.view()["authorization"], "registration")

    def test_login_cancel_timeout_school_policy_and_no_pii(self):
        interact = self.issuer.acquire_token_interactive
        for reply, code in [
            ({"error": "access_denied"}, "cancelled"),
            ({"error": "access_denied", "error_codes": [90094]}, "denied"),
            ({"error": "invalid_client"}, "registration"),
            ({"error": "temporarily_unavailable"}, "offline"),
        ]:
            interact.return_value = dict(reply, error_description="Private diagnostic")
            result = self.login()
            self.assertEqual(result["loginIssue"], code)
            self.assertFalse(result["connected"])
            self.assertNotIn("Private diagnostic", str(result))
        interact.side_effect = msal.BrowserInteractionTimeoutError("private")
        self.assertEqual(self.login()["loginIssue"], "cancelled")
        self.write.assert_not_called()

    def test_late_browser_callback_cannot_recreate_cancelled_cache(self):
        started, release = threading.Event(), threading.Event()

        def delayed(**kwargs):
            started.set()
            release.wait(3)
            return GRANT

        self.issuer.acquire_token_interactive.side_effect = delayed
        self.call("connect", consent=True)
        self.assertTrue(started.wait(2))
        self.assertTrue(self.view()["signingIn"])
        self.call("connect", 409, consent=True)
        attempt = self.view()["signInId"]
        self.call("cancel", 409, id="0" * 24)
        self.assertTrue(self.view()["signingIn"])
        self.call("cancel", id=attempt)
        self.call("cancel", 409, id=attempt)
        release.set()
        self.finish()
        self.assertFalse(self.view()["connected"])
        self.write.assert_not_called()

    def test_old_consent_and_summary_dialogs_cannot_change_the_current_account(self):
        old = self.login()
        new = self.configure()
        self.assertNotEqual(old["binding"], new["binding"])
        for stale in (old["binding"], ""):
            self.call("connect", 409, consent=True, binding=stale)
            for enabled in (True, False):
                self.call("summary-settings", 409, enabled=enabled, binding=stale)
        self.assertEqual(self.view(), new)
        self.issuer.acquire_token_interactive.assert_called_once()

    def test_protected_storage_unavailable_memory_only_until_restart(self):
        self.write.side_effect = PermissionError()
        result = self.login()
        self.assertFalse(result["durable"])
        self.assertFalse(result["authorization"])
        self.assertEqual(len(vault.memory), 1)
        self.assertFalse(list(self.home.glob(".outlook*")))
        vault.memory.clear()
        self.assertEqual(self.view()["authorization"], "session")
        self.configure_fail()
        self.issuer.acquire_token_silent_with_error.assert_not_called()

    def configure_fail(self):
        self.call("configure", 409, binding=self.view()["binding"], rules=[RULE])

    def test_pause_range_and_account_change_isolate_rules_and_old_forms(self):
        initial = self.login()
        self.assertEqual(self.call("sources", binding=initial["binding"])["days"], 7)
        for sender in ("Professor <fake@example.org>", "@example.org", "example.org"):
            self.call(
                "configure",
                422,
                binding=initial["binding"],
                rules=[dict(RULE, sender=sender)],
            )
        self.call("configure", 422, binding=initial["binding"], days=60, rules=[RULE])
        view = self.configure(
            days=30, rules=[RULE, dict(RULE, type="opportunity", course="Research")]
        )
        self.assertEqual(view["sourceCount"], 1)
        self.assertEqual(view["days"], 30)
        self.call("pause", binding=view["binding"], paused=True)
        vault.memory.clear()
        self.assertTrue(self.view()["paused"])
        pasted = self.paste()
        _, taskid = self.record()
        tid = self.call("action", id=taskid, action="add", week="2027-01-11")["task"]
        with store.db() as s:
            s.outlook.update(synced=SENT, cursor="sealed", daily={"date": "2027-01-11"})
        before = self.view()
        self.issuer.acquire_token_interactive.return_value = dict(
            GRANT, id_token_claims=dict(CLAIMS, tid=OTHER)
        )
        different = self.login()
        self.assertNotEqual(before["binding"], different["binding"])
        self.assertFalse(
            different["sourceCount"]
            or different["synced"]
            or different["paused"]
            or different["daily"]
        )
        self.assertCountEqual([row["id"] for row in different["items"]], pasted)
        self.assertIn(tid, self.state()["tasks"])
        self.assertEqual(len(self.protected), 1)
        self.call("disconnect", 409, binding=before["binding"])
        self.call("disconnect", binding=different["binding"])
        self.assertFalse(self.protected or vault.memory)
        self.assertFalse(self.view()["connected"])

    def test_same_account_reauth_preserves_key_range_and_local_decisions(self):
        self.login()
        before = self.configure(days=1)
        old = self.connection()
        key = auth.read(old).key
        with store.db() as s:
            s.outlook.update(synced=SENT, cursor="protected", authorization="reconnect")
        after = self.login()
        self.assertNotEqual(before["binding"], after["binding"])
        self.assertEqual(after["days"], 1)
        self.assertFalse(after["authorization"])
        self.assertEqual(auth.read(self.connection()).key, key)
        self.assertEqual(after["synced"], SENT)
        self.assertNotIn(old["slot"], self.protected)
        self.configure(days=7)
        with store.db() as s:
            self.assertNotIn("cursor", s.outlook)
            self.assertEqual(s.outlook["offering"], mail.offering(s))

    def test_disconnect_with_locked_storage_can_retry_cleanup_without_signing_in(self):
        before = self.login()
        old = self.connection()
        with patch.object(vault, "native_delete", side_effect=PermissionError):
            self.call("disconnect", binding=before["binding"])
            self.assertTrue(self.view()["cleanupIssue"])
            self.assertFalse(self.view()["connected"])
            self.assertFalse(vault.memory)
            self.assertNotIn(old["slot"], str(self.view()))
            self.call("cleanup", 409)
        self.assertTrue(self.call("cleanup"))
        self.assertFalse(self.view()["cleanupIssue"])
        self.assertFalse(self.protected)
        self.issuer.acquire_token_interactive.assert_called_once()
        self.issuer.acquire_token_silent_with_error.assert_not_called()

    def test_replacing_account_retains_only_cleanup_handle_and_never_targets_new_key(
        self,
    ):
        self.login()
        old = self.connection()
        with patch.object(vault, "native_delete", side_effect=PermissionError):
            self.login()
        new = self.connection()
        self.assertTrue(self.view()["cleanupIssue"])
        self.assertNotIn(old["slot"], vault.memory)
        self.assertTrue(self.call("cleanup"))
        self.assertEqual(list(self.protected), [new["slot"]])
        self.assertIn(new["slot"], vault.memory)
        self.assertFalse(self.view()["cleanupIssue"])

    def test_partial_native_failure_only_uses_memory_and_can_clean_orphan(self):
        def failed_write(slot, payload):
            self.protected[slot] = payload
            raise OSError("write disrupted")

        self.write.side_effect = failed_write
        with patch.object(vault, "native_delete", side_effect=PermissionError):
            view = self.login()
        self.assertFalse(view["durable"])
        self.assertTrue(view["cleanupIssue"])
        self.call("cleanup")
        self.assertFalse(self.protected)
        self.assertTrue(vault.memory)
        self.assertFalse(self.view()["authorization"])


class NativeVault(MailCase):
    def test_mac_keychain_only_holds_wrapping_key_and_deletion(self):
        slot = "a" * 32
        fake = Mock()
        values = {}
        fake.get_password.side_effect = lambda service, key: values.get((service, key))
        fake.set_password.side_effect = lambda service, key, value: values.update(
            {(service, key): value}
        )
        fake.delete_password.side_effect = lambda service, key: values.pop(
            (service, key)
        )
        with (
            patch.object(vault, "sys", Mock(platform="darwin")),
            patch.object(vault.connections, "mac_vault", return_value=fake),
        ):
            vault.native_write(slot, "test cache")
            self.assertNotIn(b"test cache", vault.path(slot).read_bytes())
            self.assertNotIn("test cache", str(values))
            self.assertEqual(vault.native_read(slot), "test cache")
            vault.native_delete(slot)
            self.assertFalse(values or vault.path(slot).exists())

    def test_sealed_purpose_and_account_separation(self):
        secret = vault.Secret("scope", "private")
        value = secret.seal("cursor", "opaque")
        self.assertNotIn("opaque", value)
        self.assertEqual(secret.unseal("cursor", value), "opaque")
        with self.assertRaises(ValueError):
            secret.unseal("link", value)
        with self.assertRaises(ValueError):
            vault.Secret("other", "", secret.key).unseal("cursor", value)
        with self.assertRaises(ValueError):
            vault.path("../outside")

    def test_real_msal_silent_token_cache_with_offline_discovery(self):
        reg = auth.Registration(CLIENT, False)
        authority = "https://login.microsoftonline.com/" + TENANT
        cache = msal.SerializableTokenCache()
        cache.add(
            dict(
                client_id=CLIENT,
                token_endpoint=authority + "/oauth2/v2.0/token",
                grant_type="authorization_code",
                scope=["Mail.Read"],
                response=dict(GRANT, expires_in=3600),
            )
        )
        http = Mock()
        http.get.return_value = Mock(
            status_code=200,
            headers={},
            text=json.dumps(
                dict(
                    authorization_endpoint=authority + "/oauth2/v2.0/authorize",
                    token_endpoint=authority + "/oauth2/v2.0/token",
                    issuer=authority + "/v2.0",
                )
            ),
        )
        real = msal.PublicClientApplication

        def offline(*args, **kwargs):
            return real(*args, **kwargs, http_client=http, instance_discovery=False)

        with (
            patch.object(msal, "PublicClientApplication", side_effect=offline),
            patch.object(auth, "registration", return_value=reg),
        ):
            account = auth.client(reg, cache, TENANT).get_accounts()[0]
            scope = auth.identity(reg, account, TENANT)
            connection = dict(
                tenant=TENANT,
                client=CLIENT,
                durable=True,
                scope=scope,
                audience="organizations",
            )
            token, _ = auth.renew(connection, vault.Secret(scope, cache.serialize()))
            self.assertEqual(token, GRANT["access_token"])
        http.post.assert_not_called()
