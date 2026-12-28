"""Private course-mail records. Use only inside the caller's SQLite transaction."""

import json
import re
import secrets
from datetime import datetime
from zoneinfo import ZoneInfo

from . import mail_extract as extract
from . import updates
from .connections import fingerprint

RETENTION = 30 * 86400


def key(*fields):
    return fingerprint(json.dumps(fields, sort_keys=True, separators=(",", ":")))


def workspace(s):
    box = s.outlook
    if not box:
        box.update(schema=1, items={}, messages={}, ignored={}, generation=0)
    return box


def binding(box):
    """Identify the account and revision the user saw, never the credential."""
    profile = box.get("connection")
    return key(profile["slot"], box["generation"]) if profile else ""


def offering(s):
    return key(s.get("term"), s["zone"])


def active_rules(box):
    settings = box.get("rules", {})
    return [
        r
        for r in settings.get("rules", [])
        if r["type"] == "course" or settings.get("opportunities")
    ]


def normal(text):
    text = extract.SECTION.sub("", text)
    return " ".join(re.findall(r"[^\W\d_]+|\d+", text.casefold()))


def item_key(scope, term, row):
    kind = row["kind"]
    if row["canvas"]:
        target = row["canvas"]
    elif kind in extract.TASKS or kind in ("Prepare", "Reading"):
        target = (normal(row["title"]), row["day"] or row["sent"])
    else:
        target = row["day"] or key(row["quote"], row["sent"])
    return key(
        scope,
        term,
        normal(row["course"]),
        row["section"].replace(" ", "").upper(),
        kind,
        target,
    )


def revisions(item):
    yield item["data"]
    for ref in item["refs"][:-1]:
        if "facts" in ref:
            yield ref["facts"]


def assignment_keys(scope, term, row):
    """Exact identifiers only. A dated extension also names the old exercise."""
    yield item_key(scope, term, row)
    if row.get("canvas") and row["day"]:
        yield item_key(scope, term, dict(row, canvas=""))
    if row.get("previousDay"):
        yield item_key(scope, term, dict(row, canvas="", day=row["previousDay"]))


def same_work(row):
    return (normal(row["course"]), row["section"], normal(row["title"]))


class EvidenceIndex:
    """Index active revisions once per page. Never link across accounts or terms."""

    def __init__(self, s, scope):
        self.scope = scope
        self.term = offering(s)
        self.items = workspace(s)["items"]
        self.retained = {
            alias: saved["id"]
            for saved in workspace(s).get("choices", {}).values()
            for alias in saved["aliases"]
        }
        self.keys = {}
        self.messages = {}
        for item in self.items.values():
            if item["scope"] == scope and item["term"] == self.term:
                self.track(item)

    def track(self, item, remove=False):
        if item["data"]["kind"] != "Assignment":
            return
        for row in revisions(item):
            for k in assignment_keys(self.scope, self.term, row):
                ids = self.keys.setdefault(k, set())
                if remove:
                    ids.discard(item["id"])
                else:
                    ids.add(item["id"])
        for ref in item["refs"]:
            ids = self.messages.setdefault(ref["message"], set())
            if remove:
                ids.discard(item["id"])
            else:
                ids.add(item["id"])

    def match(self, row, message, unique):
        primary = item_key(self.scope, self.term, row)
        if row["kind"] != "Assignment":
            return primary
        candidates = set()
        for k in assignment_keys(self.scope, self.term, row):
            candidates.update(self.keys.get(k, ()))
        if message and unique:
            for uid in self.messages.get(message, ()):
                if same_work(self.items[uid]["data"]) == same_work(row):
                    candidates.add(uid)
        if row["canvas"]:
            # A canonical identifier always beats a date or a similar title.
            compatible = set()
            for uid in candidates:
                anchors = {
                    r["canvas"] for r in revisions(self.items[uid]) if r["canvas"]
                }
                if row["canvas"] in anchors:
                    return uid
                if not anchors:
                    compatible.add(uid)
            candidates = compatible
        if len(candidates) == 1:
            return next(iter(candidates))
        if len(candidates) > 1:
            row.update(review=True, reason="Several assignments match this notice")
            return key("ambiguous", primary)
        return self.retained.get(primary, primary)


