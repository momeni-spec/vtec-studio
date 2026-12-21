"""v0.22.17 - SOD3 2024 station check (16 Dec 2026, problem 49): the hatanaka package imported, but Windows refused to
START its crx2rnx program - 'OSError: [WinError 4551] An Application Control policy has blocked this file'. L2.1
(own CRINEX scanner) read all 366 days, L2.5 and L2.8 (rinex3.open_text -> hatanaka.decompress -> crx2rnx.exe)
stopped; score 35. The v0.21.14 stand-in (problem 17) only replaced a hatanaka that failed to IMPORT."""
import gzip
import sys
from pathlib import Path

import pytest

from vtecstudio import compat, crinex, rinex3, stationprod

ROOT = Path(__file__).resolve().parents[1]
TRO1 = ROOT / "tests" / "data" / "TRO100NOR_S_20240770000_01D_30S_MO_0130-0150.rnx.gz"

BLOCKED = "[WinError 4551] An Application Control policy has blocked this file"


def _blocked_error():
    e = OSError(22, BLOCKED)
    e.winerror = 4551
    return e


@pytest.fixture
def real_hatanaka(monkeypatch):
    """The real package (a stand-in of an earlier test removed), guarded as the app does at start."""
    for k in [k for k in sys.modules if k == "hatanaka" or k.startswith("hatanaka.")]:
        monkeypatch.delitem(sys.modules, k)
    import hatanaka
    if getattr(hatanaka, "VTEC_STAND_IN", ""):
        pytest.skip("the real hatanaka package cannot be imported here")
    compat._hatanaka()
    yield hatanaka
    for k in [k for k in sys.modules if k == "hatanaka" or k.startswith("hatanaka.")]:
        sys.modules.pop(k, None)


def _crx_file(tmp_path, hatanaka) -> Path:
    txt = gzip.decompress(TRO1.read_bytes())
    f = tmp_path / "TRO100NOR_S_20240770000_01D_30S_MO.crx"
    f.write_bytes(hatanaka.rnx2crx(txt))                         # made while the program may still run
    return f


def test_blocked_program_falls_back_to_builtin_decoder(tmp_path, monkeypatch, real_hatanaka):
    f = _crx_file(tmp_path, real_hatanaka)
    want = rinex3.open_text(f)                                   # with the real program
    from hatanaka import hatanaka as inner

    def refuse(*a, **k):
        raise _blocked_error()
    monkeypatch.setattr(inner, "_popen", refuse)                 # Windows refuses to start crx2rnx(.exe)
    monkeypatch.setattr(crinex, "_PROGRAM_OK", [])
    monkeypatch.setattr(crinex, "_bundled", lambda name: None)  # the stand-in cannot start it either
    got = rinex3.open_text(f)
    assert got.replace("\r\n", "\n") == want.replace("\r\n", "\n")
    assert getattr(sys.modules["hatanaka"], "VTEC_STAND_IN", "").startswith("OSError")
    assert any("built-in decoder" in n for n in compat.notices())
    got2 = rinex3.open_text(f)                                   # the rest of the run: built-in decoder directly
    assert got2 == got


def test_other_oserror_is_not_hidden(tmp_path, monkeypatch, real_hatanaka):
    f = _crx_file(tmp_path, real_hatanaka)
    from hatanaka import hatanaka as inner

    def broken(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(inner, "_popen", broken)
    with pytest.raises(OSError, match="No space left"):
        rinex3.open_text(f)
    assert not getattr(sys.modules["hatanaka"], "VTEC_STAND_IN", "")


def test_guard_once_and_blocked_detection(real_hatanaka):
    f1 = real_hatanaka.decompress
    compat._hatanaka()
    assert real_hatanaka.decompress is f1                        # not wrapped twice
    assert compat.is_blocked(_blocked_error())
    assert compat.is_blocked(OSError("This program is blocked by group policy"))
    assert not compat.is_blocked(OSError(2, "No such file or directory"))


def test_hint_names_the_automatic_switch():
    h = stationprod.error_hint("OSError: " + BLOCKED)
    assert "0.22.17" in h and "built-in decoder" in h and "49" in h
