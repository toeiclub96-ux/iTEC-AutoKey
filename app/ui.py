"""The program window. Reading and typing run on other threads and report back through a queue."""
import ctypes
import os
import queue as queues
import threading
import time
import tkinter as tk
from collections import Counter
from tkinter import filedialog, messagebox, ttk
from typing import Callable

import customtkinter as ctk
from tkinterdnd2 import DND_FILES

import theme
from appdata import APP_NAME
from itec_driver import ItecDriver, ItecNotReady
from itec_opener import OpenFailed
from job_queue import EDITABLE, FINISHED, JobQueue, needs_confirmation
from models import Status
from pdf_reader import PROVINCES, PdfUnreadable, read_pdf
from runner import Runner
from settings import Settings
from theme import (ACCENT, ACCENT_HOVER, ACCENT_SOFT, AMBER, CARD, GREEN, LINE, MUTED, ON_SOFT, PAGE, RED, RED_SOFT,
                   SIDEBAR, TEXT, font, icon, pick)
from version import VERSION
from winapi import ItecNotResponding

TABS = {"รอคีย์": (Status.READY, Status.SAVING), "ต้องแก้": (Status.NEEDS_FIX,), "ต้องตรวจ": (Status.CHECK,),
        "สำเร็จ": (Status.DONE,), "ข้าม": (Status.SKIPPED, Status.DUPLICATE, Status.USER_HANDLED)}
TAB_ICONS = {"รอคีย์": "ready", "ต้องแก้": "fix", "ต้องตรวจ": "check", "สำเร็จ": "done", "ข้าม": "skip"}
HINTS = {"รอคีย์": "พร้อมคีย์ คลิกที่ชื่อหรือจังหวัดเพื่อแก้ได้",
         "ต้องแก้": "คลิกที่ชื่อหรือจังหวัดเพื่อแก้ ถ้าจังหวัดถูกแล้วให้เลือกรายการแล้วกด ยืนยันจังหวัด",
         "ต้องตรวจ": "ไม่แน่ใจว่าบันทึกแล้วหรือไม่ ค้นเลขออเดอร์ใน ITECStock ก่อนกดคีย์ใหม่",
         "สำเร็จ": "บันทึกลง ITECStock แล้ว แสดง 2 ชั่วโมงล่าสุด",
         "ข้าม": "ไม่ได้คีย์ เพราะซ้ำ ถูกเอาออก หรือไม่ใช่ใบจัดส่ง ดูเหตุผลที่หมายเหตุ"}
COLUMNS = {"code": ("ออเดอร์", 165), "name": ("ชื่อ", 200), "province": ("จังหวัด", 150), "note": ("หมายเหตุ", 230),
           "page": ("หน้า", 55), "file": ("ไฟล์", 150)}
# Which orders each button may act on: {new status: (allowed current states, reason)}
CHANGES = {Status.SKIPPED: ((Status.NEEDS_FIX, Status.READY), "ผู้ใช้เอาออก"),
           Status.USER_HANDLED: ((Status.NEEDS_FIX, Status.READY, Status.CHECK), ""),
           Status.READY: ((Status.CHECK,), "")}
OPTIONS = {"skip_comset": ("ข้ามคอมประกอบ", "ไม่คีย์ออเดอร์ที่เป็นคอมประกอบ รายการยังอยู่ในคิว"),
           "skip_duplicate": ("ข้ามออเดอร์ซ้ำ", "ถ้ามีเลขออเดอร์ใน ITECStock แล้ว ให้ทำรายการถัดไป ถ้าปิดไว้จะหยุดรอ"),
           "auto_open": ("เปิด ITECStock เองตอนเริ่มโปรแกรม", "ใช้ชื่อและรหัส ITECStock ที่บันทึกไว้ด้านล่าง"),
           "auto_start": ("เริ่มเองเมื่ออ่านเสร็จ", "คีย์ลง ITECStock ทันทีหลังอ่าน PDF โดยไม่รอให้กดเริ่ม")}
APPEARANCES = {"ตามเครื่อง": "system", "สว่าง": "light", "มืด": "dark"}
CREDIT = "Powered by Toei · iHC"
DROP_TEXT = "ลากไฟล์ PDF มาวางที่นี่ หรือคลิกเพื่อเลือก"
ZONES = {name: zone for zone, name in PROVINCES.items()}
ZONE_ITEMS = sorted(f"{name} ({zone})" for name, zone in ZONES.items())
SHOW_FINISHED_SECONDS = 2 * 3600
POLL_MS, ITEC_CHECK_SECONDS = 50, 3


