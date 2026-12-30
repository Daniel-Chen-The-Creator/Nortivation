"""Install the produced artifact and exercise the bundled server with a temporary profile."""

import argparse
import base64
import http.client
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing, contextmanager
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch

from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "release"


def run(*args):
    subprocess.run([str(arg) for arg in args], check=True, timeout=150)


@contextmanager
def installed(root, appimage=None):
    if appimage is not None:
        if sys.platform != "linux" or appimage.suffix != ".AppImage":
            raise ValueError("Supply a Linux .AppImage on a Linux host.")
        yield appimage.resolve(strict=True)
    elif sys.platform == "darwin":
        (image,) = RELEASE.glob("*.dmg")
        mount = root / "Volume"
        mount.mkdir()
        dest = root / "Applications" / "Nortivation.app"
        dest.parent.mkdir()
        run("hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, image)
        try:
            assert (mount / "Applications").is_symlink()
            run("ditto", mount / "Nortivation.app", dest)
        finally:
            run("hdiutil", "detach", mount)
        run("codesign", "--verify", "--deep", "--strict", dest)
        yield dest / "Contents/MacOS/Nortivation"
    elif sys.platform == "win32":
        (installer,) = RELEASE.glob("*.exe")
        dest = root / "App Folder"
        flags = ["/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES"]
        run(installer, *flags, "/SP-", f"/DIR={dest}", f"/LOG={root / 'setup.log'}")
        try:
            yield dest / "Nortivation.exe"
        finally:
            run(dest / "unins000.exe", *flags)
            assert not (dest / "Nortivation.exe").exists()
    else:
        yield ROOT / "dist/Nortivation/Nortivation"


def request(path, data=None, *, json_response=True):
    connection = http.client.HTTPConnection("127.0.0.1", 8765, timeout=15)
    headers = {"X-Nortivation": "1", "Origin": "http://127.0.0.1:8765"}
    if isinstance(data, dict):
        headers["Content-Type"] = "application/json"
        data = json.dumps(data).encode()
    try:
        connection.request("GET" if data is None else "POST", path, data, headers)
        result = connection.getresponse()
        payload = result.read()
        assert result.status == 200, (path, result.status, payload[:250])
        return json.loads(payload) if json_response else payload
    finally:
        connection.close()


def preview():
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    for i, day in enumerate(
        "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
    ):
        pdf.drawCentredString(60 + i * 80, 800, day)
    for i, text in enumerate(("ABC101H1 S", "LEC 0102", "10:00 - 11:00", "AA 120")):
        pdf.drawString(30, 760 - 15 * i, text)
    pdf.save()
    data = request("/api/preview/pdf", buffer.getvalue())
    assert data["meetings"][0]["start"] == "10:00"
    data.pop("warnings")
    data.update(name="Sample", start="2028-01-03", end="2028-02-14")
    request("/api/term", data)
    details = request("/api/brief", {"day": "2028-01-03", "index": 0})
    assert details["meeting"]["start"] == "10:00"
    assert "ABC101" in request("/api/brief/pdf", buffer.getvalue())["text"]
    assert b"VEVENT" in request("/api/export", json_response=False)


@contextmanager
def running(path, home):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(
            (
                "NORTIVATION_",
                "NORTHWEEK_",
                "PYTHON",
                "CANVAS_",
                "GOOGLE_",
                "CALENDAR_FEED",
            )
        )
    }
    # No pip, system Python or development virtual environment on the app's PATH.
    env.update(NORTIVATION_HOME=str(home), PATH=str(home))
    for name in ("stop", "ready", "error"):
        (home / name).unlink(missing_ok=True)
    command = [str(path)]
    if path.suffix == ".AppImage":
        command.append("--appimage-extract-and-run")
        env["TMPDIR"] = str(home)
    command.append("--smoke-test")
    proc = subprocess.Popen(command, env=env, cwd=home)
    try:
        deadline = time.monotonic() + 75
        while not (home / "ready").exists():
            if proc.poll() is not None or time.monotonic() > deadline:
                message = home / "error"
                if message.exists():
                    raise RuntimeError(message.read_text(encoding="utf-8"))
                raise RuntimeError(f"Installed app did not start ({proc.poll()})")
            time.sleep(0.1)
        if path.suffix == ".AppImage":
            # The runtime removes its digest-named directory on exit. A second
            # launch must not clean up the first process's extracted files.
            env["TMPDIR"] = tempfile.mkdtemp(dir=home)
        yield command, env
    finally:
        (home / "stop").touch()
        try:
            code = proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise
    assert code == 0


