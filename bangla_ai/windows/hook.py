"""The thread that owns the user's typing: keyboard and mouse hooks, timers, the hotkey.

Windows calls a low-level hook on the thread that installed it and holds the user's key
until the hook returns. So everything about typing runs on this one thread, in small steps,
and other threads hand their results over with post(). Nothing here may wait for the
network, the disk or the popup.
"""

import collections
import ctypes
import logging
import threading

from . import log_failure
from .sender import MARK
from .win32 import HOOKPROC, KBDLLHOOKSTRUCT, MSG, MSLLHOOKSTRUCT, WINEVENTPROC, kernel32, user32

log = logging.getLogger(__name__)

# Windows drops a hook that was too slow a few times and does not say so. Renewing it now
# and then brings it back, and keeps us ahead of hooks other programs install later.
RENEW_MS = 10_000

_WH_KEYBOARD_LL, _WH_MOUSE_LL = 13, 14
_WM_QUIT, _WM_TIMER, _WM_HOTKEY, _WM_APP = 0x0012, 0x0113, 0x0312, 0x8000
_KEY_UP = 0x80
_BUTTON_DOWN = {0x0201, 0x0204, 0x0207, 0x020B}  # left, right, middle, side buttons
_BUTTON_UP = {0x0202, 0x0205, 0x0208, 0x020C}
_EVENT_SYSTEM_FOREGROUND = 0x0003
_MOD_NOREPEAT = 0x4000
_HOTKEY_ID = 1


class InputThread:
    def __init__(self, on_key, on_button, on_front):
        """on_key(vk, scan, up) and on_button(x, y, down) return True to keep the event from
        the app. on_front(hwnd): another window came to the front. All run on this thread.
        """
        self._on_key = on_key
        self._on_button = on_button
        self._on_front = on_front
        self._calls = collections.deque()
        self._timers = {}
        self._hotkey = None
        self._key_hook = None
        self._mouse_hook = None
        self._renewal = None
        # Windows keeps calling these for as long as the hooks live, so keep them referenced.
        self._key_proc = HOOKPROC(self._key_event)
        self._mouse_proc = HOOKPROC(self._mouse_event)
        self._front_proc = WINEVENTPROC(self._front_event)
        self._id = 0
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="input", daemon=True)

    # ----- from any thread -----

    def start(self):
        self._thread.start()
        self._ready.wait()

    def stop(self):
        if self.alive:
            user32.PostThreadMessageW(self._id, _WM_QUIT, 0, 0)
            if threading.current_thread() is not self._thread:
                self._thread.join(3)

    @property
    def alive(self):
        return self._thread.is_alive()

    def post(self, fn):
        """Run fn on this thread, after what is already waiting."""
        self._calls.append(fn)
        user32.PostThreadMessageW(self._id, _WM_APP, 0, 0)

    # ----- on this thread only -----

    def later(self, ms, fn):
        timer = user32.SetTimer(None, 0, ms, None)
        self._timers[timer] = fn
        return timer

    def cancel(self, timer):
        if self._timers.pop(timer, None):
            user32.KillTimer(None, timer)

    def hook_keys(self, on):
        """Start or stop seeing the keyboard."""
        if self._renewal is not None:
            self.cancel(self._renewal)
            self._renewal = None
        old = self._key_hook
        self._key_hook = self._install(_WH_KEYBOARD_LL, self._key_proc) if on else None
        if old and not user32.UnhookWindowsHookEx(old):
            log.warning("Windows had dropped the keyboard hook")
        if on:
            self._renewal = self.later(RENEW_MS, lambda: self.hook_keys(True))

    def hook_mouse(self, on):
        """Start or stop seeing the mouse. Only on while the popup shows: every mouse move
        passes through the hook."""
        if on and not self._mouse_hook:
            self._mouse_hook = self._install(_WH_MOUSE_LL, self._mouse_proc)
        elif not on and self._mouse_hook:
            user32.UnhookWindowsHookEx(self._mouse_hook)
            self._mouse_hook = None

    def set_hotkey(self, modifiers, vk, fn):
        """Have fn run whenever the combination is pressed. False if another program has it."""
        if self._hotkey:
            user32.UnregisterHotKey(None, _HOTKEY_ID)
        registered = bool(user32.RegisterHotKey(None, _HOTKEY_ID, modifiers | _MOD_NOREPEAT, vk))
        self._hotkey = fn if registered else None
        return registered

    # ----- the message loop -----

    def _run(self):
        self._id = kernel32.GetCurrentThreadId()
        message = MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # creates the queue post() uses
        front = user32.SetWinEventHook(
            _EVENT_SYSTEM_FOREGROUND, _EVENT_SYSTEM_FOREGROUND, None, self._front_proc, 0, 0, 0
        )
        self._ready.set()
        try:
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == _WM_APP:
                    if self._calls:
                        self._safely(self._calls.popleft())
                elif message.message == _WM_TIMER:
                    user32.KillTimer(None, message.wParam)
                    self._safely(self._timers.pop(message.wParam, None))
                elif message.message == _WM_HOTKEY:
                    self._safely(self._hotkey)
        finally:
            self.hook_keys(False)
            self.hook_mouse(False)
            user32.UnhookWinEvent(front)
            if self._hotkey:
                user32.UnregisterHotKey(None, _HOTKEY_ID)

    def _safely(self, fn):
        if fn is None:
            return
        try:
            fn()
        except Exception:
            log_failure("A step on the input thread")

    def _install(self, kind, procedure):
        handle = user32.SetWindowsHookExW(kind, procedure, kernel32.GetModuleHandleW(None), 0)
        if not handle:
            log.error("Could not install a hook: Windows error %d", ctypes.get_last_error())
        return handle

    def _key_event(self, code, wparam, lparam):
        if code == 0:
            event = KBDLLHOOKSTRUCT.from_address(lparam)
            if event.dwExtraInfo != MARK:
                try:
                    if self._on_key(event.vkCode, event.scanCode, bool(event.flags & _KEY_UP)):
                        return 1
                except Exception:
                    log_failure("A key")
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _mouse_event(self, code, wparam, lparam):
        if code == 0 and (wparam in _BUTTON_DOWN or wparam in _BUTTON_UP):
            event = MSLLHOOKSTRUCT.from_address(lparam)
            try:
                if self._on_button(event.pt.x, event.pt.y, wparam in _BUTTON_DOWN):
                    return 1
            except Exception:
                log_failure("A click")
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _front_event(self, hook, event, hwnd, object_id, child_id, thread_id, time):
        self._safely(lambda: self._on_front(hwnd))
