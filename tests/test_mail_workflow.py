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
    def test_large_review_indexes_active_courses_once_and_respects_ambiguity(self):
        self.canvas(
            *(
                assignment(id=f"canvas-8-{i}", title=f"Exercise {i}")
                for i in range(100)
            ),
            assignment(id="canvas-8-101", title="Exercise 2"),
        )
        with store.db() as s:
            rows = mail_extract.extract(
                TWO, "", RULE, SENT, winter(), ZONE, trusted=True
            )
            mail_store.record(
                s,
                [dict(rows[-1], title=f"Exercise {i}") for i in range(100)],
                scope="account",
                message="test",
                stamp=SENT,
            )
        with patch.object(
            mail_store.updates,
            "timetable_courses",
            wraps=mail_store.updates.timetable_courses,
        ) as courses:
            view = self.call("overview")
        # Once for the morning digest and once for the review view.
        self.assertLessEqual(courses.call_count, 2)
        self.assertEqual(view["review"], 99)
        row = next(x for x in view["items"] if x["title"] == "Exercise 2")
        self.assertFalse(row["canvasId"])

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


class Provenance(MailCase):
    def test_changing_canvas_account_never_reattaches_prior_study(self):
        self.canvas(assignment(due="2027-01-15T17:00"))
        _, uid = self.record()
        original = self.call("action", id=uid, action="add", week="2027-01-11")["task"]
        self.client.post("/api/disconnect/canvas").raise_for_status()
        detached = next(iter(self.state()["tasks"]))
        self.assertNotEqual(detached, original)
        with store.db() as s:
            s["auth"]["canvas"] = dict(user="8", host=conn.QUERCUS)
            app.apply_course_sync(
                s, Rows([assignment(due="2027-01-15T17:00")]), conn.source_id(s)
            )
        saved = self.state()
        self.assertIn(detached, saved["tasks"])
        self.assertFalse(saved["taskWeeks"][original])
        self.assertEqual(saved["taskWeeks"][detached], ["2027-01-11"])
        self.assertFalse(self.call("detail", id=uid)["canvasId"])

    def test_late_same_deadline_keeps_confirmation_and_local_pick(self):
        _, uid = self.paste()
        self.call("action", id=uid, action="confirm")
        self.call("action", id=uid, action="add", week="2027-01-11")
        self.canvas(assignment(due="2027-01-15T17:00"))
        detail = self.call("detail", id=uid)
        self.assertEqual(detail["state"], "adopted")
        self.assertEqual(detail["canvasId"], "canvas-8-11")
        self.assertEqual(len(self.state()["tasks"]), 1)
        self.canvas(assignment(due="2027-01-18T16:00"))
        self.assertEqual(self.call("detail", id=uid)["state"], "conflict")

    def test_user_edits_survive_late_canvas_and_school_reminders_keep_original_fields(
        self,
    ):
        _, uid = self.record()
        tid = self.call("action", id=uid, action="add", week="2027-01-11")["task"]
        self.client.post(
            "/api/tasks/" + tid,
            json=dict(
                course="ABC123",
                title="My private preparation",
                estimatedHours=3,
                due="2027-01-15T17:00",
                priority="High",
            ),
        ).raise_for_status()
        with store.db() as s:
            s["auth"]["gmail"] = {"email": "student@example.org"}
        self.canvas(assignment())
        detail = self.call("detail", id=uid)
        self.assertEqual(detail["canvasId"], "canvas-8-11")
        self.assertEqual(detail["state"], "conflict")
        self.call("action", id=uid, action="confirm", choice="local")
        now = epoch("2027-01-14T09:00")
        with store.db() as s:
            store.reminders(s, now)
            store.reminders(s, now)
            self.assertEqual(len(s["alerts"]), 1)
            self.assertEqual(len(s["pending"]), 1)
            self.assertEqual(s["pending"][0]["title"], "Problem Set 2")
            self.assertEqual(s["pending"][0]["due"], epoch("2027-01-15T16:00"))
            self.assertNotIn("private preparation", str(s["pending"]))
            store.reconcile(
                s,
                Rows([assignment(due="2027-01-15T18:00")]),
                conn.source_id(s),
                now + 60,
            )
            changes = [a for a in s["pending"] if a["kind"] == "Deadline changed"]
            self.assertEqual(len(changes), 1)
            self.assertEqual(changes[0]["due"], epoch("2027-01-15T18:00"))
            self.assertNotIn("private preparation", str(s["pending"]))
        self.assertEqual(self.call("detail", id=uid)["state"], "conflict")
        saved = self.state()["tasks"]["canvas-8-11"]
        self.assertEqual(saved["title"], "My private preparation")
        self.assertEqual(saved["priority"], "High")
        self.assertEqual(saved["estimatedHours"], 3)
        self.assertEqual(saved["due"], epoch("2027-01-15T17:00"))

    def test_undo_reverts_reviewed_fields_without_overwriting_subsequent_task_edits(
        self,
    ):
        _, uid = self.record()
        task = self.call("action", id=uid, action="add", week="2027-01-11")["task"]
        self.call(
            "action", id=uid, action="confirm", title="Updated", due="2027-01-16T14:00"
        )
        self.assertEqual(self.state()["tasks"][task]["title"], "Updated")
        self.call("action", id=uid, action="undo")
        self.assertEqual(self.state()["tasks"][task]["title"], "Problem Set 2")
        self.assertEqual(self.state()["tasks"][task]["due"], epoch("2027-01-15T17:00"))
        self.call("action", id=uid, action="confirm", title="Edited twice")
        self.client.post(
            "/api/tasks/" + task, json={"title": "My own edit"}
        ).raise_for_status()
        self.call("action", id=uid, action="undo")
        self.assertEqual(self.state()["tasks"][task]["title"], "My own edit")

    def test_undo_local_override_after_canvas_adoption_restores_school_deadline(self):
        self.canvas(assignment())
        _, uid = self.record()
        self.call("action", id=uid, action="confirm", choice="local")
        tid = self.call("action", id=uid, action="add", week="2027-01-11")["task"]
        self.assertEqual(self.state()["tasks"][tid]["due"], epoch("2027-01-15T17:00"))
        self.call("action", id=uid, action="undo")
        self.assertEqual(self.state()["tasks"][tid]["due"], epoch("2027-01-15T16:00"))
        self.assertEqual(self.state()["taskWeeks"][tid], ["2027-01-11"])
        self.assertEqual(self.call("detail", id=uid)["state"], "conflict")

    def test_previously_chosen_canvas_accepts_explicit_deadline_and_rejects_stale_form(
        self,
    ):
        self.canvas(assignment())
        self.client.post(
            "/api/week-choice",
            json=dict(task="canvas-8-11", week="2027-01-11", selected=True),
        ).raise_for_status()
        _, uid = self.record()
        version = self.call("detail", id=uid)["version"]
        self.call("action", id=uid, action="confirm", choice="local", version=version)
        self.assertEqual(
            self.state()["tasks"]["canvas-8-11"]["due"], epoch("2027-01-15T17:00")
        )
        self.call("action", 409, id=uid, action="undo", version=version)
        self.call("action", id=uid, action="undo")
        self.assertEqual(
            self.state()["tasks"]["canvas-8-11"]["due"], epoch("2027-01-15T16:00")
        )


