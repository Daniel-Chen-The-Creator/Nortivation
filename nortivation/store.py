"""Single-user snapshot. Each edit, including its notification outbox, commits atomically."""

import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import floating
from .startup import load_settings

ROOT = Path(__file__).resolve().parents[1]
DEV_SWITCH = load_settings(ROOT)
_commit_order = threading.Lock()


def data_home():
    """Use an existing planner in place. Never copy a database or overwrite a new one."""
    custom = os.getenv("NORTIVATION_HOME") or os.getenv("NORTHWEEK_HOME")
    if custom:
        return Path(custom).expanduser()
    current = Path.home() / ".nortivation"
    legacy = Path.home() / ".northweek"
    if (
        not (current / "planner.sqlite3").exists()
        and (legacy / "planner.sqlite3").is_file()
    ):
        return legacy
    return current


HOME = data_home()
HOME.mkdir(mode=0o700, parents=True, exist_ok=True)


def fresh():
    return dict(
        term=None,
        zone="America/Toronto",
        tasks={},
        alerts=[],
        auth={},
        sent={},
        baseline="",
        lastSync=0,
        error="",
        mailError="",
        pending=[],
        revision=0,
    )


class Snapshot(dict):
    """Load the independent mail workspace only when a transaction needs it."""

    def __init__(self, data, connection):
        super().__init__(data)
        self.connection = connection
        self._mail = None

    @property
    def outlook(self):
        if self._mail is None:
            self.connection.execute(
                "CREATE TABLE IF NOT EXISTS outlook_workspace "
                "(id INTEGER PRIMARY KEY, data TEXT NOT NULL)"
            )
            row = self.connection.execute(
                "SELECT data FROM outlook_workspace WHERE id=1"
            ).fetchone()
            self._before = row[0] if row else "{}"
            self._mail = json.loads(self._before)
        return self._mail

    def flush_mail(self):
        if self._mail is None:
            return False
        data = json.dumps(self._mail, separators=(",", ":"))
        if data == self._before:
            return False
        self.connection.execute(
            "INSERT OR REPLACE INTO outlook_workspace VALUES(1,?)", (data,)
        )
        return True


def outlook_guard():
    """Read committed connection and timetable state before a Graph request.

    The two rows belong to a single SQLite snapshot. Do not reserve a write
    lock or reserialize the task list and mail evidence for each message.
    """
    con = sqlite3.connect(HOME / "planner.sqlite3", timeout=10)
    tables = " FROM planner p JOIN outlook_workspace m ON p.id=m.id WHERE p.id=1"
    try:
        try:
            plan, box = con.execute(
                "SELECT json_extract(p.data,'$.term','$.zone'),"
                "json_extract(m.data,'$.connection','$.generation','$.paused','$.rules')"
                + tables
            ).fetchone()
        except sqlite3.OperationalError as exc:
            if "no such function: json_extract" not in str(exc):
                raise
            # System Python may still use a SQLite build without JSON1.
            plan, box = con.execute("SELECT p.data,m.data" + tables).fetchone()
            return json.loads(plan), json.loads(box)
    finally:
        con.close()
    return (
        dict(zip(("term", "zone"), json.loads(plan), strict=True)),
        dict(
            zip(
                ("connection", "generation", "paused", "rules"),
                json.loads(box),
                strict=True,
            )
        ),
    )


@contextmanager
def db():
    con = sqlite3.connect(HOME / "planner.sqlite3", timeout=10)
    try:
        con.execute(
            "CREATE TABLE IF NOT EXISTS planner(id INTEGER PRIMARY KEY, data TEXT NOT NULL)"
        )
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT data FROM planner WHERE id=1").fetchone()
        s = Snapshot(json.loads(row[0]) if row else fresh(), con)
        old = json.dumps(s)
        for item in s["alerts"] + s["pending"]:
            if (
                item.get("task") == "quercus-access"
                and item.get("course") == "Northweek"
            ):
                item["course"] = "Nortivation"
        s.setdefault("focus", {"active": None, "history": [], "version": 0})
        if (s["focus"]["active"] or {}).get("since") is not None:
            # BEGIN IMMEDIATE may complete just before the previous writer
            # publishes the new segment's process-local clock anchor.
            with _commit_order:
                floating.correct_clock(s, HOME)
        yield s
        # Also stop a running interval on completion, deletion, or remote removal.
        focus = s["focus"]
        a = focus["active"]
        if a and a["task"] and s["tasks"].get(a["task"], {}).get("done", True):
            stop_interval(s, finish=True)
        floating.expire_selection(s)
        if s.flush_mail() or old != json.dumps(s):
            s["revision"] += 1
            con.execute("INSERT OR REPLACE INTO planner VALUES(1,?)", (json.dumps(s),))
        # SQLite releases its writer lock at commit. Keep the corresponding
        # memory notifications in that order, without locking any GUI reader.
        with _commit_order:
            con.commit()
            s.floating = floating.committed(s, HOME)
    finally:
        con.close()


def notify(s, t, kind, now):
    key = f"{t['id']}:{kind}:{t['due']}"
    if key in s["sent"]:
        return
    s["sent"][key] = now
    a = dict(
        key=key,
        task=t["id"],
        title=t["title"],
        course=t["course"],
        due=t["due"],
        kind=kind,
        at=now,
        read=False,
    )
    s["alerts"].insert(0, a)
    del s["alerts"][150:]
    if t.get("privateStudy"):
        a["localOnly"] = True
    elif "gmail" in s["auth"] or "apple" in s["auth"]:
        s["pending"].append(a)


def school_notice(task):
    """Existing school alerts use Canvas facts, even with a private local override."""
    if task.get("source") == "Canvas" and task.get("mailPicked"):
        return dict(
            task,
            due=task.get("canvasDue", task["due"]),
            title=task.get("canvasTitle", task["title"]),
            privateStudy=False,
        )
    return task


