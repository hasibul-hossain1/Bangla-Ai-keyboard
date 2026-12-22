"""The popup: where it goes, what can be clicked, and that it never takes the focus."""

import sys
import threading
import time
import unittest

ON_WINDOWS = sys.platform == "win32"
if ON_WINDOWS:
    from bangla_ai.windows import popup, win32
    from bangla_ai.windows.composer import View

SCREEN = (0, 0, 1920, 1040)
CONTINUATION = "আছি, তুমি কেমন আছো"


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class PlaceTest(unittest.TestCase):
    def test_just_below_the_cursor(self):
        x, y = popup.place((300, 200, 20), (250, 180), SCREEN)
        self.assertEqual(x, 300)
        self.assertTrue(220 <= y <= 230, y)

    def test_above_when_there_is_no_room_below(self):
        x, y = popup.place((300, 1000, 20), (250, 180), SCREEN)
        self.assertTrue(1000 - 190 <= y <= 1000 - 180, y)

    def test_stays_on_the_screen_at_the_right_edge(self):
        x, _ = popup.place((1900, 200, 20), (250, 180), SCREEN)
        self.assertEqual(x, 1920 - 250)

    def test_second_screen_to_the_left(self):
        x, _ = popup.place((-1930, 200, 20), (250, 180), (-1920, 0, 0, 1040))
        self.assertEqual(x, -1920)

    def test_too_tall_for_the_screen(self):
        _, y = popup.place((300, 500, 20), (250, 900), (0, 0, 800, 600))
        self.assertEqual(y, 0)


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class PopupTest(unittest.TestCase):
    VIEW = None

    def setUp(self):
        self.ui = popup.Ui()
        self.popup = popup.Popup(self.ui)
        self.addCleanup(self.ui.root.destroy)
        self.view = View(roman="bhalo", rows=(("ভালো", True), ("ভাল", False), ("ভালোই", False)), ghost=CONTINUATION)

    def drive(self, script):
        """Run the main loop while `script` works from another thread, as in the real app."""
        problems = []

        def run():
            try:
                script()
            except BaseException as e:
                problems.append(e)
            finally:
                self.ui.quit()

        threading.Thread(target=run, daemon=True).start()
        self.ui.run()
        if problems:
            raise problems[0]

    def wait(self, check):
        end = time.monotonic() + 3
        while not check() and time.monotonic() < end:
            time.sleep(0.005)
        self.assertTrue(check())

    def test_shows_at_the_cursor_without_taking_the_focus(self):
        def script():
            front = win32.user32.GetForegroundWindow()
            self.popup.show(self.view)
            time.sleep(0.05)
            self.assertIsNone(self.popup.area)  # nowhere to go yet
            self.popup.move((400, 300, 20))
            self.wait(lambda: self.popup.area)
            left, top, right, bottom = self.popup.area
            self.assertEqual(left, 400)
            self.assertGreater(top, 320 - 1)
            self.assertEqual(win32.user32.GetForegroundWindow(), front)
            self.popup.show(View())
            self.wait(lambda: self.popup.area is None)

        self.drive(script)

    def test_what_is_under_the_mouse(self):
        def script():
            self.popup.show(self.view)
            self.popup.move((400, 300, 20))
            self.wait(lambda: self.popup.area)
            left, top, right, bottom = self.popup.area
            middle = (left + right) // 2
            hits = [self.popup.hit(middle, y) for y in range(top, bottom)]
            self.assertEqual(list(dict.fromkeys(hit for hit in hits if hit != ("popup", 0))),
                             [("row", 0), ("row", 1), ("row", 2), ("ghost", 0)])
            self.assertEqual(self.popup.hit(middle, top), ("popup", 0))
            for x, y in ((left - 1, top + 5), (right, top + 5), (middle, bottom), (middle, top - 1)):
                self.assertIsNone(self.popup.hit(x, y))
            self.popup.show(View())
            self.assertIsNone(self.popup.hit(middle, top + 5))  # at once, before it is redrawn

        self.drive(script)

    def test_does_not_cover_the_line_when_the_cursor_is_reported_flat(self):
        def script():
            self.popup.show(self.view)
            self.popup.move((400, 300, 1))  # as apps made with Tk do
            self.wait(lambda: self.popup.area)
            self.assertGreaterEqual(self.popup.area[1], 318)

        self.drive(script)

    def test_a_very_long_continuation_is_cut(self):
        def script():
            self.popup.show(View(ghost=" ".join(["বাংলাদেশ"] * 40)))
            self.popup.move((400, 300, 20))
            self.wait(lambda: self.popup.area)
            left, _, right, _ = self.popup.area
            self.assertLess(right - left, 700)

        self.drive(script)

    def test_quick_typing_ends_with_the_last_view(self):
        def script():
            self.popup.show(self.view)
            self.popup.move((400, 300, 20))
            for n in range(60):
                self.popup.show(self.view._replace(roman="a" * (n % 5 + 1), rows=self.view.rows[: n % 3 + 1]))
            self.popup.show(self.view._replace(rows=self.view.rows[:1], ghost=""))
            self.wait(lambda: self.popup.area)
            time.sleep(0.1)
            left, top, right, bottom = self.popup.area
            rows = {self.popup.hit((left + right) // 2, y) for y in range(top, bottom)} - {("popup", 0)}
            self.assertEqual(rows, {("row", 0)})

        self.drive(script)

    def test_a_short_message_goes_away_by_itself(self):
        def script():
            front = win32.user32.GetForegroundWindow()
            self.popup.flash("বাংলা চালু", ms=120)
            self.wait(lambda: self.popup.flashing)
            self.assertEqual(win32.user32.GetForegroundWindow(), front)
            self.wait(lambda: not self.popup.flashing)

        self.drive(script)

    def test_quits_quickly_with_work_still_waiting(self):
        def script():
            for _ in range(20):
                self.ui.post(lambda: time.sleep(0.002))
            self.ui.quit()
            for _ in range(20):
                self.ui.post(lambda: None)

        started = time.monotonic()
        self.drive(script)
        self.assertLess(time.monotonic() - started, 0.6)

    def test_a_failing_step_does_not_stop_the_window(self):
        def script():
            with self.assertLogs("bangla_ai.windows", "ERROR"):
                self.ui.post(lambda: 1 / 0)
                done = threading.Event()
                self.ui.post(done.set)
                self.assertTrue(done.wait(3))

        self.drive(script)


if __name__ == "__main__":
    unittest.main()
