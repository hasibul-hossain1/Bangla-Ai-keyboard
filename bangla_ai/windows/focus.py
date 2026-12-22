"""Asks the app in front about the text field in use: where the cursor is, what is before it,
and whether it is a password field.

Other apps answer in their own time, so this runs on its own thread.
"""

import ctypes
import logging
import sys
import threading
from typing import NamedTuple

from . import log_failure
from .win32 import DWORD, HWND, POINT, RECT, gui_info, user32

_OBJID_CARET = 0xFFFFFFF8
# UI Automation constants
_START, _END = 0, 1
_CHARACTER = 0
_TEXT_PATTERN = 10014
_IS_READ_ONLY = 40015
_WINDOW, _PANE = 50032, 50033
_ANSWER_WITHIN_MS = 300


class FocusInfo(NamedTuple):
    password: bool | None = None  # None: the app does not say
    before: str | None = None  # the text before the cursor, if the app shares it
    caret: tuple | None = None  # (x, top, height) in screen pixels


def text_before(pattern, chars):
    """Up to `chars` characters before the cursor, from the text field itself.

    A web page also has a "cursor" where the user last clicked, and a field's text pattern
    reaches over the whole page. What the user did not write (someone else's chat messages,
    say) must not be read: only text that says it can be edited, and nothing outside the field.
    """
    selection = pattern.GetSelection()
    if not selection or not selection.Length:
        return None
    cursor = selection.GetElement(0)
    if cursor.GetAttributeValue(_IS_READ_ONLY) is not False:
        return None
    before = cursor.Clone()
    before.MoveEndpointByRange(_END, cursor, _START)
    before.MoveEndpointByUnit(_START, _CHARACTER, -chars)
    field = pattern.DocumentRange
    if before.CompareEndpoints(_START, field, _START) < 0:
        before.MoveEndpointByRange(_START, field, _START)
    # Browsers keep a space at the end of a line as a no-break space.
    return before.GetText(2 * chars).replace("\xa0", " ")


class FocusReader:
    def __init__(self, chars, read_text=True):
        """chars: how much text before the cursor to read; read_text=False reads none."""
        self._chars = chars
        self._read_text = read_text
        self._automation = None
        self._callback = None
        self._stopping = False
        self._changed = threading.Condition()
        self._thread = threading.Thread(target=self._run, name="focus", daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        with self._changed:
            self._stopping = True
            self._changed.notify()
        self._thread.join(1)

    @property
    def alive(self):
        return self._thread.is_alive()

    def look(self, callback):
        """Have callback(FocusInfo) called on this reader's thread.

        A question still waiting when a newer one comes is dropped, and so is one that fails.
        """
        with self._changed:
            self._callback = callback
            self._changed.notify()

    def _run(self):
        try:
            self._connect()
        except Exception:
            log_failure("Starting UI Automation")
        while True:
            with self._changed:
                self._changed.wait_for(lambda: self._callback or self._stopping)
                if self._stopping:
                    return
                callback, self._callback = self._callback, None
            try:
                callback(self._read())
            except Exception:
                log_failure("Reading the focused field")

    def _connect(self):
        sys.coinit_flags = 0  # comtypes: multithreaded COM, which UI Automation clients need
        logging.getLogger("comtypes").setLevel(logging.WARNING)
        import comtypes
        import comtypes.client

        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        comtypes.client.GetModule("oleacc.dll")
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import Accessibility, UIAutomationClient

        self._com_error = comtypes.COMError
        self._accessible = Accessibility.IAccessible
        self._text_pattern = UIAutomationClient.IUIAutomationTextPattern
        self._oleacc = ctypes.WinDLL("oleacc")
        self._oleacc.AccessibleObjectFromWindow.argtypes = (
            HWND, DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.POINTER(self._accessible)),
        )
        automation = comtypes.client.CreateObject(
            UIAutomationClient.CUIAutomation8, interface=UIAutomationClient.IUIAutomation2
        )
        automation.ConnectionTimeout = _ANSWER_WITHIN_MS
        automation.TransactionTimeout = _ANSWER_WITHIN_MS
        self._automation = automation

    def _read(self):
        password = before = place = None
        if self._automation:
            try:
                password, before, place = self._field()
            except self._com_error:
                pass  # the app did not answer in time, or the field is gone already
        return FocusInfo(password, before, self._caret() or place or guess_place())

    def _field(self):
        """(password field?, text before the cursor, place of the field)"""
        element = self._automation.GetFocusedElement()
        box = element.CurrentBoundingRectangle
        place = (box.left, box.top, min(box.bottom - box.top, 60)) if box.right > box.left else None
        if element.CurrentIsPassword:
            return True, None, place
        if element.CurrentControlType in (_WINDOW, _PANE):
            # Not a field. Browsers answer like this until they have noticed that somebody asks.
            return None, None, place
        before = None
        if self._read_text:
            pattern = element.GetCurrentPattern(_TEXT_PATTERN)
            if pattern:
                before = text_before(pattern.QueryInterface(self._text_pattern), self._chars)
        return False, before, place

    def _caret(self):
        """The cursor as screen magnifiers follow it. Browsers and editors that draw their own
        cursor answer this too."""
        if not self._automation:
            return None
        front = user32.GetForegroundWindow()
        window = gui_info(front).hwndFocus or front
        cursor = ctypes.POINTER(self._accessible)()
        interface = ctypes.byref(self._accessible._iid_)
        try:
            if self._oleacc.AccessibleObjectFromWindow(window, _OBJID_CARET, interface, ctypes.byref(cursor)) == 0:
                x, top, _, height = cursor.accLocation(0)
                if height > 0:
                    return x, top, height
        except (self._com_error, ValueError):
            pass
        return None


def guess_place():
    """Where to put the popup without asking the app: at the cursor Windows draws, if it uses
    that one, else in the lower middle of its window. Quick enough for any thread."""
    front = user32.GetForegroundWindow()
    info = gui_info(front)
    if info.hwndCaret and info.rcCaret.bottom > info.rcCaret.top:
        corner = POINT(info.rcCaret.left, info.rcCaret.top)
        user32.ClientToScreen(info.hwndCaret, ctypes.byref(corner))
        return corner.x, corner.y, info.rcCaret.bottom - info.rcCaret.top
    box = RECT()
    user32.GetWindowRect(front, ctypes.byref(box))
    return (2 * box.left + box.right) // 3, box.bottom - (box.bottom - box.top) // 4, 0
