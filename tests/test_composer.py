"""The typing rules of the Windows version: keys in, text out. Runs on any system."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from bangla_ai.config import DEFAULTS
from bangla_ai.dictionary import Dictionary
from bangla_ai.userdict import UserDict
from bangla_ai.windows.composer import Composer, Key, Reply

DICTIONARY = Dictionary.load()

TAB, ENTER, ESCAPE = Key("tab"), Key("enter"), Key("escape")
BACKSPACE, UP, DOWN, PAGE_DOWN, PAGE_UP = Key("backspace"), Key("up"), Key("down"), Key("pagedown"), Key("pageup")


class FakeHost:
    """Stands in for the app around the composer: timers and Claude answer when told to."""

    def __init__(self):
        self.status = None
        self.before = None  # the text before the cursor, if the app shares it
        self.view = None
        self.asked = []
        self.looks = 0
        self.saves = 0
        self.timers = {}

    def later(self, ms, fn):
        timer = max(self.timers, default=0) + 1
        self.timers[timer] = (ms, fn)
        return timer

    def cancel(self, timer):
        del self.timers[timer]

    def look(self, callback):
        self.looks += 1
        callback(self.before)

    def ask(self, context, roman, callback):
        self.asked.append((context, roman))
        self.answer_to = callback
        return True

    def show(self, view):
        self.view = view

    def learned(self):
        self.saves += 1

    def pause(self):
        """The user stops typing long enough for every timer to run out."""
        timers, self.timers = self.timers, {}
        for _, fn in timers.values():
            fn()

    def answer(self, *words, then=""):
        self.answer_to(SimpleNamespace(words=list(words), completion=then))


class ComposerCase(unittest.TestCase):
    def start(self, **settings):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.host = FakeHost()
        self.userdict = UserDict(Path(folder.name) / "user_dict.json")
        self.composer = Composer(dict(DEFAULTS, **settings), DICTIONARY, self.userdict, self.host)
        self.app = ""  # what the app's text field shows

    def press(self, key, **how):
        reply = self.composer.key(key, **how)
        self.app += reply.text
        if not reply.swallow:
            if key.name == "backspace":
                self.app = self.app[:-1]
            elif key.name == "enter":
                self.app += "\n"
            else:
                self.app += key.char
        return reply

    def type(self, text):
        for ch in text:
            self.press(Key("digit" if ch in "123456789" else "char", ch))

    def words(self):
        return [word for word, _ in self.host.view.rows]

    def selected(self):
        return self.host.view.rows[self.host.view.selected][0]


class TypingTest(ComposerCase):
    def test_letters_wait_in_the_popup(self):
        self.start()
        self.type("ami")
        self.assertEqual(self.app, "")
        self.assertEqual(self.host.view.roman, "ami")
        self.assertEqual(self.selected(), "আমি")

    def test_space_puts_the_word_in_the_app(self):
        self.start()
        self.type("ami bhalo ")
        self.assertEqual(self.app, "আমি ভালো ")
        self.assertFalse(self.host.view.visible)

    def test_number_picks_that_candidate(self):
        self.start()
        self.type("bhalo")
        second = self.words()[1]
        self.type("2")
        self.assertEqual(self.app, second)

    def test_number_with_no_such_candidate_does_nothing(self):
        self.start()
        self.type("ami9")
        self.assertEqual(self.app, "")
        self.assertEqual(self.host.view.roman, "ami")

    def test_arrow_moves_the_selection(self):
        self.start()
        self.type("bhalo")
        self.press(UP)  # already at the top: stays
        self.press(DOWN)
        second = self.words()[1]
        self.assertEqual(self.selected(), second)
        self.type(" ")
        self.assertEqual(self.app, second + " ")

    def test_pages(self):
        self.start()
        self.type("pro")
        self.assertEqual(len(self.words()), 9)
        self.assertEqual(self.host.view.page, (1, 2))
        self.press(PAGE_DOWN)
        self.assertEqual(self.host.view.page, (2, 2))
        first_of_page = self.words()[0]
        self.press(PAGE_DOWN)  # the last page: stays
        self.assertEqual(self.host.view.page, (2, 2))
        self.type("1")
        self.assertEqual(self.app, first_of_page)

    def test_page_up_goes_back(self):
        self.start()
        self.type("pro")
        first = self.words()
        self.press(PAGE_DOWN)
        self.press(PAGE_UP)
        self.assertEqual(self.words(), first)

    def test_page_keys_stay_put_at_the_ends(self):
        self.start()
        self.type("pro")
        self.press(DOWN)
        second = self.selected()
        self.press(PAGE_UP)
        self.assertEqual(self.selected(), second)

        self.start()
        self.type("pro")
        self.host.pause()
        self.host.answer("প্রায়", "প্রেম", "প্রভু")  # so that the second page has several rows
        self.press(PAGE_DOWN)
        chosen = self.selected()
        self.press(PAGE_DOWN)
        self.assertEqual(self.selected(), chosen)

    def test_capital_letters_matter(self):
        self.start()
        self.type("Tak ")
        self.assertEqual(self.app, "টাক ")

    def test_signs_inside_a_word(self):
        self.start()
        self.type("du:kho ")
        self.assertEqual(self.app, "দুঃখ ")

    def test_escape_keeps_the_latin_letters(self):
        self.start()
        self.type("hello")
        self.assertEqual(self.press(ESCAPE), Reply(True, "hello"))
        self.assertFalse(self.host.view.visible)
        self.assertEqual(self.userdict.exact("hello"), [])

    def test_backspace_edits_the_letters_then_the_app(self):
        self.start()
        self.type("ab ")
        done = self.app
        self.type("mi")
        self.press(BACKSPACE)
        self.assertEqual(self.host.view.roman, "m")
        self.press(BACKSPACE)
        self.assertFalse(self.host.view.visible)
        self.assertEqual(self.app, done)
        self.press(BACKSPACE)
        self.assertEqual(self.app, done[:-1])

    def test_full_stop_becomes_a_dari(self):
        self.start()
        self.type("ami.")
        self.assertEqual(self.app, "আমি।")
        self.type(" .")
        self.assertEqual(self.app, "আমি। ।")

    def test_full_stop_after_a_number_stays(self):
        self.start()
        self.type("10.5")
        self.assertEqual(self.app, "10.5")

    def test_bangla_digits_when_asked_for(self):
        self.start(bangla_digits=True)
        self.type("5 ")
        self.assertEqual(self.app, "৫ ")

    def test_enter_ends_the_word_first(self):
        self.start()
        self.type("ami")
        self.assertEqual(self.press(ENTER), Reply(False, "আমি"))
        self.assertEqual(self.app, "আমি\n")

    def test_other_keys_end_the_word_first(self):
        for key in (TAB, Key("other")):
            self.start()
            self.type("ami")
            self.assertEqual(self.composer.key(key), Reply(False, "আমি"))

    def test_keys_go_to_the_app_when_no_word_is_being_typed(self):
        self.start()
        for key in (TAB, ENTER, ESCAPE, UP, DOWN, PAGE_UP, BACKSPACE, Key("other"), Key("char", " "), Key("digit", "3")):
            self.assertEqual(self.composer.key(key), Reply(False, ""), key)
        self.assertIsNone(self.host.view)  # and the popup is left alone

    def test_a_picked_word_comes_first_next_time(self):
        self.start()
        self.type("bhalo2")
        picked = self.app
        self.assertEqual(self.host.saves, 1)
        self.type("bhalo")
        self.assertEqual(self.selected(), picked)


class ClaudeTest(ComposerCase):
    def test_asks_once_typing_pauses(self):
        self.start()
        self.type("ami bhalo")
        self.assertEqual(self.host.asked, [])
        self.assertEqual([ms for ms, _ in self.host.timers.values()], [300])
        self.host.pause()
        self.assertEqual(self.host.asked, [("আমি ", "bhalo")])
        self.assertEqual(self.host.view.note, "✦ …")

    def test_context_goes_on_after_enter(self):
        self.start()
        self.type("ami")
        self.press(ENTER)
        self.type("bhalo")
        self.host.pause()
        self.assertEqual(self.host.asked, [("আমি\n", "bhalo")])

    def test_text_shared_by_the_app_is_the_context(self):
        self.start(context_chars=6)
        self.host.before = "কাল সে খুব "
        self.type("bhalo")
        self.host.pause()
        self.assertEqual(self.host.asked, [("ে খুব ", "bhalo")])

    def test_first_word_of_the_answer_is_selected(self):
        self.start()
        self.type("hello")
        local = self.words()[0]
        self.host.pause()
        self.host.answer("হ্যালো", "হেলো")
        self.assertEqual(self.host.view.rows[:3], ((local, False), ("হ্যালো", True), ("হেলো", True)))
        self.assertEqual(self.host.view.note, "")
        self.type(" ")
        self.assertEqual(self.app, "হ্যালো ")

    def test_a_word_picked_before_stays_selected(self):
        self.start()
        self.userdict.learn("hello", "হেল্লো")
        self.type("hello")
        self.host.pause()
        self.host.answer("হ্যালো")
        self.assertEqual(self.selected(), "হেল্লো")

    def test_the_users_own_selection_stays(self):
        self.start()
        self.type("bhalo")
        self.host.pause()
        self.press(DOWN)
        mine = self.selected()
        self.host.answer("ভালোবাসা")
        self.assertEqual(self.selected(), mine)

    def test_auto_select_can_be_off(self):
        self.start(auto_select_claude=False)
        self.type("hello")
        local = self.selected()
        self.host.pause()
        self.host.answer("হ্যালো")
        self.assertEqual(self.selected(), local)

    def test_a_late_answer_is_dropped(self):
        self.start()
        self.type("hell")
        self.host.pause()
        self.type("o")
        before = self.host.view
        self.host.answer("নরক", then=" আছে")
        self.assertEqual(self.host.view, before)

    def test_a_late_look_at_the_app_is_dropped(self):
        self.start()
        waiting = []
        self.host.look = waiting.append
        self.type("hell")
        self.host.pause()
        self.type("o")
        waiting[0]("আমি ")
        self.assertEqual(self.host.asked, [])

    def test_nothing_is_read_or_sent_when_claude_is_off(self):
        self.start(claude_enabled=False)
        self.type("ami bhalo")
        self.host.pause()
        self.assertEqual((self.host.looks, self.host.asked), (0, []))

    def test_problems_are_shown_in_the_popup(self):
        notes = set()
        for status in ("no-key", "auth", "no-credit", "rate-limit", "offline", "error"):
            self.start()
            self.type("ami")
            self.host.pause()
            self.host.status = status
            self.host.answer_to(None)
            self.assertIn("✦", self.host.view.note, status)
            notes.add(self.host.view.note)
            self.assertEqual(self.selected(), "আমি")
        self.assertEqual(len(notes), 6)


class ContinuationTest(ComposerCase):
    def predict(self, text="ami ", then="ভালো আছি", **settings):
        self.start(**settings)
        self.type(text)
        self.host.pause()
        self.host.answer(then=then)

    def test_tab_takes_the_word_and_what_follows(self):
        self.start()
        self.type("bhalo")
        self.host.pause()
        self.host.answer("ভালো", then=" আছি")
        self.assertEqual(self.host.view.ghost, " আছি")
        self.assertEqual(self.press(TAB), Reply(True, "ভালো আছি"))

    def test_next_words_are_offered_after_a_word(self):
        self.predict()
        self.assertEqual(self.host.asked, [("আমি ", "")])
        self.assertTrue(self.host.view.visible)
        self.assertEqual((self.host.view.roman, self.host.view.rows), ("", ()))
        self.press(TAB)
        self.assertEqual(self.app, "আমি ভালো আছি")
        self.host.pause()
        self.assertEqual(self.host.asked[-1], ("আমি ভালো আছি", ""))

    def test_no_double_space(self):
        self.predict(then=" ভালো আছি")
        self.assertEqual(self.host.view.ghost, "ভালো আছি")

    def test_escape_only_drops_the_continuation(self):
        self.start()
        self.type("bhalo")
        self.host.pause()
        self.host.answer("ভালো", then=" আছি")
        self.assertEqual(self.press(ESCAPE), Reply(True, ""))
        self.assertEqual((self.host.view.roman, self.host.view.ghost), ("bhalo", ""))

    def test_escape_reaches_the_app_when_nothing_is_offered(self):
        self.predict()
        self.press(ESCAPE)
        self.assertFalse(self.host.view.visible)
        self.assertEqual(self.press(ESCAPE), Reply(False, ""))

    def test_typing_on_drops_it(self):
        for key in (Key("char", "t"), ENTER, BACKSPACE, Key("other"), Key("digit", "4")):
            self.predict()
            self.press(key)
            self.assertEqual(self.host.view.ghost, "", key)

    def test_typing_its_first_space_keeps_the_rest(self):
        self.predict(text="ami1", then=" ভালো আছি")
        self.assertEqual(self.press(Key("char", " ")), Reply(False, ""))
        self.assertEqual(self.host.view.ghost, "ভালো আছি")
        self.press(TAB)
        self.assertEqual(self.app, "আমি ভালো আছি")

    def test_can_be_turned_off(self):
        self.start(inline_completion=False)
        self.type("ami ")
        self.host.pause()
        self.assertEqual(self.host.asked, [])
        self.type("bhalo")
        self.host.pause()
        self.host.answer("ভালো", then=" আছি")
        self.assertEqual(self.host.view.ghost, "")

    def test_needs_some_bangla_before_the_cursor(self):
        self.start()
        self.type("10 ")
        self.host.pause()
        self.assertEqual(self.host.asked, [])

    def test_needs_enough_words(self):
        self.start(min_prediction_words=2)
        self.type("ami ")
        self.host.pause()
        self.assertEqual(self.host.asked, [])
        self.type("bhalo ")
        self.host.pause()
        self.assertEqual(self.host.asked, [("আমি ভালো ", "")])


class NothingLostTest(ComposerCase):
    def test_shortcut_key_ends_the_word_before_it_goes_down(self):
        self.start()
        self.type("ami")
        self.assertEqual(self.composer.modifier(), Reply(False, "আমি"))
        self.assertEqual(self.composer.modifier(), Reply(False, ""))

    def test_shortcuts_reach_the_app_and_end_the_context(self):
        self.start()
        self.type("ami ")
        self.assertEqual(self.press(Key("char", "v"), shortcut=True).swallow, False)
        self.type("bhalo")
        self.host.pause()
        self.assertEqual(self.host.asked, [("", "bhalo")])

    def test_click_ends_the_word_first(self):
        self.start()
        self.type("ami")
        self.assertEqual(self.composer.click(), Reply(False, "আমি"))
        self.assertFalse(self.host.view.visible)
        self.assertEqual(self.composer.click(), Reply(False, ""))

    def test_click_drops_a_continuation(self):
        self.start()
        self.type("ami ")
        self.host.pause()
        self.host.answer(then="ভালো")
        self.assertEqual(self.composer.click(), Reply(False, ""))
        self.assertFalse(self.host.view.visible)

    def test_clicking_a_candidate_picks_it(self):
        self.start()
        self.type("bhalo")
        second = self.words()[1]
        self.assertEqual(self.composer.pick(1), Reply(True, second))
        self.assertEqual(self.userdict.exact("bhalo"), [second])

    def test_clicking_the_continuation_takes_it(self):
        self.start()
        self.type("bhalo")
        self.host.pause()
        self.host.answer("ভালো", then=" আছি")
        self.assertEqual(self.composer.accept(), Reply(True, "ভালো আছি"))

    def test_switching_off_ends_the_word(self):
        self.start()
        self.type("ami")
        self.assertEqual(self.composer.finish().text, "আমি")
        self.assertFalse(self.host.view.visible)

    def test_word_survives_another_window_coming_to_the_front(self):
        self.start()
        self.type("ami bhalo")
        self.composer.left()
        self.assertEqual(self.host.view.roman, "bhalo")
        self.host.pause()
        self.assertEqual(self.host.looks, 0)  # nobody typed there: its text is not ours to read
        self.type(" ")
        self.assertEqual(self.app, "আমি ভালো ")

    def test_knows_whether_a_word_is_being_typed(self):
        self.start()
        self.assertFalse(self.composer.composing)
        self.type("ami")
        self.assertTrue(self.composer.composing)
        self.type(" ")
        self.assertFalse(self.composer.composing)

    def test_old_context_does_not_follow_to_another_window(self):
        self.start()
        self.type("ami ")
        self.composer.left()
        self.type("bhalo")
        self.host.pause()
        self.assertEqual(self.host.asked, [("", "bhalo")])

    def test_old_context_does_not_follow_a_click(self):
        self.start()
        self.type("ami ")
        self.press(Key("char", "k"), moved=True)
        self.host.pause()
        self.assertEqual(self.host.asked, [("", "k")])

    def test_password_letters_go_to_the_field_untouched(self):
        self.start()
        self.type("ami")
        self.assertEqual(self.composer.password().text, "ami")
        self.assertFalse(self.host.view.visible)
        self.assertEqual(self.userdict.exact("ami"), [])
        self.host.pause()
        self.assertEqual(self.host.asked, [])

    def test_turning_claude_off_removes_its_words(self):
        self.start()
        self.type("hello")
        self.host.pause()
        self.host.answer("হ্যালো", then=" ভাই")
        self.composer.set_option("claude_enabled", False)
        self.assertNotIn("হ্যালো", self.words())
        self.assertEqual(self.host.view.ghost, "")
        self.type("o")
        self.assertEqual(self.host.timers, {})


if __name__ == "__main__":
    unittest.main()