class Revisions(MailCase):
    def test_forward_extension_and_link_followup_preserve_the_adopted_task(self):
        self.canvas(assignment(due="2027-01-15T17:00"))
        (uid,) = self.record("Problem Set 2 due Jan 15 at 5 pm.", message="original")
        tid = self.call("action", id=uid, action="add", week="2027-01-11")["task"]
        msg = "Problem Set 2 extended from Jan 15 to Jan 22 at 6 pm."
        for text, name, dt in [
            (msg, "update", 3600),
            (msg, "update", 3600),
            (
                "Problem Set 2 is now due Jan 22 at 6 pm. " + assignment()["url"],
                "link",
                4000,
            ),
        ]:
            self.assertEqual(self.record(text, message=name, sent=SENT + dt), [uid])
        result = self.call("detail", id=uid)
        self.assertEqual(result["state"], "conflict")
        self.assertEqual(result["task"], tid)
        self.assertEqual(result["due"], epoch("2027-01-22T18:00"))
        self.assertEqual(len(result["evidence"]), 3)
        self.assertEqual(self.state()["tasks"][tid]["due"], epoch("2027-01-15T17:00"))
        self.call("action", id=uid, action="confirm", choice="local")
        self.assertEqual(self.state()["tasks"][tid]["due"], epoch("2027-01-22T18:00"))
        self.assertEqual(self.state()["taskWeeks"][tid], ["2027-01-11"])

    def test_reverse_extension_matches_old_canvas_day_and_retracts_newest(self):
        self.canvas(assignment(due="2027-01-15T17:00"))
        (uid,) = self.record(
            "Problem Set 2 extended from Jan 15 to Jan 22 at 6 pm.",
            message="update",
            sent=SENT + 30,
        )
        self.assertEqual(self.call("detail", id=uid)["canvasId"], "canvas-8-11")
        for i in range(2):
            self.assertEqual(
                self.record("Problem Set 2 due Jan 15 at 5 pm.", message="old"), [uid]
            )
        result = self.call("detail", id=uid)
        self.assertEqual(result["state"], "conflict")
        self.assertEqual(result["day"], "2027-01-22")
        self.assertEqual(len(result["evidence"]), 2)
        with store.db() as s:
            mail_store.remove_message(s.outlook, "update")
        result = self.call("detail", id=uid)
        self.assertEqual(result["day"], "2027-01-15")
        self.assertFalse(result["prior"])
        self.assertEqual(result["state"], "review")
        self.assertEqual(len(result["evidence"]), 1)

    def test_never_collapse_recurring_work_or_two_different_canonical_links(self):
        for i, text in enumerate(
            [
                "Problem Set 2 due Jan 15 at 5 pm. " + assignment()["url"],
                "Problem Set 2 due Jan 15 at 5 pm. https://q.utoronto.ca/courses/8/assignments/12",
                "Problem Set 2 due Jan 22 at 5 pm.",
                "Problem Set 2 due Jan 15 at 5 pm.",
            ]
        ):
            self.record(text, message=str(i))
        self.assertEqual(len(self.call("overview")["items"]), 4)
        self.assertNotEqual(
            mail_store.normal("本周作业"), mail_store.normal("预习作业")
        )

    def test_unlinked_followup_uses_canonical_link_even_across_canvas_titles(self):
        self.canvas(assignment(title="PS2"))
        (uid,) = self.record(
            "Problem Set 2 due Jan 15 at 5 pm. " + assignment()["url"], message="old"
        )
        self.assertEqual(
            self.record(
                "Problem Set 2 due Jan 15 at 6 pm.", message="new", sent=SENT + 60
            ),
            [uid],
        )
        row = self.call("detail", id=uid)
        self.assertEqual(row["canvasId"], "canvas-8-11")
        self.assertEqual(row["state"], "conflict")
        self.assertEqual(row["due"], epoch("2027-01-15T18:00"))


