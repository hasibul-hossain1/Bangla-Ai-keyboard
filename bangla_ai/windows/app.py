"""The Windows app: connects the keyboard, the typing rules, the popup and Claude."""

import ctypes
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor

from .. import keystore
from ..config import DEFAULTS, USER_DICT_FILE, change_setting, load_config
from ..dictionary import Dictionary
from ..userdict import UserDict
from . import keys, sender
from .composer import Composer
from .focus import FocusInfo, FocusReader, guess_place
from .hook import InputThread
from .popup import Popup, Ui
from .suggester import WindowsSuggester
from .win32 import class_of, gui_info, is_window, kernel32, process_at, process_of, user32

log = logging.getLogger(__name__)

LOOK_MS = 250  # how long an app may take to describe its text field
AGAIN_MS = 200  # pause before asking about the same field again
TRIES = 3  # how often to ask a field that does not say whether it is a password field
SETTLE_MS = 90  # by then the app has dealt with what was typed just before the popup opened
SAVE_MS = 5000

_MENU_OPEN = 0x04 | 0x08 | 0x10  # GUI_INMENUMODE, GUI_SYSTEMMENUMODE, GUI_POPUPMENUMODE
_START_AND_SEARCH = "Windows.UI.Core.CoreWindow"  # drawn above every popup, so ours is invisible there

ALREADY_RUNNING = "Bangla AI age thekei cholche. Ghorir pasher icon ta dekhun."


def front_field():
    """(the window in front, the part of it with the focus), or None where keys must be left
    alone: in our own windows, in the Start menu and Search, and while a menu is open, where
    letters pick the items."""
    window = user32.GetForegroundWindow()
    if not window or process_of(window) == os.getpid() or class_of(window) == _START_AND_SEARCH:
        return None
    info = gui_info(window)
    return None if info.flags & _MENU_OPEN else (window, info.hwndFocus)


