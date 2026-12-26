import os
import tempfile
import unittest

import context  # noqa: F401  (must come first)
from settings import Settings


class SettingsFile(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "settings.json")

    def test_defaults(self):
        s = Settings.load(self.path)
        self.assertEqual((s.skip_comset, s.skip_duplicate, s.auto_start, s.has_password), (False, True, False, False))

    def test_options_survive_restart(self):
        s = Settings.load(self.path)
        s.skip_comset, s.auto_start = True, True
        s.save()
        s = Settings.load(self.path)
        self.assertEqual((s.skip_comset, s.skip_duplicate, s.auto_start), (True, True, True))

    def test_appearance_survives_and_older_files_still_load(self):
        s = Settings.load(self.path)
        self.assertEqual(s.appearance, "system")
        s.appearance = "dark"
        s.save()
        self.assertEqual(Settings.load(self.path).appearance, "dark")
        with open(self.path, "w") as f:
            f.write('{"skip_comset": true, "skip_duplicate": true, "auto_start": false, "password": {}}')
        self.assertEqual(Settings.load(self.path).appearance, "system")

    def test_itec_login_is_encrypted(self):
        s = Settings.load(self.path)
        self.assertFalse(s.has_itec_login)
        s.set_itec_login("ผู้ใช้", "ความลับ-xyz")
        s.save()
        with open(self.path, encoding="utf-8") as f:
            self.assertNotIn("xyz", f.read())
        s = Settings.load(self.path)
        self.assertEqual((s.itec_user, s.itec_password(), s.has_itec_login), ("ผู้ใช้", "ความลับ-xyz", True))
        self.assertNotIn("xyz", repr(s))
        s.set_itec_login("", "")
        self.assertFalse(s.has_itec_login)

    def test_password_is_hashed(self):
        s = Settings.load(self.path)
        s.set_password("รหัส-ทดสอบ-1")
        s.save()
        with open(self.path, encoding="utf-8") as f:
            self.assertNotIn("รหัส-ทดสอบ-1", f.read())
        s = Settings.load(self.path)
        self.assertTrue(s.has_password)
        self.assertTrue(s.check_password("รหัส-ทดสอบ-1"))
        self.assertFalse(s.check_password("ผิด"))
        self.assertFalse(s.check_password(""))

    def test_no_password_set_never_matches(self):
        self.assertFalse(Settings.load(self.path).check_password(""))

    def test_damaged_file_is_reported_not_reset(self):
        with open(self.path, "w") as f:
            f.write("{broken")
        with self.assertRaises(ValueError):
            Settings.load(self.path)


if __name__ == "__main__":
    unittest.main()
