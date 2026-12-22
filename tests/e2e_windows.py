"""Types with real key presses into real windows, through the whole Windows app.

    .venv\\Scripts\\python tests\\e2e_windows.py            two plain text windows
    .venv\\Scripts\\python tests\\e2e_windows.py --edge     a web page: text box, chat box, password
    .venv\\Scripts\\python tests\\e2e_windows.py --vscode   the VS Code editor

Opens its own test window and presses keys and mouse buttons for about 20 seconds; do not type
meanwhile. It checks before every key that its own window is in front and stops if it is not.
Claude is played by a stand-in: no network, no cost. The user's own settings, dictionary,
browser profile and editor are not touched.
"""

import argparse
import ctypes
import http.server
import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TEMP = tempfile.TemporaryDirectory(prefix="bangla-ai-e2e-", ignore_cleanup_errors=True)
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = TEMP.name  # before config is imported

from bangla_ai.config import DEFAULTS
from bangla_ai.dictionary import Dictionary
from bangla_ai.userdict import UserDict
from bangla_ai.windows import app as app_module
from bangla_ai.windows import keys
from bangla_ai.windows.focus import FocusReader
from bangla_ai.windows.popup import Popup, Ui
from bangla_ai.windows.win32 import (
    HWND, INPUT, KEYBDINPUT, MOUSEINPUT, POINT, RECT, kernel32, user32,
)

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
CODE = Path(os.path.expanduser("~")) / r"AppData\Local\Programs\Microsoft VS Code\Code.exe"
WORDS = "ami tumi bhalo achi kemon korbo jabo khabo desh manush boi pani".split()
BACKSPACE, TAB, ENTER, SHIFT, CONTROL, ALT, ESCAPE, SPACE, END = 0x08, 0x09, 0x0D, 0x10, 0x11, 0x12, 0x1B, 0x20, 0x23
DICTIONARY = Dictionary.load()


def first(roman):
    """What Space gives for these letters when nothing was learned."""
    return DICTIONARY.candidates(roman)[0]


class Claude:
    """Answers after a moment, like the real one, but always the same."""

    WORDS = {"hello": (["হ্যালো", "হেলো"], " বন্ধু"), "phone": (["ফোন"], "")}

    def __init__(self):
        self.status = None
        self.asked = []
        self.post = None

    def request(self, context, roman, callback):
        self.asked.append((context, roman))
        words, then = self.WORDS.get(roman, ([], "" if roman else "ভালো আছি"))
        answer = SimpleNamespace(words=words, completion=then)
        threading.Timer(0.12, lambda: self.post(lambda: callback(answer))).start()
        return True

    def shutdown(self):
        pass


class Interrupted(Exception):
    pass


class Hands:
    """Presses keys and mouse buttons the way a user does, but only in the test windows."""

    def __init__(self):
        self.windows = set()

    def ours(self):
        return user32.GetForegroundWindow() in self.windows

    def _send(self, *events):
        batch = (INPUT * len(events))(*events)
        user32.SendInput(len(events), batch, ctypes.sizeof(INPUT))

    def press(self, *vks, gap=0.004):
        for vk in vks:
            if not self.ours():
                raise Interrupted("another window came to the front")
            self._send(INPUT(type=1, ki=KEYBDINPUT(wVk=vk)))
            self._send(INPUT(type=1, ki=KEYBDINPUT(wVk=vk, dwFlags=2)))
            if gap:
                time.sleep(gap)

    def type(self, text, gap=0.004):
        self.press(*[ord(ch.upper()) for ch in text], gap=gap)

    def hold(self, modifiers, vk):
        if not self.ours():
            raise Interrupted("another window came to the front")
        for modifier in modifiers:
            self._send(INPUT(type=1, ki=KEYBDINPUT(wVk=modifier)))
        self.press(vk)
        for modifier in reversed(modifiers):
            self._send(INPUT(type=1, ki=KEYBDINPUT(wVk=modifier, dwFlags=2)))

    def move(self, x, y):
        wide, tall = user32.GetSystemMetrics(0) - 1, user32.GetSystemMetrics(1) - 1
        self._send(INPUT(type=0, mi=MOUSEINPUT(dx=round(x * 65535 / wide), dy=round(y * 65535 / tall), dwFlags=0x8001)))

    def click(self, x, y, times=1):
        self.move(x, y)
        for _ in range(times):
            self._send(INPUT(type=0, mi=MOUSEINPUT(dwFlags=0x0002)))
            time.sleep(0.02)
            self._send(INPUT(type=0, mi=MOUSEINPUT(dwFlags=0x0004)))
            time.sleep(0.05)