def check(path, home):
    home.mkdir()
    (home / "isolated-test").touch()
    with running(path, home) as (command, env):
        first = request("/api/state")
        assert first["schoolSync"]["kind"] == "none" and not first["developer"]
        ui = request("/app.js", json_response=False)
        assert b"resumeQuercus" in ui and b"setupCalendar" in ui
        assert "恢复同步".encode() in ui
        assert (
            first["tasks"] == {}
            and not first["gmail"]
            and not first["canvas"]
            and not first["term"]
            and not first["ai"]["active"]
            and not first["coach"]["monitoring"]
        )
        assert request("/api/coach")["picks"] == []
        inbox = request("/api/outlook/overview", {})
        assert not inbox["connected"] and not inbox["items"]
        kit = request("/api/outlook/power-automate", {})
        flow_dir = ROOT / "integrations" / "power-automate"
        for kind, suffix in [("standard", ""), ("solution", "-Solution")]:
            source = flow_dir / f"Nortivation-Outlook-OneDrive{suffix}.zip"
            assert base64.b64decode(kit[kind], validate=True) == source.read_bytes()
        assert kit["tool"] == (flow_dir / "Nortivation-Power-Automate.html").read_text(
            encoding="utf-8"
        )
        assert kit["legacy"]["manifest.json"]["schema"] == "1.0"
        print("Verified bundled Power Automate ZIPs and offline configuration tool.")
        if os.environ.get("NORTIVATION_BUILD_OUTLOOK_CLIENT_ID"):
            assert inbox["configured"]
            assert inbox["personal"] == (
                os.environ.get("NORTIVATION_BUILD_OUTLOOK_PERSONAL") == "1"
            )
        (suggestion,) = request(
            "/api/outlook/paste",
            dict(
                course="ABC123",
                sent="2027-01-11T09:00",
                body="Problem Set 2 is now due Jan 15 at 5 pm Toronto time.",
            ),
        )["ids"]
        assert request("/api/outlook/detail", {"id": suggestion})["state"] == "review"
        assert not request("/api/state")["tasks"]
        mark = dict(
            course="ABC101", current=80, assessed=50, expected=90, target=85, credits=1
        )
        forecast = request("/api/coach/grades", {"courses": [mark]})
        assert forecast["courses"][0]["need"] == 90
        assert forecast["projected"] == 4
        for route in (
            "/",
            "/styles.css",
            "/today.css",
            "/floating.js",
            "/floating.css",
            "/app.js",
            "/icons.js",
            "/brief.js",
            "/brief.css",
            "/coach.js",
            "/coach.css",
            "/outlook.js",
            "/outlook.css",
            "/power-automate.js",
            "/flow-quick.js",
            "/power-automate.css",
            "/mark.svg",
            "/inter.woff2",
            "/ridge.svg",
            "/focus-spring.webp",
            "/focus-summer.webp",
            "/focus-autumn.webp",
            "/focus-winter.webp",
            "/template.csv",
        ):
            data = request(route, json_response=False)
            assert data, route
            if route.endswith((".css", ".webp")):
                source = ROOT / "nortivation/web" / route[1:]
                assert data == source.read_bytes(), route
        request("/api/zone", {"zone": "America/Vancouver"})
        request("/api/zone", {"zone": "America/Toronto"})
        preview()
        request("/api/tasks", {"title": "Review lab notes", "week": "2028-01-03"})
        (key,) = request("/api/state")["tasks"]
        request("/api/focus/start", {"task": key, "version": 0, "week": "2028-01-03"})
        state = request("/api/state")["floating"]
        assert state["status"] == "running" and state["sessionId"]
        if sys.platform in ("darwin", "win32") or os.getenv("DISPLAY"):
            assert state["native"]
            request("/api/floating/open", {"task": key, "week": "2028-01-03"})
            for mode in ("full", "compact"):
                if mode == "compact":
                    request("/api/floating/settings", {"compact": True})
                deadline = time.monotonic() + 10
                while not (home / f"timer-{mode}").exists():
                    if time.monotonic() > deadline:
                        raise AssertionError(f"Packaged {mode} timer did not open")
                    time.sleep(0.1)
                assert (
                    request("/api/state")["floating"]["sessionId"] == state["sessionId"]
                )
            request("/api/floating/settings", {"enabled": False})
            print("Verified packaged Tk timer, compact mode and shared session ID.")
        time.sleep(1.1)
        request("/api/focus/finish", {"version": 1})
        request(
            "/api/week-choice", {"task": key, "selected": False, "week": "2028-01-03"}
        )
        subprocess.run(command, env=env, cwd=home, check=True, timeout=25)
        assert key in request("/api/state")["tasks"]
    with running(path, home):
        saved = request("/api/state")
        assert request("/api/outlook/overview", {})["items"][0]["id"] == suggestion
        assert saved["tasks"][key]["title"] == "Review lab notes"
        assert saved["taskWeeks"][key] == []
        (interval,) = saved["focus"]["history"]
        assert (
            interval["session"] == state["sessionId"] and interval["duration"] >= 1000
        )
        if state["native"]:
            assert not saved["floating"]["prefs"]["enabled"]
            assert saved["floating"]["prefs"]["compact"]
        assert saved["term"]["meetings"][0]["start"] == "10:00"
    print(
        "Verified embedded runtime, Outlook dependencies and local review, assets, "
        "time zones, PDF, calendar, focus, duplicate launch and restart."
    )


