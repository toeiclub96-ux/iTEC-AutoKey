import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import context  # noqa: F401  (must come first)
import main
import pdf_samples as samples
from login import Login
from settings import Settings


class SelfTest(unittest.TestCase):
    def test_reports_counts_without_customer_data(self):
        with tempfile.TemporaryDirectory() as folder:
            pdf, out = os.path.join(folder, "a.pdf"), os.path.join(folder, "out.txt")
            samples.build(pdf, [samples.SHOPEE, samples.LAZADA, []])
            main.self_test(pdf, out)
            with open(out, encoding="utf-8") as f:
                text = f.read()
        self.assertIn("orders=2 skipped=1", text)
        self.assertRegex(text, r"ocr_chars=[1-9]")
        self.assertNotIn("Somsak", text)

    def test_start_check_opens_every_screen(self):
        main.start_check()

    def test_start_check_refuses_a_damaged_shared_password(self):
        with mock.patch("shared_password.load", side_effect=ValueError), self.assertRaises(ValueError):
            main.start_check()


class Startup(unittest.TestCase):
    def test_main_window_is_visible_after_login(self):
        seen = []

        def log_in(login):
            def look():
                seen.append((login.root.state(), login.root.winfo_viewable()))
                login.root.quit()
            login.root.after(200, lambda: (login.entries[0].insert(0, "pw"), login.submit()))
            accepted = real_wait(login)
            login.root.after(800, look)
            return accepted

        real_wait = Login.wait
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            data = Path(folder) / "iTEC AutoKey"
            data.mkdir()
            settings = Settings.load(str(data / "settings.json"))
            settings.set_password("pw")
            settings.save()
            with (mock.patch.dict(os.environ, LOCALAPPDATA=folder), mock.patch.object(Login, "wait", log_in),
                  mock.patch.object(main, "single_instance", return_value=1),
                  mock.patch("shared_password.load", return_value=None),
                  mock.patch.object(main.sys, "argv", ["main.py", "--home", folder])):
                main.main()
        self.assertEqual(seen, [("normal", 1)])


if __name__ == "__main__":
    unittest.main()