class SurvivingChoices(MailCase):
    def test_range_rebuild_receives_latest_first_and_keeps_the_only_pick(self):
        (uid,) = self.record("Problem Set 2 due Jan 15 at 5 pm.", message="first")
        task = self.call("action", id=uid, action="add", week="2027-01-11")["task"]
        new = "Problem Set 2 extended from Jan 15 to Jan 22 at 6 pm."
        self.record(new, message="new", sent=SENT + 100)
        self.call("action", id=uid, action="confirm")
        self.call("clear")
        (uid,) = self.record(new, message="new", sent=SENT + 100)
        self.call("action", id=uid, action="add", week="2027-01-18")
        self.assertEqual(list(self.state()["tasks"]), [task])
        self.assertEqual(self.state()["taskWeeks"][task], ["2027-01-11", "2027-01-18"])

    def test_late_canvas_can_match_adopted_task_without_recovering_cleared_evidence(
        self,
    ):
        _, uid = self.record()
        task = self.call("action", id=uid, action="add", week="2027-01-04")["task"]
        with store.db() as s:
            s["focus"]["history"].append(
                dict(task=task, duration=200, privateStudy=True)
            )
        self.call("clear")
        self.canvas(assignment(due="2027-01-15T17:00"))
        saved = self.state()
        self.assertEqual(list(saved["tasks"]), ["canvas-8-11"])
        self.assertEqual(saved["focus"]["history"][0]["task"], "canvas-8-11")
        self.assertEqual(saved["taskWeeks"]["canvas-8-11"], ["2027-01-04"])
        self.assertFalse(self.call("overview")["items"])
        with store.db() as s:
            self.assertNotIn("Problem Set", str(s.outlook))
            self.assertNotIn("ABC123", str(s.outlook))

    def test_private_course_selection_cannot_attach_to_a_different_section_after_removal(
        self,
    ):
        (uid,) = self.record(
            "Problem Set 2 due Jan 15 at 5 pm.", rule=dict(RULE, section="TUT0101")
        )
        self.call("action", id=uid, action="add", week="2027-01-04")
        self.call("clear")
        self.canvas(assignment(due="2027-01-15T17:00", course="ABC123 TUT0201"))
        self.assertEqual(len(self.state()["tasks"]), 2)

    def test_purge_expires_each_unadopted_excerpt_even_when_new_notice_exists(self):
        (uid,) = self.record("Problem Set 2 due Jan 15 at 5 pm.", message="old")
        rows = mail_extract.extract(
            "Problem Set 2 due Jan 15 at 6 pm.",
            "",
            RULE,
            SENT + 3600,
            winter(),
            ZONE,
            trusted=True,
        )
        with store.db() as s:
            mail_store.record(
                s, rows, scope="account", message="new", stamp=SENT + 3600
            )
            mail_store.purge(s.outlook, SENT + mail_store.RETENTION)
            item = s.outlook["items"][uid]
            self.assertEqual([r["message"] for r in item["refs"]], ["new"])
            self.assertNotIn("5 pm", str(s.outlook))
            mail_store.purge(s.outlook, SENT + mail_store.RETENTION + 3600)
            self.assertNotIn(uid, s.outlook["items"])

    def test_modified_local_deadline_after_move_needs_explicit_review(self):
        _, uid = self.record()
        tid = self.call("action", id=uid, action="add", week="2027-01-11")["task"]
        self.client.post(
            "/api/tasks/" + tid,
            json=dict(title="Student title", course="ABC123", due="2027-01-15T14:00"),
        ).raise_for_status()
        self.call("clear")
        self.record("Problem Set 2 due Jan 15 at 6 pm.")
        detail = self.call("detail", id=uid)
        self.assertEqual(detail["state"], "conflict")
        self.assertEqual(detail["plannerDue"], epoch("2027-01-15T14:00"))
        self.call("action", id=uid, action="confirm")
        self.assertEqual(self.state()["tasks"][tid]["title"], "Student title")
        self.assertEqual(self.state()["tasks"][tid]["due"], epoch("2027-01-15T18:00"))

    def test_shared_canvas_assignment_never_combines_paste_and_inbox_proof(self):
        self.canvas(assignment(due="2027-01-15T17:00"))
        _, paste = self.paste()
        self.call("action", id=paste, action="confirm")
        self.call("action", id=paste, action="add", week="2027-01-11")
        _, inbox = self.record()
        self.assertNotEqual(inbox, paste)
        self.call("action", id=inbox, action="add", week="2027-01-04")
        with store.db() as s:
            mail_store.clear_sources(s, forget_ignored=True)
        _, again = self.record()
        self.assertEqual(again, inbox)
        self.assertEqual(self.call("detail", id=paste)["provider"], "Paste")
        self.assertEqual(self.call("detail", id=inbox)["provider"], "Outlook")
        self.assertEqual(len(self.call("detail", id=paste)["evidence"]), 1)
        self.assertEqual(len(self.state()["tasks"]), 1)
