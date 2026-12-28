"""Review-only Outlook exports. No mailbox, attachment, URL or OS access."""

from dataclasses import dataclass
from email import policy
from email.message import EmailMessage
from email.parser import BytesHeaderParser, BytesParser
from email.utils import parsedate_to_datetime

from . import connections
from . import mail_extract as extract
from . import mail_graph as graph
from . import mail_store as mail

MAX_FILE = 8 * 1024 * 1024
MAX_HEADERS = 65_536
MAX_PARTS = 128


@dataclass(frozen=True)
class Result:
    status: str
    digest: str = ""
    rows: tuple = ()


def address(headers, name):
    fields = headers.get_all(name, [])
    if len(fields) == 1 and not fields[0].defects:
        addresses = fields[0].addresses
        if len(addresses) == 1:
            sender = addresses[0].addr_spec
            if connections.single_address(sender):
                return sender.lower()
    return ""


def sent_at(headers):
    dates = [v for k, v in headers.raw_items() if k.lower() == "date"]
    if len(dates) == 1:
        try:
            when = parsedate_to_datetime(" ".join(dates[0].split()))
            if when.utcoffset() is not None and 1970 < when.year < 2100:
                return int(when.timestamp())
        except (OverflowError, ValueError, TypeError, OSError):
            pass
    return None


def read_headers(stream):
    raw = bytearray()
    while len(raw) < MAX_HEADERS:
        line = stream.readline(MAX_HEADERS - len(raw))
        if not line:
            break
        raw.extend(line)
        if line in (b"\n", b"\r\n"):
            return BytesHeaderParser(policy=policy.default).parsebytes(bytes(raw))
    raise ValueError("Invalid header block")


def body_part(raw):
    count = 0

    def limited(**kwargs):
        nonlocal count
        count += 1
        if count > MAX_PARTS:
            raise ValueError("Too many MIME parts")
        return EmailMessage(**kwargs)

    message = BytesParser(_class=limited, policy=policy.default).parsebytes(raw)
    if message.defects or message.get_content_type() == "multipart/encrypted":
        return None
    part = message.get_body(preferencelist=("plain", "html"))
    if not part or part.is_attachment() or part.get_filename() is not None:
        return None
    if part.get_content_type() not in ("text/plain", "text/html"):
        return None
    body = part.get_content()
    if part.defects or not isinstance(body, str):
        return None
    return body.strip()


def read(stream, size, rules, term, zone):
    """Read headers before the body. Never turn local From headers into trusted evidence."""
    if not 0 < size <= MAX_FILE:
        return Result("large" if size else "invalid")
    try:
        headers = read_headers(stream)
        sender = address(headers, "from")
        if (
            headers.defects
            or not sender
            or ("sender" in headers and address(headers, "sender") != sender)
            or len(headers.get_all("subject", [])) > 1
        ):
            return Result("invalid")
        subject = " ".join(str(headers.get("subject", "")).split())[:1000]
        if rules:
            rule = graph.source_rule(sender, subject, rules)
            if not rule:
                return Result("filtered")
        else:
            codes = extract.subject_codes(subject)
            rule = {"type": "course", "course": codes.pop() if len(codes) == 1 else ""}
        sent = sent_at(headers)
        stream.seek(0)
        raw = stream.read(size + 1)
        if len(raw) != size:
            raise OSError("File changed")
        body = body_part(raw)
        if not body:
            return Result("invalid")
        if len(body) > extract.MAX_TEXT:
            return Result("large")
        rows = extract.extract(
            body,
            subject,
            rule,
            sent,
            term,
            zone,
            unverified="Unverified email file",
            opportunities=rule["type"] == "opportunity",
        )
        if not rows:
            return Result("empty")
        # No Message-ID, file name, sender, raw MIME or full text in the result.
        digest = mail.key(sender, subject, sent, body)
        return Result("matched", digest, tuple(rows))
    except OSError:
        raise
    except Exception:
        # A malformed MIME part must not abort other files or log personal content.
        return Result("invalid")
