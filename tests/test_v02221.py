"""v0.22.21 - VARS 2024 (18 Dec 2026): storm score 66 because no quiet day; products 85 although M4 did not work.
(1) problem 52: the P3_01 Cell 3 rule 'less than 95 % of the epochs levelled' flagged 357 of 359 days (VARS levels
~93 % every day) -> 1 unflagged day: M4 had no bias reference (M3 2.60 -> M4 2.61 TECU), the storm found no quiet
day. Now the threshold follows the station when the fixed 95 % flags more than half of the days. (2) problem 53:
the day-health table stopped with 'TypeError: sequence item 2: expected str instance, float found' (pandas 3: an
empty arc_id stays NaN), so 'M4 had no bias reference' was never reported. (3) the storm says WHY there is no quiet
day."""
import json

import numpy as np
import pandas as pd

from vtecstudio import dayhealth, problemcodes, registry, runcheck, workspace as ws
from vtecstudio.recipe import Recipe
from vtecstudio.steps.p3_01_flags import FLAG_RULES, levelled_rule


def _status(tmp_path, values):
    f = tmp_path / "batch_status.csv"
    pd.DataFrame({"doy": range(1, len(values) + 1), "status": "ok", "pct_levelled": values}).to_csv(f, index=False)
    return f


def test_levelled_rule_follows_the_station_only_when_95_flags_most_days(tmp_path):
    rng = np.random.default_rng(1)
    vars_ = _status(tmp_path, 93 + rng.normal(0, 0.4, 359))                 # VARS: every day below 95
    r = levelled_rule(vars_)
    assert r["adapted"] and 90 < r["threshold"] < 93 and "ADAPTED" in r["text"]
    days = 93 + rng.normal(0, 0.4, 359)
    flagged = (days < r["threshold"]).mean()
    assert flagged < 0.05                                                    # only real outliers stay flagged
    cote = tmp_path / "c"
    cote.mkdir()
    r2 = levelled_rule(_status(cote, 99 + rng.normal(0, 0.5, 300)))         # a station that meets 95 %: unchanged
    assert not r2["adapted"] and r2["threshold"] == FLAG_RULES["levelled_min_pct"]
    few = tmp_path / "f"
    few.mkdir()
    v = np.r_[np.full(80, 98.0), np.full(20, 90.0)]                          # 20 % below 95: kept
    assert not levelled_rule(_status(few, v))["adapted"]
    assert levelled_rule(tmp_path / "missing.csv")["adapted"] is False


def test_fingerprint_part_only_when_adapted(tmp_path):
    cat = registry.load()
    rec = Recipe(site="VARS", years=[2024], doy_ranges="1-359")
    per = tmp_path / "per"
    (per / "outputs" / "P3_01").mkdir(parents=True)
    _, parts0 = ws.step_fp(cat, rec, "P3_01_C3", "d", {}, "", per)
    assert "flag_rule" not in parts0                                          # no status file: as before
    pd.DataFrame({"doy": range(1, 360), "status": "ok", "pct_levelled": 93.0 + 0.01 * (np.arange(359) % 7)}).to_csv(
        per / "outputs" / "P3_01" / "batch_status.csv", index=False)
    fp1, parts1 = ws.step_fp(cat, rec, "P3_01_C3", "d", {}, "", per)
    assert "flag_rule" in parts1
    _, p2 = ws.step_fp(cat, rec, "P3_02_C2", "d", {"P3_01_C3": fp1}, "", per)
    assert "flag_rule" not in p2                                              # only the flag step


def test_day_health_with_whole_satellite_corrupt_arc(tmp_path):
    """an empty arc_id (= the whole satellite) is read as NaN - the table must still be made"""
    from tests.test_v0224 import _final
    per = _final(tmp_path)
    m4 = per / "outputs" / "P3_02" / "m4"
    pd.DataFrame({"doy": [100, 100, 100], "sv": ["R04", "G01", "R19"], "arc_id": ["R04_0154", "G01_0001", np.nan],
                  "action": "remove"}).to_csv(m4 / "corrupt_arcs_2024.csv", index=False)
    H = dayhealth.table(per)
    v = H.set_index("doy").loc[100, "corrupt_removed"]
    assert v == "R04_0154, G01_0001, R19 (all)"


def test_summary_notes_adapted_rule_and_codes(tmp_path):
    from tests.test_v0224 import _final
    per = _final(tmp_path)
    (per / "outputs" / "P3_01" / "flag_rule.json").write_text(json.dumps(
        {"adapted": True, "threshold": 91.5, "text": "levelled-share flag ADAPTED to the station: ..."}))
    res = {s: "ok" for s in ("P3_01_C2", "P3_02_C2", "P3_03_C1", "P3_03_C5")}
    c = runcheck.products(per, res, registry.load(), n_days=16)
    assert any("ADAPTED" in n for n in c["notes"])
    assert "NOTE-12 · levelled-share flag ADAPTED" in runcheck.box_text(c)
    assert problemcodes.code_of("day-health table not made: TypeError: x", "notes") == "PRO-26"


def test_storm_summary_says_why_there_is_no_quiet_day():
    lines = ["storm window DOY 131-135",
             "no quiet day available: dVTEC is not computed (all 24 candidate days within +-15 days are flagged by "
             "P3_01 (Cell 3) ...); you can give quiet days yourself (Quiet days: my list)"]
    c = runcheck.storm(lines, period_score=85, n_quiet=0)
    assert any("all 24 candidate days" in p for p in c["problems"])
    assert "STO-05 · no quiet day available" in runcheck.box_text(c)
