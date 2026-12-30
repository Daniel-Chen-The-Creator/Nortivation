"""The planner owns the timer. Desktop and web only observe committed projections."""

import asyncio
import secrets
import threading
import time
from contextlib import suppress
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from . import planner, releases

DEFAULTS = dict(
    enabled=True,
    autoOpen=False,
    alwaysOnTop=True,
    rememberPosition=True,
    compact=False,
    showTask=True,
    showCourse=True,
)
WATCH_TIMEOUT = 20


def _wall():
    return time.time_ns() // 1_000_000


def _uptime():
    # Include suspend. macOS CLOCK_MONOTONIC includes sleep (mach_absolute_time
    # does not), Linux offers BOOTTIME, and Windows uses a system-wide counter.
    if hasattr(time, "clock_gettime_ns"):
        clock = getattr(time, "CLOCK_BOOTTIME", time.CLOCK_MONOTONIC)
        return time.clock_gettime_ns(clock) // 1_000_000
    return time.monotonic_ns() // 1_000_000


def uptime_ms():
    """The suspend-aware time base used by the desktop display."""
    return _uptime()


def _sample():
    # A suspend or a long scheduler delay between the two reads is not a
    # wall-clock adjustment. Take a fresh pair on wake.
    for _ in range(3):
        before = _uptime()
        stamp = _wall()
        after = _uptime()
        if after - before < 100:
            break
    return stamp, after


def _running(s, home):
    active = s["focus"]["active"]
    if active and active["since"] is not None:
        return home, active.get("session"), active["since"]


def correct_clock(s, home):
    """Rebase only the unrecorded live segment on a system clock jump.

    A process restart deliberately falls back to the persisted UTC timestamp.
    Never retain a process monotonic timestamp in the database.
    """
    key = _running(s, home)
    if not key:
        return
    stamp, uptime = _sample()
    anchor = _events.anchor
    if anchor and key == anchor[0]:
        jump = stamp - anchor[1] - (uptime - anchor[2])
        if abs(jump) < 2000:
            return
        since = min(stamp, key[2] + jump)
    else:
        since = min(stamp, key[2])
    if since != key[2]:
        s["focus"]["active"]["since"] = since
        s.setdefault("floating", {})["updatedAt"] = stamp


def _week(s):
    zone = ZoneInfo(s["zone"])
    return planner.monday(
        datetime.fromtimestamp(_wall() / 1000, zone).date()
    ).isoformat()


def _eligible(s, key, week):
    task = s["tasks"].get(key)
    return bool(
        task
        and not task["done"]
        and week in planner.task_weeks(task, ZoneInfo(s["zone"]))
    )


def _choose(s, key, week):
    meta = s.setdefault("floating", {})
    meta.pop("completed", None)
    if key:
        meta.update(selected=key, week=week, campusWeek=_week(s))
    else:
        for field in ("selected", "week", "campusWeek"):
            meta.pop(field, None)
    meta["updatedAt"] = _wall()


def select(s, task, week):
    if s["focus"]["active"]:
        raise HTTPException(
            409, "Finish the current timer before choosing another task."
        )
    week = planner.monday(week).isoformat()
    if task and not _eligible(s, task, week):
        raise HTTPException(409, "Pick an open task for this week.")
    meta = s.get("floating", {})
    if (
        task != meta.get("selected", "")
        or (task and (week != meta["week"] or _week(s) != meta["campusWeek"]))
        or meta.get("completed")
    ):
        _choose(s, task, week)


def expire_selection(s):
    meta = s.get("floating", {})
    task = meta.get("selected")
    if task and (
        meta["campusWeek"] != _week(s) or not _eligible(s, task, meta["week"])
    ):
        for field in ("selected", "week", "campusWeek"):
            meta.pop(field)
        meta["updatedAt"] = _wall()


def started(s, task, week, stamp):
    week = planner.monday(week).isoformat() if week else _week(s)
    _choose(s, task if task and _eligible(s, task, week) else "", week)
    changed(s, "start", stamp)


def changed(s, action, stamp):
    meta = s.setdefault("floating", {})
    meta["updatedAt"] = stamp
    if action == "finish":
        meta["completed"] = s["focus"]["active"].get("session")
    if action == "reset":
        meta.pop("completed", None)
    if action == "pause":
        meta["pausedAt"] = stamp
    elif action in ("start", "resume", "finish", "reset"):
        meta.pop("pausedAt", None)


def preferences(s):
    return {**DEFAULTS, **s.get("floating", {}).get("prefs", {})}


def allow_edit():
    # Recheck inside the same SQLite write transaction used by the installer.
    if releases.public()["status"] in ("downloading", "installing"):
        raise HTTPException(409, "An update is in progress. Wait for restart.")


def settings(changes):
    from .store import db

    if not changes or not all(
        k in DEFAULTS and type(v) is bool for k, v in changes.items()
    ):
        raise HTTPException(422, "Use a known floating timer setting and a boolean.")
    with db() as s:
        allow_edit()
        prefs = preferences(s)
        if any(prefs[k] != v for k, v in changes.items()):
            s.setdefault("floating", {}).update(
                prefs={**prefs, **changes}, updatedAt=_wall()
            )
    return True


