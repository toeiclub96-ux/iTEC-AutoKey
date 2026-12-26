"""Enters one order into ITECStock's Add Customer form, in the background.

Window behaviour this relies on is recorded in docs/itec-window-notes.md.
"""
import time
from dataclasses import dataclass
from enum import Enum
from typing import Callable

from models import Order
from winapi import ItecNotResponding, WinApi

VK_F2 = 0x71
MAIN_TITLE = "ลูกค้า (Customer)"
FORM_TITLE = "Add Customer"
CONFIRM_TITLE = "Confirm Save Data"
ERROR_TITLE = "Error"
DUPLICATE_PHRASE = "นี้ได้มีอยู่แล้วใน Database"
TYPE_NAMES = {"2": "LAZADA", "3": "SHOPEE", "9": "TIK TOK"}
LABELS = {"code": "Customer Code", "type": "Customer Type", "zone": "Zone ID",
          "name": "Name", "surname": "Surname", "sell": "Sell"}
LISTS = ("type", "zone", "sell")
POLL = 0.01
POPUP_SETTLE = 0.3  # a new popup may not have all its text yet


class Outcome(Enum):
    SAVED = "saved"
    DUPLICATE = "duplicate"
    MISMATCH = "mismatch"
    UNKNOWN_POPUP = "unknown_popup"


@dataclass
class Result:
    outcome: Outcome
    detail: str = ""


class ItecNotReady(Exception):
    """ITECStock is not waiting on the Customer window, or its form looks different."""


class _BadData(Exception):
    """Retrying cannot help: the order itself does not fit the form."""


