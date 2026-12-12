"""v0.22.4 - WTZZ 2024 DOY 109 (new PC, 12 Dec 2026): one corrupt GLONASS arc (R19, M3 bias -176,768 TECU) broke M4 for
the whole day (fit residual 911-1230 TECU, VEq +-1000 TECU); M3 hid it, the score blamed E4 ('|E4 - VEq| 1184 TECU') and
printed 'capped at 20' for a cap of 74. User's decision: remove clear corrupt arcs before M4 (logged, M3 unchanged,
switchable); judge every model per day with fixed limits (day-health table); mark unusable days everywhere."""
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from vtecstudio import arccheck, dayhealth, registry, runcheck, storm
from vtecstudio import workspace as ws
from vtecstudio.recipe import Recipe
from vtecstudio.steps import cells

T0 = 1388016000.0                                   # 2024-01-01 00:00 GPST (s since 1980-01-06)


# ------------------------------------------------------------------ corrupt arcs
def _days(tmp, bad109=-176767.89, extra=None):
    dd = tmp / "outputs" / "P3_01" / "days"
    dd.mkdir(parents=True)
    rng = np.random.default_rng(4)
    for d in range(94, 125):
        rows = [("G05", -32.2 + rng.normal(0, 0.2)), ("R19", 0.08 + rng.normal(0, 0.2)), ("R20", 19.2 + rng.normal(0, .2))]
        if d == 109:
            rows[1] = ("R19", bad109)
        if d == 117:
            rows[2] = ("R20", 19.2 + 25.0)                # borderline: 25 TECU off -> reported only
        pd.DataFrame(rows, columns=["sv", "b_M3_mslm"]).to_csv(dd / f"bias_2024{d:03d}.csv", index=False)
        t = np.arange(0, 3000, 30.0)
        parts = []
        for sv, arcs in (("G05", [(1, 30.0)]), ("R19", [(1, 25.0), (2, -176740.0 if d == 109 else 26.0)]),
                         ("R20", [(1, 40.0)])):
            for a, lv in arcs:
                parts.append(pd.DataFrame({"sv": sv, "t": t + a, "arc": a, "el": 40.0, "az": 10.0,
                                           "levelled": lv + rng.normal(0, .5, len(t)), "used": 1,
                                           "lat_ipp_p350": 50.0, "lon_ipp_p350": 12.0, "m_mslm": 1.2, "m_p350": 1.2}))
        if extra and d == extra:
            parts.append(parts[0].assign(sv="G09", arc=3, levelled=2500.0))   # arc rule: impossible level
        pd.concat(parts).to_csv(dd / f"tec_2024{d:03d}.csv.gz", index=False)
        pd.DataFrame({"arc": ["G05_0001", "R19_0001", "R19_0002", "R20_0001", "G09_0003"], "sigma_a": 0.3}).to_csv(
            dd / f"arcs_2024{d:03d}.csv", index=False)
    return dd


def test_find_corrupt_arcs(tmp_path):
    dd = _days(tmp_path, extra=120)
    F = arccheck.find(dd, 2024, range(94, 125))
    rem = F[F.action == "remove"]
    assert set(zip(rem.doy, rem.arc_id)) == {(109, "R19_0002"), (120, "G09_0003")}       # only the broken arcs
    r109 = rem[rem.doy == 109].iloc[0]
    assert r109.rule in ("bias", "arc") and "R19" in r109.arc_id
    rep = F[F.action == "report"]
    assert list(zip(rep.doy, rep.sv)) == [(117, "R20")] and "reported only" in rep.detail.iloc[0]
    assert not len(F[(F.doy != 109) & (F.doy != 120) & (F.doy != 117)])           # no false alarm on normal days


def test_whole_satellite_when_no_single_arc_stands_out(tmp_path):
    dd = _days(tmp_path)
    T = pd.read_csv(dd / "tec_2024109.csv.gz")
    T.loc[T.sv == "R19", "levelled"] = -900.0                   # every R19 arc shifted (below the arc limit)
    T.to_csv(dd / "tec_2024109.csv.gz", index=False)
    b = pd.read_csv(dd / "bias_2024109.csv")
    b.loc[b.sv == "R19", "b_M3_mslm"] = -930.0
    b.to_csv(dd / "bias_2024109.csv", index=False)
    F = arccheck.find(dd, 2024, [109] + list(range(94, 109)))
    r = F[(F.doy == 109) & (F.action == "remove")]
    assert len(r) == 1 and r.arc_id.iloc[0] == "" and r.sv.iloc[0] == "R19" and "left out" in r.detail.iloc[0]
    assert arccheck.removal_map(F) == {109: {"arcs": [], "sats": ["R19"]}}


