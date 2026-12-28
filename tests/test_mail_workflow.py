"""Course mail review, consent and account-independent weekly picks."""

import json
import sqlite3
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import httpx
from fastapi.testclient import TestClient
from test_mail_extract import RULE, SENT, TWO, ZONE, epoch, winter

from nortivation import (
    app,
    coach,
    insights,
    mail_extract,
    mail_store,
    outlook,
    planner,
    store,
    timetable,
)
from nortivation import connections as conn


class Rows(list):
    courses = [{"id": 8, "code": "ABC123", "termName": "Winter 2027"}]


def assignment(due="2027-01-15T16:00", **kw):
    return dict(
        dict(
            id="canvas-8-11",
            title="Problem Set 2",
            course="ABC123",
            due=epoch(due),
            submitted=False,
            source="Canvas",
            url=conn.QUERCUS + "/courses/8/assignments/11",
        ),
        **kw,
    )


class MailCase(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "HOME", self.home))
        self.enterContext(patch.object(conn, "CANVAS", conn.QUERCUS))
        self.enterContext(patch.object(conn, "DEV", False))
        self.enterContext(patch.object(conn, "FEED", ""))
        self.enterContext(patch.object(outlook, "stamp", return_value=SENT))
        self.enterContext(patch.object(app, "now", return_value=SENT))
        self.client = TestClient(
            app.app,
            base_url=conn.ORIGIN,
            headers={"X-Nortivation": "1", "Origin": conn.ORIGIN},
        )
        self.addCleanup(self.client.close)
        with store.db() as s:
            s["term"] = winter()

    def call(self, path, code=200, **data):
        reply = self.client.post("/api/outlook/" + path, json=data)
        self.assertEqual(reply.status_code, code, reply.text[:180])
        return reply.json()

    def paste(self, body=TWO, **kw):
        return self.call(
            "paste", body=body, course="ABC123", sent="2027-01-11T09:00", **kw
        )["ids"]

    def state(self):
        return self.client.get("/api/state").json()

    def record(self, body=TWO, message="message", **kw):
        rows = mail_extract.extract(
            body,
            "",
            kw.get("rule", RULE),
            kw.get("sent", SENT),
            winter(),
            ZONE,
            trusted=True,
        )
        with store.db() as s:
            return mail_store.record(
                s, rows, scope="account", message=message, stamp=SENT
            )

    def canvas(self, *rows):
        with store.db() as s:
            s["auth"]["canvas"] = dict(user="7", host=conn.QUERCUS)
            app.apply_course_sync(s, Rows(rows), conn.source_id(s))