def record(
    s,
    rows,
    *,
    scope,
    message,
    stamp,
    version="",
    link="",
    modified=0,
    sender="",
    index=None,
):
    """Merge equivalent evidence independent of arrival order. link is sealed."""
    box = workspace(s)
    index = index or EvidenceIndex(s, scope)
    term = index.term
    added = []
    works = [same_work(r) for r in rows if r["kind"] == "Assignment"]
    changed = message if message in box["messages"] else ""
    for data in rows:
        row = data.copy()
        uid = index.match(row, changed, works.count(same_work(row)) == 1)
        if uid in box["ignored"] and uid not in box["items"]:
            continue
        # Content-free link survives moves, replays and changes in lookback.
        selected = box.get("adopted", {}).get(uid, "")
        item = box["items"].setdefault(
            uid,
            dict(
                id=uid,
                scope=scope,
                term=term,
                created=stamp,
                refs=[],
                task=selected if selected in s["tasks"] else "",
            ),
        )
        revision = key(
            row["quote"],
            row["due"],
            row["proposed"],
            row["day"],
            row["links"],
            row["canvas"],
        )
        source = dict(
            at=stamp,
            message=message,
            sender=sender,
            version=version,
            revision=revision,
            sent=row["sent"],
            modified=modified,
            quote=row["quote"],
            due=row["due"],
            proposed=row["proposed"],
            link=link,
        )
        refs = item["refs"]
        duplicate = next(
            (r for r in refs if r["message"] == message and r["revision"] == revision),
            None,
        )
        if duplicate:
            # Read state and server changeKey are not new coursework.
            duplicate["version"] = version
            if link:
                duplicate["link"] = link
        else:
            if refs:
                index.track(item, remove=True)
                # Only superseded revisions need their own normalized fields.
                refs[-1]["facts"] = item["data"]
            source["facts"] = {k: v for k, v in row.items() if k != "quote"}
            refs.append(source)
            refs.sort(
                key=lambda r: (
                    r["sent"] or 0,
                    r["modified"],
                    r["revision"],
                    r["message"],
                )
            )
            del refs[:-5]
            item["data"] = refs[-1].pop("facts")
            if refs[-1] is source and uid not in box["ignored"]:
                item["created"] = stamp
            index.track(item)
            if item["task"]:
                remember_choice(s, item)
        added.append(uid)
    return list(dict.fromkeys(added))


def remove_message(box, message, *, keep=(), index=None):
    """A move or deletion retracts evidence, never the user's task or history."""
    for uid, item in list(box["items"].items()):
        if uid in keep:
            continue
        refs = item["refs"]
        kept = [r for r in refs if r["message"] != message]
        if len(kept) == len(refs):
            continue
        if index:
            index.track(item, remove=True)
        if not kept:
            del box["items"][uid]
            continue
        if refs[-1] not in kept:
            item.pop("edit", None)
            item["data"] = kept[-1].pop("facts", item["data"])
            item["created"] = kept[-1].get("at", item["created"])
            item["data"].update(
                review=True,
                reason="Latest message is no longer in the Inbox",
                due=kept[-1]["due"],
                proposed=kept[-1]["proposed"],
                links=[],
            )
        item["refs"] = kept
        if index:
            index.track(item)
    box["messages"].pop(message, None)


def local_scope(scope):
    return scope == "paste" or scope.startswith("folder:")


def clear_sources(s, *, include_paste=False, forget_ignored=False):
    box = workspace(s)
    # A retry deadline belongs to the account, independent of the local rules.
    if (
        forget_ignored
        or not box.get("notBefore")
        or box.get("syncIssue") not in ("throttled", "unavailable")
    ):
        for name in ("retry", "notBefore", "attempts", "syncIssue"):
            box.pop(name, None)
    for uid, item in list(box["items"].items()):
        if include_paste or not local_scope(item["scope"]):
            del box["items"][uid]
    box["messages"] = {}
    if forget_ignored:
        box["ignored"] = {
            uid: v
            for uid, v in box["ignored"].items()
            if not include_paste and local_scope(v["scope"])
        }
    for name in (
        "cursor",
        "progress",
        "preview",
        "daily",
        "rebuilding",
        "synced",
        "started",
        "resume",
    ):
        box.pop(name, None)
    box["generation"] += 1


