"""How the parts of the Windows app work together, with stand-ins for Windows itself."""

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if sys.platform != "win32":
    SKIP_REASON = "Windows only"
elif not importlib.util.find_spec("anthropic"):
    SKIP_REASON = "needs the packages in requirements-windows.txt"
else:
    SKIP_REASON = None
    from bangla_ai.config import DEFAULTS
    from bangla_ai.dictionary import Dictionary
    from bangla_ai.userdict import UserDict
    from bangla_ai.windows import app as app_module
    from bangla_ai.windows.focus import FocusInfo

    DICTIONARY = Dictionary.load()

ENTER, SPACE, CONTROL, LEFT, VK_2 = 0x0D, 0x20, 0xA2, 0x25, 0x32
BACKSPACE, TAB, ESCAPE, ALT, DOWN = 0x08, 0x09, 0x1B, 0xA4, 0x28


class FakeInput:
    """The input thread, except that its timers run when told to."""

    def __init__(self):
        self.timers, self.keyboard, self.mouse, self._next = {}, False, False, 0

    def post(self, fn):
        fn()

    def later(self, ms, fn):
        self._next += 1
        self.timers[self._next] = (ms, fn)
        return self._next

    def cancel(self, timer):
        self.timers.pop(timer, None)

    def hook_keys(self, on):
        self.keyboard = on

    def hook_mouse(self, on):
        self.mouse = on

    def run(self, ms):
        """Let the timers that were set for `ms` run out."""
        due = [(timer, fn) for timer, (after, fn) in self.timers.items() if after == ms]
        for timer, fn in due:
            del self.timers[timer]
        for _, fn in due:
            fn()
        return len(due)


class FakeFocus:
    def __init__(self):
        self.info = FocusInfo(False, None, (100, 200, 20))
        self.looks = 0
        self.waiting = []

    def look(self, callback):
        self.looks += 1
        if self.info is None:
            self.waiting.append(callback)  # the app takes its time
        else:
            callback(self.info)


class FakePopup:
    def __init__(self):
        self.view, self.caret, self.messages, self.under = None, None, [], None

    def show(self, view):
        self.view = view

    def move(self, caret):
        self.caret = caret

    def flash(self, text):
        self.messages.append(text)

    def hit(self, x, y):
        return self.under


class FakeSuggester:
    def __init__(self):
        self.status, self.asked = None, []

    def request(self, context, roman, callback):
        self.asked.append((context, roman))
        self.answer_to = callback
        return True


