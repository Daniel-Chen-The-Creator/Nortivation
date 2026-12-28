"""Protected Outlook cache. Never use a generic keyring or a plaintext backend."""

import json
import os
import re
import secrets
import sys
from dataclasses import asdict, dataclass, field

from cryptography.fernet import Fernet

from . import connections, store

SERVICE = "Nortivation Outlook"
memory = {}


@dataclass(frozen=True, repr=False)
class Secret:
    scope: str
    cache: str
    key: str = field(default_factory=lambda: Fernet.generate_key().decode())

    def seal(self, purpose, value):
        data = json.dumps([self.scope, purpose, value], separators=(",", ":"))
        return Fernet(self.key).encrypt(data.encode()).decode()

    def unseal(self, purpose, value):
        scope, name, result = json.loads(Fernet(self.key).decrypt(value.encode()))
        if scope != self.scope or name != purpose or not isinstance(result, str):
            raise ValueError("Invalid Outlook reference")
        return result


def path(slot):
    if not re.fullmatch(r"[a-f0-9]{32}", slot):
        raise ValueError("Invalid Outlook cache slot")
    return store.HOME / (".outlook-" + slot + ".bin")


def dpapi(file):
    from msal_extensions import FilePersistenceWithDataProtection

    return FilePersistenceWithDataProtection(str(file))


def native_write(slot, payload):
    file = path(slot)
    temporary = file.with_suffix(".bin." + secrets.token_hex(8))
    try:
        if sys.platform == "win32":
            dpapi(temporary).save(payload)
        elif sys.platform == "darwin":
            # Keep the potentially large token cache out of the Keychain item.
            vault = connections.mac_vault()
            master = vault.get_password(SERVICE, slot)
            if not master:
                master = Fernet.generate_key().decode()
                vault.set_password(SERVICE, slot, master)
            temporary.write_bytes(Fernet(master).encrypt(payload.encode()))
            temporary.chmod(0o600)
        else:
            raise OSError("No supported secure storage")
        os.replace(temporary, file)
    finally:
        temporary.unlink(missing_ok=True)


def native_read(slot):
    file = path(slot)
    if file.is_symlink() or file.stat().st_size > 2_000_000:
        raise ValueError("Invalid Outlook cache")
    if sys.platform == "win32":
        return dpapi(file).load()
    if sys.platform == "darwin":
        master = connections.mac_vault().get_password(SERVICE, slot)
        return Fernet(master).decrypt(file.read_bytes()).decode()
    raise OSError("No supported secure storage")


def native_delete(slot):
    file = path(slot)
    file.unlink(missing_ok=True)
    if sys.platform == "darwin":
        vault = connections.mac_vault()
        if vault.get_password(SERVICE, slot) is not None:
            vault.delete_password(SERVICE, slot)


def save(slot, secret, persist=True):
    """Return durability and whether a failed write needs manual cleanup."""
    memory[slot] = secret
    if persist:
        try:
            native_write(slot, json.dumps(asdict(secret)))
            return True, False
        except Exception:
            # No disk fallback. A failed refresh must not leave a usable older file.
            return False, not erase(slot)
    return False, False


def load(connection):
    slot = connection["slot"]
    secret = memory.get(slot)
    if secret is None and connection["durable"]:
        secret = Secret(**json.loads(native_read(slot)))
    if secret is None or secret.scope != connection["scope"]:
        raise ValueError("Missing Outlook cache")
    memory[slot] = secret
    return secret


def erase(slot):
    try:
        native_delete(slot)
    except Exception:
        return False
    return True


def discard(connection):
    slot = connection["slot"]
    memory.pop(slot, None)
    return not connection["durable"] or erase(slot)
