"""v0.22.16 (problem 48): the browser part of the app talks to the Python part over a websocket. While a page is being
built (e.g. 6 · Results reading many files) Python answers late; NiceGUI then showed "Connection lost. Trying to
reconnect..." although nothing was wrong, and after 3 s (its default reconnect_timeout) it could even drop the page.

Here: a calm message, a longer wait before the browser counts the connection as lost, and the build time of each page
written to a small log so slow pages can be found and made faster."""
from __future__ import annotations

import time
from pathlib import Path

RECONNECT_S = 30.0                       # seconds the server keeps a page while the browser waits (NiceGUI: 3)
MESSAGE = "Working - please wait a moment..."
DETAIL = "The page is being prepared; it continues by itself."
SLOW_S = 1.0                             # page builds longer than this are logged
LOG_NAME = ".vtecstudio_page_times.log"
LOG_KEEP = 200


def apply() -> None:
    """Replaces NiceGUI's 'Connection lost.' / 'Trying to reconnect...' for every language by the calm text."""
    from nicegui import translations as tr
    for lang in list(tr.translations):
        tr.translations[lang]["connection_lost"] = MESSAGE
        tr.translations[lang]["trying_to_reconnect"] = DETAIL


def run_kwargs() -> dict:
    return {"reconnect_timeout": RECONNECT_S}


def log_page_time(page: str, seconds: float, home: Path | None = None) -> None:
    """Appends 'date time  page  seconds' when a page took longer than SLOW_S (last LOG_KEEP lines kept)."""
    if seconds < SLOW_S:
        return
    f = (home or Path.home()) / LOG_NAME
    try:
        lines = f.read_text(encoding="utf-8").splitlines()[-(LOG_KEEP - 1):] if f.exists() else []
        lines.append(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {page:12s}  {seconds:6.2f} s")
        f.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass
