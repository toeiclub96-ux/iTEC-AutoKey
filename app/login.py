"""The password screen, shown inside the main window before anything else."""
import tkinter as tk

import customtkinter as ctk

from appdata import APP_NAME
from theme import ACCENT, ACCENT_HOVER, CARD, LINE, MUTED, RED, TEXT, center, font


class Login:
    def __init__(self, root, settings, shared=None):
        """`shared` is the administrator's password. Without it, this computer has its own."""
        self.root, self.settings, self.shared, self.accepted = root, settings, shared, False
        self.finished = tk.BooleanVar(root, False)
        first_run = not shared and not settings.has_password
        self.page = ctk.CTkFrame(root, fg_color="transparent")
        self.page.pack(fill="both", expand=True)
        card = ctk.CTkFrame(self.page, fg_color=CARD, border_color=LINE, border_width=1, corner_radius=16)
        card.place(relx=0.5, rely=0.5, anchor="center")
        inside = ctk.CTkFrame(card, fg_color="transparent")
        inside.pack(padx=36, pady=30)
        ctk.CTkLabel(inside, text=APP_NAME, font=font(28), text_color=TEXT, anchor="w").pack(fill="x")
        ctk.CTkLabel(inside, font=font(14), text_color=MUTED, justify="left", anchor="w",
                     text="คีย์ลูกค้าจากใบจัดส่งเข้า ITECStock อัตโนมัติ\nทำงานเบื้องหลัง ไม่แย่งเมาส์และคีย์บอร์ด"
                     ).pack(fill="x", pady=(4, 18))
        prompts = (["ตั้งรหัสผ่านใหม่ (เปิดใช้ครั้งแรก)", "พิมพ์รหัสผ่านอีกครั้ง"] if first_run
                   else ["ใส่รหัสผ่านที่ได้จากผู้ดูแล" if shared else "ใส่รหัสผ่านเพื่อเข้าใช้งาน"])
        self.entries = []
        for prompt in prompts:
            ctk.CTkLabel(inside, text=prompt, font=font(14), text_color=TEXT, anchor="w").pack(fill="x")
            entry = ctk.CTkEntry(inside, show="●", font=font(16), width=360, height=44, corner_radius=10,
                                 border_color=LINE, fg_color=CARD, text_color=TEXT)
            entry.pack(fill="x", pady=(4, 10))
            entry.bind("<Return>", lambda _: self.submit())
            self.entries.append(entry)
        self.error = ctk.CTkLabel(inside, text="", font=font(13), text_color=RED, anchor="w")
        self.error.pack(fill="x")
        ctk.CTkButton(inside, text="ตั้งรหัสผ่าน" if first_run else "เข้าใช้งาน", font=font(16), height=46,
                      corner_radius=10, fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#FFFFFF",
                      command=self.submit).pack(fill="x", pady=(6, 0))
        center(root, 560, 560 if first_run else 470)
        root.protocol("WM_DELETE_WINDOW", self.close)

    def submit(self):
        values = [entry.get() for entry in self.entries]
        if self.shared:
            if not self.shared.check(values[0]):
                return self._refuse("รหัสผ่านไม่ถูกต้อง ขอรหัสจากผู้ดูแล")
        elif self.settings.has_password:
            if not self.settings.check_password(values[0]):
                return self._refuse("รหัสผ่านไม่ถูกต้อง ลองใหม่อีกครั้ง")
        elif not values[0]:
            return self._refuse("กรุณาใส่รหัสผ่าน")
        elif values[0] != values[1]:
            return self._refuse("รหัสผ่านสองช่องไม่ตรงกัน")
        else:
            self.settings.set_password(values[0])
            self.settings.save()
        self.accepted = True
        self.close()

    def _refuse(self, text):
        self.error.configure(text=text)
        self.entries[0].focus_set()
        self.entries[0].select_range(0, "end")

    def close(self):
        self.finished.set(True)

    def wait(self) -> bool:
        self.root.deiconify()
        self.root.after(50, self.entries[0].focus_force)
        self.root.wait_variable(self.finished)
        self.page.destroy()
        return self.accepted
