"""v0.22.11 - negative VTEC at COTE 2014 (GPS only, polar night; v0.22.10 run, score 94). 49 of 365 days had a 5-min VEq M4
minimum below 0, 14 below -5 TECU. User's decision: do NOT clip; flag per epoch and catch the causes:
  B1 prior conflict (DOY 199: VEq normal until 20:30 UT, then -90.7 TECU at the spline edge; prior_z_rms 11.7),
  B2 too few satellites after the corrupt-arc removal (DOY 101: 6, DOY 110: 7 - a broken receiver day),
  a receiver change in the year (NetR9, Nov 2014) that the 31-day window crossed.
Synthetic days shaped like DOY 199 (edge runaway) and DOY 101 (few satellites)."""
import json
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from tests.test_core import PACK
from vtecstudio import arccheck, dayhealth, m4fix, negflag, registry, runcheck
from vtecstudio import workspace as ws
from vtecstudio.recipe import Recipe
from vtecstudio.steps import cells


T0 = (pd.Timestamp("2014-01-01") - pd.Timestamp("1980-01-06")).total_seconds()


# ------------------------------------------------------------------ day health: DOY 199 / DOY 101 shapes
def _cote2014(tmp, days=(101, 180, 199, 200, 201)):
    o = tmp / "COTE_2014_DOY001-365" / "outputs"
    fin = o / "FINAL"
    fin.mkdir(parents=True)
    (o / "P3_02" / "m4").mkdir(parents=True)
    h = np.arange(288) * 5 / 60
    st = []
    for d in days:
        v = 2.5 + 1.5 * np.sin(2 * np.pi * (h - 6) / 24)                # polar night: 1-4 TECU
        sdt = np.full(288, 1.2)
        if d == 180:
            v = v - 2.6                                                  # minimum ~ -1.6: consistent with zero
        if d == 199:                                                     # normal until 20:30 UT, then runaway
            v = np.where(h < 20.5, 1 + 8 * (h / 20.5), 9 - 99.7 * ((h - 20.5) / (23.917 - 20.5)) ** 2)
            sdt = np.full(288, 0.9)
        pd.DataFrame({"t_gps": T0 + (d - 1) * 86400 + np.arange(288) * 300, "in_span": 1, "veq_M4_mslm": v,
                      "sd_M4_mslm": sdt * 0.5, "sdtot_M4_mslm": sdt, "veq_M3_mslm": v + 0.4, "sd_M3_mslm": 0.6,
                      "sdtot_M3_mslm": 2.0, "veq_M0_mslm": np.clip(v, 0, 9)}).to_csv(
            fin / f"COTE_2014{d:03d}_veq.csv", index=False)
        st.append({"doy": d, "status": "ok", "sig_v_G_mslm": 0.4, "prior_z_rms_mslm": 11.7 if d == 199 else 0.8,
                   "n_sats": 6 if d == 101 else 30, "m4_iter_on": 1, "m4_iter": 3 if d == 199 else 0,
                   "m4_iter_dropped": "G16 G27 G29" if d == 199 else ""})
    pd.DataFrame(st).to_csv(o / "P3_02" / "m4" / "m4_status_2014.csv", index=False)
    return o.parent


def test_day_health_doy199_runaway_and_doy101_few_satellites(tmp_path):
    H = dayhealth.table(_cote2014(tmp_path)).set_index("doy")
    w199 = H.loc[199, "M4_why"]
    assert not H.loc[199, "M4_ok"] and "significantly negative" in w199 and "-90.7" in w199
    assert "prior conflict: prior_z_rms 11.7" in w199 and "after leaving out G16 G27 G29" in w199
    assert not H.loc[101, "M4_ok"] and "only 6 satellites" in H.loc[101, "M4_why"]
    assert H.loc[180, "M4_ok"] and H.loc[200, "M4_ok"] and H.loc[201, "M4_ok"]   # -1.6 with sdtot 1.2: zero
    assert H.loc[199, "M0_ok"]                                                    # per-arc M0 was fine
    L = dayhealth.lines(H.reset_index())
    assert L[0].startswith("M4 not usable on 2 day(s) (DOY 101, 199)")