def purge(box, now):
    retained = set()
    for uid, item in list(box["items"].items()):
        if not item.get("task") or uid in box["ignored"]:
            if now - item["created"] >= RETENTION:
                del box["items"][uid]
                continue
            item["refs"] = [
                r
                for r in item["refs"]
                if now - r.get("at", item["created"]) < RETENTION
            ]
        else:
            retained.update(r["message"] for r in item["refs"])
    for uid, marker in list(box["ignored"].items()):
        # Keep a content-free tombstone through the maximum backfill window.
        if now - marker["at"] > RETENTION + 86400 and uid not in box["items"]:
            del box["ignored"][uid]
    for uid, meta in list(box["messages"].items()):
        if uid not in retained and now - meta["at"] > RETENTION + 86400:
            del box["messages"][uid]


class CanvasIndex:
    """One read-only lookup per snapshot, scoped to active Canvas offerings."""

    def __init__(self, s):
        self.term = offering(s)
        self.zone = ZoneInfo(s["zone"])
        term = s.get("term")
        ids = (
            {c["id"] for c in updates.timetable_courses(s)}
            if term and term["meetings"]
            else None
        )
        self.by_id = {}
        self.by_title = {}
        for task in s["tasks"].values():
            if task["source"] != "Canvas":
                continue
            cid = re.match(r"canvas-(\d+)-", task["id"])
            if ids is not None and (not cid or int(cid[1]) not in ids):
                continue
            remote = task.get("canvasDue", task.get("due"))
            day = self.day(remote)
            if term and day and not term["start"] <= day <= term["end"]:
                continue
            self.by_id[task["id"]] = task
            title = normal(task.get("canvasTitle", task["title"]))
            if day and title:
                self.by_title.setdefault((title, day), []).append(task)

    def day(self, stamp):
        return (
            datetime.fromtimestamp(stamp, self.zone).date().isoformat() if stamp else ""
        )

    def find(self, item):
        row = item["data"]
        if row["kind"] != "Assignment" or not row["course"]:
            return None
        section = extract.sections(row["section"])
        canonical = next((r["canvas"] for r in revisions(item) if r["canvas"]), "")
        if canonical:
            task = self.by_id.get(canonical)
            candidates = [task] if task else []
        else:
            # Only dates actually named in this chain of revisions count.
            candidates = []
            for r in revisions(item):
                title = normal(r["title"])
                for day in {self.day(r["due"]), r.get("previousDay")}:
                    for task in self.by_title.get((title, day), ()):
                        if task not in candidates:
                            candidates.append(task)
        matches = []
        for task in candidates:
            if not updates.same_course(row["course"], task["course"]):
                continue
            canonical = task.get("canvasTitle", task["title"])
            target = extract.sections(canonical + " " + task["course"])
            if not (target and section and target.isdisjoint(section)):
                matches.append(task)
        return matches[0] if len(matches) == 1 else None


def for_school(s, item, index):
    # Once an assignment has been adopted, the binding is to this Canvas account.
    # An identical course and task ID on a different account is a separate task.
    school = workspace(s).get("schools", {}).get(item["id"])
    if school and school != s.get("baseline"):
        return None
    chosen = s["tasks"].get(item["task"])
    if chosen and chosen["source"] == "Canvas" and school:
        return chosen
    return index.find(item)


def bind_school(s, item):
    workspace(s).setdefault("schools", {})[item["id"]] = s["baseline"]


def remember_choice(s, item):
    """Keep only opaque assignment keys when the user removes Inbox details."""
    box = workspace(s)
    tid = item["task"]
    box.setdefault("adopted", {})[item["id"]] = tid
    row = item["data"]
    if row["kind"] != "Assignment":
        return
    if s.get("baseline") and s["auth"].get("canvas"):
        box.setdefault("schools", {}).setdefault(item["id"], s["baseline"])
    choice = box.setdefault("choices", {}).setdefault(
        item["id"],
        dict(
            id=item["id"],
            term=item["term"],
            aliases=[],
            title=key(row["title"]),
            section=key(row["section"]) if row["section"] else "",
        ),
    )
    for facts in revisions(item):
        if facts["canvas"]:
            choice["canonical"] = key(facts["canvas"])
        alias = item_key(item["scope"], item["term"], facts)
        if alias not in choice["aliases"]:
            choice["aliases"].append(alias)
    choice["aliases"] = choice["aliases"][-12:]


