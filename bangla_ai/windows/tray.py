"""The icon next to the clock with its menu, and the window that asks for the API key."""

import subprocess
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import ttk

import pystray
from PIL import Image, ImageDraw, ImageFont, ImageTk

from .. import keystore
from ..config import CONFIG_FILE
from . import autostart, log_failure

KEYS_PAGE = "https://platform.claude.com/keys/api-keys"


class Tray:
    def __init__(self, app, ui):
        self._app = app
        self._ui = ui
        self._key_window = None
        self._hotkey = "+".join(part.strip().capitalize() for part in app.config["toggle_hotkey"].split("+"))
        app.on_change = lambda: ui.post(self._refresh)

        def setting(label, name):
            return pystray.MenuItem(
                label, self._action(lambda: self._flip(name)), checked=lambda _: app.config[name]
            )

        self._icon = pystray.Icon("BanglaAI", _picture(False), self._title(), pystray.Menu(
            # The default item is also what a click on the icon does.
            pystray.MenuItem(f"Bangla ({self._hotkey})", self._action(app.toggle), checked=lambda _: app.on, default=True),
            setting("Claude suggestion", "claude_enabled"),
            setting("Porer kotha (Tab)", "inline_completion"),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("API key set korun...", self._action(self.ask_for_key)),
            pystray.MenuItem("API key muchun", self._action(self._remove_key)),
            pystray.MenuItem("Settings file khulun", self._action(lambda: subprocess.Popen(["notepad.exe", str(CONFIG_FILE)]))),
            pystray.MenuItem("Windows er sathe chalu", self._action(self._flip_autostart), checked=lambda _: autostart.is_on()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Bondho korun", self._action(ui.quit)),
        ))

    def start(self):
        self._icon.run_detached()

    def stop(self):
        self._icon.stop()

    def say(self, text):
        """Show a notification, as soon as the icon is there to show it."""

        def show():
            end = time.monotonic() + 30
            while not self._icon.visible and time.monotonic() < end:
                time.sleep(0.05)
            self._icon.notify(text, "Bangla AI")

        threading.Thread(target=show, name="notification", daemon=True).start()

    def hotkey_taken(self):
        self.say(f"{self._hotkey} onno program byabohar korche. Ei icon e click kore Bangla on/off korun, ba settings e onno key din.")

    def ask_for_key(self):
        self._ui.post(self._open_key_window)

    def _action(self, fn):
        def run(_icon, _item):
            try:
                fn()
            except Exception:
                log_failure("A menu item")

        return run

    def _title(self):
        return f"Bangla AI: {'Bangla' if self._app.on else 'English'} ({self._hotkey})"

    def _refresh(self):
        self._icon.icon = _picture(self._app.on)
        self._icon.title = self._title()
        self._icon.update_menu()

    def _flip(self, name):
        self._app.set_option(name, not self._app.config[name])
        self._icon.update_menu()

    def _flip_autostart(self):
        autostart.set_on(not autostart.is_on())
        self._icon.update_menu()

    # ----- API key -----

    def _save_key(self, key):
        keystore.store_api_key(key)
        self._app.key_changed()
        self.say("API key save hoyeche. Claude ekhon suggestion dibe.")

    def _remove_key(self):
        keystore.clear_api_key()
        self._app.key_changed()
        self.say("API key muche fela hoyeche. Offline suggestion cholbe.")

    def _open_key_window(self):
        if self._key_window and self._key_window.winfo_exists():
            self._key_window.lift()
            self._key_window.focus_force()
            return
        self._key_window = key_window(self._ui.root, self._save_key)


def key_window(root, save):
    """A small window that asks for the API key; save(key) runs when the user presses Save."""
    window = tk.Toplevel(root)
    window.title("Bangla AI: Claude API key")
    window.resizable(False, False)
    window.picture = ImageTk.PhotoImage(_picture(True), master=window)  # Tk does not keep it alive
    window.iconphoto(False, window.picture)
    frame = ttk.Frame(window, padding=16)
    frame.pack()

    ttk.Label(frame, justify="left", text=(
        "Claude er suggestion er jonno apnar Anthropic API key din.\n"
        "Key ta shudhu ei PC te, Windows Credential Manager e thakbe.\n"
        "Key na dileo offline Bangla typing cholbe."
    )).grid(row=0, column=0, columnspan=3, sticky="w")
    entry = ttk.Entry(frame, show="•", width=56)
    entry.grid(row=1, column=0, columnspan=3, pady=12, sticky="we")
    problem = ttk.Label(frame, foreground="#b42318")
    problem.grid(row=2, column=0, columnspan=3, sticky="w")

    def accept(_event=None):
        key = entry.get().strip()
        if not key:
            problem.configure(text="Age key ta ekhane paste korun.")
            return
        try:
            save(key)
        except OSError:
            log_failure("Saving the API key")
            problem.configure(text="Key ta save kora gelo na. Abar cheshta korun.")
            return
        window.destroy()

    ttk.Button(frame, text="Key kothay pabo?", command=lambda: webbrowser.open(KEYS_PAGE)).grid(row=3, column=0, sticky="w")
    ttk.Button(frame, text="Ekhon na", command=window.destroy).grid(row=3, column=1, sticky="e", padx=8)
    ttk.Button(frame, text="Save", command=accept, default="active").grid(row=3, column=2, sticky="e")
    frame.columnconfigure(0, weight=1)
    window.bind("<Return>", accept)
    window.bind("<Escape>", lambda _event: window.destroy())

    window.update_idletasks()
    x = (window.winfo_screenwidth() - window.winfo_reqwidth()) // 2
    y = (window.winfo_screenheight() - window.winfo_reqheight()) // 3
    window.geometry(f"+{x}+{y}")
    window.lift()
    window.focus_force()
    entry.focus_set()
    window.entry, window.accept, window.problem = entry, accept, problem
    return window


def _picture(on):
    """A white অ on blue while Bangla is on, on grey while it is off."""
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((1, 1, 62, 62), 14, fill="#1d5fd1" if on else "#7b8490")
    for name in ("Nirmala.ttc", "Nirmala.ttf", "vrinda.ttf"):  # by Windows version
        try:
            draw.text((32, 33), "অ", font=ImageFont.truetype(name, 46), fill="white", anchor="mm")
            return image
        except OSError:
            continue
    draw.text((32, 32), "B", font=ImageFont.load_default(40), fill="white", anchor="mm")
    return image
