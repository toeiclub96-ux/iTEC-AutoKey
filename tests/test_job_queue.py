import os
import tempfile
import unittest

import context  # noqa: F401  (must come first)
from job_queue import JobQueue
from models import Order, Status
from pdf_reader import SkippedPage


def order(code="A1", **kw):
    return Order(**{"code": code, "type_id": "3", "zone_id": "78", "province": "กรุงเทพมหานคร",
                    "platform": "Shopee", "name": "สมชาย ทดสอบ", "file_name": "a.pdf", "page": 1} | kw)


class QueueCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "q.db")
        self.now = 1_000_000.0
        self.queue = self.open()

    def open(self):
        queue = JobQueue(self.path, clock=lambda: self.now)
        self.addCleanup(queue.close)
        return queue

    def statuses(self):
        return [j.status for j in self.queue.jobs()]


class Sorting(QueueCase):
    def test_complete_order_is_ready(self):
        self.assertEqual(self.queue.add([order()]), 1)
        self.assertEqual(self.statuses(), [Status.READY])

    def test_zone_0_and_1_need_fix(self):
        self.queue.add([order("A", zone_id="0"), order("B", zone_id="1")])
        self.assertEqual(self.statuses(), [Status.NEEDS_FIX] * 2)

    def test_missing_name_needs_fix(self):
        self.queue.add([order("A", name="ไม่พบชื่อ"), order("B", name=" ")])
        self.assertEqual(self.statuses(), [Status.NEEDS_FIX] * 2)

    def test_sender_province_waits_for_confirmation(self):
        self.queue.add([order(zone_id="33", province="นครนายก")])
        self.assertEqual(self.statuses(), [Status.NEEDS_FIX])
        self.queue.update(1, name="สมหญิง")  # editing the name says nothing about the province
        self.assertEqual(self.statuses(), [Status.NEEDS_FIX])
        self.queue.confirm_province(1)
        self.assertEqual(self.statuses(), [Status.READY])
        self.queue = self.open()
        self.assertEqual(self.statuses(), [Status.READY])

    def test_choosing_a_province_is_a_confirmation(self):
        self.queue.add([order("A", zone_id="33", province="นครนายก"), order("B")])
        self.queue.update(1, zone_id="54")
        self.queue.update(2, zone_id="33")
        self.assertEqual(self.statuses(), [Status.READY] * 2)

    def test_confirming_does_not_hide_another_problem(self):
        self.queue.add([order(zone_id="33", province="นครนายก", name="ไม่พบชื่อ")])
        self.queue.confirm_province(1)
        self.assertEqual(self.statuses(), [Status.NEEDS_FIX])

    def test_order_queued_by_an_older_version_is_checked_again(self):
        self.queue.add([order(zone_id="33", province="นครนายก")])
        self.queue.set_status(1, Status.READY)
        self.queue = self.open()
        self.assertEqual(self.statuses(), [Status.NEEDS_FIX])

    def test_ready_only_after_everything_is_fixed(self):
        self.queue.add([order(zone_id="0", province="ไม่พบจังหวัด", name="ไม่พบชื่อ")])
        job = self.queue.jobs()[0]
        self.queue.update(job.id, zone_id="54")
        self.assertEqual(self.statuses(), [Status.NEEDS_FIX])
        self.queue.update(job.id, name=" สมหญิง ")
        job = self.queue.jobs()[0]
        self.assertEqual((job.status, job.order.province, job.order.name), (Status.READY, "ชลบุรี", "สมหญิง"))

    def test_skipped_pages_are_listed(self):
        self.queue.add_skipped([SkippedPage("a.pdf", 4, "หน้าว่าง")])
        job = self.queue.jobs(Status.SKIPPED)[0]
        self.assertEqual((job.order.page, job.reason), (4, "หน้าว่าง"))

    def test_finished_job_cannot_be_edited(self):
        self.queue.add([order()])
        self.queue.set_status(1, Status.DONE)
        with self.assertRaises(ValueError):
            self.queue.update(1, name="ใหม่")


class Repeats(QueueCase):
    def test_same_file_twice(self):
        self.queue.add([order("A"), order("B")])
        self.queue.add_skipped([SkippedPage("a.pdf", 9, "หน้าว่าง")])
        self.assertEqual(self.queue.add([order("A"), order("B")]), 0)
        self.queue.add_skipped([SkippedPage("a.pdf", 9, "หน้าว่าง")])
        self.assertEqual(len(self.queue.jobs()), 3)

    def test_same_file_after_edit_or_saving(self):
        self.queue.add([order("A", zone_id="0"), order("B")])
        self.queue.update(1, zone_id="54")
        self.queue.set_status(2, Status.DONE)
        self.assertEqual(self.queue.add([order("A", zone_id="0"), order("B")]), 0)

    def test_same_order_on_two_pages(self):
        self.assertEqual(self.queue.add([order("A", page=1), order("A", page=2)]), 1)

    def test_removed_order_can_come_back(self):
        self.queue.add([order("A")])
        self.queue.set_status(1, Status.SKIPPED, "ผู้ใช้เอาออก")
        self.assertEqual(self.queue.add([order("A")]), 1)

    def test_same_code_different_name(self):
        self.queue.add([order("A", name="หนึ่ง"), order("A", name="สอง")])
        self.assertEqual(self.statuses(), [Status.NEEDS_FIX] * 2)
        self.queue.set_status(2, Status.SKIPPED, "ผู้ใช้เอาออก")
        self.assertEqual(self.statuses(), [Status.READY, Status.SKIPPED])


class Restart(QueueCase):
    def test_interrupted_save_must_be_checked(self):
        self.queue.add([order("A"), order("B")])
        self.assertTrue(self.queue.begin_saving(1, self.queue.jobs()[0].order))
        self.queue.close()
        self.queue = self.open()
        self.assertEqual(self.statuses(), [Status.CHECK, Status.READY])
        self.assertEqual(self.queue.next_ready(False).order.code, "B")

    def test_edit_during_typing_blocks_saving(self):
        self.queue.add([order("A")])
        seen = self.queue.next_ready(False).order
        self.queue.update(1, name="แก้ใหม่")
        self.assertFalse(self.queue.begin_saving(1, seen))
        self.assertEqual(self.statuses(), [Status.READY])

    def test_comset_choice_is_reversible(self):
        self.queue.add([order("A", is_comset=True), order("B")])
        self.assertEqual(self.queue.next_ready(True).order.code, "B")
        self.assertEqual(self.queue.next_ready(False).order.code, "A")

    def test_purge_keeps_unfinished(self):
        self.queue.add([order(c, zone_id=z) for c, z in (("A", "78"), ("B", "78"), ("C", "0"), ("D", "78"))])
        self.queue.set_status(1, Status.DONE)
        self.queue.set_status(4, Status.CHECK)
        self.now += 31 * 86400
        self.assertEqual(self.queue.purge(), 1)
        self.assertEqual([j.order.code for j in self.queue.jobs()], ["B", "C", "D"])

    def test_purge_keeps_recent(self):
        self.queue.add([order()])
        self.queue.set_status(1, Status.DONE)
        self.now += 29 * 86400
        self.assertEqual(self.queue.purge(), 0)