def signature(item, match):
    return key(
        sorted({r["revision"] for r in item["refs"]}),
        (match["id"], match.get("canvasDue", match.get("due"))) if match else None,
    )


def resolve(s, item, index=None):
    """Re-evaluate provenance on access, including a later Canvas sync."""
    index = index or CanvasIndex(s)
    row = item["data"].copy()
    current = item["term"] == index.term
    match = for_school(s, item, index) if current else None
    edit = item.get("edit")
    approved = (
        edit
        and (
            edit["signature"] == signature(item, match)
            or (
                match
                and edit["signature"] == signature(item, None)
                and edit["fields"].get("due")
                == match.get("canvasDue", match.get("due"))
            )
        )
        and edit["term"] == index.term
    )
    if approved:
        row.update(edit["fields"])
    task = s["tasks"].get(item.get("task")) or match
    remote = match.get("canvasDue", match.get("due")) if match else None
    if item["id"] in workspace(s)["ignored"]:
        status = "ignored"
    elif not current and not approved and row["kind"] != "Opportunity":
        status = "review"
        row["reason"] = "Timetable or time zone changed"
    elif not approved and (
        (match and row["due"] and remote != row["due"])
        or (item["task"] and task and row["due"] and task.get("due") != row["due"])
        or len(
            {
                (r["due"], r["proposed"]) if not r["due"] else (r["due"], "")
                for r in item["refs"]
            }
        )
        > 1
        or item.get("edit")
    ):
        status = "conflict"
        row["reason"] = "Compare revisions and confirm the correct value"
    elif not approved and row["review"]:
        status = "review"
    elif item["task"] and task:
        status = "adopted"
    elif approved:
        status = "confirmed"
    else:
        status = "ready"
    if status in ("ignored", "review", "conflict"):
        row["links"] = []
    if approved:
        row["reason"] = "Confirmed locally"
    row.update(
        id=item["id"],
        version=key(
            signature(item, match),
            item.get("edit"),
            index.term,
            status,
            task["id"] if task else "",
            task.get("due") if task else None,
            (task["title"], task["course"]) if task else None,
        ),
        state=status,
        provider=(
            "Paste"
            if item["scope"] == "paste"
            else "OneDrive"
            if item["scope"].startswith("folder:")
            else "Outlook"
        ),
        task=task["id"] if task else "",
        canvasId=match["id"] if match else "",
        canvasDue=remote,
        editable=row["kind"] in extract.TASKS,
    )
    return row


def listed(s):
    if not workspace(s)["items"]:
        return []
    result = []
    index = CanvasIndex(s)
    for item in workspace(s)["items"].values():
        row = resolve(s, item, index)
        result.append(
            {
                k: row[k]
                for k in (
                    "id",
                    "version",
                    "kind",
                    "course",
                    "section",
                    "day",
                    "zone",
                    "due",
                    "title",
                    "provider",
                    "state",
                    "links",
                    "task",
                    "canvasId",
                    "editable",
                )
            }
        )
    return sorted(result, key=lambda x: (x["day"] or "9999", x["title"], x["id"]))


def rekey(s, old, new):
    for entry in [s["focus"].get("active"), *s["focus"]["history"]]:
        if entry and entry.get("task") == old:
            entry["task"] = new
    for plan in s.get("weekPlans", {}).values():
        for block in plan["slots"] + plan["missing"]:
            if block["task"] == old:
                block["task"] = new
    for alert in s["alerts"] + s["pending"]:
        if alert.get("task") == old:
            alert["task"] = new
            alert["key"] = new + alert["key"][len(old) :]
    for k, stamp in list(s["sent"].items()):
        if k.startswith(old + ":"):
            s["sent"].setdefault(new + k[len(old) :], stamp)
            del s["sent"][k]
    relink(s, old, new)


def relink(s, old, new):
    box = workspace(s)
    box["adopted"] = {
        k: new if v == old else v
        for k, v in box.get("adopted", {}).items()
        if new or v != old
    }
    if not new:
        box["choices"] = {
            k: v for k, v in box.get("choices", {}).items() if k in box["adopted"]
        }
        box["schools"] = {
            k: v for k, v in box.get("schools", {}).items() if k in box["adopted"]
        }
    for item in box["items"].values():
        if item["task"] == old:
            item["task"] = new


