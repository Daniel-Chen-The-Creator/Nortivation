import os
import secrets
import sys
import threading
import time
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, available_timezones

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field, StrictBool
from starlette.concurrency import run_in_threadpool

from . import (
    briefs,
    calendar_assist,
    calendar_link,
    chatgpt,
    coach,
    floating,
    flow_assist,
    insights,
    mail_digest,
    mail_folder,
    mail_sync,
    outlook,
    planner,
    releases,
    updates,
)
from . import connections as conn
from .retry import retry_after
from .store import ROOT, db, milliseconds, reconcile, reminders, stop_interval
from .tasks import Effort, Task, WeekChoice, choose_in, save_in
from .timetable import Model, T, Term, export, parse_csv, parse_pdf

DEFAULT_LIMITS = dict(start="08:00", end="22:00", daily=[120] * 7)
sync_lock = threading.Lock()
mail_lock = threading.Lock()
wake = threading.Event()
flows = {}
Provider = Literal["gmail", "canvas"]
LEGACY_PAUSE = "Quercus sync paused. Check Settings. Saved tasks kept."
DEV_ISSUES = {
    "Paused": "Personal testing is off. Check your local startup settings. Saved tasks kept.",
    "Expired": "Quercus access has expired. Saved tasks kept.",
    "Rejected": "Quercus rejected the credential (HTTP 401). Replace it in Settings. Saved tasks kept.",
    "Session ended": "The temporary Quercus session ended. Saved tasks kept.",
    "Keychain unavailable": "Unlock your Mac Keychain and allow access, then choose Sync now. If the entry is missing, replace the credential. Saved tasks kept.",
    "Account mismatch": "The saved Quercus account has changed. Check the original connection on this Mac. Saved tasks kept.",
}


def now():
    return int(time.time())


def apply_course_sync(s, rows, source):
    s.pop("schoolFailure", None)
    previous = s.get("canvasCourses", [])
    reconcile(s, rows, source, now())
    if {c["id"]: c["code"] for c in previous} != {
        c["id"]: c["code"] for c in s.get("canvasCourses", [])
    }:
        updates.reset(s)


def school_failure(s, label, message, *, transient=False, after=0):
    failure = dict(label=label, transient=transient, retryAfter=after)
    if transient:
        count = min(5, s.get("schoolFailure", {}).get("count", 0) + 1)
        failure.update(count=count, nextTry=max(after, now() + conn.POLL * 2**count))
    s.update(error=message, schoolFailure=failure)


def is_current(s, source, generation, auth):
    return (
        conn.source_id(s) == source
        and s.get("schoolGeneration", 0) == generation
        and (not auth.get("developer") or s["auth"].get("canvas") == auth)
    )


def school_blocked(s, auth):
    if conn.school_paused(s):
        return True
    label = conn.dev_status(auth, now())
    if label in DEV_ISSUES:
        # Pausing and resuming never resets the school's retry deadline.
        school_failure(s, label, DEV_ISSUES[label], after=conn.school_retry_after(s))
        return True
    return False


def school_error(s, auth, exc):
    if isinstance(exc, calendar_link.Locked):
        school_failure(
            s,
            "Calendar locked",
            "Unlock your computer's secure storage, then choose Sync now. Saved tasks kept.",
        )
        return
    if isinstance(exc, conn.DevelopmentPaused):
        label = str(exc)
        school_failure(s, label, DEV_ISSUES.get(label, "Check Quercus in Settings."))
        return
    status, after = None, 0
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        after = retry_after(exc.response.headers.get("Retry-After"), now())
    if status == 401 and auth.get("developer"):
        s["auth"]["canvas"]["rejected"] = True
        conn._session.pop(auth["slot"], None)
        reminders(s)
        school_failure(s, "Rejected", DEV_ISSUES["Rejected"])
        return
    if not auth and status in (400, 401, 403, 404, 410):
        label, message = (
            "Authorization needed",
            "Check your calendar connection in Settings.",
        )
    elif status in (400, 401):
        label, message = (
            "Authorization needed",
            "Reconnect your school account or check the calendar link.",
        )
    elif status == 403:
        label, message = (
            "Access denied",
            "Check course permissions with your school, then retry.",
        )
    elif status == 429:
        label, message = (
            "Rate limited",
            "School request limit reached. Nortivation will retry automatically.",
        )
    elif status in (408, 425) or status and status >= 500:
        label, message = (
            "Temporarily unavailable",
            "The school service is unavailable. Nortivation will retry automatically.",
        )
    elif isinstance(exc, httpx.TransportError):
        label, message = (
            "Offline",
            "Check your network. Nortivation will retry automatically.",
        )
    else:
        label, message = (
            "Sync failed",
            "Check the school connection and retry in Settings.",
        )
    school_failure(
        s,
        label,
        (f"HTTP {status}. " if status else "") + message + " Saved tasks kept.",
        transient=bool(
            isinstance(exc, httpx.TransportError)
            or status in (408, 425, 429)
            or status
            and status >= 500
        ),
        after=after,
    )


def sync(force_updates=False, *, scheduled=False, resume_generation=None):
    if not sync_lock.acquire(False):
        return "busy"
    try:
        with db() as s:
            if resume_generation is not None:
                set_saved_sync(s, "resume", resume_generation)
            source = conn.source_id(s)
            if not source:
                return "unconfigured"
            zone = s["zone"]
            auth = s["auth"].get("canvas", {}).copy()
            generation = s.get("schoolGeneration", 0)
            feed = conn.saved_feed(s)
            if school_blocked(s, auth):
                return "blocked"
            failure = s.get("schoolFailure", {})
            # A missing opt-in can be corrected by restarting. Other permanent
            # failures need user action, not an endless background retry.
            if (
                scheduled
                and failure
                and not failure["transient"]
                and failure["label"] not in ("Paused", "Session ended")
            ):
                return "blocked"
            if conn.school_retry_after(s) or (
                scheduled and failure.get("nextTry", 0) > time.time()
            ):
                return "waiting"
        try:
            rows = conn.pull(source, zone, feed)
        except Exception as exc:
            with db() as s:
                if not is_current(s, source, generation, auth) or school_blocked(
                    s, auth
                ):
                    return "discarded"
                school_error(s, auth, exc)
            return "failed"
        with db() as s:
            if not is_current(s, source, generation, auth) or school_blocked(s, auth):
                return "discarded"
            apply_course_sync(s, rows, source)
            if updates.enabled(s):
                updates.request(force_updates)
        return "synced"
    finally:
        sync_lock.release()