def test_day_health_limit_follows_sdtot():
    v = pd.Series([2.0, -6.0, 3.0])
    assert dayhealth._verdict(v, None, pd.Series([2.5, 2.5, 2.5])) == ""            # -6 > -7.5: consistent
    assert "significantly negative" in dayhealth._verdict(v, None, pd.Series([1.0, 1.0, 1.0]))   # -6 < -5
    assert "outside" in dayhealth._verdict(v, None)                                 # no sdtot: the old fixed rule


def test_summary_caps_and_names_the_bad_days(tmp_path):
    per = _cote2014(tmp_path)
    c = runcheck.products(per, {s: "ok" for s in ("P3_01_C2", "P3_02_C2", "P3_03_C1")}, registry.load(), n_days=5)
    assert any("M4 not usable on 2 day(s) (DOY 101, 199)" in p for p in c["problems"])
    assert c["score"] <= 45                                         # 2 of 5 days > 10 %


# ------------------------------------------------------------------ neg_flag
def test_neg_flag_values_never_clipped_and_readme(tmp_path):
    per = _cote2014(tmp_path)
    fin = per / "outputs" / "FINAL"
    (fin / "README_COTE_2014_VTEC.txt").write_text(
        "HEAD\n\nCOLUMNS - COTE_YYYYDDD_vtec.csv.gz\n  t_gps   s  x\n\nCOLUMNS - COTE_YYYYDDD_veq.csv\n"
        + "".join(f"  {c}   x  y\n" for c in ("t_gps", "in_span", "veq_M4_mslm", "sd_M4_mslm", "sdtot_M4_mslm",
                                             "veq_M3_mslm", "sd_M3_mslm", "sdtot_M3_mslm", "veq_M0_mslm"))
        + "\nPROVENANCE\n  x\n", encoding="utf-8")
    before = pd.read_csv(fin / "COTE_2014199_veq.csv")
    said = []
    S = negflag.apply_veq(fin, "COTE", 2014, [101, 180, 199, 200, 201], said.append)
    Q = pd.read_csv(fin / "COTE_2014199_veq.csv")
    assert np.allclose(Q.veq_M4_mslm, before.veq_M4_mslm, atol=1e-4)            # values unchanged
    assert Q.columns[-1] == "neg_flag" and Q.neg_flag.max() == 2 and Q.neg_flag.iloc[0] == 0
    q180 = pd.read_csv(fin / "COTE_2014180_veq.csv")
    assert set(q180.neg_flag.unique()) == {0, 1}                                 # negative but consistent with zero
    s = S.set_index("doy")
    assert s.loc[199, "epochs_significantly_negative"] > 0 and s.loc[180, "epochs_significantly_negative"] == 0
    assert (fin / "negative_epochs_2014.csv").exists() and "1 of them significantly negative" in " ".join(said)
    # README lists the column exactly once, where the read-back check (P3_03 Cell 2) looks for it
    rd = (fin / "README_COTE_2014_VTEC.txt").read_text()
    cols, on = [], False
    for ln in rd.splitlines():
        if ln.startswith("COLUMNS - ") and "veq" in ln:
            on = True
            continue
        if on:
            if not ln.strip():
                break
            cols.append(ln.split()[0])
    assert cols == list(Q.columns)
    m = (fin / "COTE_2014199_veq.csv").stat().st_mtime_ns
    negflag.apply_veq(fin, "COTE", 2014, [199], said.append)                     # idempotent: not rewritten
    assert (fin / "COTE_2014199_veq.csv").stat().st_mtime_ns == m and rd.count("neg_flag") == 1
    assert "significantly negative" in negflag.summary_line(per / "outputs")


