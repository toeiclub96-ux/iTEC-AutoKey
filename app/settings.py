"""User options, the start-up password (only its hash) and the ITECStock login (encrypted), kept as JSON."""
import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass, field

from secret import protect, unprotect

ROUNDS = 200_000


@dataclass
class Settings:
    path: str
    skip_comset: bool = False
    skip_duplicate: bool = True
    auto_start: bool = False
    appearance: str = "system"  # or "light", "dark"
    auto_open: bool = False
    itec_user: str = ""
    _itec_password: str = field(default="", repr=False)  # encrypted
    cleared_at: float = 0.0  # orders finished before this time are hidden
    _password: dict = field(default_factory=dict, repr=False)

    @classmethod
    def load(cls, path: str) -> "Settings":
        """Raises ValueError for a damaged file: resetting it silently would drop the password."""
        if not os.path.exists(path):
            return cls(path)
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return cls(path, bool(data["skip_comset"]), bool(data["skip_duplicate"]), bool(data["auto_start"]),
                   data.get("appearance", "system"), bool(data.get("auto_open")), data.get("itec_user", ""),
                   data.get("itec_password", ""), data.get("cleared_at", 0.0), data["password"])

    def save(self) -> None:
        data = {"skip_comset": self.skip_comset, "skip_duplicate": self.skip_duplicate,
                "auto_start": self.auto_start, "appearance": self.appearance, "auto_open": self.auto_open,
                "itec_user": self.itec_user, "itec_password": self._itec_password,
                "cleared_at": self.cleared_at, "password": self._password}
        with open(self.path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(self.path + ".tmp", self.path)

    @property
    def has_itec_login(self) -> bool:
        return bool(self.itec_user and self._itec_password)

    def set_itec_login(self, user: str, password: str) -> None:
        self.itec_user, self._itec_password = user, protect(password) if user else ""

    def itec_password(self) -> str:
        """Raises OSError when the file came from another user or computer."""
        return unprotect(self._itec_password)

    @property
    def has_password(self) -> bool:
        return bool(self._password)

    def set_password(self, value: str) -> None:
        salt = secrets.token_hex(16)
        self._password = {"salt": salt, "hash": self._hash(value, salt)}

    def check_password(self, value: str) -> bool:
        return self.has_password and hmac.compare_digest(self._hash(value, self._password["salt"]),
                                                         self._password["hash"])

    @staticmethod
    def _hash(value, salt):
        return hashlib.pbkdf2_hmac("sha256", value.encode(), bytes.fromhex(salt), ROUNDS).hex()