def send_pending():
    with mail_lock:
        with db() as s:
            reminders(s)
            rows = s["pending"][:40]
            apple = s["auth"].get("apple")
            zone = s["zone"]
        if not rows:
            with db() as s:
                s["mailError"] = ""
            return
        try:
            conn.mail(rows, zone, apple)
        except Exception:
            with db() as s:
                s["mailError"] = (
                    "Check Mail and macOS Automation permission. Retrying email alerts."
                    if apple
                    else "Gmail delivery failed. Retrying. Check the Gmail API and reconnect if needed."
                )
        else:
            with db() as s:
                s["pending"] = [a for a in s["pending"] if a not in rows]
                s["mailError"] = ""


def worker(stop):
    next_sync = next_mail = 0
    while not stop.is_set():
        try:
            if now() >= next_sync:
                sync(scheduled=True)
                next_sync = now() + conn.POLL
            with db() as s:
                reminders(s)
            if now() >= next_mail:
                send_pending()
                with db() as s:
                    next_mail = now() + (120 if s["mailError"] else 10)
        except Exception:
            print(
                "Background check failed. Check local database permissions.", flush=True
            )
        if wake.wait(10):
            next_sync = 0
        wake.clear()


@asynccontextmanager
async def lifespan(app):
    with db() as s:
        auth = s["auth"].get("canvas", {})
        if auth.get("developer") and auth.get("host") != conn.CANVAS:
            school_blocked(s, auth)
        else:
            if auth.get("host", conn.CANVAS) != conn.CANVAS:
                s["auth"].pop("canvas", None)
            if s.get("calendarUrl") and not s["calendarUrl"].startswith(
                conn.CANVAS + "/"
            ):
                s.pop("calendarUrl")
            if s["baseline"] and conn.source_id(s) != s["baseline"]:
                clear_remote(s)
    stop = threading.Event()
    job = threading.Thread(target=worker, args=(stop,), daemon=True)
    scanner = threading.Thread(target=updates.worker, args=(stop,), daemon=True)
    companion = threading.Thread(target=coach.worker, args=(stop,), daemon=True)
    inbox = threading.Thread(target=mail_sync.worker, args=(stop,), daemon=True)
    folder = threading.Thread(target=mail_folder.worker, args=(stop,), daemon=True)
    folder.start()
    inbox.start()
    companion.start()
    scanner.start()
    job.start()
    yield
    stop.set()
    mail_folder.wake.set()
    mail_sync.shutdown()
    calendar_assist.shutdown()
    flow_assist.shutdown()
    wake.set()
    updates.request()
    job.join(timeout=2)
    scanner.join(timeout=2)
    companion.join(timeout=2)
    inbox.join(timeout=2)
    folder.join(timeout=2)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    if request.url.path.startswith("/api/outlook/"):
        return JSONResponse(
            {"detail": "Check the Outlook form and use a shorter text if needed."},
            status_code=422,
        )
    return await request_validation_exception_handler(request, error)


@app.middleware("http")
async def local_only(request: Request, call_next):
    h = request.headers
    if h.get("host") != "127.0.0.1:8765":
        return Response(status_code=403)
    if request.url.path.startswith("/api/"):
        if h.get("x-nortivation") != "1" or h.get("origin", conn.ORIGIN) != conn.ORIGIN:
            return Response(status_code=403)
    if request.method == "POST":
        if releases.public()["status"] in ("downloading", "installing"):
            return JSONResponse(
                {"detail": "An update is in progress. Wait for restart."},
                status_code=409,
            )
        length = h.get("content-length", "")
        if not length.isdigit() or int(length) > 6_000_000 or "transfer-encoding" in h:
            return Response(status_code=413)
    res = await call_next(request)
    if request.url.path == "/":
        res.headers["X-Nortivation-Launch"] = (
            "desktop" if getattr(sys, "frozen", False) else "source"
        )
    res.headers.update(
        {
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        }
    )
    return res


@app.get("/api/state")
def state():
    with db() as s:
        zone = ZoneInfo(s["zone"])
        public = {
            k: s[k]
            for k in (
                "term",
                "tasks",
                "zone",
                "alerts",
                "lastSync",
                "error",
                "mailError",
                "revision",
                "focus",
            )
        }
        developer = developer_state(s)
        if developer and developer["status"] == "Rechecking" and s["error"]:
            public["error"] = "Waiting for a fresh Quercus sync. Saved tasks kept."
        result = dict(
            **public,
            taskWeeks={k: planner.task_weeks(t, zone) for k, t in s["tasks"].items()},
            courses=course_options(s),
            weekPlans=s.get("weekPlans", {}),
            weekLimits=s.get("weekLimits", DEFAULT_LIMITS),
            termDates=s.get("termDates", []),
            gmail=s["auth"].get("gmail", {}).get("email"),
            appleMail=s["auth"].get("apple", {}).get("email"),
            canApple=conn.apple_available(),
            localGoogle=bool(
                s.get("googleClient") and not os.getenv("GOOGLE_CLIENT_ID")
            ),
            canvas="canvas" in s["auth"],
            developer=developer,
            schoolSync=None
            if developer and "canvas" in s["auth"]
            else standard_sync(s),
            schoolFailure=s.get("schoolFailure"),
            schoolRetryAfter=conn.school_retry_after(s),
            launch="desktop" if getattr(sys, "frozen", False) else "source",
            courseUpdates=updates.public(s),
            software=releases.public(),
            syncedCourses=len(s.get("canvasCourses", [])),
            feed=bool(conn.saved_feed(s)),
            customFeed=bool(s.get("calendarLink") or s.get("calendarUrl")),
            canvasHost=conn.CANVAS,
            canCanvas=conn.enabled("canvas"),
            canGmail=all(conn.config("gmail", s).values()),
            identity=s.get("identity"),
            poll=conn.POLL,
            codex=planner.available(),
            ai=chatgpt.status(s),
            coach=coach.snapshot(s),
            syncing=sync_lock.locked(),
        )
    return dict(result, revision=s["revision"], floating=floating.public(s.floating))


@app.post("/api/preview/{kind}")
async def preview(request: Request, kind: Literal["pdf", "csv"]):
    raw = await request.body()
    try:
        if kind == "pdf" and not raw.startswith(b"%PDF-"):
            raise ValueError()
        return await run_in_threadpool(parse_pdf if kind == "pdf" else parse_csv, raw)
    except Exception:
        raise HTTPException(
            422,
            "Could not read this file. Use a text-based ACORN weekly PDF or the CSV template. Import one term at a time.",
        ) from None


