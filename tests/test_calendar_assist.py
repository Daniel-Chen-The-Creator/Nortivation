"""Exercise the isolated Quercus helper using synthetic pipe data only."""

import io
import json
import os
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from nortivation import calendar_assist as assistant

LINK = "https://q.utoronto.ca/feeds/calendars/user_fixture-private-link.ics"
HANDOFF = ("signin\nfeed " + LINK + "\n").encode()


class CalendarAssist(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(assistant, "_active", None))
        self.enterContext(
            patch.object(assistant.conn, "CANVAS", assistant.conn.QUERCUS)
        )
        self.platform = SimpleNamespace(
            frozen=True, platform="darwin", argv=["Nortivation"]
        )
        self.enterContext(patch.object(assistant, "sys", self.platform))
        self.command = self.enterContext(
            patch.object(
                assistant,
                "command",
                return_value=["fixed/node", "fixed/portal.cjs", "fixed/package"],
            )
        )
        self.launch = self.enterContext(patch.object(assistant.subprocess, "Popen"))
        self.save = Mock(return_value="synced")
        self.addCleanup(assistant.shutdown)
        self.assertIsNone(assistant.current())

    def driver(self, events=HANDOFF):
        self.child = SimpleNamespace(
            stdin=Mock(), stdout=io.BytesIO(events), wait=Mock(), kill=Mock()
        )
        self.launch.return_value = self.child

    def finish(self, ident, expected):
        self.assertTrue(assistant._active.done.wait(3))
        self.assertEqual(
            assistant.current(),
            dict(id=ident, generation=7, active=False, status=expected),
        )
        self.assertNotIn("private-link", json.dumps(assistant.current()))

    def test_desktop_school_and_smoke_test_boundary(self):
        self.assertTrue(assistant.available())
        self.platform.platform = "win32"
        self.assertTrue(assistant.available())
        self.platform.platform = "linux"
        self.assertFalse(assistant.available())
        self.platform.platform = "darwin"
        self.platform.frozen = False
        self.assertFalse(assistant.available())
        self.platform.frozen = True
        self.platform.argv.append("--smoke-test")
        self.assertFalse(assistant.available())
        self.platform.argv.pop()
        with patch.object(assistant.conn, "CANVAS", "https://example.edu"):
            self.assertFalse(assistant.available())
            session = assistant.start(7, self.save)
            self.finish(session["id"], "unavailable")
            self.launch.assert_not_called()

    def test_only_one_handoff_no_private_output_or_inherited_debugging(self):
        self.driver(HANDOFF + HANDOFF)
        with patch.dict(
            os.environ,
            {
                "NORTIVATION_HOME": "private-link",
                "DEBUG": "*",
                "GH_TOKEN": "private-link",
                "NODE_OPTIONS": "--example",
                "HTTPS_PROXY": "private-link",
            },
        ):
            start = assistant.start(7, self.save)
            self.finish(start["id"], "synced")
        self.save.assert_called_once()
        link, generation, cancelled = self.save.call_args.args
        self.assertEqual(link, LINK)
        self.assertEqual(generation, 7)
        self.assertFalse(cancelled())
        self.assertNotIn("private-link", str(start))
        self.assertNotIn("private-link", str(self.launch.call_args))
        options = self.launch.call_args.kwargs
        self.assertIs(options["stderr"], assistant.subprocess.DEVNULL)
        self.assertNotIn("NODE_OPTIONS", options["env"])
        self.assertNotIn("DEBUG", options["env"])
        self.child.stdin.write.assert_called_once_with(b"start\n")
        self.child.stdin.close.assert_called_once()
        self.assertTrue(self.child.stdout.closed)

    def test_fail_closed_for_bad_urls_messages_and_helper_diagnostics(self):
        cases = [
            ("manual", HANDOFF.replace(b"q.utoronto.ca", b"other.example")),
            ("manual", HANDOFF.replace(b"https:", b"http:")),
            ("manual", HANDOFF.replace(b"/feeds/", b"/courses/")),
            ("manual", HANDOFF.replace(b".ics", b".ics?test")),
            ("manual", HANDOFF.replace(b"user_fixture", b"." * 5000)),
            ("manual", HANDOFF.removeprefix(b"signin\n")),
            ("manual", HANDOFF.rstrip()),
            ("manual", b"signin\nfeed \xff\n"),
            ("manual", b"signin\nunexpected private-link\n"),
            ("manual", b"signin\nsignin\n"),
            ("manual", b"signin\nmanual\n"),
            ("unavailable", b"unavailable\n"),
            ("expired", b"signin\nexpired\n"),
            ("closed", b"signin\n"),
        ]
        for expected, events in cases:
            with self.subTest(expected=expected):
                self.driver(events)
                self.finish(assistant.start(7, self.save)["id"], expected)
        self.save.assert_not_called()
        self.command.side_effect = FileNotFoundError("private-link")
        self.finish(assistant.start(7, self.save)["id"], "unavailable")

    def test_callback_failure_and_redaction(self):
        for value in ("private-link", {"url": LINK}, "locked", "changed", "waiting"):
            self.driver()
            self.save.return_value = value
            expected = value if value in ("locked", "changed", "waiting") else "failed"
            self.finish(assistant.start(7, self.save)["id"], expected)
        self.driver()
        self.save.side_effect = ValueError(LINK)
        self.finish(assistant.start(7, self.save)["id"], "failed")

    def test_close_while_waiting_and_reject_concurrent_setup(self):
        self.driver()
        waiting = threading.Event()
        release = threading.Event()

        def read(limit):
            waiting.set()
            release.wait(2)
            return b"feed " + LINK.encode() + b"\n"

        self.child.stdout = Mock()

        def first(limit):
            self.child.stdout.readline.side_effect = read
            return b"signin\n"

        self.child.stdout.readline.side_effect = first
        session = assistant.start(7, self.save)
        self.assertTrue(waiting.wait(2))
        assistant.close("stale")
        self.assertEqual(assistant.current()["status"], "signin")
        with self.assertRaises(assistant.Busy):
            assistant.start(8, self.save)
        assistant.close(session["id"])
        self.child.stdin.close.assert_called_once()
        release.set()
        self.finish(session["id"], "cancelled")
        self.save.assert_not_called()

    def test_no_lock_held_across_save_and_cancelled_callback(self):
        self.driver(HANDOFF.replace(b"\n", b"\r\n"))
        started = threading.Event()
        proceed = threading.Event()

        def save(url, generation, cancelled):
            self.assertEqual(assistant.current()["status"], "checking")
            started.set()
            proceed.wait(2)
            return "discarded" if cancelled() else "synced"

        ident = assistant.start(7, save)["id"]
        self.assertTrue(started.wait(2))
        assistant.close(ident)
        proceed.set()
        self.finish(ident, "cancelled")
        assistant.close(ident)
        self.driver()
        new_id = assistant.start(7, self.save)["id"]
        self.assertNotEqual(new_id, ident)
        self.finish(new_id, "synced")

    def test_timeout_closes_only_own_pipe_and_discards_late_result(self):
        self.driver()
        started = threading.Event()
        release = threading.Event()
        self.child.stdout = Mock()
        self.child.stdin.close.side_effect = release.set

        def read(limit):
            started.set()
            release.wait(2)
            return b"signin\n"

        self.child.stdout.readline.side_effect = read
        ident = assistant.start(7, self.save)["id"]
        self.assertTrue(started.wait(2))
        assistant._active.cancel("expired")
        self.finish(ident, "expired")
        self.save.assert_not_called()
        self.child.kill.assert_not_called()
