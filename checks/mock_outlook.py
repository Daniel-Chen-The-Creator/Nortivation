"""Offline dependency replacements used only by browser checks, never packaged."""

import os
import runpy
import sys
from pathlib import Path
from unittest.mock import Mock, patch

import httpx


def main():
    if (
        os.getenv("PYTHON_DOTENV_DISABLED") != "1"
        or not os.getenv("NORTIVATION_HOME")
        or Path(os.environ["NORTIVATION_HOME"]) != Path.home() / "profile"
        or not (Path.home() / "browser-fixture").is_file()
    ):
        raise SystemExit("Use the isolated browser check.")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
    if (Path.home() / "quick-fixture").is_file():
        from nortivation import flow_assist, flow_setup, mail_picker

        home = Path.home()
        drive = home / "OneDrive-private@example.edu"
        choices = {
            "cancel": "",
            "other": str(home / "Unrecognized"),
            "school": str(drive / "Courses" / "收件箱"),
        }
        command = flow_assist.command

        def test_browser():
            if (home / "no-browser").exists():
                raise FileNotFoundError
            node, script, _ = command()
            return [node, script, str(Path(__file__).with_name("mock_portal.cjs"))]

        def choose():
            return choices[(home / "pick").read_text("utf-8")]

        with (
            patch.object(mail_picker, "choose", side_effect=choose),
            patch.object(flow_setup, "roots", return_value=[(drive, True)]),
            patch.object(flow_assist, "command", side_effect=test_browser),
        ):
            runpy.run_module("run", run_name="__main__")
        return
    if (Path.home() / "folder-fixture").exists():
        from nortivation import mail_picker

        inbox = Path.home() / "Nortivation-Inbox"
        with patch.object(
            mail_picker,
            "choose",
            side_effect=["", str(inbox), str(inbox.parent / "Other")],
        ):
            runpy.run_module("run", run_name="__main__")
        return

    from test_mail_auth import ACCOUNT, CLIENT, GRANT
    from test_mail_graph import DELTA, NOW, body, entry, page
    from test_mail_workflow import Rows, assignment

    from nortivation import (
        chatgpt,
        mail_auth,
        mail_graph,
        mail_sync,
        mail_vault,
        outlook,
        store,
    )

    os.environ["NORTIVATION_OUTLOOK_CLIENT_ID"] = CLIENT
    issuer = Mock()
    issuer.acquire_token_interactive.return_value = GRANT
    issuer.acquire_token_silent_with_error.return_value = GRANT
    issuer.get_accounts.return_value = [ACCOUNT]
    cache = {}
    with store.db() as s:
        s.update(
            identity={"provider": "ChatGPT", "label": "Browser test"},
            aiSession="a" * 32,
            canvasCourses=Rows.courses,
        )
        school = assignment(
            "2027-01-29T16:00", title="Problem Set 3", checked=False, done=False
        )
        s["tasks"][school["id"]] = school
    chatgpt.file_for("a" * 32).write_text("{}", encoding="utf-8")

    def draft(prompt, session, background):
        with store.db() as s:
            background(s)
        assert not any(
            token in prompt for token in ("example.org", "ABC123", "TUT0101", "ItemID")
        )
        return '{"summary":"Problem Set 2 due Jan 15 at 5 pm","quote":"Problem Set 2 is now due Jan 15 at 5 pm"}'

    def inbox(request):
        assert request.method == "GET" and request.url.host == "graph.microsoft.com"
        if str(request.url) == DELTA:
            return httpx.Response(200, json=page())
        if request.url.path.endswith("/messages/delta"):
            return httpx.Response(
                200,
                json=page(
                    entry(),
                    entry("unmatched", "outsider@example.org"),
                    entry(
                        "advice",
                        sender="faculty@example.org",
                        subject="Summer research",
                    ),
                    entry("review", subject="Course announcement"),
                ),
            )
        if request.url.path.endswith("/messages/msg1"):
            return httpx.Response(200, json=body())
        if request.url.path.endswith("/messages/advice"):
            return httpx.Response(
                200,
                json=body(
                    "Summer research 2027. Apply by Feb 10 at 4 PM Toronto time. Prepare a CV.",
                    "advice",
                ),
            )
        if request.url.path.endswith("/messages/review"):
            return httpx.Response(
                200,
                json=body(
                    "Tutorial moved to Friday.",
                    "review",
                    link="https://example.org/fake",
                ),
            )
        raise AssertionError("Unmatched request")

    def transport():
        return httpx.Client(transport=httpx.MockTransport(inbox))

    with (
        patch.object(mail_auth.msal, "PublicClientApplication", return_value=issuer),
        patch.object(mail_vault, "native_write", side_effect=cache.__setitem__),
        patch.object(mail_vault, "native_read", side_effect=cache.__getitem__),
        patch.object(mail_vault, "native_delete", side_effect=cache.pop),
        patch.object(mail_graph, "transport", side_effect=transport),
        patch.object(chatgpt, "ask", side_effect=draft),
        patch.object(mail_sync, "clock", return_value=NOW),
        patch.object(outlook, "stamp", return_value=NOW),
    ):
        runpy.run_module("run", run_name="__main__")


if __name__ == "__main__":
    main()