class App:
    """The composer's host, and what the hooks call.

    toggle(), set_on(), set_option(), key_changed(), start() and stop() may be called from any
    thread. Everything else runs on the input thread.
    """

    def __init__(self, config, dictionary, userdict, popup, focus, suggester=None, input_thread=None):
        self.config = config
        self.on = False
        self.on_change = lambda: None  # called after Bangla was switched on or off
        self._userdict = userdict
        self._popup = popup
        self._focus = focus
        self._input = input_thread or InputThread(self._key, self._button, self._front)
        self._suggester = suggester or WindowsSuggester(config, self._input.post)
        self._composer = Composer(config, dictionary, userdict, self)
        self._disk = ThreadPoolExecutor(1, thread_name_prefix="disk")
        self._save_timer = None
        self._visible = False  # the popup
        self._placed = False  # it knows where the cursor is
        self._second_look = None
        self._field = None  # where the last key went, and so the word being typed belongs
        self._kept = set()  # keys kept from the app whose release must be kept too
        self._kept_button = False  # the same for a mouse button
        self._password = False  # in a password field: everything goes to the app untouched
        self._silent = set()  # windows that never say whether a field is a password field

    def start(self, hotkey, hotkey_taken):
        """hotkey: (modifiers, key code); hotkey_taken() is called if another program has it."""
        self._focus.start()
        self._input.start()
        self._input.post(lambda: self._input.set_hotkey(*hotkey, self.toggle) or hotkey_taken())

    def stop(self):
        done = threading.Event()
        self._input.post(lambda: (self._set_on(False), done.set()))
        done.wait(2)
        self._input.stop()
        self._focus.stop()
        self._disk.shutdown()
        self._userdict.save()
        self._suggester.shutdown()

    def toggle(self):
        self._input.post(lambda: self._set_on(not self.on))

    def set_on(self, on):
        self._input.post(lambda: self._set_on(on))

    def set_option(self, name, value):
        """Change "claude_enabled" or "inline_completion" for now and for next time."""
        self.config[name] = value
        change_setting(name, value)
        self._input.post(lambda: self._composer.set_option(name, value))

    def key_changed(self):
        self._suggester.key_changed()

    def finish_saving(self):
        self._disk.submit(int).result(5)

    def _set_on(self, on):
        if on == self.on:
            return
        self.on = on
        self._input.hook_keys(on)
        if on:
            self._field = None
            keys.clicked()  # forget the clicks so far
            self._inspect(lambda info: None)  # finds a password field, and wakes up browsers
        else:
            self._type(self._composer.finish().text)
            self._kept.clear()
            self._password = False
        self._popup.flash("বাংলা চালু" if on else "বাংলা বন্ধ")
        self.on_change()

    # ----- hooks -----

    def _key(self, vk, scan, up):
        """True keeps the key from the app in front."""
        if up:
            kept = vk in self._kept
            self._kept.discard(vk)
            return kept
        self._kept.discard(vk)  # a key held down: its release goes where this press goes
        field = front_field()
        if field is None or self._password:
            return False
        waiting = self._word_waits(field)
        if keys.is_modifier(vk):
            if not waiting:
                self._type_before_leaving(self._composer.modifier().text, field)
            return False
        shift, caps = keys.shift_held(), keys.caps_on()
        layout = user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(field[0], None))
        key = keys.read(vk, shift, caps, keys.layout_char(vk, scan, shift, caps, layout))
        if key is None or waiting and key.name not in ("char", "digit", "backspace"):
            return False
        clicked = keys.clicked()
        moved = clicked or field != self._field
        self._field = field
        reply = self._composer.key(key, shortcut=keys.shortcut_held(), moved=moved)
        self._type(reply.text)
        if reply.swallow:
            self._kept.add(vk)
        return reply.swallow

    def _button(self, x, y, down):
        """True keeps the click from what is under the mouse."""
        if not down:
            kept, self._kept_button = self._kept_button, False
            self._watch_mouse()
            return kept
        self._kept_button = False
        under = self._popup.hit(x, y)
        if under is None or process_at(x, y) != os.getpid():  # or something is drawn over the popup
            field = front_field()
            if field and not self._word_waits(field):
                self._type_before_leaving(self._composer.click().text, field)
            return False
        self._kept_button = True
        what, index = under
        if what == "row":
            self._type(self._composer.pick(index).text)
        elif what == "ghost":
            self._type(self._composer.accept().text)
        return True

    def _front(self, window):
        """Another window came to the front."""
        if not self.on or process_of(window) == os.getpid():
            return
        self._composer.left()
        if front_field():
            self._placed = False
            self._find_caret()

    def _type(self, text):
        # From inside the hook: the text is in the app before the key or click being handled.
        sender.type_text(text)

    def _type_before_leaving(self, text, field):
        """The same, when the click or shortcut may take the focus to another window."""
        self._type(text)
        if text:
            window, part = field
            sender.wait_until_read(part or window, len(text))

    def _word_waits(self, field):
        """Is the word in the popup from another window than the one in front now?

        It came up by itself, or the word would be finished. Its keys and clicks are none of
        the word's business, except where the user types on.
        """
        return (
            self._composer.composing and self._field is not None
            and self._field[0] != field[0] and is_window(self._field[0])
        )

    def _watch_mouse(self):
        self._input.hook_mouse(self._visible or self._kept_button)

    # ----- the composer's host -----

    @property
    def status(self):
        return self._suggester.status

    def later(self, ms, fn):
        return self._input.later(ms, fn)

    def cancel(self, timer):
        self._input.cancel(timer)

    def ask(self, context, roman, callback):
        def answer(result):
            if keys.clicked():  # the popup was closed, so nobody saw the click
                self._composer.left()
            else:
                callback(result)

        return self._suggester.request(context, roman, answer)

    def show(self, view):
        opening = view.visible and not self._visible
        self._visible = view.visible
        self._popup.show(view)
        self._watch_mouse()
        if opening:
            self._placed = False
            self._find_caret()
            # After quick typing the cursor may still be where the word before this one started.
            # Looking twice also tells sooner about a password field.
            self._second_look = self._input.later(SETTLE_MS, self._find_caret)
        elif not view.visible and self._second_look is not None:
            self._input.cancel(self._second_look)
            self._second_look = None

    def learned(self):
        if self._save_timer is None:
            self._save_timer = self._input.later(SAVE_MS, self._save)

    def _save(self):
        self._save_timer = None
        text = self._userdict.dump()
        if text is not None:
            self._disk.submit(self._userdict.write, text)

    def look(self, callback, tries=TRIES):
        """The text before the cursor, for Claude. Never answers in a password field."""
        window = self._field and self._field[0]

        def answer(info):
            if keys.clicked():  # the user is somewhere else already
                self._composer.left()
                return
            if info.password is not None:
                self._silent.discard(window)
            elif window not in self._silent:
                # Nothing may be sent before this is known; a browser that is only waking up
                # knows it a moment later. A window that never says is not waited for again.
                if tries > 1:
                    self._input.later(AGAIN_MS, lambda: self.look(callback, tries - 1))
                    return
                self._silent.add(window)
            callback(info.before)

        self._inspect(answer)

    # ----- the text field in front -----

    def _find_caret(self):
        def found(info):
            if info.caret or not self._placed:
                self._placed = True
                self._popup.move(info.caret or guess_place())

        self._inspect(found)

    def _inspect(self, then):
        """Ask about the field in use: then(FocusInfo), unless it is a password field."""

        def answer(info):
            info = info or FocusInfo()
            if info.password:
                self._password_field()
            else:
                then(info)

        self._ask_focus(answer)

    def _ask_focus(self, answer):
        """answer(FocusInfo) is called here exactly once, with None if the app is too slow."""
        waiting = [True]

        def once(info):
            if waiting:
                waiting.clear()
                self._input.cancel(timer)
                answer(info)
            elif info and info.password:
                self._password_field()  # better late than sending it to Claude

        timer = self._input.later(LOOK_MS, lambda: once(None))
        self._focus.look(lambda info: self._input.post(lambda: once(info)))

    def _password_field(self):
        if not self._password:
            self._password = True
            field = front_field()
            word_waits = field is None or self._word_waits(field)
            letters = self._composer.password().text
            if not word_waits:
                self._type(letters)
            self._input.later(AGAIN_MS, self._check_password)

    def _check_password(self):
        if self._password:
            self._ask_focus(self._password_checked)

    def _password_checked(self, info):
        if info is None or info.password:
            self._input.later(AGAIN_MS, self._check_password)
        else:
            self._password = False


