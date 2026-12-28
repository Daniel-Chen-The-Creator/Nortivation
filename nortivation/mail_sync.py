"""Independent, resumable Inbox polling. Never hold planner writes across network I/O."""

import logging
import random
import threading
import time
from contextvars import ContextVar

from . import mail_auth as auth
from . import mail_digest, store
from . import mail_graph as graph
from . import mail_store as mail
from . import mail_vault as vault

# A support configuration may enable httpx INFO or httpcore DEBUG. Suppress the
# entire transport trace in this context, including query strings and headers.
_reading = ContextVar("outlook_reading", default=False)


def _outside_inbox(record):
    return not _reading.get()


for name in (
    "httpx",
    "httpcore.http11",
    "httpcore.http2",
    "httpcore.connection",
    "httpcore.proxy",
    "httpcore.connection_pool",
    "urllib3.connectionpool",
):
    logging.getLogger(name).addFilter(_outside_inbox)

INTERVAL = 300
lock = threading.Lock()
wake = threading.Event()
active = None
TRANSIENT = {"offline", "throttled", "unavailable", "budget"}
AUTH = {"reconnect", "denied", "registration", "locked", "session"}


def clock():
    return int(time.time())


class Stopped(Exception):
    pass


def binding(box):
    profile = box.get("connection")
    return mail.key(profile["slot"], box["generation"]) if profile else ""


def ready(s, box, manual, now):
    if (
        not box.get("connection")
        or auth.pending is not None
        or box.get("paused")
        or not mail.active_rules(box)
        or box.get("offering") != mail.offering(s)
        or auth.updating()
    ):
        return False
    problem = auth.problem(box)
    if problem and not (manual and problem == "locked"):
        return False
    issue = box.get("syncIssue", "")
    if issue in ("limit", "large") or (issue and not manual and issue not in TRANSIENT):
        return False
    if now < box.get("notBefore", 0) or (not manual and now < box.get("retry", 0)):
        return False
    return (
        manual
        or box.get("resume")
        or bool(issue)
        or now >= box.get("synced", 0) + INTERVAL
    )