class Session:
    """The app under test, one window to type into, and the list of results."""

    def __init__(self):
        self.failures = 0
        self.hands = Hands()
        self.ui = Ui()
        self.popup = Popup(self.ui)
        self.claude = Claude()
        config = dict(DEFAULTS)
        self.app = app_module.App(
            config, DICTIONARY, UserDict(Path(TEMP.name) / "user_dict.json"), self.popup,
            FocusReader(config["context_chars"]), suggester=self.claude,
        )
        self.claude.post = self.app._input.post
        real_field, real_key, self.times = app_module.front_field, self.app._input._on_key, []

        def only_the_test_window():
            return real_field() if self.hands.ours() else None

        def timed(*event):
            started = time.perf_counter()
            try:
                return real_key(*event)
            finally:
                self.times.append((time.perf_counter() - started) * 1000)

        app_module.front_field = only_the_test_window
        self.app._input._on_key = timed

    def check(self, what, ok, detail=""):
        self.failures += not ok
        print(f"{'ok    ' if ok else 'FAILED'} {what}{'' if ok or detail == '' else f': {detail!r}'}", flush=True)

    def wait(self, check, seconds=3.0):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if check():
                return True
            time.sleep(0.01)
        return bool(check())

    def switch(self, on):
        """The way the user does it: with the hotkey."""
        if self.app.on != on:
            self.hands.hold([CONTROL, ALT], ord("B"))
        if not self.wait(lambda: self.app.on == on, 1):
            self.app.set_on(on)  # another copy of the app may hold the hotkey
            print("       (hotkey not available, switched without it)")
            self.wait(lambda: self.app.on == on, 1)

    def run(self, script):
        before, mouse = user32.GetForegroundWindow(), POINT()
        user32.GetCursorPos(ctypes.byref(mouse))

        def work():
            try:
                script(self)
                slow = max(self.times, default=0)
                self.check("no key was held up", slow < 60, f"{slow:.0f} ms")
                if self.times:
                    print(f"       ({len(self.times)} key events, middle {statistics.median(self.times):.2f} ms, slowest {slow:.1f} ms)")
            except Interrupted as e:
                self.failures += 1
                print("STOPPED:", e)
            except Exception as e:
                self.failures += 1
                print("BROKEN:", type(e).__name__, e)
                raise
            finally:
                self.ui.quit()

        self.app.start(keys.parse_hotkey("ctrl+alt+b"), hotkey_taken=lambda: None)
        threading.Thread(target=work, daemon=True).start()
        try:
            self.ui.run()
        finally:
            self.app.stop()
            user32.SetCursorPos(mouse.x, mouse.y)
            if before:
                user32.SetForegroundWindow(before)
        print("ALL OK" if not self.failures else f"{self.failures} FAILED")
        return 1 if self.failures else 0


# ----- plain text windows -----

TEXT_WINDOW = r'''
import json, tkinter as tk
root = tk.Tk(); root.title("Bangla AI test"); root.geometry("560x300+1300+60"); root.attributes("-topmost", True)
text = tk.Text(root, font=("Nirmala UI", 12), wrap="word"); text.pack(fill="both", expand=True); text.focus_set()
def say(kind, **more): print(json.dumps(dict(kind=kind, text=text.get("1.0", "end-1c"), **more)), flush=True)
def state():
    box = text.bbox("insert")
    say("state", insert=text.index("insert"), sel=[str(s) for s in text.tag_ranges("sel")],
        caret=box and [text.winfo_rootx() + box[0], text.winfo_rooty() + box[1], box[3]])
    root.after(30, state)
text.bind("<Button-1>", lambda e: say("click"), add="+"); text.bind("<Double-Button-1>", lambda e: say("double"), add="+")
text.bind("<Return>", lambda e: say("return"), add="+")
root.update(); say("ready", hwnd=int(root.wm_frame(), 16), x=text.winfo_rootx(), y=text.winfo_rooty()); state()
root.after(60000, root.destroy); root.mainloop()
'''