def native_action(action, version, *, selected_id=None):
    from .app import FocusChange, apply_focus
    from .store import db

    if action not in ("start", "pause", "resume", "finish", "reset"):
        raise HTTPException(422, "Unknown timer action.")
    with db() as s:
        if not _events.native or not preferences(s)["enabled"]:
            raise HTTPException(409, "Floating timer is not enabled.")
        change = FocusChange(version=version)
        if action == "start":
            meta = s.get("floating", {})
            key = meta.get("selected", "")
            expire_selection(s)
            if key != meta.get("selected", "") or (
                selected_id is not None and selected_id != key
            ):
                raise HTTPException(409, "The selected task changed. Check it again.")
            change = FocusChange(version=version, task=key, week=meta.get("week"))
        apply_focus(s, action, change)
    return True


def _summary(s):
    """Stable fields only. Reading a clock must not publish another event."""
    focus = s["focus"]
    meta = s.get("floating", {})
    active = focus["active"] or {}
    key = active.get("task", meta.get("selected", ""))
    task = s["tasks"].get(key, {})
    start = active.get("since")
    if active:
        status = "running" if start is not None else "paused"
    else:
        status = "completed" if meta.get("completed") else "idle"
    course = task.get("course", "")
    return dict(
        prefs=preferences(s),
        selected=meta.get("selected", ""),
        version=focus["version"],
        sessionId=active.get("session") or meta.get("completed") or "",
        taskId=key,
        courseId=task.get("courseId", course),
        title=task.get("title") or active.get("title") or "General study",
        course=course,
        status=status,
        startedAt=start,
        pausedAt=meta.get("pausedAt") if status == "paused" else None,
        updatedAt=meta.get("updatedAt", start or 0),
    )


def public(snapshot, *, native=False, anchor=None):
    now, uptime = _sample() if native else (_wall(), None)
    elapsed = snapshot["accumulatedElapsedMs"]
    if snapshot["startedAt"] is not None:
        # A pending native notification can be delivered after a wall-clock
        # change but before the next database transaction corrects the start.
        stamp = anchor[1] + (uptime - anchor[2]) if native and anchor else now
        elapsed += max(0, stamp - snapshot["startedAt"])
    result = dict(
        snapshot, prefs=snapshot["prefs"].copy(), elapsedMs=elapsed, serverNow=now
    )
    if native:
        result["uptimeMs"] = uptime
    return result


class _Events:
    """One process, one SQLite writer at a time, many async readers and one Tk UI."""

    def __init__(self):
        self.lock = threading.Lock()
        self.generation = secrets.randbits(40)
        self.native = self.dirty = self.open = self.closing = False
        self.latest = self.identity = self.anchor = None
        self.listeners = set()

    def notify(self):
        self.generation += 1
        self.dirty = True
        if self.latest:
            self.latest = dict(
                self.latest, native=self.native, generation=self.generation
            )
        for loop, event in self.listeners:
            with suppress(RuntimeError):  # A client may have closed its event loop.
                loop.call_soon_threadsafe(event.set)
        self.listeners.clear()

    def publish(self, s, home):
        key = _running(s, home)
        anchor = self.anchor
        if not key:
            anchor = None
        elif not anchor or anchor[0] != key:
            anchor = (key, *_sample())
        info = _summary(s)
        identity = home, info
        # Only a changed focus/selection/preferences projection needs a history
        # scan. Repeated planner reads and unrelated task/mail writes are silent.
        changed = identity != self.identity
        if changed:
            session = info["sessionId"]
            elapsed = (
                sum(
                    row.get("duration", 0)
                    for row in s["focus"]["history"]
                    if row.get("session") == session
                )
                if session
                else 0
            )
        with self.lock:
            self.anchor = anchor
            if changed:
                self.identity = identity
                self.latest = dict(info, accumulatedElapsedMs=elapsed)
                self.notify()
            if getattr(s, "open_timer", False):
                self.open = self.dirty = True
            if not info["prefs"]["enabled"]:
                self.open = False
            return self.latest

    async def watch(self, after, request):
        event = asyncio.Event()
        token = (asyncio.get_running_loop(), event)
        with self.lock:
            if after != self.generation or self.closing:
                return self.generation
            if len(self.listeners) >= 128:
                raise HTTPException(429, "Too many open timer views.")
            self.listeners.add(token)

        async def disconnected():
            while (await request.receive())["type"] != "http.disconnect":
                pass
            event.set()

        client = asyncio.create_task(disconnected())
        try:
            with suppress(TimeoutError):
                await asyncio.wait_for(event.wait(), timeout=WATCH_TIMEOUT)
        finally:
            client.cancel()
            with self.lock:
                self.listeners.discard(token)
            with suppress(asyncio.CancelledError):
                await client
        return self.generation


_events = _Events()


def committed(s, home):
    return _events.publish(s, home)


async def watch(after, request):
    return {"generation": await _events.watch(after, request)}


def enable_native():
    with _events.lock:
        if not _events.native:
            _events.native = True
            _events.notify()


def request_open(s):
    if not _events.native or not preferences(s)["enabled"]:
        raise HTTPException(409, "The desktop floating timer is unavailable.")
    s.open_timer = True


def poll_native():
    # A busy publisher will leave the update queued for the next Tk frame.
    if not _events.lock.acquire(blocking=False):
        return None, False
    try:
        if not _events.dirty or not _events.latest:
            return None, False
        snapshot, show, anchor = _events.latest, _events.open, _events.anchor
        _events.open = _events.dirty = False
    finally:
        _events.lock.release()
    return public(snapshot, native=True, anchor=anchor), show


def shutdown():
    with _events.lock:
        _events.closing = True
        _events.notify()