def test_neg_flag_e4(tmp_path):
    hr = tmp_path / "HIGHRATE"
    hr.mkdir()
    pd.DataFrame({"t_gps": np.arange(4) * 30.0, "veq_E4": [1.0, -1.0, -9.0, np.nan], "sdtot_E4": 1.3}).to_csv(
        hr / "COTE_2014199_veqE4.csv.gz", index=False)
    assert negflag.apply_e4(tmp_path, "COTE", 2014, [199], lambda m: None) == 1
    E = pd.read_csv(hr / "COTE_2014199_veqE4.csv.gz")
    assert list(E.neg_flag) == [0, 1, 2, 0] and np.isnan(E.veq_E4.iloc[3])


# ------------------------------------------------------------------ iterative M4 (synthetic DOY 199 conflict)
class _PB:
    def __init__(self, sats):
        self.SATS, self.nS, self.NR = list(sats), len(sats), 100

    def geometry(self, k):
        return k


def _fake_m4(conflict=("G16", "G27"), helpless=False):
    def fit_day(PB, geos, refs, cfg):
        # each conflicting satellite pulls every other bias off its prior; leaving it out removes its pull
        pull = sum(1 for s in conflict if s in PB.SATS)
        rows = []
        for s in PB.SATS:
            off = (8.0 if s in conflict else 0.0) + (0.0 if helpless else 1.5 * pull) + 0.3
            rows.append({"sv": s, "b_ref_mslm": 0.0, "sd_ref_mslm": 0.5, "b_M4_mslm": off * 0.5})
        if helpless:                                        # leaving a satellite out never lowers the conflict
            for r in rows:
                r["b_M4_mslm"] = 4.0 + 0.1 * (30 - PB.nS)
        return {"mslm": {}, "p350": {}}, pd.DataFrame({"t": [0.0]}), pd.DataFrame(rows)
    return SimpleNamespace(fit_day=fit_day)


def _prelude():
    ns = {}
    exec(arccheck.PRELUDE + m4fix.PRELUDE, ns)
    return ns


def test_iterative_m4_leaves_out_the_conflicting_satellites(tmp_path, monkeypatch):
    monkeypatch.setenv("VTEC_M4_ITER", "1")
    ns = _prelude()
    sats = [f"G{k:02d}" for k in range(1, 31)]
    dp = lambda drop: (_PB([s for s in sats if s not in drop]), None, None, 0)
    out = ns["_vtec_m4_fit"](_fake_m4(), SimpleNamespace(CFG_M3=None), None, 199, 2014, None, 10.0, {}, tmp_path,
                             day_problem=dp)
    info = out[-1]
    assert info["m4_iter_on"] == 1 and info["m4_iter_dropped"] == "G16 G27" and info["m4_iter"] == 2
    assert info["prior_z_rms_first_mslm"] > 2 and ns["_vtec_prior_z"](out[6])[0] < 2
    I = pd.read_csv(tmp_path / "m4_iter_2014.csv")
    assert list(I.sv) == ["G16", "G27"] and I.kept.all() and (I.z_rms_after < I.z_rms_before).all()


def test_iterative_m4_undoes_a_useless_step_and_respects_limits(tmp_path, monkeypatch):
    monkeypatch.setenv("VTEC_M4_ITER", "1")
    ns = _prelude()
    sats = [f"G{k:02d}" for k in range(1, 31)]
    dp = lambda drop: (_PB([s for s in sats if s not in drop]), None, None, 0)
    info = ns["_vtec_m4_fit"](_fake_m4(helpless=True), SimpleNamespace(CFG_M3=None), None, 5, 2014, None, 10.0, {},
                              tmp_path, day_problem=dp)[-1]
    assert info["m4_iter"] == 0 and info["m4_iter_dropped"] == ""
    assert pd.read_csv(tmp_path / "m4_iter_2014.csv").kept.tolist() == [False]
    # DOY 101 shape: only 6 satellites - never below the minimum, nothing left out
    few = [f"G{k:02d}" for k in (1, 3, 16, 22, 27, 31)]
    dp6 = lambda drop: (_PB([s for s in few if s not in drop]), None, None, 0)
    info = ns["_vtec_m4_fit"](_fake_m4(), SimpleNamespace(CFG_M3=None), None, 101, 2014, None, 10.0, {}, tmp_path,
                              day_problem=dp6)[-1]
    assert info["m4_iter"] == 0
    monkeypatch.setenv("VTEC_M4_ITER", "0")                                    # switched off: one plain fit
    info = ns["_vtec_m4_fit"](_fake_m4(), SimpleNamespace(CFG_M3=None), None, 199, 2014, None, 10.0, {}, None,
                              day_problem=dp)[-1]
    assert info == {"m4_iter_on": 0, "prior_z_rms_first_mslm": pytest.approx(info["prior_z_rms_first_mslm"])} \
        and "m4_iter" not in info


