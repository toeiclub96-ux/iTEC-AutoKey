import os
import tempfile
import threading
import time
import unittest
from unittest import mock

import context  # noqa: F401  (must come first)
import main
from fake_itec import FakeItec
from itec_driver import ItecDriver
from itec_opener import OpenFailed
from job_queue import JobQueue
from models import Status
from pdf_reader import PdfUnreadable, SkippedPage
from settings import Settings
from test_job_queue import order
from theme import Window
from ui import APPEARANCES, App


class UiCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.queue = JobQueue(os.path.join(self.folder, "q.db"))
        self.addCleanup(self.queue.close)
        self.settings = Settings.load(os.path.join(self.folder, "settings.json"))
        self.api = FakeItec()
        self.files = {}
        self.root = Window()
        self.root.withdraw()
        self.app = App(self.root, self.queue, ItecDriver(self.api, 1, 1), self.settings,
                       os.path.join(self.folder, "logs"), reader=self.read)
        self.addCleanup(self.close)

    def close(self):
        self.app.runner.stop_after_current()
        self.app.runner.join(5)
        self.app.destroy()

    def read(self, path, name, on_progress=None):
        found = self.files[name]
        if callable(found):
            found = found()
        if isinstance(found, Exception):
            raise found
        return found

    def pump(self, check, seconds=5):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()
            if check():
                return
            time.sleep(0.005)
        self.fail("timed out; messages: " + " | ".join(self.app.messages))

    def add(self, **files):
        self.files = {name + ".pdf": found for name, found in files.items()}
        self.app.add_files([f"C:/x/{name}" for name in self.files])
        self.pump(lambda: not self.app.reading)

    def said(self, text):
        return any(text in m for m in self.app.messages)


class Files(UiCase):
    def test_reading_does_not_block_window(self):
        release = threading.Event()
        self.files = {"a.pdf": lambda: release.wait(5) and ([order("A")], [])}
        started = time.monotonic()
        self.app.add_files(["C:/x/a.pdf"])
        self.root.update()
        self.assertLess(time.monotonic() - started, 1)
        self.assertTrue(self.app.reading)
        release.set()
        self.pump(lambda: not self.app.reading)
        self.assertEqual(len(self.queue.jobs(Status.READY)), 1)

    def test_not_a_pdf(self):
        self.app.add_files(["C:/x/photo.jpg"])
        self.assertTrue(self.said("photo.jpg"))
        self.assertEqual(self.queue.jobs(), [])

    def test_bad_file_does_not_stop_others(self):
        self.add(a=PdfUnreadable("เปิดไฟล์ a.pdf ไม่ได้"), b=RuntimeError("แปลก"),
                 c=([order("A")], [SkippedPage("c.pdf", 2, "หน้าว่าง")]))
        self.assertTrue(self.said("a.pdf") and self.said("b.pdf"))
        self.assertEqual([j.status for j in self.queue.jobs()], [Status.READY, Status.SKIPPED])

    def test_same_file_again_is_explained(self):
        self.add(a=([order("A")], []))
        self.add(a=([order("A")], []))
        self.assertTrue(self.said("เคยเพิ่มแล้ว 1"))

    def test_drop_event_with_spaces_and_thai(self):
        self.files = {"ใบ 1.pdf": ([order("A")], [])}
        self.app.on_drop(mock.Mock(data="{C:/a b/ใบ 1.pdf}"))
        self.pump(lambda: not self.app.reading)
        self.assertEqual(len(self.queue.jobs()), 1)

    def test_problem_tab_opens_first(self):
        self.add(a=([order("A"), order("B", zone_id="0")], []))
        self.assertEqual(self.app.tab, "ต้องแก้")
        self.assertEqual(len(self.app.table.get_children()), 1)


