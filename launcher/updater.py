"""Fetches the program from GitHub. Uses only the standard library.

Two parts are kept apart: the code, small and updated often, and the runtime (Python, libraries and
Tesseract), large and rarely changed. A new version is used only after it has started once. Until
then, and after any failure, the installed version stays in place.
"""
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

RUNTIME_EXE = "iTEC AutoKey Runtime.exe"
MAX_CODE, MAX_RUNTIME = 50_000_000, 1_000_000_000


class UpdateError(Exception):
    """The published version could not be fetched or used."""


class Source:
    """Where the files are. A test address holds version.json, code.zip and runtime-<number>.zip."""

    def __init__(self, repository: str, test_address: str | None = None):
        raw = test_address or f"https://raw.githubusercontent.com/{repository}/main"
        self.version = f"{raw}/version.json"
        self.code = (f"{test_address}/code.zip" if test_address
                     else f"https://codeload.github.com/{repository}/zip/refs/heads/main")
        self.runtimes = test_address or f"https://github.com/{repository}/releases/download"
        self.separator = "" if test_address else "/runtime-{0}"

    def runtime(self, number: int) -> str:
        return f"{self.runtimes}{self.separator.format(number)}/runtime-{number}.zip"


def read_info(text: bytes) -> dict:
    info = json.loads(text)
    good = (isinstance(info, dict) and re.fullmatch(r"\d+(\.\d+){1,3}", str(info.get("version")))
            and type(info.get("runtime")) is int and info["runtime"] > 0
            and re.fullmatch(r"[0-9a-f]{64}", str(info.get("runtime_sha256")))
            and type(info.get("runtime_size")) is int and 0 < info["runtime_size"] < MAX_RUNTIME)
    if not good:
        raise UpdateError("ข้อมูลใน version.json ไม่ถูกต้อง")
    return info


class Updater:
    def __init__(self, source: Source, home, check: Callable[[list[str]], bool], timeout: float = 5):
        """check: runs a command that starts the program and reports whether it worked."""
        self.source, self.check, self.timeout = source, check, timeout
        self.home = Path(home)
        self.versions, self.runtimes, self.pointer = (self.home / n for n in ("versions", "runtimes", "current.json"))

    def _state(self) -> dict:
        try:
            state = json.loads(self.pointer.read_text(encoding="utf-8"))
            return state if isinstance(state, dict) else {}
        except (OSError, ValueError):
            return {}

    def _command(self, folder: Path) -> list[str] | None:
        try:
            info = read_info((folder / "version.json").read_bytes())
        except (OSError, ValueError, UpdateError):
            return None
        exe, main = self.runtimes / str(info["runtime"]) / RUNTIME_EXE, folder / "app" / "main.py"
        return [str(exe), str(main.parent)] if exe.exists() and main.exists() else None

    def command(self) -> list[str] | None:
        """How to start the installed version, or None when nothing usable is installed."""
        version = self._state().get("current")
        return self._command(self.versions / str(version)) if version else None

    def update(self, on_progress: Callable[[int, int], None] = lambda done, total: None) -> bool:
        """Switches to the published version. Returns False when it is already installed."""
        try:
            info = read_info(self._fetch(self.source.version, 10_000))
            version, state = info["version"], self._state()
            if version == state.get("current") and self.command():
                return False
            self._install_runtime(info, on_progress)
            if not self._command(self.versions / version):
                self._install_code(info)
            previous = state.get("current") if state.get("current") != version else state.get("previous")
            part = self.pointer.with_suffix(".part")
            part.write_text(json.dumps({"current": version, "previous": previous}), encoding="utf-8")
            os.replace(part, self.pointer)
        except UpdateError:
            raise
        except (OSError, ValueError, zipfile.BadZipFile, http.client.HTTPException) as e:  # URLError is an OSError
            raise UpdateError(str(e)) from e
        self._clean({version, previous})
        return True

    def _open(self, address):
        request = urllib.request.Request(address, headers={"User-Agent": "updater", "Cache-Control": "no-cache"})
        return urllib.request.urlopen(request, timeout=self.timeout)

    def _fetch(self, address, limit) -> bytes:
        with self._open(address) as answer:
            data = answer.read(limit + 1)
        if len(data) > limit:
            raise UpdateError("ไฟล์บน GitHub ใหญ่ผิดปกติ")
        return data

    def _install_runtime(self, info, on_progress):
        number, size = info["runtime"], info["runtime_size"]
        target = self.runtimes / str(number)
        if (target / RUNTIME_EXE).exists():
            return
        package, folder = self.runtimes / f"{number}.zip.part", self.runtimes / f"{number}.part"
        self.runtimes.mkdir(parents=True, exist_ok=True)
        try:
            digest, done = hashlib.sha256(), 0
            with self._open(self.source.runtime(number)) as answer, open(package, "wb") as f:
                while done <= size and (block := answer.read(1 << 18)):
                    done += len(block)
                    f.write(block)
                    digest.update(block)
                    on_progress(min(done, size), size)
            if done != size or digest.hexdigest() != info["runtime_sha256"]:
                raise UpdateError("ไฟล์ที่ดาวน์โหลดไม่ครบหรือไม่ตรงกับที่ประกาศไว้")
            shutil.rmtree(folder, ignore_errors=True)
            with zipfile.ZipFile(package) as z:
                z.extractall(folder)
            if not (folder / RUNTIME_EXE).exists():
                raise UpdateError("ชุดโปรแกรมไม่มีไฟล์ที่ต้องใช้")
            shutil.rmtree(target, ignore_errors=True)
            os.replace(folder, target)
        finally:
            package.unlink(missing_ok=True)
            shutil.rmtree(folder, ignore_errors=True)

    def _install_code(self, info):
        folder, target = self.versions / f"{info['version']}.part", self.versions / info["version"]
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        try:
            with zipfile.ZipFile(io.BytesIO(self._fetch(self.source.code, MAX_CODE))) as z:
                for item in z.infolist():
                    # GitHub puts everything inside one folder named after the repository and branch.
                    parts = item.filename.split("/")[1:]
                    if item.is_dir() or not (parts == ["version.json"] or parts[:1] == ["app"]):
                        continue
                    if any(p in ("", ".", "..") or re.search(r'[\\:]', p) for p in parts):
                        raise UpdateError("ชื่อไฟล์ในโค้ดไม่ถูกต้อง")
                    path = folder.joinpath(*parts)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(z.read(item))
            if read_info((folder / "version.json").read_bytes()) != info:
                raise UpdateError("GitHub กำลังอัปเดตไฟล์ โปรดเปิดใหม่ในอีก 5 นาที")
            command = self._command(folder)
            if not command or not self.check(command):
                raise UpdateError(f"เวอร์ชัน {info['version']} เปิดไม่ได้")
            shutil.rmtree(target, ignore_errors=True)
            os.replace(folder, target)
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def _clean(self, versions):
        numbers = set()
        for version in versions - {None}:
            try:
                numbers.add(str(read_info((self.versions / version / "version.json").read_bytes())["runtime"]))
            except (OSError, ValueError, UpdateError):
                pass
        for parent, keep in ((self.versions, versions), (self.runtimes, numbers)):
            for old in parent.iterdir():
                if old.name in keep:
                    continue
                trash = old if old.suffix == ".part" else old.with_name(old.name + ".old.part")
                try:
                    os.replace(old, trash)  # fails while a file inside is in use, so nothing is half deleted
                    shutil.rmtree(trash, ignore_errors=True) if trash.is_dir() else trash.unlink()
                except OSError:
                    continue
