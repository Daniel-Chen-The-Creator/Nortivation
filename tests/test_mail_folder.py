"""Isolated folder sync, including changes during I/O and Graph account churn."""

import json
import os
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from test_mail_eml import RULE, export

from nortivation import mail_folder as folder
from nortivation import mail_store as mail
from nortivation import store


class FolderSync(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "HOME", root))
        self.enterContext(patch.object(folder, "progress", {}))
        self.enterContext(patch.object(folder, "wake", threading.Event()))
        self.root = root / "OneDrive · Example"
        self.root.mkdir()
        self.stop = threading.Event()
        self.deferred = ()
        self.connect()

    def connect(self, rules=None):
        with store.db() as s:
            folder.configure(mail.workspace(s), folder.location(self.root), rules or [])

    def put(self, name="course.eml", **kwargs):
        path = self.root / name
        path.write_bytes(export(**kwargs).as_bytes())
        earlier = time.time() - 60
        os.utime(path, (earlier, earlier))
        return path

    def view(self):
        with store.db() as s:
            return folder.view(s.outlook)

    def check(self):
        self.deferred = folder.scan(self.stop, self.deferred)
        return self.view()

    def test_idempotent_review_after_restart_rename_copy_and_removal(self):
        path = self.put("private-name.eMl")
        content = path.read_bytes()
        status = self.check()
        self.assertEqual(status["counts"], {"matched": 1})
        self.assertGreater(status["lastImport"], 0)
        self.assertEqual(path.read_bytes(), content)
        with store.db() as s:
            (row,) = mail.listed(s)
            self.assertEqual(row["state"], "review")
            self.assertEqual(row["provider"], "OneDrive")
            self.assertFalse(s["tasks"])
            rev = s["revision"]
            for hidden in ("private-name", "ta@example.org", "Course staff"):
                self.assertNotIn(hidden, json.dumps(s.outlook))
            self.assertNotIn(str(self.root), json.dumps(s))
        folder.progress = {}
        with patch.object(folder, "read_entry", side_effect=AssertionError) as read:
            self.assertEqual(self.check()["counts"], {"matched": 1})
            read.assert_not_called()
        with store.db() as s:
            self.assertEqual(s["revision"], rev)
        path.rename(self.root / "renamed.eml")
        self.put("copy.eml")
        self.assertEqual(self.check()["counts"], {"duplicate": 2})
        for path in self.root.iterdir():
            path.unlink()
        self.assertEqual(self.check()["files"], 0)
        with store.db() as s:
            self.assertEqual(mail.listed(s), [row])

    def test_filters_and_replacing_rules_and_folder(self):
        self.connect([RULE])
        self.put()
        self.put("bad.eml", sender='"ta@example.org" <different@example.com>')
        self.put("unrelated.eml", subject="XYZ123")
        self.assertEqual(self.check()["counts"], {"matched": 1, "filtered": 2})
        with store.db() as s:
            self.assertEqual(mail.listed(s)[0]["section"], "TUT0101")
            mail.clear_sources(s, forget_ignored=True)
            self.assertEqual(len(mail.listed(s)), 1)
        self.connect([dict(RULE, sender="another@example.org")])
        self.assertEqual(self.check()["counts"], {"filtered": 3})
        with store.db() as s:
            self.assertFalse(mail.listed(s))
        previous = self.root
        self.root = self.root.parent / "Other"
        self.root.mkdir()
        self.connect()
        self.assertEqual(self.check()["files"], 0)
        self.assertEqual(len(list(previous.iterdir())), 3)

    def test_unsafe_files_and_bad_mail_do_not_block_valid_files(self):
        self.put()
        self.put(".hidden.eml")
        self.put("not-mail.msg")
        self.put("receiving.eml.part")
        (self.root / "nested").mkdir()
        self.put("nested/other.eml")
        self.put("invalid.eml").write_bytes(b"broken")
        large = self.put("too-big.eml")
        with large.open("ab") as f:
            f.truncate(folder.eml.MAX_FILE + 1)
        extra = 0
        if os.name == "posix":
            (self.root / "linked.eml").symlink_to(self.root / "course.eml")
            os.link(self.root / "not-mail.msg", self.root / "linked2.eml")
            os.mkfifo(self.root / "pipe.eml")
            extra = 3
        with patch.object(folder, "SETTLE", 0):
            status = self.check()
        self.assertEqual(status["skipped"], extra)
        self.assertEqual(status["counts"], {"matched": 1, "invalid": 1, "large": 1})

    def test_windows_file_identity_survives_stat_and_fstat_time_differences(self):
        info = self.put().stat()
        fields = dict(
            st_mode=info.st_mode,
            st_dev=info.st_dev,
            st_ino=info.st_ino,
            st_size=info.st_size,
            st_nlink=1,
            st_mtime_ns=100,
            st_birthtime_ns=10,
            st_ctime_ns=10,
            st_reparse_tag=0x9000001A,
        )

        def key(**changes):
            return folder.entry_key("a.eml", SimpleNamespace(**(fields | changes)))

        with patch.object(folder.os, "name", "nt"):
            expected = key()
            self.assertTrue(expected)
            self.assertEqual(expected, key(st_ctime_ns=200, st_reparse_tag=0))
            for different in (
                dict(st_mtime_ns=101),
                dict(st_size=99999),
                dict(st_birthtime_ns=30),
                dict(st_ino=info.st_ino + 1),
                dict(st_dev=info.st_dev + 1),
            ):
                self.assertNotEqual(expected, key(**different))
            self.assertFalse(key(st_reparse_tag=0xA0000003))
            self.assertFalse(key(st_nlink=2))
        with patch.object(folder.os, "name", "posix"):
            self.assertNotEqual(key(), key(st_ctime_ns=200))

    def test_waits_for_download_and_rechecks_modified_files(self):
        path = self.put()
        with patch.object(folder, "SETTLE", 120):
            self.assertEqual(self.check()["pending"], 1)
        real = folder.eml.read

        def changing(*args):
            event = real(*args)
            with path.open("ab") as f:
                f.write(b"\r\nExtra data")
            return event

        with patch.object(folder.eml, "read", side_effect=changing):
            self.assertEqual(self.check()["unreadable"], 1)
        with store.db() as s:
            self.assertEqual(mail.listed(s), [])
        self.put(text="Assignment 2 due on Jan 18 at 3 pm.")
        self.assertEqual(self.check()["counts"], {"matched": 1})
        self.put(text="Assignment 3 is due tomorrow at 5 pm Toronto time.")
        self.check()
        with store.db() as s:
            self.assertEqual(len(mail.listed(s)), 2)

    def test_pause_clear_and_restart(self):
        self.put()
        self.check()
        with store.db() as s:
            mail.clear_sources(s, include_paste=True)
            folder.pause(s.outlook, True, clear=True)
        self.put("two.eml", text="Assignment 2 is due tomorrow.")
        with patch.object(folder, "collect", side_effect=AssertionError) as scan:
            folder.progress = {}
            self.assertTrue(self.check()["paused"])
            scan.assert_not_called()
        with store.db() as s:
            self.assertFalse(mail.listed(s))
            self.assertFalse(s.outlook["folder"]["imported"])
            folder.pause(s.outlook, False)
        self.assertEqual(self.check()["counts"]["matched"], 2)

    def test_temporary_and_permanent_unavailable(self):
        self.put()
        old = self.root
        tmp = self.root.with_name("Away")
        old.rename(tmp)
        self.assertEqual(self.check()["issue"], "missing")
        old.mkdir()
        self.put("unrelated.eml")
        self.assertEqual(self.check()["issue"], "replaced")
        (old / "unrelated.eml").unlink()
        old.rmdir()
        tmp.rename(old)
        with patch.object(folder, "verify", side_effect=PermissionError):
            self.assertEqual(self.check()["issue"], "permission")
        self.assertEqual(self.check()["counts"], {"matched": 1})

    @unittest.skipUnless(os.name == "posix", "POSIX symlinks")
    def test_root_link_and_mid_read_replacement_rejected(self):
        self.put()
        tmp = self.root.with_name("Swapped")
        original = folder.read_entry

        def replace(*args):
            result = original(*args)
            self.root.rename(tmp)
            self.root.symlink_to(tmp, target_is_directory=True)
            return result

        with patch.object(folder, "read_entry", side_effect=replace):
            self.assertEqual(self.check()["issue"], "replaced")
        with store.db() as s:
            self.assertFalse(mail.listed(s))
        with self.assertRaises(folder.Issue):
            folder.location(self.root)

    def test_io_outside_transaction_and_late_scan_discarded(self):
        self.put()
        entered = threading.Event()
        release = threading.Event()
        real = folder.read_entry

        def delayed(*args):
            entered.set()
            release.wait(8)
            return real(*args)

        with (
            patch.object(folder, "read_entry", side_effect=delayed),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            future = pool.submit(self.check)
            self.assertTrue(entered.wait(4))
            try:
                with store.db() as s:
                    folder.pause(s.outlook, True)
                    s["focus"]["version"] = 2
                self.assertFalse(future.done())
            finally:
                release.set()
            future.result(timeout=3)
        with store.db() as s:
            self.assertFalse(mail.listed(s))
            self.assertFalse(s.outlook["folder"]["seen"])
            self.assertEqual(s["focus"]["version"], 2)

    def test_stale_timetable_or_disconnect_discards_batch(self):
        self.put()
        original = folder.read_entry
        for change in ("zone", "disconnect"):

            def switch(*args, what=change):
                result = original(*args)
                with store.db() as s:
                    if what == "zone":
                        s["zone"] = "America/Vancouver"
                    else:
                        folder.forget(s.outlook)
                return result

            with patch.object(folder, "read_entry", side_effect=switch):
                self.check()
            with store.db() as s:
                self.assertFalse(mail.listed(s))
        self.assertFalse(self.view()["enabled"])

    def test_batch_limits_and_inaccessible_files_do_not_starve_next(self):
        self.put("a.eml")
        self.put("b.eml", text="Problem Set 3 is due tomorrow.")
        with patch.object(folder, "MAX_FILES", 1):
            self.assertEqual(self.check()["issue"], "limit")
        with patch.object(folder, "MAX_BATCH", 1):
            with patch.object(folder, "read_entry", side_effect=PermissionError):
                first = self.check()
                self.assertEqual(first["pending"], 1)
                self.assertEqual(first["unreadable"], 1)
                failed = set(self.deferred)
            second = self.check()
            self.assertEqual(second["pending"], 0)
            self.assertEqual(second["unreadable"], 1)
            with store.db() as s:
                self.assertFalse(failed.intersection(s.outlook["folder"]["seen"]))
            self.assertEqual(self.check()["counts"], {"matched": 2})

    def test_multiple_batches_of_placeholders_cannot_block_older_mail(self):
        good = self.put("course.eml")
        now = time.time()
        os.utime(good, (now - 120, now - 120))
        for index in range(5):
            self.put(f"pending-{index}.eml")
        read = folder.read_entry
        attempts = []

        def offline(*args):
            name = args[2]
            attempts.append(name)
            if name != "course.eml":
                raise PermissionError
            return read(*args)

        with patch.object(folder, "MAX_BATCH", 2):
            with patch.object(folder, "read_entry", side_effect=offline):
                for _ in range(3):
                    status = self.check()
                self.assertEqual(status["counts"], {"matched": 1})
                self.assertEqual(len(set(attempts)), 6)
                self.assertEqual(status["unreadable"], 5)
                self.assertEqual(status["pending"], 0)
                attempts.clear()
                for _ in range(3):
                    self.check()
                self.assertEqual(len(set(attempts)), 5)
            for _ in range(3):
                status = self.check()
        self.assertEqual(status["unreadable"], 0)
        self.assertEqual(status["counts"], {"matched": 1, "duplicate": 5})

    def test_worker_wakes_processes_new_files_and_stops(self):
        self.put()
        worker = threading.Thread(target=folder.worker, args=(self.stop,), daemon=True)
        with patch.object(folder, "INTERVAL", 0.1):
            worker.start()
            try:
                for i in (1, 2):
                    if i == 2:
                        self.put("b.eml", text="Assignment 2 due tomorrow.")
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline:
                        if self.view()["counts"].get("matched") == i:
                            break
                        time.sleep(0.05)
                    self.assertEqual(self.view()["counts"]["matched"], i)
            finally:
                self.stop.set()
                folder.wake.set()
                worker.join(3)
        self.assertFalse(worker.is_alive())