@app.get("/template.csv")
def template():
    return Response(
        (ROOT / "examples/timetable.csv").read_bytes(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=timetable.csv"},
    )


@app.post("/api/term")
def term(data: Term):
    with db() as s:
        # Keep only the previous dates for historical week numbers. The active
        # timetable remains the sole source of recurring classes.
        periods = s.setdefault("termDates", [])
        if s["term"]:
            periods.append({k: s["term"][k] for k in ("start", "end", "name")})
        s["term"] = data.model_dump(mode="json")
        if s.get("autoScope") and coach.scope(s) != s["autoScope"]:
            chatgpt.stop_auto(s)
        updates.reset(s)
        if updates.enabled(s):
            updates.request(True)
        periods[:] = [
            d
            for d in periods
            if d["end"] < s["term"]["start"] or d["start"] > s["term"]["end"]
        ]
        codes = {m.code.casefold() for m in data.meetings}
        codes.update(c["code"].casefold() for c in s.get("canvasCourses", []))
        s["hiddenCourses"] = [key for key in s.get("hiddenCourses", []) if key in codes]
    return True


@app.get("/api/export")
def ics():
    with db() as s:
        data = export(s)
    return Response(data, media_type="text/calendar")


class Zone(Model):
    zone: str


@app.post("/api/zone")
def change(data: Zone):
    if data.zone not in available_timezones():
        raise HTTPException(422, "Invalid time zone")
    with db() as s:
        if s["zone"] != data.zone:
            s["zone"] = data.zone
            updates.reset(s)
            if updates.enabled(s):
                updates.request(True)
    return True


class FocusChange(Model):
    version: int
    task: str = ""
    week: date | None = None
    record: str = ""
    duration: int = Field(default=0, ge=0, le=3600000000)


@app.post("/api/focus/{action}")
def focus_change(
    action: Literal["start", "pause", "resume", "reset", "finish", "edit", "delete"],
    change: FocusChange,
):
    with db() as s:
        apply_focus(s, action, change)
    return True


def apply_focus(s, action, change):
    """All controls, including native clicks, use this versioned transaction."""
    floating.allow_edit()
    clock = s["focus"]
    current = clock["active"]
    if change.version != clock["version"]:
        raise HTTPException(
            409, "Timer changed in another tab. Check the updated timer."
        )
    if action == "start":
        if current:
            raise HTTPException(409, "Finish the current session first.")
        task = s["tasks"].get(change.task)
        if change.task and (not task or task["done"]):
            raise HTTPException(409, "Pick an open task.")
        if (
            task
            and change.week
            and planner.monday(change.week).isoformat()
            not in planner.task_weeks(task, ZoneInfo(s["zone"]))
        ):
            raise HTTPException(409, "This task has left the week. Pick another task.")
        stamp = milliseconds()
        clock["active"] = dict(
            session=secrets.token_hex(12),
            task=change.task,
            title=task["title"] if task else "General study",
            since=stamp,
        )
        if task and task.get("course"):
            clock["active"]["course"] = task["course"]
        if task and task.get("privateStudy"):
            clock["active"]["privateStudy"] = True
        floating.started(s, change.task, change.week, stamp)
    elif action == "reset":
        # A pause has already saved its interval. Discard only the live segment.
        if not current and not s.get("floating", {}).get("completed"):
            raise HTTPException(409, "No session to reset.")
        clock["active"] = None
        floating.changed(s, action, milliseconds())
    elif action in ("pause", "resume", "finish"):
        if not current:
            raise HTTPException(409, "No active session.")
        if action == "resume":
            if current["since"] is not None:
                raise HTTPException(409, "Already running.")
            current["since"] = milliseconds()
            floating.changed(s, action, current["since"])
        else:
            if action == "pause" and current["since"] is None:
                raise HTTPException(409, "Already paused.")
            stop_interval(s, finish=action == "finish")
            return
    else:
        item = next((i for i in clock["history"] if i.get("id") == change.record), None)
        if not item:
            raise HTTPException(404, "Study interval not found.")
        if action == "delete":
            clock["history"].remove(item)
        else:
            if change.duration == 0:
                raise HTTPException(422, "Use a positive duration.")
            item["duration"] = change.duration
        floating.changed(s, action, milliseconds())
    clock["version"] += 1


class FloatingPick(Model):
    task: str = Field(max_length=512)
    week: str = Field(pattern=r"^\d{4}-\d\d-\d\d$")


@app.post("/api/floating/settings")
def floating_settings(data: dict[str, StrictBool]):
    return floating.settings(data)


@app.post("/api/floating/{action}")
def floating_pick(action: Literal["open", "select"], data: FloatingPick):
    try:
        week = date.fromisoformat(data.week)
    except ValueError:
        raise HTTPException(422, "Invalid week.") from None
    with db() as s:
        floating.allow_edit()
        if action == "open":
            floating.request_open(s)
        if action == "select" or not s["focus"]["active"]:
            floating.select(s, data.task, week)
    return True


@app.get("/api/floating/watch")
async def floating_watch(request: Request, after: int):
    return await floating.watch(after, request)


def course_options(s):
    """Keep manual categories between terms. Hidden courses only affect the picker."""
    meetings = (s.get("term") or {}).get("meetings", [])
    hidden = set(s.get("hiddenCourses", []))
    choices = {}
    for meeting in [*meetings, *s.get("canvasCourses", [])]:
        name = meeting["code"]
        key = name.casefold()
        if key not in hidden:
            choices.setdefault(key, {"name": name, "imported": True})
    for name in s.get("customCourses", []):
        choices.setdefault(name.casefold(), {"name": name, "imported": False})
    return list(choices.values())


class CourseChange(Model):
    name: str = Field(min_length=1, max_length=60)
    previous: str | None = Field(default=None, min_length=1, max_length=60)


@app.post("/api/courses/{action}")
def change_course(action: Literal["add", "rename", "remove"], data: CourseChange):
    name = data.name
    key = name.casefold()
    if not name.isprintable():
        raise HTTPException(422, "Use a single line for the course name.")
    with db() as s:
        visible = {c["name"].casefold(): c for c in course_options(s)}
        custom = s.setdefault("customCourses", [])
        hidden = set(s.get("hiddenCourses", []))
        if action == "remove":
            if key not in visible:
                raise HTTPException(404, "This course was already removed.")
            if visible[key]["imported"]:
                hidden.add(key)
            custom[:] = [n for n in custom if n.casefold() != key]
        else:
            previous = data.previous if action == "rename" else None
            if action == "rename" and (
                previous not in custom
                or visible.get(previous.casefold(), {}).get("imported")
            ):
                raise HTTPException(409, "Only custom courses can be renamed here.")
            if key in visible and (not previous or key != previous.casefold()):
                raise HTTPException(409, "That course is already on your list.")
            imported = next(
                (
                    m["code"]
                    for m in [
                        *(s.get("term") or {}).get("meetings", []),
                        *s.get("canvasCourses", []),
                    ]
                    if m["code"].casefold() == key
                ),
                None,
            )
            if previous:
                if imported:
                    custom.remove(previous)
                else:
                    custom[custom.index(previous)] = name
                for task in s["tasks"].values():
                    if task["source"] == "local" and task["course"] == previous:
                        task["course"] = imported or name
                for alert in s["alerts"] + s["pending"]:
                    if (
                        alert["course"] == previous
                        and s["tasks"].get(alert["task"], {}).get("source") == "local"
                    ):
                        alert["course"] = imported or name
            elif not imported:
                custom.append(name)
            hidden.discard(key)
        s["hiddenCourses"] = sorted(hidden)
        return next(
            (c["name"] for c in course_options(s) if c["name"].casefold() == key), None
        )


@app.post("/api/effort/{id}")
def local_effort(id: str, data: Effort):
    with db() as s:
        t = s["tasks"].get(id)
        if not t or t["source"] == "local":
            raise HTTPException(404, "Synced task not found")
        t.update(data.model_dump())
    return True


def save(data, id=None):
    with db() as s:
        save_in(s, data, id)
        reminders(s)
    return True


@app.post("/api/tasks")
def create(data: Task):
    return save(data)


@app.post("/api/week-choice")
def set_week_choice(data: WeekChoice):
    with db() as s:
        choose_in(s, data, at=now())
    return True


@app.post("/api/tasks/{id}")
def edit(data: Task, id: str):
    return save(data, id)


@app.post("/api/tasks/{id}/{action}")
def update(id: str, action: Literal["done", "open", "delete"]):
    with db() as s:
        t = s["tasks"].get(id)
        if not t:
            raise HTTPException(404, "Task missing")
        if action == "delete":
            if t["source"] != "local":
                raise HTTPException(403, "Read-only")
            del s["tasks"][id]
            if t.get("privateStudy"):
                from .mail_store import relink

                relink(s, id, "")
        else:
            t["checked"] = action == "done"
            t["done"] = t["checked"] or t["submitted"]
        reminders(s)
    return True


class ReadNotices(Model):
    brief: str = Field(default="", max_length=24)


@app.post("/api/read")
def read(data: ReadNotices | None = None):
    with db() as s:
        for a in s["alerts"]:
            a["read"] = True
        if data and data.brief:
            mail_digest.mark_read(s.outlook, data.brief)
    return True


def developer_state(s):
    auth = s["auth"].get("canvas", {})
    status = conn.dev_status(auth, now())
    if status is None and (not conn.DEV or auth or conn.school_paused(s)):
        return None
    if status == "Connected":
        if s["error"] == DEV_ISSUES["Keychain unavailable"]:
            status = "Keychain unavailable"
        elif s["error"] == DEV_ISSUES["Account mismatch"]:
            status = "Account mismatch"
        elif (
            s["error"] == LEGACY_PAUSE
            or s["error"] in DEV_ISSUES.values()
            or (
                auth.get("remember")
                and auth["slot"] not in conn._session
                and not s.get("schoolFailure")
            )
        ):
            status = "Rechecking"
    action = conn.mac_sync_action(auth, now())
    return dict(
        enabled=conn.DEV and conn.CANVAS == conn.QUERCUS,
        macSync=dict(action=action, generation=s.get("schoolGeneration", 0))
        if action
        else None,
        restored=bool(
            status in ("Connected", "Rechecking", "Keychain unavailable")
            and not conn.DEV
            and conn.RESTORE_SAVED
            and auth.get("remember")
        ),
        keychain=conn.DEV and conn.mac_vault() is not None,
        status=status,
        expires=auth.get("expires") if status else None,
        remember=bool(auth.get("remember")),
    )


def standard_sync(s):
    """No identifying data or private URLs are needed to render Settings."""
    kind = (
        "oauth"
        if "canvas" in s["auth"]
        else "calendar"
        if conn.saved_feed(s)
        else "none"
    )
    action = (
        "connect" if kind == "none" else "resume" if conn.school_paused(s) else "pause"
    )
    generation = s.get("schoolGeneration", 0)
    setup = calendar_assist.current() if kind != "oauth" else None
    return dict(
        kind=kind,
        action=action,
        generation=generation,
        assist=kind != "oauth" and calendar_assist.available(),
        setup=setup if setup and setup["generation"] == generation else None,
    )


def set_saved_sync(s, action, generation):
    """Pause or resume only the connection the person saw in Settings."""
    auth = s["auth"].get("canvas", {})
    if (
        action not in ("resume", "pause")
        or generation != s.get("schoolGeneration", 0)
        or (s["baseline"] and conn.source_id(s) != s["baseline"])
    ):
        raise HTTPException(409, "Connection changed. Check Quercus in Settings.")
    if not auth.get("developer"):
        if standard_sync(s)["action"] != action or (
            auth and (auth.get("host") != conn.CANVAS or not auth.get("refresh"))
        ):
            raise HTTPException(409, "Check your saved school connection.")
        s["schoolGeneration"] = generation + 1
        if action == "pause":
            s["schoolPause"] = conn.source_id(s)
            calendar_link.lock(s.get("calendarLink"))
        else:
            s.pop("schoolPause", None)
        return
    if conn.mac_sync_action(auth, now()) != action:
        raise HTTPException(409, "Connection changed. Check Quercus in Settings.")
    s["schoolGeneration"] = generation + 1
    conn._session.pop(auth["slot"], None)
    if action == "resume":
        auth["resumeOnMac"] = conn.resume_binding(auth)
    else:
        auth.pop("resumeOnMac", None)
        school_blocked(s, auth)


def change_saved_sync(action, generation):
    if action == "resume":
        return {"status": sync(force_updates=True, resume_generation=generation)}
    # Invalidate an in-flight unlock or download even while sync_lock is held.
    with db() as s:
        set_saved_sync(s, action, generation)
    return {"status": "paused"}


@app.post("/api/quercus/saved-sync")
async def saved_sync(request: Request):
    if (
        request.headers.get("origin") != conn.ORIGIN
        or request.headers.get("content-type", "").split(";")[0] != "application/json"
    ):
        raise HTTPException(403, "Use Settings in the local planner.")
    # Limit input to a click on the current connection. Never accept an
    # account, path, flag, token or shell command from the page.
    try:
        if int(request.headers["content-length"]) > 256:
            raise ValueError()
        data = await request.json()
        if (
            not isinstance(data, dict)
            or set(data) != {"action", "generation", "confirm"}
            or data["action"] not in ("resume", "pause")
            or type(data["generation"]) is not int
            or data["confirm"] is not True
        ):
            raise ValueError()
    except ValueError:
        raise HTTPException(422, "Choose an action in Quercus settings.") from None
    return await run_in_threadpool(
        change_saved_sync, data["action"], data["generation"]
    )


def dev_input(obj, zone):
    # Parse this body privately. Pydantic error responses can include rejected input.
    if not isinstance(obj, dict) or set(obj) - {"token", "expires", "remember"}:
        raise ValueError()
    value = obj["token"].strip()
    if (
        not value.isascii()
        or not value.isprintable()
        or " " in value
        or not 10 <= len(value) <= 2048
    ):
        raise ValueError()
    dt = datetime.fromisoformat(obj["expires"])
    if dt.tzinfo or dt.second or dt.microsecond:
        raise ValueError()
    local = dt.replace(tzinfo=zone)
    expires = int(local.timestamp())
    if (
        datetime.fromtimestamp(expires, zone) != local
        or not 0 < expires - now() <= 30 * 86400
    ):
        raise ValueError()
    return value, expires, obj.get("remember") is True


def dev_connect(value, expires, remember):
    if not conn.DEV or conn.CANVAS != conn.QUERCUS:
        raise HTTPException(404, "Unavailable")
    if not sync_lock.acquire(False):
        raise HTTPException(409, "Sync in progress. Try again when it finishes.")
    try:
        with db() as s:
            old = s["auth"].get("canvas", {}).copy()
            if old and conn.school_retry_after(s):
                raise HTTPException(429, "Wait for the school retry time in Settings.")
        if old and not old.get("developer"):
            raise HTTPException(409, "Disconnect Canvas OAuth before testing.")
        try:
            user, rows = conn.verify_developer(value)
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            message = {
                401: "Quercus rejected this credential. Check its expiry.",
                403: "Your account cannot read a requested Quercus resource.",
                429: "Quercus is busy. Wait a few minutes and try again.",
            }.get(status, "Quercus could not complete the check. Try again later.")
            raise HTTPException(400, message) from None
        except Exception:
            raise HTTPException(
                400, "Could not verify Quercus. Prior data kept. Check your connection."
            ) from None
        if old and old["user"] != user:
            raise HTTPException(
                409, "This is another account. Disconnect the previous account first."
            )
        if expires <= now():
            raise HTTPException(422, "The selected expiry has passed.")
        auth = dict(
            developer=True,
            user=user,
            host=conn.QUERCUS,
            expires=expires,
            remember=remember,
            slot=secrets.token_hex(16),
        )
        with mail_lock:
            try:
                with db() as s:
                    if s["auth"].get("canvas", {}) != old:
                        raise HTTPException(409, "Connection changed. Please retry.")
                    if not old:
                        clear_remote(s)
                    s["schoolGeneration"] = s.get("schoolGeneration", 0) + 1
                    s["auth"]["canvas"] = auth
                    s["alerts"] = [
                        a for a in s["alerts"] if a["task"] != "quercus-access"
                    ]
                    s["sent"] = {
                        k: v
                        for k, v in s["sent"].items()
                        if not k.startswith("quercus-access:")
                    }
                    apply_course_sync(s, rows, conn.source_id(s))
                    conn.hold_dev(auth, value)
                    conn.forget_dev(old)
            except HTTPException:
                raise
            except Exception:
                try:
                    conn.forget_dev(auth)
                except Exception:
                    pass
                raise HTTPException(
                    409,
                    "Could not save the connection. Check local storage or unlock Keychain.",
                ) from None
        updates.request(True)
        return dict(courses=len(rows.courses), assignments=len(rows))
    finally:
        sync_lock.release()


@app.post("/api/dev/quercus")
async def development_connection(request: Request):
    if not conn.DEV or conn.CANVAS != conn.QUERCUS:
        raise HTTPException(404, "Unavailable")
    if (
        request.headers.get("origin") != conn.ORIGIN
        or request.headers.get("content-type", "").split(";")[0] != "application/json"
    ):
        raise HTTPException(403, "Open this form in the local planner.")
    try:
        if int(request.headers["content-length"]) > 8192:
            raise ValueError()
        with db() as s:
            zone = ZoneInfo(s["zone"])
        fields = dev_input(await request.json(), zone)
    except Exception:
        raise HTTPException(
            422,
            "Check the credential and select its actual expiry within the next 30 days.",
        ) from None
    return await run_in_threadpool(dev_connect, *fields)


def calendar_ready(s, generation):
    if (
        "canvas" in s["auth"]
        or generation != s.get("schoolGeneration", 0)
        or releases.public()["status"] in ("downloading", "installing")
    ):
        return "discarded"
    if conn.school_retry_after(s):
        return "waiting"
    return None


def save_calendar(url, generation, cancelled=lambda: False):
    """Read a complete calendar before making any changes to a saved connection."""
    if not sync_lock.acquire(False):
        return "busy"
    ref = None
    committed = False
    try:
        url = conn.checked_feed(url)
        source = calendar_link.source(url)
        with db() as s:
            problem = calendar_ready(s, generation)
            if problem or cancelled():
                return problem or "discarded"
            if conn.source_id(s) and conn.source_id(s) != source:
                return "changed"
            zone = s["zone"]
            existing = s.get("calendarLink")
        try:
            rows = conn.pull(source, zone, url)
        except httpx.HTTPStatusError as exc:
            after = retry_after(exc.response.headers.get("Retry-After"), now())
            if exc.response.status_code == 429:
                after = after if after > now() else now() + 300
            if after > now():
                with db() as s:
                    if not calendar_ready(s, generation):
                        s["calendarRetry"] = after
                return "waiting"
            return "failed"
        if cancelled():
            return "discarded"
        if not existing:
            ref = calendar_link.protect(url)
        with db() as s:
            problem = calendar_ready(s, generation)
            if (
                problem
                or cancelled()
                or s["zone"] != zone
                or s.get("calendarLink") != existing
            ):
                return problem or "discarded"
            if existing:
                # Serialize repair with removal. A late response must not recreate
                # a Keychain item that the user deleted in another window.
                ref = existing.copy()
                calendar_link.restore(ref, url)
                if cancelled():
                    return "discarded"
            if ref:
                s["calendarLink"] = ref
                s.pop("calendarUrl", None)
            else:
                s["calendarUrl"] = url
            s.pop("schoolPause", None)
            s.pop("calendarRetry", None)
            s["schoolGeneration"] = generation + 1
            apply_course_sync(s, rows, source)
        committed = True
        return "synced"
    except calendar_link.Locked:
        return "locked"
    except Exception:
        # A parser error or HTTP exception may include the private link or an event.
        return "failed"
    finally:
        try:
            if ref and not committed:
                if existing:
                    calendar_link.lock(ref)
                else:
                    calendar_link.forget(ref)
        except calendar_link.Locked:
            pass
        finally:
            sync_lock.release()


def save_portal_calendar(url, generation, cancelled):
    try:
        return save_calendar(calendar_link.portal_url(url), generation, cancelled)
    except ValueError:
        return "failed"


async def calendar_input(request):
    h = request.headers
    if (
        h.get("origin") != conn.ORIGIN
        or h.get("content-type", "").split(";")[0] != "application/json"
    ):
        raise HTTPException(403, "Use local Quercus settings.")
    try:
        if int(h["content-length"]) > 8192:
            raise ValueError()
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError()
        if request.url.path == "/api/feed":
            if set(body) != {"url", "generation", "confirm"} or not isinstance(
                body["url"], str
            ):
                raise ValueError()
            if body["url"]:
                body["url"] = conn.checked_feed(body["url"])
        elif body.get("action") == "close":
            if set(body) != {"action", "id"} or not isinstance(body["id"], str):
                raise ValueError()
            return body
        elif (
            set(body) != {"action", "generation", "confirm"}
            or body.get("action") != "start"
        ):
            raise ValueError()
        if body["confirm"] is not True or type(body["generation"]) is not int:
            raise ValueError()
        return body
    except (ValueError, RecursionError):
        raise HTTPException(
            422, "Use the private calendar link from your school's Calendar Feed."
        ) from None


@app.post("/api/quercus/calendar-setup")
async def calendar_setup(request: Request):
    body = await calendar_input(request)
    if body["action"] == "close":
        await run_in_threadpool(calendar_assist.close, body["id"])
        return {"status": "cancelled"}
    generation = body["generation"]
    with db() as s:
        if not calendar_assist.available() or calendar_ready(s, generation):
            raise HTTPException(
                409, "Check your school connection and retry when available."
            )
    try:
        return calendar_assist.start(generation, save_portal_calendar)
    except calendar_assist.Busy:
        raise HTTPException(409, "A sign-in window is already open.") from None


def remove_calendar(generation):
    with db() as s:
        if (
            "canvas" in s["auth"]
            or generation != s.get("schoolGeneration", 0)
            or not (s.get("calendarUrl") or s.get("calendarLink"))
        ):
            raise HTTPException(409, "Your school connection has changed.")
        try:
            calendar_link.forget(s.get("calendarLink"))
        except calendar_link.Locked:
            raise HTTPException(409, "Unlock secure storage and try again.") from None
        s.pop("calendarLink", None)
        s.pop("calendarUrl", None)
        clear_remote(s)
    wake.set()
    return {"status": "removed"}


@app.post("/api/feed")
async def feed(request: Request):
    body = await calendar_input(request)
    if not body["url"]:
        return await run_in_threadpool(remove_calendar, body["generation"])
    status = await run_in_threadpool(save_calendar, body["url"], body["generation"])
    if status != "synced":
        raise HTTPException(
            409,
            {
                "busy": "A sync is in progress. Try again shortly.",
                "waiting": "Your school asked us to wait. Please retry later.",
                "locked": "Unlock your computer's secure storage and try again.",
                "discarded": "The connection changed. Review Settings and try again.",
                "changed": "This calendar is different. Use the original school account. Your saved tasks are unchanged.",
            }.get(
                status,
                "Could not read that calendar. Check the private link and your network. Saved tasks kept.",
            ),
        )
    return {"status": status}


@app.post("/api/sync")
def manual_sync():
    return {"status": sync(force_updates=True)}


class SoftwareAction(Model):
    action: Literal["check", "install"]
    tag: str = Field(default="", max_length=24)
    confirm: bool = False


@app.get("/api/software")
def software_status():
    return releases.public()


@app.post("/api/software")
def software(data: SoftwareAction, request: Request):
    if request.headers.get("origin") != conn.ORIGIN or (
        data.action == "install" and not data.confirm
    ):
        raise HTTPException(403, "Confirm this release in the local planner.")
    with db() as s:
        if data.action == "install" and (
            planner.busy.locked()
            or (s["focus"]["active"] or {}).get("since") is not None
        ):
            raise HTTPException(
                409, "Pause your timer and finish AI requests before updating."
            )
        if not releases.start(data.action, data.tag):
            raise HTTPException(
                409, "Check for updates in the installed desktop app first."
            )
    return releases.public()


class UpdateAction(Model):
    action: Literal["on", "off", "hide", "restore", "mail-on", "mail-off"]
    marker: str = Field(default="", max_length=24)


@app.post("/api/course-updates")
def update_preferences(data: UpdateAction):
    with db() as s:
        info = updates.public(s)
        if not info or not info["allowed"]:
            raise HTTPException(409, "Course updates require Canvas access.")
        if data.action == "mail-on":
            if not info["on"] or not ("gmail" in s["auth"] or "apple" in s["auth"]):
                raise HTTPException(
                    409, "Enable course updates and connect your email first."
                )
            s["courseMail"] = True
        elif data.action == "mail-off":
            updates.disable_mail(s)
        elif data.action == "hide":
            if data.marker not in {m["id"] for m in info["markers"]}:
                raise HTTPException(409, "This notice changed. Reopen the calendar.")
            s["hiddenNotices"] = [*s.get("hiddenNotices", []), data.marker][-1000:]
        elif data.action == "restore":
            s.pop("hiddenNotices", None)
        else:
            updates.reset(s)
            updates.disable_mail(s)
            s["showUpdates"] = data.action == "on"
            if not s["showUpdates"]:
                chatgpt.stop_auto(s)
            if s["showUpdates"]:
                updates.request(True)
    return True


def available_addresses():
    if not conn.apple_available():
        raise HTTPException(404, "Apple Mail requires a Mac.")
    try:
        return conn.mail_accounts()
    except Exception:
        raise HTTPException(
            409,
            "Open Mail and allow access under System Settings → Privacy & Security → Automation, then try again.",
        ) from None


@app.post("/api/mail/accounts")
def mail_accounts():
    return available_addresses()


class MailAccount(Model):
    address: str = Field(min_length=3, max_length=254)


@app.post("/api/mail/apple")
def enable_apple(data: MailAccount):
    with mail_lock:
        if data.address not in available_addresses():
            raise HTTPException(409, "Choose an active Mail account on this Mac.")
        with db() as s:
            if "gmail" in s["auth"] or "apple" in s["auth"]:
                raise HTTPException(409, "Disconnect your current email first.")
            s["auth"]["apple"] = {"email": data.address}
            s.update(pending=[], mailError="", courseMail=False)
            s.setdefault("coachSettings", {})["email"] = False
    return True


@app.post("/api/mail/test")
def test_mail():
    with mail_lock:
        with db() as s:
            apple = s["auth"].get("apple")
            if not apple and "gmail" not in s["auth"]:
                raise HTTPException(409, "Connect your email first.")
            zone = s["zone"]
        try:
            conn.mail([], zone, apple)
        except Exception:
            raise HTTPException(
                409,
                "Check Mail and macOS Automation permission."
                if apple
                else "Check that Gmail API is enabled, then reconnect Gmail.",
            ) from None
    return True


class GoogleClient(Model):
    desktop: bool = False
    client_id: str = Field(
        pattern=r"^[a-zA-Z0-9_-]+\.apps\.googleusercontent\.com$", max_length=512
    )
    client_secret: str = Field(min_length=1, max_length=512)


@app.post("/api/google-client")
async def set_google(request: Request):
    # Never reflect malformed secrets in a FastAPI validation response.
    try:
        data = GoogleClient.model_validate(await request.json())
    except (ValueError, TypeError):
        raise HTTPException(
            422, "Choose the original Google desktop or web client JSON."
        ) from None
    with db() as s:
        if os.getenv("GOOGLE_CLIENT_ID") or "googleClient" in s or "gmail" in s["auth"]:
            raise HTTPException(409, "A Google client is already configured.")
        s["googleDesktop"] = data.desktop
        s["googleClient"] = data.model_dump(exclude={"desktop"})
    return True


@app.post("/api/google-client/remove")
def remove_google():
    with login_lock, mail_lock, db() as s:
        if "gmail" in s["auth"] or os.getenv("GOOGLE_CLIENT_ID"):
            raise HTTPException(
                409, "Disconnect Gmail first or check your local configuration."
            )
        s.pop("googleClient", None)
        s.pop("googleDesktop", None)
        attempts.pop("google", None)
        flows.pop("gmail", None)
    return True


login_lock = threading.Lock()
attempts = {}


@app.post("/api/login/{provider}")
def login(provider: Literal["chatgpt", "google"], request: Request, plan: bool = False):
    if plan and (provider != "chatgpt" or request.headers.get("origin") != conn.ORIGIN):
        raise HTTPException(403, "Authorize in Nortivation.")
    key = secrets.token_urlsafe(32)
    with login_lock, db() as s:
        if provider == "google" and not all(conn.config("gmail", s).values()):
            raise HTTPException(400, "Set up Google sign-in first.")
        url, attempt = conn.begin_login(provider, key, s, plan=plan)
        attempts[provider] = (key, now() + 600, attempt)
    res = JSONResponse({"url": url})
    res.set_cookie(
        "nortivation_signin", key, httponly=True, samesite="lax", max_age=600
    )
    return res


@app.get("/auth/callback")
@app.get("/callback/google")
def identity_callback(
    request: Request,
    state: str = "",
    code: str = "",
    client_id: str = "",
    error: str = "",
):
    provider = "chatgpt" if request.url.path == "/auth/callback" else "google"
    with login_lock:
        saved = attempts.get(provider)
        if (
            not saved
            or saved[0] != state
            or request.cookies.get("nortivation_signin") != state
        ):
            return RedirectResponse("/#failed")
        attempts.pop(provider)
        ok = False
        if code and not error and saved[1] >= now():
            try:
                conn.finish_login(provider, saved[2], code, client_id)
                ok = True
            except Exception:
                pass
    res = RedirectResponse("/#connected" if ok else "/#failed")
    res.delete_cookie("nortivation_signin")
    return res


@app.post("/api/signout")
def signout():
    with login_lock, chatgpt.guard, db() as s:
        attempts.clear()
        s.pop("identity", None)
        old = chatgpt.detach(s)
    return {"revoked": chatgpt.retire(old)}


@app.get("/")
def desktop_return(request: Request, state: str = "", code: str = "", error: str = ""):
    # Desktop clients redirect to the loopback root. Check state AND the
    # corresponding browser cookie in the usual callback for each flow.
    if state and (code or error):
        if state == request.cookies.get("nortivation_gmail"):
            return callback(request, "gmail", state, code, error)
        if state == request.cookies.get("nortivation_signin"):
            return identity_callback(request, state, code, error=error)
        return RedirectResponse("/#failed")
    return FileResponse(Path(__file__).parent / "web" / "index.html")


@app.post("/api/connect/{provider}")
def connect(provider: Provider):
    with mail_lock:
        with db() as s:
            generation = s.get("schoolGeneration", 0)
            if provider == "canvas" and (
                s["auth"].get("canvas", {}).get("developer")
                or conn.school_paused(s)
                or conn.school_retry_after(s)
            ):
                raise HTTPException(
                    409, "Check the current connection before signing in."
                )
            if provider == "gmail" and "apple" in s["auth"]:
                raise HTTPException(409, "Disconnect Apple Mail first.")
        if not conn.enabled(provider):
            raise HTTPException(400, "Connect your account in Settings first.")
        key = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48) if provider == "gmail" else None
        redirect = (
            conn.google_redirect("gmail")
            if provider == "gmail"
            else conn.ORIGIN + "/callback/canvas"
        )
        flows[provider] = (key, now() + 600, verifier, redirect, generation)
        res = JSONResponse({"url": conn.authorize(provider, key, verifier, redirect)})
        res.set_cookie(
            "nortivation_" + provider, key, httponly=True, max_age=600, samesite="lax"
        )
        return res