class App:
    def __init__(self, root, queue: JobQueue, driver: ItecDriver, settings: Settings, log_folder: str,
                 reader: Callable = read_pdf, opener=None):
        self.root, self.queue, self.driver, self.settings = root, queue, driver, settings
        self.log_folder, self.reader, self.opener, self.opening = log_folder, reader, opener, False
        self.events, self.to_read = queues.Queue(), queues.Queue()
        self.runner = Runner(queue, driver, lambda name, data: self.events.put((name, data)))
        self.messages, self.tab = [], "รอคีย์"
        self.reading, self.busy, self.closing, self.closed = 0, False, False, False
        self.run_results, self.run_started, self.jobs, self.editor = Counter(), 0.0, {}, None
        self._main_icons = {}
        ctk.set_appearance_mode(settings.appearance)
        self._build()
        self._theme_changed()
        ctk.AppearanceModeTracker.add(self._theme_changed, root)
        self.refresh()
        for target in (self._read_files, self._watch_itec):
            threading.Thread(target=target, daemon=True).start()
        self._timer = root.after(POLL_MS, self._poll)
        if settings.auto_open and settings.has_itec_login:
            self.open_itec()

    # --- layout ---
    def _build(self):
        root = self.root
        theme.center(root, 1360, 840)
        # Wide enough for every column, but never wider than a small or enlarged screen.
        root.minsize(min(1120, int(root.winfo_screenwidth() * 0.9 / theme.scale(root))), 600)
        root.grid_columnconfigure(1, weight=1)
        root.grid_rowconfigure(0, weight=1)
        self._build_sidebar(root)
        self.orders_page = ctk.CTkFrame(root, fg_color=PAGE, corner_radius=0)
        self.settings_page = ctk.CTkFrame(root, fg_color=PAGE, corner_radius=0)
        self._build_orders(self.orders_page)
        self._build_settings(self.settings_page)
        self._show_page(self.orders_page)
        root.drop_target_register(DND_FILES)
        root.dnd_bind("<<Drop>>", self.on_drop)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _nav_button(self, parent, text, image, command):
        return ctk.CTkButton(parent, text=text, image=icon(image), command=command, font=font(15), height=42,
                             corner_radius=10, anchor="w", fg_color="transparent", text_color=TEXT, hover_color=LINE)

    def _build_sidebar(self, root):
        side = ctk.CTkFrame(root, fg_color=SIDEBAR, corner_radius=0, width=220)
        side.grid(row=0, column=0, sticky="ns")
        side.pack_propagate(False)
        ctk.CTkLabel(side, text=APP_NAME, font=font(22), text_color=TEXT, anchor="w").pack(
            fill="x", padx=20, pady=(22, 18))
        self.tab_buttons, self.tab_counts = {}, {}
        for name in TABS:
            button = self._nav_button(side, name, TAB_ICONS[name], lambda n=name: self.show_tab(n))
            button.pack(fill="x", padx=12, pady=2)
            count = ctk.CTkLabel(button, text="0", font=font(14), height=20, fg_color="transparent")
            count.place(relx=1, rely=0.5, x=-14, anchor="e")
            count.bind("<Button-1>", lambda _, n=name: self.show_tab(n))
            self.tab_buttons[name], self.tab_counts[name] = button, count
        about = ctk.CTkFrame(side, fg_color="transparent")
        about.pack(side="bottom", fill="x", padx=20, pady=(0, 12))
        for text in (f"เวอร์ชัน {VERSION}", CREDIT):
            ctk.CTkLabel(about, text=text, font=font(12), text_color=MUTED, anchor="w", height=18).pack(fill="x")
        self.settings_button = self._nav_button(side, "ตั้งค่า", "settings", lambda: self._show_page(self.settings_page))
        self.settings_button.pack(side="bottom", fill="x", padx=12, pady=(4, 8))
        self.open_button = ctk.CTkButton(side, text="เปิด ITECStock", command=self.open_itec, font=font(14), height=34,
                                         corner_radius=8, fg_color="transparent", border_width=1, border_color=LINE,
                                         text_color=TEXT, hover_color=LINE)
        self.open_button.pack(side="bottom", fill="x", padx=16, pady=4)
        self.itec_label = ctk.CTkLabel(side, text="ITEC: กำลังตรวจ", font=font(13), text_color=MUTED, anchor="w",
                                       justify="left", wraplength=180)
        self.itec_label.pack(side="bottom", fill="x", padx=20, pady=6)

    def _card(self, parent):
        return ctk.CTkFrame(parent, fg_color=CARD, border_color=LINE, border_width=1, corner_radius=14)

    def _build_orders(self, page):
        self.drop = ctk.CTkButton(page, text=DROP_TEXT, image=icon("upload", 24, ON_SOFT), command=self.choose_files,
                                  font=font(17), height=84, corner_radius=14, fg_color=ACCENT_SOFT, text_color=ON_SOFT,
                                  hover_color=ACCENT_SOFT, border_width=2, border_color=ACCENT)
        self.drop.pack(fill="x", padx=20, pady=(20, 12))

        status = self._card(page)
        status.pack(fill="x", padx=20)
        self.main_button = ctk.CTkButton(status, font=font(16), height=46, width=190, corner_radius=10,
                                         text_color="#FFFFFF", text_color_disabled="#E3ECFD", fg_color=ACCENT,
                                         hover_color=ACCENT_HOVER, command=self._main_pressed)
        self.main_button.pack(side="right", padx=16, pady=14)
        words = ctk.CTkFrame(status, fg_color="transparent")
        words.pack(side="left", fill="x", expand=True, padx=(18, 8))
        line = ctk.CTkFrame(words, fg_color="transparent")
        line.pack(fill="x")
        self.progress_label = ctk.CTkLabel(line, text="", font=font(16), text_color=TEXT)
        self.progress_label.pack(side="left")
        self.time_label = ctk.CTkLabel(line, text="", font=font(14), text_color=MUTED)
        self.time_label.pack(side="right")
        self.progress = ctk.CTkProgressBar(words, height=8, corner_radius=4, fg_color=LINE, progress_color=ACCENT)
        self.progress.set(0)
        self.progress.pack(fill="x", pady=(6, 0))

        # Packed from the bottom up, so a small window shrinks the table and not the buttons.
        news = ctk.CTkFrame(page, fg_color="transparent")
        news.pack(side="bottom", fill="x", padx=20, pady=(8, 14))
        ctk.CTkButton(news, text="ดูทั้งหมด", width=84, height=28, font=font(13), fg_color="transparent",
                      text_color=ON_SOFT, hover_color=LINE, command=self.show_messages).pack(side="right")
        self.message_label = ctk.CTkLabel(news, text="", font=font(13), text_color=MUTED, anchor="w")
        self.message_label.pack(side="left", fill="x", expand=True)

        card = self._card(page)
        card.pack(fill="both", expand=True, padx=20, pady=(12, 0))
        self.hint = ctk.CTkLabel(card, text="", font=font(14), text_color=MUTED, anchor="w")
        self.hint.pack(fill="x", padx=18, pady=(12, 4))
        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(side="bottom", fill="x", padx=14, pady=12)
        self.action_buttons = {}
        for text, new in (("เอาออกจากคิว", Status.SKIPPED), ("จัดการเองแล้ว", Status.USER_HANDLED),
                          ("คีย์ใหม่", Status.READY)):
            self.action_buttons[new] = self._small_button(actions, text, lambda s=new: self.change_selected(s))
        self.confirm_button = self._small_button(actions, "ยืนยันจังหวัด", self.confirm_selected)
        self.raw_button = self._small_button(actions, "ดูข้อความดิบ", self.show_raw)

        middle = ctk.CTkFrame(card, fg_color="transparent")
        middle.pack(fill="both", expand=True, padx=14)
        self.table = ttk.Treeview(middle, columns=list(COLUMNS), show="tree headings", selectmode="extended",
                                  style="Orders.Treeview")
        factor = theme.scale(self.root)
        self.table.heading("#0", text="จาก", anchor="w")
        self.table.column("#0", width=int(92 * factor), minwidth=int(92 * factor), stretch=False)
        for key, (title, width) in COLUMNS.items():
            self.table.heading(key, text=title, anchor="w")
            self.table.column(key, width=int(width * factor), minwidth=int(width * factor * 0.6),
                              stretch=key in ("name", "note", "file"))
        scroll = ctk.CTkScrollbar(middle, command=self._scroll, button_color=LINE, button_hover_color=MUTED)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.table.pack(side="left", fill="both", expand=True)
        self.table.bind("<ButtonRelease-1>", self._clicked)
        self.table.bind("<<TreeviewSelect>>", lambda _: self._update_buttons())
        self.table.bind("<MouseWheel>", lambda _: self._commit_editor())

    def _small_button(self, parent, text, command):
        button = ctk.CTkButton(parent, text=text, command=command, font=font(14), height=34, width=110,
                               corner_radius=8, fg_color="transparent", border_width=1, border_color=LINE,
                               text_color=TEXT, text_color_disabled=("#A8AFBA", "#5B6472"), hover_color=LINE)
        button.pack(side="left", padx=(0, 8))
        return button

    def _build_settings(self, page):
        ctk.CTkLabel(page, text="ตั้งค่า", font=font(24), text_color=TEXT, anchor="w").pack(
            fill="x", padx=24, pady=(24, 12))
        area = ctk.CTkScrollableFrame(page, fg_color="transparent")  # scrolls when the window is small
        area.pack(fill="both", expand=True, padx=(12, 4), pady=(0, 12))
        card = self._card(area)
        card.pack(fill="x", padx=8)
        self.option_boxes = {}
        for key, (title, text) in OPTIONS.items():
            setattr(self, key, tk.BooleanVar(self.root, getattr(self.settings, key)))
            row = self._settings_row(card, title, text)
            box = ctk.CTkSwitch(row, text="", width=48, variable=getattr(self, key), command=self.save_options,
                                progress_color=ACCENT, fg_color=("#C3C9D2", "#4A505C"), button_color=("#5B6472", "#FFFFFF"),
                                button_hover_color=("#5B6472", "#FFFFFF"), switch_width=44, switch_height=24)
            box.pack(side="right")
            self.option_boxes[key] = box
        row = self._settings_row(card, "สีหน้าจอ", "เลือกโหมดสว่างหรือมืด")
        self.appearance = ctk.CTkSegmentedButton(row, values=list(APPEARANCES), font=font(14), height=34,
                                                 command=self.set_appearance, selected_color=CARD,
                                                 selected_hover_color=CARD, fg_color=LINE,
                                                 unselected_color=LINE, unselected_hover_color=LINE,
                                                 text_color=TEXT)
        self.appearance.set(next(k for k, v in APPEARANCES.items() if v == self.settings.appearance))
        self.appearance.pack(side="right")

        card = self._card(area)
        card.pack(fill="x", padx=8, pady=12)
        row = self._settings_row(card, "บัญชี ITECStock", "รหัสผ่านถูกเข้ารหัสและเก็บในเครื่องนี้เท่านั้น")
        self.itec_user, self.itec_password = (
            ctk.CTkEntry(row, width=170, height=36, corner_radius=8, font=font(14), border_color=LINE, fg_color=CARD,
                         text_color=TEXT, placeholder_text=hint, show=show)
            for hint, show in (("ชื่อผู้ใช้", ""), ("รหัสผ่าน", "●")))
        self.login_button = ctk.CTkButton(row, text="บันทึก", width=80, height=36, corner_radius=8, font=font(14),
                                          fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#FFFFFF",
                                          command=self.save_itec_login)
        for widget in (self.login_button, self.itec_password, self.itec_user):
            widget.pack(side="right", padx=(8, 0))
        self.login_note = ctk.CTkLabel(card, text="", font=font(13), text_color=MUTED, anchor="w")
        self.login_note.pack(fill="x", padx=20, pady=(0, 12))
        if self.settings.has_itec_login:
            self.itec_user.insert(0, self.settings.itec_user)
            self.login_note.configure(text="บันทึกไว้แล้ว ถ้าจะเปลี่ยนให้ใส่รหัสผ่านใหม่ ถ้าจะลบให้เว้นชื่อผู้ใช้ว่าง")

    def _settings_row(self, card, title, text):
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=12)
        words = ctk.CTkFrame(row, fg_color="transparent")
        words.pack(side="left")
        ctk.CTkLabel(words, text=title, font=font(16), text_color=TEXT, anchor="w").pack(fill="x")
        ctk.CTkLabel(words, text=text + "  ", font=font(13), text_color=MUTED, anchor="w").pack(fill="x")
        return row  # the two spaces stop the last Thai letter from being cut off

    def _show_page(self, page):
        self._commit_editor()
        for other in (self.orders_page, self.settings_page):
            if other is not page:
                other.grid_forget()
        page.grid(row=0, column=1, sticky="nsew")
        self.page = page
        self._update_sidebar()

    def _update_sidebar(self):
        for name, button in self.tab_buttons.items():
            count, chosen = self._count(name), self.page is self.orders_page and name == self.tab
            alert = count and name in ("ต้องแก้", "ต้องตรวจ")
            background = ACCENT_SOFT if chosen else "transparent"
            button.configure(fg_color=background, text_color=ON_SOFT if chosen else TEXT)
            self.tab_counts[name].configure(text=f" {count} ", corner_radius=8,
                                            bg_color=background if chosen else SIDEBAR,
                                            fg_color=RED_SOFT if alert else background,
                                            text_color=RED if alert else ON_SOFT if chosen else MUTED)
        self.settings_button.configure(fg_color=ACCENT_SOFT if self.page is self.settings_page else "transparent")

    def set_appearance(self, choice):
        self.settings.appearance = APPEARANCES[choice]
        self.settings.save()
        ctk.set_appearance_mode(self.settings.appearance)

    def _theme_changed(self, _mode=None):
        if self.closed:
            return
        self._commit_editor()
        self.table_font = theme.style_table(self.table)
        self.badges = {name: theme.platform_badge(self.table, name) for name in theme.PLATFORM}
        for tag, color in (("problem", RED), ("warning", AMBER)):
            self.table.tag_configure(tag, foreground=pick(color))
        self.table.tag_configure("saving", background=pick(ACCENT_SOFT))
        for iid in self.table.get_children():
            self.table.item(iid, image=self._badge(self.jobs[int(iid)]))

    def _badge(self, job):
        return self.badges.get(job.order.platform, "")

    def _scroll(self, *args):
        self._commit_editor()
        self.table.yview(*args)

    # --- files ---
    def choose_files(self):
        self.add_files(filedialog.askopenfilenames(parent=self.root, filetypes=[("PDF", "*.pdf")]))

    def on_drop(self, event):
        # Asking a question inside the drop event would freeze the window that the file came from.
        self.root.after_idle(self.add_files, self.root.tk.splitlist(event.data))

    def _offer_clearing(self):
        """A new round starts: asks whether to hide the finished orders. They stay in the queue file,
        so the same PDF is still recognised."""
        self.refresh()
        finished = sum(j.status in FINISHED for j in self.jobs.values())
        if not finished or self.busy or self.reading:
            return
        if messagebox.askyesno(APP_NAME, f"ล้างรายการเก่าที่จบแล้ว {finished} รายการออกจากหน้าจอไหม (แนะนำ)\n\n"
                               "รายการที่ยังไม่จบและข้อมูลใน ITECStock ไม่ถูกลบ", default="yes", parent=self.root):
            self.settings.cleared_at = time.time()
            self.settings.save()
            self.refresh()

    def add_files(self, paths: list[str]) -> None:
        if any(path.lower().endswith(".pdf") for path in paths):
            self._offer_clearing()
        for path in paths:
            if path.lower().endswith(".pdf"):
                self.reading += 1
                self.to_read.put(path)
            else:
                self.say(f"ไม่รับ {os.path.basename(path)}: ใช้ได้เฉพาะไฟล์ PDF")
        self._update_drop()

    def _read_files(self):
        while True:
            path = self.to_read.get()
            if path is None:
                return
            name = os.path.basename(path)
            try:
                orders, skipped = self.reader(
                    path, name, lambda done, total: self.events.put(("progress", f"กำลังอ่าน {name} {done}/{total}")))
                added = self.queue.add(orders)
                self.queue.add_skipped(skipped)
                parts = [f"{name}: เพิ่ม {added} ออเดอร์"]
                if len(orders) > added:
                    parts.append(f"เคยเพิ่มแล้ว {len(orders) - added}")
                if skipped:
                    parts.append(f"ข้าม {len(skipped)} หน้า")
                text = ", ".join(parts)
            except PdfUnreadable as e:
                text = str(e)
            except Exception as e:
                text = f"อ่าน {name} ไม่สำเร็จ: {e}"
            self.events.put(("read", text))

    def _update_drop(self, text=None):
        self.drop.configure(text=text or ("กำลังอ่าน..." if self.reading else DROP_TEXT))

    # --- running ---
    def _main_pressed(self):
        self.stop() if self.busy else self.start()

    def save_options(self):
        for key in OPTIONS:
            setattr(self.settings, key, getattr(self, key).get())
        self.settings.save()
        self.refresh()

    @property
    def run_done(self):
        return self.run_results.total()

    def _ready_count(self):
        return sum(j.status in (Status.READY, Status.SAVING) and not (self.skip_comset.get() and j.order.is_comset)
                   for j in self.jobs.values())

    def start(self):
        self._commit_editor()
        self.refresh()
        if self.busy:
            return
        if not self._ready_count():
            self.say("ไม่มีออเดอร์ที่พร้อมคีย์")
            return
        self.busy, self.run_results, self.run_started = True, Counter(), time.monotonic()
        self.runner.start(self.skip_comset.get(), self.skip_duplicate.get())
        self.show_tab("รอคีย์")

    def stop(self):
        self.runner.stop_after_current()
        self.say("จะหยุดหลังจบออเดอร์นี้")
        self._update_buttons()

    def _run_ended(self, reason):
        self.busy = False
        self.say(f"หยุดแล้ว: {reason}" if reason else "จบคิวแล้ว")
        if self.run_results:
            self.say("ผลรอบนี้: " + ", ".join(f"{status} {n}" for status, n in self.run_results.items()))
        if self.run_done:
            try:
                self.say(f"บันทึกสรุปที่ {self.runner.write_summary(self.log_folder)}")
            except OSError as e:
                self.say(f"เขียนไฟล์สรุปไม่ได้: {e}")
        self._flash()
        if self.closing:
            self.destroy()

    def _flash(self):
        """Blinks the taskbar button. Unlike a message box, it does not take over the keyboard."""
        ctypes.windll.user32.FlashWindow(ctypes.c_void_p(int(self.root.wm_frame(), 16)), True)

    # --- opening ITECStock ---
    def save_itec_login(self):
        user, password = self.itec_user.get().strip(), self.itec_password.get()
        if user and not password:
            self.login_note.configure(text="กรุณาใส่รหัสผ่าน", text_color=RED)
            return
        self.settings.set_itec_login(user, password)
        self.auto_open.set(bool(user))
        self.save_options()
        self.itec_password.delete(0, "end")
        self.login_note.configure(text="บันทึกแล้ว" if user else "ลบบัญชีแล้ว", text_color=MUTED)

    def open_itec(self):
        if self.opening or self.busy or not self.opener:
            return
        if not self.settings.has_itec_login:
            self._show_page(self.settings_page)
            self.login_note.configure(text="ใส่ชื่อผู้ใช้และรหัสผ่านของ ITECStock ก่อน", text_color=RED)
            return
        self.opening = True
        self.open_button.configure(text="กำลังเปิด ITECStock...")
        threading.Thread(target=self._open_itec, daemon=True).start()

    def _open_itec(self):
        try:
            if self.driver.customer_open():
                self.driver.check_ready()
                result = "ITECStock พร้อมอยู่แล้ว"
            else:
                self.opener.open(self.settings.itec_user, self.settings.itec_password())
                result = "เปิด ITECStock แล้ว พร้อมคีย์"
        except (OpenFailed, ItecNotReady, ItecNotResponding) as e:
            result = f"เปิด ITECStock ไม่สำเร็จ: {e}"
        except OSError as e:
            result = f"เปิด ITECStock ไม่สำเร็จ: {e.strerror or e}"
        except Exception as e:
            result = f"เปิด ITECStock ไม่สำเร็จ: {type(e).__name__}"
        self.events.put(("opened", result))

    def _watch_itec(self):
        while not self.closed:
            if not self.busy:
                try:
                    self.driver.check_ready()
                    state = ("● ITEC พร้อม", GREEN)
                except (ItecNotReady, ItecNotResponding) as e:
                    state = (f"● {e}", RED)
                except Exception as e:
                    state = (f"● ตรวจ ITEC ไม่ได้ ({e})", RED)
                if not self.busy:
                    self.events.put(("itec", state))
            time.sleep(ITEC_CHECK_SECONDS)

    # --- events from other threads ---
    def _poll(self):
        changed = False
        while not self.closed:
            try:
                name, data = self.events.get_nowait()
            except queues.Empty:
                break
            if name == "progress":
                self._update_drop(data)
            elif name == "itec":
                self.itec_label.configure(text=data[0], text_color=data[1])
            else:
                changed = True
                self._handle(name, data)
        if self.closed:
            return
        if changed:
            self.refresh()
        self._timer = self.root.after(POLL_MS, self._poll)

    def _handle(self, name, data):
        if name == "job":
            self.run_results[data["status"]] += 1
        elif name == "read":
            self.reading -= 1
            self.say(data)
            self._update_drop()
            if not self.reading:
                self.refresh()
                if not self.busy:
                    self.show_tab("ต้องแก้" if self._count("ต้องแก้") else "รอคีย์")
                    if self.auto_start.get() and self._ready_count():
                        self.start()
        elif name == "opened":
            self.opening = False
            self.open_button.configure(text="เปิด ITECStock")
            self.say(data)
        elif name in ("stopped", "finished"):
            self._run_ended(data.get("reason", ""))

    # --- table ---
    def _count(self, tab):
        return sum(j.status in TABS[tab] for j in self.jobs.values())

    def show_tab(self, name):
        self._commit_editor()
        self.tab = name
        self._show_page(self.orders_page)
        self.refresh()

    def refresh(self):
        self.jobs = {j.id: j for j in self.queue.recent(
            max(time.time() - SHOW_FINISHED_SECONDS, self.settings.cleared_at))}
        rows = {str(j.id): j for j in self.jobs.values() if j.status in TABS[self.tab]}
        if self.editor and str(self.editor[1]) not in rows:
            self._close_editor()
        gone = [i for i in self.table.get_children() if i not in rows]
        if gone:
            self.table.delete(*gone)
        for index, (iid, job) in enumerate(rows.items()):
            values, tag = self._row(job)
            if not self.table.exists(iid):
                self.table.insert("", index, iid, image=self._badge(job), values=values, tags=tag)
            elif (self.table.item(iid, "values"), self.table.item(iid, "tags")) != (values, tag):
                self.table.item(iid, values=values, tags=tag)
        self.hint.configure(text=HINTS[self.tab])
        self._update_sidebar()
        self._update_buttons()

    def _row(self, job):
        o, notes = job.order, [job.reason] if job.reason else []
        editable = job.status in EDITABLE
        if o.is_comset:
            notes.append("คอมประกอบ")
        if job.status in (Status.SAVING, Status.DUPLICATE, Status.USER_HANDLED):
            notes.insert(0, str(job.status))
        name, province = o.name, o.province
        if job.status is Status.NEEDS_FIX:
            name = "[ใส่ชื่อ]" if name.strip() in ("", "ไม่พบชื่อ") else name
            province = province if o.zone_id in PROVINCES else "[เลือกจังหวัด]"
        tag = ("saving" if job.status is Status.SAVING else "problem" if job.status in (Status.NEEDS_FIX, Status.CHECK)
               else "warning" if editable and notes else "")
        return (o.code, name, province, " | ".join(notes), str(o.page), o.file_name), (tag,) if tag else ""

    def _selected(self):
        return [int(i) for i in self.table.selection()]

    def _update_buttons(self):
        chosen = [self.jobs[i].status for i in self._selected() if i in self.jobs]
        for new, button in self.action_buttons.items():
            button.configure(state="normal" if any(s in CHANGES[new][0] for s in chosen) else "disabled")
        self.confirm_button.configure(state="normal" if self._to_confirm() else "disabled")
        self.raw_button.configure(state="normal" if len(chosen) == 1 else "disabled")
        for key in ("skip_comset", "skip_duplicate"):  # these are read when a run starts
            self.option_boxes[key].configure(state="disabled" if self.busy else "normal")
        ready, total, left = self._ready_count(), 0, ""
        if self.busy:
            total = self.run_done + ready
            text = f"กำลังคีย์ {self.run_done} จาก {total}"
            if self.run_done:
                seconds = (time.monotonic() - self.run_started) / self.run_done * ready
                left = f"เหลือราว {seconds / 60:.0f} นาที" if seconds >= 60 else "เหลือไม่ถึง 1 นาที"
            stopping = self.runner.stopping
            button = {"text": "กำลังหยุด..." if stopping else "หยุดหลังออเดอร์นี้",
                      "state": "disabled" if stopping else "normal", "image": self._icon("stop")}
        else:
            text = f"พร้อมคีย์ {ready} ออเดอร์" if ready else "ยังไม่มีออเดอร์ที่พร้อมคีย์"
            button = {"text": "เริ่มคีย์", "state": "normal", "image": self._icon("start")}
        self.progress_label.configure(text=text)
        self.time_label.configure(text=left)
        done = self.run_done / total if total else 0
        self.progress.configure(progress_color=ACCENT if done else LINE)  # an empty bar still draws a dot
        self.progress.set(done)
        self.main_button.configure(**button)

    def _icon(self, name):
        if name not in self._main_icons:
            self._main_icons[name] = icon(name, 16, ("#FFFFFF", "#FFFFFF"))
        return self._main_icons[name]

    def _to_confirm(self):
        return [i for i in self._selected() if i in self.jobs and self.jobs[i].status in EDITABLE
                and needs_confirmation(self.jobs[i].order)]

    def confirm_selected(self):
        self._commit_editor()
        for job_id in self._to_confirm():
            self.queue.confirm_province(job_id)
        self.refresh()

    def change_selected(self, status):
        self._commit_editor()
        self.change(self._selected(), status)

    def change(self, job_ids, status):
        allowed, reason = CHANGES[status]
        for job_id in job_ids:
            self.queue.move(job_id, allowed, status, reason)
        self.refresh()

    # --- editing ---
    def _clicked(self, event):
        row, column = self.table.identify_row(event.y), self.table.identify_column(event.x)
        if not row or self.table.identify_region(event.x, event.y) != "cell":
            return
        if column == "#0":
            return
        field = list(COLUMNS)[int(column[1:]) - 1]
        if field in ("name", "province") and len(self.table.selection()) == 1:
            self.open_editor(int(row), field)

    def open_editor(self, job_id, field):
        self._commit_editor()
        job, box = self.jobs.get(job_id), self.table.bbox(str(job_id), field)
        if not job or job.status not in EDITABLE or not box:
            return
        if field == "name":
            widget = ttk.Entry(self.table, font=self.table_font, style="Orders.TEntry")
            widget.insert(0, "" if job.order.name == "ไม่พบชื่อ" else job.order.name)
        else:
            widget = ttk.Combobox(self.table, font=self.table_font, values=ZONE_ITEMS, style="Orders.TCombobox")
            if job.order.zone_id in PROVINCES:
                widget.set(f"{job.order.province} ({job.order.zone_id})")
            widget.bind("<KeyRelease>", lambda _: widget.configure(
                values=[z for z in ZONE_ITEMS if widget.get().strip() in z] or ZONE_ITEMS))
            widget.bind("<<ComboboxSelected>>", lambda _: self._commit_editor())
        x, y, width, height = box
        widget.place(x=x, y=y, width=max(width, int(210 * theme.scale(self.root))), height=height)
        widget.focus_set()
        widget.select_range(0, "end")
        self.editor = (widget, job_id, field, widget.get())
        widget.bind("<Return>", lambda _: self._commit_editor())
        widget.bind("<Escape>", lambda _: self._close_editor())
        widget.bind("<FocusOut>", lambda _: self.root.after_idle(self._focus_left, widget))

    def _focus_left(self, widget):
        # The open province list also takes focus; that is not leaving the editor.
        if not self.closed and self.editor and self.editor[0] is widget \
                and not str(self.root.tk.call("focus")).startswith(str(widget)):
            self._commit_editor()

    def _commit_editor(self):
        if self.editor:
            widget, job_id, field, before = self.editor
            value = widget.get()
            self._close_editor()
            if value != before:
                self.commit_edit(job_id, field, value)

    def _close_editor(self):
        if self.editor:
            widget, self.editor = self.editor[0], None
            widget.destroy()

    def commit_edit(self, job_id: int, field: str, value: str) -> bool:
        if field == "province":
            zone = ZONES.get(value.split(" (")[0].strip())
            if not zone:
                self.say(f"ไม่มีจังหวัด '{value}' โปรดเลือกจากรายการ")
                return False
            change = {"zone_id": zone}
        else:
            change = {"name": value}
        try:
            self.queue.update(job_id, **change)
        except ValueError as e:
            self.say(str(e))
            return False
        finally:
            self.refresh()
        return True

    def _text_window(self, title, text):
        window = ctk.CTkToplevel(self.root, fg_color=PAGE)
        window.title(title)
        theme.center(window, 760, 560)
        box = ctk.CTkTextbox(window, font=font(14), wrap="word", fg_color=CARD, text_color=TEXT, corner_radius=12)
        box.insert("1.0", text)
        box.configure(state="disabled")
        box.pack(fill="both", expand=True, padx=16, pady=16)
        window.transient(self.root)  # keeps it in front of the main window

    def show_raw(self):
        o = self.jobs[self._selected()[0]].order
        self._text_window(f"ข้อความดิบ {o.file_name} หน้า {o.page}",
                          f"รหัสไปรษณีย์ที่จับได้: {o.matched_zip}\n\n{o.raw_text or 'ไม่มีข้อความ'}")

    def show_messages(self):
        self._text_window("ข้อความทั้งหมด", "\n".join(self.messages) or "ยังไม่มีข้อความ")

    # --- messages and closing ---
    def say(self, text):
        self.messages.append(f"{time.strftime('%H:%M:%S')}  {text}")
        self.message_label.configure(text=self.messages[-1])

    def on_close(self):
        self._commit_editor()
        if not self.busy:
            self.destroy()
        elif messagebox.askyesno(APP_NAME, "กำลังคีย์อยู่ ต้องการหยุดหลังออเดอร์นี้แล้วปิดโปรแกรมไหม", parent=self.root):
            if self.busy:
                self.closing = True
                self.stop()
            else:  # the run ended while the question was open
                self.destroy()

    def destroy(self):
        if not self.closed:
            self.closed = True
            self.to_read.put(None)
            self.root.after_cancel(self._timer)
            ctk.AppearanceModeTracker.remove(self._theme_changed)
            self.root.destroy()
