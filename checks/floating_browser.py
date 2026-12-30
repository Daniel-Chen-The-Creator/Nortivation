"""Real Chromium Document PiP and fallback checks. Use a headed display or xvfb-run."""

import argparse
import os
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from playwright.sync_api import expect, sync_playwright

from .browser import URL, api, focus_state, running


def seconds(value):
    h, m, s = map(int, value.split(":"))
    return h * 3600 + m * 60 + s


def run(context, home, pictures, background):
    def capture(window, name, selector=None):
        if pictures:
            target = window.locator(selector) if selector else window
            target.screenshot(path=str(pictures / f"{name}.png"))

    def open_timer():
        with context.expect_page(timeout=6500) as created:
            page.click("#timer .floatToggle")
        popup = created.value
        popup.wait_for_selector(".floatingTimer")
        popup.wait_for_function("document.styleSheets.length && document.fonts.ready")
        return popup

    def control(window, key):
        return window.locator(f"[data-timer={key}]")

    def setting(key):
        return page.locator(f"[data-floating-setting={key}]")

    def toggle(key):
        with page.expect_response("**/api/floating/settings") as response:
            setting(key).click()
        assert response.value.ok
        expect(setting(key)).to_be_enabled()

    def main(key):
        return page.locator(f"#timer [data-act={key}]")

    errors = []
    context.on("weberror", lambda event: errors.append(str(event.error)))
    page = context.new_page()
    page.set_default_timeout(7000)
    with running(home):
        page.goto(URL)
        expect(main("openFloating")).to_have_attribute("title", "Open floating timer")
        assert (
            page.evaluate("typeof documentPictureInPicture?.requestWindow")
            == "function"
        )
        week = datetime.now(ZoneInfo("America/Toronto")).date().isoformat()
        api(page, "tasks", dict(title="Circuit lab report", course="ECE110", week=week))
        page.reload()
        expect(page.locator("#focusTask option")).to_have_count(2)
        pip = open_timer()
        expect(pip.locator(".floatLabel")).to_have_text("General study")
        assert not focus_state(page)["active"]
        page.locator("#focusTask").select_option(index=1)
        expect(pip.locator(".floatLabel")).to_have_text("Circuit lab report · ECE110")
        page.click("#timer .floatToggle")
        assert len(context.pages) == 2
        second = context.new_page()
        second.goto(URL)
        second.click("#timer .floatToggle")
        expect(second.locator("#toast")).to_contain_text("already open")
        assert len(context.pages) == 3
        page.bring_to_front()
        main("start").click()
        expect(control(pip, "main")).to_have_text("Pause")
        expect(second.locator("#timer .currentFocus")).to_contain_text(
            "Circuit lab report"
        )
        session = focus_state(page)["active"]["session"]
        capture(page, "today")
        second.goto(URL + "/mark.svg")
        second.bring_to_front()
        before = time.monotonic()
        initial = seconds(pip.locator("[role=timer]").inner_text())
        pip.wait_for_timeout(background * 1000)
        shown = seconds(pip.locator("[role=timer]").inner_text())
        drift = abs(shown - initial - (time.monotonic() - before))
        assert drift < 1.55, (shown, initial, drift)
        print(f"PASS tab switch, {background}s background, display error {drift:.2f}s")
        second.close()
        control(pip, "main").click()
        expect(main("resume")).to_be_visible()
        expect(pip.locator("[role=timer]")).to_have_text(
            page.locator("#digits").inner_text()
        )
        saved = focus_state(page)["history"]
        assert len(saved) == 1 and saved[0]["session"] == session
        main("resume").click()
        expect(control(pip, "main")).to_have_text("Pause")
        pip.wait_for_timeout(1100)
        capture(pip, "floating")
        control(pip, "small").click()
        expect(control(pip, "expand")).to_be_visible()
        expect(control(pip, "finish")).to_be_hidden()
        pip.wait_for_timeout(350)
        print("Compact dimensions", pip.evaluate("[innerWidth,innerHeight]"))
        capture(pip, "compact")
        control(pip, "expand").click()
        expect(control(pip, "finish")).to_be_visible()
        control(pip, "close").click()
        expect(main("pause")).to_be_visible()
        assert focus_state(page)["active"]["session"] == session
        pip = open_timer()
        expect(control(pip, "main")).to_have_text("Pause")
        control(pip, "reset").click()
        expect(control(pip, "reset")).to_have_text("Confirm")
        control(pip, "reset").click()
        expect(main("start")).to_be_visible()
        assert focus_state(page)["history"] == saved
        expect(page.locator("#digits")).to_have_text("00:00:00")
        print(
            "PASS singleton, selection, both directions, close/reopen, compact, reset"
        )
        pip.evaluate("""() => {
            const b = document.querySelector('[data-timer=main]');
            b.click(); b.click(); b.click();
        }""")
        expect(main("pause")).to_be_visible()
        session = focus_state(page)["active"]["session"]
        page.reload()
        expect(main("pause")).to_be_visible()
        page.wait_for_function("!documentPictureInPicture.window")
        assert focus_state(page)["active"]["session"] == session
        page.goto("about:blank")
    with running(home):
        page.goto(URL)
        expect(main("pause")).to_be_visible()
        assert focus_state(page)["active"]["session"] == session
        pip = open_timer()
        page.evaluate("""() => {
            documentPictureInPicture.window.document.querySelector('[data-timer=finish]').click();
            document.querySelector('#timer [data-act=finish]').click();
        }""")
        expect(main("start")).to_be_visible()
        expect(control(pip, "main")).to_have_text("Start")
        history = focus_state(page)["history"]
        assert len(history) == 2 and sum(i["session"] == session for i in history) == 1
        assert (
            seconds(page.locator("#totalTime").inner_text())
            == sum(i["duration"] for i in history) // 1000
        )
        main("history").click()
        expect(page.locator(".logRow")).to_have_count(2)
        page.click(".courseTime summary")
        expect(page.locator(".courseTime")).to_contain_text("ECE110")
        expect(page.locator(".courseTime b")).to_have_text(
            page.locator("#totalTime").inner_text()
        )
        page.keyboard.press("Escape")
        control(pip, "return").click()
        page.wait_for_function("!documentPictureInPicture.window")
        page.click("#tools [data-act=settings]")
        expect(setting("alwaysOnTop")).to_be_disabled()
        expect(setting("rememberPosition")).to_be_disabled()
        expect(setting("autoOpen")).not_to_be_checked()
        toggle("autoOpen")
        toggle("showTask")
        capture(page, "settings", "#floatingSettings")
        page.keyboard.press("Escape")
        with context.expect_page(timeout=6500) as opened:
            main("start").click()
        pip = opened.value
        expect(pip.locator(".floatLabel")).to_have_text("ECE110")
        expect(control(pip, "main")).to_have_text("Pause")
        pip.close()
        expect(main("pause")).to_be_visible()
        main("finish").click()
        expect(main("start")).to_be_visible()
        print(
            "PASS reload, server restart, simultaneous Finish, stats, History, auto-open"
        )
        for implementation in [
            "undefined",
            "{requestWindow: async()=>{throw Error('Denied')}}",
        ]:
            page.add_init_script(
                "Object.defineProperty(window,'documentPictureInPicture',"
                "{configurable:true,value:" + implementation + "})"
            )
            page.reload()
            page.click("#timer .floatToggle")
            fallback = page.locator(".inPageTimer")
            expect(fallback).to_have_count(1)
            expect(fallback).to_contain_text("Cannot stay above other apps")
            page.click("#timer .floatToggle")
            expect(fallback).to_have_count(1)
            capture(page, "in-page", ".inPageTimer")
            control(page, "main").click()
            expect(main("pause")).to_be_visible()
            control(page, "close").click()
            expect(fallback).to_have_count(0)
            main("finish").click()
            expect(main("start")).to_be_visible()
        page.close()
    assert not errors, errors
    print("PASS unsupported and denied PiP, fallback control, clean exit")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--background", type=int, default=3)
    options = parser.parse_args()
    if options.screenshots:
        options.screenshots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.environ.get("CHROMIUM") or shutil.which("chromium"),
            headless=False,
        )
        try:
            context = browser.new_context(no_viewport=True)
            context.set_default_timeout(7000)
            run(context, Path(folder), options.screenshots, options.background)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
