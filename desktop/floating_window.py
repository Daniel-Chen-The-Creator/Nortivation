"""The desktop focus timer is a view of the planner's single focus session."""

import json
import os
import queue
import tempfile
import threading
import time
import tkinter as tk

from desktop.floating_surface import SURFACE, Face, clip_x11, prepare, visible_position

FULL, COMPACT = (280, 155), (220, 92)
WHITE, SKY, MINT = "#f6fbff", "#b6d8ff", "#77e8ce"


def duration(snapshot, uptime):
    if snapshot["status"] in ("idle", "completed"):
        return "00:00:00"
    elapsed = snapshot["elapsedMs"]
    if snapshot["status"] == "running":
        elapsed += max(0, uptime - snapshot["uptimeMs"])
    hours, rest = divmod(max(0, int(elapsed)) // 1000, 3600)
    return f"{hours:02d}:{rest // 60:02d}:{rest % 60:02d}"


def subject(snapshot):
    prefs = snapshot["prefs"]
    parts = []
    if prefs["showCourse"] and snapshot["course"]:
        parts.append(snapshot["course"])
    if prefs["showTask"] and snapshot["title"]:
        parts.append(snapshot["title"])
    if parts:
        return " · ".join(" ".join(str(p)[:300].split()) for p in parts)
    return "General study" if prefs["showTask"] or prefs["showCourse"] else ""


def save_position(path, point):
    """The window file contains only coordinates. Write privately and atomically."""
    try:
        if point is None:
            path.unlink(missing_ok=True)
            return
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            temp.write(json.dumps(point).encode("ascii"))
        try:
            os.replace(temp.name, path)
        finally:
            if os.path.exists(temp.name):
                os.unlink(temp.name)
    except OSError:
        pass  # A read-only profile must not prevent a timer from opening.


def load_position(path):
    try:
        if not path.is_symlink() and path.is_file() and path.stat().st_size < 64:
            x, y = json.loads(path.read_text("ascii"))
            if all(type(n) is int and abs(n) < 1_000_000 for n in (x, y)):
                return x, y
    except (ValueError, TypeError, OSError):
        pass
    return None


class FloatingTimer:
    """Only poll and Tk event handlers touch widgets. Server calls never block Tk."""

    def __init__(self, root, backend, home, on_return):
        self.root = root
        self.aqua = root.tk.call("tk", "windowingsystem") == "aqua"
        self.backend = backend
        self.position_file = home / "focus-position.json"
        self.on_return = on_return
        self.window = None
        self.snapshot = None
        self.pending = False
        self.results = queue.SimpleQueue()
        self.cooldown = self.confirm_until = self.error_until = 0
        self.drag = self.pressed = self.hover = self.key = None
        self.layout = self.digits = self.position = None
        self.buttons = {}

    def poll(self):
        """Called from the launcher's main loop, including when minimized."""
        if self.pending:
            try:
                success = self.results.get_nowait()
            except queue.Empty:
                pass
            else:
                self.pending = False
                if not success:
                    self.error_until = time.monotonic() + 2
        snapshot, requested = self.backend.poll_native()
        if snapshot is not None:
            if self.snapshot and snapshot["generation"] < self.snapshot["generation"]:
                return
            if self.snapshot and snapshot["generation"] != self.snapshot["generation"]:
                # The selected task may have changed between mouse-down and release.
                self.pressed = None
            if self.snapshot and snapshot["version"] != self.snapshot["version"]:
                self.confirm_until = 0
            if (
                self.snapshot
                and self.snapshot["prefs"]["rememberPosition"]
                and not snapshot["prefs"]["rememberPosition"]
            ):
                save_position(self.position_file, None)
            self.snapshot = snapshot
        if not self.snapshot:
            return
        prefs = self.snapshot["prefs"]
        if not prefs["enabled"]:
            self.close()
            return
        if requested:
            self.open()
        if self.window:
            self.render()
            # A native lift or remap can finish after Tk's Map event on Aqua.
            # Reconcile the flag in the existing UI loop, without raising the
            # window or stealing keyboard focus on each tick.
            if self.aqua and self.window.winfo_viewable():
                if bool(self.window.attributes("-topmost")) != prefs["alwaysOnTop"]:
                    self.window.attributes("-topmost", prefs["alwaysOnTop"])

    def open(self):
        if not self.window:
            self.window = win = tk.Toplevel(self.root)
            win.withdraw()
            base = prepare(win)
            win.title("Nortivation · Focus Timer")
            win.resizable(False, False)
            win.protocol("WM_DELETE_WINDOW", self.close)
            win.configure(bg=base)
            self.canvas = cv = tk.Canvas(
                win, bg=base, highlightthickness=0, borderwidth=0, takefocus=True
            )
            cv.pack(fill="both", expand=True)
            for event, fn in (
                ("<ButtonPress-1>", self.press),
                ("<B1-Motion>", self.move),
                ("<ButtonRelease-1>", self.release),
                ("<Motion>", self.motion),
                ("<Leave>", self.leave),
            ):
                cv.bind(event, fn)
            win.bind("<Escape>", lambda _: self.close())
            win.bind("<Key>", self.keyboard)
            # Aqua clears WM_TOPMOST when it maps an independent borderless
            # window. Restore the preference after mapping, including remaps.
            win.bind("<Map>", self.mapped)
            self.layout = self.size = None
            self.position = (
                load_position(self.position_file)
                if self.snapshot["prefs"]["rememberPosition"]
                else None
            )
            self.render()
        else:
            self.place()  # The previous monitor may have been disconnected.
        self.window.deiconify()
        self.window.lift()

    def mapped(self, event):
        if event.widget is self.window:
            self.window.attributes("-topmost", self.snapshot["prefs"]["alwaysOnTop"])

    def close(self):
        if self.window:
            self.remember()
            self.window.destroy()
            self.window = None
            self.drag = self.pressed = self.hover = self.key = None
            self.confirm_until = self.error_until = 0

    def remember(self):
        if self.snapshot["prefs"]["rememberPosition"]:
            save_position(self.position_file, self.position)

    def place(self):
        w, h = self.size
        self.position = x, y = visible_position(self.window, self.position, self.size)
        # Leading '+' means an absolute coordinate even on a left-hand display.
        self.window.geometry(f"{w}x{h}+{x}+{y}")

    def send(self, action):
        """One in-flight edit, bound to the exact session/selection the user saw."""
        now = time.monotonic()
        if self.pending or now < self.cooldown:
            return
        self.cooldown = now + 0.35
        if action == "reset" and self.confirm_until <= now:
            self.confirm_until = now + 4
            self.render()
            return
        self.confirm_until = self.error_until = 0
        self.pending = True
        state = self.snapshot

        def submit():
            try:
                if action == "compact":
                    self.backend.settings({"compact": not state["prefs"]["compact"]})
                else:
                    params = (
                        {"selected_id": state["selected"]} if action == "start" else {}
                    )
                    self.backend.native_action(action, state["version"], **params)
            except Exception:
                self.results.put(False)
            else:
                self.results.put(True)

        threading.Thread(target=submit, name="focus-action", daemon=True).start()
        self.render()

    def invoke(self, action):
        if action == "close":
            self.close()
        elif action == "return":
            self.root.deiconify()
            self.root.lift()
            self.on_return()
        elif action:
            self.send(action)

    def hit(self, event):
        for action, (x, y, w, h) in self.buttons.items():
            if x <= event.x < x + w and y <= event.y < y + h:
                return action
        return None

    def press(self, event):
        self.canvas.focus_set()
        self.key = None
        self.pressed = self.hit(event)
        if not self.pressed:
            self.drag = event.x, event.y
        self.render()

    def move(self, event):
        if self.drag:
            dx, dy = self.drag
            self.position = event.x_root - dx, event.y_root - dy
            self.place()
        else:
            self.motion(event)

    def release(self, event):
        pressed, self.pressed = self.pressed, None
        if self.drag:
            self.drag = None
            self.remember()
        elif pressed and pressed == self.hit(event):
            self.invoke(pressed)
        if self.window:
            self.render()

    def motion(self, event):
        self.hover = self.hit(event)
        self.canvas.configure(cursor="hand2" if self.hover else "fleur")
        self.render()

    def leave(self, event):
        self.hover = None
        self.render()

    def keyboard(self, event):
        keys = list(self.buttons)
        if event.keysym in ("Tab", "ISO_Left_Tab"):
            step = -1 if event.state & 1 or event.keysym == "ISO_Left_Tab" else 1
            index = (
                keys.index(self.key) if self.key in keys else (-1 if step > 0 else 0)
            )
            self.key = keys[(index + step) % len(keys)]
            self.render()
            return "break"
        if event.keysym in ("Return", "space") and self.key in keys:
            self.invoke(self.key)
            return "break"

    def button(self, face, action, rect, label="", *, primary=False, enabled=True):
        x, y, w, h = rect
        middle, cy = x + w / 2, y + h / 2
        if enabled:
            self.buttons[action] = rect
        selected = enabled and (self.hover == action or self.key == action)
        pressed = selected and self.pressed == action
        if primary:
            color = "#51c4b4" if pressed else "#a5fbea" if selected else MINT
            fg = "#0c3443"
        else:
            color = (
                "#42617e"
                if pressed
                else "#35506d"
                if selected
                else "#233a56"
                if label
                else SURFACE
            )
            fg = WHITE if label else SKY
        if not enabled:
            fg = "#8198af"
        face.rounded(x, y, w, h, 8, color)
        if label:
            face.text(middle, cy, label, fg, 12)
            return

        def line(*points):
            coords = tuple(v + (cy if i % 2 else middle) for i, v in enumerate(points))
            face.line(fg, *coords)

        if action == "close":
            line(-4, -4, 4, 4)
            line(-4, 4, 4, -4)
        elif action == "return":
            line(-5, 4, 4, -5)
            line(-3, -5, 4, -5, 4, 2)
        elif self.size == COMPACT:
            line(-6, -1, -6, -6, -1, -6)
            line(1, 6, 6, 6, 6, 1)
        else:
            line(-6, -1, -1, -1, -1, -6)
            line(1, 6, 1, 1, 6, 1)

    def render(self):
        state = self.snapshot
        prefs = state["prefs"]
        compact = prefs["compact"]
        size = COMPACT if compact else FULL
        if self.size != size:
            self.size = size
            self.place()
            self.window.update_idletasks()
            clip_x11(self.window, *size)
        top = prefs["alwaysOnTop"]
        status = state["status"]
        name = subject(state)
        now = time.monotonic()
        confirm, error = now < self.confirm_until, now < self.error_until
        digits = duration(state, self.backend.uptime_ms())
        layout = (
            size,
            top,
            name,
            status,
            confirm,
            error,
            self.pending,
            self.hover,
            self.pressed,
            self.key,
            digits,
        )
        if layout == self.layout:
            return
        if self.layout is not None and top != self.layout[1]:
            self.window.attributes("-topmost", top)
        self.layout, self.digits = layout, digits
        self.buttons.clear()
        w, _ = size
        face = Face(self.canvas, size)
        if not compact:
            face.logo()
            face.text(43, 22, "Focus Timer", WHITE, 14, left=True)
            self.button(face, "compact", (180, 8, 28, 28))
            self.button(face, "return", (210, 8, 28, 28))
            self.button(face, "close", (240, 8, 28, 28))
            if error:
                name = "Couldn’t update. Try again."
            face.text(w // 2, 51, name, "#ffc8b3" if error else SKY, 13, bold=False)
        size_px = (32 if compact else 37) * 8 // len(digits)
        face.text(
            w // 2,
            25 if compact else 82 if name else 73,
            digits,
            WHITE,
            size_px,
            mono=True,
        )
        active = status in ("running", "paused")
        action = {"running": "pause", "paused": "resume"}.get(status, "start")
        self.button(
            face,
            action,
            (13, 49, 90, 32) if compact else (15, 111, 92, 32),
            "Try again" if compact and error else action.title(),
            primary=True,
        )
        self.button(
            face,
            "reset",
            (110, 49, 60, 32) if compact else (114, 111, 72, 32),
            "Reset?" if confirm else "Reset",
            enabled=status != "idle",
        )
        if compact:
            self.button(face, "compact", (176, 49, 32, 32))
        else:
            self.button(face, "finish", (193, 111, 72, 32), "Finish", enabled=active)
        face.show()
