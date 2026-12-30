"""Optional native clipping for a borderless Tk timer, without styling the owner."""

import ctypes
import io
from functools import lru_cache
from math import sqrt
from tkinter import PhotoImage, font

from PIL import Image, ImageDraw, ImageFont

SURFACE = "#12233c"
RADIUS = 15


@lru_cache(maxsize=1)
def _windows_area():
    """Use the actual monitor work area, including taskbar and negative origins."""
    from ctypes import wintypes as wt

    class MonitorInfo(ctypes.Structure):
        _fields_ = [
            ("size", wt.DWORD),
            ("bounds", wt.RECT),
            ("work", wt.RECT),
            ("flags", wt.DWORD),
        ]

    api = ctypes.WinDLL("user32")
    api.MonitorFromPoint.argtypes = (wt.POINT, wt.DWORD)
    api.MonitorFromPoint.restype = wt.HANDLE
    api.GetMonitorInfoW.argtypes = (wt.HANDLE, ctypes.POINTER(MonitorInfo))

    def query(x, y):
        monitor = api.MonitorFromPoint(wt.POINT(x, y), 1)  # MONITOR_DEFAULTTOPRIMARY
        info = MonitorInfo(ctypes.sizeof(MonitorInfo))
        if monitor and api.GetMonitorInfoW(wt.HANDLE(monitor), ctypes.byref(info)):
            rect = info.work
            return rect.left, rect.top, rect.right, rect.bottom

    return query


@lru_cache(maxsize=1)
def _mac_area():
    """Quartz returns logical points with the primary top-left as the origin."""

    class Point(ctypes.Structure):
        _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

    class Rect(ctypes.Structure):
        _fields_ = [("origin", Point), ("size", Point)]

    cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    output = ctypes.POINTER(ctypes.c_uint)
    cg.CGGetDisplaysWithPoint.argtypes = (Point, ctypes.c_uint, output, output)
    cg.CGMainDisplayID.restype = ctypes.c_uint
    cg.CGDisplayBounds.argtypes = (ctypes.c_uint,)
    cg.CGDisplayBounds.restype = Rect

    def query(x, y):
        display, count = ctypes.c_uint(), ctypes.c_uint()
        cg.CGGetDisplaysWithPoint(
            Point(x, y), 1, ctypes.byref(display), ctypes.byref(count)
        )
        bounds = cg.CGDisplayBounds(
            display.value if count.value else cg.CGMainDisplayID()
        )
        left, top = int(bounds.origin.x), int(bounds.origin.y)
        # Keep both the menu bar and a bottom Dock clear when dragging to an edge.
        return left, top + 32, left + int(bounds.size.x), top + int(bounds.size.y) - 64

    return query