class Layout(UiCase):
    def test_opens_large_but_inside_the_screen(self):
        self.root.deiconify()
        self.root.update()
        wide, high = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.assertGreaterEqual(self.root.winfo_width(), min(1360, int(wide * 0.85)) - 2)
        self.assertLessEqual(self.root.winfo_rootx() + self.root.winfo_width(), wide)
        self.assertLessEqual(self.root.winfo_rooty() + self.root.winfo_height(), high)

    def test_every_tab_is_explained(self):
        seen = set()
        for tab in self.app.tab_buttons:
            self.app.show_tab(tab)
            seen.add(self.app.hint.cget("text"))
        self.assertEqual(len(seen - {""}), len(self.app.tab_buttons))


    def test_appearance_can_change_while_orders_are_listed(self):
        self.add(a=([order("A"), order("B", zone_id="0")], []))
        for choice, value in APPEARANCES.items():
            self.app.set_appearance(choice)
            self.root.update()
            self.assertEqual(Settings.load(self.settings.path).appearance, value)
        self.assertEqual(len(self.app.table.get_children()), 1)

    def test_main_button_starts_and_stops(self):
        self.assertIn("เริ่ม", self.app.main_button.cget("text"))
        self.add(a=([order("A"), order("B")], []))
        gate, press_ok = threading.Event(), self.api._ok
        self.api._ok = lambda: (gate.wait(5), press_ok())
        self.app.main_button.invoke()
        self.assertIn("หยุด", self.app.main_button.cget("text"))
        self.app.main_button.invoke()
        gate.set()
        self.pump(lambda: not self.app.busy)
        self.assertEqual([j.status for j in self.queue.jobs()], [Status.DONE, Status.READY])


class ClearingFinished(UiCase):
    def setUp(self):
        super().setUp()
        self.asked = []
        self.add(a=([order("DONE"), order("WAIT")], [SkippedPage("a.pdf", 2, "x")]))
        self.queue.set_status(self.job("DONE").id, Status.DONE)
        self.app.refresh()

    def job(self, code):
        return next(j for j in self.queue.jobs() if j.order.code == code)

    def answer(self, value):
        def ask(*args, **options):
            self.asked.append(options)
            return value
        patch = mock.patch("ui.messagebox.askyesno", ask)
        patch.start()
        self.addCleanup(patch.stop)

    def shown(self):
        return {j.order.code for j in self.app.jobs.values()}

    def test_yes_hides_finished_and_keeps_unfinished(self):
        self.answer(True)
        self.add(b=([order("NEW")], []))
        self.assertEqual(self.shown(), {"WAIT", "NEW"})
        self.assertEqual(self.asked[0]["default"], "yes")
        self.assertIs(self.job("DONE").status, Status.DONE)  # still remembered, so it is not typed twice
        self.assertEqual(Settings.load(self.settings.path).cleared_at, self.settings.cleared_at)

    def test_no_keeps_everything(self):
        self.answer(False)
        self.add(b=([order("NEW")], []))
        self.assertEqual(self.shown(), {"DONE", "WAIT", "NEW", "-"})

    def test_cleared_order_is_not_queued_again(self):
        self.answer(True)
        self.add(a=([order("DONE")], []))
        self.assertTrue(self.said("เคยเพิ่มแล้ว 1"))
        self.assertEqual(self.shown(), {"WAIT"})

    def test_not_asked_while_running_or_without_a_pdf_or_finished_orders(self):
        self.answer(True)
        self.app.add_files(["C:/x/a.txt"])
        self.app.busy = True
        self.add(b=([order("NEW")], []))
        self.app.busy = False
        self.assertEqual(self.asked, [])
        self.add(c=([], []))
        self.add(d=([], []))
        self.assertEqual(len(self.asked), 1)

    def test_finished_orders_are_shown_for_two_hours(self):
        now = time.time()
        with mock.patch("ui.time.time", lambda: now + 1.9 * 3600):
            self.app.refresh()
        self.assertIn("DONE", self.shown())
        with mock.patch("ui.time.time", lambda: now + 2.1 * 3600):
            self.app.refresh()
        self.assertEqual(self.shown(), {"WAIT"})


