"""Offline quick setup, including the real helper process and an isolated test portal.

Run with python -m checks.quick_setup using the desktop Playwright dependency
and a local Chromium. No Microsoft account or school connection is involved.
"""

import json
import os
import shutil
import tempfile
import time
from email.message import EmailMessage
from pathlib import Path
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from checks.browser import URL, api, capture, running


def until(page, condition):
    deadline = time.monotonic() + 18
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("Offline handoff did not reach expected state")
        page.wait_for_timeout(80)


def validate(archive, folder, sender):
    with ZipFile(archive) as package:
        assert package.testzip() is None
        (key,) = [n for n in package.namelist() if n.endswith("/definition.json")]
        definition = json.loads(package.read(key))["properties"]["definition"]
        assert "private@example.edu" not in json.dumps(definition)
        (trigger,) = definition["triggers"].values()
        assert trigger["inputs"]["parameters"].get("from") == sender
        actions = definition["actions"]["Without_attachments"]["actions"]
        assert actions["Create_file"]["inputs"]["parameters"]["folderPath"] == folder


def run_case(page, home, root, mode):
    def snapshot():
        return api(page, "outlook/overview", {})

    def choose(value):
        (home / "pick").write_text(value, "utf-8")
        panel.locator("[data-act=mail-folder-quick]").click()

    page.goto(URL)
    page.locator("#tools [data-act=settings]").click()
    panel = page.locator("#outlookCard .mailFolder")
    setup = page.locator("#quickSetup")
    submit = setup.locator("#quickContinue")
    all_mail = setup.locator('[value="all"]')
    selected = setup.locator('[value="selected"]')
    senders = setup.locator("#quickSenders")
    expect(panel.locator("#folderOptions")).not_to_have_attribute("open", "")
    panel.scroll_into_view_if_needed()
    capture(page, "quick-entry")
    with page.expect_response("**/power-automate/pick") as cancel:
        choose("cancel")
    assert cancel.value.json() is None
    expect(panel).to_be_visible()
    assert not snapshot()["folder"]["enabled"]
    if mode == "manual":
        choose("other")
        path = setup.locator("#quickPath")
        expect(path).to_be_visible()
        selected.check()
        senders.fill("bad address")
        path.fill("/Different")
        submit.click()
        expect(setup.locator("#quickError")).to_be_visible()
        expect(path).to_be_focused()
        path.fill("/Course/Unrecognized")
        submit.click()
        expect(senders).to_be_focused()
        assert not snapshot()["folder"]["enabled"]
        senders.fill("TA@campus.example；ta@campus.example")
        setup.locator("#quickLanguage").click()
        expect(senders).to_have_value("TA@campus.example；ta@campus.example")
        expect(path).to_have_value("/Course/Unrecognized")
        capture(page, "quick-manual-path")
        (home / "no-browser").touch()
        submit.click()
        expect(setup.locator("#quickSave")).to_be_visible(timeout=10000)
        capture(page, "quick-manual-save")
        with page.expect_download() as download:
            setup.locator("#quickSave").click()
        validate(download.value.path(), "/Course/Unrecognized", "ta@campus.example")
        setup.locator("#quickBack").click()
        expect(panel).to_contain_text("Unrecognized")
        assert snapshot()["folder"]["enabled"]
        assert not (home / "first-attempt").exists()
        return

    choose("school")
    expect(setup.locator(".quickFolder b")).to_have_text("/Courses/收件箱")
    expect(setup.locator("#quickPath")).to_have_count(0)
    expect(all_mail).not_to_be_checked()
    expect(selected).not_to_be_checked()
    expect(senders).to_be_hidden()
    expect(submit).to_be_disabled()
    assert "private@example.edu" not in setup.inner_text()
    assert not snapshot()["folder"]["enabled"]
    if mode == "upload":
        all_mail.check()
        expect(setup.locator("#allNotice")).to_be_visible()
    else:
        selected.check()
        expect(submit).to_be_disabled()
        senders.fill("TA@campus.example")
    for lang in ["zh-Hans", "en"]:
        if setup.get_attribute("lang") != lang:
            setup.locator("#quickLanguage").click()
        expect(setup).to_have_attribute("lang", lang)
        expect(all_mail if mode == "upload" else selected).to_be_checked()
        capture(page, "quick-" + lang)
    setup.locator("#quickLanguage").click()
    assert not (home / "first-attempt").exists()
    with page.expect_response("**/power-automate/start") as starting:
        submit.click()
    result = starting.value.json()
    assert starting.value.headers["cache-control"] == "no-store"
    assert snapshot()["folder"]["enabled"] and not snapshot()["connected"]
    expect(setup.locator(".quickStage")).to_contain_text("登录学校账号", timeout=12000)
    until(page, (home / "waiting-for-login").exists)
    page.wait_for_timeout(750)
    assert not (home / "received.zip").exists()
    capture(page, "quick-login")
    if mode == "switch":
        setup.locator("#quickManual").click()
        expect(setup.locator("#quickSave")).to_be_visible()
        until(page, (home / "helper-closed").exists)
        with page.expect_download() as download:
            setup.locator("#quickSave").click()
        validate(download.value.path(), "/Courses/收件箱", "ta@campus.example")
        assert not (home / "received.zip").exists()
        return

    if mode == "close":
        page.reload()
        until(page, (home / "helper-closed").exists)
        assert not (home / "received.zip").exists()
        assert snapshot()["folder"]["enabled"]
        return

    (home / "user-signed-in").touch()
    until(page, (home / "received.zip").exists)
    validate(home / "received.zip", "/Courses/收件箱", None)
    expect(setup.locator(".quickStage")).to_contain_text("确认导入", timeout=8000)
    expect(setup.locator("#quickSave")).to_have_count(0)
    assert not (home / "helper-closed").exists()
    expect(setup.locator("#quickLocal")).to_contain_text("等待第一封邮件")
    capture(page, "quick-review")
    assert not snapshot()["items"]
    assert result["id"] not in page.content()
    # Simulate delivery by the sync client. The source stays intact.
    message = EmailMessage()
    message["From"] = "ta@campus.example"
    message["Subject"] = "[ABC123] Assignment 9"
    message["Date"] = "Mon, 11 Jan 2027 09:00:00 -0500"
    message.set_content("Assignment 9 is due tomorrow at 5 pm Toronto time.")
    file = root / "example.eml"
    file.write_bytes(message.as_bytes())
    os.utime(file, (time.time() - 60,) * 2)
    api(
        page, "outlook/folder/control", {"version": result["version"], "action": "sync"}
    )
    until(page, lambda: len(snapshot()["items"]) == 1)
    page.evaluate('document.dispatchEvent(new Event("visibilitychange"))')
    expect(setup.locator("#quickLocal")).to_contain_text("本机已发现 1 个 .eml")
    expect(setup.locator(".quickStage")).to_contain_text("确认导入")
    capture(page, "quick-local")
    setup.locator("#quickBack").click()
    until(page, (home / "helper-closed").exists)
    expect(panel).to_contain_text("1 with suggestions", timeout=12000)
    assert file.read_bytes() == message.as_bytes() and len(snapshot()["items"]) == 1
    capture(page, "quick-incoming")
    page.locator("#outlookCard [data-act=mail-review]").click()
    expect(page.locator("#mailResults .mailRow")).to_contain_text("OneDrive")


