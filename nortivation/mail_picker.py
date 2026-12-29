"""A browser may request a native chooser, never supply a filesystem path."""

import os
import queue
import subprocess
import sys
import threading
from concurrent.futures import Future

requests = queue.SimpleQueue()
busy = threading.Lock()


class Unavailable(Exception):
    pass


def prompt(root, initial=None):
    from tkinter import filedialog

    if initial is None:
        from .flow_setup import picker_start

        initial = picker_start()
    previous = root.state()
    try:
        root.deiconify()
        root.lift()
        root.attributes("-topmost", True)
        root.update_idletasks()
        return filedialog.askdirectory(
            parent=root,
            title="Choose or create a private OneDrive folder for course email",
            # Let the user create a dedicated folder in the native dialog.
            # The service still requires an existing directory after selection.
            mustexist=False,
            **({"initialdir": initial} if initial else {}),
        )
    finally:
        root.attributes("-topmost", False)
        if previous == "iconic":
            root.iconify()
        elif previous == "withdrawn":
            root.withdraw()


def poll(root):
    """Called by Tk on its main thread, never by the HTTP worker."""
    try:
        request = requests.get_nowait()
    except queue.Empty:
        return
    if request.set_running_or_notify_cancel():
        try:
            request.set_result(prompt(root))
        except Exception:
            request.set_exception(Unavailable())


def choose():
    if not busy.acquire(blocking=False):
        raise Unavailable
    try:
        if getattr(sys, "frozen", False):
            request = Future()
            requests.put(request)
            try:
                return request.result(timeout=240)
            except TimeoutError:
                request.cancel()
                raise Unavailable from None
        # A source launch has no existing Tk event loop. Isolate its optional
        # dialog in a short-lived interpreter with its own main thread.
        if sys.platform not in ("darwin", "win32") and not os.getenv("DISPLAY"):
            raise Unavailable
        try:
            from .flow_setup import picker_start

            result = subprocess.run(
                [sys.executable, "-I", "-S", os.path.abspath(__file__)],
                input=os.fsencode(picker_start()),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=240,
                check=True,
            )
            return os.fsdecode(result.stdout)
        except (OSError, subprocess.SubprocessError):
            raise Unavailable from None
    finally:
        busy.release()


if __name__ == "__main__":
    from tkinter import Tk

    window = Tk()
    window.title("Nortivation")
    window.withdraw()
    initial = os.fsdecode(sys.stdin.buffer.read())
    sys.stdout.buffer.write(os.fsencode(prompt(window, initial) or ""))
    window.destroy()
