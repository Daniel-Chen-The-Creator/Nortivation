"""The planner communicates with its own short-lived helper through pipes only."""

import base64
import io
import json
import os
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from nortivation import flow_assist as assistant


class Portal(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(assistant, "_active", None))

    def driver(self, events):
        self.child = SimpleNamespace(
            stdin=Mock(), stdout=io.BytesIO(events), wait=Mock(), kill=Mock()
        )
        self.enterContext(
            patch.object(
                assistant,
                "command",
                return_value=["fixed/node", "fixed/portal.cjs", "fixed/package"],
            )
        )
        return self.enterContext(
            patch.object(assistant.subprocess, "Popen", return_value=self.child)
        )

    def test_private_settings_only_after_ready_and_only_once(self):
        launch = self.driver(b"signin\nnavigate\nready\nreview\n")
        with patch.dict(
            os.environ,
            {
                "SECRET": "hidden",
                "NORTIVATION_HOME": "private",
                "NODE_OPTIONS": "--example",
                "PLAYWRIGHT_NODEJS_PATH": "ignored",
                "DEBUG": "*",
                "GH_TOKEN": "example",
                "HTTPS_PROXY": "private",
            },
        ):
            session = assistant.reserve()
            valid = Mock(return_value=True)
            session.start("v1", b"private.zip", valid)
            self.assertTrue(session.done.wait(3))
        valid.assert_called_once_with("v1")
        self.child.stdin.write.assert_called_once_with(
            base64.b64encode(b"private.zip") + b"\n"
        )
        options = launch.call_args.kwargs
        self.assertIs(options["stderr"], assistant.subprocess.DEVNULL)
        self.assertEqual(
            set(options["env"])
            - {k for k in options["env"] if k.upper() in assistant.SYSTEM_ENV},
            set(),
        )
        self.assertFalse(
            set(options["env"])
            & {
                "SECRET",
                "NORTIVATION_HOME",
                "NODE_OPTIONS",
                "PLAYWRIGHT_NODEJS_PATH",
                "DEBUG",
                "GH_TOKEN",
                "HTTPS_PROXY",
            }
        )
        self.assertNotIn("private.zip", str(launch.call_args.args))
        self.assertEqual(
            session.view(), {"active": False, "id": session.id, "status": "handedOff"}
        )

    def test_cancel_before_upload_and_one_session_only(self):
        self.driver(b"signin\nready\n")
        hold = threading.Event()
        entered = threading.Event()

        def valid(version):
            entered.set()
            return hold.wait(2)

        session = assistant.reserve()
        session.start("v1", b"secret", valid)
        self.assertTrue(entered.wait(2))
        self.assertEqual(session.view()["status"], "signin")
        with self.assertRaises(assistant.Busy):
            assistant.reserve()
        assistant.invalidate("v2")
        self.assertEqual(session.view()["status"], "signin")
        assistant.invalidate("v1")
        hold.set()
        self.assertTrue(session.done.wait(3))
        self.child.stdin.write.assert_not_called()
        self.assertEqual(session.view()["status"], "cancelled")
        self.assertNotEqual(assistant.reserve().id, session.id)

    def test_stale_folder_no_window_or_ambiguous_input(self):
        for status, events in (
            ("cancelled", b"signin\nready\n"),
            ("closed", b"signin\n"),
            ("unavailable", b"unavailable\n"),
            ("expired", b"signin\nexpired\n"),
            ("manual", b"unexpected private diagnostics\n"),
            ("manual", b"manual\n"),
        ):
            self.driver(events)
            session = assistant.reserve()
            session.start("old", b"private", lambda _: False)
            self.assertTrue(session.done.wait(3))
            self.child.stdin.write.assert_not_called()
            self.assertEqual(session.view()["status"], status)
            self.assertNotIn("private", json.dumps(session.view()))
        with patch.object(
            assistant, "command", side_effect=FileNotFoundError("private")
        ):
            session = assistant.reserve()
            session.start("old", b"private", lambda _: True)
            self.assertTrue(session.done.wait(3))
            self.assertEqual(session.view()["status"], "unavailable")

    def test_duplicate_ready_cannot_send_twice(self):
        self.driver(b"signin\nready\nready\n")
        session = assistant.reserve()
        session.start("v1", b"fixture", lambda _: True)
        self.assertTrue(session.done.wait(3))
        self.child.stdin.write.assert_called_once()
        self.assertEqual(session.view()["status"], "cancelled")

    def test_only_exact_readiness_and_no_reupload_after_late_expiry(self):
        for raw in [b"ready", b" ready\n", b"re\xffady\n", b"ready\x00\n"]:
            self.driver(raw)
            session = assistant.reserve()
            session.start("v1", b"fixture", lambda _: True)
            self.assertTrue(session.done.wait(3))
            self.child.stdin.write.assert_not_called()
            self.assertEqual(session.view()["status"], "manual")
        self.driver(b"signin\r\nready\r\nreview\r\nexpired\r\n")
        session = assistant.reserve()
        session.start("v1", b"fixture", lambda _: True)
        self.assertTrue(session.done.wait(3))
        self.child.stdin.write.assert_called_once()
        self.assertEqual(session.view()["status"], "handedOff")
