"""The typing rules: key presses in, Bangla words, popup contents and Claude requests out.

Pure logic that knows nothing about Windows, so it can be tested anywhere. The rules are
those of the Linux engine (bangla_ai/engine.py): when one changes, change the other too.
All calls come from one thread, the one that owns the keyboard hook.
"""

from typing import NamedTuple

from .. import phonetic
from ..context import before_cursor

PAGE_SIZE = 9
CONTEXT_KEEP = 400
BANGLA_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")

WAITING = "✦ …"
PROBLEMS = {
    "no-key": "✦ API key set kora nei",
    "auth": "✦ API key thik nei",
    "no-credit": "✦ API credit sesh",
    "rate-limit": "✦ rate limit, ektu por",
    "offline": "✦ offline",
    "error": "✦ Claude error",
}


class Key(NamedTuple):
    """A key press.

    name: "char" (a printable character), "digit" (1-9 above the letters), "backspace",
    "enter", "tab", "escape", "up", "down", "pageup", "pagedown" or "other".
    """

    name: str
    char: str = ""


class Reply(NamedTuple):
    """What to do with a key or click: type `text` into the app first; then let the key or
    click itself through, unless `swallow` is set."""

    swallow: bool
    text: str = ""


class View(NamedTuple):
    """What the popup shows."""

    roman: str = ""  # the letters typed so far
    rows: tuple = ()  # ((word, is it from Claude), ...): one page of candidates
    selected: int = 0  # index into rows
    page: tuple = (1, 1)  # (this page, number of pages)
    ghost: str = ""  # what Claude expects to come next
    note: str = ""  # "waiting" sign or what is wrong with Claude

    @property
    def visible(self):
        return bool(self.roman or self.ghost)


def _unique(words):
    return list(dict.fromkeys(word for word in words if word))


