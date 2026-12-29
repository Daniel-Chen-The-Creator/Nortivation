"""Local, explicitly reviewed course mail. No mailbox content in /api/state."""

import base64
import json
import secrets
import threading
import time
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from typing import Literal
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, StrictBool, ValidationError, model_validator

from . import connections as conn
from . import (
    flow_assist,
    flow_setup,
    mail_digest,
    mail_folder,
    mail_picker,
    mail_summary,
    mail_sync,
    updates,
)
from . import mail_auth as auth
from . import mail_extract as extract
from . import mail_graph as graph
from . import mail_store as mail
from .store import db, reminders
from .tasks import Task, WeekChoice, choose_in, save_in
from .timetable import Model


def local(request: Request):
    if (
        request.headers.get("origin") != conn.ORIGIN
        or request.headers.get("x-nortivation") != "1"
    ):
        raise HTTPException(403, "Open the local planner.")
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "Use the planner form.")
    limit = 240000 if request.url.path.endswith("/paste") else 32000
    if int(request.headers.get("content-length", "0")) > limit:
        raise HTTPException(413, "Shorten the message or settings.")


router = APIRouter(prefix="/api/outlook", dependencies=[Depends(local)])


def stamp():
    return int(time.time())


class Workspace(Model):
    # Paste-only profiles have no account binding.
    binding: str = Field(default="", max_length=24)


class Connect(Workspace):
    consent: Literal[True]


class Target(Model):
    id: str = Field(pattern=r"^[0-9a-f]{24}$")


class Account(Model):
    binding: str = Field(pattern=r"^[0-9a-f]{24}$")


class Source(Model):
    sender: str = Field(min_length=3, max_length=254)
    course: str = Field(min_length=1, max_length=60)
    section: str = Field(default="", max_length=50)
    type: Literal["course", "opportunity"] = "course"

    @model_validator(mode="after")
    def exact_sender(self):
        if not conn.single_address(self.sender) or not self.course.isprintable():
            raise ValueError("Use the full address and a short course or source name.")
        if self.section and not extract.SECTION.fullmatch(self.section):
            raise ValueError("Use an exact section.")
        self.sender = self.sender.lower()
        self.section = self.section.replace(" ", "").replace("-", "").upper()
        if self.type == "opportunity" and self.section:
            raise ValueError("Opportunities have no class section.")
        return self


class Settings(Account):
    days: Literal[1, 7, 30] = 7
    rules: list[Source] = Field(max_length=40)
    opportunities: bool = False
    morning: bool = True
    keywords: list[str] = Field(default_factory=list, max_length=20)
    rebuild: bool = False


class Pause(Account):
    paused: bool


class FolderTarget(Model):
    version: str = Field(max_length=24)


class FolderSettings(FolderTarget):
    selection: str = Field(default="", max_length=24)
    confirm: Literal[True]
    rules: list[Source] = Field(default_factory=list, max_length=40)


class FolderAction(FolderTarget):
    action: Literal["pause", "resume", "sync", "disconnect"]
    confirm: bool = False


class FlowStart(FolderTarget):
    selection: str = Field(pattern=r"^[0-9a-f]{24}$")
    cloudPath: str = Field(min_length=2, max_length=350)
    senders: list[str] = Field(max_length=40)
    scope: Literal["selected", "all"]
    confirm: StrictBool
    confirmAll: StrictBool = False

    @model_validator(mode="after")
    def validate_scope(self):
        if not self.confirm or self.confirmAll != (self.scope == "all"):
            raise ValueError
        self.senders = flow_setup.addresses(self.senders, self.confirmAll)
        return self


class Clear(Workspace):
    folderVersion: str = Field(default="", max_length=24)


FLOW_FILES = Path(__file__).resolve().parent.parent / "integrations" / "power-automate"


@router.post("/power-automate")
def power_automate(data: Model):
    """Send only bundled public resources. Sender and path edits stay in the browser."""
    try:
        standard = (FLOW_FILES / "Nortivation-Outlook-OneDrive.zip").read_bytes()
        solution = (
            FLOW_FILES / "Nortivation-Outlook-OneDrive-Solution.zip"
        ).read_bytes()
        tool = (FLOW_FILES / "Nortivation-Power-Automate.html").read_text(
            encoding="utf-8"
        )
        with ZipFile(BytesIO(standard)) as archive:
            legacy = {
                name: json.loads(archive.read(name)) for name in archive.namelist()
            }
        return {
            "legacy": legacy,
            "standard": base64.b64encode(standard).decode("ascii"),
            "solution": base64.b64encode(solution).decode("ascii"),
            "tool": tool,
        }
    except (OSError, BadZipFile, ValueError):
        raise HTTPException(
            503, "Power Automate files unavailable. Reinstall Nortivation."
        ) from None