def test_prepare_recomputes_only_changed_days(tmp_path):
    _days(tmp_path)
    m4d = tmp_path / "outputs" / "P3_02" / "m4"
    m4d.mkdir(parents=True)
    hr = tmp_path / "outputs" / "FINAL" / "HIGHRATE"
    hr.mkdir(parents=True)
    for d in (108, 109):
        for n in (f"tec_m4_2024{d:03d}.csv.gz", f"veq_m4_2024{d:03d}.csv", f"bias_m4_2024{d:03d}.csv"):
            (m4d / n).write_text("x")
        (hr / f"WTZZ_2024{d:03d}_veqE4.csv.gz").write_text("x")
    said = []
    rf, ch = arccheck.prepare(tmp_path, 2024, range(94, 125), True, said.append)
    assert ch == [109] and json.loads(rf.read_text()) == {"109": {"arcs": ["R19_0002"], "sats": []}}
    assert not (m4d / "veq_m4_2024109.csv").exists() and not (hr / "WTZZ_2024109_veqE4.csv.gz").exists()
    assert (m4d / "veq_m4_2024108.csv").exists() and (hr / "WTZZ_2024108_veqE4.csv.gz").exists()
    log = "\n".join(said)
    assert "CORRUPT ARC DOY 109 R19_0002" in log and "M3 unchanged" in log and "borderline DOY 117 R20" in log
    rf2, ch2 = arccheck.prepare(tmp_path, 2024, range(94, 125), True, said.append)
    assert ch2 == [] and rf2 is not None                          # same removals: nothing recomputed
    rf3, ch3 = arccheck.prepare(tmp_path, 2024, range(94, 125), False, said.append)
    assert rf3 is None and ch3 == [109] and "removal switched off" in said[-2] + said[-3] + said[-1]


def test_m4_wrapper_leaves_other_days_identical_and_drops_the_arc(tmp_path):
    dd = _days(tmp_path)
    calls = {}
    fake = SimpleNamespace(TEC_COLS=("sv", "t", "arc", "el", "az", "levelled", "used", "lat_ipp_p350", "lon_ipp_p350",
                                     "m_mslm", "m_p350"),
                           day_problem=lambda *a: ("ORIGINAL", a),
                           PriorProblem=lambda *a: calls.setdefault("pb", a) and "FILTERED")
    ns = {}
    exec(arccheck.PRELUDE, ns)
    rej = tmp_path / "rej.json"
    rej.write_text(json.dumps({"109": {"arcs": ["R19_0002"], "sats": []}}))
    import os
    os.environ["VTEC_REJECT_ARCS"] = str(rej)
    try:
        assert ns["_vtec_day_problem"](fake, dd, 108, 2024, (1, 2, 3), 20.0)[0] == "ORIGINAL"   # untouched day
        PB, tec, use, t0 = ns["_vtec_day_problem"](fake, dd, 109, 2024, (1, 2, 3), 20.0)
    finally:
        os.environ.pop("VTEC_REJECT_ARCS")
    arc_ids = calls["pb"][2]
    assert "R19_0002" not in set(arc_ids) and "R19_0001" in set(arc_ids) and len(use) == len(tec)
    assert int((~use).sum()) == int((tec.arc_id == "R19_0002").sum())
    src = cells.cell_source("P3_02_validation#1")
    assert src.count(arccheck.CALL[0]) == 1                          # only the daily loop (not the regression gate)
    assert src.count('    PB, tec, use, T0 = m4.day_problem(DAYS_DIR, d, YEAR, REC, OPT["el_mask"])') == 2
    compile(arccheck.PRELUDE + src.replace(*arccheck.CALL), "P3_02_C2", "exec")


def test_new_option_does_not_force_a_recompute():
    cat = registry.load()
    r = Recipe(site="WTZZ", years=[2024], doy_ranges="1-5", steps=[], figures=[])
    fp1, _ = ws.step_fp(cat, r, "P3_02_C2", "d", {}, "src")
    r.step_options["P3_02_C2"] = {"reject_corrupt_arcs": True}
    assert ws.step_fp(cat, r, "P3_02_C2", "d", {}, "src")[0] == fp1
    r.step_options["P3_02_C2"] = {"reject_corrupt_arcs": False}
    assert ws.step_fp(cat, r, "P3_02_C2", "d", {}, "src")[0] != fp1
    assert any(o["name"] == "reject_corrupt_arcs" and o["default"] is True for o in cat.steps["P3_02_C2"].options)


