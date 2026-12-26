"""Starts iTEC AutoKey."""
import ctypes
import os
import sys
from ctypes import wintypes
from pathlib import Path

ERROR_ALREADY_EXISTS = 183


def single_instance(name: str = "iTECMod"):
    """Returns a handle to keep, or None when another copy is running.

    The name is the one used before the program was renamed, so an old copy and a new one cannot type together.
    """
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.CreateMutexW(None, False, name)
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel.CloseHandle(handle)
        return None
    return handle


def option(name: str) -> str | None:
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv[:-1] else None


def start_check() -> None:
    """Opens every screen without showing it, so the launcher knows that this version can start."""
    import tempfile

    import shared_password
    from itec_driver import ItecDriver
    from job_queue import JobQueue
    from pdf_reader import find_tesseract
    from settings import Settings
    from theme import Window
    from ui import App
    from winapi import WinApi
    import pdfplumber  # noqa: F401
    import pytesseract  # noqa: F401
    packaged, tesseract = getattr(sys, "_MEIPASS", None), find_tesseract()
    if not os.path.exists(tesseract) or (packaged and not tesseract.startswith(packaged)):
        raise FileNotFoundError("tesseract")  # other computers have only the copy inside the package
    shared_password.load()  # a damaged file would lock everyone out
    with tempfile.TemporaryDirectory() as folder:
        root = Window()
        root.withdraw()
        queue = JobQueue(os.path.join(folder, "queue.db"))
        app = App(root, queue, ItecDriver(WinApi()), Settings.load(os.path.join(folder, "settings.json")), folder)
        root.update_idletasks()
        app.destroy()
        queue.close()


def self_test(pdf: str, report: str) -> None:
    """Checks a packaged copy: reads one PDF and writes counts only, without opening a window or ITECStock."""
    import pdfplumber
    import tkinterdnd2  # noqa: F401  (must be in the package)

    from pdf_reader import _ocr, find_tesseract, read_pdf
    orders, skipped = read_pdf(pdf, os.path.basename(pdf))
    try:
        with pdfplumber.open(pdf) as doc:
            ocr = len(_ocr(doc.pages[0].crop((0, 30, 400, 45)).to_image(resolution=300).original).strip())
    except Exception as e:
        ocr = f"failed: {e!r}"
    with open(report, "w", encoding="utf-8") as f:
        f.write(f"orders={len(orders)} skipped={len(skipped)} zones={[o.zone_id for o in orders]} ocr_chars={ocr}\n"
                f"tesseract={find_tesseract()}\n")


def main() -> None:
    from tkinter import messagebox

    from appdata import APP_NAME, prepare_data_folder
    from theme import Window
    root = Window()
    root.withdraw()
    root.update()  # without this, customtkinter hides the window again when mainloop() starts
    lock = single_instance()
    if not lock:
        messagebox.showinfo(APP_NAME, "โปรแกรมเปิดอยู่แล้ว", parent=root)
        return

    import customtkinter as ctk

    import shared_password
    from itec_driver import ItecDriver
    from itec_opener import ItecOpener
    from job_queue import JobQueue
    from login import Login
    from settings import Settings
    from ui import App
    from winapi import WinApi
    data = prepare_data_folder(os.environ["LOCALAPPDATA"])
    try:
        settings = Settings.load(str(data / "settings.json"))
    except (ValueError, KeyError) as e:
        messagebox.showerror(APP_NAME, f"ไฟล์ตั้งค่าเสีย: {data / 'settings.json'}\n{e}", parent=root)
        return
    ctk.set_appearance_mode(settings.appearance)
    here = Path(__file__).resolve().parent
    home = Path(option("--home") or here.parent)  # the launcher's folder: logs must outlive this version's folder
    icon = here / "logo.ico"
    if icon.exists():
        root.iconbitmap(default=str(icon))
    if not Login(root, settings, shared_password.load()).wait():
        return
    queue = JobQueue(str(data / "queue.db"))
    queue.purge()
    app = App(root, queue, ItecDriver(WinApi()), settings, str(home / "bot_logs"),
              opener=ItecOpener(WinApi()))
    if error := option("--update-error"):
        app.say(f"อัปเดตไม่ได้ ใช้เวอร์ชันเดิมต่อ: {error}")
    root.mainloop()


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--self-test":
        self_test(sys.argv[2], sys.argv[3])
    elif "--start-check" in sys.argv:
        try:
            start_check()
        except Exception:  # an error window would leave the launcher waiting
            sys.exit(1)
    else:
        main()