def visible_position(window, point, size):
    """Choose a real display for the centre, then fit the entire timer into it."""
    w, h = size
    x, y = point or (window.winfo_screenwidth() - w - 30, 70)
    system = window.tk.call("tk", "windowingsystem")
    lookup = {"win32": _windows_area, "aqua": _mac_area}.get(system)
    area = None
    if lookup:
        try:
            area = lookup()(x + w // 2, y + h // 2)
        except (AttributeError, OSError, OverflowError, ctypes.ArgumentError):
            pass
    if not area or area[2] <= area[0] or area[3] <= area[1]:
        area = 0, 0, window.winfo_vrootwidth(), window.winfo_vrootheight()
    left, top, right, bottom = area
    return max(left, min(x, right - w)), max(top, min(y, bottom - h))


def prepare(window):
    """Keep X11 windows managed so window managers can honour always-on-top."""
    from tkinter import TclError

    system = window.tk.call("tk", "windowingsystem")
    if system == "x11":
        window.attributes("-type", "splash")
    elif system == "aqua":
        # Aqua clears a standalone override-redirect window's topmost flag
        # on each native map. A plain NSWindow is borderless without being
        # transient to (and hidden with) the controller.
        try:
            window.tk.call(
                "::tk::unsupported::MacWindowStyle", "style", window, "plain"
            )
        except TclError:
            window.overrideredirect(True)
    else:
        window.overrideredirect(True)
    try:
        if system == "win32":
            key = "#010203"
            window.attributes("-transparentcolor", key)
            return key
        if system == "aqua":
            window.attributes("-transparent", True)
            return "systemTransparent"
    except TclError:
        pass
    return SURFACE


def clip_x11(window, width, height):
    """Shape the Tk wrapper, never the frame owned by the window manager."""
    if window.tk.call("tk", "windowingsystem") != "x11":
        return
    try:
        x = ctypes.CDLL("libX11.so.6")
        ext = ctypes.CDLL("libXext.so.6")
        ext.XShapeCombineRectangles
    except (OSError, AttributeError):
        return
    x.XOpenDisplay.restype = ctypes.c_void_p
    display = ctypes.c_void_p(x.XOpenDisplay(None))
    if not display:
        return
    try:
        ref = ctypes.byref
        event, error = ctypes.c_int(), ctypes.c_int()
        if not ext.XShapeQueryExtension(display, ref(event), ref(error)):
            return
        # Tk manages an inner content window and a separate X11 wrapper.
        root, parent = ctypes.c_ulong(), ctypes.c_ulong()
        children, count = ctypes.c_void_p(), ctypes.c_uint()
        if not x.XQueryTree(
            display,
            ctypes.c_ulong(window.winfo_id()),
            ref(root),
            ref(parent),
            ref(children),
            ref(count),
        ):
            return
        if children:
            x.XFree(children)
        if not parent.value or parent.value == root.value:
            return

        rect = ctypes.c_short * 4
        r = RADIUS
        rows = [rect(0, r, width, height - 2 * r)]
        for y in range(r):
            inset = round(r - sqrt(r**2 - (r - y - 0.5) ** 2))
            for line in (y, height - 1 - y):
                rows.append(rect(inset, line, width - 2 * inset, 1))
        ext.XShapeCombineRectangles(
            display, parent, 0, 0, 0, (rect * len(rows))(*rows), len(rows), 0, 0
        )
    finally:
        x.XCloseDisplay(display)


# The standalone Linux Tk runtime can be built without Xft. Prefer system
# TrueType in that case, falling back to Tk on desktops with other fonts.
@lru_cache(maxsize=24)
def _linux_font(name, size):
    try:
        return ImageFont.truetype("/usr/share/fonts/" + name, size)
    except OSError:
        return None


class Face:
    """Render rounded shapes at 3x, leaving system text to Tk on HiDPI desktops."""

    SCALE = 3

    def __init__(self, canvas, size):
        self.canvas = canvas
        self.size = size
        w, h = size
        self.sheet = Image.new("RGBA", (w * self.SCALE, h * self.SCALE))
        self.draw = ImageDraw.Draw(self.sheet)
        self.canvas.delete("all")
        self.rounded(0, 0, w, h, RADIUS, "#0a192b")
        self.rounded(0, 0, w, h - 1, RADIUS, "#304762")
        self.rounded(1, 1, w - 2, h - 3, RADIUS - 1, SURFACE)

    def points(self, *coords):
        return [round(n * self.SCALE) for n in coords]

    def rounded(self, x, y, w, h, r, fill):
        self.draw.rounded_rectangle(
            self.points(x, y, x + w, y + h), radius=r * self.SCALE, fill=fill
        )

    def logo(self):
        self.rounded(15, 12, 20, 20, 6, "#6557f6")
        self.draw.polygon(self.points(19, 26, 19, 18, 22, 16, 22, 25), "#d4d3ff")
        self.draw.polygon(self.points(22, 16, 28, 23, 28, 27, 22, 20), "white")
        self.draw.polygon(self.points(28, 18, 31, 16, 31, 25, 28, 27), "#d4d3ff")

    def line(self, color, *coords):
        self.draw.line(self.points(*coords), fill=color, width=5, joint="curve")

    def text(self, x, y, label, color, size, *, bold=True, mono=False, left=False):
        face = None
        if self.canvas.tk.call("tk", "windowingsystem") == "x11":
            file = "truetype/dejavu/DejaVuSans" + ("Mono" if mono else "")
            if bold:
                file += "-Bold"
            if any(ord(c) >= 0x3000 for c in label):
                file = "opentype/noto/NotoSansCJK-Regular.ttc"
            else:
                file += ".ttf"
            face = _linux_font(file, size * self.SCALE)
        if face:

            def measure(text):
                return face.getlength(text) / self.SCALE
        else:
            name = "TkFixedFont" if mono else "TkDefaultFont"
            family = font.nametofont(name, root=self.canvas).actual("family")
            style = (family, -size, "bold" if bold else "normal")
            measure = font.Font(root=self.canvas, font=style).measure
        width = self.size[0] - 28
        if not bold and measure(label) > width:
            lo, hi = 0, len(label)
            while lo + 1 < hi:
                mid = (lo + hi) // 2
                if measure(label[:mid] + "…") <= width:
                    lo = mid
                else:
                    hi = mid
            label = label[:lo] + "…"
        if face:
            self.draw.text(
                self.points(x, y),
                label,
                fill=color,
                font=face,
                anchor="lm" if left else "mm",
            )
        else:
            self.canvas.create_text(
                x,
                y,
                anchor="w" if left else "center",
                font=style,
                text=label,
                fill=color,
            )

    def show(self):
        image = self.sheet.resize(self.size, Image.Resampling.LANCZOS)
        png = io.BytesIO()
        image.save(png, "PNG", compress_level=1)
        self.canvas.art = PhotoImage(
            data=png.getvalue(), format="png", master=self.canvas
        )
        layer = self.canvas.create_image(0, 0, anchor="nw", image=self.canvas.art)
        self.canvas.tag_lower(layer)