# ------------------------------------------------------------------ day-health table and summary
def _final(tmp, broken=109):
    o = tmp / "WTZZ_2024_DOY001-366" / "outputs"
    fin = o / "FINAL"
    (fin / "HIGHRATE").mkdir(parents=True)
    (o / "P3_02" / "m4").mkdir(parents=True)
    (o / "P3_01").mkdir(parents=True)
    rng = np.random.default_rng(2)
    st, dif = [], []
    days = list(range(100, 116))
    pd.DataFrame({"doy": days, "status": "ok", "message": "", "veq_M3_mean_mslm": 28.0}).to_csv(
        o / "P3_01" / "batch_status.csv", index=False)
    for d in days:
        t = T0 + (d - 1) * 86400 + np.arange(288) * 300
        m3 = 28 + 5 * np.sin(np.arange(288) / 45)
        m4 = m3 + 0.3 if d != broken else 1000 * np.sin(np.arange(288) / 20)
        sd4 = np.full(288, 0.25 if d != broken else 250.0)
        pd.DataFrame({"t_gps": t, "veq_M4_mslm": m4, "sd_M4_mslm": sd4, "veq_M3_mslm": m3, "sd_M3_mslm": 0.3,
                      "veq_M0_mslm": m3 - 1, "in_span": 1}).to_csv(fin / f"WTZZ_2024{d:03d}_veq.csv", index=False)
        te = T0 + (d - 1) * 86400 + np.arange(0, 86400, 30.0)
        pd.DataFrame({"t_gps": te, "veq_E4": 28 + 5 * np.sin(np.arange(2880) / 450) + rng.normal(0, .3, 2880)}).to_csv(
            fin / "HIGHRATE" / f"WTZZ_2024{d:03d}_veqE4.csv.gz", index=False)
        st.append({"doy": d, "status": "ok", "sig_v_G_mslm": 911.6 if d == broken else 0.3,
                   "sig_v_R_mslm": 1230 if d == broken else 0.28})
        for k in range(96):
            v = (1000 * np.sin(k * 3 / 20) if d == broken else 28.0)
            dif.append({"doy": d, "veq": v, "d2": (28 - v) if d == broken else rng.normal(0, .4)})
    pd.DataFrame(st).to_csv(o / "P3_02" / "m4" / "m4_status_2024.csv", index=False)
    pd.DataFrame({"doy": days, "qc_flags": ""}).to_csv(o / "P3_01" / "year_qc_flags.csv", index=False)
    pd.DataFrame({"doy": days, "mean|veq_M4_mslm": 0.9}).to_csv(o / "P3_02" / "validation_daily_2024.csv", index=False)
    (o / "P3_03").mkdir()
    pd.DataFrame(dif).to_csv(o / "P3_03" / "diff_15min_M4_mslm_2024.csv", index=False)
    return o.parent


def test_day_health_judges_every_model(tmp_path):
    per = _final(tmp_path)
    H = dayhealth.table(per)
    h = H.set_index("doy")
    assert not h.loc[109, "M4_ok"] and "outside" in h.loc[109, "M4_why"] and "fit residual G 912" in h.loc[109, "M4_why"]
    assert h.loc[109, "M3_ok"] and not h.loc[109, "E4_ok"] and "unusable M4" in h.loc[109, "E4_why"]
    assert h.drop(109).M4_ok.all() and h.drop(109).E4_ok.all()
    L = dayhealth.lines(H)
    assert L[0].startswith("M4 not usable on 1 day(s) (DOY 109)") and "use M3" in L[0]


def test_summary_names_m4_not_e4_and_the_real_cap(tmp_path):
    per = _final(tmp_path)
    res = {s: "ok" for s in ("P3_01_C2", "P3_02_C2", "P3_03_C1", "P3_03_C5")}
    c = runcheck.products(per, res, registry.load(), n_days=16)
    txt = " ".join(c["problems"])
    assert "M4 not usable on 1 day(s) (DOY 109)" in txt and "E4 (storm-resolving VEq" not in txt
    assert c["score"] <= 84 and "a model is not usable on 1 of 16 product days" in c["cap_reason"]
    box = runcheck.box_text(c)
    assert "capped at 20" not in box and "a model is not usable" in box
    assert (per / "outputs" / "FINAL" / "day_health.csv").exists()
    # E4 itself broken -> still found
    assert "implausible" in runcheck.e4_check(per / "outputs", set()) and runcheck.e4_check(per / "outputs", {109}) == ""


def test_storm_leaves_out_unusable_days(tmp_path):
    per = _final(tmp_path)
    dayhealth.table(per).to_csv(per / "outputs" / "FINAL" / "day_health.csv", index=False)
    bad = storm.health_bad(per)
    assert list(bad) == [109] and "M4 not usable" in bad[109]
    o = storm.StormOptions(storm_date=date(2024, 4, 22), days_before=1, days_after=1, search_days=15)
    cov = storm.coverage(per, "WTZZ", o)
    assert 109 not in cov["quiet_candidates"]
    src = (Path(storm.__file__)).read_text(encoding="utf-8")
    assert "its M4 and E4 are NOT used in this storm analysis" in src
