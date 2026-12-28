"""Generate the two public values allowed into an Outlook-enabled build."""

import json
from uuid import UUID


def write_registration(folder, env):
    client = env.get("NORTIVATION_BUILD_OUTLOOK_CLIENT_ID", "").strip().lower()
    personal = env.get("NORTIVATION_BUILD_OUTLOOK_PERSONAL", "")
    try:
        if client and (str(UUID(client)) != client or not UUID(client).int):
            raise ValueError
        if personal not in ("", "0", "1") or (not client and personal == "1"):
            raise ValueError
    except ValueError:
        raise ValueError(
            "Check the public Outlook application ID and supported account types."
        ) from None
    file = folder / "outlook-registration.json"
    file.write_text(
        json.dumps({"client": client, "personal": personal == "1"}), encoding="ascii"
    )
    return file
