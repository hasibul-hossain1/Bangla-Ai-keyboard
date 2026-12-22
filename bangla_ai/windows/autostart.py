"""Starting the app when the user signs in to Windows."""

import sys
import winreg
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "BanglaAI"


def command():
    """The command that starts this copy of the app, without asking the user anything."""
    if getattr(sys, "frozen", False):  # built with PyInstaller
        return f'"{sys.executable}" --startup'
    python = Path(sys.executable).with_name("pythonw.exe")  # the one without a console window
    launcher = Path(__file__).resolve().parents[2] / "run_windows.pyw"
    return f'"{python}" "{launcher}" --startup'


def is_on():
    """Does Windows start this copy of the app? (Not if the entry is for a folder it was in before.)"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, NAME)[0] == command()
    except OSError:
        return False


def set_on(on):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, command())
            return
        try:
            winreg.DeleteValue(key, NAME)
        except FileNotFoundError:
            pass
