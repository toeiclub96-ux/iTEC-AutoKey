import os
import tempfile
import unittest

import context  # noqa: F401  (must come first)
from login import Login
from settings import Settings
from theme import Window


class LoginWindow(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.settings = Settings.load(os.path.join(folder.name, "s.json"))
        self.root = Window()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def open(self, *values):
        login = Login(self.root, self.settings)
        self.assertEqual(len(login.entries), len(values))
        self.type(login, *values)
        return login

    def type(self, login, *values):
        for entry, value in zip(login.entries, values):
            entry.delete(0, "end")
            entry.insert(0, value)
        login.submit()

    def test_first_run_sets_password(self):
        self.assertTrue(self.open("ลับ1", "ลับ1").accepted)
        self.assertTrue(Settings.load(self.settings.path).check_password("ลับ1"))

    def test_first_run_rejects_empty_and_different(self):
        login = self.open("", "")
        self.assertFalse(login.accepted)
        self.type(login, "ก", "ข")
        self.assertFalse(login.accepted)
        self.assertIn("ไม่ตรงกัน", login.error.cget("text"))
        self.assertFalse(self.settings.has_password)

    def test_wrong_password_can_be_retried(self):
        self.settings.set_password("ถูก")
        login = self.open("ผิด")
        self.assertFalse(login.accepted)
        self.assertIn("ไม่ถูกต้อง", login.error.cget("text"))
        self.type(login, "ถูก")
        self.assertTrue(login.accepted)

    def test_shared_password_replaces_the_one_of_this_computer(self):
        class Shared:
            check = staticmethod(lambda value: value == "กลาง")
        self.settings.set_password("ของเครื่อง")
        login = Login(self.root, self.settings, Shared)
        self.assertEqual(len(login.entries), 1)
        self.type(login, "ของเครื่อง")
        self.assertFalse(login.accepted)
        self.type(login, "กลาง")
        self.assertTrue(login.accepted)

    def test_new_computer_is_not_asked_to_choose_when_shared(self):
        class Shared:
            check = staticmethod(lambda value: False)
        login = Login(self.root, self.settings, Shared)
        self.assertEqual(len(login.entries), 1)
        self.type(login, "")
        self.assertFalse(login.accepted)

    def test_closing_is_not_accepted(self):
        self.settings.set_password("ถูก")
        login = Login(self.root, self.settings)
        login.close()
        self.assertFalse(login.accepted)


if __name__ == "__main__":
    unittest.main()
