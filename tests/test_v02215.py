"""v0.22.15 - KIR0 2024 (Kiruna, auroral zone, GPS+GLONASS; v0.22.10 run, score 84). P3_01 flagged 112 days, almost
every day from 30 Sep to 7 Nov (GPS-vs-GLONASS level offsets). M4 takes a satellite's prior only from >= 10 UNFLAGGED
days in DOY +-15, so in October every satellite was free and M4 was silently identical to M3 for 29 days (DOY 282-312:
'M4 - M3 bias level +-0.00'); DOY 304 / 309 went to VEq -10 / -8 TECU. Nothing reported the 27 other days.
N11a: where the priors came from is written per day and per satellite; a day without a bias reference is a problem
in the summary and caps the score. N11b: a satellite without a prior in +-15 days takes it from +-30, then +-45 days
(same rule otherwise; never across a receiver step). Quiet days are unchanged. User: "the reality of the station
must not be ignored or removed by any model" - only the bias reference comes from more days."""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from vtecstudio import arccheck, dayhealth, m4fix, registry, runcheck
from vtecstudio import workspace as ws
from vtecstudio.recipe import Recipe
from vtecstudio.steps import cells

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "legacy" / "src"))
import m4 as legacy_m4                                         # noqa: E402 - the original estimator's ref_table

T0 = (pd.Timestamp("2024-01-01") - pd.Timestamp("1980-01-06")).total_seconds()
SATS = [f"G{k:02d}" for k in range(1, 21)] + [f"R{k:02d}" for k in range(1, 15)]
FLAGGED = set(range(273, 313)) - {274, 277, 281, 284, 291, 296, 301} | {315, 318, 320, 330, 331}   # KIR0-like autumn


def _prelude(monkeypatch, widen="[30, 45]", steps="[]"):
    monkeypatch.setenv("VTEC_M4_WIDEN", widen)
    monkeypatch.setenv("VTEC_M4_STEPS", steps)
    ns = {}
    exec(arccheck.PRELUDE + m4fix.PRELUDE, ns)
    return ns


def _bi(seed=3):
    rng = np.random.default_rng(seed)
    rows = [{"doy": d, "sv": s, "b_M3_mslm": 3.0 * k + rng.normal(0, 1.0)}
            for d in range(1, 367) for k, s in enumerate(SATS)]
    return pd.DataFrame(rows)


REF = [d for d in range(1, 367) if d not in FLAGGED]


# ------------------------------------------------------------------ N11b: the wider reference window
def test_kir0_october_gets_a_reference_from_the_wider_window(monkeypatch):
    ns = _prelude(monkeypatch)
    BI = _bi()
    narrow = legacy_m4.ref_table(BI, "b_M3_mslm", 304, 15, REF, 3.0, 10, 0.2, True)
    assert narrow.ref.isna().all()                                   # v0.22.10: every satellite free -> M4 = M3
    R = ns["_vtec_ref_table"](legacy_m4, BI, "b_M3_mslm", 304, 15, REF, 3.0, 10, 0.2, True)
    assert R.ref.notna().all() and set(R.ref_half) <= {30.0, 45.0}
    assert (R.n_ref >= 10).all() and (R.sd_ref >= 0.2).all()       # same rule: >= 10 days, sd floor
    k = {s: i for i, s in enumerate(SATS)}
    assert all(abs(R.ref[s] - 3.0 * k[s]) < 1.0 for s in R.index)    # the station's own long-run bias, not a guess


def test_quiet_day_is_unchanged(monkeypatch):
    ns = _prelude(monkeypatch)
    BI = _bi()
    a = legacy_m4.ref_table(BI, "b_M3_mslm", 150, 15, REF, 3.0, 10, 0.2, True)
    b = ns["_vtec_ref_table"](legacy_m4, BI, "b_M3_mslm", 150, 15, REF, 3.0, 10, 0.2, True)
    pd.testing.assert_frame_equal(a, b.drop(columns="ref_half"))    # identical priors where +-15 days suffice
    assert (b.ref_half == 15).all()


def test_switched_off_is_the_old_rule(monkeypatch):
    ns = _prelude(monkeypatch, widen="[]")
    BI = _bi()
    a = legacy_m4.ref_table(BI, "b_M3_mslm", 304, 15, REF, 3.0, 10, 0.2, True)
    b = ns["_vtec_ref_table"](legacy_m4, BI, "b_M3_mslm", 304, 15, REF, 3.0, 10, 0.2, True)
    pd.testing.assert_frame_equal(a, b.drop(columns="ref_half"))
    assert b.ref_half.isna().all()