def check_folder(box, version, *, required=True):
    if version != mail_folder.revision(box) or (required and not box.get("folder")):
        raise HTTPException(409, "Folder settings changed. Reopen Settings.")


_picker_lock = threading.Lock()
_selection = None


@router.post("/folder/pick")
def pick_folder(data: FolderTarget):
    return choose_folder(data, assistant=False)


@router.post("/power-automate/pick")
def pick_flow_folder(data: FolderTarget):
    """Suggest a cloud name only after an explicit request to set up a flow."""
    return choose_folder(data, assistant=True)


def choose_folder(data, *, assistant):
    global _selection
    with db() as s:
        box = mail.workspace(s)
        check_folder(box, data.version, required=False)
        existing = box.get("folder") if assistant else None
    try:
        if existing:
            selected = {key: existing[key] for key in ("path", "identity")}
            mail_folder.verify(selected)
        else:
            chosen = mail_picker.choose()
            if not chosen:
                return None
            selected = mail_folder.location(chosen)
        if assistant:
            hint = flow_setup.suggest(Path(selected["path"]))
    except flow_setup.InvalidFolder:
        raise HTTPException(
            422, "Choose a private subfolder in your school OneDrive."
        ) from None
    except mail_picker.Unavailable:
        raise HTTPException(
            409, "Finish the open folder dialog or restart the installed desktop app."
        ) from None
    except (OSError, RuntimeError, ValueError, mail_folder.Issue):
        raise HTTPException(
            409, "Choose an available local folder in your synced OneDrive."
        ) from None
    with db() as s:
        check_folder(mail.workspace(s), data.version, required=False)
    token = secrets.token_hex(12)
    with _picker_lock:
        _selection = (token, data.version, time.monotonic() + 600, selected, assistant)
    result = {"selection": token, "name": mail_folder.label(selected)}
    if assistant:
        result.update(cloudPath=hint, existing=bool(existing))
    return result


def take_selection(data, *, assistant=False):
    global _selection
    with _picker_lock:
        if _selection:
            token, version, until, selected, purpose = _selection
            if (
                token == data.selection
                and version == data.version
                and purpose == assistant
                and time.monotonic() < until
            ):
                _selection = None
                return selected
    raise HTTPException(409, "Choose the folder again to confirm this selection.")


def flow_folder_current(version):
    # Sign-in can take minutes. Never upload for a stale folder selection.
    with db() as s:
        box = mail.workspace(s)
        if mail_folder.revision(box) != version or not box.get("folder"):
            return False
        directory = box["folder"]
    try:
        mail_folder.verify(directory)
    except (OSError, mail_folder.Issue):
        return False
    return True


@router.post("/power-automate/start")
def start_flow(data: FlowStart):
    selected = take_selection(data, assistant=True)
    try:
        mail_folder.verify(selected)
        dest = flow_setup.target(Path(selected["path"]), data.cloudPath)
    except (flow_setup.InvalidFolder, OSError, mail_folder.Issue):
        raise HTTPException(409, "Choose the same OneDrive folder again.") from None
    try:
        package = flow_setup.package(FLOW_FILES, dest, data.senders)
    except (OSError, ValueError, BadZipFile):
        raise HTTPException(
            503, "Reinstall Nortivation to restore its flow template."
        ) from None
    try:
        session = flow_assist.reserve()
    except flow_assist.Busy:
        raise HTTPException(
            409, "Finish or close the open setup window first."
        ) from None
    try:
        with db() as s:
            box = mail.workspace(s)
            check_folder(box, data.version, required=False)
            if not box.get("folder"):
                mail_folder.configure(box, selected, [])
            # Never replace an existing folder, its rules, pause state or evidence.
            version = mail_folder.revision(box)
        mail_folder.wake.set()
        session.start(version, package, flow_folder_current)
    except Exception:
        session.close()
        session.done.set()
        raise
    # If the managed browser is unavailable, the same package can be saved
    # manually. It lives only in this private, no-store setup response.
    return dict(
        **session.view(),
        version=version,
        fallback=base64.b64encode(package).decode("ascii"),
    )


