"""Starts ITECStock, logs in, and opens the Customer screen, by window messages only.

It logs in once and never retries, so a wrong password cannot lock the account. It never presses a
button in a window it does not know: it leaves that window open and reports its text.
"""
import subprocess
import threading
import time
from pathlib import Path

import menus
from itec_driver import MAIN_TITLE
from winapi import ItecNotResponding, WinApi

EXE = Path(r"C:\Program Files (x86)\SOFTBOX\ITECStock\ITECStock2007.exe")
LOGIN_TITLE, HOME_TITLE = "Get Password", "ITECStock 2007 Main Form"
USER_LABEL, PASSWORD_LABEL = "User Name", "Password"
MENU, MENU_ITEM = "Sell", "ลูกค้า (Customer)"
VK_RETURN = 0x0D


class OpenFailed(Exception):
    """ITECStock was not opened all the way. The message says what the user should do."""


def start_itec() -> int:
    if not EXE.exists():
        raise OpenFailed(f"ไม่พบ ITECStock ที่ {EXE}")
    return subprocess.Popen([str(EXE)], cwd=str(EXE.parent)).pid


class ItecOpener:
    def __init__(self, api: WinApi, start=start_itec, item_of=menus.item_of, timeout: float = 30.0,
                 settle: float = 0.5):
        self.api, self.start, self.item_of = api, start, item_of
        self.timeout, self.settle = timeout, settle

    def open(self, user: str, password: str) -> None:
        pid = self.start()
        login = self._wait(lambda: self._find(pid, LOGIN_TITLE))
        if not login:
            raise OpenFailed("ITECStock ไม่แสดงหน้าล็อกอิน")
        self._log_in(pid, login, user, password)
        home = self._wait(lambda: self._home(pid, login))
        if not home:
            raise OpenFailed("ITECStock ไม่ผ่านหน้าล็อกอิน โปรดตรวจชื่อผู้ใช้และรหัสผ่านในหน้าตั้งค่า")
        self._choose_customer(home)
        if not self._wait(lambda: self._find(pid, MAIN_TITLE)):
            raise OpenFailed("เปิดหน้า 'ลูกค้า (Customer)' ไม่สำเร็จ โปรดเปิดเองใน ITECStock")

    def _windows(self, pid) -> dict[int, str]:
        found = {}
        for h in self.api.top_windows():
            if self.api.pid(h) == pid and self.api.is_visible(h):
                try:
                    found[h] = self.api.text(h)
                except ItecNotResponding:  # busy starting, or just closed
                    continue
        return found

    def _find(self, pid, title):
        return next((h for h, text in self._windows(pid).items() if text.startswith(title)), None)

    def _wait(self, check):
        end = time.monotonic() + self.timeout
        while True:
            value = check()
            if value or time.monotonic() >= end:
                return value
            time.sleep(0.05)

    def _log_in(self, pid, login, user, password):
        fields = self._wait(lambda: self._login_fields(login))
        if not fields:
            raise OpenFailed("หน้าล็อกอินของ ITECStock ไม่เหมือนเดิม ยังไม่ได้ใส่ข้อมูล")
        user_box, password_box = fields
        try:
            self.api.set_text(user_box, user)
            self.api.set_text(password_box, password)
            if self.api.text(user_box) != user:
                raise OpenFailed("ใส่ชื่อผู้ใช้ในหน้าล็อกอินไม่สำเร็จ")
            self.api.post_key(password_box, VK_RETURN)
        except ItecNotResponding as e:
            raise OpenFailed("ITECStock ไม่ตอบสนองที่หน้าล็อกอิน") from e

    def _login_fields(self, login):
        try:
            controls = [(h, self.api.class_name(h), self.api.rect(h)) for h in self.api.children(login)]
            labels = {self.api.text(h).replace("&", "").strip(): r for h, c, r in controls if ".STATIC." in c}
        except ItecNotResponding:
            return None
        boxes = []
        for name in (USER_LABEL, PASSWORD_LABEL):
            if name not in labels:
                return None
            top = labels[name][1]
            row = [h for h, c, r in controls if ".EDIT." in c and abs(r[1] - top) <= 4]
            if len(row) != 1:
                return None
            boxes.append(row[0])
        return boxes if boxes[0] != boxes[1] else None

    def _home(self, pid, login):
        """The main window once login is over. Raises when ITECStock shows anything else."""
        windows = self._windows(pid)
        home = next((h for h, text in windows.items() if text == HOME_TITLE), None)
        others = [h for h in windows if h not in (home, login) and (windows[h] or self._message(h))]
        if others:
            time.sleep(self.settle)  # a new window may not have all its text yet
            shown = [m for h in others if self.api.is_window(h) and (m := f"{windows[h]} {self._message(h)}".strip())]
            if shown:
                raise OpenFailed(f"ITECStock แจ้งว่า: {' '.join(shown)[:200]}")
            return None
        return home if home and login not in windows and self.api.is_enabled(home) else None

    def _message(self, hwnd) -> str:
        try:
            if self.api.class_name(hwnd) != "#32770":
                return ""
            texts = [self.api.text(c) for c in self.api.children(hwnd) if self.api.class_name(c) == "Static"]
            return " ".join(" ".join(texts).split())
        except ItecNotResponding:
            return ""

    def _choose_customer(self, home):
        """Runs on its own thread: ITECStock answers only when the chosen screen closes."""
        found, result = threading.Event(), []

        def work():
            try:
                item = self._wait(lambda: self._customer_item(home))
                result.append(item is not None)
                found.set()
                if item:
                    item.choose()
            except Exception:
                found.set()
        threading.Thread(target=work, daemon=True).start()
        found.wait(self.timeout + 5)
        if result != [True]:
            raise OpenFailed("ไม่พบเมนู Sell > ลูกค้า (Customer) ใน ITECStock")

    def _customer_item(self, home):
        for h in self.api.children(home):
            bar = self.item_of(h)
            for menu in bar.children() if bar else []:
                if menu.name == MENU:
                    for item in menu.children():
                        if item.name == MENU_ITEM and item.available:
                            return item
        return None
