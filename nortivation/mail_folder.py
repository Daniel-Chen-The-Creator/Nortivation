"""Local EML imports. I/O and parsing stay outside planner transactions."""

import os
import secrets
import stat
import threading
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from . import mail_auth as auth
from . import mail_eml as eml
from . import mail_store as mail
from . import store

INTERVAL = 20
MAX_ENTRIES = 10_000
MAX_FILES = 2_000
MAX_BATCH = 24
MAX_BYTES = 16 * 1024 * 1024
SETTLE = 3
wake = threading.Event()
lock = threading.Lock()
progress = {}


class Issue(Exception):
    pass


class Stopped(Exception):
    pass


def redirected(info):
    # Ignore links and Windows junctions. OneDrive cloud placeholders can also
    # be reparse points, but do not have the name-surrogate bit.
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_reparse_tag", 0) & 0x20000000
    )


def identity(info):
    if redirected(info) or not stat.S_ISDIR(info.st_mode):
        raise Issue("replaced")
    return [info.st_dev, info.st_ino]


def location(path):
    path = Path(path)
    if not path.is_absolute() or not path.name or path.drive.startswith("\\\\"):
        raise Issue("location")
    original = identity(path.lstat())
    root = path.resolve(strict=True)
    if not root.name or original != identity(root.lstat()):
        raise Issue("replaced")
    return dict(path=str(root), identity=original)


def label(directory):
    name = Path(directory["path"]).name
    return "".join(c for c in name if c.isprintable())[:80] or "Selected folder"


def revision(box):
    return box.get("folderRevision", "")


def change(box):
    box["folderRevision"] = secrets.token_hex(12)


def forget(box):
    directory = box.pop("folder", None)
    if not directory:
        return
    for field in ("items", "ignored"):
        box[field] = {
            uid: row
            for uid, row in box[field].items()
            if row["scope"] != directory["scope"]
        }
    box.pop("preview", None)
    change(box)


def configure(box, selected, rules):
    """A new folder or filter set replaces only the local folder's evidence."""
    old = box.get("folder")
    scope = "folder:" + mail.key(selected["path"], selected["identity"])
    if old and old["scope"] == scope and old["rules"] == rules:
        old["paused"] = False
    else:
        forget(box)
        box["folder"] = dict(
            **selected, scope=scope, rules=rules, paused=False, seen={}, imported=[]
        )
    change(box)


def pause(box, paused, *, clear=False):
    directory = box["folder"]
    directory["paused"] = paused
    if clear:
        directory.update(seen={}, imported=[])
        directory.pop("lastImport", None)
    change(box)


def view(box):
    """The web UI gets the last path component only, never paths or file names."""
    folder = box.get("folder")
    version = revision(box)
    result = dict(version=version, enabled=bool(folder))
    if not folder:
        return result
    status = progress
    if status.get("version") == version:
        result.update(status)
    result.update(
        name=label(folder),
        rules=len(folder["rules"]),
        paused=folder["paused"],
        lastImport=folder.get("lastImport", 0),
        counts=dict(Counter(folder["seen"].values())),
    )
    return result


def verify(folder):
    if identity(os.lstat(folder["path"])) != folder["identity"]:
        raise Issue("replaced")


@contextmanager
def opened(folder):
    verify(folder)
    path = folder["path"]
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if identity(os.fstat(fd)) != folder["identity"]:
                raise Issue("replaced")
            yield fd
        finally:
            os.close(fd)
    else:
        yield None
    verify(folder)


def entry_key(name, info):
    if not stat.S_ISREG(info.st_mode) or redirected(info) or info.st_nlink != 1:
        return ""
    # On Windows, CPython 3.12 stat() reports creation time as ctime while
    # fstat() can report change time. Both expose the same birth time.
    stamp = info.st_ctime_ns
    if os.name == "nt":
        stamp = getattr(info, "st_birthtime_ns", stamp)
    return mail.key(
        name, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, stamp
    )


def read_entry(folder, fd, name, key, size, term, zone):
    if not 0 < size <= eml.MAX_FILE:
        return eml.Result("large" if size else "invalid")
    path = name
    if fd is None:
        verify(folder)
        path = os.path.join(folder["path"], name)
        if entry_key(name, os.lstat(path)) != key:
            raise OSError
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    if fd is not None:
        flags |= os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags, dir_fd=fd), "rb") as f:
        if entry_key(name, os.fstat(f.fileno())) != key:
            raise OSError
        result = eml.read(f, size, folder["rules"], term, zone)
        if (
            entry_key(name, os.fstat(f.fileno())) != key
            or entry_key(name, os.stat(path, dir_fd=fd, follow_symlinks=False)) != key
        ):
            raise OSError
        return result


