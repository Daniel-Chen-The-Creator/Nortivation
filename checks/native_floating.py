"""Run python -m checks.native_floating on a desktop or under xvfb-run.

Uses the real timer transactions with a disposable profile. Does not start an
HTTP server, launch a browser, touch external accounts or drive another desktop.
"""

import os
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch


def check(root, home):
    from desktop.floating_surface import visible_position
    from desktop.floating_window import COMPACT, FULL, FloatingTimer, subject
    from nortivation import floating, store
    from nortivation.app import FocusChange, focus_change
    from nortivation.tasks import Task, save_in

    assert store.HOME == home
    # The second display starts to the left of the primary display. Repeat
    # after disconnecting it so neither corner can leave the work area.
    display = Mock()
    display.tk.call.return_value = "win32"
    with patch("desktop.floating_surface._windows_area") as native_area:
        native_area.return_value.return_value = (-1440, 0, 0, 860)
        assert visible_position(display, (-900, 72), FULL) == (-900, 72)
        native_area.return_value.return_value = (0, 32, 1440, 840)
        assert visible_position(display, (-900, 875), FULL) == (0, 685)
    opened, errors = [], []
    root.report_callback_exception = lambda _, error, tb: errors.append(error)
    root.geometry("290x140+25+75")
    root.title("Nortivation · Test controller")
    timer = FloatingTimer(root, floating, home, lambda: opened.append(True))

    def pump(until=lambda: True):
        deadline = time.monotonic() + 5
        while True:
            timer.poll()
            root.update()
            if errors:
                raise errors[0]
            if until():
                return
            if time.monotonic() > deadline:
                raise AssertionError("Tk did not observe the expected focus state")
            time.sleep(0.025)

    def request():
        with store.db() as state:
            floating.request_open(state)
        pump(lambda: timer.window and timer.window.winfo_viewable())

    def click(action, *, double=False):
        pump(lambda: not timer.pending and time.monotonic() > timer.cooldown)
        x, y, w, h = timer.buttons[action]
        for _ in range(2 if double else 1):
            for event in ("<Motion>", "<ButtonPress-1>", "<ButtonRelease-1>"):
                timer.canvas.event_generate(event, x=x + w // 2, y=y + h // 2)
        pump(lambda: not timer.pending)

    floating.enable_native()
    with store.db() as state:
        task = Task(title="Circuit lab report", course="ECE110", week=date.today())
        save_in(state, task)
        (key,) = state["tasks"]
        floating.select(state, key, task.week)
    pump()
    assert timer.window is None
    timer.position_file.write_text("[999999,999999]")
    request()
    first = timer.window
    request()
    assert timer.window is first and timer.size == FULL
    assert 0 <= timer.position[0] < root.winfo_vrootwidth()
    assert 0 <= timer.position[1] < root.winfo_vrootheight()
    assert "ECE110" in subject(timer.snapshot)
    wm = root.tk.call("tk", "windowingsystem")
    managed = wm != "x11"
    if wm == "x11":
        import shutil

        if shutil.which("xprop"):
            result = subprocess.run(
                ["xprop", "-root", "_NET_SUPPORTING_WM_CHECK"],
                capture_output=True,
                timeout=4,
            )
            managed = b"window id" in result.stdout
        else:
            managed = False
    if managed:
        pump(lambda: bool(first.attributes("-topmost")))
        # A remap must restore the preference even if the WM cleared the flag.
        first.withdraw()
        first.attributes("-topmost", False)
        request()
        pump(lambda: bool(first.attributes("-topmost")))
        root.iconify()
        pump(lambda: root.state() == "iconic")
        assert first.winfo_viewable()
        print("PASS topmost window stays mapped with controller minimized")
    else:
        print("SKIP compositor assertions: no window manager detected")
    click("return")
    assert opened
    pump(lambda: root.state() == "normal")
    x, y = timer.position
    timer.canvas.event_generate("<ButtonPress-1>", x=51, y=74)
    timer.canvas.event_generate("<B1-Motion>", x=11, y=114, rootx=x + 11, rooty=y + 114)
    timer.canvas.event_generate("<ButtonRelease-1>", x=11, y=114)
    pump()
    moved = timer.position
    assert moved != (x, y)
    click("start", double=True)
    assert timer.snapshot["status"] == "running" and timer.snapshot["taskId"] == key
    session = timer.snapshot["sessionId"]
    # A wall clock correction must not change elapsed time between snapshots.
    offset = timer.snapshot["uptimeMs"] - timer.snapshot["elapsedMs"]
    with patch.object(floating, "uptime_ms", return_value=offset + 61000):
        with patch("time.time_ns", return_value=0):
            timer.render()
            assert timer.digits == "00:01:01"
        with patch("time.time_ns", return_value=10**20):
            timer.render()
            assert timer.digits == "00:01:01"
    print("PASS clock jumps, two-display positioning and disconnected monitor recovery")
    click("compact")
    assert timer.size == COMPACT and timer.snapshot["sessionId"] == session
    assert set(timer.buttons) == {"pause", "compact", "reset"}
    pump(lambda: timer.digits != "00:00:00")
    click("pause")
    assert timer.snapshot["status"] == "paused"
    elapsed = timer.digits
    click("compact")
    assert timer.digits == elapsed and timer.size == FULL
    click("resume")
    click("close")
    assert not timer.window
    request()
    assert timer.position == moved and timer.snapshot["sessionId"] == session
    assert timer.snapshot["status"] == "running"
    focus_change("pause", FocusChange(version=timer.snapshot["version"]))
    pump()
    assert "resume" in timer.buttons
    click("finish")
    assert timer.snapshot["status"] == "completed" and timer.digits == "00:00:00"
    click("reset", double=True)
    assert timer.snapshot["status"] == "completed"
    click("reset")
    assert timer.snapshot["status"] == "idle" and timer.digits == "00:00:00"
    with store.db() as state:
        assert state["focus"]["history"]
        floating.select(state, "", task.week)
    pump()
    assert subject(timer.snapshot) == "General study"
    click("start")
    assert timer.snapshot["status"] == "running" and not timer.snapshot["taskId"]
    floating.settings({"alwaysOnTop": False, "showTask": False, "showCourse": False})
    pump()
    if managed:
        pump(lambda: not timer.window.attributes("-topmost"))
    assert not subject(timer.snapshot)
    floating.settings({"enabled": False})
    pump()
    assert timer.window is None
    with store.db() as state:
        assert state["focus"]["active"]["session"] == timer.snapshot["sessionId"]
    print(
        "PASS open/drag/close/reopen, compact, actions, double-click, settings and sync"
    )


def main():
    if sys.platform.startswith("linux") and not os.getenv("DISPLAY"):
        print("SKIP native timer: no DISPLAY, run with xvfb-run")
        return
    if "--worker" not in sys.argv:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "isolated-test").touch()
            subprocess.run(
                [sys.executable, "-m", "checks.native_floating", "--worker"],
                env={
                    **os.environ,
                    "NORTIVATION_HOME": folder,
                    "PYTHON_DOTENV_DISABLED": "1",
                },
                timeout=55,
                check=True,
            )
        return
    home = Path(os.environ["NORTIVATION_HOME"])
    if not (home / "isolated-test").is_file() or (home / "planner.sqlite3").exists():
        raise RuntimeError("Expected a fresh, isolated test profile")
    import tkinter as tk

    try:
        root = tk.Tk()
    except tk.TclError as error:
        if "display" not in str(error).lower():
            raise
        print("SKIP native timer: desktop session unavailable")
        return
    try:
        check(root, home)
    except Exception:
        try:
            print(
                "Tk diagnostic:",
                root.tk.call("package", "provide", "Tk"),
                root.tk.call("tk", "windowingsystem"),
                flush=True,
            )
            for window in [root, *root.winfo_children()]:
                if isinstance(window, (tk.Tk, tk.Toplevel)):
                    print(
                        f"{window}: state={window.state()} mapped={window.winfo_ismapped()} "
                        f"visible={window.winfo_viewable()} geometry={window.winfo_geometry()} "
                        f"override={window.overrideredirect()} topmost={window.attributes('-topmost')}",
                        flush=True,
                    )
        except tk.TclError as error:
            print(f"Tk diagnostic unavailable: {error}", flush=True)
        raise
    finally:
        root.destroy()


if __name__ == "__main__":
    main()
