"""Load only the launcher's intended settings, before choosing a profile."""

import os
import stat
import sys
from io import StringIO
from pathlib import Path

from dotenv import load_dotenv
from dotenv.parser import parse_stream

FLAGS = ("NORTIVATION_QUERCUS_DEV", "NORTHWEEK_QUERCUS_DEV")


def personal_values():
    """Read the Mac file through owned, non-writable-by-others descriptors."""
    if os.name != "posix":
        return {}
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        directory = os.open(Path.home() / ".nortivation", flags | os.O_DIRECTORY)
        try:
            folder = os.fstat(directory)
            if folder.st_uid != os.getuid() or folder.st_mode & 0o022:
                return {}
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
                return {}
            raw = stream.read(65537)
        if len(raw) > 65536 or "\0" in raw:
            return {}
        values = {}
        # No interpolation. Do not guess the intent of duplicate school settings.
        for item in parse_stream(StringIO(raw)):
            if item.error or (
                item.key in (*FLAGS, "CANVAS_BASE") and item.key in values
            ):
                return {}
            if item.key:
                values[item.key] = item.value
        return values
    except (OSError, ValueError, RuntimeError):
        return {}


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
