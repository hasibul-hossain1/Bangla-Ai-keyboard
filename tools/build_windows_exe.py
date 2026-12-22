"""Build dist/BanglaAI: a folder with BanglaAI.exe that runs without Python installed.

    .venv\\Scripts\\python -m pip install pyinstaller
    .venv\\Scripts\\python tools\\build_windows_exe.py
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import comtypes.client

from bangla_ai.windows.tray import _picture


def main():
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    icon = build / "BanglaAI.ico"
    _picture(True).resize((256, 256)).save(icon, sizes=[(n, n) for n in (16, 24, 32, 48, 64, 256)])

    # comtypes writes these modules when they are first needed; take them along ready-made.
    comtypes.client.GetModule("oleacc.dll")
    comtypes.client.GetModule("UIAutomationCore.dll")

    failed = subprocess.call([
        sys.executable, "-m", "PyInstaller", str(ROOT / "run_windows.pyw"),
        "--name", "BanglaAI", "--noconsole", "--noconfirm", "--clean", "--log-level", "WARN",
        "--icon", str(icon),
        "--add-data", f"{ROOT / 'bangla_ai' / 'data' / 'words.txt'};bangla_ai/data",
        "--collect-submodules", "comtypes.gen",
        "--hidden-import", "pystray._win32",
        "--distpath", str(ROOT / "dist"), "--workpath", str(build), "--specpath", str(build),
    ], cwd=ROOT)
    if failed:
        return failed

    # The antivirus holds a new program back while it scans it, which can take a minute. Start
    # it once now, so that the user does not have to wait for that.
    program = ROOT / "dist" / "BanglaAI" / "BanglaAI.exe"
    print("Antivirus scan er jonno ekbar chaliye dekhchi (1 minute lagte pare) ...", flush=True)
    failed = subprocess.call([str(program), "--help"])
    print(f"Hoye geche: {program}" if not failed else f"BanglaAI.exe chollo na (code {failed}).")
    return failed


if __name__ == "__main__":
    sys.exit(main())
