"""The only file users need: gets the newest version from GitHub, then starts it."""
import ctypes
import os
import subprocess
import sys
import threading
from pathlib import Path

from updater import Source, Updater, UpdateError

NAME = "iTEC AutoKey"
REPOSITORY = "toeiclub96-ux/iTEC-AutoKey"
NO_WINDOW = 0x08000000


def can_start(command: list[str]) -> bool:
    try:
        return subprocess.run([*command, "--start-check"], timeout=90, creationflags=NO_WINDOW,
                              env=clean_environment()).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def clean_environment() -> dict:
    """The packaged launcher must not hand its own library settings to the program it starts."""
    return {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "TCL_", "TK_"))} | {
        "PYINSTALLER_RESET_ENVIRONMENT": "1"}


def message(text: str, flags: int = 0x30) -> None:
    ctypes.windll.user32.MessageBoxW(None, text, NAME, flags)


class Progress:
    """A small window that appears only when there is something to download."""

    def __init__(self, updater: Updater):
        self.updater, self.error, self.state, self.done = updater, None, None, False
        self.thread = threading.Thread(target=self._work, daemon=True)

    def _work(self):
        try:
            self.updater.update(lambda done, total: setattr(self, "state", (done, total)))
        except UpdateError as e:
            self.error = str(e) or type(e).__name__
        except Exception as e:  # the installed version must still open
            self.error = repr(e)
        self.done = True

    def run(self) -> str | None:
        self.thread.start()
        while not self.done and self.state is None:
            self.thread.join(0.02)
        if not self.done:
            self._window()
        return self.error

    def _window(self):
        import tkinter as tk
        from tkinter import ttk
        root = tk.Tk()
        root.title(NAME)
        root.resizable(False, False)
        root.configure(bg="#FFFFFF", padx=28, pady=22)
        root.protocol("WM_DELETE_WINDOW", lambda: None)  # closing halfway would only delay the update
        tk.Label(root, text="กำลังอัปเดตโปรแกรม", bg="#FFFFFF", fg="#1B1F27", font=("Leelawadee UI", 15)).pack(anchor="w")
        text = tk.Label(root, bg="#FFFFFF", fg="#5B6472", font=("Leelawadee UI", 10))
        text.pack(anchor="w", pady=(4, 10))
        bar = ttk.Progressbar(root, length=360, maximum=1000)
        bar.pack()
        root.update_idletasks()
        x, y = (root.winfo_screenwidth() - 416) // 2, (root.winfo_screenheight() - 160) // 2
        root.geometry(f"+{x}+{y}")

        def refresh():
            if self.done:
                return root.destroy()
            done, total = self.state
            bar["value"] = done * 1000 // total
            text["text"] = ("กำลังตรวจสอบและติดตั้ง" if done >= total
                            else f"ดาวน์โหลด {done / 1e6:.0f} จาก {total / 1e6:.0f} MB")
            root.after(80, refresh)
        refresh()
        root.mainloop()


def main() -> None:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    lock = kernel.CreateMutexW(None, False, "iTEC AutoKey launcher")
    if ctypes.get_last_error() == 183:  # another launcher is already updating
        return
    test_address = sys.argv[2] if len(sys.argv) == 3 and sys.argv[1] == "--test-address" else None
    updater = Updater(Source(REPOSITORY, test_address), Path(os.environ["LOCALAPPDATA"]) / NAME, can_start)
    error = Progress(updater).run()
    command = updater.command()
    if command is None:
        message(f"ติดตั้งโปรแกรมไม่ได้ โปรดตรวจอินเทอร์เน็ตแล้วเปิดใหม่\n\n{error}")
        return
    here = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    command += ["--home", str(here)]
    if error:
        command += ["--update-error", error]
    subprocess.Popen(command, env=clean_environment(), cwd=str(here))
    del lock


if __name__ == "__main__":
    main()
