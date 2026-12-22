"""Where the Windows version keeps its settings and the API key."""

import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from bangla_ai import config

ROOT = Path(__file__).resolve().parent.parent
TEST_TARGET = "BanglaAI/unit-test"  # never the entry the app uses


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class CredentialsTest(unittest.TestCase):
    def setUp(self):
        from bangla_ai.windows import credentials

        self.credentials = credentials
        self.addCleanup(credentials.delete, TEST_TARGET)

    def test_reads_back_what_was_written(self):
        self.credentials.write(TEST_TARGET, "tester", "sk-ant-পরীক্ষা")
        self.assertEqual(self.credentials.read(TEST_TARGET), "sk-ant-পরীক্ষা")

    def test_writing_again_replaces_the_secret(self):
        self.credentials.write(TEST_TARGET, "tester", "a long first secret")
        self.credentials.write(TEST_TARGET, "tester", "second")
        self.assertEqual(self.credentials.read(TEST_TARGET), "second")

    def test_missing_entry_reads_as_none(self):
        self.assertIsNone(self.credentials.read(TEST_TARGET))

    def test_delete_tells_whether_there_was_an_entry(self):
        self.credentials.write(TEST_TARGET, "tester", "secret")
        self.assertTrue(self.credentials.delete(TEST_TARGET))
        self.assertIsNone(self.credentials.read(TEST_TARGET))
        self.assertFalse(self.credentials.delete(TEST_TARGET))


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class KeystoreTest(unittest.TestCase):
    def test_api_key_goes_to_the_credential_manager(self):
        from bangla_ai import keystore
        from bangla_ai.windows import credentials

        original = keystore.WINDOWS_TARGET
        self.addCleanup(setattr, keystore, "WINDOWS_TARGET", original)
        self.addCleanup(credentials.delete, TEST_TARGET)
        keystore.WINDOWS_TARGET = TEST_TARGET

        self.assertIsNone(keystore.load_api_key())
        self.assertEqual(keystore.store_api_key("sk-ant-test\n"), "Windows Credential Manager")
        self.assertEqual(keystore.load_api_key(), "sk-ant-test")
        keystore.clear_api_key()
        self.assertIsNone(keystore.load_api_key())


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class ConfigPathsTest(unittest.TestCase):
    def test_settings_and_data_folders(self):
        code = (
            "import json; from bangla_ai import config as c;"
            "print(json.dumps([str(c.CONFIG_FILE), str(c.USER_DICT_FILE), str(c.LOG_FILE), c.DEFAULTS['toggle_hotkey']]))"
        )
        env = dict(os.environ, APPDATA=r"X:\roaming", LOCALAPPDATA=r"X:\local")
        done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), [
            r"X:\roaming\bangla-ai-ime\config.json",
            r"X:\local\bangla-ai-ime\user_dict.json",
            r"X:\local\bangla-ai-ime\engine.log",
            "ctrl+alt+b",
        ])


class ChangeSettingTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "config.json"
        for name, value in (("CONFIG_DIR", self.file.parent), ("CONFIG_FILE", self.file)):
            patch = mock.patch.object(config, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_only_that_setting_changes(self):
        self.file.write_text('{"model": "claude-sonnet-5-5", "mine": 1}', encoding="utf-8")
        config.change_setting("claude_enabled", False)
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")),
                         {"model": "claude-sonnet-5-5", "mine": 1, "claude_enabled": False})

    def test_a_file_with_a_typing_mistake_is_left_for_the_user_to_mend(self):
        broken = '{"model": "claude-sonnet-5-5" "claude_enabled": true}'
        self.file.write_text(broken, encoding="utf-8")
        with self.assertLogs("bangla_ai.config", "WARNING"):
            config.change_setting("claude_enabled", False)
        self.assertEqual(self.file.read_text(encoding="utf-8"), broken)

    def test_no_file_yet(self):
        config.change_setting("claude_enabled", False)
        self.assertEqual(config.load_config(), dict(config.DEFAULTS, claude_enabled=False))


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class AutostartTest(unittest.TestCase):
    def setUp(self):
        import winreg

        from bangla_ai.windows import autostart

        self.autostart = autostart
        original = autostart.RUN_KEY
        autostart.RUN_KEY = r"Software\BanglaAI-unit-test"  # not where Windows looks
        self.addCleanup(setattr, autostart, "RUN_KEY", original)
        winreg.CreateKey(winreg.HKEY_CURRENT_USER, autostart.RUN_KEY)
        self.addCleanup(winreg.DeleteKey, winreg.HKEY_CURRENT_USER, autostart.RUN_KEY)

    def test_on_and_off(self):
        self.assertFalse(self.autostart.is_on())
        self.autostart.set_on(True)
        self.assertTrue(self.autostart.is_on())
        self.autostart.set_on(False)
        self.assertFalse(self.autostart.is_on())
        self.autostart.set_on(False)  # already off: no harm

    def test_a_moved_program_counts_as_off(self):
        self.autostart.set_on(True)
        self.addCleanup(self.autostart.set_on, False)
        with mock.patch.object(self.autostart, "command", lambda: '"X:\\elsewhere\\BanglaAI.exe" --startup'):
            self.assertFalse(self.autostart.is_on())

    def test_command_runs_the_launcher_without_a_console(self):
        python, launcher, *rest = shlex.split(self.autostart.command().replace("\\", "/"))
        self.assertEqual(Path(python).name, "pythonw.exe")
        self.assertTrue(Path(launcher).is_file(), launcher)
        self.assertEqual(rest, ["--startup"])

    def test_command_of_the_built_program(self):
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", r"C:\My Apps\BanglaAI.exe"):
            self.assertEqual(self.autostart.command(), r'"C:\My Apps\BanglaAI.exe" --startup')


class CommandLineTest(unittest.TestCase):
    def test_tray_starts_the_windows_app(self):
        from bangla_ai import __main__ as command_line

        if sys.platform != "win32":
            with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
                command_line.main(["--tray"])
            return
        with mock.patch.object(command_line, "_run_tray", return_value=0) as run:
            self.assertEqual(command_line.main(["--tray"]), 0)
            self.assertEqual(command_line.main(["--tray", "--startup"]), 0)
        self.assertEqual([call.kwargs for call in run.call_args_list], [{"ask_for_key": True}, {"ask_for_key": False}])


if __name__ == "__main__":
    unittest.main()
