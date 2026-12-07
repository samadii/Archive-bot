import logging
import time
from pathlib import Path
from threading import Lock, RLock
from typing import Dict

from pony.orm import *
from pyrogram.types import Message

# ========= DB build =========
db = Database()


class User(db.Entity):
    uid = PrimaryKey(int, auto=True)
    status = Required(int)  # 1: collecting files, 0: idle


db.bind(provider="sqlite", filename="zipbot.sqlite", create_db=True)
db.generate_mapping(create_tables=True)


# ========= per-user operation locks =========
_user_locks: Dict[int, RLock] = {}
_user_locks_guard = Lock()


def get_user_lock(uid: int) -> RLock:
    with _user_locks_guard:
        lock = _user_locks.get(uid)
        if lock is None:
            lock = RLock()
            _user_locks[uid] = lock
        return lock


# ========= paths and helpers =========
def dir_work(uid: int) -> str:
    """Return the directory used to collect one user's files."""
    return f"static/{uid}/"


def zip_work(uid: int) -> str:
    """Return the generated archive path for one user."""
    return f"static/{uid}.zip"


def list_dir(uid: int) -> list:
    """Return collected file names, or an empty list if no folder exists."""
    folder = Path(dir_work(uid))
    if not folder.is_dir():
        return []
    return sorted(item.name for item in folder.iterdir() if item.is_file())


class UploadProgress:
    """Rate-limited progress callback that must never interrupt an upload."""

    def __init__(self, status_message: Message, interval: float = 1.5):
        self.status_message = status_message
        self.interval = interval
        self.last_edit = 0.0
        self.last_percent = -1

    def __call__(self, current: int, total: int) -> None:
        if total <= 0:
            return

        percent = min(100, current * 100 / total)
        now = time.monotonic()

        # Avoid flooding Telegram with edits, but always show completion.
        if percent < 100 and now - self.last_edit < self.interval:
            return
        if int(percent) == self.last_percent and percent < 100:
            return

        try:
            self.status_message.edit_text(
                f"**Upload progress: {percent:.1f}%**"
            )
            self.last_edit = now
            self.last_percent = int(percent)
        except Exception:
            # A progress-message failure must not cancel the actual file upload.
            logging.exception("Could not update upload progress message")


# ========= messages =========
class Msg:
    @staticmethod
    def start(msg: Message) -> str:
        name = msg.from_user.mention if msg.from_user else "there"
        return (
            f"Hey {name}!\n\n"
            "I can compress files into a ZIP archive.\n"
            "Just send /zip, and follow the instructions."
        )

    zip = (
        "Send the files you want to compress, then send /stopzip "
        "when all files have been downloaded.\n\n"
        "Note: the total input size can be at most 2GB."
    )
    too_big = "A single file cannot exceed the 2GB limit."
    too_much = "The total number of files can be at most 500."
    send_zip = "Send /zip to start collecting files."
    zipping = "Compressing {} files..."
    uploading = "Uploading archive..."
    unknow_error = "The operation failed: {}"
    downloading = "Downloading..."
    zero_files = "No files were received."
