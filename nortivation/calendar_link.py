"""User-selected Canvas calendar links. Keep new desktop subscriptions in OS storage."""

import base64
import re
import secrets
import sys

from . import connections as conn

SERVICE = "Nortivation Calendar"
_cache = {}


class Locked(Exception):
    pass


def source(url):
    return "feed-" + conn.fingerprint(url)


def portal_url(url):
    """Only the official Quercus Calendar Feed format is accepted from the helper."""
    if conn.CANVAS != conn.QUERCUS or not re.fullmatch(
        r"https://q\.utoronto\.ca/feeds/calendars/[a-zA-Z0-9_-]+\.ics", url
    ):
        raise ValueError("Unexpected calendar")
    return conn.checked_feed(url)


def dpapi():
    from msal_extensions.windows import WindowsDataProtectionAgent

    return WindowsDataProtectionAgent(entropy=SERVICE)


def protect(url):
    url = conn.checked_feed(url)
    ref = dict(host=conn.CANVAS, source=source(url), slot=secrets.token_hex(16))
    if sys.platform not in ("darwin", "win32"):
        # The Linux source app retains its existing local private-feed format.
        return None
    ref["system"] = sys.platform
    restore(ref, url)
    return ref


def restore(ref, url):
    try:
        if (
            ref["host"] != conn.CANVAS
            or ref["system"] != sys.platform
            or not re.fullmatch("[0-9a-f]{32}", ref["slot"])
            or source(conn.checked_feed(url)) != ref["source"]
        ):
            raise ValueError()
        if sys.platform == "darwin":
            conn.mac_vault().set_password(SERVICE, ref["slot"], url)
        elif sys.platform == "win32":
            ref["protected"] = base64.b64encode(dpapi().protect(url)).decode("ascii")
        else:
            raise ValueError()
    except Exception:
        raise Locked from None
    _cache[ref["slot"]] = url


def unlock(ref):
    try:
        if ref["host"] != conn.CANVAS or sys.platform != ref["system"]:
            raise ValueError()
        slot = ref["slot"]
        if not re.fullmatch("[0-9a-f]{32}", slot):
            raise ValueError()
        url = _cache.get(slot)
        if not url:
            if sys.platform == "darwin":
                url = conn.mac_vault().get_password(SERVICE, slot)
            elif sys.platform == "win32":
                url = dpapi().unprotect(
                    base64.b64decode(ref["protected"], validate=True)
                )
        if not url or source(conn.checked_feed(url)) != ref["source"]:
            raise ValueError()
        _cache[slot] = url
        return url
    except Exception:
        raise Locked from None


def lock(ref):
    if ref:
        _cache.pop(ref["slot"], None)


def forget(ref):
    if not ref:
        return
    slot = ref["slot"]
    _cache.pop(slot, None)
    if ref["system"] == "darwin":
        try:
            if sys.platform != "darwin" or not re.fullmatch("[0-9a-f]{32}", slot):
                raise ValueError()
            vault = conn.mac_vault()
            if vault.get_password(SERVICE, slot) is not None:
                vault.delete_password(SERVICE, slot)
        except Exception:
            raise Locked from None
