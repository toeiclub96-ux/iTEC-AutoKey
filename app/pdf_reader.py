"""Reads Shopee, TikTok and Lazada shipping labels.

The rules (regexes, keywords, coordinates, province table) are copied unchanged from
"Bot iTEC PDF - skip_comset.py".
"""
import os
import re
import sys
import unicodedata
from dataclasses import dataclass
from typing import Callable

from models import Order

INSTALLED_TESSERACT = r'C:\Program Files\Tesseract-OCR\tesseract.exe'


def find_tesseract(package_folder: str | None = getattr(sys, "_MEIPASS", None)) -> str:
    """The copy shipped inside the packaged program, or else the one installed on this computer."""
    bundled = os.path.join(package_folder or "", "tesseract", "tesseract.exe")
    return bundled if package_folder and os.path.exists(bundled) else INSTALLED_TESSERACT


@dataclass
class SkippedPage:
    file_name: str
    page: int
    reason: str


class PdfUnreadable(Exception):
    """The file is damaged, locked with a password, or not a PDF."""


ZIP_PREFIX_MAPPING = {
    "10": ("78", "กรุงเทพมหานคร"), "11": ("36", "นนทบุรี"), "12": ("37", "ปทุมธานี"), "13": ("38", "พระนครศรีอยุธยา"),
    "14": ("50", "อ่างทอง"), "15": ("42", "ลพบุรี"), "16": ("46", "สิงห์บุรี"), "17": ("32", "ชัยนาท"), "18": ("49", "สระบุรี"),
    "20": ("54", "ชลบุรี"), "21": ("57", "ระยอง"), "22": ("52", "จันทบุรี"), "23": ("55", "ตราด"), "24": ("53", "ฉะเชิงเทรา"),
    "25": ("56", "ปราจีนบุรี"), "26": ("33", "นครนายก"), "27": ("58", "สระแก้ว"), "30": ("15", "นครราชสีมา"),
    "31": ("17", "บุรีรัมย์"), "32": ("24", "สุรินทร์"), "33": ("25", "ศรีสะเกษ"), "34": ("29", "อุบลราชธานี"),
    "35": ("20", "ยโสธร"), "36": ("13", "ชัยภูมิ"), "37": ("30", "อำนาจเจริญ"), "38": ("16", "บึงกาฬ"),
    "39": ("27", "หนองบัวลำภู"), "40": ("12", "ขอนแก่น"), "41": ("28", "อุดรธานี"), "42": ("22", "เลย"),
    "43": ("26", "หนองคาย"), "44": ("18", "มหาสารคาม"), "45": ("21", "ร้อยเอ็ด"), "46": ("11", "กาฬสินธุ์"),
    "47": ("23", "สกลนคร"), "48": ("14", "นครพนม"), "49": ("19", "มุกดาหาร"), "50": ("3", "เชียงใหม่"),
    "51": ("9", "ลำพูน"), "52": ("8", "ลำปาง"), "53": ("10", "อุตรดิตถ์"), "54": ("6", "แพร่"), "55": ("4", "น่าน"),
    "56": ("5", "พะเยา"), "57": ("2", "เชียงราย"), "58": ("7", "แม่ฮ่องสอน"), "60": ("35", "นครสวรรค์"),
    "61": ("51", "อุทัยธานี"), "62": ("31", "กำแพงเพชร"), "63": ("60", "ตาก"), "64": ("47", "สุโขทัย"),
    "65": ("40", "พิษณุโลก"), "66": ("39", "พิจิตร"), "67": ("41", "เพชรบูรณ์"), "70": ("63", "ราชบุรี"),
    "71": ("59", "กาญจนบุรี"), "72": ("48", "สุพรรณบุรี"), "73": ("34", "นครปฐม"), "74": ("45", "สมุทรสาคร"),
    "75": ("44", "สมุทรสงคราม"), "76": ("62", "เพชรบุรี"), "77": ("61", "ประจวบคีรีขันธ์"), "80": ("67", "นครศรีธรรมราช"),
    "81": ("64", "กระบี่"), "82": ("70", "พังงา"), "83": ("72", "ภูเก็ต"), "84": ("76", "สุราษฎร์ธานี"),
    "85": ("73", "ระนอง"), "86": ("65", "ชุมพร"), "90": ("75", "สงขลา"), "91": ("74", "สตูล"),
    "92": ("66", "ตรัง"), "93": ("71", "พัทลุง"), "94": ("69", "ปัตตานี"), "95": ("77", "ยะลา"), "96": ("68", "นราธิวาส")
}

PROVINCES: dict[str, str] = {zone: name for zone, name in ZIP_PREFIX_MAPPING.values()}
PROVINCES["43"] = "สมุทรปราการ"


def _ocr(image):
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = find_tesseract()
    return pytesseract.image_to_string(image, lang='tha+eng', config='--psm 7')


