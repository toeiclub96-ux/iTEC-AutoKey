import unittest

import context  # noqa: F401  (must come first)
from fake_itec import FakeItec
from itec_driver import ItecDriver, ItecNotReady, Outcome
from models import Order
from winapi import ItecNotResponding


def order(**kw):
    return Order(**{"code": "261226ABCDEFGH", "type_id": "3", "zone_id": "78", "province": "กรุงเทพมหานคร",
                    "platform": "Shopee", "name": "สมชาย ทดสอบ"} | kw)


def driver(api):
    return ItecDriver(api, timeout=0.3, save_timeout=0.3)


class Enter(unittest.TestCase):
    def test_saves_and_ids_match(self):
        api = FakeItec()
        self.assertEqual(driver(api).enter(order()).outcome, Outcome.SAVED)
        self.assertEqual(api.ok_clicks, 1)
        self.assertEqual(api.saved, [{"code": "261226ABCDEFGH", "type": "3", "zone": "78",
                                      "name": "สมชาย ทดสอบ", "surname": ".", "sell": "12"}])

    def test_every_platform(self):
        for type_id in ("2", "3", "9"):
            api = FakeItec()
            driver(api).enter(order(type_id=type_id))
            self.assertEqual(api.saved[0]["type"], type_id)

    def test_other_itec_copies_are_ignored(self):
        for title in ("แสดงรายการขายสินค้าแบบบิล (Sell Bill View)", "Confirm Save Data (ยืนยันการบันทึกข้อมูล)",
                      "Add Customer (เพิ่ม รายการลูกค้า)"):
            with self.subTest(title):
                api = FakeItec()
                api.other_copy = title
                self.assertEqual(driver(api).enter(order()).outcome, Outcome.SAVED)
                self.assertEqual((len(api.saved), api.popup_clicks), (1, ["&Yes"]))

    def test_two_customer_windows_are_explained(self):
        api = FakeItec()
        api.other_copy = "ลูกค้า (Customer)"
        with self.assertRaisesRegex(ItecNotReady, "มากกว่า 1"):
            driver(api).enter(order())
        self.assertEqual(api.writes, 0)

    def test_before_save_called_before_ok(self):
        api, seen = FakeItec(), []
        driver(api).enter(order(), before_save=lambda: seen.append(api.ok_clicks))
        self.assertEqual(seen, [0])

    def test_before_save_can_abort(self):
        api = FakeItec()

        def abort():
            raise RuntimeError("changed")
        with self.assertRaises(RuntimeError):
            driver(api).enter(order(), before_save=abort)
        self.assertEqual((api.ok_clicks, api.form_open), (0, False))

    def test_user_overwrites_name(self):
        api = FakeItec(overwrite_field="name")
        self.assertEqual(driver(api).enter(order()).outcome, Outcome.MISMATCH)
        self.assertEqual((api.ok_clicks, api.form_open, api.opened), (0, False, 2))

    def test_overwrite_after_first_check(self):
        api = FakeItec()
        result = driver(api).enter(order(), before_save=lambda: api.values.update(name="คนพิมพ์ทับ"))
        self.assertEqual((result.outcome, api.ok_clicks), (Outcome.MISMATCH, 0))

    def test_name_over_limit(self):
        api = FakeItec(text_limits={"name": 5})
        result = driver(api).enter(order())
        self.assertEqual(result.outcome, Outcome.MISMATCH)
        self.assertIn("ยาวเกิน", result.detail)
        self.assertEqual((api.ok_clicks, api.form_open), (0, False))

    def test_unknown_province(self):
        api = FakeItec()
        self.assertEqual(driver(api).enter(order(province="ไม่มีจริง")).outcome, Outcome.MISMATCH)
        self.assertEqual((api.ok_clicks, api.form_open), (0, False))

    def test_province_and_zone_disagree(self):
        api = FakeItec()
        self.assertEqual(driver(api).enter(order(zone_id="54")).outcome, Outcome.MISMATCH)
        self.assertEqual(api.ok_clicks, 0)

    def test_duplicate(self):
        api = FakeItec(duplicate=True)
        self.assertEqual(driver(api).enter(order()).outcome, Outcome.DUPLICATE)
        self.assertEqual((api.form_open, api.popup), (False, None))

    def test_customer_name_does_not_look_like_an_error(self):
        api = FakeItec()
        self.assertEqual(driver(api).enter(order(name="ขาด ซ้ำ database")).outcome, Outcome.SAVED)

    def test_unknown_popup_untouched(self):
        api = FakeItec(unknown_popup=True)
        result = driver(api).enter(order())
        self.assertEqual(result.outcome, Outcome.UNKNOWN_POPUP)
        self.assertIn("แปลก", result.detail)
        self.assertEqual(api.popup_clicks, [])
        self.assertTrue(api.popup)

    def test_error_after_confirming(self):
        api = FakeItec(error_after_yes=True)
        result = driver(api).enter(order())
        self.assertEqual(result.outcome, Outcome.UNKNOWN_POPUP)
        self.assertIn("บันทึกไม่สำเร็จ", result.detail)
        self.assertEqual(api.popup_clicks, ["&Yes"])

    def test_closed_without_confirmation_is_not_saved(self):
        self.assertEqual(driver(FakeItec(close_without_confirm=True)).enter(order()).outcome, Outcome.UNKNOWN_POPUP)

    def test_ok_does_nothing(self):
        self.assertEqual(driver(FakeItec(dead_ok=True)).enter(order()).outcome, Outcome.UNKNOWN_POPUP)


class Problems(unittest.TestCase):
    def test_leftover_form(self):
        api = FakeItec()
        api.user_opens_form()
        with self.assertRaises(ItecNotReady):
            driver(api).check_ready()

    def test_itec_not_running(self):
        api = FakeItec()
        api.running = False
        with self.assertRaises(ItecNotReady):
            driver(api).check_ready()

    def test_missing_label(self):
        api = FakeItec(missing_label="zone")
        with self.assertRaises(ItecNotReady):
            driver(api).enter(order())
        self.assertEqual((api.writes, api.form_open), (0, False))

    def test_hang(self):
        with self.assertRaises(ItecNotResponding):
            driver(FakeItec(hang=True)).enter(order())

    def test_itec_dies_while_saving(self):
        with self.assertRaises(ItecNotResponding):
            driver(FakeItec(die_on_ok=True)).enter(order())


if __name__ == "__main__":
    unittest.main()