class Job:
    @staticmethod
    def clock():
        return clock()

    def __init__(self, s, box, now, stop):
        self.stop, self.now = stop, now
        self.cancelled = False
        self.binding = binding(box)
        self.profile = box["connection"]
        self.rules = mail.active_rules(box)
        self.settings = box["rules"]
        self.context = box["offering"]
        self.zone, self.term = s["zone"], s["term"]
        self.since = now - self.settings["days"] * 86400
        self.progress = box.get("progress", {})
        self.cursor = box.get("cursor")
        self.rebuilding = box.get("rebuilding", False)
        self.messages = box["messages"].copy()
        self.secret = None

    def current(self, s, box=None):
        if box is None:
            box = mail.workspace(s)
        if (
            self.cancelled
            or (self.stop and self.stop.is_set())
            or self.binding != binding(box)
            or not auth.registration()
            or not auth.registration().accepts(self.profile)
            or self.context != mail.offering(s)
            or box.get("paused")
            or self.settings != box.get("rules")
            or box["connection"]["scope"] != self.profile["scope"]
            or auth.pending is not None
            or auth.updating()
        ):
            raise Stopped
        return box

    def check(self):
        self.current(*store.outlook_guard())

    def authorize(self, force):
        with auth.gate:
            self.check()
            old = auth.read(self.profile)
        token, secret = auth.renew(self.profile, old, force=force)
        with auth.gate:
            self.check()
            if secret is not old:
                durable, leftover = vault.save(
                    self.profile["slot"], secret, self.profile["durable"]
                )
                with store.db() as s:
                    box = self.current(s)
                    box["connection"]["durable"] = self.profile["durable"] = durable
                    if leftover:
                        auth.queue_cleanup(box, self.profile["slot"])
        self.secret = secret
        return token

    def rebuild(self):
        # Preserve decisions, evidence and the previous successful timestamp.
        if self.rebuilding:
            raise graph.Failure("expired")
        with store.db() as s:
            box = self.current(s)
            box["rebuilding"] = self.rebuilding = True
            box.pop("progress", None)
            box.pop("cursor", None)
        self.cursor, self.progress = None, {}

    def start_url(self):
        if not self.progress and not self.cursor:
            return graph.initial(self.since)
        try:
            value = self.secret.unseal(
                "inbox", self.progress.get("next") or self.cursor
            )
        except Exception:
            raise graph.Failure("expired") from None
        return graph.continuation(value, final=not self.progress)

    def commit(self, changes, link, final, count, seen):
        sealed = self.secret.seal("inbox", link)
        stamp = clock()
        with store.db() as s:
            box = self.current(s)
            index = mail.EvidenceIndex(s, self.profile["scope"]) if changes else None
            for message, detail in changes:
                if detail is None:
                    mail.remove_message(box, message, index=index)
                    continue
                ids = mail.record(
                    s,
                    scope=self.profile["scope"],
                    message=message,
                    stamp=stamp,
                    index=index,
                    **detail,
                )
                # A changed message may have withdrawn only one of several events.
                if message in box["messages"]:
                    mail.remove_message(box, message, keep=ids, index=index)
                box["messages"][message] = graph.metadata(detail, stamp)
            if final:
                for k in (
                    "resume",
                    "progress",
                    "syncIssue",
                    "attempts",
                    "retry",
                    "notBefore",
                    "authorization",
                    "rebuilding",
                ):
                    box.pop(k, None)
                box.update(cursor=sealed, synced=stamp)
                mail_digest.refresh(s, stamp, synced=True)
            else:
                self.progress = dict(next=sealed, count=count, seen=seen)
                box["progress"] = self.progress

    def pull(self, reader):
        pages = 0
        while True:
            try:
                url = self.start_url()
                while pages < graph.MAX_PAGES:
                    values, link, final = reader.page(url)
                    pages += 1
                    seen = self.progress.get("seen", []) + [mail.key(url)]
                    if not final and (mail.key(link) in seen or len(seen) > 600):
                        raise graph.Failure("loop")
                    count = self.progress.get("count", 0) + len(values)
                    if count >= graph.MAX_RESULTS:
                        raise graph.Failure("limit")
                    changes = reader.changes(values)
                    self.commit(changes, link, final, count, seen)
                    if final:
                        return
                    url = link
                raise graph.Failure("budget")
            except graph.Failure as exc:
                if exc.code != "expired":
                    raise
                self.rebuild()

    def fail(self, code, after=0):
        with store.db() as s:
            box = self.current(s)
            if code in AUTH:
                box["authorization"] = code
                box.pop("syncIssue", None)
            else:
                box["syncIssue"] = code
            if code in TRANSIENT:
                attempts = min(8, box.get("attempts", 0) + 1)
                delay = min(1800, 30 * 2 ** (attempts - 1))
                retry = max(
                    after, clock() + delay + random.randint(1, max(2, delay // 4))
                )
                box.update(
                    attempts=attempts,
                    notBefore=retry if code == "throttled" else after,
                    retry=retry,
                )


def run(job):
    global active
    context = _reading.set(True)
    try:
        try:
            with graph.transport() as client:
                job.pull(graph.Reader(client, job))
            return "ok"
        except (auth.Issue, graph.Failure) as exc:
            job.fail(exc.code, getattr(exc, "after", 0))
            return exc.code
        except Stopped:
            raise
        except Exception:
            # Never interpolate an exception, URL, server message or email into a log.
            job.fail("invalid")
            return "invalid"
    except Stopped:
        return "stopped"
    finally:
        _reading.reset(context)
        active = None
        lock.release()


def sync(*, manual=False, expected="", background=False, stop=None):
    global active
    if not lock.acquire(blocking=False):
        return "busy"
    try:
        with store.db() as s:
            box = mail.workspace(s)
            now = clock()
            if not auth.updating():
                mail.purge(box, now)
                mail_digest.refresh(s, now)
            if expected and expected != binding(box):
                raise Stopped
            if not ready(s, box, manual, now):
                raise Stopped
            active = Job(s, box, now, stop)
        if background:
            threading.Thread(
                target=run, args=(active,), daemon=True, name="Outlook sync"
            ).start()
            return "running"
    except Stopped:
        lock.release()
        return "idle"
    except Exception:
        active = None
        lock.release()
        raise
    return run(active)


def shutdown():
    job = active
    if job:
        job.cancelled = True
    wake.set()
    with auth.gate:
        auth.pending = None


def worker(stop):
    while not stop.is_set():
        wake.clear()
        try:
            if not auth.updating():
                sync(stop=stop)
        except Exception:
            # Keep school, timers and the next wake independent of a database failure.
            pass
        wake.wait(15)
