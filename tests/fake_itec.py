"""An in-memory ITECStock with the same methods as WinApi, copied from docs/itec-window-notes.md."""
from winapi import ItecNotResponding

MAIN, FORM, POPUP, OTHER_COPY = 1, 2, 3, 900
PROVINCES = ["Not Specify Zone", "กรุงเทพมหานคร", "ชลบุรี", "ทั่วไป"]
LISTS = {
    "type": (["Not Specify Customer Type", "LAZADA", "SHOPEE", "TIK TOK", "ทั่วไป"], ["0", "2", "3", "9", "1"]),
    "zone": (PROVINCES, ["0", "78", "54", "1"]),
    "sell": (["Not Specify Customer Group", "คุณหนึ่ง (ID = 1)", "คุณสิบสอง (ID = 12)"], ["0", "1", "12"]),
}
ROWS = {"code": ("C&ustomer Code", 60), "type": ("Customer T&ype", 90), "zone": ("&Zone ID", 120),
        "name": ("Na&me", 150), "surname": ("Su&rname", 180), "sell": ("&Sell (Sell ที่ดูแลลูกค้า)", 210)}


class FakeItec:
    def __init__(self, *, duplicate=False, unknown_popup=False, overwrite_field=None, hang=False,
                 text_limits=None, missing_label=None, close_without_confirm=False, die_on_ok=False,
                 dead_ok=False, error_after_yes=False):
        self.duplicate, self.unknown_popup, self.overwrite_field = duplicate, unknown_popup, overwrite_field
        self.hang, self.missing_label = hang, missing_label
        self.close_without_confirm, self.die_on_ok, self.dead_ok = close_without_confirm, die_on_ok, dead_ok
        self.error_after_yes = error_after_yes
        self.limits = {"code": 20, "name": 100, "surname": 200} | (text_limits or {})
        self.running, self.form_open, self.popup = True, False, None
        self.ok_clicks, self.opened, self.writes, self.popup_clicks = 0, 0, 0, []
        self.saved = []
        self.other_copy = None  # title of a window in a second ITECStock that the user has open
        self.values, self.picked = {}, {}
        self.controls = {}
        for i, (key, (label, top)) in enumerate(ROWS.items()):
            base = 100 + i * 10
            self.controls[base] = ("label", key, label, (10, top, 100, top + 20))
            self.controls[base + 1] = ("edit", key, None, (102, top, 160, top + 20))
            if key in LISTS:
                self.controls[base + 2] = ("combo", key, None, (162, top - 1, 300, top + 20))
        self.controls[200] = ("button", "OK", "OK", (10, 300, 80, 325))
        self.controls[201] = ("button", "Cancel", "Cancel", (90, 300, 160, 325))

    def user_opens_form(self):
        self.form_open = True
        self.opened += 1
        self.values = {k: "" for k in ROWS} | {"type": "1", "zone": "1", "sell": "0"}
        self.picked = {"type": 4, "zone": 3, "sell": 0}

    # --- WinApi methods ---
    def top_windows(self, exe="ITECStock2007.exe"):
        if not self.running:
            return []
        return [h for h, there in ((OTHER_COPY, self.other_copy), (POPUP, self.popup), (FORM, self.form_open), (MAIN, True)) if there]

    def pid(self, hwnd):
        return 2 if hwnd == OTHER_COPY else 1

    def children(self, hwnd):
        if hwnd == FORM and self.form_open:
            return [h for h, c in self.controls.items() if not (c[0] == "label" and c[1] == self.missing_label)]
        if hwnd == POPUP and self.popup:
            return [300 + i for i in range(1 + len(self.popup["buttons"]))]
        return []

    def _check(self, hwnd):
        if self.hang or not self.is_window(hwnd):
            raise ItecNotResponding(str(hwnd))

    def text(self, hwnd):
        if hwnd == OTHER_COPY:
            return self.other_copy
        self._check(hwnd)
        if hwnd == MAIN:
            return "ลูกค้า (Customer)"
        if hwnd == FORM:
            return "Add Customer (เพิ่ม รายการลูกค้า)"
        if hwnd == POPUP:
            return self.popup["title"]
        if hwnd >= 300:
            return ([self.popup["body"]] + self.popup["buttons"])[hwnd - 300]
        kind, key, label, _ = self.controls[hwnd]
        if kind == "edit":
            return self.values[key]
        return LISTS[key][0][self.picked[key]] if kind == "combo" else label

    def set_text(self, hwnd, value):
        self._check(hwnd)
        self.writes += 1
        key = self.controls[hwnd][1]
        self.values[key] = "คนพิมพ์ทับ" if key == self.overwrite_field else value

    def class_name(self, hwnd):
        if hwnd in (MAIN, FORM, OTHER_COPY):
            return "WindowsForms10.Window.8.app.0"
        if hwnd == POPUP:
            return "#32770"
        if hwnd >= 300:
            return "Static" if hwnd == 300 else "Button"
        kind = {"label": "STATIC", "edit": "EDIT", "combo": "COMBOBOX", "button": "BUTTON"}
        return f"WindowsForms10.{kind[self.controls[hwnd][0]]}.app.0"

    def rect(self, hwnd):
        return self.controls[hwnd][3]

    def is_window(self, hwnd):
        if not self.running:
            return False
        if hwnd == OTHER_COPY:
            return bool(self.other_copy)
        if hwnd == MAIN:
            return True
        return bool(self.popup) if hwnd == POPUP or hwnd >= 300 else self.form_open

    is_visible = is_window

    def is_enabled(self, hwnd):
        return self.is_window(hwnd) and not {MAIN: self.form_open or self.popup, FORM: self.popup}.get(hwnd)

    def text_limit(self, hwnd):
        return self.limits.get(self.controls[hwnd][1], 32767)

    def combo_items(self, hwnd):
        self._check(hwnd)
        return list(LISTS[self.controls[hwnd][1]][0])

    def combo_pick(self, hwnd, index):
        self._check(hwnd)
        self.writes += 1
        key = self.controls[hwnd][1]
        self.picked[key], self.values[key] = index, LISTS[key][1][index]

    def post_key(self, hwnd, vk):
        if hwnd == MAIN and vk == 0x71 and not self.form_open:
            self.user_opens_form()

    def click(self, hwnd):
        if hwnd == 201:
            self.form_open = False
        elif hwnd == 200:
            self._ok()
        elif hwnd > 300:
            self._popup_button(self.popup["buttons"][hwnd - 301])

    def foreground(self):
        return 999

    # --- behaviour ---
    def _ok(self):
        self.ok_clicks += 1
        if self.dead_ok:
            return
        if self.die_on_ok:
            self.running = False
        elif self.close_without_confirm:
            self.form_open = False
        elif self.unknown_popup:
            self.popup = {"title": "แปลก", "body": "ข้อมูลซ้ำ ขาด database", "buttons": ["OK"]}
        elif self.duplicate or self.values["code"] in [s["code"] for s in self.saved]:
            self.popup = {"title": "Error (ผิดพลาด)", "buttons": ["OK"],
                          "body": f"รหัสลูกค้า\nCustomer Code = {self.values['code']}\n\nName = {self.values['name']}\n"
                                  "\n นี้ได้มีอยู่แล้วใน Database\nไม่สามารถ เพิ่ม Customer Code นี้เข้าไปได้อีก\n"}
        else:
            self.popup = {"title": "Confirm Save Data (ยืนยันการบันทึกข้อมูล)", "buttons": ["&Yes", "&No"],
                          "body": "Do you want to save this record?"}

    def _popup_button(self, caption):
        self.popup_clicks.append(caption)
        self.popup = None
        if caption == "&Yes" and self.error_after_yes:
            self.popup = {"title": "Error (ผิดพลาด)", "body": "บันทึกไม่สำเร็จ", "buttons": ["OK"]}
        elif caption == "&Yes":
            self.saved.append(dict(self.values))
            self.form_open = False
