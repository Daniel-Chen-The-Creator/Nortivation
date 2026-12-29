"""A single isolated Power Automate upload window. No profile or token sharing."""

import base64
import os
import secrets
import subprocess
import sys
import threading
from importlib import metadata
from pathlib import Path

# Only these non-sensitive messages can cross back into the planner.
MESSAGES = {"signin", "navigate", "review", "manual", "unavailable", "expired"}
# Never pass planner credentials, proxy credentials, debug flags or Node options.
SYSTEM_ENV = frozenset(
    """PATH SYSTEMROOT SYSTEMDRIVE WINDIR COMSPEC TEMP TMP TMPDIR PATHEXT
    PROGRAMFILES PROGRAMFILES(X86) PROGRAMW6432 LOCALAPPDATA APPDATA
    USERPROFILE HOMEDRIVE HOMEPATH HOME LANG LC_ALL USER LOGNAME
    DISPLAY WAYLAND_DISPLAY XDG_RUNTIME_DIR XAUTHORITY""".split()
)


def installed_driver():
    return Path(metadata.distribution("playwright").locate_file("playwright/driver"))


def command():
    root = Path(__file__).resolve().parents[1]
    driver = (
        root / "flow-runtime" if getattr(sys, "frozen", False) else installed_driver()
    )
    node = driver / ("node.exe" if os.name == "nt" else "node")
    script = root / "desktop" / "flow_portal.cjs"
    core = driver / "package"
    if not all(f.is_file() for f in (node, script, core / "index.js")):
        raise FileNotFoundError
    return [str(node), str(script), str(core)]


def process_options():
    return dict(
        env={k: v for k, v in os.environ.items() if k.upper() in SYSTEM_ENV},
        stderr=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def check_runtime():
    """Installer smoke check. Load the local driver, never open a site."""
    args = command()
    result = subprocess.run(
        [*args, "probe"],
        cwd=Path(args[1]).parent,
        stdin=subprocess.DEVNULL,
        timeout=20,
        check=True,
        **process_options(),
    )
    if result.stdout.strip() != b"ready":
        raise RuntimeError("Power Automate helper unavailable")


class Busy(Exception):
    pass


class Session:
    def __init__(self):
        self.id = secrets.token_hex(12)
        self.state = "opening"
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.process = None
        self.version = None
        self.cancelled = False

    def view(self):
        with self.lock:
            return dict(id=self.id, status=self.state, active=not self.done.is_set())

    def close(self):
        with self.lock:
            if self.cancelled or self.done.is_set():
                return
            self.cancelled = True
            self.state = "cancelled"
            if self.process:
                # Closing only our pipe also handles the parent process exiting.
                try:
                    self.process.stdin.close()
                except OSError:
                    pass

    def start(self, version, package, valid):
        self.version = version
        worker = threading.Thread(target=self._run, args=(package, valid), daemon=True)
        worker.start()

    def _run(self, package, valid):
        proc = None
        try:
            args = command()
            with self.lock:
                if self.cancelled:
                    return
                proc = self.process = subprocess.Popen(
                    args,
                    stdin=subprocess.PIPE,
                    cwd=Path(args[1]).parent,
                    **process_options(),
                )
            self._exchange(proc, package, valid)
        except Exception:
            # No browser messages, paths, form fields or package contents in errors.
            with self.lock:
                if not self.cancelled:
                    self.state = "unavailable" if proc is None else "manual"
        finally:
            if proc:
                try:
                    proc.stdin.close()
                except OSError:
                    pass
                proc.stdout.close()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            with self.lock:
                if self.state == "review":
                    self.state = "handedOff"
                elif self.state in {"signin", "navigate", "opening", "sending"}:
                    self.state = "closed"
                self.done.set()

    def _exchange(self, proc, package, valid):
        sent = False
        while raw := proc.stdout.readline(64):
            if not raw.endswith(b"\n"):
                raise ValueError
            msg = raw.removesuffix(b"\n").removesuffix(b"\r").decode("ascii")
            if msg == "ready":
                if sent or not valid(self.version):
                    self.close()
                    return
                with self.lock:
                    if self.cancelled:
                        return
                    proc.stdin.write(base64.b64encode(package) + b"\n")
                    proc.stdin.flush()
                    sent = True
                    self.state = "sending"
            elif msg in MESSAGES:
                with self.lock:
                    if self.cancelled:
                        return
                    if msg == "review" and not sent:
                        continue
                    if self.state == "review":
                        # A timeout after delivery must never prompt a second upload.
                        continue
                    self.state = msg
            else:
                raise ValueError


_guard = threading.Lock()
_active = None


def reserve():
    global _active
    with _guard:
        if _active and not _active.done.is_set():
            raise Busy
        _active = Session()
        return _active


def current():
    with _guard:
        return _active


def invalidate(version):
    session = current()
    if session and session.version == version:
        session.close()


def shutdown():
    session = current()
    if session:
        session.close()
        session.done.wait(3)