def check_folder(path, root):
    """Start at the point where the user confirmed a native folder selection."""
    home = root / "Folder Profile"
    inbox = root / "OneDrive · school" / "Nortivation-Inbox"
    inbox.mkdir(parents=True)
    home.mkdir()
    (home / "isolated-test").touch()
    with patch.dict(
        os.environ, {"NORTIVATION_HOME": str(home), "PYTHON_DOTENV_DISABLED": "1"}
    ):
        from nortivation import mail_folder, mail_store, store

        with patch.object(store, "HOME", home), store.db() as state:
            mail_folder.configure(
                mail_store.workspace(state), mail_folder.location(inbox), []
            )

    def deliver(name, number):
        message = EmailMessage()
        message["From"] = "Course staff <ta@example.org>"
        message["Subject"] = f"[ABC123] Assignment {number}"
        message["Date"] = "Mon, 11 Jan 2027 09:00:00 -0500"
        message.set_content(
            f"Assignment {number} is due tomorrow at 5 pm Toronto time."
        )
        file = inbox / name
        file.write_bytes(message.as_bytes())
        old = time.time() - 60
        os.utime(file, (old, old))
        return file.read_bytes()

    def checked(total):
        deadline = time.monotonic() + 30
        while True:
            result = request("/api/outlook/overview", {})
            folder = result["folder"]
            if folder["counts"].get("matched") == total:
                assert result["review"] == len(result["items"]) == total
                assert all(r["provider"] == "OneDrive" for r in result["items"])
                assert not result["connected"] and not request("/api/state")["tasks"]
                return folder
            if time.monotonic() > deadline:
                raise AssertionError(("Bundled import did not finish", folder))
            time.sleep(0.2)

    control = "/api/outlook/folder/control"
    first = deliver("a.eml", 1)
    with running(path, home):
        folder = checked(1)
        request(control, dict(version=folder["version"], action="pause"))
    deliver("b.eml", 2)
    deliver("copy.EML", 1)
    with running(path, home):
        paused = request("/api/outlook/overview", {})["folder"]
        assert paused["paused"] and paused["counts"] == {"matched": 1}
        request(control, dict(version=paused["version"], action="resume"))
        folder = checked(2)
        assert folder["counts"] == {"matched": 2, "duplicate": 1}
        request(
            control, dict(version=folder["version"], action="disconnect", confirm=True)
        )
        result = request("/api/outlook/overview", {})
        assert not result["items"] and not result["folder"]["enabled"]
    assert (inbox / "a.eml").read_bytes() == first and len(list(inbox.iterdir())) == 3
    print(
        "Verified bundled OneDrive import, review, pause, restart, deduplication and disconnect."
    )


def check_saved_school(exe, home, *, seed=False):
    """Hold an offline calendar behind a retry deadline across a real install swap."""
    if seed:
        with closing(sqlite3.connect(home / "planner.sqlite3")) as db:
            data = json.loads(
                db.execute("SELECT data FROM planner WHERE id=1").fetchone()[0]
            )
            # No URL, real vault or reachable account, even on failure.
            data.update(
                calendarLink=dict(
                    host="https://q.utoronto.ca",
                    source="feed-synthetic",
                    system="fixture",
                    slot="fixture",
                ),
                baseline="feed-synthetic",
                schoolGeneration=10,
                schoolPause="feed-synthetic",
                calendarRetry=int(time.time()) + 86400,
                lastSync=1234,
            )
            db.execute("UPDATE planner SET data=? WHERE id=1", (json.dumps(data),))
            db.commit()
    with running(exe, home):
        current = request("/api/state")
        assert current["schoolSync"]["action"] == "resume"
        assert current["lastSync"] == 1234
        if seed:
            for generation, action, result in [
                (10, "resume", "waiting"),
                (11, "pause", "paused"),
            ]:
                response = request(
                    "/api/quercus/saved-sync",
                    dict(action=action, generation=generation, confirm=True),
                )
                assert response["status"] == result
        else:
            assert current["schoolSync"]["generation"] == 12 and current["tasks"]
            print("Verified bundled Quercus pause and resume across installer restart.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--appimage", type=Path, help="Test a Linux AppImage without FUSE"
    )
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        home = root / "Test Profile"
        with installed(root, options.appimage) as exe:
            check(exe, home)
            sys.path.insert(0, str(ROOT))
            from desktop.launcher import VERSION
            from nortivation import releases

            assert VERSION == releases.VERSION
            check_folder(exe, root)
            releases.backup(home)
            assert list((home / "backups").glob("*.sqlite3"))
            check_saved_school(exe, home, seed=True)
            if sys.platform in ("darwin", "win32"):
                job = root / "Update"
                job.mkdir()
                shutil.copy2(RELEASE / releases.asset_name(), job)
                bundle = exe.parents[2 if releases.MAC else 0]
                releases.swap(job, bundle, "v" + VERSION)
                assert releases.binary(job / "previous").is_file()
                check(exe, root / "After upgrade")
            check_saved_school(exe, home)
        assert (home / "planner.sqlite3").is_file()