def main():
    executable = os.getenv("CHROMIUM") or shutil.which("chromium")
    if not executable:
        raise SystemExit("Set CHROMIUM to a local Chromium binary")
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        errors = []

        def local_only(route):
            if not route.request.url.startswith(URL + "/"):
                errors.append("Unexpected request from planner")
                return route.abort()
            route.continue_()

        browser = pw.chromium.launch(executable_path=executable)
        for mode, width in (
            ("upload", 1280),
            ("switch", 390),
            ("close", 360),
            ("manual", 320),
        ):
            home = Path(temp) / mode
            root = home / "OneDrive-private@example.edu" / "Courses" / "收件箱"
            root.mkdir(parents=True)
            (home / "Unrecognized").mkdir()
            (home / "quick-fixture").write_text(executable, "utf-8")
            with running(home, outlook=True):
                ctx = browser.new_context(
                    viewport={"width": width, "height": 850},
                    locale="zh-CN" if width < 500 else "en-CA",
                    has_touch=width < 500,
                )
                ctx.route("**/*", local_only)
                ctx.on("weberror", lambda e: errors.append(str(e.error)))
                page = ctx.new_page()
                page.set_default_timeout(9000)
                run_case(page, home, root, mode)
                assert not (home / "unexpected").exists()
                assert not any(
                    v in page.evaluate("JSON.stringify([localStorage,sessionStorage])")
                    for v in ("campus.example", "private@example.edu", "fallback")
                )
                ctx.close()
            print("Verified offline quick setup", mode, "at", width, flush=True)
        browser.close()
        assert not errors, errors


if __name__ == "__main__":
    main()