def flow_session(data):
    session = flow_assist.current()
    if not session or session.id != data.id:
        raise HTTPException(409, "Setup has ended.")
    return session


@router.post("/power-automate/status")
def flow_status(data: Target):
    return flow_session(data).view()


@router.post("/power-automate/close")
def close_flow(data: Target):
    session = flow_session(data)
    session.close()
    return session.view()


@router.post("/folder/settings")
def folder_settings(data: FolderTarget):
    with db() as s:
        box = mail.workspace(s)
        check_folder(box, data.version)
        return {"rules": box["folder"]["rules"]}


@router.post("/folder/configure")
def configure_folder(data: FolderSettings):
    rules = [r.model_dump() for r in data.rules]
    if len({mail.key(row) for row in rules}) != len(rules):
        raise HTTPException(422, "Remove duplicate source rules.")
    if data.selection:
        selected = take_selection(data)
    else:
        with db() as s:
            box = mail.workspace(s)
            check_folder(box, data.version)
            selected = {k: box["folder"][k] for k in ("path", "identity")}
    try:
        mail_folder.verify(selected)
    except (OSError, mail_folder.Issue):
        raise HTTPException(409, "Choose the synced folder again.") from None
    with db() as s:
        box = mail.workspace(s)
        check_folder(box, data.version, required=False)
        mail_folder.configure(box, selected, rules)
    flow_assist.invalidate(data.version)
    mail_folder.wake.set()
    return True


@router.post("/folder/control")
def control_folder(data: FolderAction):
    with db() as s:
        box = mail.workspace(s)
        check_folder(box, data.version)
        if data.action == "disconnect":
            if not data.confirm:
                raise HTTPException(403, "Confirm removal of the folder connection.")
            mail_folder.forget(box)
        elif data.action == "sync":
            if box["folder"]["paused"]:
                raise HTTPException(409, "Resume folder checks first.")
            if mail_folder.lock.locked():
                return {"status": "busy"}
        else:
            mail_folder.pause(box, data.action == "pause")
    if data.action != "sync":
        flow_assist.invalidate(data.version)
    mail_folder.wake.set()
    return {"status": "requested"}


def bound(s, data):
    box = mail.workspace(s)
    if auth.pending or mail.binding(box) != data.binding:
        raise HTTPException(409, "Outlook changed. Reopen Settings to continue.")
    return box


@router.post("/connect")
def connect(data: Connect):
    try:
        auth.begin(data.binding)
    except auth.Issue as exc:
        if exc.code == "busy":
            raise HTTPException(409, "A sign-in is already open.") from None
        if exc.code == "changed":
            raise HTTPException(409, "Outlook changed. Reopen Settings.") from None
        raise HTTPException(409, "Set up a Microsoft desktop app ID first.") from None
    return True


@router.post("/cancel")
def cancel(data: Target):
    if not auth.cancel(data.id):
        raise HTTPException(409, "This sign-in has already ended.")
    return True


@router.post("/disconnect")
def disconnect(data: Account):
    with auth.gate:
        with db() as s:
            bound(s, data)
        auth.disconnect()
    return True


@router.post("/cleanup")
def cleanup():
    if not auth.cleanup():
        raise HTTPException(409, "Unlock system storage and retry cleanup.")
    return True


@router.post("/sources")
def sources(data: Account):
    with auth.gate, db() as s:
        box = bound(s, data)
        return dict(
            box.get("rules", dict(days=7, rules=[], opportunities=False, keywords=[])),
            morning=box.get("morning", True),
        )


@router.post("/configure")
def configure(data: Settings):
    if any(
        not word.isprintable() or not 1 <= len(word) <= 60 for word in data.keywords
    ):
        raise HTTPException(422, "Use up to 20 short, non-empty keywords.")
    settings = data.model_dump(exclude={"binding", "rebuild", "morning"})
    if len({mail.key(row) for row in settings["rules"]}) != len(settings["rules"]):
        raise HTTPException(422, "Remove duplicate source rules.")
    with auth.gate, db() as s:
        box = bound(s, data)
        if auth.problem(box):
            raise HTTPException(409, "Reconnect Outlook before changing sources.")
        if (
            data.rebuild
            or settings != box.get("rules")
            or box.get("offering") != mail.offering(s)
        ):
            mail.clear_sources(s)
            box["rules"] = settings
            box["offering"] = mail.offering(s)
        box["morning"] = data.morning
        if not data.morning:
            box.pop("daily", None)
    mail_sync.wake.set()
    return True


