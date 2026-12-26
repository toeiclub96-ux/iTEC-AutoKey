"""Colours, fonts and icons shared by every screen. Colour pairs are (light, dark)."""
import os
import tkinter.font
from tkinter import ttk

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFont, ImageTk
from tkinterdnd2 import TkinterDnD

from appdata import APP_NAME

PAGE = ("#F6F7F9", "#16181D")
SIDEBAR = ("#ECEEF2", "#101216")
CARD = ("#FFFFFF", "#1F2229")
LINE = ("#DFE3E8", "#30343D")
TEXT = ("#1B1F27", "#ECEEF2")
MUTED = ("#5B6472", "#9AA3B2")
ACCENT = ("#2563EB", "#3B76F0")
ACCENT_HOVER = ("#1D4FC4", "#2F63D3")
ACCENT_SOFT = ("#E3ECFD", "#1D2C4D")
ON_SOFT = ("#1D4FC4", "#A9C4FB")
GREEN = ("#177245", "#5CC98F")
RED = ("#C0322B", "#FF8A80")
AMBER = ("#8F5A00", "#F0B656")
RED_SOFT = ("#FBE7E5", "#45211F")
PLATFORM = {"Shopee": (("#FDE8E1", "#4A2519"), ("#A8361A", "#FFB199")),
            "TikTok": (("#E4E7EB", "#3A3F49"), ("#1B1F27", "#ECEEF2")),
            "Lazada": (("#E4E5FB", "#282B5C"), ("#2A2F9E", "#BFC3FF"))}
FAMILY = "Leelawadee UI"  # Thai font included with Windows
FONT_FILE = r"C:\Windows\Fonts\LeelawUI.ttf"
ICON_FILE = r"C:\Windows\Fonts\segmdl2.ttf"
ICONS = {"ready": 0xE823, "fix": 0xE70F, "check": 0xE721, "done": 0xE73E, "skip": 0xE72A, "settings": 0xE713,
         "upload": 0xE898, "start": 0xE768, "stop": 0xE769}


class Window(ctk.CTk, TkinterDnD.DnDWrapper):
    """The program's main window, able to receive dropped files."""

    def __init__(self):
        super().__init__(fg_color=PAGE)
        self.TkdndVersion = TkinterDnD._require(self)
        self.title(APP_NAME)


def font(size=14):
    return ctk.CTkFont(FAMILY, size)


def pick(pair):
    return pair[ctk.get_appearance_mode() == "Dark"]


def scale(widget) -> float:
    return ctk.ScalingTracker.get_window_scaling(widget)


def center(window, width, height):
    """Sizes a window in unscaled units, never larger than most of the screen."""
    factor, wide, high = scale(window), window.winfo_screenwidth(), window.winfo_screenheight()
    width, height = min(width * factor, wide * 0.92), min(height * factor, high * 0.86)
    x, y = (wide - width) / 2, max(0, (high - height) / 2 - 30)  # leave room for the taskbar
    window.geometry(f"{int(width / factor)}x{int(height / factor)}+{int(x)}+{int(y)}")


def icon(name, size=18, color=MUTED):
    if not os.path.exists(ICON_FILE):
        return None

    def draw(fill):
        image = Image.new("RGBA", (size * 4, size * 4))
        ImageDraw.Draw(image).text((size * 2, size * 2), chr(ICONS[name]), fill=fill, anchor="mm",
                                   font=ImageFont.truetype(ICON_FILE, size * 4))
        return image
    return ctk.CTkImage(draw(color[0]), draw(color[1]), size=(size, size))


def platform_badge(widget, name):
    """A coloured label for the table, which can only show pictures in its first column."""
    background, text = PLATFORM.get(name, (LINE, TEXT))
    factor = scale(widget)
    big = Image.new("RGBA", (int(72 * factor) * 4, int(24 * factor) * 4))
    draw = ImageDraw.Draw(big)
    draw.rounded_rectangle((0, 0, big.width - 1, big.height - 1), big.height // 3, fill=pick(background))
    draw.text((big.width / 2, big.height / 2), name, fill=pick(text), anchor="mm",
              font=ImageFont.truetype(FONT_FILE, int(13 * factor) * 4))
    return ImageTk.PhotoImage(big.resize((big.width // 4, big.height // 4), Image.LANCZOS), master=widget)


def style_table(widget):
    """The table is a classic widget, so its colours are set by hand and again when the mode changes."""
    style, factor = ttk.Style(widget), scale(widget)
    size = -int(14 * factor)
    style.theme_use("clam")
    flat = {"borderwidth": 0, "relief": "flat"}
    style.configure("Orders.Treeview", background=pick(CARD), fieldbackground=pick(CARD), foreground=pick(TEXT),
                    font=(FAMILY, size), rowheight=int(38 * factor), indent=0, **flat)
    style.layout("Orders.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    style.map("Orders.Treeview", background=[("selected", pick(ACCENT_SOFT))], foreground=[])
    style.configure("Orders.Treeview.Heading", background=pick(CARD), foreground=pick(MUTED),
                    font=(FAMILY, -int(13 * factor)), padding=(4, int(8 * factor)), **flat)
    style.map("Orders.Treeview.Heading", background=[("active", pick(CARD))])
    # Remove the space kept for the open/close arrow, which this flat list never shows.
    style.layout("Orders.Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [
        ("Treeitem.image", {"side": "left", "sticky": ""}), ("Treeitem.text", {"side": "left", "sticky": ""})]})])
    for name in ("Orders.TEntry", "Orders.TCombobox"):
        style.configure(name, fieldbackground=pick(CARD), background=pick(CARD), foreground=pick(TEXT),
                        insertcolor=pick(TEXT), arrowcolor=pick(MUTED), bordercolor=pick(ACCENT),
                        lightcolor=pick(ACCENT), darkcolor=pick(ACCENT))
        style.map(name, fieldbackground=[], foreground=[], bordercolor=[], lightcolor=[], darkcolor=[], background=[])
    root = widget.winfo_toplevel()
    for option, color in (("background", CARD), ("foreground", TEXT), ("selectBackground", ACCENT),
                          ("selectForeground", ("#FFFFFF", "#FFFFFF"))):
        root.option_add(f"*TCombobox*Listbox.{option}", pick(color))
    root.option_add("*TCombobox*Listbox.font", (FAMILY, size))
    return tkinter.font.Font(widget, (FAMILY, size))
