"""Morning window, catch-up, privacy of prior report and timer paths."""

from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from test_mail_extract import RULE, ZONE, epoch
from test_mail_graph import NEXT, GraphCase, body, entry, error, page

from nortivation import insights, mail_digest, outlook, store


class Digest(GraphCase):
    def setUp(self):
        super().setUp()
        self.enterContext(
            patch.object(outlook, "stamp", side_effect=lambda: self.clock.return_value)
        )
        self.day = "2027-01-14"
        self.clock.return_value = epoch(self.day + "T09:00")

    def test_digest_once_per_local_morning_only_after_complete_incremental_sync(self):
        opp = dict(
            RULE, sender="faculty@example.org", course="Careers", type="opportunity"
        )
        self.connect(rules=[RULE, opp], opportunities=True)
        with store.db() as s:
            s["auth"]["gmail"] = {"email": "student@example.org"}
            s["coachSettings"] = dict(morning=True, email=True)
        before = self.poll(
            page(entry(), link=NEXT, final=False),
            body(),
            error(503),
            expected="unavailable",
        )
        self.assertFalse(before["daily"])
        self.assertTrue(before["partial"])
        result = self.poll(
            page(
                entry("uncertain"),
                entry("summer", "faculty@example.org", subject="Summer research"),
            ),
            body("Tutorial moved to Friday.", "uncertain"),
            body(
                "Summer research 2027. Apply by Feb 10 at 4 PM Toronto time. Prepare a CV.",
                "summer",
            ),
        )
        summary = result["daily"]
        self.assertEqual(summary["date"], self.day)
        self.assertTrue(all(len(items) == 1 for items in summary["groups"].values()))
        self.assertNotIn("BA 1200", str(summary))
        self.assertNotIn("daily", self.state())
        with store.db() as s:
            self.assertFalse(s["pending"] or s["alerts"])
        self.clock.return_value += 1800
        self.poll(page())
        self.assertEqual(self.view()["daily"], summary)
        self.call("read-brief", id=summary["id"])
        first = self.view()["daily"]
        self.assertTrue(first["read"])
        self.assertEqual(first["at"], summary["at"])
        self.clock.return_value = epoch("2027-01-15T07:00")
        self.assertFalse(self.view()["daily"])
        self.poll(page(), manual=False)
        self.assertFalse(self.view()["daily"]["read"])
        self.call("read-brief", 409, id=summary["id"])
        self.client.post("/api/read", json={"brief": summary["id"]}).raise_for_status()
        self.assertFalse(self.view()["daily"]["read"])
        current = self.view()["daily"]["id"]
        self.client.post("/api/read", json={"brief": current}).raise_for_status()
        self.assertTrue(self.view()["daily"]["read"])

    def test_no_digest_before_window_late_or_disabled_rebuild_no_repeat(self):
        self.connect()
        self.clock.return_value = epoch(self.day + "T06:59")
        self.assertFalse(self.poll(page(entry()), body())["daily"])
        self.clock.return_value = epoch(self.day + "T07:00")
        self.assertFalse(self.view()["daily"])
        self.assertTrue(self.poll(page())["daily"])
        self.configure(rebuild=True)
        self.assertFalse(self.poll(page(entry()), body())["daily"])
        self.clock.return_value = epoch("2027-01-15T13:00")
        self.assertFalse(self.poll(page())["daily"])
        self.clock.return_value = epoch("2027-01-16T09:00")
        self.configure(morning=False)
        self.assertFalse(
            self.poll(page(entry("amb")), body("Tutorial moved to Friday.", "amb"))[
                "daily"
            ]
        )
        self.assertEqual(len(self.view()["items"]), 3)

    def test_expiry_and_private_metrics_never_reach_legacy_reports(self):
        self.connect()
        self.poll(page(entry()), body())
        uid = self.item("Assignment")["id"]
        task = self.call("action", id=uid, action="add", week="2027-01-11")["task"]
        now = datetime.fromtimestamp(self.clock.return_value, ZoneInfo(ZONE))
        with store.db() as s:
            s["auth"]["apple"] = {"email": "student@example.org"}
            s["coachSettings"] = dict(morning=True, email=True)
            s["focus"]["history"].append(
                dict(
                    task=task,
                    session="1",
                    since=(self.clock.return_value - 3600) * 1000,
                    duration=3600000,
                    privateStudy=True,
                )
            )
            self.assertEqual(insights.overview(s, now)["week"], 60)
            store.reminders(s, self.clock.return_value)
            insights.reports(s, now)
            self.assertTrue(s["alerts"][-1]["localOnly"])
            self.assertEqual(len(s["pending"]), 1)
            self.assertIn("0/0 weekly tasks", s["pending"][0]["title"])
            self.assertIn("0 min focused", s["pending"][0]["title"])
            self.assertNotIn("Problem Set", str(s["pending"]))
            self.assertNotIn("BA 1200", str(s["pending"]))
            mail_digest.refresh(s, self.clock.return_value + 86400)
            self.assertFalse(s.outlook.get("daily"))

    def test_campus_day_and_exact_72_hours(self):
        self.connect()
        self.clock.return_value = epoch("2027-01-12T10:00")
        text = "Essay 1 due Jan 15 at 10 am. Essay 2 due Jan 15 at 10:01 am."
        daily = self.poll(page(entry()), body(text))["daily"]
        self.assertEqual(len(daily["groups"]["soon"]), 1)
        self.assertEqual(daily["date"], "2027-01-12")