@unittest.skipIf(SKIP_REASON, SKIP_REASON)
class AppTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dictionary_file = Path(folder.name) / "user_dict.json"
        self.input, self.focus, self.popup, self.claude = FakeInput(), FakeFocus(), FakePopup(), FakeSuggester()
        self.typed = []  # what our app typed
        self.waited = []  # the number of characters it waited for the window in front to read
        self.field, self.shift, self.shortcut, self.clicked = (1, 10), False, False, False
        self.windows = {1, 2}  # that exist
        self.top = app_module.os.getpid()  # whose window is on top at the mouse
        for target, name, value in (
            (app_module, "front_field", lambda: self.field),
            (app_module.sender, "type_text", lambda text: text and self.typed.append(text)),
            (app_module.sender, "wait_until_read", lambda window, count: self.waited.append((window, count))),
            (app_module, "is_window", lambda window: window in self.windows),
            (app_module, "process_at", lambda x, y: self.top),
            (app_module.keys, "shift_held", lambda: self.shift),
            (app_module.keys, "caps_on", lambda: False),
            (app_module.keys, "shortcut_held", lambda: self.shortcut),
            (app_module.keys, "clicked", self.was_clicked),
            (app_module.keys, "layout_char", lambda vk, *rest: chr(vk).lower() if chr(vk).isalnum() or vk == SPACE else ""),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.app = app_module.App(
            dict(DEFAULTS), DICTIONARY, UserDict(self.dictionary_file), self.popup, self.focus,
            suggester=self.claude, input_thread=self.input,
        )

    def was_clicked(self):
        clicked, self.clicked = self.clicked, False
        return clicked

    def press(self, *vks):
        """Press and release keys; returns which ones reached the app in front."""
        passed = []
        for vk in vks:
            kept = self.app._key(vk, 0, False)
            self.assertEqual(self.app._key(vk, 0, True), kept, "key-up must follow its key-down")
            if not kept:
                passed.append(vk)
        return passed

    def type(self, letters):
        return self.press(*[ord(ch.upper()) for ch in letters])

    def on(self):
        self.app.set_on(True)

    # ----- typing -----

    def test_switching_on_and_off(self):
        self.assertFalse(self.app.on)
        self.assertFalse(self.input.keyboard)
        self.app.toggle()
        self.assertTrue(self.app.on)
        self.assertTrue(self.input.keyboard)
        self.type("ami")
        self.app.toggle()
        self.assertEqual(self.typed, ["আমি"])
        self.assertFalse(self.input.keyboard)
        self.assertEqual(len(set(self.popup.messages)), 2)

    def test_a_word(self):
        self.on()
        self.assertEqual(self.type("ami"), [])
        self.assertEqual(self.popup.view.roman, "ami")
        self.assertEqual(self.popup.caret, (100, 200, 20))
        self.press(SPACE)
        self.assertEqual(self.typed, ["আমি "])
        self.assertFalse(self.popup.view.visible)

    def test_the_word_goes_before_enter_and_before_ctrl(self):
        self.on()
        for vk in (ENTER, CONTROL):
            self.type("ami")
            self.assertEqual(self.press(vk), [vk])
        self.assertEqual(self.typed, ["আমি", "আমি"])

    def test_our_own_windows_are_left_alone(self):
        self.on()
        self.field = None
        self.assertEqual(self.type("sk"), [0x53, 0x4B])
        self.assertIsNone(self.popup.view)

    def test_a_held_key_is_released_where_its_last_press_went(self):
        self.on()
        self.type("a")
        self.assertTrue(self.app._key(BACKSPACE, 0, False))  # empties the popup
        self.assertFalse(self.app._key(BACKSPACE, 0, False))  # still held: now it deletes in the app
        self.assertFalse(self.app._key(BACKSPACE, 0, True))

    def test_picked_words_are_saved(self):
        self.on()
        self.type("bhalo")
        self.press(VK_2)
        self.assertFalse(self.dictionary_file.exists())
        self.input.run(app_module.SAVE_MS)
        self.app.finish_saving()
        self.assertEqual(UserDict(self.dictionary_file).exact("bhalo"), self.typed)

    def test_changing_an_option(self):
        with mock.patch.object(app_module, "change_setting") as change:
            self.app.set_option("claude_enabled", False)
        change.assert_called_once_with("claude_enabled", False)
        self.assertFalse(self.app.config["claude_enabled"])
        self.on()
        self.type("ami")
        self.assertEqual(self.input.run(300), 0)

    # ----- mouse -----

    def test_mouse_is_watched_only_while_the_popup_shows(self):
        self.on()
        self.assertFalse(self.input.mouse)
        self.type("ami")
        self.assertTrue(self.input.mouse)
        self.press(SPACE)
        self.assertFalse(self.input.mouse)

    def test_click_on_a_candidate(self):
        self.on()
        self.type("bhalo")
        second = self.popup.view.rows[1][0]
        self.popup.under = ("row", 1)
        self.assertTrue(self.app._button(5, 5, True))
        self.assertEqual(self.typed, [second])
        self.assertTrue(self.input.mouse)  # the button's release must not reach the app either
        self.assertTrue(self.app._button(5, 5, False))
        self.assertFalse(self.input.mouse)

    def test_click_on_the_continuation(self):
        self.on()
        self.type("bhalo")
        self.input.run(300)
        self.claude.answer_to(SimpleNamespace(words=["ভালো"], completion=" আছি"))
        self.popup.under = ("ghost", 0)
        self.assertTrue(self.app._button(5, 5, True))
        self.assertEqual(self.typed, ["ভালো আছি"])

    def test_click_on_the_edge_of_the_popup_changes_nothing(self):
        self.on()
        self.type("bhalo")
        self.popup.under = ("popup", 0)
        self.assertTrue(self.app._button(5, 5, True))
        self.assertEqual((self.typed, self.popup.view.roman), ([], "bhalo"))

    def test_click_elsewhere_puts_the_word_in_first(self):
        self.on()
        self.type("ami")
        self.assertFalse(self.app._button(5, 5, True))
        self.assertEqual(self.typed, ["আমি"])
        self.assertFalse(self.app._button(5, 5, False))

    def test_word_is_read_before_the_window_loses_the_focus(self):
        """What a window has not read when another one is clicked is lost."""
        self.on()
        self.type("ami")
        self.app._button(5, 5, True)
        self.assertEqual(self.waited, [(10, 3)])
        self.type("ami")
        self.press(ALT)
        self.assertEqual(self.waited, [(10, 3)] * 2)
        self.press(ALT)
        self.app._button(5, 5, True)
        self.assertEqual(len(self.waited), 2)  # nothing typed: nothing to wait for

    def test_click_on_something_drawn_over_the_popup(self):
        self.on()
        self.type("bhalo")
        self.popup.under = ("row", 1)
        self.top = 999  # a notification of another program
        self.assertFalse(self.app._button(5, 5, True))
        self.assertEqual(self.typed, ["ভালো"])

    def test_a_lost_release_does_not_spoil_the_next_click(self):
        self.on()
        self.type("bhalo")
        self.popup.under = ("popup", 0)
        self.assertTrue(self.app._button(5, 5, True))  # its release never comes
        self.popup.under = None
        self.assertFalse(self.app._button(5, 5, True))
        self.assertFalse(self.app._button(5, 5, False))

    # ----- Claude and the app in front -----

    def test_claude_gets_the_text_before_the_cursor(self):
        self.on()
        self.focus.info = FocusInfo(False, "সে খুব ", (100, 200, 20))
        self.type("bhalo")
        self.input.run(300)
        self.assertEqual(self.claude.asked, [("সে খুব ", "bhalo")])

    def test_context_does_not_follow_to_another_field_or_a_click(self):
        for move in ("field", "click"):
            self.setUp()
            self.on()
            self.type("ami")
            self.press(SPACE)
            if move == "field":
                self.field = (1, 11)
            else:
                self.clicked = True
            self.type("bhalo")
            self.input.run(300)
            self.assertEqual(self.claude.asked, [("", "bhalo")], move)

    def test_another_window_in_front(self):
        self.on()
        self.type("ami")
        self.focus.info = FocusInfo(False, None, (700, 80, 20))
        self.app._front(2)
        self.assertEqual(self.popup.view.roman, "ami")
        self.assertEqual(self.popup.caret, (700, 80, 20))

    def test_popup_follows_a_cursor_that_was_still_moving(self):
        self.on()
        self.type("a")
        self.focus.info = FocusInfo(False, None, (100, 230, 20))  # the Enter just before took effect
        self.input.run(app_module.SETTLE_MS)
        self.assertEqual(self.popup.caret, (100, 230, 20))

    def test_popup_stays_put_when_the_second_look_gets_no_answer(self):
        self.on()
        self.type("a")
        self.focus.info = None
        self.input.run(app_module.SETTLE_MS)
        self.input.run(app_module.LOOK_MS)
        self.assertEqual(self.popup.caret, (100, 200, 20))

    def test_quick_words_do_not_pile_up_looks(self):
        self.on()
        for _ in range(5):
            self.type("a")
            self.press(SPACE)
        self.type("a")
        self.assertEqual(self.input.run(app_module.SETTLE_MS), 1)

    def test_a_closed_popup_does_not_look_for_the_cursor(self):
        self.on()
        self.type("a")
        self.press(SPACE)
        looks = self.focus.looks
        self.input.run(app_module.SETTLE_MS)
        self.assertEqual(self.focus.looks, looks)

    # ----- another window comes to the front in the middle of a word -----

    def intrude(self, info=None):
        """The user has typed "bhalo" when window 2 comes up by itself."""
        self.on()
        self.type("bhalo")
        self.field = (2, 20)
        self.focus.info = info or FocusInfo(False, None, (700, 80, 20))
        self.app._front(2)

    def back(self):
        self.field = (1, 10)
        self.focus.info = FocusInfo(False, None, (100, 200, 20))
        self.app._front(1)

    def test_the_word_waits_for_its_own_window(self):
        for vk in (ENTER, ESCAPE, TAB, LEFT, DOWN, ALT, CONTROL, "click"):
            self.setUp()
            self.intrude()
            if vk == "click":
                self.assertFalse(self.app._button(5, 5, True))
                self.assertFalse(self.app._button(5, 5, False))
            else:
                self.assertEqual(self.press(vk), [vk])  # the other window gets the key ...
            self.assertEqual(self.typed, [], vk)  # ... but not the word
            self.back()
            self.assertEqual(self.popup.view.roman, "bhalo")
            self.assertEqual(self.popup.caret, (100, 200, 20))
            self.press(SPACE)
            self.assertEqual(self.typed, ["ভালো "], vk)

    def test_space_puts_the_word_where_the_cursor_is_now(self):
        self.intrude()
        self.assertEqual(self.press(SPACE), [])
        self.assertEqual(self.typed, ["ভালো "])

    def test_typing_on_in_the_other_window_takes_the_word_along(self):
        self.intrude()
        self.press(BACKSPACE)
        self.type("o")
        self.assertEqual(self.press(ENTER), [ENTER])
        self.assertEqual(self.typed, ["ভালো"])

    def test_the_word_does_not_wait_for_a_window_that_is_gone(self):
        self.intrude()
        self.windows = {2}
        self.assertEqual(self.press(ENTER), [ENTER])
        self.assertEqual(self.typed, ["ভালো"])

    def test_the_word_is_not_typed_into_a_password_box_that_comes_up(self):
        self.intrude(FocusInfo(True))
        self.assertEqual(self.typed, [])
        self.assertFalse(self.popup.view.visible)
        self.assertEqual(self.type("x"), [0x58])

    def test_the_other_windows_text_is_not_read_for_claude(self):
        self.on()
        self.type("bhalo")
        self.field = (2, 20)
        self.focus.info = FocusInfo(False, "gopon", (700, 80, 20))
        self.app._front(2)
        self.input.run(300)
        self.assertEqual(self.claude.asked, [])

    def test_nothing_is_touched_while_the_start_menu_is_open(self):
        self.on()
        self.type("bhalo")
        looks = self.focus.looks
        self.field = None  # what front_field() says about it
        self.app._front(3)
        self.assertEqual(self.focus.looks, looks)
        self.assertFalse(self.app._button(5, 5, True))
        self.assertEqual(self.type("note"), [ord(ch) for ch in "NOTE"])
        self.assertEqual(self.typed, [])

    # ----- a click nobody saw, because the popup was closed -----

    def test_no_question_about_a_place_the_user_has_left(self):
        self.on()
        self.type("ami")
        self.press(SPACE)
        self.clicked = True
        self.input.run(300)
        self.assertEqual(self.claude.asked, [])

    def test_no_continuation_for_a_place_the_user_has_left(self):
        self.on()
        self.type("ami")
        self.press(SPACE)
        self.input.run(300)
        self.assertEqual(self.claude.asked, [("আমি ", "")])
        self.clicked = True
        self.claude.answer_to(SimpleNamespace(words=[], completion="ভালো আছি"))
        self.assertFalse(self.popup.view.visible)
        self.assertEqual(self.press(TAB), [TAB])
        self.assertEqual(self.typed, ["আমি "])

    def test_popup_opens_even_if_the_app_never_answers(self):
        self.on()
        self.focus.info = None
        self.type("ami")
        self.assertIsNone(self.popup.caret)
        self.input.run(app_module.LOOK_MS)
        self.assertIsNotNone(self.popup.caret)

    def test_a_late_answer_changes_nothing(self):
        self.on()
        self.focus.info = None
        self.type("ami")
        self.input.run(app_module.LOOK_MS)
        place = self.popup.caret
        self.focus.waiting[-1](FocusInfo(False, None, (1, 2, 3)))
        self.assertEqual(self.popup.caret, place)

    def test_field_that_does_not_say_whether_it_is_a_password(self):
        self.on()
        self.focus.info = FocusInfo(None, None, (100, 200, 20))
        self.type("bhalo")
        looks = self.focus.looks
        self.input.run(300)
        for _ in range(2):  # a browser may only be waking up: ask again before anything is sent
            self.assertEqual(self.claude.asked, [])
            self.assertEqual(self.input.run(app_module.AGAIN_MS), 1)
        self.assertEqual(self.claude.asked, [("", "bhalo")])
        self.assertEqual(self.focus.looks - looks, 3)

        self.press(SPACE)
        self.type("bhalo")
        self.input.run(300)  # this window never says: no more waiting in it
        self.assertEqual(len(self.claude.asked), 2)

    # ----- passwords -----

    def test_password_field(self):
        self.on()
        self.focus.info = None
        self.type("hun")
        self.focus.waiting[-1](FocusInfo(True, None, (100, 200, 20)))
        self.assertEqual(self.typed, ["hun"])  # exactly the letters, and nothing was shown
        self.assertFalse(self.popup.view.visible)
        self.assertIsNone(self.popup.caret)
        self.assertEqual(self.type("ter"), [ord(ch) for ch in "TER"])
        self.assertEqual(self.input.run(300), 0)
        self.assertEqual(self.claude.asked, [])

    def test_a_late_yes_still_counts(self):
        self.on()
        self.focus.info = None
        self.type("hunter")
        self.input.run(app_module.LOOK_MS)  # no answer in time ...
        self.focus.waiting[0](FocusInfo(True))  # ... but then: a password field
        self.assertEqual(self.typed, ["hunter"])
        self.assertFalse(self.popup.view.visible)
        self.assertEqual(self.input.run(300), 0)
        self.assertEqual(self.claude.asked, [])

    def test_a_window_that_answers_again_is_waited_for_again(self):
        self.on()
        unknown, known = FocusInfo(None, None, (1, 1, 20)), FocusInfo(False, None, (1, 1, 20))
        for info, asked in ((unknown, 1), (known, 2), (unknown, 2)):
            self.focus.info = info
            self.type("ami")
            self.input.run(300)
            if asked == 1:  # it never says: after three tries it is taken as it is
                self.input.run(app_module.AGAIN_MS)
                self.input.run(app_module.AGAIN_MS)
            self.assertEqual(len(self.claude.asked), asked, info)
            self.press(SPACE)

    def test_bangla_comes_back_after_the_password_field(self):
        self.on()
        self.focus.info = FocusInfo(True)
        self.type("a")
        self.input.run(app_module.AGAIN_MS)
        self.assertEqual(self.type("b"), [0x42])  # still there
        self.focus.info = None
        self.input.run(app_module.AGAIN_MS)
        self.input.run(app_module.LOOK_MS)  # no answer this time
        self.assertEqual(self.type("c"), [0x43])
        self.focus.info = FocusInfo(False)
        self.input.run(app_module.AGAIN_MS)
        self.assertEqual(self.type("ami"), [])
        self.assertEqual(self.popup.view.roman, "ami")

    def test_password_found_just_before_asking_claude(self):
        self.on()
        self.focus.info = FocusInfo(None, None, (100, 200, 20))
        self.type("hunter")
        self.focus.info = FocusInfo(True)
        self.input.run(300)
        self.assertEqual(self.claude.asked, [])
        self.assertEqual(self.typed, ["hunter"])

    def test_window_with_a_password_field_coming_to_the_front(self):
        self.on()
        self.focus.info = FocusInfo(True)
        self.app._front(2)
        self.assertEqual(self.type("x"), [0x58])
        self.assertEqual(self.typed, [])


@unittest.skipIf(SKIP_REASON, SKIP_REASON)
class FrontFieldTest(unittest.TestCase):
    def field(self, flags=0, process=1, window=5, kind="Notepad"):
        with mock.patch.object(app_module, "user32", mock.Mock(GetForegroundWindow=lambda: window)), \
                mock.patch.object(app_module, "process_of", lambda _: process), \
                mock.patch.object(app_module, "class_of", lambda _: kind), \
                mock.patch.object(app_module, "gui_info", lambda _: SimpleNamespace(hwndFocus=7, flags=flags)):
            return app_module.front_field()

    def test_start_menu_and_search_stay_english(self):
        # Windows draws them above every popup, so the letters would be invisible.
        self.assertIsNone(self.field(kind="Windows.UI.Core.CoreWindow"))

    def test_the_window_and_its_focused_part(self):
        self.assertEqual(self.field(), (5, 7))

    def test_nothing_in_front(self):
        self.assertIsNone(self.field(window=None))

    def test_our_own_window(self):
        self.assertIsNone(self.field(process=app_module.os.getpid()))

    def test_letters_pick_items_while_a_menu_is_open(self):
        in_menu, system_menu, context_menu = 0x04, 0x08, 0x10
        for flags in (in_menu, in_menu | system_menu, in_menu | context_menu):
            self.assertIsNone(self.field(flags=flags))


@unittest.skipIf(SKIP_REASON, SKIP_REASON)
class SingleCopyTest(unittest.TestCase):
    def second_copy(self, *names):
        code = f"from bangla_ai.windows.app import first_copy; print(*[first_copy(n) for n in {names!r}])"
        done = subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.split()

    def test_a_second_copy_knows_it_is_the_second(self):
        name = "BanglaAI-unit-test"
        self.addCleanup(app_module.make_way)
        self.assertTrue(app_module.first_copy(name))
        self.assertEqual(self.second_copy(name, name + "-2"), ["False", "True"])

    def test_a_new_copy_can_start_while_the_old_one_is_still_ending(self):
        name = "BanglaAI-unit-test-3"
        self.assertTrue(app_module.first_copy(name))
        app_module.make_way()
        self.assertEqual(self.second_copy(name), ["True"])

    def test_a_copy_run_by_an_administrator_counts(self):
        # Windows then refuses to open the other copy's mark.
        with mock.patch.object(app_module, "kernel32", mock.Mock(CreateMutexW=lambda *a: None)):
            self.assertFalse(app_module.first_copy("BanglaAI-unit-test-4"))


if __name__ == "__main__":
    unittest.main()
