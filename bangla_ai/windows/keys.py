"""Which key is it? Turns Windows key codes into the composer's Key."""

import ctypes

from .composer import Key
from .win32 import user32

SHIFT, CONTROL, ALT, CAPS_LOCK, LEFT_WIN, RIGHT_WIN = 0x10, 0x11, 0x12, 0x14, 0x5B, 0x5C
MOUSE_BUTTONS = (0x01, 0x02, 0x04)

NAMES = {
    0x08: "backspace", 0x09: "tab", 0x0D: "enter", 0x1B: "escape",
    0x21: "pageup", 0x22: "pagedown", 0x26: "up", 0x28: "down",
}
_MODIFIERS = {CONTROL, 0xA2, 0xA3, ALT, 0xA4, 0xA5, LEFT_WIN, RIGHT_WIN}
# Keys that neither type anything nor move the cursor.
_SILENT = {
    SHIFT, 0xA0, 0xA1, CAPS_LOCK, 0x90, 0x91,  # Shift, Caps Lock, Num Lock, Scroll Lock
    0x2C, 0x5F,  # PrintScreen, Sleep
    *range(0xA6, 0xB8),  # browser, volume, media and launch keys
    0xE5, 0xE7,  # keys an input method handles, text typed by another program
    0x00, 0x07, 0xE8, 0xFF,  # unassigned codes some programs send as dummies
}

# The US keyboard, for when the Windows keyboard in use gives something other than ASCII.
_US = {0x30 + n: pair for n, pair in enumerate(("0)", "1!", "2@", "3#", "4$", "5%", "6^", "7&", "8*", "9("))}
_US.update({
    0xBA: ";:", 0xBB: "=+", 0xBC: ",<", 0xBD: "-_", 0xBE: ".>", 0xBF: "/?",
    0xC0: "`~", 0xDB: "[{", 0xDC: "\\|", 0xDD: "]}", 0xDE: "'\"",
})
_US.update({0x60 + n: str(n) * 2 for n in range(10)})
_US.update({0x6A: "**", 0x6B: "++", 0x6D: "--", 0x6E: "..", 0x6F: "//"})

_HOTKEY_MODIFIERS = {"alt": 1, "ctrl": 2, "shift": 4, "win": 8}


def read(vk, shift, caps, typed):
    """The Key for a key code, or None for a key that must be left alone.

    typed: the character the Windows keyboard in use gives for it ("" for none).
    """
    if vk in _SILENT:
        return None
    if vk in NAMES:
        # Shift+Tab goes back a field: never the Tab that accepts a continuation.
        return Key("other") if vk == 0x09 and shift else Key(NAMES[vk])
    if ord("A") <= vk <= ord("Z"):
        return Key("char", chr(vk) if shift != caps else chr(vk).lower())
    if not (typed.isascii() and typed.isprintable() and typed):
        typed = _US[vk][shift] if vk in _US else ""
    if not typed:
        return Key("other")
    top_row = 0x30 <= vk <= 0x39
    return Key("digit" if top_row and typed in "123456789" else "char", typed)


def is_modifier(vk):
    """Ctrl, Alt or Win."""
    return vk in _MODIFIERS


def layout_char(vk, scan, shift, caps, layout):
    """The character a key gives on a Windows keyboard layout, "" for none."""
    state = (ctypes.c_ubyte * 256)()
    state[SHIFT] = 0x80 if shift else 0
    state[CAPS_LOCK] = 1 if caps else 0
    out = ctypes.create_unicode_buffer(8)
    # 4: do not touch the keyboard state, or an accent being typed in the app would be lost.
    count = user32.ToUnicodeEx(vk, scan, state, out, len(out), 4, layout)
    return out.value if count == 1 and out.value.isprintable() else ""


def _held(vk):
    return user32.GetAsyncKeyState(vk) < 0


def shift_held():
    return _held(SHIFT)


def shortcut_held():
    return any(_held(vk) for vk in (CONTROL, ALT, LEFT_WIN, RIGHT_WIN))


def caps_on():
    return bool(user32.GetKeyState(CAPS_LOCK) & 1)


def clicked():
    """Was a mouse button pressed since the last call? (Best effort: other programs that ask
    the same question can make this miss a click.)"""
    return any([user32.GetAsyncKeyState(vk) & 1 for vk in MOUSE_BUTTONS])


def parse_hotkey(text):
    """"ctrl+alt+b" -> (modifier flags, key code) for RegisterHotKey."""
    *modifiers, key = [part.strip().lower() for part in text.split("+")]
    if not set(modifiers) <= set(_HOTKEY_MODIFIERS):
        raise ValueError(f"unknown modifier in {text!r}")
    flags = sum(_HOTKEY_MODIFIERS[name] for name in set(modifiers))
    if key[:1] == "f" and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        return flags, 0x70 + int(key[1:]) - 1
    if not flags:
        raise ValueError(f"{text!r} needs ctrl, alt, shift or win")
    if key == "space":
        return flags, 0x20
    if len(key) == 1 and key.isascii() and key.isalnum():
        return flags, ord(key.upper())
    raise ValueError(f"unknown key in {text!r}")