def test_m4_cell_adapted_and_compiles():
    src = cells.cell_source("P3_02_validation#1")
    code = m4fix.adapt(src.replace(*arccheck.CALL))
    # v0.22.15: the step-bounded window is applied inside _vtec_ref_table (test_v02215 checks the bound)
    assert code.count("_vtec_m4_fit(") == 1 and "_vtec_ref_table(m4, BI, col, d" in code and "st.update(_vit)" in code
    compile(arccheck.PRELUDE + m4fix.PRELUDE + code, "P3_02_C2", "exec")


def test_window_does_not_cross_a_step(monkeypatch):
    monkeypatch.setenv("VTEC_M4_STEPS", "[300]")
    ns = _prelude()
    ref = list(range(280, 321))
    assert ns["_vtec_ref_days"](ref, 305) == list(range(300, 321))
    assert ns["_vtec_ref_days"](ref, 299) == list(range(280, 300))


# ------------------------------------------------------------------ receiver-bias steps
def _levels(step_at=300, size=94.0, noise=3.0, seed=1, outliers=True):
    rng = np.random.default_rng(seed)
    d = np.arange(1, 366)
    x = 6 * np.sin(2 * np.pi * d / 365) + rng.normal(0, noise, d.size) + np.where(d >= step_at, size, 0.0)
    if outliers:                                                     # DOY 101 / 110: broken receiver days
        x[100], x[109] = x[100] + 300, x[109] - 1000
    return pd.Series(x, index=d)


def test_receiver_step_found_and_ramps_ignored():
    S = m4fix.detect_steps(_levels())
    assert len(S) == 1 and abs(int(S.doy[0]) - 300) <= 1 and 80 < S.step[0] < 110
    assert len(m4fix.detect_steps(_levels(size=0.0))) == 0                         # seasonal + broken days: none
    d = np.arange(1, 366)
    ramp = pd.Series(np.clip((d - 150) / 60, 0, 1) * 20 + np.random.default_rng(3).normal(0, 0.5, d.size), index=d)
    assert len(m4fix.detect_steps(ramp)) == 0                                      # a 60-day drift is no step
    calm = pd.Series(2 * np.sin(2 * np.pi * d / 365) + np.random.default_rng(4).normal(0, 0.1, d.size), index=d)
    assert len(m4fix.detect_steps(calm)) == 0                                      # WTZZ-like low noise
    assert m4fix.manual_steps("2014-11-05, 2014-312; 40 2015-01-01", 2014) == [40, 309, 312]


def _bias_days(tmp, step_at=300):
    dd = tmp / "outputs" / "P3_01" / "days"
    dd.mkdir(parents=True)
    L = _levels(step_at)
    rng = np.random.default_rng(7)
    for d in range(1, 366):
        pd.DataFrame({"sv": [f"G{k:02d}" for k in range(1, 9)],
                      "b_M3_mslm": [-100 + 10 * k + L[d] + rng.normal(0, 0.3) for k in range(1, 9)]}).to_csv(
            dd / f"bias_2014{d:03d}.csv", index=False)
    return dd


