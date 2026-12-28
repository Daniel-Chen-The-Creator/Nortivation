"""A single, app-only morning digest. Only local item IDs enter the digest."""

from datetime import datetime
from zoneinfo import ZoneInfo

from . import mail_store as mail
from .insights import MORNING


def refresh(s, stamp, *, synced=False):
    box = mail.workspace(s)
    now = datetime.fromtimestamp(stamp, ZoneInfo(s["zone"]))
    day = now.date().isoformat()
    if box.get("daily", {}).get("date") != day or not box.get("morning", True):
        box.pop("daily", None)
    if (
        not box.get("morning", True)
        or not MORNING[0] <= now.hour < MORNING[1]
        or not box["items"]
        or box.get("daily")
    ):
        return
    profile = box.get("connection")
    # With an Inbox, wait for a completed incremental round on this wake.
    if profile and not synced:
        return
    sent = box.setdefault("digests", {})
    key = mail.key(profile["scope"] if profile else "paste", day)
    if key in sent:
        return
    groups = {"classes": [], "soon": [], "review": [], "opportunities": []}
    seen = set()
    for row in mail.listed(s):
        if row["state"] == "ignored" or s["tasks"].get(row["task"], {}).get("done"):
            continue
        if row["kind"] == "Opportunity":
            if (row["due"] or stamp) >= stamp:
                groups["opportunities"].append(row["id"])
        elif row["state"] in ("review", "conflict"):
            groups["review"].append(row["id"])
        elif any(link["day"] == day for link in row["links"]):
            groups["classes"].append(row["id"])
        elif row["due"] and 0 <= row["due"] - stamp <= 72 * 3600:
            if (row["task"] or row["id"]) not in seen:
                groups["soon"].append(row["id"])
                seen.add(row["task"] or row["id"])
    if not any(groups.values()):
        return
    box["daily"] = dict(groups=groups, date=day, at=stamp, read=False)
    sent[key] = stamp
    box["digests"] = {k: v for k, v in sent.items() if stamp - v < 3 * 86400}


def identifier(box, summary):
    slot = box.get("connection", {}).get("slot", "paste")
    return mail.key(slot, summary["date"], summary["at"])


def mark_read(box, uid):
    summary = box.get("daily")
    if not summary or not summary.get("groups") or uid != identifier(box, summary):
        return False
    summary["read"] = True
    return True


def visible(box, rows):
    summary = box.get("daily")
    if not summary or not summary.get("groups"):
        return None
    available = {row["id"] for row in rows if row["state"] != "ignored"}
    groups = {
        name: [uid for uid in ids if uid in available]
        for name, ids in summary["groups"].items()
    }
    if any(groups.values()):
        return dict(summary, id=identifier(box, summary), groups=groups)
    return None
