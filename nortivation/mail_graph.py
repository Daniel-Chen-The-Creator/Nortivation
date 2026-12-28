"""Read-only Graph v1.0. No persistent HTTP cache, links from message text or redirects."""

import json
import re
from datetime import datetime, timezone
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

import httpx

from . import connections, updates
from . import mail_extract as extract
from . import mail_store as mail
from .retry import retry_after

ROOT = "https://graph.microsoft.com/v1.0/me"
INBOX = ROOT + "/mailFolders/inbox/messages/delta"
META = "id,from,sender,subject,receivedDateTime,sentDateTime,changeKey,lastModifiedDateTime"
MESSAGE_ID = re.compile(r"[a-zA-Z0-9_+=/-]{1,1024}")
WEB_HOSTS = {"outlook.office.com", "outlook.office365.com", "outlook.live.com"}
MAX_RESULTS = 5000
MAX_METADATA = 2_000_000
MAX_MESSAGE = 320_000
MAX_BYTES = 16_000_000
MAX_PAGES = 100


class Failure(Exception):
    def __init__(self, code, after=0):
        super().__init__(code)
        self.code, self.after = code, after


def safe_parts(value):
    if (
        isinstance(value, str)
        and len(value) <= 16384
        and value.startswith("https://")
        and value.isascii()
        and value.isprintable()
        and not re.search(r"[\\#\s]|%(?:0[ad]|00|5c)", value, re.I)
    ):
        try:
            return urlsplit(value)
        except ValueError:
            pass
    return None


def continuation(value, final):
    parts = safe_parts(value)
    if (
        not parts
        or parts.netloc.lower() != "graph.microsoft.com"
        or parts.path.lower() != urlsplit(INBOX).path.lower()
        or not re.fullmatch(
            r"(?:\$|%24)" + ("deltatoken" if final else "skiptoken") + r"=[^&]+",
            parts.query,
            re.I,
        )
    ):
        raise Failure("unsafe")
    return value


def original(value):
    parts = safe_parts(value)
    if not parts or parts.netloc.lower() not in WEB_HOSTS or len(value) > 4096:
        return ""
    query = {k.casefold(): v for k, v in parse_qsl(parts.query, keep_blank_values=True)}
    if (
        parts.path.lower() in ("/owa", "/owa/")
        and MESSAGE_ID.fullmatch(query.get("itemid", ""))
        and query.keys() <= {"itemid", "exvsurl", "viewmodel", "ispopout"}
        and query.get("viewmodel", "ReadMessageItem").lower() == "readmessageitem"
    ):
        return value
    if re.fullmatch(
        r"/mail/(?:\d+/)?(?:inbox/)?(?:id|deeplink/read)/[a-z0-9+=_%~-]+/?",
        parts.path,
        re.I,
    ) and query.keys() <= {"exvsurl", "ispopout"}:
        return value
    return ""


