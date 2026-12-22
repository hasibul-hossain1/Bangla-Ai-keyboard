"""Settings, and where they are kept."""

import json
import logging
import os
import sys
from pathlib import Path

log = logging.getLogger(__name__)

APP_NAME = "bangla-ai-ime"
VERSION = "0.1.0"


def _base_dir(env_var, fallback):
    value = os.environ.get(env_var)
    return Path(value) if value else Path.home() / fallback


if sys.platform == "win32":
    CONFIG_DIR = _base_dir("APPDATA", "AppData/Roaming") / APP_NAME
    DATA_DIR = CACHE_DIR = _base_dir("LOCALAPPDATA", "AppData/Local") / APP_NAME
else:
    CONFIG_DIR = _base_dir("XDG_CONFIG_HOME", ".config") / APP_NAME
    DATA_DIR = _base_dir("XDG_DATA_HOME", ".local/share") / APP_NAME
    CACHE_DIR = _base_dir("XDG_CACHE_HOME", ".cache") / APP_NAME
CONFIG_FILE = CONFIG_DIR / "config.json"
USER_DICT_FILE = DATA_DIR / "user_dict.json"
LOG_FILE = CACHE_DIR / "engine.log"

DEFAULTS = {
    # Claude model and how much it thinks. Haiku and low effort answer fastest,
    # which matters more than depth while typing.
    "model": "claude-haiku-5-5",
    "effort": "low",
    # Master switch for sending typed text to the Claude API.
    "claude_enabled": True,
    # Show Claude's continuation inline (Tab accepts, Esc dismisses).
    "inline_completion": True,
    # Select Claude's best guess when it arrives, so Space commits it.
    # Arrow keys still pick another candidate; a word you chose before for the same
    # letters stays selected instead.
    "auto_select_claude": True,
    # Pause (ms) after the last keystroke before asking Claude.
    "debounce_ms": 300,
    # How many characters before the cursor are sent as context.
    "context_chars": 120,
    # Take the context from the app's own text where the app shares it, so it follows the
    # cursor (mouse clicks too) and includes earlier or pasted text. Off: only text typed
    # with this keyboard since the cursor last moved is used.
    "context_from_app": True,
    # Next-word prediction only starts after this many typed words.
    "min_prediction_words": 1,
    "max_claude_words": 4,
    "request_timeout_seconds": 8.0,
    # Type 0-9 as Bangla digits.
    "bangla_digits": False,
    # Type "." as "।" (not after a digit).
    "dari_for_period": True,
}
if sys.platform == "win32":
    # Switches Bangla typing on and off. (On Linux the desktop's input source shortcut does.)
    DEFAULTS["toggle_hotkey"] = "ctrl+alt+b"


def _valid(value, default):
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, float):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if isinstance(default, int):
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, type(default))


def load_config():
    config = dict(DEFAULTS)
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            user = json.load(f)
    except FileNotFoundError:
        save_config(config)
        return config
    except (OSError, ValueError) as e:
        log.warning("Could not read %s, using defaults: %s", CONFIG_FILE, e)
        return config
    if not isinstance(user, dict):
        log.warning("Ignoring malformed %s", CONFIG_FILE)
        return config
    for key, default in DEFAULTS.items():
        if key not in user:
            continue
        if _valid(user[key], default):
            config[key] = float(user[key]) if isinstance(default, float) else user[key]
        else:
            log.warning("Ignoring invalid value for %r in %s", key, CONFIG_FILE)
    return config


def change_setting(name, value):
    """Change one setting in the file, and nothing else the user may have written there."""
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            settings = json.load(f)
        if not isinstance(settings, dict):
            raise ValueError("not a list of settings")
    except FileNotFoundError:
        settings = dict(DEFAULTS)
    except (OSError, ValueError) as e:
        # A typing mistake in the file: leave it for the user to mend.
        log.warning("%s was not saved, because %s cannot be read: %s", name, CONFIG_FILE, e)
        return
    settings[name] = value
    save_config(settings)


def save_config(config):
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG_FILE.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, CONFIG_FILE)
    except OSError as e:
        log.warning("Could not save %s: %s", CONFIG_FILE, e)
