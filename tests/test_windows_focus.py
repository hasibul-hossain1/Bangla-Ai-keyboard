"""Reading the cursor, the text before it and password fields from other apps."""

import sys
import threading
import time
import unittest
from types import SimpleNamespace

ON_WINDOWS = sys.platform == "win32"
if ON_WINDOWS:
    from bangla_ai.windows import focus

START, END = 0, 1


class FakeRange:
    """A text range as UI Automation has it, over a plain string."""

    def __init__(self, page, start, end, editable=True):
        self.page, self.ends, self.editable = page, [start, end], editable

    def Clone(self):
        return FakeRange(self.page, *self.ends, self.editable)

    def GetAttributeValue(self, attribute):
        assert attribute == 40015  # is it read-only?
        return not self.editable if isinstance(self.editable, bool) else object()

    def MoveEndpointByRange(self, mine, other, theirs):
        self.ends[mine] = other.ends[theirs]

    def MoveEndpointByUnit(self, which, unit, count):
        self.ends[which] = max(0, min(self.ends[which] + count, len(self.page)))

    def CompareEndpoints(self, mine, other, theirs):
        return self.ends[mine] - other.ends[theirs]

    def GetText(self, most):
        return self.page[self.ends[0]:self.ends[1]][:most]


class FakeTextPattern:
    """A text field that is part of a longer page, as browsers report a chat box."""

    def __init__(self, page, field, selection, editable=True):
        self.DocumentRange = FakeRange(page, *field, editable)
        self.selection = [FakeRange(page, *selection, editable)]

    def GetSelection(self):
        return self

    @property
    def Length(self):
        return len(self.selection)

    def GetElement(self, index):
        return self.selection[index]


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class TextBeforeTest(unittest.TestCase):
    PAGE = "Rahim: gopon kotha\nআমি ভালো আছি\nSend"

    def before(self, cursor, chars=120, end=None, field=(19, 32)):
        return focus.text_before(FakeTextPattern(self.PAGE, field, (cursor, end or cursor)), chars)

    def test_text_of_the_field_up_to_the_cursor(self):
        self.assertEqual(self.PAGE[19:32], "আমি ভালো আছি\n")
        self.assertEqual(self.before(28), "আমি ভালো ")

    def test_never_the_rest_of_the_page(self):
        self.assertEqual(self.before(19), "")
        self.assertNotIn("gopon", self.before(31))

    def test_only_as_much_as_asked_for(self):
        self.assertEqual(self.before(28, chars=5), self.PAGE[23:28])

    def test_selected_text_is_not_before_the_cursor(self):
        self.assertEqual(self.before(23, end=28), "আমি ")

    def test_web_page_spaces_become_plain_ones(self):
        page = "আমি\xa0ভালো\xa0"
        pattern = FakeTextPattern(page, (0, len(page)), (len(page), len(page)))
        self.assertEqual(focus.text_before(pattern, 120), "আমি ভালো ")

    def test_field_without_a_cursor(self):
        pattern = FakeTextPattern(self.PAGE, (19, 32), (19, 19))
        pattern.selection = []
        self.assertIsNone(focus.text_before(pattern, 120))


EDIT, DOCUMENT, WINDOW, PANE = 50004, 50030, 50032, 50033


