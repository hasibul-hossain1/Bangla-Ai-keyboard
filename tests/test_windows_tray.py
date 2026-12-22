"""The tray menu and the window that asks for the API key."""

import importlib.util
import sys
import time
import unittest
from unittest import mock

if sys.platform != "win32":
    SKIP_REASON = "Windows only"
elif not importlib.util.find_spec("pystray"):
    SKIP_REASON = "needs the packages in requirements-windows.txt"
else:
    SKIP_REASON = None
    import tkinter

    from bangla_ai.config import DEFAULTS
    from bangla_ai.windows import tray as tray_module


@unittest.skipIf(SKIP_REASON, SKIP_REASON)
class MenuTest(unittest.TestCase):
    def setUp(self):
        self.app = mock.Mock(config=dict(DEFAULTS), on=False)
        self.posted = []  # what the tray wants done on the window thread
        self.ui = mock.Mock(post=self.posted.append)
        self.tray = tray_module.Tray(self.app, self.ui)
        self.say, self.tray.say = self.tray.say, mock.Mock()

    def item(self, start):
        return next(item for item in self.tray._icon.menu.items if item.text.startswith(start))

    def test_click_on_the_icon_switches_bangla(self):
        item = self.item("Bangla (Ctrl+Alt+B)")
        self.assertTrue(item.default)
        self.assertFalse(item.checked)
        item(self.tray._icon)
        self.app.toggle.assert_called_once_with()

    def test_icon_and_title_follow_the_state(self):
        off = self.tray._icon.icon.tobytes()
        self.assertIn("English", self.tray._icon.title)
        self.app.on = True
        self.app.on_change()  # comes from the thread that must not wait for the taskbar
        self.assertEqual(self.tray._icon.icon.tobytes(), off)
        self.posted.pop()()
        self.assertNotEqual(self.tray._icon.icon.tobytes(), off)
        self.assertIn("Bangla", self.tray._icon.title.partition(":")[2])
        self.assertTrue(self.item("Bangla (").checked)

    def test_claude_settings(self):
        for label, name in (("Claude suggestion", "claude_enabled"), ("Porer kotha", "inline_completion")):
            self.assertTrue(self.item(label).checked)
            self.item(label)(self.tray._icon)
            self.app.set_option.assert_called_with(name, False)

    def test_removing_the_key(self):
        with mock.patch.object(tray_module.keystore, "clear_api_key") as clear:
            self.item("API key muchun")(self.tray._icon)
        clear.assert_called_once_with()
        self.app.key_changed.assert_called_once_with()

    def test_a_failing_item_is_logged(self):
        self.app.toggle.side_effect = OSError("no")
        with self.assertLogs("bangla_ai.windows", "ERROR"):
            self.item("Bangla (")(self.tray._icon)

    def test_a_message_waits_for_the_icon(self):
        icon = self.tray._icon = mock.Mock(visible=False)
        self.say("hello")
        time.sleep(0.15)
        icon.notify.assert_not_called()
        icon.visible = True
        end = time.monotonic() + 2
        while not icon.notify.called and time.monotonic() < end:
            time.sleep(0.01)
        icon.notify.assert_called_once_with("hello", "Bangla AI")

    def test_settings_open_in_notepad(self):
        with mock.patch.object(tray_module.subprocess, "Popen") as start:
            self.item("Settings")(self.tray._icon)
        start.assert_called_once_with(["notepad.exe", str(tray_module.CONFIG_FILE)])

    def test_quit(self):
        self.item("Bondho")(self.tray._icon)
        self.ui.quit.assert_called_once_with()

    def test_hotkey_problem_names_the_hotkey(self):
        self.tray.hotkey_taken()
        self.assertIn("Ctrl+Alt+B", self.tray.say.call_args.args[0])


@unittest.skipIf(SKIP_REASON, SKIP_REASON)
class KeyWindowTest(unittest.TestCase):
    def setUp(self):
        self.root = tkinter.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.saved = []
        with mock.patch.object(tkinter.Misc, "focus_force"):  # leave the user's focus alone
            self.window = tray_module.key_window(self.root, self.saved.append)
        self.window.withdraw()

    def test_key_is_hidden_and_saved_without_spaces(self):
        self.assertEqual(self.window.entry.cget("show"), "•")
        self.window.entry.insert(0, "  sk-ant-test \n")
        self.window.accept()
        self.assertEqual(self.saved, ["sk-ant-test"])
        self.assertFalse(self.window.winfo_exists())

    def test_empty_key_is_not_saved(self):
        self.window.accept()
        self.assertEqual(self.saved, [])
        self.assertTrue(self.window.problem.cget("text"))
        self.assertTrue(self.window.winfo_exists())

    def test_window_stays_open_if_saving_fails(self):
        def fail(key):
            raise OSError(f"cannot save {key}")

        with mock.patch.object(tkinter.Misc, "focus_force"):
            window = tray_module.key_window(self.root, fail)
        window.withdraw()
        window.entry.insert(0, "sk-ant-secret")
        with self.assertLogs("bangla_ai.windows", "ERROR") as logs:
            window.accept()
        self.assertNotIn("sk-ant-secret", "".join(logs.output))
        self.assertTrue(window.winfo_exists())


if __name__ == "__main__":
    unittest.main()