def initial(since):
    utc = datetime.fromtimestamp(since, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (
        INBOX
        + "?"
        + urlencode(
            {"$filter": "receivedDateTime ge " + utc, "$select": META}, safe="$,:"
        )
    )


def timestamp(value):
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo and 1970 < stamp.year < 2100:
            return int(stamp.timestamp())
    except (TypeError, ValueError, OSError, OverflowError):
        pass
    return 0


def address(field):
    if isinstance(field, dict) and isinstance(field.get("emailAddress"), dict):
        value = field["emailAddress"].get("address")
        if connections.single_address(value):
            return value.lower()
    return ""


def match(meta, rules, since, now):
    # Display names, domain suffixes, subject keywords and Reply-To never confer trust.
    received = timestamp(meta.get("receivedDateTime"))
    sender = address(meta.get("from"))
    if not sender or not since <= received <= now + 300:
        return None
    if "sender" in meta and address(meta["sender"]) != sender:
        return None
    subject = meta.get("subject") or ""
    if not isinstance(subject, str) or len(subject) > 1000:
        return None
    return source_rule(sender, subject, rules)


def source_rule(sender, subject, rules):
    """Require a single exact sender match, optionally narrowed by subject."""
    sections = extract.sections(subject)
    codes = extract.subject_codes(subject)
    courses = []
    for rule in rules:
        if rule["sender"] != sender:
            continue
        if rule["type"] == "course":
            if extract.OPPORTUNITY.search(subject):
                continue
            if sections and rule["section"] and rule["section"] not in sections:
                continue
            mapped = updates.course_codes(rule["course"])
            if codes and mapped and mapped.isdisjoint(codes):
                continue
        courses.append(rule)
    if len(courses) > 1:
        kind = "opportunity" if extract.OPPORTUNITY.search(subject) else "course"
        courses = [r for r in courses if r["type"] == kind]
    return courses[0] if len(courses) == 1 else None


def transport():
    return httpx.Client(
        follow_redirects=False, trust_env=False, timeout=httpx.Timeout(20, connect=10)
    )


class Reader:
    """A round has one silent 401 retry and a hard budget across pages and bodies."""

    def __init__(self, client, job):
        self.client = client
        self.job = job
        self.refreshed = False
        self.remaining = MAX_BYTES
        self.token = job.authorize(force=False)

    def get(self, url, *, body=False):
        while True:
            self.job.check()
            try:
                with self.client.stream(
                    "GET",
                    url,
                    headers={
                        "Authorization": "Bearer " + self.token,
                        "Accept": "application/json",
                        "Accept-Encoding": "identity",
                        "Prefer": 'IdType="ImmutableId", '
                        + (
                            'outlook.body-content-type="text"'
                            if body
                            else "odata.maxpagesize=40"
                        ),
                    },
                    follow_redirects=False,
                ) as response:
                    if response.status_code != 401 or self.refreshed:
                        return self.decode(response, body)
            except httpx.HTTPError:
                raise Failure("offline") from None
            self.refreshed = True
            self.token = self.job.authorize(force=True)

    def decode(self, response, body):
        status = response.status_code
        if status == 401:
            raise Failure("reconnect")
        if status == 403:
            raise Failure("denied")
        if 300 <= status < 400:
            raise Failure("unsafe")
        if status == 429 or status >= 500 or status == 408:
            after = retry_after(response.headers.get("Retry-After"), self.job.clock())
            raise Failure("throttled" if status == 429 else "unavailable", after)
        if body and status in (404, 410):
            return None
        if status == 410:
            raise Failure("expired")
        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise Failure("invalid")
        maximum = MAX_MESSAGE if body else MAX_METADATA
        raw = bytearray()
        for part in response.iter_bytes(chunk_size=32768):
            self.remaining -= len(part)
            if len(raw) + len(part) > maximum:
                raise Failure("large")
            if self.remaining < 0:
                raise Failure("budget")
            raw.extend(part)
        try:
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise ValueError()
        except (ValueError, RecursionError):
            raise Failure("invalid") from None
        if status != 200:
            error = payload.get("error")
            if (
                not body
                and isinstance(error, dict)
                and str(error.get("code", "")).lower()
                in (
                    "syncstatenotfound",
                    "invaliddeltatoken",
                    "resyncrequired",
                )
            ):
                raise Failure("expired")
            raise Failure("invalid")
        return payload

    def page(self, url):
        result = self.get(url)
        values = result.get("value")
        final = "@odata.deltaLink" in result
        if (
            not isinstance(values, list)
            or any(not isinstance(m, dict) for m in values)
            or final == ("@odata.nextLink" in result)
        ):
            raise Failure("invalid")
        link = result["@odata.deltaLink" if final else "@odata.nextLink"]
        return values, continuation(link, final), final

    def message(self, meta, rule):
        # The identifier comes only from Graph metadata, never the sender or body.
        uid = meta["id"]
        if not MESSAGE_ID.fullmatch(uid):
            raise Failure("invalid")
        url = (
            ROOT
            + "/messages/"
            + quote(uid, safe="")
            + "?$select="
            + META
            + ",uniqueBody,webLink"
        )
        data = self.get(url, body=True)
        if data is None:
            return None
        if data.get("id") != uid:
            raise Failure("invalid")
        # Metadata can change between delta and the detail GET. Recheck it here.
        merged = {**meta, **data}
        job = self.job
        if match(merged, job.rules, job.since, job.now) != rule:
            return None
        section = data.get("uniqueBody")
        if not isinstance(section, dict):
            raise Failure("invalid")
        content = section.get("content")
        if not isinstance(content, str):
            raise Failure("invalid")
        if len(content) > extract.MAX_TEXT:
            raise Failure("large")
        try:
            rows = extract.extract(
                content,
                merged.get("subject") or "",
                rule,
                timestamp(merged.get("sentDateTime")) or None,
                job.term,
                job.zone,
                trusted=True,
                opportunities=job.settings.get("opportunities", False),
                keywords=job.settings.get("keywords", []),
            )
        except (ValueError, TypeError, OverflowError, RecursionError):
            raise Failure("invalid") from None
        link = original(data.get("webLink"))
        return dict(
            rows=rows,
            sender=rule["sender"],
            link=job.secret.seal("link", link) if rows and link else "",
            version=version(merged),
            modified=timestamp(merged.get("lastModifiedDateTime")),
        )

    def changes(self, values):
        job = self.job
        changes = []
        for meta in values:
            uid = meta.get("id")
            if not isinstance(uid, str) or not MESSAGE_ID.fullmatch(uid):
                raise Failure("invalid")
            message = mail.key(job.profile["scope"], uid)
            previous = job.messages.get(message)
            if "@removed" in meta:
                if previous:
                    changes.append((message, None))
                    job.messages.pop(message, None)
                continue
            modified = timestamp(meta.get("lastModifiedDateTime"))
            if previous and (
                version(meta) == previous["version"]
                or (modified and modified < previous["modified"])
            ):
                continue
            rule = match(meta, job.rules, job.since, job.now)
            if not rule:
                # Partial read-state deltas can omit the original fields. Absence
                # does not retract an already matched event.
                if previous and (
                    any(
                        field in meta and address(meta[field]) != previous["sender"]
                        for field in ("from", "sender")
                    )
                    or (
                        all(
                            field in meta
                            for field in ("from", "subject", "receivedDateTime")
                        )
                        and job.since
                        <= timestamp(meta["receivedDateTime"])
                        <= job.now + 300
                    )
                ):
                    changes.append((message, None))
                    job.messages.pop(message, None)
                continue
            detail = self.message(meta, rule)
            if detail:
                job.messages[message] = metadata(detail, job.now)
                changes.append((message, detail))
            elif previous:
                job.messages.pop(message, None)
                changes.append((message, None))
        return changes


def version(data):
    return mail.key(data.get("changeKey"), data.get("lastModifiedDateTime"))


def metadata(detail, stamp):
    return {k: detail[k] for k in ("sender", "modified", "version")} | {"at": stamp}