@router.post("/pause")
def pause(data: Pause):
    with auth.gate, db() as s:
        box = bound(s, data)
        if data.paused != box.get("paused", False):
            box.update(paused=data.paused, generation=box["generation"] + 1)
            if not data.paused:
                box["resume"] = True
    mail_sync.wake.set()
    return True


@router.post("/sync")
def sync(data: Account):
    result = mail_sync.sync(manual=True, expected=data.binding, background=True)
    if result == "idle":
        raise HTTPException(
            409, "Outlook is not ready. Check authorization, sources or retry time."
        )
    return {"status": result}


def connection_view(s, box):
    config = auth.registration()
    profile = box.get("connection", {})
    rules = box.get("rules", {})
    job = mail_sync.active
    attempt = auth.pending
    return dict(
        configured=bool(config),
        personal=bool(config and config.personal),
        connected=bool(profile),
        account=profile.get("account", ""),
        binding=mail.binding(box),
        durable=profile.get("durable", False),
        signingIn=attempt is not None,
        signInId=attempt or "",
        authorization=auth.problem(box),
        loginIssue=box.get("loginIssue", ""),
        cleanupIssue=bool(box.get("cleanup")),
        paused=box.get("paused", False),
        days=rules.get("days", 7),
        sourceCount=len(mail.active_rules(box)),
        opportunities=rules.get("opportunities", False),
        sourcesChanged=bool(rules and box.get("offering") != mail.offering(s)),
        partial=bool(box.get("progress")),
        syncing=job is not None and job.binding == mail.binding(box),
        notBefore=box.get("notBefore", 0),
        waiting=box.get("notBefore", 0) > mail_sync.clock(),
        syncIssue=box.get("syncIssue", ""),
        synced=box.get("synced", 0),
        retry=box.get("retry", 0),
    )


class Paste(Model):
    body: str = Field(min_length=1, max_length=extract.MAX_TEXT)
    subject: str = Field(default="", max_length=200)
    course: str = Field(default="", max_length=60)
    section: str = Field(default="", max_length=50)
    sent: datetime | None = None
    type: Literal["course", "opportunity"] = "course"


class Action(Target):
    action: Literal["confirm", "ignore", "undo", "add"]
    week: date | None = None
    title: str = Field(default="", max_length=200)
    course: str = Field(default="", max_length=60)
    section: str = Field(default="", max_length=50)
    day: date | None = None
    due: datetime | None = None
    proposed: str = Field(default="", max_length=90)
    choice: Literal["", "canvas", "local"] = ""
    version: str = Field(default="", max_length=24)


def campus_time(value, zone):
    if not value:
        return None
    if not 1970 < value.year < 2100:
        raise HTTPException(422, "Choose a year between 1971 and 2099.")
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZoneInfo(zone))
        if value.utcoffset() != value.replace(fold=1).utcoffset():
            raise HTTPException(
                422, "This local time is skipped or repeated. Check the clock change."
            )
    return int(value.timestamp())


def find(s, uid):
    item = mail.workspace(s)["items"].get(uid)
    if not item:
        raise HTTPException(404, "This suggestion is no longer available.")
    return item


@router.post("/overview")
def overview():
    with db() as s:
        box = mail.workspace(s)
        now = stamp()
        mail.purge(box, now)
        mail_digest.refresh(s, now)
        status = connection_view(s, box)
        ai_enabled = mail_summary.enabled(s)
    # Rendering a large review list must not delay task and timer writes.
    rows = mail.listed(s)
    return dict(
        items=rows,
        folder=mail_folder.view(box),
        review=sum(r["state"] in ("review", "conflict") for r in rows),
        daily=mail_digest.visible(box, rows),
        aiEnabled=ai_enabled,
        **status,
    )


@router.post("/summary-settings")
def summary_settings(data: mail_summary.Preference):
    return mail_summary.toggle(data)


@router.post("/summary")
def summary(data: mail_summary.Request):
    return mail_summary.summarize(data)