class TextWindow:
    """A window of another program, and what arrives in it."""

    def __init__(self, s, place):
        self.s, self.lines, self.state = s, [], {}
        code = TEXT_WINDOW.replace("560x300+1300+60", place)
        self.program = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, encoding="utf-8")
        threading.Thread(target=self._read, daemon=True).start()
        ready = self.came("ready")
        self.x, self.y, self.window = ready["x"], ready["y"], ready["hwnd"]
        s.hands.windows.add(self.window)
        s.wait(lambda: self.state)

    def _read(self):
        for line in self.program.stdout:
            self.lines.append(json.loads(line))
            if self.lines[-1]["kind"] == "state":
                self.state.update(self.lines[-1])

    def came(self, kind, since=0):
        self.s.wait(lambda: any(line["kind"] == kind for line in self.lines[since:]))
        return next((line for line in self.lines[since:] if line["kind"] == kind), {"text": None})


def push_to_front(window):
    """What a program does that brings itself to the front."""
    front = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
    here = kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(here, front, True)
    user32.SetForegroundWindow(HWND(window))
    user32.AttachThreadInput(here, front, False)


def text_windows(s):
    other = TextWindow(s, "420x170+1440+430")
    target = TextWindow(s, "560x300+1300+60")
    lines, state, came = target.lines, target.state, target.came
    try:
        s.hands.click(target.x + 300, target.y + 200)
        if not s.wait(lambda: user32.GetForegroundWindow() == target.window, 2):
            raise Interrupted("the test window did not get the focus")

        s.hands.type("ab")
        expected = "ab"
        s.check("off: keys are left alone", s.wait(lambda: state.get("text") == expected), state.get("text"))
        s.hands.press(SPACE)
        expected += " "

        s.switch(True)
        for gap in (0.012, 0.004, 0):
            for word in WORDS:
                s.hands.type(word, gap)
                s.hands.press(SPACE, gap=gap)
                expected += first(word) + " "
        s.check("36 words at three speeds, nothing lost or mixed up", s.wait(lambda: state["text"] == expected), state["text"])

        s.hands.type("desh")
        s.hands.press(ENTER)
        expected += first("desh")
        s.check("the word comes before Enter", came("return")["text"] == expected, came("return")["text"])
        expected += "\n"

        s.hands.hold([SHIFT], ord("T"))
        s.hands.type("ak")
        s.hands.hold([SHIFT], ord("1"))
        s.check("capital letters and signs typed with Shift", s.wait(lambda: state["text"] == expected + first("Tak") + "!"), state["text"])
        expected += first("Tak") + "!"
        s.hands.press(SPACE)
        expected += " "

        s.hands.type("manush")
        s.check("popup opens", s.wait(lambda: s.popup.area))
        s.wait(lambda: state["text"] == expected)

        def at_the_cursor():
            x, top, height = state["caret"]
            left, upper, _, _ = s.popup.area or (0, 0, 0, 0)
            return abs(left - x) < 12 and 0 <= upper - (top + height) < 14

        s.check("popup is at the cursor", s.wait(at_the_cursor, 0.5), (s.popup.area, state["caret"]))
        since = len(lines)
        s.hands.click(target.x + 60, target.y + 12)
        expected += first("manush")
        s.check("the word comes before a click", came("click", since)["text"] == expected, came("click", since)["text"])
        s.check("the click moves the cursor", s.wait(lambda: state["insert"].startswith("1.")), state["insert"])

        s.hands.hold([CONTROL], END)
        time.sleep(0.6)  # so that the next click does not count as a double-click
        s.hands.press(SPACE)
        s.hands.type("boi")
        since = len(lines)
        s.hands.click(target.x + 60, target.y + 12, times=2)
        expected += " " + first("boi")
        s.check("a double-click stays one", came("double", since)["text"] == expected, came("double", since)["text"])

        s.hands.hold([CONTROL], END)
        s.hands.press(SPACE)
        s.hands.type("hello")
        shown = lambda: s.app._composer._shown
        s.check("Claude's word shows up by itself", s.wait(lambda: ("হ্যালো", True) in shown().rows), shown())
        s.hands.press(SPACE)
        expected += " হ্যালো "
        s.check("and Space takes it", s.wait(lambda: state["text"] == expected), state["text"])
        s.check("what comes next shows up by itself", s.wait(lambda: s.popup.area and shown().ghost), shown())
        s.hands.press(TAB)
        expected += "ভালো আছি"
        s.check("and Tab takes it", s.wait(lambda: state["text"] == expected), state["text"])
        s.check("Claude got the text before the cursor", s.claude.asked[-1][0].endswith(" হ্যালো "), s.claude.asked[-1])

        s.hands.press(SPACE)
        s.hands.type("bhalo")
        s.wait(lambda: s.popup.area)
        left, top, right, bottom = s.popup.area
        row = next(y for y in range(top, bottom) if s.popup.hit(left + 40, y) == ("row", 1))
        second = shown().rows[1][0]
        s.hands.click(left + 40, row + 8)
        expected += " " + second
        s.check("a candidate can be clicked", s.wait(lambda: state["text"] == expected), state["text"])
        s.check("and what comes next is offered after it", s.wait(lambda: shown().ghost), shown())
        s.hands.press(ESCAPE)
        s.check("Esc closes the popup", s.wait(lambda: s.popup.area is None))

        s.hands.press(SPACE)
        s.hands.type("bishwobiddaloy")
        s.hands.click(other.x + 200, other.y + 100)
        expected += " " + first("bishwobiddaloy")
        s.check("a click into another window: the whole word is in first", s.wait(lambda: state["text"] == expected), state["text"])
        s.check("and the other window has the focus and no text",
                s.wait(lambda: user32.GetForegroundWindow() == other.window) and other.state["text"] == "", other.state["text"])

        s.hands.click(target.x + 300, target.y + 250)
        s.wait(lambda: user32.GetForegroundWindow() == target.window)
        s.hands.press(SPACE)
        s.hands.type("manush")
        s.wait(lambda: s.popup.area)
        push_to_front(other.window)
        s.check("another window pushes itself to the front", s.wait(lambda: user32.GetForegroundWindow() == other.window))
        time.sleep(0.15)
        s.hands.press(ENTER)
        s.check("it gets the user's keys but not the word", s.wait(lambda: other.state["text"] == "\n"), other.state["text"])
        s.hands.click(target.x + 300, target.y + 250)
        s.wait(lambda: user32.GetForegroundWindow() == target.window)
        time.sleep(0.15)
        s.check("back again the word is still there", shown().roman == "manush" and state["text"] == expected + " ", (shown(), state["text"]))
        s.hands.press(SPACE)
        expected += f" {first('manush')} "
        s.check("and Space takes it", s.wait(lambda: state["text"] == expected), state["text"])

        s.hands.type("ami")
        s.switch(False)
        expected += first("ami")
        s.check("switching off keeps the word", s.wait(lambda: state["text"] == expected), state["text"])
        s.hands.type("xy")
        expected += "xy"
        s.check("off again", s.wait(lambda: state["text"] == expected), state["text"])
        s.check("the window kept the focus", user32.GetForegroundWindow() == target.window)
    finally:
        target.program.kill()
        other.program.kill()


