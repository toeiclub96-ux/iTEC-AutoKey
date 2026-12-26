import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

import context  # noqa: F401  (must come first)
from appdata import prepare_data_folder
from job_queue import JobQueue
from models import Status
from pdf_reader import find_tesseract
from settings import Settings
from test_job_queue import order


class DataFolder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.old = self.root / "iTECMod"

    def make_old(self):
        self.old.mkdir()
        settings = Settings.load(str(self.old / "settings.json"))
        settings.set_password("ลับ")
        settings.skip_comset = True
        settings.save()
        queue = JobQueue(str(self.old / "queue.db"))
        queue.add([order("A"), order("B")])
        queue.set_status(1, Status.DONE)
        queue.close()

    def test_new_user_gets_an_empty_folder(self):
        folder = prepare_data_folder(self.root)
        self.assertEqual((folder.name, list(folder.iterdir())), ("iTEC AutoKey", []))

    def test_old_data_is_copied_and_kept(self):
        self.make_old()
        folder = prepare_data_folder(self.root)
        settings = Settings.load(str(folder / "settings.json"))
        self.assertTrue(settings.check_password("ลับ"))
        self.assertTrue(settings.skip_comset)
        queue = JobQueue(str(folder / "queue.db"))
        self.addCleanup(queue.close)
        self.assertEqual([j.status for j in queue.jobs()], [Status.DONE, Status.READY])
        self.assertEqual(sorted(os.listdir(self.old)), ["queue.db", "settings.json"])

    def test_second_start_does_not_copy_again(self):
        self.make_old()
        folder = prepare_data_folder(self.root)
        queue = JobQueue(str(folder / "queue.db"))
        queue.set_status(2, Status.DONE)
        queue.close()
        prepare_data_folder(self.root)
        with sqlite3.connect(folder / "queue.db") as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs WHERE status = 'สำเร็จ'").fetchone(), (2,))
        db.close()


class Tesseract(unittest.TestCase):
    def test_bundled_copy_wins(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIn("Program Files", find_tesseract(folder))
            exe = Path(folder) / "tesseract" / "tesseract.exe"
            exe.parent.mkdir()
            exe.touch()
            self.assertEqual(find_tesseract(folder), str(exe))


if __name__ == "__main__":
    unittest.main()
