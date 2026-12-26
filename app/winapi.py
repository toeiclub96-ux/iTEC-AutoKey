"""Thin wrapper over user32. Talks to windows by message only: no mouse, keyboard or clipboard."""
import ctypes
from ctypes import wintypes as w

WM_SETTEXT, WM_GETTEXT, WM_GETTEXTLENGTH = 0x0C, 0x0D, 0x0E
WM_KEYDOWN, WM_KEYUP, WM_COMMAND = 0x100, 0x101, 0x111
BM_CLICK, EM_GETLIMITTEXT = 0xF5, 0xD5
CB_GETCOUNT, CB_GETLBTEXT, CB_GETLBTEXTLEN, CB_SETCURSEL = 0x146, 0x148, 0x149, 0x14E
CB_ERR = 0xFFFFFFFF
CBN_SELCHANGE, CBN_SELENDOK = 1, 9
SMTO_ABORTIFHUNG = 2
SEND_TIMEOUT_MS = 2000
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


class ItecNotResponding(Exception):
    """The target window did not answer a message in time, or is gone."""


_u = ctypes.WinDLL("user32", use_last_error=True)
_k = ctypes.WinDLL("kernel32", use_last_error=True)
_ENUM = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
_u.SendMessageTimeoutW.argtypes = [w.HWND, w.UINT, w.WPARAM, ctypes.c_void_p, w.UINT, w.UINT,
                                   ctypes.POINTER(ctypes.c_size_t)]
_u.SendMessageTimeoutW.restype = ctypes.c_size_t
_u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
_u.EnumWindows.argtypes = [_ENUM, w.LPARAM]
_u.EnumChildWindows.argtypes = [w.HWND, _ENUM, w.LPARAM]
_u.GetParent.argtypes, _u.GetParent.restype = [w.HWND], w.HWND
_u.GetForegroundWindow.restype = w.HWND
for _name in ("GetDlgCtrlID", "IsWindow", "IsWindowVisible", "IsWindowEnabled", "SetForegroundWindow"):
    getattr(_u, _name).argtypes = [w.HWND]
_u.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
_u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
_u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
_k.OpenProcess.argtypes, _k.OpenProcess.restype = [w.DWORD, w.BOOL, w.DWORD], w.HANDLE
_k.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
_k.CloseHandle.argtypes = [w.HANDLE]


def _send(hwnd, msg, wparam=0, lparam=None):
    result = ctypes.c_size_t()
    ok = _u.SendMessageTimeoutW(hwnd, msg, wparam, lparam, SMTO_ABORTIFHUNG, SEND_TIMEOUT_MS,
                                ctypes.byref(result))
    if not ok:
        raise ItecNotResponding(f"window {hwnd} did not answer message {msg:#x}")
    return result.value


def _post(hwnd, msg, wparam=0, lparam=0):
    if not _u.PostMessageW(hwnd, msg, wparam, lparam):
        raise ItecNotResponding(f"cannot post message {msg:#x} to window {hwnd}")


def _exe_name(hwnd):
    pid = w.DWORD()
    _u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    process = _k.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not process:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
        if not _k.QueryFullProcessImageNameW(process, 0, buf, ctypes.byref(size)):
            return ""
        return buf.value.rsplit("\\", 1)[-1]
    finally:
        _k.CloseHandle(process)


class WinApi:
    def top_windows(self, exe: str = "ITECStock2007.exe") -> list[int]:
        found = []
        _u.EnumWindows(_ENUM(lambda h, _: found.append(h) or True), 0)
        return [h for h in found if _exe_name(h).lower() == exe.lower()]

    def pid(self, hwnd: int) -> int:
        pid = w.DWORD()
        _u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def children(self, hwnd: int) -> list[int]:
        found = []
        _u.EnumChildWindows(hwnd, _ENUM(lambda h, _: found.append(h) or True), 0)
        return found

    def text(self, hwnd: int) -> str:
        size = _send(hwnd, WM_GETTEXTLENGTH) + 1
        buf = ctypes.create_unicode_buffer(size)
        _send(hwnd, WM_GETTEXT, size, buf)
        return buf.value

    def set_text(self, hwnd: int, value: str) -> None:
        _send(hwnd, WM_SETTEXT, 0, ctypes.create_unicode_buffer(value))

    def class_name(self, hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(256)
        _u.GetClassNameW(hwnd, buf, 256)
        return buf.value

    def rect(self, hwnd: int) -> tuple[int, int, int, int]:
        r = w.RECT()
        _u.GetWindowRect(hwnd, ctypes.byref(r))
        return r.left, r.top, r.right, r.bottom

    def is_window(self, hwnd: int) -> bool:
        return bool(_u.IsWindow(hwnd))

    def is_visible(self, hwnd: int) -> bool:
        return bool(_u.IsWindowVisible(hwnd))

    def is_enabled(self, hwnd: int) -> bool:
        return bool(_u.IsWindowEnabled(hwnd))

    def text_limit(self, hwnd: int) -> int:
        return _send(hwnd, EM_GETLIMITTEXT)

    def combo_items(self, hwnd: int) -> list[str]:
        items = []
        for i in range(_send(hwnd, CB_GETCOUNT)):
            buf = ctypes.create_unicode_buffer(_send(hwnd, CB_GETLBTEXTLEN, i) + 1)
            _send(hwnd, CB_GETLBTEXT, i, buf)
            items.append(buf.value)
        return items

    def combo_pick(self, hwnd: int, index: int) -> None:
        if _send(hwnd, CB_SETCURSEL, index) & CB_ERR == CB_ERR:
            raise ValueError(f"list has no item {index}")
        parent, control_id = _u.GetParent(hwnd), _u.GetDlgCtrlID(hwnd) & 0xFFFF
        for code in (CBN_SELENDOK, CBN_SELCHANGE):  # ITEC fills the ID box only when notified
            _send(parent, WM_COMMAND, (code << 16) | control_id, hwnd)

    def click(self, hwnd: int) -> None:
        _post(hwnd, BM_CLICK)

    def post_key(self, hwnd: int, vk: int) -> None:
        scan = _u.MapVirtualKeyW(vk, 0) << 16
        _post(hwnd, WM_KEYDOWN, vk, scan | 1)
        _post(hwnd, WM_KEYUP, vk, scan | 0xC0000001 - (1 << 32))

    def foreground(self) -> int:
        return _u.GetForegroundWindow() or 0

    def set_foreground(self, hwnd: int) -> bool:
        return bool(_u.SetForegroundWindow(hwnd))
