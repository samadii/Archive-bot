import logging
import os
import shutil
import time
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from pyrogram import Client, filters, types

from display_progress import progress_for_pyrogram
from utils import (
    Msg,
    UploadProgress,
    User,
    db_session,
    dir_work,
    get_user_lock,
    list_dir,
    zip_work,
)

MAX_FILE_SIZE = 2 * 1024 * 1024 * 1024
MAX_FILES = 500


def _set_user_status(uid: int, status: int) -> None:
    with db_session:
        user = User.get(uid=uid)
        if user is None:
            User(uid=uid, status=status)
        else:
            user.status = status


def _safe_archive_path(uid: int, command: list) -> str:
    if len(command) < 2:
        return zip_work(uid)

    # Do not allow a custom archive name to escape the static directory.
    name = Path(command[1]).name
    if not name or name in {".", ".."}:
        return zip_work(uid)
    if not name.lower().endswith(".zip"):
        name += ".zip"
    return str(Path("static") / name)


@Client.on_message(filters.command("start"))
def start(_, msg: types.Message):
    uid = msg.from_user.id
    with get_user_lock(uid):
        with db_session:
            if User.get(uid=uid) is None:
                User(uid=uid, status=0)
        msg.reply_text(Msg.start(msg))


@Client.on_message(filters.command("zip"))
def start_zip(_, msg: types.Message):
    uid = msg.from_user.id
    with get_user_lock(uid):
        _set_user_status(uid, 1)

        folder = Path(dir_work(uid))
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True, exist_ok=True)

        # Remove a stale archive from a previous interrupted attempt.
        old_archive = Path(zip_work(uid))
        if old_archive.exists():
            old_archive.unlink()

        msg.reply_text(Msg.zip)


@Client.on_message(filters.media)
def enter_files(_, msg: types.Message):
    user = msg.from_user
    if user is None:
        return

    uid = user.id
    with get_user_lock(uid):
        with db_session:
            usr = User.get(uid=uid)
            collecting = usr is not None and usr.status == 1

        if not collecting:
            msg.reply_text(Msg.send_zip)
            return

        media = msg.document or msg.video or msg.photo or msg.audio
        if media is None:
            return

        file_size = getattr(media, "file_size", None) or 0
        if file_size > MAX_FILE_SIZE:
            msg.reply_text(Msg.too_big)
            return

        if len(list_dir(uid)) >= MAX_FILES:
            msg.reply_text(Msg.too_much)
            return

        status_message = msg.reply_text(Msg.downloading)
        try:
            downloaded_path = msg.download(
                file_name=dir_work(uid),
                progress=progress_for_pyrogram,
                progress_args=(
                    "Download",
                    status_message,
                    time.time(),
                    {"last_edit": 0.0},
                ),
            )
            if not downloaded_path:
                msg.reply_text("The file could not be downloaded. Please try again.")
        except Exception:
            logging.exception("Download failed for user %s", uid)
            msg.reply_text("The file download failed. Please try again.")
        finally:
            try:
                status_message.delete()
            except Exception:
                logging.exception("Could not delete download status message")


@Client.on_message(filters.command("stopzip"))
def stop_zip(_, msg: types.Message):
    uid = msg.from_user.id
    with get_user_lock(uid):
        with db_session:
            usr = User.get(uid=uid)
            if usr is None or usr.status != 1:
                msg.reply_text(Msg.send_zip)
                return
            usr.status = 0

        files = list_dir(uid)
        if not files:
            msg.reply_text(Msg.zero_files)
            shutil.rmtree(dir_work(uid), ignore_errors=True)
            return

        archive_path = _safe_archive_path(uid, msg.command)
        Path(archive_path).parent.mkdir(parents=True, exist_ok=True)
        status_message = msg.reply_text(Msg.zipping.format(len(files)))

        try:
            # Always create a fresh archive; never append to an old/partial ZIP.
            with ZipFile(archive_path, "w", compression=ZIP_DEFLATED) as archive:
                for file_name in files:
                    source = Path(dir_work(uid)) / file_name
                    archive.write(source, arcname=file_name)

            if os.path.getsize(archive_path) > MAX_FILE_SIZE:
                raise ValueError("The generated ZIP exceeds Telegram's 2GB upload limit.")

            status_message.edit_text(Msg.uploading)
            sent_message = None
            for attempt in range(1, 3):
                try:
                    sent_message = msg.reply_document(
                        document=archive_path,
                        progress=UploadProgress(status_message),
                    )
                    if sent_message is None:
                        raise RuntimeError("Telegram upload was stopped before completion.")
                    break
                except AttributeError as exc:
                    # Pyrogram 1.x could reach SendMedia with file=None after an
                    # interrupted save_file operation. Retry this exact failure once.
                    is_empty_upload = (
                        "'NoneType' object has no attribute 'write'" in str(exc)
                    )
                    if not is_empty_upload or attempt == 2:
                        raise
                    logging.exception(
                        "Pyrogram returned an empty uploaded-file handle; retrying once"
                    )
                    time.sleep(2)

        except Exception as exc:
            logging.exception("Archive upload failed for user %s", uid)
            # Keep the source files and ZIP so the user can retry /stopzip.
            _set_user_status(uid, 1)
            try:
                msg.reply_text(Msg.unknow_error.format(str(exc)))
            except Exception:
                logging.exception("Could not report archive failure")
            return

        else:
            # Only delete data after Telegram confirms the upload succeeded.
            try:
                Path(archive_path).unlink(missing_ok=True)
                shutil.rmtree(dir_work(uid), ignore_errors=True)
            except Exception:
                logging.exception("Could not clean up archive files for user %s", uid)

        finally:
            try:
                status_message.delete()
            except Exception:
                logging.exception("Could not delete archive status message")