class Composer:
    def __init__(self, config, dictionary, userdict, host):
        """host provides:

        later(ms, fn) -> timer, cancel(timer)
        look(callback)       callback(text before the cursor, or None if the app shares none)
        ask(context, roman, callback) -> bool    like Suggester.request
        status               Suggester.status
        show(view)           the popup's new contents
        learned()            the user dictionary changed
        """
        self._config = config
        self._dictionary = dictionary
        self._userdict = userdict
        self._host = host

        self._buffer = ""  # Latin letters of the word being typed
        self._local = []  # candidates from the dictionaries and the phonetic rules
        self._learned = []  # words the user picked before for this buffer
        self._claude_words = []  # candidates from Claude for the current buffer
        self._candidates = []  # what the popup offers, in order
        self._index = 0  # the selected candidate
        self._chosen = False  # the user moved the selection
        self._ghost = ""  # the continuation Claude offers
        self._context = ""  # text typed since the cursor last moved
        self._generation = 0  # bumped on every change so late answers are dropped
        self._timer = None
        self._waiting = False
        self._shown = View()

    @property
    def composing(self):
        """Is there an unfinished word in the popup?"""
        return bool(self._buffer)

    # ----- keys and clicks -----

    def key(self, key, shortcut=False, moved=False):
        """A key went down.

        shortcut: Ctrl, Alt or Win is held. moved: the cursor is probably somewhere else than
        at the last key (another window or field, or a click since then).
        """
        if moved:
            self._lose_track()
        reply = self._key(key, shortcut)
        self._show()
        return reply

    def _key(self, key, shortcut):
        if shortcut:
            text = self._end_word()
            self._lose_track()
            return Reply(False, text)
        if self._ghost and key.name == "tab":
            return Reply(True, self._take_ghost())
        if self._ghost and key.name == "escape":
            self._ghost = ""
            return Reply(True)
        if self._ghost.startswith(" ") and key.char == " " and not self._buffer:
            # Typing the space the continuation starts with keeps the rest of it on screen.
            rest = self._ghost[1:]
            self._commit(" ")
            self._ghost = rest
            if not rest:
                self._schedule()
            return Reply(False)
        self._ghost = ""

        ch = key.char
        if ch.isalpha() or (self._buffer and ch and ch in "`^:"):
            self._buffer += ch
            self._buffer_changed()
            return Reply(True)
        if self._buffer:
            return self._key_in_word(key)
        return self._key_between_words(key)

    def _key_in_word(self, key):
        if key.name == "backspace":
            self._buffer = self._buffer[:-1]
            if self._buffer:
                self._buffer_changed()
            else:
                self._commit("")
                self._schedule()
            return Reply(True)
        if key.name == "escape":
            # Keep the Latin letters as typed (handy for an English word).
            text = self._commit(self._buffer)
            self._schedule()
            return Reply(True, text)
        if key.name == "digit":
            return self._pick(self._page_start() + int(key.char) - 1)
        if key.name in ("up", "down", "pageup", "pagedown"):
            self._move(key.name)
            return Reply(True)
        if key.char:
            # Space, punctuation or a digit ends the word.
            text = self._end_word(self._convert(key.char, self._selected_word()))
            self._schedule()
            return Reply(True, text)
        # Enter, Tab, arrows and other keys: finish the word, then let the app handle the key.
        text = self._end_word()
        if key.name == "enter":
            self._remember("\n")
        else:
            self._lose_track()
        return Reply(False, text)

    def _key_between_words(self, key):
        self._invalidate()
        if key.char:
            converted = self._convert(key.char, self._context)
            self._remember(converted)
            self._schedule()
            return Reply(False) if converted == key.char else Reply(True, converted)
        if key.name == "backspace":
            self._context = self._context[:-1]
            self._schedule()
        elif key.name == "enter":
            self._remember("\n")
        else:
            self._lose_track()
        return Reply(False)

    def modifier(self):
        """Ctrl, Alt or Win went down: the word must be in the app before the shortcut."""
        text = self._end_word()
        self._show()
        return Reply(False, text)

    def click(self):
        """A mouse button went down outside the popup."""
        text = self._end_word()
        self._lose_track()
        self._show()
        return Reply(False, text)

    def pick(self, row):
        """A candidate in the popup was clicked."""
        reply = self._pick(self._page_start() + row)
        self._show()
        return reply

    def accept(self):
        """The continuation in the popup was clicked."""
        text = self._take_ghost() if self._ghost else ""
        self._show()
        return Reply(True, text)

    def finish(self):
        """Bangla typing is being switched off."""
        text = self._end_word()
        self._lose_track()
        self._show()
        return Reply(True, text)

    def password(self):
        """The field turned out to be a password field: give it the letters as typed."""
        text = self._commit(self._buffer)
        self._lose_track()
        self._show()
        return Reply(True, text)

    def left(self):
        """The user is, or may be, somewhere else now. The word being typed stays in the popup.

        Claude is only asked again after the next key: until the user types there, the text in
        the new place is not ours to read.
        """
        self._lose_track()
        self._show()

    def set_option(self, name, value):
        """Switch "claude_enabled" or "inline_completion" on or off."""
        self._config[name] = value
        if not value:
            self._invalidate()
            self._ghost = ""
            if name == "claude_enabled" and self._buffer:
                self._claude_words = []
                self._rebuild()
        self._show()

    # ----- candidates -----

    def _buffer_changed(self):
        self._invalidate()
        self._claude_words = []
        self._chosen = False
        self._learned = self._userdict.exact(self._buffer)
        self._local = _unique(
            self._learned
            + self._dictionary.candidates(self._buffer)
            + self._userdict.completions(self._buffer)
        )
        self._rebuild()
        self._schedule()

    def _rebuild(self):
        previous = self._selected_word() if self._chosen else None
        # The local default stays first so Space is predictable; Claude's words come next.
        self._candidates = _unique(self._local[:1] + self._claude_words + self._local[1:])
        self._index = 0
        if previous in self._candidates:
            self._index = self._candidates.index(previous)
        elif self._config["auto_select_claude"] and self._claude_words and not self._learned:
            # Claude's best guess, unless the user already taught us what these letters mean.
            self._index = self._candidates.index(self._claude_words[0])

    def _selected_word(self):
        if self._index < len(self._candidates):
            return self._candidates[self._index]
        return phonetic.transliterate(self._buffer) if self._buffer else ""

    def _page_start(self):
        return self._index - self._index % PAGE_SIZE

    def _move(self, name):
        last = len(self._candidates) - 1
        index = self._index
        if name == "up":
            index = max(index - 1, 0)
        elif name == "down":
            index = min(index + 1, last)
        elif name == "pageup" and self._page_start() > 0:
            index -= PAGE_SIZE
        elif name == "pagedown" and self._page_start() + PAGE_SIZE <= last:
            index = min(index + PAGE_SIZE, last)
        if index != self._index:
            self._index = index
            self._chosen = True

    def _pick(self, index):
        if index >= len(self._candidates):
            return Reply(True)
        self._index = index
        text = self._end_word()
        self._schedule()
        return Reply(True, text)

    # ----- Claude -----

    def _schedule(self):
        """Ask Claude after the usual pause: about the word being typed, or what comes next."""
        if not self._config["claude_enabled"]:
            return
        if not self._buffer and not self._config["inline_completion"]:
            return
        self._timer = self._host.later(self._config["debounce_ms"], self._look)

    def _look(self):
        self._timer = None
        generation = self._generation
        self._host.look(lambda before: self._ask(generation, before))

    def _ask(self, generation, before):
        if generation != self._generation:
            return
        context = before_cursor(before, None, None, self._context)[-self._config["context_chars"]:]
        if not self._buffer:
            enough = len(context.split()) >= self._config["min_prediction_words"]
            if not enough or not phonetic.has_bangla(context):
                return
        self._waiting = self._host.ask(
            context, self._buffer, lambda result: self._answered(generation, context, result)
        )
        self._show()

    def _answered(self, generation, context, result):
        if generation != self._generation:
            return  # the user kept typing; this answer is stale
        self._waiting = False
        if result is not None:
            if self._buffer:
                self._claude_words = result.words
                self._rebuild()
            if self._config["inline_completion"]:
                self._ghost = result.completion
                if not self._buffer and context[-1:].isspace():
                    self._ghost = self._ghost.lstrip()
        self._show()

    def _invalidate(self):
        """Whatever Claude was asked no longer fits."""
        self._generation += 1
        self._waiting = False
        if self._timer is not None:
            self._host.cancel(self._timer)
            self._timer = None

    # ----- text on its way to the app -----

    def _end_word(self, suffix=""):
        """The selected word, remembered as the user's choice, plus `suffix`. "" between words."""
        if not self._buffer:
            return ""
        word = self._selected_word()
        if word:
            self._userdict.learn(self._buffer, word)
            self._host.learned()
        return self._commit(word + suffix)

    def _take_ghost(self):
        ghost = self._ghost
        text = self._end_word(ghost) if self._buffer else self._commit(ghost)
        self._schedule()  # and what comes after that
        return text

    def _commit(self, text):
        """`text` replaces the word being typed."""
        self._invalidate()
        self._remember(text)
        self._buffer = ""
        self._local = []
        self._learned = []
        self._claude_words = []
        self._candidates = []
        self._index = 0
        self._chosen = False
        self._ghost = ""
        return text

    def _convert(self, ch, before):
        if ch == "." and self._config["dari_for_period"] and not before[-1:].isdigit():
            return "।"
        if ch.isdigit() and self._config["bangla_digits"]:
            return ch.translate(BANGLA_DIGITS)
        return ch

    def _remember(self, text):
        self._context = (self._context + text)[-CONTEXT_KEEP:]

    def _lose_track(self):
        """The cursor is, or may be, somewhere else."""
        self._invalidate()
        self._ghost = ""
        self._context = ""

    # ----- popup -----

    def _show(self):
        view = self._view()
        if view != self._shown:
            self._shown = view
            self._host.show(view)

    def _view(self):
        if not self._buffer:
            return View(ghost=self._ghost)
        start = self._page_start()
        claude = set(self._claude_words)
        note = ""
        if self._config["claude_enabled"]:
            note = WAITING if self._waiting else PROBLEMS.get(self._host.status, "")
        return View(
            roman=self._buffer,
            rows=tuple((word, word in claude) for word in self._candidates[start:start + PAGE_SIZE]),
            selected=self._index - start,
            page=(start // PAGE_SIZE + 1, max(1, -(-len(self._candidates) // PAGE_SIZE))),
            ghost=self._ghost,
            note=note,
        )