@app.get("/callback/{provider}")
def callback(
    request: Request,
    provider: Provider,
    state: str = "",
    code: str = "",
    error: str = "",
):
    with mail_lock:
        saved = flows.get(provider)
        if (
            not saved
            or saved[0] != state
            or request.cookies.get("nortivation_" + provider) != state
        ):
            return RedirectResponse("/#failed")
        flows.pop(provider)
        target = "/#failed"
        if code and not error and saved[1] >= now():
            try:
                fields = dict(
                    grant_type="authorization_code", code=code, redirect_uri=saved[3]
                )
                if provider == "gmail":
                    fields["code_verifier"] = saved[2]
                auth = conn.exchange(provider, **fields)
                if provider == "canvas":
                    with db() as s:
                        previous = s["auth"].get("canvas")
                        if (
                            (previous and previous.get("user") != auth.get("user"))
                            or s.get("schoolGeneration", 0) != saved[4]
                            or conn.school_retry_after(s)
                        ):
                            raise ValueError("School connection changed")
                    # Never discard an existing calendar before a complete API read.
                    with httpx.Client(
                        timeout=15, trust_env=False, follow_redirects=False
                    ) as client:
                        rows = conn.CourseRows(client, auth["access"])
                with db() as s:
                    if provider == "gmail":
                        if "apple" in s["auth"]:
                            raise ValueError("Active email changed")
                        s.update(pending=[], mailError="", courseMail=False)
                        s.setdefault("coachSettings", {})["email"] = False
                    elif (
                        s["auth"].get("canvas", {}).get("developer")
                        or s.get("schoolGeneration", 0) != saved[4]
                        or conn.school_paused(s)
                    ):
                        raise ValueError("Active Canvas connection changed")
                    elif "canvas" in s["auth"] and s["auth"]["canvas"].get(
                        "user"
                    ) != auth.get("user"):
                        raise ValueError("Use the original school account")
                    elif "canvas" not in s["auth"]:
                        clear_remote(s)
                    if provider == "canvas":
                        s["schoolGeneration"] = s.get("schoolGeneration", 0) + 1
                        s.pop("schoolFailure", None)
                    s["auth"][provider] = auth
                    if provider == "canvas":
                        apply_course_sync(s, rows, conn.source_id(s))
                if provider == "canvas":
                    updates.request()
                else:
                    wake.set()
                target = "/#connected"
            except Exception:
                pass
        res = RedirectResponse(target)
        res.delete_cookie("nortivation_" + provider)
        return res