def reconcile(s, rows, source, now):
    # Only replace after a full, successful traversal of all pages.
    first = s["baseline"] != source
    old = s["tasks"]
    s["canvasCourses"] = getattr(rows, "courses", [])
    here = datetime.fromtimestamp(now, ZoneInfo(s["zone"])).date()
    week = (here - timedelta(days=here.weekday())).isoformat()
    keep = {k: v for k, v in old.items() if v["source"] == "local"}
    changes = []
    for t in rows:
        prior = old.get(t["id"]) if not first else None
        t["checked"] = bool(prior and prior["checked"])
        t["done"] = t["checked"] or t["submitted"]
        if t["source"] == "Canvas" and not t["due"]:
            t["week"] = (prior or {}).get("week", week) if t["done"] else week
        if prior:
            for field in (
                "estimatedHours",
                "priority",
                "weight",
                "weekPicks",
                "mailPicked",
                "localTitle",
                "block",
            ):
                if field in prior:
                    t[field] = prior[field]
            if prior.get("mailPicked"):
                if "canvasDue" in prior:
                    t["canvasDue"], t["due"] = t["due"], prior["due"]
                    t["privateStudy"] = True
                if prior.get("localTitle"):
                    t.update(
                        canvasTitle=t["title"],
                        title=prior["localTitle"],
                        privateStudy=True,
                    )
        keep[t["id"]] = t
        if t["done"] or first:
            continue
        changes.append((t, prior))
    s.update(tasks=keep, lastSync=now, error="", baseline=source)
    from .mail_store import reconcile_picks

    reconcile_picks(s, old, first)
    for t, prior in changes:
        if not prior and not t.get("mailPicked"):
            notify(s, t, "New item", now)
        elif prior and school_notice(prior)["due"] != school_notice(t)["due"]:
            notify(s, school_notice(t), "Deadline changed", now)
    reminders(s, now)


def access_notice(s, stamp):
    auth = s["auth"].get("canvas", {})
    if not auth.get("developer"):
        return None
    expires = auth["expires"]
    left = expires - stamp
    if left <= 0:
        kind = "Quercus access expired"
    elif auth.get("rejected"):
        kind = "Quercus authorization rejected"
    elif left <= 86400:
        kind = "Quercus access expires within 24 hours"
    elif left <= 72 * 3600:
        kind = "Quercus access expires within 72 hours"
    else:
        return None
    return dict(
        id="quercus-access",
        course="Nortivation",
        title="Review your Quercus connection in Settings",
        due=expires,
    ), kind


def reminders(s, now=None):
    now = now or int(time.time())
    notice = access_notice(s, now)
    if notice:
        notify(s, *notice, now)
    for t in s["tasks"].values():
        if t["done"]:
            continue
        source = school_notice(t)
        if source["due"] and 0 < source["due"] - now <= 72 * 3600:
            notify(s, source, "Due within 72 hours", now)
        elif t["due"] and 0 < t["due"] - now <= 72 * 3600:
            notify(s, t, "Due within 72 hours", now)

    # Drop stale, completed and superseded mail before sending or retrying.
    visible = set()
    if s.get("courseMail") and any(a.get("courseNotice") for a in s["pending"]):
        from . import updates

        today = datetime.fromtimestamp(now, ZoneInfo(s["zone"])).date().isoformat()
        visible = {
            n["id"]
            for n in (updates.public(s) or {}).get("markers", [])
            if not n["review"] and any(ref["day"] >= today for ref in n["links"])
        }

    def active(a):
        if a.get("localOnly"):
            return False
        if a.get("report"):
            settings = s.get("coachSettings", {})
            return (
                settings.get("email")
                and settings.get(a["report"])
                and now - a["at"] < 21600
            )
        if a.get("courseNotice"):
            return a["courseNotice"] in visible and now - a["at"] < 86400
        if a["task"] == "quercus-access":
            return notice and a["due"] == notice[0]["due"] and a["kind"] == notice[1]
        t = school_notice(s["tasks"].get(a["task"], {}))
        return (
            t
            and not t.get("privateStudy")
            and not t["done"]
            and t["due"] == a["due"]
            and (not t["due"] or t["due"] > now)
            and now - a["at"] < 86400
        )

    s["pending"] = [a for a in s["pending"] if active(a)]


def digest(items, zone):
    lines = []
    for a in items:
        when = (
            datetime.fromtimestamp(a["due"], ZoneInfo(zone)).strftime(
                "%a %d %b, %H:%M %Z"
            )
            if a["due"]
            else "No due date"
        )
        if a.get("task") == "quercus-access":
            when = "Access expiry · " + when
        if a.get("courseNotice"):
            when = "Check the original on Canvas before changing your plans."
        if a.get("report"):
            lines.append(f"{a['kind']} · {a['course']}\n{a['title']}")
            continue
        lines.append(f"{a['kind']} · {a['course']}\n{a['title']}\n{when}")
    return "\n\n".join(lines)


def milliseconds():
    return time.time_ns() // 1_000_000


def stop_interval(s, *, finish):
    """A pause stores one interval. A resume keeps the same session ID."""
    focus = s["focus"]
    a = focus["active"]
    if a is None:
        return
    stamp = milliseconds()
    floating.changed(s, "finish" if finish else "pause", stamp)
    if a["since"] is not None:
        duration = max(0, stamp - a["since"])
        if duration:
            focus["history"].insert(
                0, dict(**a, id=secrets.token_hex(12), duration=duration)
            )
        a["since"] = None
    if finish:
        focus["active"] = None
    focus["version"] += 1