def test_wider_window_never_crosses_a_receiver_step(monkeypatch):
    ns = _prelude(monkeypatch, steps="[300]")
    BI = _bi()
    BI.loc[BI.doy >= 300, "b_M3_mslm"] += 50.0                     # receiver change: +50 TECU from DOY 300
    R = ns["_vtec_ref_table"](legacy_m4, BI, "b_M3_mslm", 304, 15, REF, 3.0, 10, 0.2, True)
    k = {s: i for i, s in enumerate(SATS)}
    ok = R.ref.notna()
    assert ok.any() and all(abs(R.ref[s] - (3.0 * k[s] + 50)) < 1.0 for s in R.index[ok])   # only after the step


def test_satellite_new_in_the_window_is_added(monkeypatch):
    ns = _prelude(monkeypatch)
    BI = _bi()
    BI = BI[~((BI.sv == "R14") & (BI.doy.between(274, 334)))]      # absent from the whole +-30 window
    R = ns["_vtec_ref_table"](legacy_m4, BI, "b_M3_mslm", 304, 15, REF, 3.0, 10, 0.2, True)
    assert "R14" in R.index and np.isfinite(R.loc["R14", "ref"]) and R.loc["R14", "ref_half"] == 45.0


def test_info_per_day_and_per_satellite(monkeypatch):
    ns = _prelude(monkeypatch)
    BI = _bi()
    R = ns["_vtec_ref_table"](legacy_m4, BI, "b_M3_mslm", 304, 15, REF, 3.0, 10, 0.2, True)
    bias = pd.DataFrame({"sv": SATS})
    info = ns["_vtec_ref_info"]({"mslm": R, "p350": R}, SATS, bias)
    assert info["ref_widen_on"] == 1 and info["n_prior_mslm"] == len(SATS)
    assert info["n_prior_wide_mslm"] == len(SATS) and info["ref_half_max_mslm"] in (30.0, 45.0)
    assert bias.ref_half_mslm.notna().all() and "ref_half_p350" in bias


def test_m4_fit_writes_the_reference_into_status(monkeypatch, tmp_path):
    ns = _prelude(monkeypatch)
    monkeypatch.setenv("VTEC_M4_ITER", "1")
    BI = _bi()
    refs = {gk: ns["_vtec_ref_table"](legacy_m4, BI, "b_M3_mslm", 304, 15, REF, 3.0, 10, 0.2, True)
            for gk in ("mslm", "p350")}

    class PB:
        SATS, nS = SATS, len(SATS)

        def geometry(self, k):
            return k

    def fit_day(pb, geos, refs_, cfg):
        b = pd.DataFrame({"sv": SATS, "b_ref_mslm": refs_["mslm"].ref.reindex(SATS).to_numpy(),
                          "sd_ref_mslm": refs_["mslm"].sd_ref.reindex(SATS).to_numpy()})
        b["b_M4_mslm"] = b.b_ref_mslm + 0.1
        return {}, pd.DataFrame({"t": [0.0]}), b
    out = ns["_vtec_m4_fit"](SimpleNamespace(fit_day=fit_day), SimpleNamespace(CFG_M3=None), None, 304, 2024, None,
                             20.0, refs, tmp_path, day_problem=lambda drop: (PB(), None, None, 0))
    info, bias = out[-1], out[6]
    assert info["n_prior_mslm"] == len(SATS) and info["n_prior_wide_mslm"] == len(SATS)
    assert "ref_half_mslm" in bias and info["m4_iter"] == 0          # no conflict: nothing left out


def test_cell_adapted_and_compiles():
    src = cells.cell_source("P3_02_validation#1")
    code = m4fix.adapt(src.replace(*arccheck.CALL))
    assert code.count("_vtec_ref_table(m4, BI, col, d, OPT[\"half_window\"], REF_DAYS, ") == 1
    assert "m4.ref_table(BI, col, d" not in code
    compile(arccheck.PRELUDE + m4fix.PRELUDE + code, "P3_02_C2", "exec")


# ------------------------------------------------------------------ only the days that change are recomputed
def test_prepare_redoes_days_without_prior_once(tmp_path):
    m4d = tmp_path / "outputs" / "P3_02" / "m4"
    m4d.mkdir(parents=True)
    (tmp_path / "outputs" / "P3_01" / "days").mkdir(parents=True)
    days = (150, 304, 309)
    for d in days:
        (m4d / f"veq_m4_2024{d:03d}.csv").write_text("x")
    pd.DataFrame({"doy": days, "status": "ok", "prior_z_rms_mslm": np.nan, "n_sats": 34,
                  "n_free_mslm": [0, 34, 34], "m4_iter_on": 1}).to_csv(m4d / "m4_status_2024.csv", index=False)
    said = []
    opts = {"m4_iterate": True, "rx_step_detect": False, "rx_step_dates": "", "m4_ref_widen": True}
    env = m4fix.prepare(tmp_path, 2024, range(1, 367), opts, said.append)
    assert json.loads(env["VTEC_M4_WIDEN"]) == [30, 45]
    gone = {d for d in days if not (m4d / f"veq_m4_2024{d:03d}.csv").exists()}
    assert gone == {304, 309} and any("without a bias prior" in s for s in said)
    for d in gone:                                                    # done with the wider window: not again
        (m4d / f"veq_m4_2024{d:03d}.csv").write_text("x")
    S = pd.read_csv(m4d / "m4_status_2024.csv").assign(ref_widen_on=1, n_prior_wide_mslm=[0, 34, 34])
    S.to_csv(m4d / "m4_status_2024.csv", index=False)
    m4fix.prepare(tmp_path, 2024, range(1, 367), opts, said.append)
    assert all((m4d / f"veq_m4_2024{d:03d}.csv").exists() for d in days)
    env = m4fix.prepare(tmp_path, 2024, range(1, 367), {**opts, "m4_ref_widen": False}, said.append)
    assert json.loads(env["VTEC_M4_WIDEN"]) == []                    # switched off: the widened days are redone
    assert {d for d in days if not (m4d / f"veq_m4_2024{d:03d}.csv").exists()} == {304, 309}


