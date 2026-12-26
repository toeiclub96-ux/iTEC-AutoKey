import os
import tempfile
import unittest

import context  # noqa: F401  (must come first)
from fake_itec import FakeItec
from itec_driver import ItecDriver, ItecNotReady, Outcome, Result
from job_queue import JobQueue
from models import Status
from runner import Runner
from test_job_queue import order
from winapi import ItecNotResponding


class ScriptedDriver:
    """Plays one step per order: a Result, an exception before saving, or ("saving", exception)."""

    def __init__(self, *steps, on_enter=lambda order: None):
        self.steps, self.on_enter, self.entered = list(steps), on_enter, []

    def enter(self, order, before_save):
        self.entered.append(order.code)
        self.on_enter(order)
        step = self.steps.pop(0) if self.steps else Result(Outcome.SAVED)
        if isinstance(step, Exception):
            raise step
        if isinstance(step, Result) and step.outcome is Outcome.MISMATCH:
            return step
        before_save()
        if isinstance(step, tuple):
            raise step[1]
        return step


class RunnerCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.queue = JobQueue(os.path.join(self.folder, "q.db"))
        self.addCleanup(self.queue.close)
        self.queue.add([order("A"), order("B"), order("C")])
        self.events = []

    def run_with(self, driver, skip_comset=False, skip_duplicate=True):
        self.runner = Runner(self.queue, driver, lambda name, data: self.events.append((name, data)))
        self.runner.start(skip_comset, skip_duplicate)
        self.assertTrue(self.runner.join(5), "runner did not finish")
        return [j.status for j in self.queue.jobs()]


class Outcomes(RunnerCase):
    def test_all_saved(self):
        self.assertEqual(self.run_with(ScriptedDriver()), [Status.DONE] * 3)
        self.assertEqual(self.events[-1][0], "finished")

    def test_status_is_saving_before_ok(self):
        api, seen = FakeItec(), []
        press_ok = api._ok
        api._ok = lambda: (seen.append(self.queue.jobs()[len(seen)].status), press_ok())
        self.run_with(ItecDriver(api, 1, 1))
        self.assertEqual(seen, [Status.SAVING] * 3)
        self.assertEqual([s["code"] for s in api.saved], ["A", "B", "C"])

    def test_mismatch_continues(self):
        self.assertEqual(self.run_with(ScriptedDriver(Result(Outcome.MISMATCH, "ชื่อยาวเกิน"))),
                         [Status.NEEDS_FIX, Status.DONE, Status.DONE])
        self.assertEqual(self.queue.jobs()[0].reason, "ชื่อยาวเกิน")

    def test_duplicate_continues(self):
        self.assertEqual(self.run_with(ScriptedDriver(Result(Outcome.DUPLICATE))),
                         [Status.DUPLICATE, Status.DONE, Status.DONE])

    def test_duplicate_stops_when_asked(self):
        self.assertEqual(self.run_with(ScriptedDriver(Result(Outcome.DUPLICATE)), skip_duplicate=False),
                         [Status.DUPLICATE, Status.READY, Status.READY])
        self.assertEqual(self.events[-1][0], "stopped")

    def test_unknown_popup_stops(self):
        self.assertEqual(self.run_with(ScriptedDriver(Result(Outcome.UNKNOWN_POPUP, "แปลก"))),
                         [Status.CHECK, Status.READY, Status.READY])
        self.assertIn("แปลก", self.events[-1][1]["reason"])

    def test_itec_gone_before_saving(self):
        for error in (ItecNotReady("ปิด"), ItecNotResponding("ค้าง")):
            self.assertEqual(self.run_with(ScriptedDriver(error)), [Status.READY] * 3)
            self.assertEqual(self.events[-1][0], "stopped")

    def test_itec_gone_while_saving(self):
        self.assertEqual(self.run_with(ScriptedDriver(("saving", ItecNotResponding("ปิด")))),
                         [Status.CHECK, Status.READY, Status.READY])

    def test_unexpected_error_stops_safely(self):
        self.assertEqual(self.run_with(ScriptedDriver(("saving", KeyError("x")))),
                         [Status.CHECK, Status.READY, Status.READY])
        self.assertEqual(self.events[-1][0], "stopped")


class Control(RunnerCase):
    def test_stop_after_current_then_resume(self):
        driver = ScriptedDriver(on_enter=lambda o: self.runner.stop_after_current() if o.code == "A" else None)
        self.assertEqual(self.run_with(driver), [Status.DONE, Status.READY, Status.READY])
        self.assertEqual(self.run_with(driver), [Status.DONE] * 3)
        self.assertEqual(driver.entered, ["A", "B", "C"])

    def test_edit_while_typing_uses_new_value(self):
        api = FakeItec()
        pick, edited = api.combo_pick, []

        def pick_and_edit(hwnd, index):
            pick(hwnd, index)
            if not edited:
                edited.append(1)
                self.queue.update(1, name="แก้ใหม่")
        api.combo_pick = pick_and_edit
        self.assertEqual(self.run_with(ItecDriver(api, 1, 1)), [Status.DONE] * 3)
        self.assertEqual([s["name"] for s in api.saved if s["code"] == "A"], ["แก้ใหม่"])

    def test_orders_added_while_running(self):
        driver = ScriptedDriver(on_enter=lambda o: self.queue.add([order("D")]) if o.code == "C" else None)
        self.assertEqual(self.run_with(driver), [Status.DONE] * 4)

    def test_start_twice_is_refused(self):
        def again(_):
            with self.assertRaises(RuntimeError):
                self.runner.start(False, True)
        self.assertEqual(self.run_with(ScriptedDriver(on_enter=again)), [Status.DONE] * 3)

    def test_skip_comset(self):
        self.queue.add([order("D", is_comset=True)])
        self.assertEqual(self.run_with(ScriptedDriver(), skip_comset=True), [Status.DONE] * 3 + [Status.READY])

    def test_summary(self):
        self.run_with(ScriptedDriver(Result(Outcome.MISMATCH, "ชื่อยาวเกิน")))
        path = self.runner.write_summary(self.folder)
        self.assertRegex(os.path.basename(path), r"^log_สรุปผล_\d{8}_\d{6}\.txt$")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("สำเร็จ: 2", text)
        self.assertIn("ชื่อยาวเกิน", text)
        self.assertIn("ใช้เวลาทั้งหมด", text)


if __name__ == "__main__":
    unittest.main()
