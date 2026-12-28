"""No Outlook account, external resources or private data needed."""

import io
import unittest
from datetime import datetime, timezone
from email import policy
from email.message import EmailMessage
from unittest.mock import patch

from nortivation import mail_eml as eml

TEACHER = "ta@example.org"
RULE = dict(sender=TEACHER, course="CSC108", section="TUT0101", type="course")


def export(
    text="Assignment 1 is due tomorrow at 5 pm Toronto time.",
    *,
    sender="Course staff <ta@example.org>",
    subject="[CSC108H1] Assignment 1",
    sent="Mon, 11 Jan 2027 09:00:00 -0500",
    html=False,
):
    msg = EmailMessage(policy=policy.SMTP)
    msg["From"] = sender
    msg["Subject"] = subject
    if sent:
        msg["Date"] = sent
    msg.set_content(text, subtype="html" if html else "plain")
    return msg


def read(msg, *rules):
    raw = msg if isinstance(msg, bytes) else msg.as_bytes()
    return eml.read(io.BytesIO(raw), len(raw), rules, None, "America/Toronto")


class ExportedMail(unittest.TestCase):
    def test_flow_setup_messages_are_not_exams(self):
        for text in (
            "This is a test message from Power Automate.",
            "Test email",
            "This is just a test.",
            "OneDrive sync test",
            "test",
        ):
            with self.subTest(text=text):
                self.assertEqual(read(export(text)).status, "empty")
        mixed = read(export("Test email. Assignment 1 is due tomorrow at 5 pm."))
        self.assertEqual([row["kind"] for row in mixed.rows], ["Assignment"])
        for text in ("Term test on Jan 13.", "Test 1 is on Friday at 2 pm."):
            self.assertEqual([r["kind"] for r in read(export(text)).rows], ["Exam"])

    def test_bound_course_and_relative_date_in_source_time(self):
        plain = read(export())
        mapped = read(export(), RULE)
        self.assertEqual(plain.status, "matched")
        self.assertEqual(plain.rows[0]["course"], "CSC108")
        self.assertEqual(plain.digest, mapped.digest)
        (row,) = mapped.rows
        self.assertEqual(row["section"], "TUT0101")
        self.assertTrue(row["review"])
        self.assertIn("Unverified email file", row["reason"])
        deadline = datetime(2027, 1, 12, 22, tzinfo=timezone.utc)
        self.assertEqual(row["due"], int(deadline.timestamp()))
        self.assertNotIn(TEACHER, repr(mapped))

    def test_no_inferred_sender_trust_and_no_invented_clock(self):
        (row,) = read(export(subject="CSC108 or STA205", sent=None)).rows
        self.assertFalse(row["course"])
        self.assertIsNone(row["sent"])
        self.assertIsNone(row["due"])
        self.assertTrue(row["review"])
        ambiguous = export(sent="Mon, 11 Jan 2027 09:00:00 -0000")
        self.assertIsNone(read(ambiguous).rows[0]["sent"])

    def test_header_filter_runs_before_body(self):
        other = dict(RULE, section="TUT0201")
        with patch.object(eml, "body_part") as body:
            for msg in (
                export(sender='"ta@example.org" <unrelated@example.com>'),
                export(sender="ta@example.org.example.com"),
                export(subject="CSC108 TUT0102"),
                export(subject="MAT223"),
                export(),
            ):
                self.assertEqual(read(msg, RULE, other).status, "filtered")
            body.assert_not_called()
        item = read(export(subject="CSC108 TUT0201"), RULE, other)
        self.assertEqual(item.rows[0]["section"], "TUT0201")
        self.assertTrue(item.rows[0]["review"])

    def test_malformed_headers_and_sender_mismatch(self):
        msg = export()
        msg["Sender"] = "different@example.org"
        self.assertEqual(read(msg).status, "invalid")
        for raw in (
            b"From: a@example.org, b@example.org\n\nNo",
            b"From: ta@example.org\nFrom: b@example.org\n\nNo",
            b"From: ta@example.org\nSubject: a\nSubject: b\n\nNo",
            b"From: ta@example.org\nX-Long: " + b"a" * eml.MAX_HEADERS + b"\n\nHi",
            b"not mail",
            b"",
        ):
            self.assertEqual(read(raw).status, "invalid")

    def test_html_and_attached_content_cannot_create_extra_rows(self):
        msg = export(
            '<script>Assignment 9 due tomorrow.</script><img src="https://example.org/pixel">'
            '<p style="display:none">Assignment 3 due tomorrow.</p>'
            "<p>Problem Set 2 is due Jan 16 at 5 pm.</p>"
            "<blockquote>Assignment 7 due tomorrow.</blockquote>",
            html=True,
        )
        msg.add_attachment(export("Homework 8 due Friday at noon."))
        msg.add_attachment("Report 6 due tomorrow", filename="other.txt")
        with patch("socket.socket.connect", side_effect=AssertionError) as connect:
            result = read(msg)
            connect.assert_not_called()
        (row,) = result.rows
        self.assertEqual(row["title"], "Problem Set 2")
        self.assertNotIn("pixel", repr(result))
        self.assertNotIn("Homework 8", repr(result))

    def test_plain_preferred_and_protected_or_missing_body_skipped(self):
        msg = export()
        msg.add_alternative("<p>Homework 10 is due tomorrow.</p>", subtype="html")
        self.assertEqual(read(msg).rows[0]["title"], "Assignment 1")
        protected = export()
        protected.set_type("application/pkcs7-mime")
        self.assertEqual(read(protected).status, "invalid")
        manual = export()
        manual.add_header("Content-Disposition", "attachment", filename="memo.txt")
        self.assertEqual(read(manual).status, "invalid")
        attached = EmailMessage()
        attached["From"] = TEACHER
        attached.add_attachment(export())
        self.assertEqual(read(attached).status, "invalid")

    def test_limits_and_unknown_charset_are_per_file(self):
        self.assertEqual(read(export("a" * 48001)).status, "large")
        self.assertEqual(read(b"a" * (eml.MAX_FILE + 1)).status, "large")
        msg = export()
        msg.set_param("charset", "unknown-codec")
        self.assertEqual(read(msg).status, "invalid")
        with patch.object(eml, "MAX_PARTS", 2):
            parts = export()
            parts.add_attachment("unused", filename="other.txt")
            self.assertEqual(read(parts).status, "invalid")
        self.assertEqual(read(export("Nothing to report.")).status, "empty")

    def test_chinese_subject_and_body(self):
        msg = export("作业 2 延期至明天 17:00。", subject="CSC108 作业通知")
        result = read(msg)
        self.assertEqual(result.status, "matched")
        self.assertEqual(result.rows[0]["course"], "CSC108")
        self.assertTrue(result.rows[0]["review"])