def clean_thai_text(text):
    if not text: return ""
    text = re.sub(r'เรวั\s+ตร', 'เรวัตร', text)
    text = re.sub(r'ธนาว\s*ฒุ\s*ิ', 'ธนาวุฒิ', text)
    text = re.sub(r'([เแโไใ])\s+([ก-ฮ])(?![ก-ฮ])', r'\1\2', text)
    text = text.replace('', '่').replace('', '้').replace('', '๊').replace('', '๋').replace('', '์').replace('', '็').replace('ํ', 'ำ')
    return unicodedata.normalize('NFKC', text).strip()


def find_province(text_content: str, lines: list[str], platform: str) -> tuple[str, str, str]:
    if not text_content: return "0", "ไม่พบจังหวัด", "-"
    found_zip = None

    STRICT_ZIP_REGEX = r'(?<![A-Za-z0-9\-])[1-9]\d{4}(?![A-Za-z0-9\-]|\.\d)'

    safe_lines = [l.replace("26130", "") for l in lines]
    
    if platform == "TikTok":
        if any("V EZ" in l for l in safe_lines[:4]): 
            for i, l in enumerate(safe_lines):
                if "Shipping Date:" in l and i >= 1:
                    matches = re.findall(STRICT_ZIP_REGEX, safe_lines[i-1])
                    if matches: found_zip = matches[-1]; break
                    
        elif any("Bulky" in l or "ND" in l for l in safe_lines[:5]): 
            for i, l in enumerate(lines):
                if ("นครนายก" in l and "ปากพลี" in l) or ("Nakhon Nayok" in l and "Pak Phli" in l):
                    for j in range(2, min(7, len(safe_lines) - i)):
                        matches = re.findall(STRICT_ZIP_REGEX, safe_lines[i+j])
                        if matches: found_zip = matches[-1]; break
                    if found_zip: break
                    
    elif platform == "Shopee":
        for i, l in enumerate(lines): 
            if ("หนองแสง" in l and "ปากพลี" in l) or ("252" in l and "หนองแสง" in l):
                for j in range(2, min(7, len(safe_lines) - i)):
                    matches = re.findall(STRICT_ZIP_REGEX, safe_lines[i+j])
                    if matches: found_zip = matches[-1]; break
                if found_zip: break

    if not found_zip:
        safe_text = text_content.replace("26130", "")
        zip_matches = re.findall(STRICT_ZIP_REGEX, safe_text)
        if zip_matches: found_zip = zip_matches[-1]
    
    if found_zip:
        if found_zip in ["10270", "10280", "10540", "10560", "10130", "10570", "10290"]:
            return "43", "สมุทรปราการ", found_zip
        prefix = found_zip[:2]
        if prefix in ZIP_PREFIX_MAPPING:
            z_id, z_name = ZIP_PREFIX_MAPPING[prefix]
            return z_id, z_name, found_zip
        return "0", "ไม่พบจังหวัด", found_zip 

    return "0", "ไม่พบจังหวัด", "-"


def extract_hybrid_anchor(page, anchor_keyword, offset_x=0, offset_y=-5, width=250, height=30):
    words = page.extract_words()
    anchor_bbox = None
    for w in words:
        if anchor_keyword in w['text']:
            anchor_bbox = (w['x0'], w['top'], w['x1'], w['bottom'])
            break
    if anchor_bbox:
        x0, top, x1, bottom = anchor_bbox
        target_bbox = (
            max(0, x1 + offset_x), max(0, top + offset_y), 
            min(page.width, x1 + offset_x + width), min(page.height, top + offset_y + height)
        )
        try:
            crop_page = page.within_bbox(target_bbox)
            text = crop_page.extract_text()
            if not text or len(text.strip()) < 2:
                img = crop_page.to_image(resolution=300).original
                text = _ocr(img)
            return clean_thai_text(text)
        except: return None
    return None

def extract_fixed_bbox(page, bbox):
    try:
        crop_page = page.within_bbox(bbox)
        text = crop_page.extract_text()
        if not text or len(text.strip()) < 2:
            img = crop_page.to_image(resolution=300).original
            text = _ocr(img)
        return clean_thai_text(text)
    except: return None


