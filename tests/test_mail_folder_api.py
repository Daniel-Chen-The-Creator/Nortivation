"""The local browser can request a picker, but never supply a directory."""

import json
import os
import queue
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

from test_mail_eml import TEACHER, export
from test_mail_extract import TWO, epoch
from test_mail_workflow import MailCase

from nortivation import mail_folder, mail_picker, mail_store, outlook, store


class FolderAPI(MailCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(outlook, "_selection", None))
        self.enterContext(patch.object(mail_folder, "wake", threading.Event()))
        self.enterContext(patch.object(mail_folder, "progress", {}))
        self.root = self.home / "OneDrive · campus@school.example" / "Course exports"
        self.root.mkdir(parents=True)
        self.message = self.root / "private-name.eml"
        self.message.write_bytes(export(TWO, subject="ABC123 TUT0101").as_bytes())
        old = time.time() - 50
        os.utime(self.message, (old, old))
        self.choice = self.enterContext(
            patch.object(mail_picker, "choose", return_value=str(self.root))
        )
        self.enterContext(
            patch("httpx.HTTPTransport.handle_request", side_effect=AssertionError)
        )
        self.enterContext(
            patch("nortivation.mail_auth.interactive", side_effect=AssertionError)
        )

    def pick(self, version=""):
        picked = self.call("folder/pick", version=version)
        self.assertEqual(picked["name"], self.root.name)
        self.assertNotIn("campus@", json.dumps(picked))
        return picked["selection"]

    def start(self):
        token = self.pick()
        self.call("folder/configure", version="", selection=token, confirm=True)
        return self.call("overview")["folder"]["version"]

    def scan(self):
        mail_folder.wake.clear()
        mail_folder.scan(threading.Event(), ())
        return self.call("overview")

    def test_loopback_no_paths_and_no_implicit_reads(self):
        for headers in [
            {"Origin": "https://example.org"},
            {"X-Nortivation": "0"},
            {"Host": "example.org"},
        ]:
            reply = self.client.post(
                "/api/outlook/folder/pick", headers=headers, json={"version": ""}
            )
            self.assertEqual(reply.status_code, 403)
        self.choice.assert_not_called()
        with patch.object(
            mail_folder, "read_entry", side_effect=AssertionError
        ) as read:
            errors = self.client.post(
                "/api/outlook/folder/configure",
                json=dict(version="", confirm=True, path=str(self.root)),
            )
            self.assertEqual(errors.status_code, 422)
            self.assertNotIn("campus@", errors.text)
            self.call(
                "folder/configure", 409, version="", selection="d" * 24, confirm=True
            )
            token = self.pick()
            self.call(
                "folder/configure", 422, version="", selection=token, confirm=False
            )
            self.assertFalse(self.scan()["folder"]["enabled"])
            read.assert_not_called()

    def test_expired_or_replayed_selection_is_not_authority(self):
        token = self.pick()
        self.pick()
        self.call("folder/configure", 409, version="", selection=token, confirm=True)
        token = self.pick()
        with patch.object(
            outlook.time, "monotonic", return_value=time.monotonic() + 610
        ):
            self.call(
                "folder/configure", 409, version="", selection=token, confirm=True
            )
        token = self.pick()
        self.call("folder/configure", version="", selection=token, confirm=True)
        version = self.call("overview")["folder"]["version"]
        self.call(
            "folder/configure", 409, version=version, selection=token, confirm=True
        )
        self.assertTrue(self.call("overview")["folder"]["enabled"])

    def test_cancel_or_disappearing_folder_keeps_previous(self):
        version = self.start()
        self.choice.return_value = ""
        self.assertIsNone(self.call("folder/pick", version=version))
        self.choice.side_effect = mail_picker.Unavailable
        self.call("folder/pick", 409, version=version)
        self.choice.side_effect = None
        new = self.home / "New"
        new.mkdir()
        self.choice.return_value = str(new)
        token = self.call("folder/pick", version=version)["selection"]
        new.rmdir()
        self.call(
            "folder/configure", 409, version=version, selection=token, confirm=True
        )
        self.assertEqual(self.scan()["folder"]["name"], self.root.name)

    def test_review_then_adopt_with_no_sign_in_or_mailbox_contact(self):
        version = self.start()
        result = self.scan()
        self.assertFalse(result["connected"])
        self.assertEqual(result["folder"]["counts"], {"matched": 1})
        self.assertEqual(result["review"], 2)
        self.assertTrue(all(r["provider"] == "OneDrive" for r in result["items"]))
        for data in [result, self.state()]:
            for hidden in (
                "private-name",
                "campus@",
                TEACHER,
                "quote",
                str(self.root),
            ):
                self.assertNotIn(hidden, json.dumps(data))
        for field in ("Course exports", "BA 1200", "Problem Set 2"):
            self.assertNotIn(field, json.dumps(self.state()))
        room, task = sorted(result["items"], key=lambda i: i["editable"])
        detail = self.call("detail", id=room["id"])
        self.assertEqual(detail["links"], [])
        self.assertFalse(detail["evidence"][0].get("link"))
        self.call("action", id=room["id"], action="confirm")
        self.assertEqual(
            self.call("detail", id=room["id"])["links"],
            [dict(day="2027-01-14", index=0)],
        )
        self.call("action", 409, id=task["id"], action="add", week="2027-01-11")
        self.call("action", id=task["id"], action="confirm")
        tid = self.call("action", id=task["id"], action="add", week="2027-01-11")[
            "task"
        ]
        self.call("folder/control", 403, version=version, action="disconnect")
        self.call("folder/control", version=version, action="disconnect", confirm=True)
        self.assertFalse(self.scan()["items"])
        self.assertTrue(self.message.is_file())
        self.assertEqual(self.state()["tasks"][tid]["due"], epoch("2027-01-15T17:00"))
        self.assertEqual(self.state()["taskWeeks"][tid], ["2027-01-11"])
        with store.db() as s:
            self.assertNotIn("folder", s.outlook)
            self.assertNotIn("Course exports", json.dumps(s.outlook))

    def test_pause_resume_sync_stale_controls_and_clear(self):
        version = self.start()
        self.call("folder/control", version=version, action="pause")
        self.assertFalse(self.scan()["items"])
        paused = self.call("overview")["folder"]["version"]
        self.call("folder/control", 409, version=paused, action="sync")
        self.call(
            "folder/control", 409, version=version, action="disconnect", confirm=True
        )
        self.call("folder/control", version=paused, action="resume")
        result = self.scan()
        self.assertEqual(result["review"], 2)
        current = result["folder"]["version"]
        self.call("folder/control", version=current, action="sync")
        self.assertTrue(mail_folder.wake.is_set())
        self.call("clear", 409, folderVersion=version)
        self.call("clear", 409)
        self.call("clear", folderVersion=current)
        latest = self.scan()
        self.assertTrue(latest["folder"]["paused"])
        self.assertFalse(latest["items"])

    def test_folder_rules_are_private_and_separate_from_graph(self):
        version = self.start()
        rule = dict(
            sender="another@example.org",
            course="ABC123",
            section="TUT0101",
            type="course",
        )
        for rules in [[dict(rule, sender="*@example.org")], [rule, rule]]:
            self.call(
                "folder/configure", 422, version=version, confirm=True, rules=rules
            )
        self.call("folder/configure", version=version, confirm=True, rules=[rule])
        data = self.scan()
        self.assertEqual(data["folder"]["counts"], {"filtered": 1})
        self.assertNotIn(rule["sender"], json.dumps(data))
        self.assertFalse(data["items"])
        self.call("folder/settings", 409, version=version)
        prefs = self.call("folder/settings", version=data["folder"]["version"])
        self.assertEqual(prefs["rules"], [rule])
        with store.db() as s:
            self.assertFalse(mail_store.active_rules(s.outlook))
            self.assertNotIn("connection", s.outlook)


