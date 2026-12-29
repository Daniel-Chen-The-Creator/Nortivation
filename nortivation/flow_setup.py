"""Prepare one Outlook-to-OneDrive flow from the app's bundled Legacy template."""

import hashlib
import json
import os
import re
import sys
import unicodedata
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

LEGACY = "Nortivation-Outlook-OneDrive.zip"
# Updating the template also requires a review of what the assistant uploads.
TEMPLATE_SHA = "eba9ea84fd256eeee847f798635643ac7821747f5cb27e77bc6c8c98d813e6ad"
INVALID = re.compile(
    r'[\x00-\x1f\x7f\\:*?"<>|{}\u202a-\u202e\u2066-\u2069]|%[0-9a-f]{2}', re.I
)
RESERVED = re.compile(
    r"^(?:\.lock|desktop\.ini|con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\.|$)|^~\$|_vti_",
    re.I,
)
ADDRESS = re.compile(
    r"[a-z0-9_+'-]+(?:\.[a-z0-9_+'-]+)*@"
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",
    re.ASCII,
)


class InvalidFolder(Exception):
    """A computer folder must be a private subfolder, never the sync root."""


def cloud_name(value):
    """Conservative OneDrive names. Do not allow encoded paths or flow expressions."""
    name = unicodedata.normalize("NFC", value)
    if (
        not name.startswith("/")
        or len(name) > 350
        or not name.isprintable()
        or INVALID.search(name)
        or any(
            not part
            or len(part) > 255
            or part.strip() != part
            or part.endswith(".")
            or RESERVED.search(part)
            for part in name[1:].split("/")
        )
    ):
        raise InvalidFolder
    return name


def windows_roots():
    """Only read OneDrive's sync roots, never email addresses or credentials."""
    for key, business in (("OneDriveCommercial", True), ("OneDriveConsumer", False)):
        if value := os.getenv(key):
            yield Path(value), business

    # OneDriveCommercial may point at a different work account on multi-school PCs.
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\OneDrive\Accounts"
        ) as accounts:
            for index in range(min(winreg.QueryInfoKey(accounts)[0], 64)):
                name = winreg.EnumKey(accounts, index)
                if not re.fullmatch(r"Business[0-9]+|Personal", name, re.I):
                    continue
                try:
                    with winreg.OpenKey(accounts, name) as account:
                        value, kind = winreg.QueryValueEx(account, "UserFolder")
                        if kind == winreg.REG_SZ and value:
                            yield Path(value), name.lower() != "personal"
                except OSError:
                    continue
    except OSError:
        return


def canonical_root(root):
    """Use the same spelling as the native picker's resolved directory.

    The same parent may have a Windows short name or a macOS /var alias.
    A missing or inaccessible registry entry cannot contribute a new path.
    """
    if (
        isinstance(root, Path)
        and root.is_absolute()
        and not root.drive.startswith("\\\\")
    ):
        try:
            return root.resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            pass
    return root


def roots(path):
    if sys.platform == "win32":
        yield from windows_roots()
    elif sys.platform == "darwin":
        # The File Provider root is a direct child. Never infer a root merely
        # because an unrelated directory somewhere in the path says OneDrive.
        base = canonical_root(Path.home()) / "Library" / "CloudStorage"
        if path.is_relative_to(base):
            parts = path.relative_to(base).parts
            if parts and re.fullmatch(r"OneDrive(?:-.+)?", parts[0], re.I):
                label = parts[0].partition("-")[2].strip().casefold()
                yield base / parts[0], label not in {"", "personal", "个人", "個人"}


def picker_start():
    """Start at a single school drive when possible. Never choose it for the user."""
    try:
        if sys.platform == "darwin":
            provider = canonical_root(Path.home()) / "Library" / "CloudStorage"
            candidates = (
                item for child in provider.glob("OneDrive*") for item in roots(child)
            )
        elif sys.platform == "win32":
            candidates = windows_roots()
        else:
            return ""
        known = {(canonical_root(root), business) for root, business in candidates}
        school = {path for path, business in known if business}
        if len(school) == 1:
            start = school.pop()
            if (
                (start, False) not in known
                and start.is_absolute()
                and start.name
                and not start.drive.startswith("\\\\")
                and not start.is_symlink()
                and start.is_dir()
            ):
                return str(start)
    except (OSError, ValueError):
        pass
    return ""


def suggest(path):
    """Return only the cloud-relative name. Unknown layouts require manual input."""
    matches = set()
    for root, business in roots(path):
        if not root.is_absolute() or not root.name or root.drive.startswith("\\\\"):
            continue
        root = canonical_root(root)
        if not root.name or not path.is_relative_to(root):
            continue
        if not business or path == root:
            raise InvalidFolder
        matches.add(root)
    if len(matches) > 1:
        raise InvalidFolder
    if not matches:
        return ""
    return cloud_name("/" + path.relative_to(matches.pop()).as_posix())


def target(path, value):
    """Bind the reviewed cloud destination to the same native selection."""
    name = cloud_name(value)
    expected = suggest(path)
    if (expected and expected != name) or name.rsplit("/", 1)[
        1
    ] != unicodedata.normalize("NFC", path.name):
        raise InvalidFolder
    return name


def addresses(values, all_senders):
    """An invalid or empty allowlist must never silently become all senders."""
    if all_senders:
        if values:
            raise ValueError
        return []
    if not values or len(values) > 40:
        raise ValueError
    result = {}
    for item in values:
        address = item.strip().lower()
        if (
            not item.isascii()
            or len(address) > 254
            or len(address.partition("@")[0]) > 64
            or not ADDRESS.fullmatch(address)
        ):
            raise ValueError
        result[address] = None
    return list(result)


def package(directory, path, senders):
    """No arbitrary files, browser-supplied ZIP bytes or filesystem names."""
    template = (directory / LEGACY).read_bytes()
    if hashlib.sha256(template).hexdigest() != TEMPLATE_SHA:
        raise ValueError
    with ZipFile(BytesIO(template)) as source:
        files = {name: json.loads(source.read(name)) for name in source.namelist()}
    (flow,) = files["Microsoft.Flow/flows/manifest.json"]["flowAssets"]["assetPaths"]
    definition = files["Microsoft.Flow/flows/" + flow + "/definition.json"][
        "properties"
    ]["definition"]
    (trigger,) = definition["triggers"].values()
    if senders:
        trigger["inputs"]["parameters"]["from"] = ";".join(senders)
    actions = definition["actions"]["Without_attachments"]["actions"]
    actions["Create_file"]["inputs"]["parameters"]["folderPath"] = path
    scope = "the configured senders" if senders else "all senders"
    files["manifest.json"]["details"]["description"] = (
        f"Copies new Inbox mail from {scope} as EML to the configured OneDrive folder. "
        "Skips messages marked as having attachments."
    )
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for name, body in files.items():
            archive.writestr(name, json.dumps(body, indent=2))
    return output.getvalue()