class OpeningItec(UiCase):
    class Opener:
        def __init__(self, error=None):
            self.error, self.calls = error, []

        def open(self, user, password):
            self.calls.append((user, password))
            if self.error:
                raise self.error

    def save_login(self, user="u", password="p"):
        self.app.itec_user.delete(0, "end")
        self.app.itec_user.insert(0, user)
        self.app.itec_password.insert(0, password)
        if password:
            self.assertEqual(self.app.itec_password._entry.cget("show"), "●")
        self.app.save_itec_login()

    def test_without_a_login_it_asks_for_one(self):
        self.app.opener = self.Opener()
        self.app.open_itec()
        self.assertIs(self.app.page, self.app.settings_page)
        self.assertEqual(self.app.opener.calls, [])

    def test_saved_login_is_used_and_the_box_is_cleared(self):
        self.app.opener, self.api.running = self.Opener(), False
        self.save_login()
        self.assertEqual(self.app.itec_password.get(), "")
        self.assertTrue(Settings.load(self.settings.path).auto_open)
        self.app.open_itec()
        self.pump(lambda: not self.app.opening)
        self.assertEqual(self.app.opener.calls, [("u", "p")])

    def test_already_open_is_not_opened_again(self):
        self.app.opener = self.Opener()
        self.save_login()
        self.app.open_itec()
        self.pump(lambda: not self.app.opening)
        self.assertEqual(self.app.opener.calls, [])

    def test_blocked_customer_window_does_not_start_a_second_copy(self):
        self.app.opener = self.Opener()
        self.save_login()
        self.api.user_opens_form()
        self.app.open_itec()
        self.pump(lambda: self.said("เปิดค้างอยู่"))
        self.assertEqual(self.app.opener.calls, [])

    def test_failure_is_reported_once(self):
        self.app.opener, self.api.running = self.Opener(OpenFailed("รหัสไม่ถูกต้อง")), False
        self.save_login()
        self.app.open_itec()
        self.pump(lambda: self.said("รหัสไม่ถูกต้อง"))
        self.assertEqual(len(self.app.opener.calls), 1)

    def test_empty_user_removes_the_login(self):
        self.save_login()
        self.save_login("", "")
        self.assertFalse(self.settings.has_itec_login or self.settings.auto_open)


class Editing(UiCase):
    def test_fix_name_and_province(self):
        self.add(a=([order("A", zone_id="0", name="ไม่พบชื่อ")], []))
        self.assertTrue(self.app.commit_edit(1, "name", "สมหญิง"))
        self.assertFalse(self.app.commit_edit(1, "province", "ไม่มีจริง"))
        self.assertEqual(self.queue.get(1).status, Status.NEEDS_FIX)
        self.assertTrue(self.app.commit_edit(1, "province", "ชลบุรี (54)"))
        job = self.queue.get(1)
        self.assertEqual((job.status, job.order.zone_id, job.order.name), (Status.READY, "54", "สมหญิง"))

    def type_in_table(self, job_id, field, value):
        self.root.deiconify()
        self.root.update()
        self.app.open_editor(job_id, field)
        self.app.editor[0].delete(0, "end")
        self.app.editor[0].insert(0, value)

    def test_typed_value_is_kept_when_pressing_start(self):
        self.add(a=([order("A")], []))
        self.type_in_table(1, "name", "ชื่อใหม่")
        self.app.start()
        self.pump(lambda: not self.app.busy)
        self.assertEqual(self.api.saved[0]["name"], "ชื่อใหม่")

    def test_typed_value_is_kept_when_moving_on(self):
        self.add(a=([order("A"), order("B")], []))
        self.type_in_table(1, "name", "หนึ่ง")
        self.type_in_table(2, "name", "สอง")
        self.app.show_tab("ข้าม")
        self.assertEqual([j.order.name for j in self.queue.jobs()], ["หนึ่ง", "สอง"])

    def test_finished_order_is_not_edited(self):
        self.add(a=([order("A")], []))
        self.queue.set_status(1, Status.DONE)
        self.assertFalse(self.app.commit_edit(1, "name", "ใหม่"))
        self.assertEqual(self.queue.get(1).order.name, "สมชาย ทดสอบ")

    def test_remove_and_handled(self):
        self.add(a=([order("A"), order("B", zone_id="0")], []))
        self.app.change([1], Status.SKIPPED)
        self.app.change([2], Status.USER_HANDLED)
        self.assertEqual([j.status for j in self.queue.jobs()], [Status.SKIPPED, Status.USER_HANDLED])

    def test_retry_is_only_for_orders_to_check(self):
        self.add(a=([order("A"), order("B", zone_id="0")], []))
        self.queue.set_status(1, Status.CHECK)
        self.app.change([1, 2], Status.READY)
        self.assertEqual([j.status for j in self.queue.jobs()], [Status.READY, Status.NEEDS_FIX])

    def test_warnings_shown(self):
        self.add(a=([order("A", zone_id="33", province="นครนายก", is_comset=True)], []))
        note = self.app.table.set("1", "note")
        self.assertIn("ยืนยันจังหวัด", note)
        self.assertIn("คอมประกอบ", note)

    def test_confirm_province_button(self):
        self.add(a=([order("A", zone_id="33", province="นครนายก"), order("B", zone_id="0")], []))
        self.app.show_tab("ต้องแก้")
        for row, state in (("2", "disabled"), ("1", "normal")):
            self.app.table.selection_set(row)
            self.app._update_buttons()
            self.assertEqual(self.app.confirm_button.cget("state"), state)
        self.app.table.selection_set("1", "2")
        self.app.confirm_selected()
        self.assertEqual([j.status for j in self.queue.jobs()], [Status.READY, Status.NEEDS_FIX])