# ----- a web page -----

PAGE = """<!doctype html><meta charset=utf-8><title>Bangla AI test page</title>
<style>body{margin:12px;font:16px 'Nirmala UI'} textarea,input,#chat{display:block;width:600px;margin:0 0 12px;font:16px 'Nirmala UI';border:1px solid #888}
textarea{height:60px} #chat{height:50px} button{font:16px 'Nirmala UI'}</style>
<textarea id=area></textarea><p id=message>রহিম: গোপন কথা</p><div id=chat contenteditable></div><button id=send>Send</button><input id=pass type=password>
<script>
const $=id=>document.getElementById(id), val=id=>$(id).value??$(id).innerText; let sent=[];
const state=()=>({area:val('area'),chat:val('chat'),pass:val('pass'),sent,at:document.activeElement.id});
$('send').addEventListener('mousedown',()=>sent.push(val('chat')));
const box={}; for(const id of ['area','chat','send','pass']){const b=$(id).getBoundingClientRect();box[id]=[b.left+b.width/2,b.top+b.height/2];}
const m=$('message').getBoundingClientRect(), message=[m.left+60,m.top+m.height/2];
setInterval(()=>fetch('/state',{method:'POST',body:JSON.stringify({...state(),box,message,width:innerWidth,height:innerHeight})}),40);
</script>"""


