"""Keys, typed text and the thread that owns the keyboard hook."""

import ctypes
import sys
import threading
import time
import unittest
from unittest import mock

ON_WINDOWS = sys.platform == "win32"
if ON_WINDOWS:
    from bangla_ai.windows import hook, keys, sender, win32
    from bangla_ai.windows.composer import Key

VK_1, VK_A, VK_T, VK_PERIOD, VK_NUMPAD1 = 0x31, 0x41, 0x54, 0xBE, 0x61


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class ReadKeyTest(unittest.TestCase):
    def read(self, vk, typed="", shift=False, caps=False):
        return keys.read(vk, shift, caps, typed)

    def test_letters_follow_shift_and_caps_lock(self):
        self.assertEqual(self.read(VK_T, "t"), Key("char", "t"))
        self.assertEqual(self.read(VK_T, "T", shift=True), Key("char", "T"))
        self.assertEqual(self.read(VK_T, "T", caps=True), Key("char", "T"))
        self.assertEqual(self.read(VK_T, "t", shift=True, caps=True), Key("char", "t"))

    def test_letters_stay_latin_with_a_bangla_windows_keyboard(self):
        self.assertEqual(self.read(VK_A, "া"), Key("char", "a"))

    def test_punctuation_with_a_bangla_windows_keyboard(self):
        self.assertEqual(self.read(VK_PERIOD, "।"), Key("char", "."))
        self.assertEqual(self.read(VK_1, "১"), Key("digit", "1"))
        self.assertEqual(self.read(VK_1, "", shift=True), Key("char", "!"))

    def test_only_the_top_row_picks_candidates(self):
        self.assertEqual(self.read(VK_1, "1"), Key("digit", "1"))
        self.assertEqual(self.read(VK_NUMPAD1, "1"), Key("char", "1"))
        self.assertEqual(self.read(0x30, "0"), Key("char", "0"))
        self.assertEqual(self.read(VK_1, "!", shift=True), Key("char", "!"))

    def test_named_keys(self):
        expected = {0x08: "backspace", 0x09: "tab", 0x0D: "enter", 0x1B: "escape", 0x21: "pageup",
                    0x22: "pagedown", 0x26: "up", 0x28: "down", 0x25: "other", 0x2E: "other", 0x74: "other"}
        self.assertEqual({vk: self.read(vk).name for vk in expected}, expected)
        self.assertEqual(self.read(0x20, " "), Key("char", " "))
        self.assertEqual(self.read(0x09, "", shift=True), Key("other"))  # Shift+Tab goes back a field

    def test_keys_that_type_nothing_are_left_alone(self):
        shift, caps_lock, volume_up, text_from_another_program = 0xA0, 0x14, 0xAF, 0xE7
        for vk in (shift, caps_lock, volume_up, text_from_another_program):
            self.assertIsNone(self.read(vk), hex(vk))

    def test_modifiers(self):
        self.assertTrue(all(keys.is_modifier(vk) for vk in (0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C)))
        self.assertFalse(any(keys.is_modifier(vk) for vk in (0xA0, VK_A, 0x09)))

    def test_the_windows_keyboard_gives_the_character(self):
        layout = win32.user32.GetKeyboardLayout(0)
        if layout & 0xFFFF != 0x0409:
            self.skipTest("needs the US keyboard")
        self.assertEqual(keys.layout_char(VK_PERIOD, 0x34, False, False, layout), ".")
        self.assertEqual(keys.layout_char(VK_PERIOD, 0x34, True, False, layout), ">")
        self.assertEqual(keys.layout_char(0x74, 0x3F, False, False, layout), "")  # F5


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class HotkeyTest(unittest.TestCase):
    def test_reads_the_setting(self):
        control, alt = 2, 1
        self.assertEqual(keys.parse_hotkey("ctrl+alt+b"), (control | alt, ord("B")))
        self.assertEqual(keys.parse_hotkey(" Ctrl + F9 "), (control, 0x78))
        self.assertEqual(keys.parse_hotkey("win+shift+space"), (8 | 4, 0x20))
        self.assertEqual(keys.parse_hotkey("f8"), (0, 0x77))

    def test_refuses_what_would_not_work(self):
        for text in ("b", "", "ctrl+", "ctrl+xyz", "hyper+b", "ctrl+alt", "f25"):
            with self.assertRaises(ValueError, msg=text):
                keys.parse_hotkey(text)


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class SenderTest(unittest.TestCase):
    def test_every_character_goes_down_and_up_as_unicode(self):
        events = sender.events("ক😀")
        units = [0x0995, 0xD83D, 0xDE00]  # the emoji needs two
        self.assertEqual([e.ki.wScan for e in events], [u for u in units for _ in range(2)])
        self.assertEqual([bool(e.ki.dwFlags & 2) for e in events], [False, True] * 3)
        self.assertTrue(all(e.ki.dwFlags & 4 and e.ki.wVk == 0 for e in events))
        self.assertTrue(all(e.ki.dwExtraInfo == sender.MARK for e in events))


    def test_waiting_for_a_window_ends_by_itself(self):
        """The real thing needs a window with the focus: tests/e2e_windows.py."""
        for answers, asked in ((lambda *a: 1, range(10, 40)), (lambda *a: 0, range(1, 2))):  # reads on, hangs
            with mock.patch.object(sender, "user32", mock.Mock(SendMessageTimeoutW=mock.Mock(side_effect=answers))) as fake:
                sender.wait_until_read(5, 3)
            self.assertIn(fake.SendMessageTimeoutW.call_count, asked)

    def test_waiting_for_a_slow_window_has_a_limit(self):
        def slow(*_):
            time.sleep(0.03)
            return 1

        with mock.patch.object(sender, "user32", mock.Mock(SendMessageTimeoutW=slow)):
            started = time.monotonic()
            sender.wait_until_read(5, 500)
        self.assertLess(time.monotonic() - started, 0.4)


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class InputThreadTest(unittest.TestCase):
    def start(self, on_key=lambda *a: False, on_button=lambda *a: False):
        self.input = hook.InputThread(on_key, on_button, lambda hwnd: None)
        self.input.start()
        self.addCleanup(self.input.stop)
        return self.input

    def on_thread(self, fn):
        """Run fn on the input thread and return its result."""
        done, result = threading.Event(), []
        self.input.post(lambda: (result.append(fn()), done.set()))
        self.assertTrue(done.wait(3))
        return result[0]

    def test_posted_work_runs_in_order_on_one_thread(self):
        self.start()
        seen = []
        for n in range(50):
            self.input.post(lambda n=n: seen.append((n, threading.get_ident())))
        me = self.on_thread(threading.get_ident)
        self.assertEqual(seen, [(n, me) for n in range(50)])
        self.assertNotEqual(me, threading.get_ident())

    def test_timers(self):
        self.start()
        seen, done = [], threading.Event()

        def schedule():
            self.input.later(40, lambda: (seen.append("late"), done.set()))
            cancelled = self.input.later(10, lambda: seen.append("cancelled"))
            self.input.later(10, lambda: seen.append("early"))
            self.input.cancel(cancelled)

        self.on_thread(schedule)
        self.assertTrue(done.wait(3))
        self.assertEqual(seen, ["early", "late"])

    def test_a_failure_is_logged_without_typed_text_and_the_thread_goes_on(self):
        self.start()
        with self.assertLogs("bangla_ai.windows", "ERROR") as logs:
            self.input.post(lambda: {}["gopon kotha"])
            self.assertEqual(self.on_thread(lambda: "alive"), "alive")
        self.assertIn("KeyError", logs.output[0])
        self.assertNotIn("gopon", logs.output[0])

    def key_event(self, vk=VK_A, flags=0, extra=0):
        """Call the hook the way Windows does, without touching the real keyboard."""
        event = win32.KBDLLHOOKSTRUCT(vkCode=vk, scanCode=0x1E, flags=flags, time=0, dwExtraInfo=extra)
        return self.input._key_event(0, 0x100, ctypes.addressof(event))

    def test_hook_keeps_or_passes_keys_as_told(self):
        seen = []
        self.start(on_key=lambda vk, scan, up: seen.append((vk, scan, up)) or vk == VK_A)
        self.assertEqual(self.key_event(VK_A), 1)
        self.assertEqual(self.key_event(VK_T, flags=0x80), 0)
        self.assertEqual(seen, [(VK_A, 0x1E, False), (VK_T, 0x1E, True)])

    def test_hook_does_not_see_our_own_typing(self):
        seen = []
        self.start(on_key=lambda *event: seen.append(event) or True)
        self.assertEqual(self.key_event(extra=sender.MARK), 0)
        self.assertEqual(seen, [])

    def test_a_failing_handler_lets_the_key_through(self):
        self.start(on_key=lambda *a: 1 / 0)
        with self.assertLogs("bangla_ai.windows", "ERROR"):
            self.assertEqual(self.key_event(), 0)

    def test_mouse_buttons_only(self):
        seen = []
        self.start(on_button=lambda x, y, down: seen.append((x, y, down)) or down)
        event = win32.MSLLHOOKSTRUCT(pt=win32.POINT(-5, 7), mouseData=0, flags=0, time=0, dwExtraInfo=0)
        move, left_down, right_up, wheel = 0x200, 0x201, 0x205, 0x20A
        results = [self.input._mouse_event(0, message, ctypes.addressof(event)) for message in (move, left_down, right_up, wheel)]
        self.assertEqual(results, [0, 1, 0, 0])
        self.assertEqual(seen, [(-5, 7, True), (-5, 7, False)])

    def test_keyboard_hook_is_renewed_and_removed(self):
        with mock.patch.object(hook, "RENEW_MS", 20):
            self.start()
            self.on_thread(lambda: self.input.hook_keys(True))
            first = self.on_thread(lambda: self.input._key_hook)
            self.assertTrue(first)
            renewed = threading.Event()
            self.on_thread(lambda: self.input.later(80, renewed.set))
            self.assertTrue(renewed.wait(3))
            self.assertNotEqual(self.on_thread(lambda: self.input._key_hook), first)
            self.on_thread(lambda: self.input.hook_keys(False))
            self.assertIsNone(self.on_thread(lambda: self.input._key_hook))

    def test_hotkey_taken_by_another_program_is_reported(self):
        first = self.start()
        combination = (2 | 1 | 4, 0x86)  # Ctrl+Alt+Shift+F23: nobody uses it
        self.assertTrue(self.on_thread(lambda: first.set_hotkey(*combination, lambda: None)))
        self.start()
        self.assertFalse(self.on_thread(lambda: self.input.set_hotkey(*combination, lambda: None)))

    def test_stop_ends_the_thread(self):
        self.start()
        self.on_thread(lambda: (self.input.hook_keys(True), self.input.hook_mouse(True)))
        self.input.stop()
        self.assertFalse(self.input.alive)
        self.assertIsNone(self.input._key_hook)
        self.assertIsNone(self.input._mouse_hook)
        self.input.stop()  # a second time does no harm


if __name__ == "__main__":
    unittest.main()
