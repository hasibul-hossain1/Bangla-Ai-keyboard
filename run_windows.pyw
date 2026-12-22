"""Double-click this to start Bangla AI on Windows. (BanglaAI.exe is built from it too.)"""

import ctypes
import importlib.util
import subprocess
import sys
from pathlib import Path


def start():
    venv = Path(__file__).resolve().parent / ".venv" / "Scripts" / "pythonw.exe"
    if not importlib.util.find_spec("comtypes") and venv.exists() and Path(sys.executable) != venv:
        # Double-clicked: Windows used the Python installed on the PC, but the packages are
        # in the project's own environment.
        subprocess.Popen([str(venv), __file__, *sys.argv[1:]])
        return 0
    from bangla_ai.__main__ import main

    return main(["--tray", *sys.argv[1:]])


try:
    code = start()
except Exception as e:
    # There is no console to show an error in.
    text = f"Bangla AI chalu holo na.\n\n{type(e).__name__}: {e}"
    if isinstance(e, ImportError):
        text += "\n\nAge package install korun:\npy -m venv .venv\n.venv\\Scripts\\python -m pip install -r requirements-windows.txt"
    ctypes.windll.user32.MessageBoxW(None, text, "Bangla AI", 0x10)
    code = 1
sys.exit(code)