class FakeElement:
    """The focused element as UI Automation reports it."""

    def __init__(self, kind, password=False, pattern=None, box=(100, 200, 500, 230)):
        self.CurrentControlType = kind
        self.CurrentIsPassword = password
        self.CurrentBoundingRectangle = SimpleNamespace(**dict(zip(("left", "top", "right", "bottom"), box)))
        self.pattern = pattern

    def GetFocusedElement(self):
        return self

    def GetCurrentPattern(self, pattern_id):
        return self.pattern and SimpleNamespace(QueryInterface=lambda interface: self.pattern)


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class FieldTest(unittest.TestCase):
    def field(self, element, read_text=True):
        reader = focus.FocusReader(chars=120, read_text=read_text)
        reader._automation, reader._text_pattern = element, None
        return reader._field()

    def pattern(self, text="আমি ভালো ", editable=True):
        return FakeTextPattern(text, (0, len(text)), (len(text), len(text)), editable)

    def test_a_text_box(self):
        self.assertEqual(self.field(FakeElement(EDIT, pattern=self.pattern())), (False, "আমি ভালো ", (100, 200, 30)))

    def test_a_password_box_is_never_read(self):
        password, before, _ = self.field(FakeElement(EDIT, password=True, pattern=self.pattern("hunter")))
        self.assertEqual((password, before), (True, None))

    def test_a_browser_that_is_waking_up_does_not_count_as_an_answer(self):
        for kind in (PANE, WINDOW):
            self.assertEqual(self.field(FakeElement(kind, pattern=self.pattern()))[:2], (None, None))

    def test_a_page_without_a_text_box_in_use_is_not_read(self):
        page = self.pattern("Rahim: gopon kotha", editable=False)
        self.assertEqual(self.field(FakeElement(DOCUMENT, pattern=page))[:2], (False, None))

    def test_a_field_that_does_not_say_whether_it_can_be_edited_is_not_read(self):
        self.assertIsNone(self.field(FakeElement(DOCUMENT, pattern=self.pattern(editable="?")))[1])

    def test_a_whole_document_that_can_be_edited_is_read(self):
        self.assertEqual(self.field(FakeElement(DOCUMENT, pattern=self.pattern()))[1], "আমি ভালো ")

    def test_reading_can_be_switched_off(self):
        self.assertEqual(self.field(FakeElement(EDIT, pattern=self.pattern()), read_text=False)[:2], (False, None))

    def test_a_field_without_text_access(self):
        self.assertEqual(self.field(FakeElement(EDIT))[:2], (False, None))


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class FocusReaderTest(unittest.TestCase):
    def start(self, read=None):
        reader = focus.FocusReader(chars=120, read_text=False)  # never the user's own text in a test
        if read:
            reader._read = read
        reader.start()
        self.addCleanup(reader.stop)
        return reader

    def test_always_finds_a_place_for_the_popup(self):
        answers, done = [], threading.Event()
        self.start().look(lambda info: (answers.append(info), done.set()))
        self.assertTrue(done.wait(5))
        info = answers[0]
        self.assertIsNone(info.before)
        self.assertIn(info.password, (True, False, None))
        self.assertEqual([type(n) for n in info.caret], [int, int, int])

    def test_only_the_newest_waiting_question_is_answered(self):
        asked, release, answers = [], threading.Event(), []

        def slow_read():
            asked.append(1)
            release.wait(3)
            return focus.FocusInfo()

        reader = self.start(slow_read)
        reader.look(lambda info: answers.append("first"))
        while not asked:
            time.sleep(0.005)
        reader.look(lambda info: answers.append("second"))
        reader.look(lambda info: answers.append("third"))
        release.set()
        end = time.monotonic() + 3
        while len(answers) < 2 and time.monotonic() < end:
            time.sleep(0.005)
        time.sleep(0.05)
        self.assertEqual(answers, ["first", "third"])

    def test_goes_on_after_a_failure(self):
        results = iter([1 / 1, None])
        done = threading.Event()

        def read():
            if next(results):
                raise OSError("gopon kotha")
            return focus.FocusInfo(password=False)

        reader = self.start(read)
        with self.assertLogs("bangla_ai.windows", "ERROR") as logs:
            reader.look(lambda info: self.fail("no answer expected"))
            end = time.monotonic() + 3
            while not logs.output and time.monotonic() < end:
                time.sleep(0.005)
        self.assertNotIn("gopon", logs.output[0])
        reader.look(lambda info: done.set())
        self.assertTrue(done.wait(3))

    def test_stop(self):
        reader = self.start(focus.FocusInfo)
        reader.stop()
        self.assertFalse(reader.alive)
        reader.look(lambda info: self.fail("stopped"))


if __name__ == "__main__":
    unittest.main()
