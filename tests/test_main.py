import os
import tempfile
import unittest

import context  # noqa: F401  (must come first)
import main
import pdf_samples as samples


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


if __name__ == "__main__":
    unittest.main()