class Running(UiCase):
    def test_does_not_start_by_itself(self):
        self.add(a=([order("A")], []))
        for _ in range(20):
            self.root.update()
            time.sleep(0.01)
        self.assertEqual(self.api.opened, 0)

    def test_start_button(self):
        self.add(a=([order("A"), order("B")], []))
        self.app.start()
        self.pump(lambda: not self.app.busy)
        self.assertEqual([s["code"] for s in self.api.saved], ["A", "B"])
        self.assertEqual(len(os.listdir(os.path.join(self.folder, "logs"))), 1)

    def test_end_message_separates_results(self):
        self.api.duplicate = True
        self.add(a=([order("A"), order("B", province="ไม่มีใน ITEC")], []))
        self.app.start()
        self.pump(lambda: not self.app.busy)
        self.assertTrue(self.said("ซ้ำ 1") and self.said("ต้องแก้ 1"))
        self.assertFalse(self.said("สำเร็จ 2"))

    def test_auto_start(self):
        self.app.auto_start.set(True)
        self.app.save_options()
        self.add(a=([order("A")], []))
        self.pump(lambda: self.api.saved and not self.app.busy)
        self.assertTrue(Settings.load(self.settings.path).auto_start)

    def test_stop_reason_is_shown(self):
        self.api.running = False
        self.add(a=([order("A")], []))
        self.app.start()
        self.pump(lambda: not self.app.busy)
        self.assertTrue(self.said("ไม่พบหน้า"))
        self.assertEqual(self.queue.get(1).status, Status.READY)

    def test_nothing_to_start(self):
        self.app.start()
        self.assertFalse(self.app.busy)

    def test_close_while_running_waits_for_current_order(self):
        self.add(a=([order("A"), order("B")], []))
        gate, press_ok = threading.Event(), self.api._ok
        self.api._ok = lambda: (gate.wait(5), press_ok())
        self.app.start()
        self.pump(lambda: self.queue.get(1).status is Status.SAVING)
        with mock.patch("ui.messagebox.askyesno", return_value=True):
            self.app.on_close()
        self.assertFalse(self.app.closed)
        gate.set()
        end = time.monotonic() + 5
        while not self.app.closed and time.monotonic() < end:
            self.root.update()
        self.assertTrue(self.app.closed)
        self.assertEqual([j.status for j in self.queue.jobs()], [Status.DONE, Status.READY])


class SingleInstance(unittest.TestCase):
    def test_second_copy_is_refused(self):
        first = main.single_instance("iTECMod-test")
        self.assertTrue(first)
        self.assertIsNone(main.single_instance("iTECMod-test"))


if __name__ == "__main__":
    unittest.main()