def test_new_option_does_not_force_a_recompute():
    cat = registry.load()
    r = Recipe(site="KIR0", years=[2024], doy_ranges="1-5", steps=[], figures=[])
    fp1, _ = ws.step_fp(cat, r, "P3_02_C2", "d", {}, "src")
    r.step_options["P3_02_C2"] = {"m4_ref_widen": True}
    assert ws.step_fp(cat, r, "P3_02_C2", "d", {}, "src")[0] == fp1
    assert "m4_ref_widen" in {o["name"] for o in cat.steps["P3_02_C2"].options}


# ------------------------------------------------------------------ N11a: reported and counted
def _kir0(tmp, status_cols="new"):
    o = tmp / "KIR0_2024_DOY001-366" / "outputs"
    fin = o / "FINAL"
    fin.mkdir(parents=True)
    (o / "P3_02" / "m4").mkdir(parents=True)
    h = np.arange(288) * 5 / 60
    st = []
    for d in (150, 290, 300, 304):
        v = 15 + 10 * np.sin(2 * np.pi * (h - 6) / 24)
        pd.DataFrame({"t_gps": T0 + (d - 1) * 86400 + np.arange(288) * 300, "in_span": 1, "veq_M4_mslm": v,
                      "sd_M4_mslm": 0.3, "sdtot_M4_mslm": 0.8, "veq_M3_mslm": v, "sd_M3_mslm": 0.4,
                      "sdtot_M3_mslm": 2.0, "veq_M0_mslm": v}).to_csv(fin / f"KIR0_2024{d:03d}_veq.csv", index=False)
        r = {"doy": d, "status": "ok", "sig_v_G_mslm": 0.4, "prior_z_rms_mslm": 0.8, "n_sats": 34,
             "n_free_mslm": {150: 1, 290: 0, 300: 34, 304: 34}[d]}
        if status_cols == "new":
            r.update(ref_widen_on=1, n_prior_mslm=34 - r["n_free_mslm"], n_prior_wide_mslm={290: 30}.get(d, 0),
                     ref_half_max_mslm={150: 15.0, 290: 30.0, 300: np.nan, 304: np.nan}[d])
        st.append(r)
    pd.DataFrame(st).to_csv(o / "P3_02" / "m4" / "m4_status_2024.csv", index=False)
    return o.parent


def test_day_health_says_where_the_reference_came_from(tmp_path):
    H = dayhealth.table(_kir0(tmp_path)).set_index("doy")
    assert H.loc[150, "M4_ref"].startswith("31-day window; 1 of 34")
    assert H.loc[290, "M4_ref"].startswith("wider window: 30 of 34")
    assert H.loc[304, "M4_ref"].startswith("no bias reference") and "M4 = the free M3" in H.loc[304, "M4_ref"]
    assert H.loc[304, "M4_ok"]                                       # the values are the station's own: not removed
    P, N = dayhealth.ref_lines(H.reset_index())
    assert P and P[0].startswith("M4 had no bias reference on 2 day(s) (DOY 300, 304)")
    assert N and "wider window" in N[0] and "DOY 290" in N[0]


def test_old_status_files_are_read_too(tmp_path):
    H = dayhealth.table(_kir0(tmp_path, status_cols="old")).set_index("doy")   # v0.22.10 KIR0 m4_status
    assert H.loc[304, "M4_ref"].startswith("no bias reference") and H.loc[150, "M4_prior_share"] > 0.9


def test_summary_counts_days_without_reference(tmp_path):
    per = _kir0(tmp_path)
    c = runcheck.products(per, {s: "ok" for s in ("P3_01_C2", "P3_02_C2", "P3_03_C1")}, registry.load(), n_days=40)   # a long period (v0.22.24: < 10 days = short)
    assert any(p.startswith("M4 had no bias reference on 2 day(s)") for p in c["problems"])
    assert c["score"] <= 74                                          # 2 of 4 days > 10 %
    assert any("wider window" in n for n in c["notes"])
