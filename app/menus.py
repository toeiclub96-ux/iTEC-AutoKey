"""Finds and chooses menu items through Windows accessibility (MSAA), without mouse or keyboard.

ITECStock draws its menus itself, so the items have no window handle of their own.
"""
import ctypes
from ctypes import wintypes as w

OBJID_CLIENT = 0xFFFFFFFC
VT_I4, VT_DISPATCH = 3, 9
UNAVAILABLE = 1
# Positions in the IAccessible function table
RELEASE, CHILD_COUNT, GET_NAME, GET_STATE, DO_DEFAULT = 2, 8, 10, 14, 25
QUERY = 0


class GUID(ctypes.Structure):
    _fields_ = [("a", w.DWORD), ("b", w.WORD), ("c", w.WORD), ("d", ctypes.c_ubyte * 8)]


class VARIANT(ctypes.Structure):
    _fields_ = [("vt", w.WORD), ("r", w.WORD * 3), ("value", ctypes.c_longlong), ("extra", ctypes.c_void_p)]


IID = GUID(0x618736E0, 0x3C3D, 0x11CF, (ctypes.c_ubyte * 8)(0x81, 0x0C, 0, 0xAA, 0, 0x38, 0x9B, 0x71))
SELF = VARIANT(vt=VT_I4, value=0)
_acc = ctypes.WinDLL("oleacc")
_acc.AccessibleObjectFromWindow.argtypes = [w.HWND, w.DWORD, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
_acc.AccessibleChildren.argtypes = [ctypes.c_void_p, ctypes.c_long, ctypes.c_long, ctypes.POINTER(VARIANT),
                                    ctypes.POINTER(ctypes.c_long)]
_ole = ctypes.WinDLL("ole32")
_auto = ctypes.WinDLL("oleaut32")
_auto.SysFreeString.argtypes = [ctypes.c_void_p]


def _call(pointer, position, *arguments):
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    types = [type(a) if isinstance(a, VARIANT) else ctypes.c_void_p for a in arguments]
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[position])(pointer, *arguments)


class Item:
    def __init__(self, pointer):
        self._pointer = pointer

    def __del__(self):
        if self._pointer:
            _call(self._pointer, RELEASE)

    @property
    def name(self) -> str:
        text = ctypes.c_void_p()
        if _call(self._pointer, GET_NAME, SELF, ctypes.addressof(text)) != 0 or not text.value:
            return ""
        try:
            return ctypes.wstring_at(text.value).replace("&", "").strip()
        finally:
            _auto.SysFreeString(text)

    @property
    def available(self) -> bool:
        state = VARIANT()
        return _call(self._pointer, GET_STATE, SELF, ctypes.addressof(state)) == 0 and not state.value & UNAVAILABLE

    def children(self) -> list["Item"]:
        count = ctypes.c_long()
        if _call(self._pointer, CHILD_COUNT, ctypes.addressof(count)) != 0 or count.value <= 0:
            return []
        found, got = (VARIANT * count.value)(), ctypes.c_long()
        _acc.AccessibleChildren(self._pointer, 0, count.value, found, ctypes.byref(got))
        items = []
        for v in found[:got.value]:
            if v.vt != VT_DISPATCH or not v.value:
                continue
            pointer = ctypes.c_void_p()
            if _call(v.value, QUERY, ctypes.addressof(IID), ctypes.addressof(pointer)) == 0:
                items.append(Item(pointer.value))
            _call(v.value, RELEASE)
        return items

    def choose(self) -> bool:
        return _call(self._pointer, DO_DEFAULT, SELF) == 0


def item_of(hwnd: int) -> Item | None:
    _ole.CoInitialize(None)  # needed once per thread; repeating it is harmless
    pointer = ctypes.c_void_p()
    if _acc.AccessibleObjectFromWindow(hwnd, OBJID_CLIENT, ctypes.byref(IID), ctypes.byref(pointer)) != 0:
        return None
    return Item(pointer.value)
