"""Types text into whatever window has the focus."""

import ctypes
import logging
import time

from .win32 import INPUT, KEYBDINPUT, user32

log = logging.getLogger(__name__)

MARK = 0x42414E47  # tells our own hook that a key event came from here

_WM_NULL = 0
_ABORT_IF_HUNG = 0x0002
_KEYBOARD = 1
_KEY_UP = 0x0002
_UNICODE = 0x0004


def events(text):
    units = memoryview(text.encode("utf-16-le")).cast("H")
    return [
        INPUT(type=_KEYBOARD, ki=KEYBDINPUT(wScan=unit, dwFlags=flags, dwExtraInfo=MARK))
        for unit in units
        for flags in (_UNICODE, _UNICODE | _KEY_UP)
    ]


def type_text(text):
    """Called from inside the hook, so the text arrives before the key being handled."""
    if not text:
        return
    batch = events(text)
    sent = user32.SendInput(len(batch), (INPUT * len(batch))(*batch), ctypes.sizeof(INPUT))
    if sent != len(batch):
        log.warning("Windows took only %d of %d key events", sent, len(batch))


def wait_until_read(window, characters):
    """Hold on until `window` has read that many characters typed just now.

    For when it is about to lose the focus: what it has not read by then is lost. A window
    answers a message only in between reading its input, so asking it often enough takes just
    as long as it needs, 25 to 65 ms for a long word. One that does not answer is given up on.
    """
    started = time.monotonic()
    for _ in range(6 * characters + 5):
        answered = user32.SendMessageTimeoutW(window, _WM_NULL, 0, 0, _ABORT_IF_HUNG, 100, None)
        if not answered or time.monotonic() - started > 0.2:
            break
    time.sleep(max(0.0, 0.015 - (time.monotonic() - started)))
