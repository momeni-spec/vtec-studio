"""Starts VTEC Studio: a desktop window (pywebview) or, with --browser, a browser tab."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser(prog="vtecstudio")
    ap.add_argument("--browser", action="store_true", help="open in the web browser instead of a desktop window")
    ap.add_argument("--port", type=int, default=None)
    a, _ = ap.parse_known_args()
    from . import compat
    compat.apply()                                     # library-version adaptations (pandas 3, numpy 2.4, ...)
    from nicegui import ui
    from .gui import connection
    from .gui.app import build
    connection.apply()                                 # v0.22.16: calm text instead of "Connection lost."
    icon = Path(__file__).resolve().parent / "gui" / "vtecstudio.ico"
    kw = dict(title="VTEC Studio", reload=False, show_welcome_message=False,
              favicon=str(icon) if icon.exists() else "🛰️", **connection.run_kwargs())
    if a.port:
        kw["port"] = a.port
    if not a.browser:
        try:
            import webview  # noqa: F401
            kw.update(native=True, window_size=(1280, 900))
        except ImportError:
            print("pywebview not found - opening in the browser instead.", file=sys.stderr)
    ui.run(build, **kw)


if __name__ in {"__main__", "__mp_main__"}:
    main()