def test_prepare_redoes_only_the_days_that_change(tmp_path):
    _bias_days(tmp_path)
    m4d = tmp_path / "outputs" / "P3_02" / "m4"
    m4d.mkdir(parents=True)
    for d in (150, 199, 290, 310, 340):
        for f in (f"tec_m4_2014{d:03d}.csv.gz", f"veq_m4_2014{d:03d}.csv", f"bias_m4_2014{d:03d}.csv"):
            (m4d / f).write_text("x")
    pd.DataFrame({"doy": [150, 199, 290, 310, 340], "status": "ok", "prior_z_rms_mslm": [0.7, 11.7, 0.8, 0.9, 2.5],
                  "n_sats": 30}).to_csv(m4d / "m4_status_2014.csv", index=False)
    said = []
    opts = {"m4_iterate": True, "rx_step_detect": True, "rx_step_dates": ""}
    env = m4fix.prepare(tmp_path, 2014, range(1, 366), opts, said.append)
    assert json.loads(env["VTEC_M4_STEPS"]) and abs(json.loads(env["VTEC_M4_STEPS"])[0] - 300) <= 1
    gone = {d for d in (150, 199, 290, 310, 340) if not (m4d / f"veq_m4_2014{d:03d}.csv").exists()}
    assert gone == {199, 290, 310, 340}         # conflicts (199, 340) and within 15 days of the new step (290, 310)
    assert (m4d / "rx_steps_2014.csv").exists() and "receiver-bias steps" in said[0]
    # second run: the status now says 'iterated' and the step is known -> nothing to redo
    for d in gone:
        (m4d / f"veq_m4_2014{d:03d}.csv").write_text("x")
    S = pd.read_csv(m4d / "m4_status_2014.csv").assign(m4_iter_on=1)
    S.to_csv(m4d / "m4_status_2014.csv", index=False)
    m4fix.prepare(tmp_path, 2014, range(1, 366), opts, said.append)
    assert all((m4d / f"veq_m4_2014{d:03d}.csv").exists() for d in (150, 199, 290, 310, 340))
    # corrupt-arc check with the step: no satellite near the step is called corrupt
    F = arccheck.find(tmp_path / "outputs" / "P3_01" / "days", 2014, range(285, 316), [300])
    assert not len(F[F.action == "remove"])


def test_new_options_do_not_force_a_recompute():
    cat = registry.load()
    r = Recipe(site="COTE", years=[2014], doy_ranges="1-5", steps=[], figures=[])
    for sid, opts in (("P3_02_C2", {"m4_iterate": True, "rx_step_detect": True, "rx_step_dates": ""}),
                      ("P3_03_S", {"clip_zero": False}), ("P3_03_T", {"clip_zero": False})):
        fp1, _ = ws.step_fp(cat, r, sid, "d", {}, "src")
        r.step_options[sid] = opts
        assert ws.step_fp(cat, r, sid, "d", {}, "src")[0] == fp1, sid
        names = {o["name"] for o in cat.steps[sid].options}
        assert set(opts) <= names


# ------------------------------------------------------------------ figures and single files: clip only for display
def test_figures_mark_negative_and_clip_only_for_display(tmp_path):
    from tests.test_single import ctx_for
    from tests.test_storm import make_product
    per = tmp_path / "out" / "COTE_2024_DOY066-070"
    make_product(per, range(66, 71), storm_doy=68)
    fin = per / "outputs" / "FINAL"
    for d in range(66, 71):
        q = pd.read_csv(fin / f"COTE_2024{d:03d}_veq.csv")
        if d == 69:
            q["veq_M4_mslm"] = q.veq_M4_mslm - 25.0                             # deep negative day
        q["sdtot_M4_mslm"] = 1.3
        q.to_csv(fin / f"COTE_2024{d:03d}_veq.csv", index=False)
    ctx = ctx_for(tmp_path, ["P3_03_T", "P3_03_S"], figures=["FT1", "FT3"],
                  step_options={"P3_03_T": {"clip_zero": True}, "P3_03_S": {"clip_zero": True, "satellites": "none"}})
    cat = registry.load()
    cat.steps["P3_03_T"].run(ctx)
    cat.steps["P3_03_S"].run(ctx)
    figs = sorted(p.name for p in (per / "outputs" / "FIGURES").glob("FT*.jpg"))
    assert any(n.startswith("FT1_") for n in figs) and any(n.startswith("FT3_") for n in figs)
    Q = pd.read_csv(fin / "SINGLE" / "COTE_2024_DOY066-070_veq_all_models.csv")
    assert Q.veq_M4_mslm.min() >= 0                                             # clipped copy
    assert pd.read_csv(fin / "COTE_2024069_veq.csv").veq_M4_mslm.min() < -5      # the product is never clipped
    assert "CLIPPED" in (fin / "SINGLE" / "README_SINGLE.txt").read_text()
    assert any("clip_zero" in ln for ln in ctx._log)


