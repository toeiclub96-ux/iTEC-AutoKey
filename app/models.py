from dataclasses import dataclass
from enum import StrEnum


@dataclass
class Order:
    code: str
    type_id: str
    zone_id: str
    province: str
    platform: str
    name: str
    surname: str = "."
    sell: str = "12"
    file_name: str = ""
    page: int = 0
    total_pages: int = 0
    is_comset: bool = False
    matched_zip: str = "-"
    raw_text: str = ""
    province_confirmed: bool = False  # by the user


class Status(StrEnum):
    NEEDS_FIX = "ต้องแก้"
    READY = "รอคีย์"
    SAVING = "กำลังบันทึก"
    DONE = "สำเร็จ"
    DUPLICATE = "ซ้ำ"
    SKIPPED = "ข้าม"
    CHECK = "ต้องตรวจ"
    USER_HANDLED = "ผู้ใช้จัดการเอง"