def clear_remote(s):
    from .mail_store import preserve_picks

    previous = s["tasks"]
    s["schoolGeneration"] = s.get("schoolGeneration", 0) + 1
    s.pop("schoolPause", None)
    s.pop("schoolFailure", None)
    chatgpt.stop_auto(s)
    updates.reset(s)
    s.pop("showUpdates", None)
    updates.disable_mail(s)
    s.pop("noticeRetry", None)
    s.update(
        tasks={k: t for k, t in s["tasks"].items() if t["source"] == "local"},
        lastSync=0,
        baseline="",
        canvasCourses=[],
        error="",
    )
    preserve_picks(s, previous)
    s["alerts"] = [a for a in s["alerts"] if a["task"] in s["tasks"]]
    s["sent"] = {k: v for k, v in s["sent"].items() if k.split(":")[0] in s["tasks"]}
    reminders(s)


@app.post("/api/disconnect/{provider}")
def disconnect(provider: Literal["gmail", "apple", "canvas"]):
    with mail_lock, db() as s:
        if provider == "canvas":
            try:
                conn.forget_dev(s["auth"].get("canvas", {}))
            except Exception:
                raise HTTPException(
                    409, "Unlock Keychain and retry disconnecting."
                ) from None
        flows.pop(provider, None)
        if provider != "canvas" and provider not in s["auth"]:
            return True
        updates.disable_mail(s)
        s["auth"].pop(provider, None)
        if provider != "canvas":
            s.update(pending=[], mailError="", courseMail=False)
            s.setdefault("coachSettings", {})["email"] = False
        else:
            clear_remote(s)
    wake.set()
    return True


