"""v0.22.27 - (1) NYAL 2024: the mean offsets (VEq - GIM) in the README / level terms / daily summary without the hours
that have no data; (2) MET3 2023: the storm page follows the storm date to a results folder of the right year and says
when a folder holds another year; (3) NYAL 2024: out of memory inside a step that finished = an error (at most 84),
not the 64 cap of a wrong station frame."""
from datetime import date

import numpy as np
import pandas as pd

from vtecstudio import gapfix, legacy, runcheck, storm as stm
from tests.test_runcheck import _period

SITE, Y = "NYAL", 2024
SERIES = ["veq_M4_mslm", "veq_M3_mslm"]


def _final(tmp, n=40, gap_day=10, masked=True):
    """FINAL folder as v0.22.26 left it: the export measured the offsets with the extrapolated hours of gap_day,
    then mask_veq_gaps emptied them (in_span still 1)."""
    fx, gimcmp = legacy.load("final_export", "gimcmp")
    fin = tmp / "outputs" / "FINAL"
    fin.mkdir(parents=True)
    rng = np.random.default_rng(1)
    rows, summ = [], []
    t = np.arange(288) * 300.0
    for d in range(1, n + 1):
        gim = 20 + 5 * np.sin(t / 86400 * 2 * np.pi)
        off = 1.5 + rng.normal(0, 0.5)
        Q = pd.DataFrame({"t_gps": t, "veq_M4_mslm": gim + off, "veq_M3_mslm": gim + off + 0.3,
                          "sd_M4_mslm": 0.3, "sd_M3_mslm": 0.4, "sdtot_M4_mslm": 0.7, "in_span": 1, "gim": gim,
                          "n_obs": 10})
        pre = Q.copy()
        if d == gap_day:                     # 18 h without data: extrapolated fit of 800 TECU, in_span still 1
            g = t > 6 * 3600
            pre.loc[g, ["veq_M4_mslm", "veq_M3_mslm"]] = 800.0
            Q.loc[g, ["veq_M4_mslm", "veq_M3_mslm", "sd_M4_mslm", "sd_M3_mslm", "sdtot_M4_mslm"]] = np.nan
            Q.loc[g, "n_obs"] = 0
        (Q if masked else pre).to_csv(fin / f"{SITE}_{Y}{d:03d}_veq.csv", index=False)
        rows.append({"doy": d, **{f"off_{s}": float((pre[s] - pre.gim).mean()) for s in SERIES}})
        summ.append({"doy": d, "veq_M4_mean": float(pre.veq_M4_mslm.mean()), "span_h": 24.0, "gim_ok": True,
                     **{f"{s.replace('veq_', '')}_minus_GIM": float((pre[s] - pre.gim).mean()) for s in SERIES}})
    DO = pd.DataFrame(rows)
    LT = fx.level_terms(DO, SERIES, np.ones(n, bool), gimcmp.detrend, gimcmp.robust_sigma, 31)
    LT["L_used"] = LT.robust_sd_day_to_day
    LT["source"] = "measured"
    LT.to_csv(fin / f"{SITE}_{Y}_level_terms.csv", index=False, float_format="%.4f")
    LT = pd.read_csv(fin / f"{SITE}_{Y}_level_terms.csv")
    pd.DataFrame(summ).to_csv(fin / f"{SITE}_{Y}_daily_summary.csv", index=False)
    txt = ["UNCERTAINTY OF THE VEq", "  Level terms used (TECU; measured):"]
    txt += [f"    {r.series:<14} L = {r.L_used:5.2f}   mean (VEq - GIM) {r.mean_offset:+6.2f}   days {r.days}"
            for r in LT.itertuples()]
    txt += ["  Epoch-satellite VTEC (vtec file): no per-row sigma", ""]
    (fin / f"README_{SITE}_{Y}_VTEC.txt").write_text("\n".join(txt), encoding="utf-8")
    return fin, LT


def test_offsets_recomputed_without_the_empty_hours(tmp_path):
    fin, LT0 = _final(tmp_path)
    old = float(LT0.set_index("series").mean_offset["veq_M4_mslm"])
    assert old > 10                                            # contaminated like NYAL (+4.22 instead of ~+1.9)
    r = gapfix.apply(fin, SITE, Y)
    assert r["days"] == [10] and r["lt"]
    Q = pd.read_csv(fin / f"{SITE}_{Y}010_veq.csv")
    assert (Q.in_span[Q.veq_M4_mslm.isna()] == 0).all() and (Q.in_span[Q.veq_M4_mslm.notna()] == 1).all()
    LT = pd.read_csv(fin / f"{SITE}_{Y}_level_terms.csv").set_index("series")
    assert 1.0 < LT.mean_offset["veq_M4_mslm"] < 2.0
    assert np.allclose(LT.L_used, LT0.set_index("series").L_used)            # L (used in sdtot) unchanged
    S = pd.read_csv(fin / f"{SITE}_{Y}_daily_summary.csv").set_index("doy")
    assert S.veq_M4_mean[10] < 40 and S.span_h[10] < 7 and abs(S.M4_mslm_minus_GIM[10]) < 4
    t = (fin / f"README_{SITE}_{Y}_VTEC.txt").read_text(encoding="utf-8")
    assert f"{LT.mean_offset['veq_M4_mslm']:+6.2f}" in t and f"{old:+6.2f}" not in t and gapfix.NOTE in t
    t2 = t
    assert gapfix.apply(fin, SITE, Y) == {"days": [], "old": {}, "new": {}, "lt": False}   # idempotent
    assert (fin / f"README_{SITE}_{Y}_VTEC.txt").read_text(encoding="utf-8") == t2


