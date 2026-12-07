# Adapted from display_progress.py in:
# https://github.com/samadii/VidSubExtract-Bot
# Original copyright: (c) Shrimadhav U K
# Upstream project license: GNU GPL v3. This version was modified for
# Archive-bot's synchronous Pyrogram Client and uses Message.edit_text().

import math
import time

PROGRESS = """Percentage: {0}%
Done: {1}
Total: {2}
Speed: {3}/s
ETA: {4}"""


def progress_for_pyrogram(
    current: int,
    total: int,
    ud_type: str,
    message,
    start: float,
    state: dict,
) -> None:
    """Synchronous Pyrogram progress callback for the sync Client."""
    if not total:
        return

    now = time.monotonic()
    if current != total and now - state.get("last_edit", 0.0) < 1.5:
        return

    percentage = min(100.0, current * 100 / total)
    elapsed = max(time.time() - start, 0.001)
    speed = current / elapsed
    remaining = max(total - current, 0) / speed if speed > 0 else 0

    progress_bar = "[{0}{1}]".format(
        "●" * math.floor(percentage / 5),
        "○" * (20 - math.floor(percentage / 5)),
    )
    text = (
        f"**{ud_type}**\n\n"
        f"{progress_bar}\n"
        + PROGRESS.format(
            round(percentage, 2),
            humanbytes(current),
            humanbytes(total),
            humanbytes(speed),
            TimeFormatter(remaining * 1000) if remaining else "0s",
        )
    )

    try:
        message.edit_text(text, parse_mode="markdown")
        state["last_edit"] = now
    except Exception:
        # Progress-message errors must not interrupt the actual download.
        pass


def humanbytes(size: float) -> str:
    if not size:
        return "0 B"
    units = ("B", "KiB", "MiB", "GiB", "TiB")
    index = 0
    while size >= 1024 and index < len(units) - 1:
        size /= 1024
        index += 1
    return f"{size:.2f} {units[index]}"


def TimeFormatter(milliseconds: int) -> str:
    seconds, milliseconds = divmod(int(milliseconds), 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if seconds:
        parts.append(f"{seconds}s")
    if milliseconds:
        parts.append(f"{milliseconds}ms")
    return ", ".join(parts) or "0s"
