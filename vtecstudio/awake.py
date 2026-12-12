"""Keep the computer awake while a layer runs (Windows; nothing elsewhere).

While a run holds it, Windows does not go to sleep on its own (idle timer). The screen may still turn off. Choosing
Sleep yourself, closing the lid or a forced update restart still stop the computer: a run paused by sleep simply
continues on wake; after a shutdown run the layer again - parts / days already made are reused."""
from __future__ import annotations

import sys

_ES_CONTINUOUS, _ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
_holders: set[str] = set()


def _apply() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        flags = _ES_CONTINUOUS | (_ES_SYSTEM_REQUIRED if _holders else 0)
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception:
        pass


def hold(who: str) -> None:
    _holders.add(who)
    _apply()


def release(who: str) -> None:
    _holders.discard(who)
    _apply()


def held() -> bool:
    return bool(_holders)
