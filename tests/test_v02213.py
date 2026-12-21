"""v0.22.13: satellite systems ticked on the Project page (counted in the files, locked during a run); log windows
start empty for a new run; Stop for the storm analysis and the extract."""
import os
from datetime import date
from pathlib import Path

import pytest

from vtecstudio import datascan, params, syscount
from vtecstudio.recipe import Recipe

HDR2 = ["     2.11           OBSERVATION DATA    M (MIXED)           RINEX VERSION / TYPE",
        "     4    C1    L1    L2    P2                              # / TYPES OF OBSERV",
        "                                                            END OF HEADER"]


def _r2_epoch(sats: list[str], sec: int = 0) -> list[str]:
    head = f" 24  3 17  0  0{sec:11.7f}  0{len(sats):3d}"
    out, ids = [], "".join(sats)
    out.append(head + ids[:36])
    for k in range(36, len(ids), 36):
        out.append(" " * 32 + ids[k:k + 36])
    for _ in sats:                                     # 4 observations -> one data line per satellite
        out.append("  23456789.12345  23456789.12345  23456789.12345  23456789.12345")
    return out


def test_count_rinex2(tmp_path):
    sats = [f"G{k:02d}" for k in range(1, 11)] + [f"R{k:02d}" for k in range(1, 6)]   # 15 > 12: continuation line
    body = _r2_epoch(sats, 0) + _r2_epoch(["G01", " 02", "R07"], 30)   # ' 02' (blank system) = GPS in RINEX 2
    f = tmp_path / "abcd0770.24o"
    f.write_text("\n".join(HDR2 + body) + "\n")
    c = syscount.count(f)
    assert c["version"] == 2.11
    assert c["sats"] == {"G": 10, "R": 6}


def test_count_rinex3(tmp_path):
    lines = ["     3.04           OBSERVATION DATA    M                   RINEX VERSION / TYPE",
             "G    4 C1C L1C C2W L2W                                      SYS / # / OBS TYPES",
             "E    2 C1C L1C                                              SYS / # / OBS TYPES",
             "                                                            END OF HEADER",
             "> 2024 03 17 00 00  0.0000000  0  4",
             "G05  21000000.000  110000000.000  21000001.000  86000000.000",
             "G07  21000000.000  110000000.000  21000001.000  86000000.000",
             "E11  21000000.000  110000000.000",
             "C20  21000000.000  110000000.000"]
    f = tmp_path / "ABCD00XYZ_R_20240770000_01D_30S_MO.rnx"
    f.write_text("\n".join(lines) + "\n")
    assert syscount.count(f)["sats"] == {"G": 2, "E": 1, "C": 1}


def test_count_real_cote_day():
    pack = os.environ.get("VTEC_TESTPACK")
    f = Path(pack or "/nonexistent") / "cote0770.24d.gz"
    if not f.exists():
        pytest.skip("test pack not available")
    c = syscount.count(f)
    assert c["sats"]["G"] >= 28 and c["sats"]["R"] >= 18


def test_sample_days():
    d = [date(2024, 1, 1).fromordinal(date(2024, 1, 1).toordinal() + k) for k in range(365)]
    s = syscount.sample_days(d, 12)
    assert len(s) == 12 and s[0] == d[0] and s[-1] == d[-1]
    assert syscount.sample_days(d[:5], 12) == d[:5]


def _folder(tmp_path, glo=True):
    for k in (1, 2, 3):
        (tmp_path / f"pots00{k}0.24d.gz").write_bytes(b"x")
        (tmp_path / f"brdc00{k}0.24n.gz").write_bytes(b"x")
        if glo:
            (tmp_path / f"brdc00{k}0.24g.gz").write_bytes(b"x")
    return datascan.scan(tmp_path, "POTS")


def test_requirements_follow_the_ticks(tmp_path):
    S = _folder(tmp_path, glo=False)
    days = [date(2024, 1, d) for d in (1, 2, 3)]
    rows, colour, text = datascan.requirements(S, days, "G")
    assert colour == "green" and "GPS only (ticked)" in text
    glo = [r for r in rows if r.item.startswith("GLONASS")][0]
    assert glo.level.startswith("not needed")
    rows, colour, text = datascan.requirements(S, days, "R")
    assert colour == "red" and "GLONASS navigation" in text
    rows, colour, text = datascan.requirements(S, days)          # default GR: unchanged behaviour
    assert colour == "amber" and "GPS only (no GLONASS navigation)" in text
    assert syscount.nav_days(S, days) == {"G": 3, "R": 0}


def test_survey_counts_sampled_days(tmp_path, monkeypatch):
    S = _folder(tmp_path)
    days = [date(2024, 1, d) for d in (1, 2, 3)]
    monkeypatch.setattr(syscount, "count", lambda p: {"version": 2.11, "sats": {"G": 30, "R": 20 if "001" in str(p) else 0}})
    sv = syscount.survey(S, days)
    assert sv["read"] == 3 and sv["per_sys"]["G"] == {"days": 3, "min": 30, "med": 30, "max": 30}
    assert sv["per_sys"]["R"]["days"] == 3                       # counted (0 satellites on two days)


def test_set_systems_and_verdict():
    from types import SimpleNamespace
    from vtecstudio.gui import app as gapp
    s = SimpleNamespace(r=Recipe())
    gapp.set_systems(s, "G")
    assert params.effective(s.r)["systems"] == "G"
    gapp.set_systems(s, "GR")
    assert params.effective(s.r)["systems"] == "GR" and "systems" not in (s.r.params or {})   # default not stored
    sv = {"read": 4, "per_sys": {"G": {"days": 4}}}
    assert gapp.systems_verdict("G", True, sv, {"G": 10}, 10)[0] == "green"
    assert gapp.systems_verdict("R", True, sv, {"R": 10}, 10) == ("red", "not in the observation files - nothing to "
                                                                    "compute with this system")
    assert gapp.systems_verdict("E", True, sv, {}, 10)[0] == "grey"
    assert gapp.systems_verdict("R", False, sv, {}, 10)[0] == "grey"


def test_stop_check_raises_after_stop():
    import threading
    from vtecstudio.gui import app as gapp
    ev, got = threading.Event(), []
    say = gapp.stop_check(ev)(got.append)
    say("a")
    ev.set()
    with pytest.raises(gapp.StopRequested):
        say("b")
    assert got == ["a"]
    assert not issubclass(gapp.StopRequested, Exception)         # 'except Exception' in the analyses cannot hide it


def test_gui_source_stop_and_log():
    src = Path(__import__("vtecstudio.gui.app", fromlist=["x"]).__file__).read_text(encoding="utf-8")
    assert '.mark("storm_stop")' in src and '.mark("ext_stop")' in src
    assert 'cancel_btn = ui.button("Stop"' in src
    assert "slog.clear()" in src
    assert "shown[\"n\"] = len(s.state.ctx._log)" in src
    assert 'ui.toggle({"GR": "GPS + GLONASS"' not in src          # one place to choose: the Project page ticks
    assert ".mark(f\"sys_{code}\")" in src and "sys_lock_tick" in src