class ItecDriver:
    def __init__(self, api: WinApi, timeout: float = 5.0, save_timeout: float = 20.0):
        self.api, self.timeout, self.save_timeout = api, timeout, save_timeout

    def check_ready(self) -> None:
        self._ready_main()

    def customer_open(self) -> bool:
        """True even when another window blocks it: opening a second Customer window would confuse typing."""
        return any(title.startswith(MAIN_TITLE) for title in self._windows().values())

    def enter(self, order: Order, before_save: Callable[[], None] = lambda: None) -> Result:
        problem = ""
        for _ in range(2):
            main = self._ready_main()
            form = self._open_form(main)
            try:
                fields, lists, buttons = self._map_form(form)
                expected = self._fill(order, fields, lists)
                problem = self._differences(expected, fields, lists)
                if not problem:
                    before_save()
                    problem = self._differences(expected, fields, lists)
            except _BadData as e:
                self._cancel(form)
                return Result(Outcome.MISMATCH, str(e))
            except ItecNotResponding:
                raise
            except Exception:
                self._cancel(form)
                raise
            if not problem:
                self.api.click(buttons["OK"])
                return self._finish_save(order, main, form)
            self._cancel(form)
        return Result(Outcome.MISMATCH, f"ค่าในฟอร์มไม่ตรง: {problem}")

    # --- windows ---
    def _windows(self, main=None) -> dict[int, str]:
        """Visible windows. With `main`, only those of its copy: the user may have other copies open."""
        pid = self.api.pid(main) if main else None
        found = {}
        for h in self.api.top_windows():
            if self.api.is_visible(h) and (pid is None or self.api.pid(h) == pid):
                title = self._text(h)
                if title:
                    found[h] = title
        return found

    def _text(self, hwnd) -> str:
        try:
            return self.api.text(hwnd)
        except ItecNotResponding:
            if self.api.is_window(hwnd):
                raise
            return ""  # closed between listing and reading

    def _wait(self, check, seconds=None):
        end = time.monotonic() + (self.timeout if seconds is None else seconds)
        while True:
            value = check()
            if value or time.monotonic() >= end:
                return value
            time.sleep(POLL)

    def _gone(self, hwnd) -> bool:
        return not self.api.is_window(hwnd) or not self.api.is_visible(hwnd)

    def _ready_main(self) -> int:
        windows = self._windows()
        mains = [h for h, title in windows.items() if title.startswith(MAIN_TITLE)]
        if len(mains) > 1:
            raise ItecNotReady("หน้า 'ลูกค้า (Customer)' เปิดอยู่มากกว่า 1 หน้า โปรดเปิดไว้หน้าเดียว")
        if not mains:
            raise ItecNotReady("ไม่พบหน้า 'ลูกค้า (Customer)' โปรดเปิดใน ITECStock ก่อน")
        if any(title.startswith(FORM_TITLE) for title in self._windows(mains[0]).values()):
            raise ItecNotReady("หน้า 'เพิ่ม รายการลูกค้า' เปิดค้างอยู่ โปรดปิดก่อน")
        if not self._wait(lambda: self.api.is_enabled(mains[0]), min(self.timeout, 1.0)):
            raise ItecNotReady("ITECStock มีหน้าต่างอื่นเปิดค้างอยู่ โปรดปิดก่อน")
        return mains[0]

    def _open_form(self, main) -> int:
        self.api.post_key(main, VK_F2)
        form = self._wait(lambda: next((h for h, t in self._windows(main).items() if t.startswith(FORM_TITLE)), None))
        if not form:
            raise ItecNotReady("เปิดหน้า 'เพิ่ม รายการลูกค้า' ไม่ได้")
        return form

    def _cancel(self, form) -> None:
        cancel = [h for h in self.api.children(form)
                  if ".BUTTON." in self.api.class_name(h) and self._caption(h) == "Cancel"]
        if len(cancel) == 1:
            self.api.click(cancel[0])
        if not self._wait(lambda: self._gone(form)):
            raise ItecNotResponding("ปิดหน้า 'เพิ่ม รายการลูกค้า' ไม่ได้")

    # --- form ---
    def _caption(self, hwnd) -> str:
        return self._text(hwnd).replace("&", "").strip()

    def _map_form(self, form):
        mapped = self._wait(lambda: self._try_map(form))
        if not mapped:
            raise ItecNotReady("หาช่องในหน้า 'เพิ่ม รายการลูกค้า' ไม่ครบ ยังไม่ได้ใส่ข้อมูล")
        return mapped

    def _try_map(self, form):
        controls = [(h, self.api.class_name(h), self.api.rect(h)) for h in self.api.children(form)]
        labels = [(self._caption(h), r) for h, c, r in controls if ".STATIC." in c]
        buttons = {self._caption(h): h for h, c, _ in controls if ".BUTTON." in c}

        def right_of(key, kind):
            text = LABELS[key]
            # "Sell (Sell ...)" carries extra text; every other label must match exactly
            rows = [r for t, r in labels if t == text or t.startswith(text + " (")]
            if len(rows) != 1:
                return None
            left, top, right, _ = rows[0]
            found = [(r[0], h) for h, c, r in controls
                     if kind in c and abs(r[1] - top) <= 4 and r[0] >= right - 6]
            return min(found)[1] if found else None

        fields = {k: right_of(k, ".EDIT.") for k in LABELS}
        lists = {k: right_of(k, ".COMBOBOX.") for k in LISTS}
        handles = [*fields.values(), *lists.values()]
        if None in handles or len(set(handles)) != len(handles) or not {"OK", "Cancel"} <= buttons.keys():
            return None
        return fields, lists, buttons

    def _fill(self, order, fields, lists) -> dict[str, tuple[str, str | None]]:
        """Fills the form. Returns {field: (expected text, expected list item)}."""
        typed = {"code": order.code, "name": order.name, "surname": order.surname}
        for key, value in typed.items():
            limit = self.api.text_limit(fields[key])
            if len(value) > limit:
                raise _BadData(f"{LABELS[key]} ยาวเกิน {limit} ตัวอักษร")
        sell_tag = f"(ID = {order.sell})"
        rules = {"type": (order.type_id, lambda item: item == TYPE_NAMES.get(order.type_id)),
                 "zone": (order.zone_id, lambda item: item == order.province),
                 "sell": (order.sell, lambda item: sell_tag in item)}
        choices = {}
        for key, (_, matches) in rules.items():
            hits = [(i, item) for i, item in enumerate(self.api.combo_items(lists[key])) if matches(item)]
            if len(hits) != 1:
                raise _BadData(f"ไม่พบ {LABELS[key]} ที่ตรงกันในรายการของ ITECStock")
            choices[key] = hits[0]
        for key, value in typed.items():
            self.api.set_text(fields[key], value)
        for key, (index, _) in choices.items():
            self.api.combo_pick(lists[key], index)
        return ({k: (v, None) for k, v in typed.items()}
                | {k: (rules[k][0], choices[k][1]) for k in LISTS})

    def _differences(self, expected, fields, lists) -> str:
        wrong = [LABELS[k] for k, (value, item) in expected.items()
                 if self.api.text(fields[k]) != value or (item is not None and self.api.text(lists[k]) != item)]
        return ", ".join(wrong)

    # --- saving ---
    def _finish_save(self, order, main, form) -> Result:
        end, confirmed, first_seen = time.monotonic() + self.save_timeout, None, {}
        while True:
            now = time.monotonic()
            if self._gone(main):
                raise ItecNotResponding("ITECStock ปิดไประหว่างบันทึก")
            # Windows reuses handles: ignore the answered popup only while it is still the confirmation.
            popups = {h: t for h, t in self._windows(main).items() if h not in (main, form)
                      and not (h == confirmed and t.startswith(CONFIRM_TITLE))}
            for popup, title in popups.items():
                parts = [(h, self.api.class_name(h), self._text(h)) for h in self.api.children(popup)]
                if self._is_duplicate(title, parts, order.code):
                    return self._leave_duplicate(popup, parts, form)
                yes = [h for h, c, t in parts if c == "Button" and t.replace("&", "").strip().lower() in ("yes", "ใช่")]
                if confirmed is None and title.startswith(CONFIRM_TITLE) and len(yes) == 1:
                    confirmed = popup
                    self.api.click(yes[0])
                elif now - first_seen.setdefault(popup, now) >= POPUP_SETTLE or now >= end:
                    said = " ".join(t for _, c, t in parts if c != "Button" and t)
                    return Result(Outcome.UNKNOWN_POPUP, f"{title}: {' '.join(said.split())}"[:500])
            if not popups and self._gone(form):
                if confirmed is None:
                    return Result(Outcome.UNKNOWN_POPUP, "ฟอร์มปิดไปโดยไม่ได้ยืนยันการบันทึก")
                if self.api.is_enabled(main):  # still disabled means ITECStock is showing something
                    return Result(Outcome.SAVED)
            if now >= end:
                return Result(Outcome.UNKNOWN_POPUP, "ITECStock ไม่แจ้งผลการบันทึกภายในเวลาที่กำหนด")
            time.sleep(POLL)

    @staticmethod
    def _is_duplicate(title, parts, code) -> bool:
        # The message quotes the customer's name, so loose keywords could match a person's name.
        said = "\n".join(t for _, _, t in parts)
        codes = [line.split("=", 1)[1].strip().casefold() for line in said.splitlines()
                 if line.strip().startswith("Customer Code =")]
        return title.startswith(ERROR_TITLE) and DUPLICATE_PHRASE in said and codes[:1] == [code.casefold()]

    def _leave_duplicate(self, popup, parts, form) -> Result:
        self.api.click(next(h for h, c, _ in parts if c == "Button"))
        if not self._wait(lambda: self._gone(popup)):
            raise ItecNotResponding("ปิดแจ้งเตือนข้อมูลซ้ำไม่ได้")
        self._wait(lambda: self.api.is_enabled(form))
        self._cancel(form)
        return Result(Outcome.DUPLICATE, "มีเลขออเดอร์นี้ใน ITECStock แล้ว")
