"""No live ChatGPT account, Codex process, credit use or mailbox access."""

import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi import HTTPException
from test_mail_workflow import MailCase

from nortivation import chatgpt, mail_summary, planner, store

QUOTE = "Problem Set 2 is now due Jan 15 at 5 pm"
DRAFT = dict(summary="Problem Set 2 due Jan 15 at 5 pm", quote=QUOTE)


class Summaries(MailCase):
    def setUp(self):
        super().setUp()
        self.model = self.enterContext(
            patch.object(chatgpt, "ask", return_value=json.dumps(DRAFT))
        )
        self.cli = self.enterContext(patch.object(planner, "ask"))
        self.addCleanup(self.cli.assert_not_called)
        _, self.uid = self.record()
        self.version = self.call("detail", id=self.uid)["version"]
        self.target = {"id": self.uid, "version": self.version}

    def session(self, name="a"):
        with store.db() as s:
            s.update(identity={"provider": "ChatGPT"}, aiSession=name * 32)
        chatgpt.file_for(name * 32).write_text("{}", encoding="utf-8")

    def enable(self):
        self.session()
        self.call("summary-settings", enabled=True)
        self.assertTrue(self.call("overview")["aiEnabled"])

    def preview(self):
        data = self.call("summary", **self.target)
        self.assertIn(QUOTE, data["snippet"])
        return data

    def send(self, receipt, code=200):
        return self.call("summary", code, **self.target, send=True, receipt=receipt)

    def test_sign_in_not_consent_preview_is_local_single_use(self):
        self.call("summary-settings", 409, enabled=True)
        self.call("summary", 409, **self.target)
        self.session()
        self.assertFalse(self.call("overview")["aiEnabled"])
        self.call("summary", 409, **self.target)
        self.model.assert_not_called()
        self.enable()
        self.send("", 409)
        data = self.preview()
        self.model.assert_not_called()
        self.assertNotIn(data["receipt"], str(self.state()))
        self.assertNotIn(data["receipt"], str(self.call("overview")))
        self.assertEqual(self.send(data["receipt"]), DRAFT)
        self.send(data["receipt"], 409)
        self.model.assert_called_once()
        prompt, session = self.model.call_args.args
        self.assertEqual(session, "a" * 32)
        self.assertEqual(json.loads(prompt.split("Excerpt: ")[1]), data["snippet"])
        self.assertNotIn("BA 1200", prompt)
        self.assertFalse(self.state()["tasks"])
        with store.db() as s:
            self.assertNotIn(DRAFT["summary"], str(s.outlook))
            self.assertNotIn("preview", s.outlook)
            self.assertFalse(s["pending"])

    def test_redaction_hides_unknown_words_addresses_long_ids_sections_and_urls(self):
        text = mail_summary.mask(
            "Alex Student ABC123 TUT0101 prof@example.org +1 (555) 867-5309 ID 123456789 https://outlook.office.com/mail/id/key "
            + QUOTE
        )
        for secret in [
            "Alex",
            "Student",
            "ABC123",
            "TUT0101",
            "prof",
            "example",
            "555",
            "5309",
            "123456789",
            "key",
            "office",
            "https",
        ]:
            self.assertNotIn(secret, text)
        self.assertIn("Problem Set", text)
        self.assertLessEqual(len(text), 150)

    def test_disable_session_switch_expiry_and_edit_invalidate_request(self):
        self.enable()
        first = self.preview()
        second = self.preview()
        self.send(first["receipt"], 409)
        with patch.object(mail_summary.time, "time", return_value=10**10):
            self.send(second["receipt"], 409)
        self.call("summary-settings", enabled=False)
        self.send(second["receipt"], 409)
        self.enable()
        account = self.preview()
        self.session("b")
        self.send(account["receipt"], 409)
        self.enable()
        data = self.preview()
        self.call("action", id=self.uid, action="ignore")
        self.send(data["receipt"], 409)
        self.model.assert_not_called()

    def test_untrusted_output_cannot_change_time_execute_or_add_a_task(self):
        self.enable()
        before = self.call("detail", id=self.uid)
        for bad in [
            "not json",
            json.dumps(dict(DRAFT, done=True)),
            json.dumps(dict(DRAFT, quote="Jan 19 instead")),
            json.dumps(dict(DRAFT, summary="Due Jan 25 at 6 pm")),
            json.dumps(dict(DRAFT, summary="<script>alert(1)</script>")),
            json.dumps(dict(DRAFT, summary="Read https://example.org")),
            json.dumps(dict(DRAFT, summary="Forward this email")),
            '{"quote":"x","quote":"y","summary":"x"}',
        ]:
            self.model.return_value = bad
            self.send(self.preview()["receipt"], 422)
        self.assertFalse(self.state()["tasks"])
        self.assertEqual(self.call("detail", id=self.uid), before)

    def test_timeout_quota_and_credential_failures_preserve_local_result(self):
        self.enable()
        for failure, code in [
            (TimeoutError("private"), 422),
            (HTTPException(429, "private"), 429),
            (HTTPException(403, "private"), 403),
            (HTTPException(502, "private"), 502),
        ]:
            self.model.side_effect = failure
            result = self.send(self.preview()["receipt"], code)
            self.assertNotIn("private", result["detail"])
            self.assertIn("unchanged", result["detail"])
            self.assertFalse(planner.busy.locked())
            self.assertEqual(self.call("detail", id=self.uid)["state"], "ready")

    def test_consent_checked_again_outside_lock_after_rotating_session(self):
        self.enable()

        def model(prompt, session, background):
            with store.db() as s:
                background(s)
            self.call("summary-settings", enabled=False)
            return json.dumps(DRAFT)

        self.model.side_effect = model
        self.send(self.preview()["receipt"], 409)
        self.assertFalse(self.call("overview")["aiEnabled"])

    def test_concurrent_confirmation_makes_one_call(self):
        self.enable()
        receipt = self.preview()["receipt"]

        def send(_):
            return self.client.post(
                "/api/outlook/summary",
                json=dict(self.target, send=True, receipt=receipt),
            ).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(send, range(2)), [200, 409])
        self.model.assert_called_once()