@router.post("/read-brief")
def read_brief(data: Target):
    with db() as s:
        if not mail_digest.mark_read(mail.workspace(s), data.id):
            raise HTTPException(409, "The morning brief changed. Reopen Notifications.")
    return True


@router.post("/paste")
def paste(data: Paste):
    with db() as s:
        zone = s["zone"]
        term = s.get("term")
        context = mail.offering(s)
    sent = campus_time(data.sent, zone)
    rule = dict(
        course=data.course or ("Opportunities" if data.type == "opportunity" else ""),
        section=data.section,
        type=data.type,
    )
    rows = extract.extract(
        data.body,
        data.subject,
        rule,
        sent,
        term,
        zone,
        trusted=False,
        opportunities=data.type == "opportunity",
    )
    if not rows:
        return {"ids": []}
    with db() as s:
        if mail.offering(s) != context:
            raise HTTPException(
                409, "Your timetable changed. Review the new dates first."
            )
        ids = mail.record(
            s,
            rows,
            scope="paste",
            message=mail.key("paste", rule, sent, rows),
            stamp=stamp(),
        )
    return {"ids": ids}


@router.post("/detail")
def detail(data: Target):
    with db() as s:
        item = find(s, data.id)
        row = mail.resolve(s, item)
        task = s["tasks"].get(item["task"])
        if task and task["source"] == "local":
            row.update(
                plannerDue=task["due"],
                plannerTitle=task["title"],
                plannerCourse=task["course"],
            )
        row["evidence"] = [
            {k: r.get(k) for k in ("sent", "quote", "proposed", "due", "sender")}
            for r in reversed(item["refs"])
        ]
        row["canUndo"] = bool(item.get("edit") or row["state"] == "ignored")
        row.pop("canvas", None)
        profile = s.outlook.get("connection")
        refs = [r.get("link") for r in reversed(item["refs"])]
        bound_to_account = profile and profile["scope"] == item["scope"]
        generation = mail.binding(s.outlook)
    if bound_to_account and any(refs):
        with auth.gate:
            with db() as s:
                if mail.binding(mail.workspace(s)) != generation:
                    raise HTTPException(409, "Reopen this item in Review.")
            try:
                secret = auth.read(profile)
            except auth.Issue:
                return row
            for evidence, sealed in zip(row["evidence"], refs):
                if sealed:
                    try:
                        evidence["link"] = graph.original(secret.unseal("link", sealed))
                    except Exception:
                        continue
    return row


def reviewed_fields(task):
    return {
        k: task[k]
        for k in ("title", "course", "due", "canvasDue", "privateStudy")
        if k in task
    }


def remember_change(edit, task, before):
    after = reviewed_fields(task)
    if after != before:
        edit["applied"] = dict(task=task["id"], before=before, after=after)


def undo_confirmation(s, item):
    edit = item.pop("edit", {})
    change = edit.get("applied")
    if not change:
        return
    task = s["tasks"].get(change["task"])
    # Changes to the task or official deadline since the review take precedence.
    if task and reviewed_fields(task) == change["after"]:
        for k in change["after"].keys() - change["before"].keys():
            task.pop(k, None)
        task.update(change["before"])
        reminders(s)


