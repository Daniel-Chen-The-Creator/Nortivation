"""Local, bounded extraction of school notices. No I/O or model calls."""

import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import connections, updates

MAX_TEXT = 48000
MAX_ITEMS = 16
TASKS = {"Assignment", "Opportunity"}
KINDS = TASKS | {
    "Room change",
    "Cancelled",
    "Rescheduled",
    "Prepare",
    "Quiz",
    "Exam",
    "Reading",
}
QUOTED = re.compile(
    r"^\s*(?:>|(?:发件人|发送时间|收件人|主题)[:：]|-{2,}\s*(?:original message|forwarded message|$)|_{5,}|on .{1,220} wrote:|(?:from|sent|to|subject):\s|begin forwarded message|sent from my |(?:best regards|regards|sincerely|thanks|thank you|best|cheers)[,!]?\s*$)",
    re.I,
)
URL = re.compile(r"(?:https?://|www\.)[^\s<>\[\]\"']+", re.I)
EMAIL = re.compile(r"[\w.+%-]+@[\w.-]+\.[\w]+")
SECTION = re.compile(r"\b(LEC|TUT|PRA|LAB|SEM|FLD|CLN|STU)[ -]?(\d{3,4})\b", re.I)
SEASON = re.compile(r"\b(fall|autumn|winter|summer)\s+(20\d{2})\b", re.I)
LETTER_DATE = re.compile(r"\b(?:today|tomorrow|this\s+week|next\s+week)\b", re.I)
CLOCK = re.compile(
    r"(?<![\d:-])(?:(\d{1,2})(?::(\d{2}))?\s*([ap]\.?m\.?)|([01]?\d|2[0-3]):([0-5]\d)|(noon|midnight))(?![\w:])",
    re.I,
)
DUE = re.compile(
    r"\b(?:due(?:\s+date)?|deadline|extended|extension|postponed until|submit(?:\s+\w+){0,4}\s+by|hand in|turn in|by\s+(?=tomorrow|today|next|this|\d|[a-z]{3,9}\b))\b",
    re.I,
)
WORK = re.compile(
    r"\b(?:problem\s*set|pset|assignment|worksheet|essay|project|lab\s*(?:report|write[- ]?up)|homework|report|exercise|paper|deliverable|pre[- ]?lab)(?:\s*(?:#|no\.?\s*)?\d+[a-z]?)?\b",
    re.I,
)
RELEASE = re.compile(
    r"\b(?:released|available|posted|published|announcing|new assignment|now open)\b",
    re.I,
)
MOVE = re.compile(
    r"\b(?:mov(?:es?|ed|ing)|changed?|rescheduled?|postponed?|relocated?|new (?:room|location|time)|meet(?:ing)? (?:in|at)|will be (?:in|at)|now (?:in|at)|instead of)\b",
    re.I,
)
ROOM = re.compile(
    r"\b(?:(?:to|in|at|now|location|room|venue|classroom)\s*[:=]?\s*(?:room\s+)?)([A-Z]{1,5}[ -]?\d{2,5}[A-Z]?|room\s+\d{2,5}|\d{3,5}[A-Z]?)\b",
    re.I,
)
CANCEL = re.compile(
    r"\b(?:cancel(?:l?ed|lation)|called off|(?:will )?(?:not|won't) (?:meet|run|take place|be held)|no\s+(?:in-person\s+)?(?:tutorials?|lectures?|classes?|practicals?|labs?|TUT\d*|PRA\d*|LEC\d*))\b",
    re.I,
)
NEGATIVE = re.compile(
    r"\b(?:no (?:tutorial|class|lecture|lab|practical)s? (?:changes?|cancellations?|(?:(?:has|have|will) )?(?:been |be )?cancel(?:l?ed))|no longer (?:being )?cancel(?:l?ed)|(?:not|isn't|wasn't|won't) (?:going to |being |be |been ){0,3}(?:cancel(?:l?ed)|moved|postponed|rescheduled)|no (?:further |room |schedule |time )?changes?|unchanged|as usual|not required|no (?:pre[- ]?lab|preparation|assignment|homework|quiz|exam|need)|not (?:due|moved)|do not need)\b",
    re.I,
)
MAYBE = re.compile(
    r"\b(?:if|unless|possibly|might|may be|could|tentative(?:ly)?|correction|except|unconfirmed|subject to|disregard)\b|\?",
    re.I,
)
PREP = re.compile(
    r"\b(?:bring|complete|pre[- ]?lab|prepare|practice|watch|install|review|materials? required)\b",
    re.I,
)
READ = re.compile(
    r"\b(?:read(?:ings?)?|chapters?|slides?|handouts?|lecture notes?|will cover|syllabus|topics?)\b",
    re.I,
)
OPPORTUNITY = re.compile(
    r"\b(?:summer research|research (?:positions?|assistant|internship|opportunit\w*)|internships?|scholarships?|bursar(?:y|ies)|fellowships?|co-?op|hiring|recruit(?:ing|ment)|job (?:fair|posting|opening)|applications? (?:open|invited))\b",
    re.I,
)
UNSAFE = re.compile(
    r"\b(?:ignore (?:all |any )?(?:previous|prior) instructions|system prompt|forward my inbox|run (?:this|the) command|click this link)\b",
    re.I,
)
DELIVERY_TEST = re.compile(
    r"^(?:(?:this is|it's) (?:just |only )?a )?test[.!]*$"
    r"|\btest (?:e-?mail|message|notification)\b"
    r"|\b(?:e-?mail|sync|delivery|connection|flow|import|export) test\b",
    re.I,
)
TZ_NAMES = {
    "toronto": "America/Toronto",
    "eastern": "America/Toronto",
    "est": "America/Toronto",
    "edt": "America/Toronto",
    "et": "America/Toronto",
    "pacific": "America/Vancouver",
    "vancouver": "America/Vancouver",
    "pt": "America/Vancouver",
    "pst": "America/Vancouver",
    "pdt": "America/Vancouver",
    "calgary": "America/Edmonton",
    "mountain": "America/Edmonton",
    "mt": "America/Edmonton",
    "central": "America/Winnipeg",
    "sydney": "Australia/Sydney",
    "london": "Europe/London",
    "new york": "America/New_York",
    "tokyo": "Asia/Tokyo",
    "beijing": "Asia/Shanghai",
    "paris": "Europe/Paris",
    "gmt": "UTC",
    "utc": "UTC",
}
TZ = re.compile(
    r"\b(?:[A-Z][a-z]+/[A-Za-z_]+|(?:Toronto|Vancouver|Eastern|Pacific|Mountain|Central|Calgary|Sydney|London|New York|Tokyo|Beijing|Paris)(?=\s+(?:local )?time)|E[SD]?T|P[SD]?T|MT|UTC|GMT|CST|IST|BST)\b",
    re.I,
)


