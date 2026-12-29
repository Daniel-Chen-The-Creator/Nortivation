"""Optional offline checks for the downloadable Power Automate setup page."""

import json
import os
import shutil
import tempfile
from pathlib import Path
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1] / "integrations" / "power-automate"
BASE = "Nortivation-Outlook-OneDrive"


def read_files(path):
    with ZipFile(path) as archive:
        assert not archive.testzip()
        assert len(archive.namelist()) == len(set(archive.namelist())) == 5
        return {p: json.loads(archive.read(p)) for p in archive.namelist()}


def check(page):
    requests, downloads, errors = [], [], []
    page.on("request", lambda request: requests.append(request.url))
    page.on("download", lambda download: downloads.append(download))
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/*", lambda route: route.abort())
    page.set_content((ROOT / "Nortivation-Power-Automate.html").read_text("utf-8"))
    assert page.locator("#flowSetup").get_attribute("lang") == "zh-Hans"
    assert page.locator("#save").inner_text().strip() == "下载流程 ZIP"
    assert not page.locator("#offline").count()
    folder = page.locator("#folder")
    senders = page.locator("#senders")
    save = page.locator("#save")
    assert page.locator("#some").is_checked()
    assert folder.input_value() == "/Nortivation-Inbox"

    for bad in (
        "",
        ";",
        "ok@campus.example;bad",
        "*@campus.example",
        "x@a..edu",
        "Name <x@a.edu>",
        "@{triggerOutputs()}",
        "a" * 65 + "@school.ca",
    ):
        senders.fill(bad)
        save.click()
        assert senders.get_attribute("aria-invalid") == "true", bad

    senders.fill("TA@campus.example；student+class@campus.example\nta@campus.example")
    for bad in (
        "",
        "/",
        "C:\\folder",
        "/../other",
        "/name//file",
        "/CON",
        "/name.",
        "https://example.org",
        "/folder/ ",
        "/%2e%2e/x",
        "/a/*",
        "/a/\u202e",
        "/@{expression}",
        "/" + "x" * 256,
    ):
        folder.fill(bad)
        save.click()
        assert folder.get_attribute("aria-invalid") == "true", bad
    assert not downloads
    folder.fill("/课程/2027 春季")
    page.locator('[data-lang="en"]').click()
    assert "Download flow ZIP" in save.inner_text()
    assert "student+class@" in senders.input_value()
    assert folder.input_value() == "/课程/2027 春季"

    for all_senders in (False, True, False):
        page.locator("#all" if all_senders else "#some").check()
        assert senders.is_disabled() == all_senders
        assert page.locator("#broad").is_visible() == all_senders
        with page.expect_download(timeout=5000) as event:
            save.click()
        assert event.value.suggested_filename == f"{BASE}-Custom.zip"
        custom = read_files(event.value.path())
        source = read_files(ROOT / f"{BASE}.zip")
        # Only the public summary, destination and optional From filter may change.
        description = custom["manifest.json"]["details"].pop("description")
        assert "@campus.example" not in description
        source["manifest.json"]["details"].pop("description")
        path = next(k for k in source if k.endswith("/definition.json"))
        definition = source[path]["properties"]["definition"]
        actions = definition["actions"]["Without_attachments"]["actions"]
        actions["Create_file"]["inputs"]["parameters"]["folderPath"] = "/课程/2027 春季"
        if not all_senders:
            trigger = next(iter(definition["triggers"].values()))
            trigger["inputs"]["parameters"]["from"] = (
                "ta@campus.example;student+class@campus.example"
            )
        assert source == custom

    page.locator("#alternatives summary").click()
    for selector, suffix in (("#standard", ""), ("#solution", "-Solution")):
        with page.expect_download(timeout=5000) as event:
            page.locator(selector).click()
        package = ROOT / f"{BASE}{suffix}.zip"
        assert event.value.suggested_filename == package.name
        assert event.value.path().read_bytes() == package.read_bytes()
    page.locator("#manual summary").click()
    page.locator('[data-lang="zh-Hans"]').click()
    assert page.locator("#alternatives").evaluate("d=>d.open")
    assert page.locator("#manual").evaluate("d=>d.open")
    assert page.locator("#manual code").inner_text() == "concat(guid(), '.eml')"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert len(downloads) == 5
    assert not requests, requests
    assert not errors, errors


def main():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.environ.get("CHROMIUM") or shutil.which("chromium"),
            downloads_path=tmp,
        )
        try:
            for width in (1280, 390, 320):
                page = browser.new_page(viewport={"width": width, "height": 850})
                check(page)
                page.close()
                print(
                    f"{width}px passed. Both languages, invalid inputs, five downloads, no network."
                )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
