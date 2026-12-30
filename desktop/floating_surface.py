"""Optional native clipping for a borderless Tk timer, without styling the owner."""

import ctypes
from functools import lru_cache
from math import sqrt
from tkinter import font

from PIL import Image, ImageDraw, ImageFont, ImageTk

SURFACE = "#12233c"
RADIUS = 15


def prepare(window):
    """Keep X11 windows managed so window managers can honour always-on-top."""
    from tkinter import TclError

    system = window.tk.call("tk", "windowingsystem")
    if system == "x11":
        window.attributes("-type", "splash")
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
        self.canvas.art = ImageTk.PhotoImage(image, master=self.canvas)
        layer = self.canvas.create_image(0, 0, anchor="nw", image=self.canvas.art)
        self.canvas.tag_lower(layer)