def test_a_rerun_with_cached_export_days_is_corrected_again(tmp_path):
    """The export cell rewrites README / level terms / summary from its own (contaminated) statistics on every run,
    while the veq files of its cached days stay emptied (in_span already 0)."""
    fin, LT0 = _final(tmp_path)
    keep = {n: (fin / n).read_bytes() for n in (f"{SITE}_{Y}_level_terms.csv", f"{SITE}_{Y}_daily_summary.csv",
                                                 f"README_{SITE}_{Y}_VTEC.txt")}
    gapfix.apply(fin, SITE, Y)
    for n, b in keep.items():                                               # the export of the next run
        (fin / n).write_bytes(b)
    r = gapfix.apply(fin, SITE, Y)
    assert r["days"] == [10] and r["lt"]
    assert 1.0 < pd.read_csv(fin / f"{SITE}_{Y}_level_terms.csv").set_index("series").mean_offset["veq_M4_mslm"] < 2


def test_nothing_changed_without_emptied_hours(tmp_path):
    fin, _ = _final(tmp_path, gap_day=0)
    before = {f.name: f.read_bytes() for f in fin.iterdir()}
    assert gapfix.apply(fin, SITE, Y) == {"days": [], "old": {}, "new": {}, "lt": False}
    assert before == {f.name: f.read_bytes() for f in fin.iterdir()}


def test_level_terms_of_other_days_are_kept(tmp_path):
    fin, LT0 = _final(tmp_path)
    S = pd.read_csv(fin / f"{SITE}_{Y}_daily_summary.csv")
    S.loc[S.doy == 3, "M4_mslm_minus_GIM"] += 2.0             # not reproducible: offsets of other days / inputs
    S.to_csv(fin / f"{SITE}_{Y}_daily_summary.csv", index=False)
    msg = []
    r = gapfix.apply(fin, SITE, Y, log=msg.append)
    assert r["days"] == [10] and not r["lt"] and msg and "kept" in msg[0]
    assert np.allclose(pd.read_csv(fin / f"{SITE}_{Y}_level_terms.csv").mean_offset, LT0.mean_offset)


def test_storm_folder_period_and_reason(tmp_path):
    for name in ("MET3_2024_DOY001-366", "MET3_2023_DOY001-365"):
        (tmp_path / name / "outputs" / "FINAL").mkdir(parents=True)
    o = stm.StormOptions(storm_date=date(2023, 4, 23), days_before=1, days_after=3)
    f24, f23 = tmp_path / "MET3_2024_DOY001-366", tmp_path / "MET3_2023_DOY001-365"
    assert stm.folder_period(f24) == (2024, 1, 366) and not stm.folder_holds(f24, o) and stm.folder_holds(f23, o)
    why = stm.missing_reason(f24, "MET3", o, [112, 113, 114, 115, 116])
    assert "holds 2024" in why and "in 2023" in why and "MET3_2023_DOY001-365" in why and "export" not in why
    (tmp_path / "MET3_2023_DOY001-365" / "outputs" / "FINAL").rmdir()
    assert "run 4 · VTEC products for 2023" in stm.missing_reason(f24, "MET3", o, [112])


def test_storm_page_follows_the_storm_date():
    src = (legacy.SRC.parents[1] / "vtecstudio" / "gui" / "app.py").read_text(encoding="utf-8")
    assert "sel_state" in src and "stm.folder_holds(cur, o)" in src


def test_out_of_memory_in_a_finished_step_is_an_error_not_cap_64(tmp_path):
    root = _period(tmp_path, [20.0] * 10, 0.6)
    oom = ("P3_05_C2: OUT OF MEMORY - 37 line(s) of the cell report no free memory. RAM of this computer: 15.8 GB, "
           "free now 0.6 GB. Close other programs (browser, JupyterLab, Excel) and run again.")
    c = runcheck.products(root, {"P3_01_C2": "ok", "P3_02_C2": "ok", "P3_05_C2": "ok"}, n_days=11, extra=[oom])
    assert c["score"] == 84 and not c["problems"] and len(c["errors"]) == 1
    assert "P3_05_C2" in c["errors"][0] and "If you accept" in c["errors"][0]
    assert "MEM-02" in runcheck.box_text(c, "NYAL 2024")
    c2 = runcheck.products(root, {"P3_01_C2": "ok"}, n_days=11, extra=["P3_03_C2: station position not found"])
    assert c2["score"] <= 64 and c2["problems"]                             # the frame problem keeps its cap