_marks = []  # tell other copies that this one is running


def first_copy(name="BanglaAI-tray"):
    """False if another copy of the app is running for this user."""
    ctypes.set_last_error(0)
    mark = kernel32.CreateMutexW(None, False, "Local\\" + name)
    if not mark:
        return False  # it belongs to a copy run as administrator
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(mark)
        return False
    _marks.append(mark)
    return True


def make_way():
    """Let a new copy start, even if this one still waits for Claude before it ends."""
    while _marks:
        kernel32.CloseHandle(_marks.pop())


def run(ask_for_key=True):
    """Run until the user quits from the tray menu."""
    from .tray import Tray  # draws its icon with packages the tests do not need

    if not first_copy():
        user32.MessageBoxW(None, ALREADY_RUNNING, "Bangla AI", 0x40)
        return 1
    config = load_config()
    try:
        hotkey = keys.parse_hotkey(config["toggle_hotkey"])
    except ValueError as e:
        log.warning("toggle_hotkey: %s", e)
        config["toggle_hotkey"] = DEFAULTS["toggle_hotkey"]
        hotkey = keys.parse_hotkey(config["toggle_hotkey"])

    ui = Ui()
    app = App(
        config, Dictionary.load(), UserDict(USER_DICT_FILE), Popup(ui),
        FocusReader(config["context_chars"], read_text=config["context_from_app"]),
    )
    tray = Tray(app, ui)
    tray.start()
    app.start(hotkey, hotkey_taken=tray.hotkey_taken)
    log.info("Bangla AI tray app started (model %s)", config["model"])
    if ask_for_key and not keystore.load_api_key():
        tray.ask_for_key()
    try:
        ui.run()
    finally:
        app.stop()
        make_way()
        tray.stop()
        log.info("Bangla AI tray app stopped")
    return 0