def preserve_picks(s, old, *, different=False):
    """Detach an adopted Canvas task when that remote row goes away."""
    for tid, task in old.items():
        if (
            task["source"] != "Canvas"
            or not task.get("mailPicked")
            or (tid in s["tasks"] and not different)
        ):
            continue
        new = secrets.token_hex(12)
        local = {
            k: v
            for k, v in task.items()
            if k
            not in (
                "url",
                "submissionStatus",
                "mailPicked",
                "canvasDue",
                "canvasTitle",
                "localTitle",
            )
        }
        local.update(
            id=new,
            source="local",
            url="",
            submitted=False,
            checked=task["done"],
            privateStudy=True,
            picksOnly=True,
            week=None,
        )
        s["tasks"][new] = local
        rekey(s, tid, new)


def retained_match(s, index, task, choice):
    """After evidence removal, use the task the student kept. Never recreate proof."""
    if choice["term"] != index.term or not task.get("due"):
        return None
    account = workspace(s).get("schools", {}).get(choice["id"])
    if account and account != s.get("baseline"):
        return None
    anchor = choice.get("canonical")
    if anchor:
        candidates = (t for tid, t in index.by_id.items() if key(tid) == anchor)
    else:
        candidates = index.by_title.get(
            (normal(task["title"]), index.day(task["due"])), []
        )
    matches = []
    for candidate in candidates:
        if not updates.same_course(task["course"], candidate["course"]):
            continue
        sections = extract.sections(candidate["course"] + " " + candidate["title"])
        if (
            sections
            and choice["section"]
            and choice["section"] not in {key(x) for x in sections}
        ):
            continue
        # No evidence is left to display a disagreement. Keep separate dates intact.
        if task["due"] == candidate.get("canvasDue", candidate.get("due")):
            matches.append(candidate)
    return matches[0] if len(matches) == 1 else None


def merge_pick(s, task, match, title):
    for name in ("estimatedHours", "weight", "priority", "block"):
        if task.get(name) is not None and name not in match:
            match[name] = task[name]
    match.setdefault("weekPicks", {}).update(task.get("weekPicks", {}))
    match["checked"] = task["checked"] or match["checked"]
    match["done"] = match["checked"] or match["submitted"]
    match["mailPicked"] = True
    if task.get("due") != match.get("due"):
        match["canvasDue"] = match["due"]
        match["due"] = task.get("due")
        match["privateStudy"] = True
    if key(task["title"]) != title:
        match["canvasTitle"] = match["title"]
        match["localTitle"] = task["title"]
        match["title"] = task["title"]
        match["privateStudy"] = True
    del s["tasks"][task["id"]]
    rekey(s, task["id"], match["id"])


def reconcile_picks(s, old, source_changed):
    """Keep one task and its timer if Canvas publishes after mail adoption."""
    if not hasattr(s, "outlook"):
        return
    preserve_picks(s, old, different=source_changed)
    if not s.outlook or not s.outlook.get("adopted"):
        return
    box = workspace(s)
    index = CanvasIndex(s)
    for item in box["items"].values():
        task = s["tasks"].get(item["task"])
        if not task or task["source"] != "local" or item["term"] != index.term:
            continue
        match = for_school(s, item, index)
        if not match or match.get("mailPicked"):
            continue
        bind_school(s, item)
        edit = item.get("edit")
        if (
            edit
            and edit["signature"] == signature(item, None)
            and edit["fields"].get("due") == match.get("due")
        ):
            edit["signature"] = signature(item, match)
        merge_pick(s, task, match, key(item["data"]["title"]))
    for uid, choice in box.get("choices", {}).items():
        tid = box["adopted"].get(uid)
        task = s["tasks"].get(tid)
        if not task or task["source"] != "local" or choice["id"] in box["items"]:
            continue
        match = retained_match(s, index, task, choice)
        if match and not match.get("mailPicked"):
            box.setdefault("schools", {})[choice["id"]] = s["baseline"]
            merge_pick(s, task, match, choice["title"])
