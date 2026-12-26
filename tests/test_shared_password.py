import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import context
import shared_password

import importlib.util

spec = importlib.util.spec_from_file_location("set_password", context.ROOT / "set_password.py")
set_password = importlib.util.module_from_spec(spec)
spec.loader.exec_module(set_password)


class Shared(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "password.json"

    def test_only_a_hash_is_stored(self):
        shared_password.save("Test-Only-Value-1", self.path)
        self.assertNotIn("Test-Only", self.path.read_text(encoding="utf-8"))
        shared = shared_password.load(self.path)
        self.assertTrue(shared.check("Test-Only-Value-1"))
        self.assertFalse(shared.check("Test-Only-Value-2"))
        self.assertFalse(shared.check(""))

    def test_missing_file_means_no_shared_password(self):
        self.assertIsNone(shared_password.load(self.path))

    def test_damaged_or_weakened_file_is_refused(self):
        for data in ({}, {"salt": "", "hash": "", "rounds": 1}, {"salt": "00" * 16, "hash": "00" * 32, "rounds": 1}):
            self.path.write_text(json.dumps(data), encoding="utf-8")
            with self.subTest(data), self.assertRaises((ValueError, KeyError)):
                shared_password.load(self.path)

    def run_script(self, *typed):
        (self.folder / "version.json").write_text('{\n  "version": "1.4.9",\n  "runtime": 1\n}\n', encoding="utf-8")
        with mock.patch.object(set_password, "ROOT", self.folder), mock.patch("builtins.print") as shown, \
                mock.patch.object(set_password.getpass, "getpass", side_effect=typed), \
                mock.patch.object(shared_password.save, "__defaults__", (self.path,)):
            set_password.main()
        return shown

    def version(self):
        return json.loads((self.folder / "version.json").read_text(encoding="utf-8"))

    def test_script_saves_and_raises_the_version(self):
        self.run_script("Test-Only-Value-1", "Test-Only-Value-1")
        self.assertTrue(shared_password.load(self.path).check("Test-Only-Value-1"))
        self.assertEqual(self.version(), {"version": "1.4.10", "runtime": 1})

    def test_script_accepts_four_characters(self):
        self.run_script("ab12", "ab12")
        self.assertTrue(shared_password.load(self.path).check("ab12"))

    def test_script_can_choose_the_password(self):
        shown = self.run_script("")
        value = shown.call_args_list[1].args[0].split(": ")[1].split("\n")[0]
        self.assertEqual(len(value), 6)
        self.assertTrue(shared_password.load(self.path).check(value))

    def test_script_refuses_weak_or_mistyped(self):
        for typed in (["abc"], ["รหัสภาษาไทย"], ["Test-Only-Value-1", "Test-Only-Value-2"]):
            with self.subTest(typed), self.assertRaises(SystemExit):
                self.run_script(*typed)
            self.assertFalse(self.path.exists())
            self.assertEqual(self.version()["version"], "1.4.9")


if __name__ == "__main__":
    unittest.main()
