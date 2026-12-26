import hashlib
import io
import json
import tempfile
import threading
import unittest
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import context  # noqa: F401
from updater import RUNTIME_EXE, Source, Updater, UpdateError


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def package(files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return data.getvalue()


class Addresses(unittest.TestCase):
    def test_github(self):
        s = Source("owner/repo")
        self.assertEqual(s.version, "https://raw.githubusercontent.com/owner/repo/main/version.json")
        self.assertEqual(s.code, "https://codeload.github.com/owner/repo/zip/refs/heads/main")
        self.assertEqual(s.runtime(3), "https://github.com/owner/repo/releases/download/runtime-3/runtime-3.zip")


class UpdaterCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.site, home = Path(folder.name) / "site", Path(folder.name) / "home"
        self.site.mkdir()
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(self.site)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.checked = []
        self.updater = Updater(Source("", f"http://127.0.0.1:{server.server_port}"), home,
                               check=lambda command: self.checked.append(command) or True)

    def publish(self, version, runtime=1, inside=None, extra=(), **changes):
        big = package({RUNTIME_EXE: f"runtime {runtime}", "_internal/x.dll": "x"})
        (self.site / f"runtime-{runtime}.zip").write_bytes(big)
        info = {"version": version, "runtime": runtime, "runtime_sha256": hashlib.sha256(big).hexdigest(),
                "runtime_size": len(big)} | changes
        (self.site / "version.json").write_text(json.dumps(info))
        top = "iTEC-AutoKey-main"
        (self.site / "code.zip").write_bytes(package(
            {f"{top}/app/main.py": f"program {version}", f"{top}/README.md": "x",
             f"{top}/version.json": json.dumps(info | (inside or {}))} | dict(extra)))

    def installed(self):
        command = self.updater.command()
        return command and (Path(command[0]).read_text(), (Path(command[1]) / "main.py").read_text())

    def names(self, folder):
        return sorted(p.name for p in folder.iterdir())

    def start_with_1_0(self):
        self.publish("1.0.0")
        self.updater.update()

    def test_first_install(self):
        self.publish("1.0.0")
        seen = []
        self.assertTrue(self.updater.update(lambda done, total: seen.append((done, total))))
        self.assertEqual(self.installed(), ("runtime 1", "program 1.0.0"))
        self.assertEqual(seen[-1][0], seen[-1][1])
        self.assertEqual(self.names(self.updater.versions / "1.0.0"), ["app", "version.json"])

    def test_same_version_is_not_downloaded_again(self):
        self.start_with_1_0()
        self.assertFalse(self.updater.update())
        self.assertEqual(len(self.checked), 1)

    def test_code_update_does_not_download_the_runtime(self):
        self.start_with_1_0()
        self.publish("1.1.0")
        (self.site / "runtime-1.zip").unlink()
        self.assertTrue(self.updater.update())
        self.assertEqual(self.installed(), ("runtime 1", "program 1.1.0"))

    def test_new_runtime_then_rollback(self):
        for version, runtime in (("1.0.0", 1), ("2.0.0", 2), ("1.0.0", 1)):
            self.publish(version, runtime)
            self.updater.update()
            self.assertEqual(self.installed(), (f"runtime {runtime}", f"program {version}"))

    def test_failures_keep_the_working_version(self):
        self.start_with_1_0()
        cases = {"wrong hash": {"runtime": 2, "runtime_sha256": "0" * 64}, "too long": {"runtime": 2, "runtime_size": 5},
                 "no hash": {"runtime_sha256": None}, "bad runtime": {"runtime": "bad"},
                 "zip not refreshed yet": {"inside": {"version": "1.0.0"}},
                 "path outside": {"extra": {"top/app/../../x.py": "x"}.items()},
                 "drive path": {"extra": {"top/app/C:x.py": "x"}.items()}}
        for name, changes in cases.items():
            with self.subTest(name):
                self.publish("1.1.0", **changes)
                with self.assertRaises(UpdateError):
                    self.updater.update()
                self.assertEqual(self.installed(), ("runtime 1", "program 1.0.0"))
        with self.subTest("path in version"):
            self.publish("../../x")
            with self.assertRaises(UpdateError):
                self.updater.update()
        self.assertEqual(self.names(self.updater.versions), ["1.0.0"])

    def test_version_that_cannot_start_is_refused(self):
        self.start_with_1_0()
        self.updater.check = lambda command: False
        self.publish("1.1.0")
        with self.assertRaises(UpdateError):
            self.updater.update()
        self.assertEqual(self.installed(), ("runtime 1", "program 1.0.0"))

    def test_no_network(self):
        self.start_with_1_0()
        self.updater.source = Source("", "http://127.0.0.1:1")
        with self.assertRaises(UpdateError):
            self.updater.update()
        self.assertEqual(self.installed(), ("runtime 1", "program 1.0.0"))

    def test_old_versions_are_removed_but_not_while_in_use(self):
        self.start_with_1_0()
        with open(self.updater.runtimes / "1" / "_internal" / "x.dll", "rb"):
            for version in ("2.0.0", "2.1.0"):
                self.publish(version, runtime=2)
                self.updater.update()
            self.assertEqual(self.names(self.updater.versions), ["2.0.0", "2.1.0"])
            self.assertTrue((self.updater.runtimes / "1" / RUNTIME_EXE).exists())
        self.publish("2.2.0", runtime=2)
        self.updater.update()
        self.assertEqual(self.names(self.updater.runtimes), ["2"])

    def test_damaged_pointer_means_install_again(self):
        self.start_with_1_0()
        self.updater.pointer.write_text("{broken")
        self.assertIsNone(self.updater.command())
        self.assertTrue(self.updater.update())
        self.assertEqual(self.installed(), ("runtime 1", "program 1.0.0"))


if __name__ == "__main__":
    unittest.main()
