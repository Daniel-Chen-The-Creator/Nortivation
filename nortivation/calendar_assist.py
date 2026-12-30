"""One user-initiated Quercus Calendar Feed handoff from a temporary browser."""

import secrets
import subprocess
import sys
import threading
from pathlib import Path

from . import calendar_link, flow_assist
from . import connections as conn

# The private feed travels only over the subprocess pipe and into the save callback.
# Neither helper diagnostics nor callback errors are ever part of the public state.
RESULTS = {"synced", "failed", "busy", "discarded", "locked", "changed", "waiting"}
TIMEOUT = 15 * 60
_guard = threading.Lock()
_active = None


class Busy(Exception):
    pass


def available():
    return bool(
        getattr(sys, "frozen", False)
        and sys.platform in {"darwin", "win32"}
        and conn.CANVAS == conn.QUERCUS
        and sys.argv[1:] != ["--smoke-test"]
    )


def command():
    node, script, core = flow_assist.command()
    calendar = Path(script).with_name("quercus_portal.cjs")
    if not calendar.is_file():
        raise FileNotFoundError
    return [node, str(calendar), core]


def check_runtime():
    """Verify the bundled helper can load without visiting the school site."""
    args = command()
    result = subprocess.run(
        [*args, "probe"],
        cwd=Path(args[1]).parent,
        stdin=subprocess.DEVNULL,
        timeout=20,
        check=True,
        **flow_assist.process_options(),
    )
    if result.stdout.strip() != b"ready":
        raise RuntimeError("Calendar helper unavailable")


class Session:
    def __init__(self, generation):
        self.id = secrets.token_hex(12)
        self.generation = generation
        self.status = "opening"
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.cancelled = threading.Event()
        self.proc = None

    def view(self):
        with self.lock:
            return dict(
                id=self.id,
                generation=self.generation,
                status=self.status,
                active=not self.done.is_set(),
            )

    def cancel(self, reason="cancelled"):
        with self.lock:
            if self.done.is_set() or self.cancelled.is_set():
                return
            self.status = reason
            self.cancelled.set()
            proc = self.proc
        if proc:
            # EOF asks our own temporary browser to close, including on parent exit.
            try:
                proc.stdin.close()
            except (OSError, ValueError):
                pass
            # A stuck driver can leave the reader blocked on stdout. Bound the
            # wait for our own helper even when its JavaScript timer cannot run.
            watchdog = threading.Timer(5, self._stop_if_stuck, args=(proc,))
            watchdog.daemon = True
            watchdog.start()

    def _stop_if_stuck(self, proc):
        if not self.done.is_set() and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass

    def read(self, pipe):
        # One initial state and one terminal result, with bounded ASCII messages.
        for step in range(2):
            raw = pipe.readline(4120)
            if not raw:
                return "closed", None
            if not raw.endswith(b"\n"):
                raise ValueError
            msg = raw.removesuffix(b"\n").removesuffix(b"\r").decode("ascii")
            if msg in {"manual", "expired", "unavailable", "closed"}:
                return msg, None
            with self.lock:
                if self.cancelled.is_set():
                    return self.status, None
                if step == 0 and msg == "signin":
                    self.status = "signin"
                    continue
                if step == 1 and msg.startswith("feed "):
                    link = calendar_link.portal_url(msg[5:])
                    self.status = "checking"
                    return "checking", link
            raise ValueError

    def run(self, save):
        result = "unavailable"
        timer = threading.Timer(TIMEOUT, self.cancel, args=("expired",))
        timer.start()
        try:
            if not available():
                return
            args = command()
            with self.lock:
                if self.cancelled.is_set():
                    return
                proc = self.proc = subprocess.Popen(
                    args,
                    stdin=subprocess.PIPE,
                    cwd=Path(args[1]).parent,
                    **flow_assist.process_options(),
                )
            result = "manual"
            try:
                proc.stdin.write(b"start\n")
                proc.stdin.flush()
                result, url = self.read(proc.stdout)
            finally:
                try:
                    proc.stdin.close()
                except (OSError, ValueError):
                    pass
                proc.stdout.close()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                with self.lock:
                    self.proc = None
            if url and not self.cancelled.is_set():
                result = "failed"
                status = save(url, self.generation, self.cancelled.is_set)
                if status in RESULTS:
                    result = status
        except Exception:
            # Never let a URL, a local path or an unexpected status escape.
            if result == "checking":
                result = "failed"
        finally:
            timer.cancel()
            with self.lock:
                if not self.cancelled.is_set() or result == "synced":
                    self.status = result
                self.done.set()


def start(generation, save):
    global _active
    with _guard:
        if _active and not _active.done.is_set():
            raise Busy
        session = _active = Session(generation)
        threading.Thread(target=session.run, args=(save,), daemon=True).start()
    return session.view()


def current():
    with _guard:
        return _active.view() if _active else None


def close(session_id):
    with _guard:
        session = _active
    if session and session.id == session_id:
        session.cancel()


def shutdown():
    with _guard:
        session = _active
    if session:
        session.cancel()
        session.done.wait(3)
