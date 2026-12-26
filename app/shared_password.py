"""The one password for every user, set by the administrator with set_password.py.

This file is public on GitHub, so it holds only a slow, salted hash. A short password can still be
guessed from it. That is accepted: it only keeps casual users out, and ITECStock has its own login.
"""
import hashlib
import hmac
import json
import secrets
from pathlib import Path

FILE = Path(__file__).with_name("password.json")
ROUNDS = 600_000


class SharedPassword:
    def __init__(self, salt: str, digest: str, rounds: int):
        self.salt, self.digest, self.rounds = bytes.fromhex(salt), bytes.fromhex(digest), int(rounds)
        if len(self.salt) < 16 or len(self.digest) != 32 or self.rounds < ROUNDS:
            raise ValueError("password.json is not valid")

    def check(self, value: str) -> bool:
        return hmac.compare_digest(hashlib.pbkdf2_hmac("sha256", value.encode(), self.salt, self.rounds), self.digest)


def load(path: Path = FILE) -> SharedPassword | None:
    """None when no shared password was set: each computer then has its own. Raises for a damaged file."""
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return SharedPassword(data["salt"], data["hash"], data["rounds"])


def save(value: str, path: Path = FILE) -> None:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", value.encode(), salt, ROUNDS)
    path.write_text(json.dumps({"salt": salt.hex(), "hash": digest.hex(), "rounds": ROUNDS}, indent=2) + "\n",
                    encoding="utf-8", newline="\n")
