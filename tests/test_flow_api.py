"""Only a confirmed, current native folder choice may open the upload window."""

import base64
import io
import json
import threading
import time
from unittest.mock import patch
from zipfile import ZipFile

from test_mail_workflow import MailCase

from nortivation import (
    flow_assist,
    flow_setup,
    mail_folder,
    mail_picker,
    mail_store,
    outlook,
    store,
)

PICK = "power-automate/pick"
START = "power-automate/start"
STATUS = "power-automate/status"
CLOSE = "power-automate/close"


class FlowAPI(MailCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(outlook, "_selection", None))
        self.enterContext(patch.object(flow_assist, "_active", None))
        self.enterContext(patch.object(mail_folder, "wake", threading.Event()))
        self.enterContext(patch.object(mail_folder, "progress", {}))
        self.enterContext(
            patch("httpx.HTTPTransport.handle_request", side_effect=AssertionError)
        )
        self.enterContext(
            patch("nortivation.mail_auth.interactive", side_effect=AssertionError)
        )
        self.drive = self.home / "OneDrive-private@example.edu"
        self.path = self.drive / "2027 课程" / "Mail"
        self.path.mkdir(parents=True)
        self.choose = self.enterContext(
            patch.object(mail_picker, "choose", return_value=str(self.path))
        )
        self.roots = self.enterContext(
            patch.object(flow_setup, "roots", return_value=[(self.drive, True)])
        )
        self.start = self.enterContext(
            patch.object(
                flow_assist.Session, "start", autospec=True, side_effect=self.launch
            )
        )
        self.enterContext(
            patch.object(flow_assist.subprocess, "Popen", side_effect=AssertionError)
        )
        self.sent = None

    def launch(self, session, version, package, verify):
        session.version = version
        self.assertTrue(verify(version))
        session.state = "signin"
        self.sent = package

    def request_for(self, choice, version=""):
        return dict(
            version=version,
            selection=choice["selection"],
            cloudPath=choice["cloudPath"],
            scope="selected",
            senders=["TA@campus.example"],
            confirm=True,
        )

    def test_selection_only_and_real_scoped_package(self):
        choice = self.call(PICK, version="")
        self.assertFalse(choice["existing"])
        self.assertEqual(choice["cloudPath"], "/2027 课程/Mail")
        self.assertNotIn("private@", json.dumps(choice))
        self.assertFalse(self.call("overview")["folder"]["enabled"])
        self.start.assert_not_called()
        body = self.request_for(choice)
        response = self.client.post("/api/outlook/" + START, json=body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        begin = response.json()
        self.assertEqual(base64.b64decode(begin["fallback"]), self.sent)
        with ZipFile(io.BytesIO(self.sent)) as archive:
            data = json.loads(
                archive.read(
                    next(x for x in archive.namelist() if x.endswith("definition.json"))
                )
            )
            flow = data["properties"]["definition"]
            self.assertEqual(
                next(iter(flow["triggers"].values()))["inputs"]["parameters"]["from"],
                "ta@campus.example",
            )
            self.assertEqual(
                flow["actions"]["Without_attachments"]["actions"]["Create_file"][
                    "inputs"
                ]["parameters"]["folderPath"],
                choice["cloudPath"],
            )
            self.assertNotIn("private@", json.dumps(data))
        self.call(START, 409, **body)
        overview = self.call("overview")
        self.assertTrue(overview["folder"]["enabled"])
        self.assertEqual(overview["folder"]["version"], begin["version"])
        self.assertFalse(overview["connected"])
        self.assertTrue(mail_folder.wake.is_set())
        status = self.call(STATUS, id=begin["id"])
        self.assertEqual(
            status, {"id": begin["id"], "active": True, "status": "signin"}
        )
        for info in (status, overview, self.state()):
            raw = json.dumps(info, ensure_ascii=False)
            for secret in (
                "2027 课程",
                "ta@campus.example",
                "private@",
                "fallback",
                choice["selection"],
            ):
                self.assertNotIn(secret, raw)
        self.assertNotIn(
            b"ta@campus.example", (self.home / "planner.sqlite3").read_bytes()
        )
        self.call(CLOSE, 409, id="c" * 24)
        self.assertEqual(self.call(CLOSE, id=begin["id"])["status"], "cancelled")
        self.assertTrue(self.call("overview")["folder"]["enabled"])

    def test_wrong_origin_custom_payload_and_missing_consent(self):
        for endpoint in (PICK, START, CLOSE, STATUS):
            for headers in (
                {"Origin": "https://example.org"},
                {"X-Nortivation": "0"},
                {"Host": "example.org"},
            ):
                self.assertEqual(
                    self.client.post(
                        "/api/outlook/" + endpoint, json={}, headers=headers
                    ).status_code,
                    403,
                )
        self.assertEqual(
            self.client.post(
                "/api/outlook/" + PICK, json={"version": "", "path": "/private"}
            ).status_code,
            422,
        )
        self.choose.assert_not_called()
        body = self.request_for(self.call(PICK, version=""))
        for values in (
            dict(senders=[]),
            dict(senders=["@{secret()}"]),
            dict(scope="all", senders=[]),
            dict(scope="all", confirmAll=True),
            dict(confirm=False),
            dict(confirm=1),
            dict(confirmAll=True),
            dict(filename="/private"),
            dict(browser="custom"),
            dict(url="https://evil.example"),
            dict(zip="raw"),
        ):
            error = self.call(START, 422, **{**body, **values})
            self.assertNotIn("secret", str(error))
        self.start.assert_not_called()
        self.assertFalse(self.call("overview")["folder"]["enabled"])
        self.call(START, **{**body, "scope": "all", "confirmAll": True, "senders": []})
        with ZipFile(io.BytesIO(self.sent)) as z:
            payload = json.loads(
                z.read(next(f for f in z.namelist() if f.endswith("definition.json")))
            )
            trigger = next(
                iter(payload["properties"]["definition"]["triggers"].values())
            )
            self.assertNotIn("from", trigger["inputs"]["parameters"])

    def test_selection_purpose_expiry_and_folder_replacement(self):
        plain = self.call("folder/pick", version="")
        self.assertNotIn("cloudPath", plain)
        plain["cloudPath"] = "/2027 课程/Mail"
        self.call(START, 409, **self.request_for(plain))
        choice = self.call(PICK, version="")
        self.call(
            "folder/configure",
            409,
            version="",
            selection=choice["selection"],
            confirm=True,
        )
        with patch.object(
            outlook.time, "monotonic", return_value=time.monotonic() + 601
        ):
            self.call(START, 409, **self.request_for(choice))
        body = self.request_for(self.call(PICK, version=""))
        self.path.rename(self.path.with_name("Moved"))
        self.path.mkdir()
        self.call(START, 409, **body)
        self.assertFalse(self.call("overview")["folder"]["enabled"])
        self.start.assert_not_called()

    def test_unknown_layout_manual_name_and_invalid_or_personal_root(self):
        self.choose.return_value = str(self.drive)
        self.call(PICK, 422, version="")
        self.choose.return_value = str(self.path)
        self.roots.return_value = [(self.drive, False)]
        self.call(PICK, 422, version="")
        self.roots.return_value = []
        choice = self.call(PICK, version="")
        self.assertEqual(choice["cloudPath"], "")
        self.call(START, 409, **{**self.request_for(choice), "cloudPath": "/Another"})
        self.start.assert_not_called()
        body = self.request_for(self.call(PICK, version=""))
        self.call(START, **{**body, "cloudPath": "/Course/Mail"})
        self.start.assert_called_once()

    def test_reuse_paused_watch_and_keep_rules_without_reselecting(self):
        token = self.call("folder/pick", version="")["selection"]
        rule = dict(sender="teacher@campus.example", course="ABC123")
        self.call(
            "folder/configure", version="", selection=token, confirm=True, rules=[rule]
        )
        version = self.call("overview")["folder"]["version"]
        self.call("folder/control", action="pause", version=version)
        folder = self.call("overview")["folder"]
        version = folder["version"]
        self.choose.reset_mock()
        existing = self.call(PICK, version=version)
        self.assertTrue(existing["existing"])
        self.choose.assert_not_called()
        started = self.call(START, **self.request_for(existing, version))
        self.assertEqual(started["version"], version)
        self.assertEqual(self.call("overview")["folder"], folder)
        self.assertEqual(
            self.call("folder/settings", version=version)["rules"][0]["sender"],
            rule["sender"],
        )
        other = self.request_for(self.call(PICK, version=version), version)
        self.call(START, 409, **other)
        self.start.assert_called_once()
        self.assertTrue(outlook.flow_folder_current(version))
        self.call("folder/control", version=version, action="disconnect", confirm=True)
        self.assertFalse(outlook.flow_folder_current(version))
        self.assertEqual(self.call(STATUS, id=started["id"])["status"], "cancelled")

    def test_cancellation_errors_and_stale_revision_do_not_start(self):
        self.choose.return_value = ""
        self.assertIsNone(self.call(PICK, version=""))
        self.choose.return_value = str(self.path)
        body = self.request_for(self.call(PICK, version=""))
        self.call(START, 409, **{**body, "cloudPath": "/Wrong/Mail"})
        body = self.request_for(self.call(PICK, version=""))
        (self.home / flow_setup.LEGACY).write_bytes(b"altered")
        with patch.object(outlook, "FLOW_FILES", self.home):
            self.call(START, 503, **body)
        body = self.request_for(self.call(PICK, version=""))
        with store.db() as s:
            mail_folder.change(mail_store.workspace(s))
        self.call(START, 409, **body)
        self.assertFalse(self.call("overview")["folder"]["enabled"])
        self.assertTrue(flow_assist.current().done.is_set())
        self.start.assert_not_called()
