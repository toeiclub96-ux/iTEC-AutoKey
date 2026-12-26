"""Builds made-up shipping labels. No real customer data."""
import fitz

FONT = r"C:\Windows\Fonts\tahoma.ttf"
FILLER = [f"รายการสินค้า {i}" for i in range(1, 9)]
SHOPEE = ["Shopee Order No. 261226ABCDEFGH", "ผู้ส่ง ร้านทดสอบ", "252 หนองแสง ปากพลี", "นครนายก 26130",
          "ผู้รับ สมชาย ทดสอบ", "99 ถนนตัวอย่าง", "กรุงเทพมหานคร 10310"] + FILLER
TIKTOK = ["V EZ", "ผู้ส่ง ร้านทดสอบ นครนายก 26130", "ถึง สมหญิง ทดสอบ", "ชลบุรี 20000",
          "Shipping Date: 26/12/2026", "Order ID: 580000000000000001"] + FILLER
LAZADA = ["Lazada", "Order No.: 1000000000000001", "Customer NAME: Somsak Test", "เชียงใหม่ 50000"] + FILLER + ["หมายเหตุ", "ขอบคุณ"]
COMSET = SHOPEE[:-1] + ["คอมประกอบ"]
NO_ORDER = ["Shopee"] + FILLER + ["ข้อความ"] * 6


def build(path, pages, password=None):
    doc = fitz.open()
    for lines in pages:
        page = doc.new_page()
        for i, line in enumerate(lines):
            # Tahoma turns spaces into \xa0 on extraction, so plain text uses a built-in font.
            font = {"fontname": "helv"} if line.isascii() else {"fontname": "thai", "fontfile": FONT}
            page.insert_text((40, 40 + i * 20), line, fontsize=11, **font)
    if password:
        doc.save(path, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password)
    else:
        doc.save(path)
    doc.close()
