"""Interactive login is explicit. Background work can only renew the bound account."""

import json
import logging
import os
import re
import secrets
import sys
import threading
from dataclasses import dataclass, replace
from pathlib import Path

import msal
from requests.exceptions import RequestException

from . import mail_store as mail
from . import mail_vault as vault
from . import releases, store

# The libraries' diagnostics may include response descriptions or user identifiers.
for logger in ("msal", "msal_extensions"):
    logging.getLogger(logger).setLevel(logging.CRITICAL + 1)

GUID = re.compile(r"[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}", re.I | re.ASCII)
CONSUMER = "9188040d-6c67-4c5b-b112-36a304b66dad"
SCOPES = ["Mail.Read"]
# Serializes vault I/O with disconnect. No network call holds this lock or SQLite.
gate = threading.RLock()
pending = None


class Issue(Exception):
    """Only a fixed, non-sensitive code may reach local state."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Registration:
    client: str
    personal: bool

    @property
    def audience(self):
        return "common" if self.personal else "organizations"

    def accepts(self, profile):
        return (
            self.client == profile["client"]
            and self.audience == profile["audience"]
            and (self.personal or profile["tenant"] != CONSUMER)
        )


def bundled_registration():
    """Never discover a registration in the working directory or user profile."""
    if not getattr(sys, "frozen", False):
        return None
    try:
        path = Path(__file__).with_name("outlook-registration.json")
        if path.stat().st_size > 256:
            return None
        value = json.loads(path.read_text(encoding="ascii"))
        if not isinstance(value, dict) or set(value) != {"client", "personal"}:
            return None
        client = value["client"]
        if not isinstance(client, str) or not isinstance(value["personal"], bool):
            return None
        if GUID.fullmatch(client) and client.strip("0-"):
            return Registration(client.lower(), value["personal"])
    except (OSError, ValueError):
        pass
    return None


BUNDLED = bundled_registration()


def registration():
    value = os.getenv("NORTIVATION_OUTLOOK_CLIENT_ID")
    if value is None:
        return BUNDLED
    client = value.strip().lower()
    if not GUID.fullmatch(client) or not client.strip("0-"):
        return None
    return Registration(client, os.getenv("NORTIVATION_OUTLOOK_PERSONAL") == "1")


def client(reg, cache, tenant=""):
    if tenant and not GUID.fullmatch(tenant):
        raise Issue("reconnect")
    return msal.PublicClientApplication(
        reg.client,
        authority="https://login.microsoftonline.com/" + (tenant or reg.audience),
        token_cache=cache,
        timeout=15,
        enable_pii_log=False,
    )


def result_token(result, interactive=False):
    result = result or {}
    token = result.get("access_token")
    if token:
        scopes = {v.lower().split("/")[-1] for v in result.get("scope", "").split()}
        if scopes and "mail.read" not in scopes:
            raise Issue("denied")
        return token
    error = result.get("error")
    if error in ("temporarily_unavailable", "server_error"):
        raise Issue("offline")
    codes = set(result.get("error_codes") or ())
    if codes & {65001, 90094, 90093, 50105, 53003, 65004, 65005, 650052}:
        if interactive and 65004 in codes:
            raise Issue("cancelled")
        raise Issue("denied" if interactive or 65001 not in codes else "reconnect")
    if interactive:
        if error in ("access_denied", "user_cancelled", "auth_flow_canceled"):
            raise Issue("cancelled")
        if error in ("invalid_client", "unauthorized_client", "invalid_request"):
            raise Issue("registration")
        raise Issue("denied")
    raise Issue("reconnect")


def identity(reg, account, tenant):
    if not all(
        account.get(k) for k in ("home_account_id", "realm", "local_account_id")
    ):
        raise Issue("reconnect")
    return mail.key(
        reg.client,
        tenant,
        account["home_account_id"],
        account["local_account_id"],
    )


def interactive(reg):
    # A newly selected account starts with an empty MSAL cache. MSAL owns PKCE,
    # nonce, state and a temporary localhost receiver, separate from the planner.
    cache = msal.SerializableTokenCache()
    app = client(reg, cache)
    result = app.acquire_token_interactive(
        scopes=SCOPES.copy(), prompt="select_account", timeout=180, port=0
    )
    result_token(result, interactive=True)
    claims = result.get("id_token_claims") or {}
    tenant = str(claims.get("tid", "")).lower()
    if not GUID.fullmatch(tenant) or (tenant == CONSUMER and not reg.personal):
        raise Issue("denied")
    accounts = [
        a
        for a in app.get_accounts()
        if (a.get("realm") or "").lower() in (tenant, reg.audience)
        and a.get("local_account_id") == (claims.get("oid") or claims.get("sub"))
    ]
    if len(accounts) != 1:
        raise Issue("reconnect")
    account = accounts[0]
    scope = identity(reg, account, tenant)
    username = account.get("username") or claims.get("preferred_username") or ""
    if not username.isprintable() or not 1 <= len(username) <= 254:
        username = "Microsoft account · " + scope[:6]
    profile = dict(
        client=reg.client,
        audience=reg.audience,
        tenant=tenant,
        scope=scope,
        account=username,
        slot=secrets.token_hex(16),
    )
    return profile, vault.Secret(scope, cache.serialize())


def ensure(connection):
    reg = registration()
    if not reg or not reg.accepts(connection):
        raise Issue("registration")
    if not connection["durable"] and connection["slot"] not in vault.memory:
        raise Issue("session")
    return reg


def read(connection):
    try:
        return vault.load(connection)
    except Exception:
        raise Issue("locked" if connection["durable"] else "session") from None


def renew(connection, secret, *, force=False):
    """Return a private copy. Only the caller may publish it after a generation check."""
    reg = ensure(connection)
    cache = msal.SerializableTokenCache()
    try:
        cache.deserialize(secret.cache)
        tenant = connection["tenant"]
        app = client(reg, cache, tenant if tenant != CONSUMER else "")
        # MSAL also caches accounts under the authority alias used for login.
        # Both the concrete tenant and the account IDs are bound into the scope.
        accounts = [
            a
            for a in app.get_accounts()
            if (a.get("realm") or "").lower() in (tenant, reg.audience)
            and identity(reg, a, tenant) == connection["scope"] == secret.scope
        ]
        if len(accounts) != 1:
            raise Issue("reconnect")
        result = app.acquire_token_silent_with_error(
            SCOPES.copy(), account=accounts[0], force_refresh=force
        )
        token = result_token(result)
        claims = result.get("id_token_claims") or {}
        if (claims.get("tid") and claims["tid"].lower() != tenant) or (
            claims.get("oid") and claims["oid"] != accounts[0]["local_account_id"]
        ):
            raise Issue("reconnect")
        if cache.has_state_changed:
            secret = replace(secret, cache=cache.serialize())
        return token, secret
    except (RequestException, OSError):
        raise Issue("offline") from None
    except Issue:
        raise
    except Exception:
        raise Issue("reconnect") from None


def problem(box):
    profile = box.get("connection")
    if profile:
        try:
            ensure(profile)
        except Issue as exc:
            return exc.code
    return box.get("authorization", "")


def forget(box):
    for name in (
        "connection",
        "rules",
        "offering",
        "paused",
        "authorization",
        "syncIssue",
        "loginIssue",
        "aiEnabled",
        "morning",
    ):
        box.pop(name, None)


def queue_cleanup(box, slot):
    # An opaque storage handle can only be used by the deletion path.
    slots = box.setdefault("cleanup", [])
    if slot not in slots:
        slots.append(slot)


def retire(profile):
    if vault.discard(profile) and profile["durable"]:
        with store.db() as s:
            box = mail.workspace(s)
            box["cleanup"] = [k for k in box.get("cleanup", []) if k != profile["slot"]]


def cleanup():
    """One explicit retry, never an automatic loop of keychain prompts."""
    with gate:
        with store.db() as s:
            box = mail.workspace(s)
            active = box.get("connection", {})
            protected = active.get("slot") if active.get("durable") else None
            pending_slots = list(box.get("cleanup", []))
        failed = [k for k in pending_slots if k != protected and not vault.erase(k)]
        with store.db() as s:
            box = mail.workspace(s)
            box["cleanup"] = failed
        return not failed


def finish_login(attempt, reg):
    global pending
    try:
        profile, secret = interactive(reg)
        with gate:
            if pending != attempt:
                return
            if registration() != reg or updating():
                raise Issue("cancelled")
            with store.db() as s:
                old = mail.workspace(s).get("connection")
            same = old and old["scope"] == profile["scope"]
            preserved = False
            if same:
                try:
                    secret = replace(secret, key=read(old).key)
                    preserved = True
                except Issue:
                    pass
            profile["durable"], leftover = vault.save(profile["slot"], secret)
            try:
                with store.db() as s:
                    box = mail.workspace(s)
                    if not same:
                        mail.clear_sources(s, forget_ignored=True)
                        forget(box)
                    else:
                        box["generation"] += 1
                        for name in ("loginIssue", "authorization"):
                            box.pop(name, None)
                        box["resume"] = True
                        if not preserved:
                            for name in ("cursor", "progress", "rebuilding", "synced"):
                                box.pop(name, None)
                    box["connection"] = profile
                    if old and old["durable"]:
                        queue_cleanup(box, old["slot"])
                    if leftover:
                        queue_cleanup(box, profile["slot"])
            except Exception:
                vault.discard(profile)
                raise
            if old:
                retire(old)
            pending = None
            return
    except Issue as exc:
        issue = exc.code
    except (TimeoutError, msal.BrowserInteractionTimeoutError):
        issue = "cancelled"
    except (RequestException, OSError):
        issue = "offline"
    except (TypeError, ValueError):
        issue = "registration"
    except Exception:
        issue = "reconnect"
    with gate:
        if pending == attempt:
            pending = None
            if not updating():
                with store.db() as s:
                    mail.workspace(s)["loginIssue"] = issue


def updating():
    return releases.public()["status"] in ("downloading", "installing")


def begin(expected=""):
    global pending
    reg = registration()
    if not reg:
        raise Issue("registration")
    with gate:
        if pending is not None:
            raise Issue("busy")
        with store.db() as s:
            box = mail.workspace(s)
            if mail.binding(box) != expected:
                raise Issue("changed")
            box.pop("loginIssue", None)
            box["generation"] += 1
        # Local dialog identifier only. MSAL manages its own state and nonce.
        pending = secrets.token_hex(12)
        threading.Thread(
            target=finish_login,
            args=(pending, reg),
            daemon=True,
            name="Outlook sign-in",
        ).start()


def cancel(attempt):
    global pending
    with gate:
        if pending is None or pending != attempt:
            return False
        pending = None
        with store.db() as s:
            mail.workspace(s)["loginIssue"] = "cancelled"
        return True


def disconnect():
    global pending
    with gate:
        pending = None
        with store.db() as s:
            box = mail.workspace(s)
            connection = box.get("connection")
            mail.clear_sources(s, forget_ignored=True)
            forget(box)
            if connection and connection["durable"]:
                queue_cleanup(box, connection["slot"])
        if connection:
            retire(connection)
