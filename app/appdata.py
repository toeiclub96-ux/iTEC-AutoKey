"""Where the program keeps its data on this computer."""
import os
import shutil
import sqlite3
from pathlib import Path

APP_NAME = "iTEC AutoKey"
OLD_FOLDER = "iTECMod"  # the program's name before version 1


def prepare_data_folder(local_appdata) -> Path:
    """Creates the data folder. The first time, copies the password and queue of the older version."""
    root = Path(local_appdata)
    folder, old = root / APP_NAME, root / OLD_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    for name, copy in (("queue.db", _copy_database), ("settings.json", shutil.copyfile)):
        source, target = old / name, folder / name
        if source.exists() and not target.exists():
            part = target.with_name(name + ".part")  # a half-made copy must never look finished
            part.unlink(missing_ok=True)
            copy(source, part)
            os.replace(part, target)
    return folder


def _copy_database(source, target):
    # SQLite's own copy also recovers a database whose program was stopped halfway.
    old, new = sqlite3.connect(source), sqlite3.connect(target)
    try:
        old.backup(new)
    finally:
        old.close()
        new.close()