class NativeDialog(unittest.TestCase):
    def test_native_dialog_suggests_a_drive_without_committing_to_it(self):
        native = Mock()
        native.filedialog.askdirectory.return_value = ""
        window = Mock()
        window.state.return_value = "withdrawn"
        with (
            patch.dict(sys.modules, {"tkinter": native}),
            patch("nortivation.flow_setup.picker_start", return_value="/school"),
        ):
            self.assertEqual(mail_picker.prompt(window), "")
            options = native.filedialog.askdirectory.call_args.kwargs
            self.assertEqual(options["initialdir"], "/school")
            self.assertFalse(options["mustexist"])
            window.withdraw.assert_called_once()
            self.assertEqual(mail_picker.prompt(window, ""), "")
            self.assertNotIn(
                "initialdir", native.filedialog.askdirectory.call_args.kwargs
            )

    def test_native_request_runs_only_on_controller_thread(self):
        current = threading.current_thread()

        def choose(_root):
            self.assertIs(threading.current_thread(), current)
            return "chosen"

        with (
            patch.object(mail_picker.sys, "frozen", True, create=True),
            patch.object(mail_picker, "requests", queue.SimpleQueue()),
            patch.object(mail_picker, "prompt", side_effect=choose),
            ThreadPoolExecutor(max_workers=1) as pool,
        ):
            job = pool.submit(mail_picker.choose)
            deadline = time.monotonic() + 5
            while not job.done() and time.monotonic() < deadline:
                if not mail_picker.requests.empty():
                    with self.assertRaises(mail_picker.Unavailable):
                        mail_picker.choose()
                    mail_picker.poll(None)
                    break
                time.sleep(0.01)
            self.assertEqual(job.result(timeout=2), "chosen")
