import os
import subprocess
import sys
import tempfile
import unittest

import context  # noqa: F401  (must come first)
import pdf_samples as samples
from pdf_reader import PROVINCES, PdfUnreadable, find_province, read_pdf


class FindProvince(unittest.TestCase):
    def test_zip_bangkok(self):
        self.assertEqual(find_province("ที่อยู่ 10310", ["ที่อยู่ 10310"], "Shopee"),
                         ("78", "กรุงเทพมหานคร", "10310"))

    def test_zip_samut_prakan(self):
        self.assertEqual(find_province("x 10540", ["x 10540"], "Shopee")[0], "43")

    def test_sender_zip_ignored(self):
        self.assertEqual(find_province("26130", ["26130"], "Shopee")[0], "0")

    def test_all_provinces_listed(self):
        self.assertEqual(len(PROVINCES), 77)
        self.assertEqual(PROVINCES["43"], "สมุทรปราการ")


class ReadPdf(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "a.pdf")

    def test_three_platforms(self):
        samples.build(self.path, [samples.SHOPEE, samples.TIKTOK, samples.LAZADA])
        orders, skipped = read_pdf(self.path, "a.pdf")
        self.assertEqual(skipped, [])
        self.assertEqual([(o.code, o.type_id, o.zone_id) for o in orders],
                         [("261226ABCDEFGH", "3", "78"), ("580000000000000001", "9", "54"),
                          ("1000000000000001", "2", "3")])
        self.assertEqual([(o.page, o.total_pages, o.file_name) for o in orders],
                         [(1, 3, "a.pdf"), (2, 3, "a.pdf"), (3, 3, "a.pdf")])
        self.assertTrue(all(o.name and o.name != "ไม่พบชื่อ" for o in orders))

    def test_comset_flag(self):
        samples.build(self.path, [samples.SHOPEE, samples.COMSET])
        self.assertEqual([o.is_comset for o in read_pdf(self.path, "a.pdf")[0]], [False, True])

    def test_skipped_pages_have_reasons(self):
        samples.build(self.path, [[], ["สั้น"], ["ข้อความ"] * 14, samples.NO_ORDER])
        orders, skipped = read_pdf(self.path, "a.pdf")
        self.assertEqual(orders, [])
        self.assertEqual([s.page for s in skipped], [1, 2, 3, 4])
        self.assertTrue(all(s.reason and s.file_name == "a.pdf" for s in skipped))

    def test_progress(self):
        samples.build(self.path, [samples.SHOPEE, samples.TIKTOK])
        seen = []
        read_pdf(self.path, "a.pdf", lambda done, total: seen.append((done, total)))
        self.assertEqual(seen, [(1, 2), (2, 2)])

    def test_corrupt_pdf(self):
        with open(self.path, "wb") as f:
            f.write(b"not a pdf")
        with self.assertRaises(PdfUnreadable):
            read_pdf(self.path, "bad.pdf")

    def test_password_pdf(self):
        samples.build(self.path, [samples.SHOPEE], password="x")
        with self.assertRaises(PdfUnreadable):
            read_pdf(self.path, "locked.pdf")


class Startup(unittest.TestCase):
    def test_heavy_libs_not_loaded_on_import(self):
        code = "import sys, pdf_reader; print([m for m in ('pdfplumber','fitz','pytesseract') if m in sys.modules])"
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                             cwd=context.ROOT / "app")
        self.assertEqual(out.stdout.strip(), "[]", out.stderr)


if __name__ == "__main__":
    unittest.main()