def cancelled(stop):
    return stop.is_set() or wake.is_set() or auth.updating()


def collect(folder, term, zone, stop, deferred):
    """Bound the work per pass. Unreadable placeholders cannot starve later arrivals."""
    found = {}
    results = {}
    skipped = missing = attempted = total = 0
    with opened(folder) as fd:
        with os.scandir(fd if fd is not None else folder["path"]) as entries:
            for number, entry in enumerate(entries):
                if number >= MAX_ENTRIES:
                    raise Issue("limit")
                if stop.is_set() or wake.is_set():
                    raise Stopped
                name = entry.name
                if name.startswith(".") or not name.lower().endswith(".eml"):
                    continue
                try:
                    info = os.stat(
                        name if fd is not None else entry.path,
                        dir_fd=fd,
                        follow_symlinks=False,
                    )
                except OSError:
                    missing += 1
                    continue
                key = entry_key(name, info)
                if not key:
                    skipped += 1
                    continue
                found[key] = (name, info.st_size, info.st_mtime)
                if len(found) > MAX_FILES:
                    raise Issue("limit")

        unseen = [k for k in found if k not in folder["seen"]]
        # Try new files first. Keep a FIFO across *all* failed batches, even
        # when several pages of cloud-only placeholders are still unavailable.
        retry = {
            k: i
            for i, k in enumerate(deferred)
            if k in found and k not in folder["seen"]
        }
        unseen.sort(key=lambda k: (retry.get(k, -1), -found[k][2]))
        for key in unseen:
            if cancelled(stop):
                raise Stopped
            name, size, modified = found[key]
            cost = size if size <= eml.MAX_FILE else 0
            if (
                attempted >= MAX_BATCH
                or total + cost > MAX_BYTES
                or 0 <= time.time() - modified < SETTLE
            ):
                continue
            retry.pop(key, None)
            attempted += 1
            total += cost
            try:
                results[key] = read_entry(folder, fd, name, key, size, term, zone)
            except OSError:
                retry[key] = len(retry)

    seen = {k: folder["seen"][k] for k in folder["seen"] if k in found}
    details = dict(
        files=len(found),
        pending=len(unseen) - len(results) - len(retry),
        unreadable=missing + len(retry),
        skipped=skipped,
    )
    return seen, results, details, tuple(retry)


def save(s, folder, seen, results):
    imported = folder["imported"]
    known = set(imported)
    index = None
    for key, result in results.items():
        seen[key] = result.status
        if not result.rows:
            continue
        if result.digest in known:
            seen[key] = "duplicate"
            continue
        if index is None:
            index = mail.EvidenceIndex(s, folder["scope"])
        now = int(time.time())
        mail.record(
            s,
            result.rows,
            scope=folder["scope"],
            message=mail.key(folder["scope"], result.digest),
            stamp=now,
            index=index,
        )
        known.add(result.digest)
        imported.append(result.digest)
        folder["lastImport"] = now
    del imported[: -MAX_FILES * 2]
    folder["seen"] = seen


def scan(stop, deferred):
    global progress
    with store.db() as s:
        box = mail.workspace(s)
        folder = box.get("folder")
        if not folder or folder["paused"]:
            progress = {}
            return ()
        if cancelled(stop):
            return ()
        version = revision(box)
        offering = mail.offering(s)
        term, zone = s.get("term"), s["zone"]
    last = progress if progress.get("version") == version else {}
    progress = dict(last, version=version, scanning=True)
    try:
        seen, results, details, retry = collect(folder, term, zone, stop, deferred)
        with store.db() as s:
            box = mail.workspace(s)
            if (
                cancelled(stop)
                or revision(box) != version
                or mail.offering(s) != offering
            ):
                raise Stopped
            save(s, box["folder"], seen, results)
        progress = dict(version=version, checked=int(time.time()), **details)
        return retry
    except Stopped:
        progress = last
    except (Issue, PermissionError, OSError) as exc:
        issue = (
            exc.args[0]
            if isinstance(exc, Issue)
            else "permission"
            if isinstance(exc, PermissionError)
            else "missing"
        )
        progress = dict(last, version=version, issue=issue, scanning=False)
    except Exception:
        # Do not log an OS exception, file name, sender or path.
        progress = dict(last, version=version, issue="retry", scanning=False)
    return ()


def worker(stop):
    deferred = ()
    while not stop.is_set():
        wake.clear()
        if lock.acquire(blocking=False):
            try:
                deferred = scan(stop, deferred)
            except Exception:
                # A database error before the first scan must not stop future checks.
                pass
            finally:
                lock.release()
        more = progress.get("pending") and not progress.get("issue")
        wake.wait(SETTLE if more else INTERVAL)