def _read_page(page, fitz_page, text):
    """Returns an Order without file details, or the reason the page is skipped."""
    lines = text.split("\n")
    if len(lines) <= 12:
        return "ไม่ใช่ใบจัดส่งแผ่นแรก (ข้อมูลสั้นเกินไป)"

    is_comset = "คอมประกอบ" in text or "comset" in text.lower()
    cust_code, cust_name = "", ""
    is_shopee = "Shopee" in text or "Shopee Order" in text
    is_lazada = "Customer NAME:" in text or "Lazada" in text or "LAZADA" in text
    is_tiktok = "V EZ" in text or "ND" in text[:100] or "TikTok" in text or ("Order ID:" in text and not is_shopee)

    if not (is_shopee or is_lazada or is_tiktok):
        return "ไม่ใช่ใบจัดส่ง Shopee, TikTok, หรือ Lazada"

    zone_id, raw_province, matched_zip = "0", "ไม่พบจังหวัด", "-"

    if is_lazada:
        platform_name, cust_type = "Lazada", "2"
        fitz_text = fitz_page.get_text()
        match_code = re.search(r'Order No\.:\s*(\d+)', fitz_text)
        if match_code: cust_code = match_code.group(1)
        for line in fitz_text.split('\n'):
            if "Customer NAME:" in line:
                name_raw = line.split("Customer NAME:")[-1].strip()
                cust_name = re.split(r'(26130|นครนายก)', name_raw)[0].strip()
                cust_name = re.sub(r'[/,\s]+$', '', cust_name).strip()
                break
    else:
        platform_name = "Shopee" if is_shopee else "TikTok"
        cust_type = "3" if is_shopee else "9"

        for line in lines:
            if "Order No." in line: cust_code = line.split("Order No.")[-1].strip().split()[0]
            elif "Order ID:" in line: cust_code = line.split("Order ID:")[-1].strip().split()[0]
        if not cust_code:
            match = re.search(r'\b[0-9]{6}[A-Z0-9]{8,9}\b|\b\d{15,18}\b', text) 
            if match: cust_code = match.group()

        for line in lines:
            kw_list = ["ถึง ", "ถึง:", "ผู้รับ:", "ผู้รับ", "Receiver:", "TO:", "(TO)"]
            if any(kw in line for kw in kw_list):
                for kw in kw_list:
                    if kw in line:
                        p_name = re.sub(r'(66|0)\d{8,9}.*$', '', line.split(kw)[-1].strip()).strip() 
                        if len(p_name) > 2: cust_name = p_name; break
            if cust_name: break

        if not cust_name:
            for i, line in enumerate(lines):
                if ("Order ID:" in line or "Order No." in line):
                    for j in range(1, 15):
                        if i + j < len(lines):
                            chk = lines[i+j].strip()
                            if chk and len(chk) >= 3 and not re.match(r'^[\d\s\-\,]+$', chk) and not re.match(r'^[\W_]*[A-Z0-9]+[\W_]*$', chk):
                                cust_name = chk; break
                    break

    if (not cust_name or len(cust_name) < 2) and not is_lazada:
        if is_shopee:
            rescue_name = extract_hybrid_anchor(page, "ผู้รับ", offset_x=30, width=350)
            if rescue_name: cust_name = re.sub(r'\(.*?\)', '', rescue_name).strip()
        elif is_tiktok:
            rescue_name = extract_fixed_bbox(page, (31, 135, 166, 152)) 
            if rescue_name: cust_name = rescue_name

    if not cust_code:
        return "หาเลขออเดอร์ Order ID ไม่เจอ"

    cust_name = clean_thai_text(cust_name)
    if is_shopee: cust_name = re.sub(r'ผู้รับ\s*\(.*?\)', '', cust_name).strip()

    # รวมศูนย์การหาจังหวัด ให้อ่านจาก PDF text ตามการทำงานของระบบ 5 หลัก (ใช้เหมือนกันหมดทุกแพลตฟอร์ม)
    zone_id, raw_province, matched_zip = find_province(text, lines=lines, platform=platform_name)

    return Order(code=cust_code, type_id=cust_type, zone_id=zone_id, province=raw_province,
                 platform=platform_name, name=cust_name if cust_name else "ไม่พบชื่อ",
                 is_comset=is_comset, matched_zip=matched_zip, raw_text=text)


def read_pdf(path: str, file_name: str,
             on_progress: Callable[[int, int], None] = lambda done, total: None
             ) -> tuple[list[Order], list[SkippedPage]]:
    import fitz
    import pdfplumber

    orders, skipped = [], []
    try:
        fitz_doc = fitz.open(path)
        if fitz_doc.needs_pass:
            fitz_doc.close()
            raise ValueError("ไฟล์มีรหัสผ่าน")
        pdf = pdfplumber.open(path)
    except Exception as e:
        raise PdfUnreadable(f"เปิดไฟล์ {file_name} ไม่ได้: {e}") from e
    with fitz_doc, pdf:
        total = len(pdf.pages)
        for number, page in enumerate(pdf.pages, 1):
            try:
                text = page.extract_text()
                found = (_read_page(page, fitz_doc[number - 1], text) if text
                         else "ไม่มีข้อมูลในหน้า PDF หรือหน้าว่าง")
            except Exception as e:
                found = f"อ่านหน้านี้ไม่สำเร็จ: {e}"
            if isinstance(found, Order):
                found.file_name, found.page, found.total_pages = file_name, number, total
                orders.append(found)
            else:
                skipped.append(SkippedPage(file_name, number, found))
            page.close()
            on_progress(number, total)
    return orders, skipped