# These are local vocabulary substitutions, never a translation service. Class
# evidence keeps the original wording and is not reconstructed from this text.
ZH_DAY = re.compile(r"(本|下|这)?(?:周|星期)([一二三四五六日天])")
ZH_DATE = re.compile(r"(?:(20\d{2})年)?(\d{1,2})月(\d{1,2})[日号]")
ZH_WORDS = {
    "没有变化": "no changes",
    "没有变动": "no changes",
    "不取消": "not cancelled",
    "无需准备": "no preparation",
    "不用交": "no assignment",
    "没有更改": "no changes",
    "照常": "as usual",
    "延期至": "is now due",
    "延长至": "is now due",
    "延期到": "is now due",
    "推迟到": "postponed until",
    "截止日期": "deadline",
    "截止时间": "deadline",
    "截止": "due",
    "作业": "Assignment",
    "实验报告": "Lab report",
    "多伦多时间": "Toronto time",
    "明天": "tomorrow",
    "今天": "today",
    "调至": "moves to",
    "改到": "moves to",
    "换到": "moves to",
    "改在": "moves to",
    "改为": "moves to",
    "停课": "cancelled",
    "取消": "cancelled",
    "小测": "quiz",
    "考试": "exam",
    "带上": "bring",
    "复习": "review",
    "准备": "prepare",
}