def web_page(s):
    state = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("content-type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(PAGE.encode())

        def do_POST(self):
            state.update(json.loads(self.rfile.read(int(self.headers["content-length"]))))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = subprocess.Popen([
        EDGE, f"--app=http://127.0.0.1:{server.server_port}/", f"--user-data-dir={TEMP.name}\\edge", "--no-first-run",
        "--no-default-browser-check", "--disable-sync", "--window-position=1000,40", "--window-size=720,460",
    ], env=clean_environment())
    try:
        window = find_window(s, "Bangla AI test page")
        s.wait(lambda: state, 8)
        s.hands.windows.add(window)
        user32.SetWindowPos(HWND(window), HWND(-1), 0, 0, 0, 0, 0x0013)  # on top, where it is
        time.sleep(0.3)
        frame = RECT()
        user32.GetWindowRect(window, ctypes.byref(frame))
        border = (frame.right - frame.left - state["width"]) / 2

        def go(name):
            x, y = state["box"][name]
            s.hands.click(frame.left + border + x, frame.bottom - border - state["height"] + y)

        go("pass")
        if not s.wait(s.hands.ours, 2):
            raise Interrupted("the test page did not get the focus")
        s.switch(True)
        s.hands.type("hunter", gap=0.03)  # right after the browser was opened: the hardest case
        s.check("password arrives as typed", s.wait(lambda: state["pass"] == "hunter"), state["pass"])
        time.sleep(0.5)
        s.check("nothing about a password goes to Claude", s.claude.asked == [], s.claude.asked)

        go("area")
        s.wait(lambda: not s.app._password)
        expected = ""
        for gap in (0.012, 0):
            for word in WORDS:
                s.hands.type(word, gap)
                s.hands.press(SPACE, gap=gap)
                expected += first(word) + " "
        s.check("24 words at two speeds", s.wait(lambda: state["area"] == expected), state["area"])
        s.hands.type("hello")
        s.check("popup opens", s.wait(lambda: s.popup.area))
        s.check("Claude's word shows up by itself", s.wait(lambda: ("হ্যালো", True) in s.app._composer._shown.rows))
        s.hands.press(SPACE)
        s.check("and Space takes it", s.wait(lambda: state["area"] == expected + "হ্যালো "), state["area"])
        s.hands.hold([SHIFT], ord("T"))
        s.hands.type("ak")
        s.hands.hold([SHIFT], ord("1"))
        s.check("capital letters and signs typed with Shift", s.wait(lambda: state["area"].endswith(first("Tak") + "!")), state["area"])

        # A click on a message: no text box has the focus, but the page has a cursor there.
        x, y = state["message"]
        s.hands.click(frame.left + border + x, frame.bottom - border - state["height"] + y)
        s.wait(lambda: state["at"] == "")
        s.claude.asked.clear()
        s.hands.type("k")
        s.wait(lambda: s.claude.asked)
        s.check("Claude does not see a message that was clicked", s.claude.asked == [("", "k")], s.claude.asked)
        s.hands.press(BACKSPACE)

        go("chat")
        s.claude.asked.clear()
        s.hands.type("ami")
        s.hands.press(SPACE)
        s.hands.type("bhalo")
        s.wait(lambda: s.claude.asked)
        s.check("Claude sees the chat box but not the page around it", s.claude.asked == [(first("ami") + " ", "bhalo")], s.claude.asked)
        go("send")
        message = f"{first('ami')} {first('bhalo')}"
        s.check("Send right after the last letter sends the whole message", s.wait(lambda: state["sent"]) and state["sent"][0].replace("\xa0", " ") == message, state["sent"])

        go("pass")
        s.claude.asked.clear()
        s.hands.press(END)
        s.hands.type("two", gap=0.03)
        s.check("password again", s.wait(lambda: state["pass"] == "huntertwo"), state["pass"])
        time.sleep(0.5)
        s.check("still nothing goes to Claude", s.claude.asked == [], s.claude.asked)
        go("area")
        s.wait(lambda: not s.app._password)
        before = state["area"]
        s.hands.type("ami")
        s.hands.press(SPACE)
        s.check("Bangla is back after the password", s.wait(lambda: len(state["area"]) > len(before) and first("ami") in state["area"]), state["area"])
        s.switch(False)
    finally:
        end_process(browser)
        server.shutdown()


# ----- VS Code -----

def editor(s):
    note = Path(TEMP.name) / "bangla-test.txt"
    note.touch()
    code = subprocess.Popen([
        str(CODE), "--user-data-dir", TEMP.name + r"\code", "--extensions-dir", TEMP.name + r"\extensions",
        "--disable-workspace-trust", "--skip-welcome", "--skip-release-notes", "-n", str(note),
    ], env=clean_environment(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        window = find_window(s, "bangla-test.txt", 20)
        s.hands.windows.add(window)
        user32.SetWindowPos(HWND(window), HWND(-1), 200, 60, 800, 540, 0x0010)
        time.sleep(1.5)
        s.hands.click(640, 340)
        if not s.wait(s.hands.ours, 2):
            raise Interrupted("VS Code did not get the focus")
        s.switch(True)
        expected = ""
        for word in WORDS:
            s.hands.type(word)
            s.hands.press(SPACE)
            expected += first(word) + " "
        s.hands.press(ENTER)
        s.hands.type("hello")
        s.check("popup opens", s.wait(lambda: s.popup.area))
        s.check("Claude's word shows up by itself", s.wait(lambda: ("হ্যালো", True) in s.app._composer._shown.rows))
        s.hands.press(TAB)
        expected += "\nহ্যালো বন্ধু"
        time.sleep(0.3)
        s.hands.hold([CONTROL], ord("S"))
        saved = lambda: note.read_text(encoding="utf-8").replace("\r\n", "\n")
        s.check("the file has exactly what was typed", s.wait(lambda: saved() == expected), saved())
        s.switch(False)
    finally:
        end_process(code)


def clean_environment():
    """Without what a surrounding Electron app may have set, which confuses Edge and VS Code."""
    return {k: v for k, v in os.environ.items() if not k.startswith(("ELECTRON", "VSCODE", "CLAUDE"))}


def end_process(process):
    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)


def find_window(s, title, seconds=12):
    found = []
    callback = ctypes.WINFUNCTYPE(ctypes.c_int, HWND, ctypes.c_ssize_t)

    def look(window, _):
        text = ctypes.create_unicode_buffer(300)
        user32.GetWindowTextW(HWND(window), text, 300)
        if title in text.value and user32.IsWindowVisible(HWND(window)):
            found.append(window)
        return 1

    if not s.wait(lambda: user32.EnumWindows(callback(look), 0) and found, seconds):
        raise RuntimeError(f"no window with {title!r}")
    return found[0]


if __name__ == "__main__":
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("--edge", action="store_true")
    options.add_argument("--vscode", action="store_true")
    chosen = options.parse_args()
    sys.exit(Session().run(web_page if chosen.edge else editor if chosen.vscode else text_windows))
