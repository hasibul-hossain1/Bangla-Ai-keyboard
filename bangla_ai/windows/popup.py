"""The popup next to the cursor, and the Tk main loop it lives on."""

import collections
import ctypes
import queue
import threading
import tkinter as tk
import winreg
from tkinter import font as tkfont

from . import log_failure
from .composer import View
from .win32 import MONITORINFO, POINT, UINT, dwmapi, shcore, user32

GAP = 4  # pixels between the cursor's line and the popup

LIGHT = {"back": "#ffffff", "border": "#c9ced6", "text": "#1b1f24", "muted": "#6b7280", "chosen": "#dfeafd", "accent": "#1d5fd1"}
DARK = {"back": "#23272e", "border": "#454c57", "text": "#f1f3f5", "muted": "#a0a9b6", "chosen": "#2c4470", "accent": "#8ab8ff"}


def place(caret, size, area):
    """Top left corner for a popup of `size` at the cursor (x, y, height) inside `area`."""
    x, y, height = caret
    width, tall = size
    left, top, right, bottom = area
    below, above = y + height + GAP, y - GAP - tall
    if below + tall > bottom:
        below = above if above >= top else bottom - tall
    return max(left, min(x, right - width)), max(top, below)


class Ui:
    """The Tk main loop, and the way for other threads to hand it work."""

    def __init__(self):
        # Before any window exists: positions in real pixels, on screens of any scaling.
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.bind("<<Work>>", self._work)
        self.root.report_callback_exception = lambda *error: log_failure("A window")
        self._inbox = queue.SimpleQueue()
        self._ready = collections.deque()
        self._ended = False

    def post(self, fn):
        """Run fn on the window thread. Never waits, so the keyboard hook may call it."""
        self._inbox.put(fn)

    def run(self):
        wake_up = threading.Thread(target=self._pump, name="ui wake-up", daemon=True)
        self.root.after(0, wake_up.start)
        self.root.mainloop()
        self._ended = True
        self._inbox.put(None)
        while wake_up.is_alive():
            self.root.update()  # it may still be waiting for its turn
            wake_up.join(0.01)

    def quit(self):
        self.post(self.root.quit)

    def _pump(self):
        # Tk accepts this one call from another thread, but makes it wait its turn.
        while (fn := self._inbox.get()) is not None and not self._ended:
            self._ready.append(fn)
            try:
                self.root.event_generate("<<Work>>", when="tail")
            except (RuntimeError, tk.TclError):
                return  # the main loop has ended

    def _work(self, _event):
        while self._ready:
            fn = self._ready.popleft()
            try:
                fn()
            except Exception:
                log_failure("A step on the window thread")