# ------------------------------------------------------------------ the real M4 on the real DOY 077 day
@pytest.mark.skipif(not (PACK / "cote0770.24d.gz").exists(), reason="real DOY 077 test pack not available")
def test_iterative_m4_on_a_real_day(tmp_path, monkeypatch):
    import subprocess
    import sys
    import time
    from vtecstudio import legacy, runner
    here = Path(__file__).parent
    for args in ([here / "make_doy077.py", PACK, tmp_path / "data", tmp_path / "nav"],
                 [here / "make_gim.py", tmp_path / "data", 76, 77, 78]):
        subprocess.run([sys.executable] + [str(a) for a in args], check=True, capture_output=True)
    cat = registry.load()
    r = Recipe(years=[2024], doy_ranges="77", data_root=str(tmp_path / "data"), output_root=str(tmp_path / "out"),
               models=["M3", "M4"], geometries=["mslm"], figures=[], steps=["P3_01_C2"],
               step_options={"P1_05": {"nav_folder": str(tmp_path / "nav")}, "P3_01_C2": {"systems": "GR"}})
    st = runner.start(r, cat, registry.resolve(cat, r.steps, r.models), runner.RunState())
    for _ in range(900):
        if st.done:
            break
        time.sleep(0.2)
    dd = tmp_path / "out" / "_cache" / "COTE_2024" / "P3_01" / "days"
    if not dd.exists():
        dd = next((tmp_path / "out").rglob("P3_01/days"))
    sys.path.insert(0, str(legacy.SRC))
    import calib
    import m4
    import gimcmp
    obs = sorted((tmp_path / "data").rglob("*077*.24[dDoO]*"))
    rec = gimcmp.rec_xyz(obs[0])
    b3 = pd.read_csv(dd / "bias_2024077.csv").set_index("sv")
    # prior = the day's own M3 bias (sd 1) - except G03, whose prior is 60 TECU off: a DOY 199-like conflict
    refs = {}
    for gk in ("mslm", "p350"):
        R = pd.DataFrame({"ref": b3[f"b_M3_{gk}"], "n_ref": 31, "n_window": 31, "rsd_ref": 1.0, "sd_ref": 1.0})
        R.loc["G03", "ref"] += 60.0
        refs[gk] = R
    monkeypatch.setenv("VTEC_M4_ITER", "1")
    monkeypatch.delenv("VTEC_REJECT_ARCS", raising=False)
    ns = _prelude()
    out = ns["_vtec_m4_fit"](m4, calib, dd, 77, 2024, rec, 10.0, refs, tmp_path)
    info = out[-1]
    assert info["prior_z_rms_first_mslm"] > 2 and info["m4_iter_dropped"].split()[0] == "G03"
    assert ns["_vtec_prior_z"](out[6])[0] < info["prior_z_rms_first_mslm"] / 3
    assert "G03" not in set(out[0].SATS) and np.isfinite(out[5].veq_M4_mslm).mean() > 0.9
    assert pd.read_csv(tmp_path / "m4_iter_2024.csv").sv.tolist() == ["G03"]
