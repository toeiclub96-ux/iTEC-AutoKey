"""Sets the shared password. Run it, type the password, then commit and push the two changed files.

Only a hash is written. The password itself is not saved anywhere, so keep it in a password manager.
"""
import getpass
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "app"))
import shared_password  # noqa: E402

MIN_LENGTH = 12
LETTERS = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # without look-alikes such as 0 and O


def problem(value: str) -> str:
    if not all("!" <= c <= "~" for c in value):
        return "ใช้ได้เฉพาะตัวอักษรอังกฤษ ตัวเลข และสัญลักษณ์ ไม่มีช่องว่าง (เช็กว่าแป้นพิมพ์เป็นภาษาอังกฤษ)"
    if len(value) < MIN_LENGTH:
        return f"สั้นเกินไป ต้องมีอย่างน้อย {MIN_LENGTH} ตัว"
    if len(set(value)) < 6:
        return "เดาง่ายเกินไป ใช้ตัวอักษรให้หลากหลายกว่านี้"
    return ""


def next_version(text: str) -> tuple[str, str]:
    """Users only receive a new password when the version changes. Returns (new text, new version)."""
    major, minor, patch = re.search(r'"version": "(\d+)\.(\d+)\.(\d+)"', text).groups()
    version = f"{major}.{minor}.{int(patch) + 1}"
    return re.sub(r'"version": "[^"]+"', f'"version": "{version}"', text, count=1), version


def main() -> None:
    print("ตั้งรหัสกลางของ iTEC AutoKey (ตัวรหัสจะไม่แสดงขณะพิมพ์)")
    value = getpass.getpass("รหัสใหม่ หรือกด Enter เพื่อให้สุ่มให้: ")
    if not value:
        value = "".join(secrets.choice(LETTERS) for _ in range(14))
        print(f"\nรหัสที่สุ่มได้: {value}\nจดเก็บไว้ก่อน จะไม่แสดงอีก\n")
    elif text := problem(value):
        sys.exit(f"ยังไม่ได้เปลี่ยน: {text}")
    elif getpass.getpass("พิมพ์รหัสอีกครั้ง: ") != value:
        sys.exit("ยังไม่ได้เปลี่ยน: รหัสสองครั้งไม่ตรงกัน")
    info = ROOT / "version.json"
    text, version = next_version(info.read_text(encoding="utf-8"))
    shared_password.save(value)
    info.write_text(text, encoding="utf-8", newline="\n")
    print(f"ตั้งรหัสแล้ว เป็นเวอร์ชัน {version} ให้ Commit และ Push ไฟล์ app/password.json กับ version.json")


if __name__ == "__main__":
    main()