class TermDates(Model):
    name: str = Field(min_length=1, max_length=60)
    start: date
    end: date
    previous: date | None = None


@app.post("/api/term-dates")
def set_term_dates(data: TermDates):
    if (
        not 1971 <= data.start.year <= 2099
        or not 0 <= (data.end - data.start).days <= 366
    ):
        raise HTTPException(422, "Choose a term of at most one year.")
    with db() as s:
        periods = s.setdefault("termDates", [])
        dates = data.model_dump(mode="json", exclude={"previous"})
        if data.previous:
            periods[:] = [t for t in periods if t["start"] != data.previous.isoformat()]
        for t in [s["term"], *periods]:
            if t and not (t["end"] < dates["start"] or t["start"] > dates["end"]):
                raise HTTPException(
                    409, "These dates overlap another term. Edit that term instead."
                )
        periods.append(dates)
    return True


class Limits(Model):
    start: str = Field(pattern=T)
    end: str = Field(pattern=T)
    daily: list[int] = Field(min_length=7, max_length=7)


class WeekRequest(Model):
    week: date
    limits: Limits | None = None
    clear: bool = False


@app.post("/api/week-plan")
def make_week(data: WeekRequest):
    start = planner.monday(data.week)
    if not 1970 <= start.year <= 2099:
        raise HTTPException(422, "Choose a week between 1971 and 2099.")
    with db() as s:
        current = datetime.fromtimestamp(now(), ZoneInfo(s["zone"]))
        if start < planner.monday(current.date()):
            raise HTTPException(409, "Past plans are read-only.")
        plans = s.setdefault("weekPlans", {})
        key = start.isoformat()
        if data.clear:
            if key in plans:
                stamp = current.isoformat(timespec="minutes")[:16]
                keep = [
                    b
                    for b in plans[key]["slots"]
                    if b["day"] + "T" + b["start"] <= stamp
                ]
                if keep:
                    plans[key].update(slots=keep, missing=[])
                else:
                    del plans[key]
            return True
        if data.limits:
            limits = data.limits.model_dump()
            if limits["start"] >= limits["end"] or any(
                n < 0 or n > 720 for n in limits["daily"]
            ):
                raise HTTPException(
                    422,
                    "Choose a start before the end and up to 12 study hours per day.",
                )
            s["weekLimits"] = limits
        else:
            limits = plans.get(key, {}).get("limits") or s.get(
                "weekLimits", DEFAULT_LIMITS
            )
        plans[key] = insights.week_plan(s, start, limits, current)
        return plans[key]


class Plan(Model):
    direct: bool = False
    minutes: int = Field(ge=25, le=480)


@app.post("/api/plan")
def plan(data: Plan, request: Request):
    if data.direct and request.headers.get("origin") != conn.ORIGIN:
        raise HTTPException(403, "Continue in Nortivation.")
    if not planner.busy.acquire(False):
        raise HTTPException(409, "Plan in progress")
    try:
        with db() as s:
            snapshot = s
        if data.direct:
            key = snapshot.get("aiSession")
            chatgpt.require(snapshot, key)
            return planner.study(snapshot, data.minutes, lambda p: chatgpt.ask(p, key))
        return planner.study(snapshot, data.minutes)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            400,
            "No plan returned. Check open tasks, install the latest Codex CLI and run codex login with ChatGPT, or copy the prompt below.",
        ) from None
    finally:
        planner.busy.release()


app.include_router(outlook.router)
app.include_router(coach.router)
app.include_router(briefs.router)
app.mount("/", StaticFiles(directory=Path(__file__).parent / "web", html=True))
