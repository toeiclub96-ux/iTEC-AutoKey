"""User options and the start-up password, kept as JSON. The password itself is never stored."""
import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass, field

ROUNDS = 200_000


@dataclass
class Settings:
    path: str
    skip_comset: bool = False
    skip_duplicate: bool = True
    auto_start: bool = False
    appearance: str = "system"  # or "light", "dark"
    _password: dict = field(default_factory=dict, repr=False)

    @classmethod
    def load(cls, path: str) -> "Settings":
        """Raises ValueError for a damaged file: resetting it silently would drop the password."""
        if not os.path.exists(path):
            return cls(path)
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return cls(path, bool(data["skip_comset"]), bool(data["skip_duplicate"]), bool(data["auto_start"]),
                   data.get("appearance", "system"), data["password"])

    def save(self) -> None:
        data = {"skip_comset": self.skip_comset, "skip_duplicate": self.skip_duplicate,
                "auto_start": self.auto_start, "appearance": self.appearance, "password": self._password}
        with open(self.path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(self.path + ".tmp", self.path)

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