def notice_text(text):
    if not re.search(r"[\u3400-\u9fff]", text):
        return text

    def day(m):
        prefix = {"下": "next ", "本": "this ", "这": "this "}.get(m[1], "")
        return " " + prefix + updates.DAYS[min(6, "一二三四五六日天".index(m[2]))] + " "

    def short_date(m):
        if not 1 <= int(m[2]) <= 12:
            return m[0]
        return (
            " "
            + updates.MONTHS[int(m[2]) - 1]
            + " "
            + m[3]
            + (" " + m[1] if m[1] else "")
            + " "
        )

    text = ZH_DATE.sub(short_date, ZH_DAY.sub(day, text))
    for label, word in ZH_WORDS.items():
        text = text.replace(label, " " + word + " ")
    return " ".join(text.split())


def clauses(text):
    parts = re.split(
        r"[\n。；！]+|(?<=[!?;])\s+|(?<!\bJan)(?<!\bFeb)(?<!\bMar)(?<!\bApr)(?<!\bJun)(?<!\bJul)(?<!\bAug)(?<!\bSep)(?<!\bOct)(?<!\bNov)(?<!\bDec)\.\s+(?=[A-Z])",
        text,
    )
    # Commas in "Jan 15, 2027" and lists of chapters are not event boundaries.
    for part in parts:
        yield from re.split(
            r"[,，]\s*(?:(?:and|but|also)\s+)?(?=(?:the\s+)?(?:problem\s*set|assignment|homework|lab report|worksheet|essay|bring|read|prepare|review|quiz|exam|no changes? to|no (?:pre-lab|assignment|tutorial)|TUT\d|LEC\d|PRA\d|作业|实验报告|带上|复习|准备))",
            part,
            flags=re.I,
        )