def confirm(s, item, row, data):
    affected = None
    matched = s["tasks"].get(row["canvasId"])
    saved = s["tasks"].get(item["task"], {})
    if saved.get("source") != "local":
        saved = {}
    fields = dict(
        title=data.title or saved.get("title") or row["title"],
        course=data.course or saved.get("course") or row["course"],
        section=data.section if "section" in data.model_fields_set else row["section"],
        proposed=data.proposed or row["proposed"],
    )
    if not fields["course"]:
        raise HTTPException(422, "Confirm a course or source.")
    if not all(not value or value.isprintable() for value in fields.values()):
        raise HTTPException(422, "Use short single-line values.")
    if row["editable"]:
        due = (
            campus_time(data.due, s["zone"])
            if "due" in data.model_fields_set
            else row["due"]
        )
        if matched and due != row["canvasDue"] and not data.choice:
            raise HTTPException(409, "Choose which deadline to use in your planner.")
        if matched and data.choice == "canvas":
            due = row["canvasDue"]
        fields.update(
            due=due,
            day=datetime.fromtimestamp(due, ZoneInfo(s["zone"])).date().isoformat()
            if due
            else "",
            zone=s["zone"],
        )
        if (
            matched
            and data.choice
            and not item["task"]
            and any(matched.get("weekPicks", {}).values())
        ):
            # The student chose this Canvas task before the notice arrived.
            item["task"] = matched["id"]
            matched["mailPicked"] = True
            mail.bind_school(s, item)
            mail.remember_choice(s, item)
        if item["task"] and item["task"] in s["tasks"]:
            task = s["tasks"][item["task"]]
            affected = task, reviewed_fields(task)
            if task["source"] == "Canvas":
                apply_deadline(task, due)
            else:
                task.update(title=fields["title"], course=fields["course"], due=due)
            reminders(s)
    else:
        day = data.day or (date.fromisoformat(row["day"]) if row["day"] else None)
        term = s["term"]
        links = (
            updates.match_classes(
                term, fields["course"], updates.sections(fields["section"]), day, None
            )
            if day
            else []
        )
        if term and term.get("meetings"):
            if len(links) != 1:
                raise HTTPException(
                    422, "Choose one real class date and section from your timetable."
                )
            m = term["meetings"][links[0]["index"]]
            fields.update(
                prior=f"{m['start']}–{m['end']} {m['room']}".strip(),
                section=m["section"],
            )
        fields.update(links=links, day=day.isoformat() if day else "")
    item["edit"] = dict(
        fields=fields, signature=mail.signature(item, matched), term=mail.offering(s)
    )
    if affected:
        remember_change(item["edit"], *affected)


def apply_deadline(task, due):
    original = task.get("canvasDue", task["due"])
    if due == original:
        task.pop("canvasDue", None)
        if not task.get("localTitle"):
            task.pop("privateStudy", None)
    else:
        task.update(canvasDue=original, privateStudy=True)
    task["due"] = due


def adopt(s, item, row, week):
    if (
        not week
        or not row["editable"]
        or row["state"] not in ("ready", "confirmed", "adopted")
    ):
        raise HTTPException(409, "Review and confirm this item before choosing a week.")
    tid = row["task"]
    if not tid:
        try:
            data = Task(
                title=row["title"],
                course=row["course"],
                due=datetime.fromtimestamp(row["due"], ZoneInfo(s["zone"]))
                if row["due"]
                else None,
            )
        except (ValidationError, ValueError, OverflowError):
            raise HTTPException(
                422, "Edit the title, course or deadline before adding."
            ) from None
        tid = save_in(s, data, private=True)
    elif s["tasks"][tid]["source"] == "Canvas":
        task = s["tasks"][tid]
        task["mailPicked"] = True
        mail.bind_school(s, item)
        if item.get("edit"):
            before = reviewed_fields(task)
            apply_deadline(task, row["due"])
            remember_change(item["edit"], task, before)
    choose_in(s, WeekChoice(task=tid, week=week, selected=True))
    item["task"] = tid
    mail.remember_choice(s, item)
    reminders(s)
    return tid


@router.post("/action")
def action(data: Action):
    with db() as s:
        box = mail.workspace(s)
        item = find(s, data.id)
        row = mail.resolve(s, item)
        if data.version and data.version != row["version"]:
            raise HTTPException(
                409, "The sources changed. Reopen this item to review it."
            )
        if data.action == "ignore":
            box["ignored"][data.id] = dict(at=stamp(), scope=item["scope"])
        elif data.action == "undo":
            if not box["ignored"].pop(data.id, None):
                undo_confirmation(s, item)
        elif row["state"] == "ignored":
            raise HTTPException(409, "Restore this item before using it.")
        elif data.action == "confirm":
            confirm(s, item, row, data)
        else:
            return {"task": adopt(s, item, row, data.week)}
        return {"state": mail.resolve(s, item)["state"]}


@router.post("/clear")
def clear(data: Clear):
    with auth.gate, db() as s:
        box = bound(s, data)
        if box.get("folder") or data.folderVersion:
            check_folder(box, data.folderVersion, required=False)
        if box.get("folder"):
            mail_folder.pause(box, True, clear=True)
        mail.clear_sources(s, include_paste=True)
        if s.outlook.get("connection"):
            s.outlook["paused"] = True
    flow_assist.invalidate(data.folderVersion)
    mail_folder.wake.set()
    return True