class Review(MailCase):
    def test_guard_and_validation_never_echo(self):
        secret = "raw-not-for-errors"
        for headers in [{"Origin": "https://example.org"}, {"X-Nortivation": "0"}]:
            response = self.client.post(
                "/api/outlook/paste", headers=headers, json={"body": secret}
            )
            self.assertEqual(response.status_code, 403)
        self.assertNotIn(
            secret, str(self.call("paste", 422, body=secret, subject=secret * 100))
        )
        self.assertNotIn(secret, str(self.call("action", 422, id=secret)))
        self.assertEqual(
            self.client.post("/api/outlook/paste", content=b"{}").status_code, 415
        )

    def test_paste_review_undo_and_no_external_requests(self):
        with (
            patch.object(
                httpx.HTTPTransport, "handle_request", side_effect=AssertionError
            ) as graph,
            patch.object(app.chatgpt, "ask", side_effect=AssertionError) as ask,
        ):
            self.assertFalse(self.call("overview")["items"])
            self.assertFalse(self.state()["canvas"])
            room, work = self.paste(TWO + "\nRegards,\nNeverStoreTheSignature")
            self.assertEqual(self.paste(), [room, work])
            self.assertEqual(self.call("overview")["review"], 2)
            self.assertNotIn("Problem Set", str(self.state()))
            self.assertNotIn(
                "NeverStoreTheSignature", str(self.call("detail", id=work))
            )
            self.assertNotIn(
                "NeverStoreTheSignature",
                (self.home / "planner.sqlite3").read_bytes().decode(errors="ignore"),
            )
            self.assertNotIn("quote", str(self.call("overview")))
            self.call("action", 409, id=work, action="add", week="2027-01-11")
            self.assertFalse(self.state()["tasks"])
            details = self.call("detail", id=room)
            self.assertEqual(details["links"], [])
            self.call(
                "action",
                422,
                id=room,
                action="confirm",
                day="2027-01-15",
                section="TUT0101",
            )
            self.call("action", id=room, action="confirm", version=details["version"])
            self.assertEqual(
                self.call("detail", id=room)["links"],
                [{"day": "2027-01-14", "index": 0}],
            )
            self.call(
                "action", 409, id=room, action="ignore", version=details["version"]
            )
            self.call("action", id=room, action="undo")
            self.assertFalse(self.call("detail", id=room)["links"])
            self.call("action", id=room, action="ignore")
            self.assertEqual(self.call("overview")["review"], 1)
            self.call("action", id=room, action="undo")
            self.assertEqual(self.call("overview")["review"], 2)
            ask.assert_not_called()
            graph.assert_not_called()

    def test_concurrent_atomic_cross_week_adoption_and_unpick(self):
        _, uid = self.paste()
        self.call("action", id=uid, action="confirm", title="Practice set")

        def add(_):
            return outlook.action(
                outlook.Action(id=uid, action="add", week="2027-01-04")
            )["task"]

        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(add, range(8)))
        self.assertEqual(len(set(ids)), 1)
        tid = ids[0]
        s = self.state()
        self.assertEqual(len(s["tasks"]), 1)
        self.assertEqual(s["tasks"][tid]["due"], epoch("2027-01-15T17:00"))
        self.assertEqual(s["taskWeeks"][tid], ["2027-01-04"])
        self.client.post(
            "/api/focus/start", json=dict(version=0, task=tid, week="2027-01-04")
        ).raise_for_status()
        self.client.post(
            "/api/week-choice", json=dict(task=tid, week="2027-01-04", selected=False)
        ).raise_for_status()
        self.assertEqual(self.state()["taskWeeks"][tid], [])
        self.assertEqual(self.state()["focus"]["active"]["task"], tid)
        self.client.post(
            "/api/tasks/" + tid, json=dict(title="Lab", due="2027-01-20T11:00")
        ).raise_for_status()
        self.assertEqual(self.state()["taskWeeks"][tid], [])
        self.assertTrue(self.state()["tasks"][tid]["privateStudy"])
        self.call("clear")
        self.assertEqual(self.state()["tasks"][tid]["title"], "Lab")
        self.assertFalse(self.call("overview")["items"])

    def test_atomic_invalid_week_and_manual_rules_unchanged(self):
        _, uid = self.record()
        self.call("action", 422, id=uid, action="add", week="2150-01-01")
        self.assertFalse(self.state()["tasks"])
        self.assertFalse(self.call("detail", id=uid)["task"])
        self.client.post(
            "/api/tasks", json=dict(title="Personal", due="2027-01-15T17:00")
        ).raise_for_status()
        self.assertEqual(list(self.state()["taskWeeks"].values()), [["2027-01-11"]])

    def test_isolation_from_legacy_export_ai_notifications_and_email(self):
        _, uid = self.record()
        with store.db() as s:
            s["auth"]["gmail"] = {"email": "test@example.org"}
        with patch.object(time, "time", return_value=epoch("2027-01-14T09:00")):
            tid = self.call("action", id=uid, action="add", week="2027-01-11")["task"]
        now = datetime.fromtimestamp(epoch("2027-01-14T09:00"), ZoneInfo(ZONE))
        with store.db() as s:
            s["coachSettings"] = {"email": True, "morning": True}
            store.reminders(s, int(now.timestamp()))
            self.assertTrue(
                next(a["localOnly"] for a in s["alerts"] if a["task"] == tid)
            )
            self.assertFalse(s["pending"])
            self.assertNotIn(b"Problem Set", timetable.export(s))
            self.assertEqual(planner.data(s, now)[0]["deadlines"], [])
            self.assertNotIn(
                "Problem Set",
                coach.prompt(
                    s, coach.Help(mode="ask", text="Study", context=True), now
                ),
            )
            self.assertFalse(coach.candidates(s, now))
            insights.reports(s, now)
            self.assertNotIn("Problem Set", str(s["pending"]))
            self.assertNotIn("BA 1200", json.dumps(s))
        self.assertNotIn("BA 1200", str(self.state()))

    def test_retention_and_tombstones(self):
        a, b = self.record()
        self.call("action", id=a, action="ignore")
        with store.db() as s:
            mail_store.purge(s.outlook, SENT + 30 * 86400)
            self.assertFalse(s.outlook["items"])
        self.assertEqual(self.record(), [b])
        self.assertNotIn(a, str(self.call("overview")))

    def test_idempotent_schema_upgrade(self):
        with closing(sqlite3.connect(self.home / "planner.sqlite3")) as con:
            serialized = con.execute("SELECT data FROM planner").fetchone()[0]
            self.assertFalse(
                con.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='outlook_workspace'"
                ).fetchone()
            )
        self.assertFalse(self.call("overview")["items"])
        a = self.state()
        self.call("overview")
        self.assertEqual(self.state()["revision"], a["revision"])
        self.assertEqual(json.loads(serialized)["term"], a["term"])