class Popup:
    """show(), move(), flash() and hit() may be called from any thread."""

    def __init__(self, ui):
        self._ui = ui
        self._card = _Card(ui.root)
        self._message = _Card(ui.root)
        self._fonts = {}
        self._view = View()
        self._caret = None
        self._pending = False
        self._shown = None  # (area, [(top, bottom, what), ...]) of what is on screen
        self._message_timer = None
        self.flashing = False

    def show(self, view):
        """New contents. After being hidden the popup waits for move() before it opens."""
        self._view = view
        if not view.visible:
            self._caret = None
            self._shown = None
        self._refresh_soon()

    def move(self, caret):
        """The cursor is at (x, top, height), in screen pixels."""
        if self._view.visible and caret != self._caret:
            self._caret = caret
            self._refresh_soon()

    def flash(self, text, ms=900):
        """Show a short message at the bottom of the screen."""
        self._ui.post(lambda: self._flash(text, ms))

    def hit(self, x, y):
        """What is at a screen position: ("row", index), ("ghost", 0), ("popup", 0) or None."""
        if self._shown is None:
            return None
        (left, top, right, bottom), zones = self._shown
        if not (left <= x < right and top <= y < bottom):
            return None
        for start, end, what in zones:
            if start <= y - top < end:
                return what
        return ("popup", 0)

    @property
    def area(self):
        """(left, top, right, bottom) on screen, None while hidden."""
        shown = self._shown
        return shown and shown[0]

    # ----- on the window thread -----

    def _refresh_soon(self):
        if not self._pending:
            self._pending = True
            self._ui.post(self._refresh)

    def _refresh(self):
        self._pending = False
        view, caret = self._view, self._caret
        if not view.visible or caret is None:
            self._card.hide()
            return
        area, scale = _screen(user32.MonitorFromPoint(POINT(caret[0], caret[1]), _NEAREST))
        width, height, zones = self._draw(view, scale)
        x, top, line = caret
        if line < 8:  # some apps report a flat cursor, but the line of text is there
            line = round(20 * scale)
        x, y = place((x, top, line), (width, height), area)
        self._card.open(x, y, width, height)
        if self._view is view:
            self._shown = (x, y, x + width, y + height), zones

    def _draw(self, view, scale):
        canvas, colors = self._card.canvas, _colors()
        words, small = self._fonts_at(scale)

        def px(n):
            return round(n * scale)

        pad, column, mark = px(10), px(20), small.measure(" ✦")
        most = px(560)
        header = small.metrics("linespace") + px(8)
        line = words.metrics("linespace") + px(4)
        tab = small.measure("Tab") + px(18)
        ghost = _cut(view.ghost.strip(), words, most - 2 * pad - tab)
        corner = view.note or (f"{view.page[0]}/{view.page[1]}" if view.page[1] > 1 else "")

        widths = [column + words.measure(word) + mark for word, _ in view.rows]
        if view.roman:
            widths.append(small.measure(view.roman) + px(24) + small.measure(corner))
        if ghost:
            widths.append(tab + words.measure(ghost))
        width = max(px(150), min(max(widths) + 2 * pad, most))

        canvas.delete("all")
        canvas.configure(background=colors["back"])
        zones, y = [], px(4)
        if view.roman:
            middle = y + header // 2
            canvas.create_text(pad, middle, text=view.roman, font=small, fill=colors["muted"], anchor="w")
            canvas.create_text(width - pad, middle, text=corner, font=small, fill=colors["muted"], anchor="e")
            y += header
        for n, (word, from_claude) in enumerate(view.rows):
            middle = y + line // 2
            if n == view.selected:
                canvas.create_rectangle(px(4), y, width - px(4), y + line, fill=colors["chosen"], width=0)
            canvas.create_text(pad, middle, text=str(n + 1), font=small, fill=colors["muted"], anchor="w")
            canvas.create_text(pad + column, middle, text=word, font=words, fill=colors["text"], anchor="w")
            if from_claude:
                canvas.create_text(
                    pad + column + words.measure(word), middle, text=" ✦", font=small, fill=colors["accent"], anchor="w"
                )
            zones.append((y, y + line, ("row", n)))
            y += line
        if ghost:
            if view.roman:
                y += px(4)
                canvas.create_line(px(4), y, width - px(4), y, fill=colors["border"])
                y += px(3)
            middle, half = y + line // 2, small.metrics("linespace") // 2 + px(1)
            canvas.create_rectangle(
                pad, middle - half, pad + tab - px(8), middle + half, outline=colors["accent"], width=1
            )
            canvas.create_text(pad + px(5), middle, text="Tab", font=small, fill=colors["accent"], anchor="w")
            canvas.create_text(pad + tab, middle, text=ghost, font=words, fill=colors["muted"], anchor="w")
            zones.append((y, y + line, ("ghost", 0)))
            y += line
        y += px(4)
        canvas.create_rectangle(0, 0, width - 1, y - 1, outline=colors["border"], width=1)
        return width, y, zones

    def _flash(self, text, ms):
        area, scale = _screen(user32.MonitorFromWindow(user32.GetForegroundWindow(), _NEAREST))
        words, _ = self._fonts_at(scale)
        colors, canvas = _colors(), self._message.canvas
        width, height = words.measure(text) + round(40 * scale), words.metrics("linespace") + round(16 * scale)
        canvas.delete("all")
        canvas.configure(background=colors["back"])
        canvas.create_text(width // 2, height // 2, text=text, font=words, fill=colors["text"])
        canvas.create_rectangle(0, 0, width - 1, height - 1, outline=colors["border"], width=1)
        left, _, right, bottom = area
        self._message.open((left + right - width) // 2, bottom - height - round(40 * scale), width, height)
        self.flashing = True
        if self._message_timer:
            self._ui.root.after_cancel(self._message_timer)
        self._message_timer = self._ui.root.after(ms, self._end_flash)

    def _end_flash(self):
        self._message_timer = None
        self._message.hide()
        self.flashing = False

    def _fonts_at(self, scale):
        if scale not in self._fonts:
            root = self._ui.root
            # Negative sizes are pixels.
            self._fonts[scale] = (
                tkfont.Font(root, family="Nirmala UI", size=-round(18 * scale)),
                tkfont.Font(root, family="Segoe UI", size=-round(12 * scale)),
            )
        return self._fonts[scale]


class _Card:
    """A small borderless window above all others that never takes the focus."""

    def __init__(self, root):
        self.window = tk.Toplevel(root)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.canvas = tk.Canvas(self.window, highlightthickness=0, borderwidth=0)
        self.canvas.pack(fill="both", expand=True)
        self.window.update_idletasks()
        handle = int(self.window.wm_frame(), 16)
        style = user32.GetWindowLongPtrW(handle, _GWL_EXSTYLE)
        user32.SetWindowLongPtrW(handle, _GWL_EXSTYLE, style | _WS_EX_NOACTIVATE | _WS_EX_TOOLWINDOW)
        # Windows 11 rounds the corners; older versions ignore the request.
        small_corners = ctypes.c_int(3)
        dwmapi.DwmSetWindowAttribute(handle, 33, ctypes.byref(small_corners), ctypes.sizeof(small_corners))
        self._open = False

    def open(self, x, y, width, height):
        self.canvas.configure(width=width, height=height)
        self.window.geometry(f"{width}x{height}+{x}+{y}")
        if not self._open:
            self._open = True
            self.window.deiconify()

    def hide(self):
        if self._open:
            self._open = False
            self.window.withdraw()


_NEAREST = 2  # MONITOR_DEFAULTTONEAREST
_GWL_EXSTYLE = -20
_WS_EX_TOOLWINDOW = 0x00000080  # not in Alt+Tab
_WS_EX_NOACTIVATE = 0x08000000


def _screen(monitor):
    """((left, top, right, bottom) without the taskbar, scale: 1.0 = 100%)"""
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    user32.GetMonitorInfoW(monitor, ctypes.byref(info))
    dpi_x, dpi_y = UINT(96), UINT(96)
    shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y))
    work = info.rcWork
    return (work.left, work.top, work.right, work.bottom), dpi_x.value / 96


def _colors():
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        ) as key:
            return LIGHT if winreg.QueryValueEx(key, "AppsUseLightTheme")[0] else DARK
    except OSError:
        return LIGHT


def _cut(text, font, width):
    """`text`, shortened word by word until it fits."""
    if font.measure(text) <= width:
        return text
    while " " in text and font.measure(text + " …") > width:
        text = text.rsplit(" ", 1)[0]
    return text + " …"