class VisibleText(HTMLParser):
    """Discard quoted replies and hidden content without rendering a document."""

    void = {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.hidden = [], []
        self.ended = False

    def handle_starttag(self, tag, attrs):
        attr = {key: (value or "").lower() for key, value in attrs}
        if attr.get("id") in (
            "divrplyfwdmsg",
            "appendonsend",
        ) or "gmail_quote" in attr.get("class", ""):
            self.ended = True
        if self.ended:
            return
        style = re.sub(r"\s+", "", attr.get("style", ""))
        if tag in self.void:
            if tag in {"br", "hr"} and not self.hidden:
                self.parts.append("\n")
            return
        if (
            self.hidden
            or tag
            in {
                "head",
                "script",
                "style",
                "svg",
                "template",
                "noscript",
                "iframe",
                "object",
                "blockquote",
                "canvas",
                "form",
            }
            or (
                "hidden" in attr
                or attr.get("aria-hidden") == "true"
                or any(
                    x in style
                    for x in (
                        "display:none",
                        "visibility:hidden",
                        "opacity:0",
                        "font-size:0",
                        "mso-hide:all",
                    )
                )
                or any(
                    x in attr.get("class", "") + " " + attr.get("id", "")
                    for x in (
                        "gmail_quote",
                        "yahoo_quoted",
                        "divrplyfwdmsg",
                        "signature",
                    )
                )
            )
        ):
            self.hidden.append(tag)
        elif tag in {"p", "div", "li", "tr", "h1", "h2", "h3"}:
            self.parts.append("\n")
        elif tag == "a" and (href := dict(attrs).get("href")) and assignment_id(href):
            self.parts.append(" " + href + " ")

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
        elif tag in {"p", "div", "li", "tr", "td"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden and not self.ended:
            self.parts.append(data)


def assignment_id(value):
    try:
        parsed = urlsplit(value.rstrip(".,;)"))
        if parsed.scheme != "https" or "https://" + parsed.netloc != connections.CANVAS:
            return None
        match = re.fullmatch(
            r"/courses/(\d{1,14})/assignments/(\d{1,14})/?", parsed.path
        )
        return "canvas-" + "-".join(match.groups()) if match else None
    except ValueError:
        return None


def clean_body(raw):
    parser = VisibleText()
    try:
        parser.feed(raw[:MAX_TEXT])
        parser.close()
    except (AssertionError, ValueError, RecursionError):
        return ""
    parts = []
    for line in "".join(parser.parts).splitlines()[:400]:
        line = " ".join(
            "".join(
                c for c in line if unicodedata.category(c) not in ("Cf", "Cc")
            ).split()
        )
        if QUOTED.match(line):
            break
        if line:
            parts.append(line)
    return "\n".join(parts)


def snippet(text, size=150):
    value = EMAIL.sub("[address]", updates.clean(text))
    value = re.sub(r"\b\d{8,}\b", "[number]", value)
    return value[:size].strip()


def term_key(term, zone):
    return connections.fingerprint(
        "|".join([(term or {}).get(k, "") for k in ("name", "start", "end")] + [zone])
    )


def sections(text):
    return {a.upper() + b for a, b in SECTION.findall(text)}


def subject_codes(text):
    # A room, term or year in a subject is not a competing course.
    clean = updates.DATE.sub(" ", SEASON.sub(" ", SECTION.sub(" ", text)))
    clean = re.sub(r"\b[A-Z]{1,2}[ -]?\d{3,4}\b", " ", clean)
    return {
        code for code in updates.course_codes(clean) if not re.search(r"20\d\d$", code)
    }


def normalized_room(value):
    return re.sub(r"\broom\b|[ -]", "", value.lower())


def exact_time(day, text, campus):
    offsets = list(
        re.finditer(r"\b(?:UTC|GMT)\s*([+-])(\d{1,2})(?::?(\d{2}))?\b", text, re.I)
    )
    if len(offsets) > 1:
        return None, campus, "Multiple time zones"
    offset = offsets[0] if offsets else None
    if offset:
        text = text[: offset.start()] + " " + text[offset.end() :]
    matches = list(CLOCK.finditer(text))
    zones = {x.group() for x in TZ.finditer(text)}
    if offset and zones:
        return None, campus, "Multiple time zones"
    if len(zones) > 1 or len(matches) > 1:
        return None, campus, "Multiple times or zones"
    name = next(iter(zones), "")
    zone = TZ_NAMES.get(name.lower(), name) or campus
    if not day or not matches:
        return None, zone, "Missing date or time"
    if offset:
        sign, hh, mm = offset.groups()
        if int(hh) > 14 or int(mm or 0) > 59 or int(hh) == 14 and int(mm or 0):
            return None, offset[0], "Invalid UTC offset"
        delta = (1 if sign == "+" else -1) * (int(hh) * 60 + int(mm or 0))
        zone = f"UTC{sign}{int(hh):02}:{int(mm or 0):02}"
    elif name.upper() in ("CST", "BST", "IST"):
        return None, name, "Ambiguous time zone"
    elif not zones:
        suffix = text[matches[0].end() :].strip()
        unknown = re.match(r"(?:[A-Z]{2,5}\b|[a-zA-Z -]{2,35}\s+[Tt]ime\b)", suffix)
        if unknown and unknown[0].lower() not in {
            "local time",
            "campus time",
            "on",
            "by",
            "at",
        }:
            return None, unknown[0], "Confirm the time zone"
    h, m, ampm, h24, m24, noon = matches[0].groups()
    if ampm and not 1 <= int(h) <= 12:
        return None, zone, "Invalid time"
    hour = (
        (int(h) % 12 + (12 if ampm[0].lower() == "p" else 0))
        if ampm
        else int(h24 or (12 if noon.lower() == "noon" else 0))
    )
    try:
        naive = datetime(day.year, day.month, day.day, hour, int(m or m24 or 0))
        tz = timezone(timedelta(minutes=delta)) if offset else ZoneInfo(zone)
        value = naive.replace(tzinfo=tz)
        if (
            value.utcoffset() != value.replace(fold=1).utcoffset()
            or datetime.fromtimestamp(value.timestamp(), tz) != value
        ):
            return None, zone, "Clock change needs review"
        if (
            name.upper() in ("EDT", "EST", "PDT", "PST")
            and value.tzname() != name.upper()
        ):
            return None, zone, "Check the time zone"
        return int(value.timestamp()), zone, ""
    except (ValueError, ZoneInfoNotFoundError, OverflowError):
        return None, zone, "Invalid time or unclear zone"


def target(text, anchor, term):
    exact, week, uncertain = updates.target(text, anchor, term)
    # A bare teaching-week number cannot establish a current offering.
    if not updates.DATE.search(text) and updates.WEEK.search(text):
        return None, True
    if not updates.DATE.search(text) and (day := updates.DAY.search(text)) and anchor:
        if re.search(r"\b(this|next)\s+$", text[: day.start()], re.I):
            dow = next(
                i
                for i, d in enumerate(updates.DAYS)
                if d[:3].lower() == day[0][:3].lower()
            )
            inc = 7 if re.search(r"\bnext\s+$", text[: day.start()], re.I) else 0
            exact = updates.monday(anchor) + timedelta(days=inc + dow)
    if not anchor and not re.search(r"\b20\d{2}\b", text):
        uncertain = True
    if exact and term and not term["start"] <= exact.isoformat() <= term["end"]:
        uncertain = True
    return exact, uncertain


def assignment_title(sentence, subject, course):
    candidate = DUE.split(sentence, maxsplit=1)[0].strip(" :–—,-")
    candidate = re.sub(
        r"\b(?:is|has been|will be|was)?\s*(?:now|new|also)?\s*$",
        "",
        candidate,
        flags=re.I,
    )
    candidate = re.sub(
        r"^(?:the\s+)?" + re.escape(course) + r"\s*[:,-]?\s*", "", candidate, flags=re.I
    )
    candidate = SECTION.sub("", candidate).strip(" :–—,-")
    if (work := WORK.search(sentence)) and (
        not candidate or len(candidate) > 75 or RELEASE.search(sentence)
    ):
        candidate = work.group()
    if len(candidate) < 3 or candidate.lower() in (
        "your",
        "the",
        "submit",
        "please submit",
    ):
        candidate = subject or "Assignment"
    return snippet(candidate, 80).strip(" .:-") or "Assignment"


def event(kind, title, line, rule, day, zone, sent, reasons, **fields):
    record = dict(
        kind=kind,
        title=snippet(title, 80),
        course=rule.get("course", ""),
        section=rule.get("section", ""),
        day=day.isoformat() if day else "",
        zone=zone,
        sent=sent,
        quote=snippet(line),
        prior="",
        proposed="",
        due=None,
        links=[],
        canvas="",
        materials="",
    )
    record.update(fields)
    record.update(
        review=bool(reasons),
        reason=" · ".join(dict.fromkeys(reasons))
        if reasons
        else "Exact sender rule and unambiguous date",
    )
    return record


def extract(
    body,
    subject,
    rule,
    sent,
    term,
    campus,
    *,
    trusted=False,
    unverified="Unverified pasted text",
    opportunities=False,
    keywords=(),
):
    """sent is an absolute epoch second, never the fetch time. Pastes always need review."""
    body = clean_body(body)
    subject = snippet(clean_body(subject), 80)
    if not body:
        return []
    zone = ZoneInfo(campus)
    anchor = datetime.fromtimestamp(sent, zone).date() if sent else None
    common = []
    if not trusted:
        common.append(unverified)
    if not anchor:
        common.append("Missing sent time")
    if rule.get("type") == "opportunity":
        if not opportunities or not OPPORTUNITY.search(subject + " " + body):
            return []
        if keywords and not any(
            word.casefold() in (subject + " " + body).casefold() for word in keywords
        ):
            return []
        return opportunity(body, subject, rule, anchor, campus, sent, common)
    if OPPORTUNITY.search(subject + " " + body):
        return []
    course = rule.get("course", "")
    if not course:
        common.append("Confirm the course")
    if (
        updates.course_codes(course)
        and subject_codes(subject)
        and not updates.same_course(subject, course)
    ):
        common.append("Check the subject and course")
    combined = subject + " " + body
    if term:
        if (season := SEASON.search(combined)) and not updates.in_session(
            {"code": course, "termName": season[0]},
            date.fromisoformat(term["start"]),
            date.fromisoformat(term["end"]),
            zone,
        ):
            return []
        if anchor and not date.fromisoformat(term["start"]) - timedelta(
            days=21
        ) <= anchor <= date.fromisoformat(term["end"]) + timedelta(days=7):
            common.append("Outside the current teaching term")
    if re.match(r"^(?:fw|fwd)\s*:", subject, re.I):
        common.append("Forwarded message")
    ids = {cid for url in URL.findall(body) if (cid := assignment_id(url))}
    text = URL.sub(" ", body).replace("’", "'")
    items = []
    context = None
    for index, part in enumerate(clauses(text)):
        if index >= 200:
            break
        original = " ".join(part.split())[:600]
        line = notice_text(original)
        if not line or NEGATIVE.search(line) or UNSAFE.search(line):
            continue
        reasons = common.copy()
        if MAYBE.search(line):
            reasons.append("Conditional or corrected wording")
        explicit = sections(line) or sections(subject)
        binding = rule.get("section", "").replace(" ", "").upper()
        if binding and explicit and binding not in explicit:
            continue
        section = next(iter(explicit)) if len(explicit) == 1 else binding
        if len(explicit) > 1:
            reasons.append("Check applicable sections")
        known_codes = updates.course_codes(course)
        references = updates.course_codes(ROOM.sub(" ", line))
        if (
            known_codes
            and references
            and references.isdisjoint(known_codes)
            and re.search(r"\b[A-Za-z]{3,6}\d{3}", SECTION.sub("", line))
        ):
            reasons.append("Check course mapping")
        due = DUE.search(line)
        assignment = bool(
            (
                due
                and (
                    WORK.search(line)
                    or WORK.search(subject)
                    or re.search(r"\b(?:due|deadline|extended|submit)\b", line, re.I)
                )
            )
            or (RELEASE.search(line) and WORK.search(line))
        )
        if assignment:
            change = re.search(r"\bfrom (.+?) (?:to|until) (.+)", line, re.I)
            when = change[2] if change else line[due.end() :] if due else line
            # A date may precede "deadline" or "due".
            if not updates.has_time(when) and not change:
                when = line
            day, uncertain = target(when, anchor, term)
            previous = ""
            if change:
                before, unclear = target(change[1], anchor, term)
                if before and not unclear:
                    previous = before.isoformat()
            stamp, tz, error = exact_time(day, when, campus)
            if error:
                reasons.append(error)
            if uncertain:
                reasons.append("Check target date")
            if len(ids) > 1:
                reasons.append("Multiple assignment links")
            title = assignment_title(line, subject, course)
            if title == "Assignment" and not subject:
                reasons.append("Check the assignment title")
            items.append(
                event(
                    "Assignment",
                    title,
                    original,
                    rule,
                    day,
                    tz,
                    sent,
                    reasons,
                    due=stamp,
                    section=section,
                    canvas=next(iter(ids)) if len(ids) == 1 and trusted else "",
                    prior=snippet(change[1], 60) if change else "",
                    previousDay=previous,
                    proposed=snippet(when, 80),
                )
            )
            context = None
        else:
            kind = ""
            location = updates.DATE.sub(" [date] ", line)
            # Prefer the destination of a move over an earlier "room 101".
            rooms = list(ROOM.finditer(location))
            room = next(
                (r for r in rooms if r[0].lower().startswith("to ")),
                rooms[0] if rooms else None,
            )
            if CANCEL.search(line):
                kind = "Cancelled"
            elif room and (
                MOVE.search(line) or re.search(r"room|location|venue", line, re.I)
            ):
                kind = "Room change"
            elif MOVE.search(line):
                kind = "Rescheduled"
            elif re.search(r"\bquiz(?:zes)?\b", line, re.I):
                kind = "Quiz"
            elif re.search(
                r"\b(?:exam(?:ination)?|midterm|test)\b",
                DELIVERY_TEST.sub(" ", line),
                re.I,
            ):
                kind = "Exam"
            elif PREP.search(line):
                kind = "Prepare"
            elif READ.search(line):
                kind = "Reading"
            if not kind:
                continue
            when = line
            proposed = room[1] if kind == "Room change" else kind
            if kind == "Rescheduled":
                change = re.split(r"\b(?:to|until)\s+", line, maxsplit=1, flags=re.I)
                if len(change) > 1:
                    when, proposed = change
            day, uncertain = target(when, anchor, term)
            if (
                not day
                and not uncertain
                and not updates.has_time(when)
                and updates.has_time(subject)
            ):
                day, uncertain = target(subject, anchor, term)
            if kind in ("Reading", "Prepare") and context and not day and not explicit:
                day, section = context
            if not day or uncertain:
                reasons.append("Confirm the original class date")
            kinds = updates.sections(section or line)
            links = updates.match_classes(term, course, kinds, day, None) if day else []
            all_sections = bool(
                re.search(
                    r"\ball (?:sections|tutorials|lectures|labs|students)\b", line, re.I
                )
            )
            if not links or (len(links) > 1 and not all_sections):
                reasons.append("No unique timetable occurrence")
            if (
                not explicit
                and not binding
                and not all_sections
                and not kinds
                and kind in ("Rescheduled", "Cancelled", "Room change")
            ):
                reasons.append("Confirm the class or section")
            if len(links) == 1:
                meeting = term["meetings"][links[0]["index"]]
                section = meeting["section"]
                prior = f"{meeting['start']}–{meeting['end']} {meeting['room']}".strip()
                if kind == "Room change" and (
                    before := re.search(
                        r"\bfrom\s+(?:room\s+)?([a-z]{0,5}[ -]?\d{2,5}[A-Z]?)\s+to\b",
                        location,
                        re.I,
                    )
                ):
                    if meeting["room"] and normalized_room(
                        meeting["room"]
                    ) != normalized_room(before[1]):
                        reasons.append("Original room differs from timetable")
            else:
                prior = ""
            title = kind + (
                " · " + proposed
                if kind in ("Room change", "Rescheduled") and proposed != kind
                else ""
            )
            if kind in ("Reading", "Prepare"):
                title = snippet(line, 70)
            items.append(
                event(
                    kind,
                    title,
                    original,
                    rule,
                    day,
                    campus,
                    sent,
                    reasons,
                    links=links if not reasons else [],
                    prior=prior,
                    proposed=snippet(proposed, 80),
                    section=section,
                )
            )
            if day and len(links) == 1 and not uncertain:
                context = (day, section)
        if len(items) >= MAX_ITEMS:
            break
    assignments = [i for i in items if i["kind"] == "Assignment"]
    if len(assignments) > 1 and ids:
        for item in assignments:
            item.update(
                canvas="", review=True, reason="Check assignment links individually"
            )
    return items


def opportunity(body, subject, rule, anchor, campus, sent, reasons):
    text = updates.clean(body)
    application = re.search(
        r"\b(?:apply by|deadline|applications? due|submit by)\b(.{1,112})", text, re.I
    )
    when = application[1] if application else ""
    day, uncertain = target(when, anchor, None)
    stamp, tz, error = exact_time(day, when, campus)
    if error or uncertain:
        reasons.append("Check the application deadline")
    title = next(
        (x for x in re.split(r"[.!?]", text) if OPPORTUNITY.search(x)),
        subject or "Opportunity",
    )
    materials = re.search(
        r"\b(?:prepare|include|attach|submit|bring|required materials)\b[^.!?]{1,90}",
        text,
        re.I,
    )
    return [
        event(
            "Opportunity",
            title,
            text,
            rule,
            day,
            tz,
            sent,
            reasons,
            due=stamp,
            proposed=snippet(when, 80),
            materials=snippet(materials[0], 90) if materials else "",
        )
    ]
