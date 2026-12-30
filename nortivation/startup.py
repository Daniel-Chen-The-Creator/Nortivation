"""Load only the launcher's intended settings, before choosing a profile."""

import os
import stat
import sys
from io import StringIO
from pathlib import Path

from dotenv import load_dotenv
from dotenv.parser import parse_stream

FLAGS = ("NORTIVATION_QUERCUS_DEV", "NORTHWEEK_QUERCUS_DEV")


def _read_personal():
    """Distinguish an absent setting from an unsafe or unreadable one."""
    if os.name != "posix":
        return None
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        directory = os.open(Path.home() / ".nortivation", flags | os.O_DIRECTORY)
        try:
            folder = os.fstat(directory)
            if folder.st_uid != os.getuid() or folder.st_mode & 0o022:
                return None
            fd = os.open(".env", flags, dir_fd=directory)
        finally:
            os.close(directory)
        with os.fdopen(fd, encoding="utf-8-sig") as stream:
            info = os.fstat(fd)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1
                or info.st_uid != os.getuid()
                or info.st_mode & 0o022
                or info.st_size > 65536
            ):
                return None
            raw = stream.read(65537)
        if len(raw) > 65536 or "\0" in raw:
            return None
        values = {}
        # No interpolation. Do not guess the intent of duplicate school settings.
        for item in parse_stream(StringIO(raw)):
            if item.error or (
                item.key in (*FLAGS, "CANVAS_BASE") and item.key in values
            ):
                return None
            if item.key:
                values[item.key] = item.value
        return values
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RuntimeError):
        return None


def personal_values():
    """Never use values from a rejected settings file."""
    return _read_personal() or {}


def mac_sync_policy(home, school):
    """An in-app choice can fill a missing preference, never override one."""
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        return None
    if sys.argv[1:] == ["--smoke-test"] or os.getenv("PYTHON_DOTENV_DISABLED"):
        return None
    if any(name in os.environ for name in FLAGS):
        return "disabled"
    try:
        folder = home.lstat()
        profile = (home / "planner.sqlite3").lstat()
        if (
            not stat.S_ISDIR(folder.st_mode)
            or not stat.S_ISREG(profile.st_mode)
            or profile.st_nlink != 1
            or any(
                item.st_uid != os.getuid() or item.st_mode & 0o022
                for item in (folder, profile)
            )
        ):
            return "unsafe"
    except OSError:
        return "unsafe"
    values = _read_personal()
    if values is None:
        return "unsafe"
    if (values.get("CANVAS_BASE") or "") not in ("", school, school + "/"):
        return "school"
    if any(name in values for name in FLAGS):
        return "restart"
    return "allowed"


def load_settings(root):
    inherited = next((os.environ[k] for k in FLAGS if k in os.environ), None)
    if getattr(sys, "frozen", False):
        if sys.argv[1:] != ["--smoke-test"] and not os.getenv("PYTHON_DOTENV_DISABLED"):
            if sys.platform == "darwin":
                for name, value in personal_values().items():
                    if value is not None:
                        os.environ.setdefault(name, value)
            else:
                load_dotenv(Path.home() / ".nortivation" / ".env", interpolate=False)
    else:
        load_dotenv(root / ".env", interpolate=False)
    if inherited is not None:
        return inherited
    return next((os.environ[k] for k in FLAGS if k in os.environ), None)