class Matching(MailCase):
    def test_07_canvas_first_conflict_then_keep_canonical_task(self):
        original = assignment()
        self.canvas(original)
        url = original["url"]
        work = "Problem Set 2 due Jan 15 at 5 pm. " + url
        for msg in ["later", "earlier", "later", "earlier"]:
            (uid,) = self.record(work, message=msg)
        detail = self.call("detail", id=uid)
        self.assertEqual(detail["state"], "conflict")
        self.assertEqual(len(detail["evidence"]), 2)
        self.assertEqual(detail["canvasDue"], epoch("2027-01-15T16:00"))
        self.assertEqual(detail["due"], epoch("2027-01-15T17:00"))
        self.assertEqual(len(self.call("overview")["items"]), 1)
        self.call("action", 409, id=uid, action="add", week="2027-01-11")
        self.call("action", 409, id=uid, action="confirm")
        self.call("action", id=uid, action="confirm", choice="canvas")
        tid = self.call("action", id=uid, action="add", week="2027-01-11")["task"]
        self.assertEqual(tid, "canvas-8-11")
        self.assertEqual(self.state()["tasks"][tid]["due"], original["due"])
        self.assertFalse(self.state()["tasks"][tid].get("privateStudy"))
        self.assertEqual(self.state()["taskWeeks"][tid], ["2027-01-11"])
        self.canvas(assignment(submitted=True))
        self.assertTrue(self.state()["tasks"][tid]["done"])
        self.canvas()
        self.assertEqual(len(self.state()["tasks"]), 1)
        self.assertEqual(next(iter(self.state()["tasks"].values()))["source"], "local")

    def test_late_canvas_after_adoption_preserves_picks_effort_timer_and_history(self):
        _, uid = self.record()
        tid = self.call("action", id=uid, action="add", week="2027-01-04")["task"]
        with store.db() as s:
            s["tasks"][tid].update(priority="High", estimatedHours=2)
            s["focus"]["active"] = dict(task=tid, since=None, session="id", title="Set")
            s["focus"]["history"].append(dict(task=tid, duration=200))
        self.canvas(assignment())
        state = self.state()
        self.assertEqual(list(state["tasks"]), ["canvas-8-11"])
        for t in (state["focus"]["active"], state["focus"]["history"][0]):
            self.assertEqual(t["task"], "canvas-8-11")
        self.assertEqual(state["tasks"]["canvas-8-11"]["priority"], "High")
        self.assertEqual(state["taskWeeks"]["canvas-8-11"], ["2027-01-04"])
        self.assertEqual(self.call("detail", id=uid)["state"], "conflict")
        self.call("action", id=uid, action="confirm", choice="local")
        self.canvas(assignment())
        self.assertEqual(
            self.state()["tasks"]["canvas-8-11"]["due"], epoch("2027-01-15T17:00")
        )
        self.client.post("/api/disconnect/canvas").raise_for_status()
        entry = next(iter(self.state()["tasks"].values()))
        self.assertEqual(entry["source"], "local")
        self.assertEqual(self.state()["focus"]["active"]["task"], entry["id"])

    def test_mail_first_separate_sections_dates_and_revisions(self):
        (uid,) = self.record(
            "Problem Set 2 due Jan 15 at 5 pm.", rule=dict(RULE, section="TUT0101")
        )
        self.canvas(assignment(course="ABC123 TUT0201"))
        self.assertFalse(self.call("detail", id=uid)["canvasId"])
        self.canvas(assignment(due="2027-01-22T17:00"))
        self.assertFalse(self.call("detail", id=uid)["canvasId"])
        self.canvas(assignment(due="2027-01-15T17:00"))
        self.assertEqual(self.call("detail", id=uid)["canvasId"], "canvas-8-11")
        (move,) = self.record(
            "TUT0101 on Jan 14 moves to BA 1200.", message="new", sent=SENT + 600
        )
        self.record("TUT0101 on Jan 14 moves to BA 1300.", message="old")
        details = self.call("detail", id=move)
        self.assertEqual(details["proposed"], "BA 1200")
        self.assertEqual(details["state"], "conflict")
        self.assertFalse(details["links"])
