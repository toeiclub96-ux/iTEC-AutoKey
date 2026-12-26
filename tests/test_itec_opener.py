import threading
import unittest

import context  # noqa: F401  (must come first)
from itec_opener import ItecOpener, OpenFailed

OTHER, HOME, LOGIN, CUSTOMER, POPUP = 1, 2, 3, 4, 5
USER_LABEL, USER, PASS_LABEL, PASS, BAR, BODY = 30, 31, 32, 33, 20, 50


class FakeItem:
    def __init__(self, name, children=(), action=None, available=True):
        self.name, self._children, self.action, self.available = name, list(children), action, available

    def children(self):
        return self._children

    def choose(self):
        self.action()


class FakeLogin:
    """ITECStock from its start to the Customer screen, plus another copy that the user has open."""

    def __init__(self, password="ok", popup_after_login=False, menu=True, silent=False):
        self.password, self.popup_after_login, self.menu, self.silent = password, popup_after_login, menu, silent
        self.shown, self.typed, self.enters, self.clicks = {OTHER}, {USER: "", PASS: ""}, 0, 0
        self.closed = threading.Event()

    def start(self):
        self.shown |= {HOME, LOGIN}
        return 77

    def item_of(self, hwnd):
        if hwnd != BAR:
            return None
        return FakeItem("", [FakeItem("Sell", [FakeItem("ลูกค้า (Customer)", action=self.choose)] if self.menu else [])])

    def choose(self):
        self.shown = {OTHER, CUSTOMER}
        self.closed.wait(5)  # like the real program, answers only when the screen closes

    def top_windows(self):
        return sorted(self.shown)

    def pid(self, hwnd):
        return 5 if hwnd == OTHER else 77

    def is_visible(self, hwnd):
        return hwnd in self.shown

    is_window = is_visible

    def is_enabled(self, hwnd):
        return not (hwnd == HOME and self.shown & {LOGIN, POPUP})

    def children(self, hwnd):
        return {LOGIN: [USER_LABEL, USER, PASS_LABEL, PASS], HOME: [BAR], POPUP: [BODY]}.get(hwnd, [])

    def class_name(self, hwnd):
        return {USER: "X.EDIT.a", PASS: "X.EDIT.a", USER_LABEL: "X.STATIC.a", PASS_LABEL: "X.STATIC.a",
                POPUP: "#32770", BODY: "Static"}.get(hwnd, "X.Window.a")

    def rect(self, hwnd):
        top = 280 if hwnd in (USER, USER_LABEL) else 314
        return (283, top, 497, top + 20)

    def text(self, hwnd):
        return self.typed.get(hwnd) if hwnd in self.typed else {
            OTHER: "ลูกค้า (Customer)", HOME: "ITECStock 2007 Main Form", LOGIN: "Get Password",
            CUSTOMER: "ลูกค้า (Customer)", USER_LABEL: "&User Name", PASS_LABEL: "&Password",
            POPUP: "Error", BODY: "รหัสไม่ถูกต้อง"}.get(hwnd, "")

    def set_text(self, hwnd, value):
        self.typed[hwnd] = value

    def click(self, hwnd):
        self.clicks += 1

    def post_key(self, hwnd, key):
        self.enters += 1
        if self.silent:
            return
        if self.typed[PASS] != self.password:
            self.shown.add(POPUP)
        else:
            self.shown.discard(LOGIN)
            if self.popup_after_login:
                self.shown.add(POPUP)


class Opening(unittest.TestCase):
    def open(self, itec, password="ok"):
        self.addCleanup(itec.closed.set)
        ItecOpener(itec, itec.start, itec.item_of, timeout=0.4, settle=0.01).open("ผู้ใช้", password)

    def test_logs_in_and_opens_the_customer_screen(self):
        itec = FakeLogin()
        self.open(itec)
        self.assertEqual((itec.typed[USER], itec.enters, itec.clicks), ("ผู้ใช้", 1, 0))
        self.assertIn(CUSTOMER, itec.shown)

    def test_wrong_password_is_tried_once_and_the_message_is_left_open(self):
        itec = FakeLogin()
        with self.assertRaisesRegex(OpenFailed, "รหัสไม่ถูกต้อง") as failed:
            self.open(itec, "secret-value")
        self.assertEqual((itec.enters, itec.clicks), (1, 0))
        self.assertIn(POPUP, itec.shown)
        self.assertNotIn("secret-value", str(failed.exception))

    def test_other_failures(self):
        cases = {"no answer": (FakeLogin(silent=True), "ล็อกอิน"), "message after login": (FakeLogin(popup_after_login=True), "แจ้งว่า"),
                 "no menu": (FakeLogin(menu=False), "เมนู")}
        for name, (itec, text) in cases.items():
            with self.subTest(name), self.assertRaisesRegex(OpenFailed, text):
                self.open(itec)
            self.assertLessEqual(itec.enters, 1)

    def test_changed_login_window_gets_no_data(self):
        itec = FakeLogin()
        itec.rect = lambda hwnd: (0, 0, 1, 1)
        with self.assertRaises(OpenFailed):
            self.open(itec)
        self.assertEqual((itec.typed, itec.enters), ({USER: "", PASS: ""}, 0))


if __name__ == "__main__":
    unittest.main()
