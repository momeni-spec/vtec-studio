"""v0.22.8 - from the WTZZ 2024 run (score 74 -> expected ~95 after v0.22.7):
1. a start-of-day gap was labelled '24:00-11:30 (-750 min)' (DOY 114);
2. P3_02 Cell 1 verdict MIXED: one corrupt arc (R19 DOY 109, b_M3 -176768) in the MEAN common level -> Pearson r -0.04
   (Spearman -0.84); P3_04 GLONASS M3 receiver DCB +11 / sd 211 ns from the same satellite-day;
3. Start page 'Go to its steps' opened 6 Results when every step was done;
4. GPS - UTC was 18 s for every year (2014: 16 s)."""
import json
from datetime import date, datetime
from types import SimpleNamespace

import numpy as np
import pandas as pd

from vtecstudio import figio, gaps, timescale
from vtecstudio.steps import cells

GPS0 = datetime(1980, 1, 6)


def _t0(y, doy):
    return (datetime(y, 1, 1) - GPS0).total_seconds() + (doy - 1) * 86400.0


# ------------------------------------------------------------------ 1. gap label
def test_start_of_day_gap_label():
    t = _t0(2024, 114) + np.arange(288) * 300.0           # 5-min grid 00:00 ... 23:55 GPST
    span = np.ones(288, int)
    span[:138] = 0                                         # 00:00 - 11:30 not supported by data
    g = gaps.span_gaps(pd.DataFrame({"t_gps": t, "in_span": span}))
    assert len(g) == 1
    a, b = g[0]
    assert a == 0.0 and abs(b - 11.5) < 0.01
    txt = gaps.fmt_gaps(g)
    assert txt.startswith("00:00-11:30") and "-" not in txt.split("(")[1] and "24:00" not in txt


def test_end_of_day_gap_label():
    t = _t0(2024, 114) + np.arange(288) * 300.0
    span = np.ones(288, int)
    span[-12:] = 0                                         # 23:00 - 24:00
    (a, b), = gaps.span_gaps(pd.DataFrame({"t_gps": t, "in_span": span}))
    assert 22.9 < a < 23.0 and b <= 24.0 and b - a > 0


# ------------------------------------------------------------------ 4. leap seconds of the date
def test_leap_table():
    assert timescale.leap_at(date(2014, 6, 1)) == 16
    assert timescale.leap_at(date(2015, 7, 1)) == 17
    assert timescale.leap_at(date(2024, 5, 11)) == 18
    assert timescale.leap_at(date(2003, 10, 29)) == 13
    assert timescale.leap_gps(_t0(2014, 100)) == 16.0
    v = timescale.leap_gps(np.array([_t0(2014, 100), _t0(2024, 100)]))
    assert list(v) == [16.0, 18.0]
    from vtecstudio import globalprod
    assert globalprod.leap_seconds(date(2014, 1, 1)) == 16       # old name kept


def test_range_and_single_files_use_date_leap():
    rng = (datetime(2014, 3, 1, 12), datetime(2014, 3, 2))
    a, _ = figio.range_tgps(rng)
    assert a == (rng[0] - GPS0).total_seconds() + 16
    from vtecstudio.steps import p_single
    df = pd.DataFrame({"t_gps": [_t0(2014, 60) + 12 * 3600.0, _t0(2024, 60) + 12 * 3600.0]})
    out = p_single.time_columns(df, "UTC")
    assert list(out.time_utc) == ["2014-03-01 11:59:44", "2024-02-29 11:59:42"]


def test_storm_utc_per_date():
    from vtecstudio import storm
    u = storm.utc(pd.Series([_t0(2014, 1), _t0(2024, 1)]))
    assert str(u.iloc[0]) == "2013-12-31 23:59:44" and str(u.iloc[1]) == "2023-12-31 23:59:42"


def test_local_times_prelude_uses_date_leap():
    import sys
    from vtecstudio import legacy
    sys.path.insert(0, str(legacy.SRC))
    import geom
    t = np.array([_t0(2014, 60) + 43200.0])
    coeffs = geom.dipole_coeffs(pd.Timestamp("2014-03-01"))[0]
    want = geom.local_times(t, np.array([10.0]), np.array([80.0]), coeffs, 16.0)
    try:
        exec(cells.LEAP_PRELUDE, {})
        got = geom.local_times(t, np.array([10.0]), np.array([80.0]), coeffs)          # no leap given
        assert np.allclose(got[0], want[0]) and np.allclose(got[1], want[1])
        given = geom.local_times(t, np.array([10.0]), np.array([80.0]), coeffs, 18.0)  # a value given is kept
        assert not np.allclose(given[0], want[0])
    finally:
        if getattr(geom, "_vtec_leap", False):
            import importlib
            importlib.reload(geom)


# ------------------------------------------------------------------ 2. corrupt satellite-days in the level test
def test_c1_adaptation_matches_the_cell():
    code = cells.cell_source("P3_02_validation#0")
    assert code.count(cells.C1_LEVEL[0]) == 1 and code.count(cells.C1_RUSE[0]) == 1
    assert "P3_02_C1" in cells.ADAPT_REV                       # recomputed once on existing periods


def test_c1_drop_and_spearman(tmp_path, monkeypatch):
    notes = []
    ns = {"log": SimpleNamespace(note=lambda m, *a: notes.append(m))}
    exec(cells.C1_PRELUDE, ns)
    rng = np.random.default_rng(1)
    rows = []
    for d in range(1, 61):
        for s in ("G01", "G02", "R19", "R20"):
            rows.append({"doy": d, "sv": s, "b_M3_mslm": 10 + rng.normal(0, 0.3)})
    SB = pd.DataFrame(rows)
    SB.loc[(SB.doy == 30) & (SB.sv == "R19"), "b_M3_mslm"] = -176768.0
    f = tmp_path / "drop.json"
    f.write_text(json.dumps({"30": ["R19"]}))
    monkeypatch.setenv("VTEC_C1_DROP", str(f))
    out = ns["_vtec_drop_corrupt"](SB)
    assert len(out) == len(SB) - 1 and out.b_M3_mslm.min() > -100
    assert notes and "DOY 030 R19" in notes[-1]
    monkeypatch.setenv("VTEC_C1_DROP", "")
    assert len(ns["_vtec_drop_corrupt"](SB)) == len(SB)
    # Pearson driven by one outlier, Spearman clear -> Spearman decides
    assert ns["_vtec_r_check"](-0.04, pd.Series({"r": -0.04, "spearman": -0.84})) == -0.84
    assert ns["_vtec_r_check"](-0.70, pd.Series({"r": -0.70, "spearman": -0.75})) == -0.70


def test_c1_corrupt_file(tmp_path, monkeypatch):
    from vtecstudio import arccheck
    F = pd.DataFrame([{"doy": 109, "sv": "R19", "arc_id": "R19_0007", "action": "remove", "rule": "bias", "detail": ""},
                      {"doy": 109, "sv": "R19", "arc_id": "R19_0008", "action": "remove", "rule": "bias", "detail": ""},
                      {"doy": 12, "sv": "R22", "arc_id": "", "action": "report", "rule": "borderline", "detail": ""}])
    monkeypatch.setattr(arccheck, "find", lambda *a, **k: F)
    logs = []
    ctx = SimpleNamespace(options=lambda sid: {"reject_corrupt_arcs": True}, log=logs.append,
                          recipe=SimpleNamespace(dates=lambda: [date(2024, 4, 18), date(2024, 1, 12)]))
    f = cells.c1_corrupt_file(ctx, tmp_path, 2024)
    assert json.loads(open(f).read()) == {"109": ["R19"]}
    ctx.options = lambda sid: {"reject_corrupt_arcs": False}
    assert cells.c1_corrupt_file(ctx, tmp_path, 2024) == ""


def test_receiver_m3_drops_corrupt(tmp_path):
    from vtecstudio.steps import p_receiver
    d = tmp_path / "outputs" / "P3_02" / "m4"
    d.mkdir(parents=True)
    pd.DataFrame([{"doy": 109, "sv": "R19", "arc_id": "", "action": "remove", "rule": "bias", "detail": ""}]
                 ).to_csv(d / "corrupt_arcs_2024.csv", index=False)
    Q = pd.DataFrame({"doy": [109, 109, 110], "sv": ["R19", "R20", "R19"], "rec_M3_ns": [6000.0, -0.2, -0.3],
                      "rec_M4_ns": [-0.2, -0.2, -0.3]})
    out = p_receiver.drop_corrupt_m3(Q, tmp_path, 2024, lambda m: None)
    assert np.isnan(out.rec_M3_ns.iloc[0]) and out.rec_M3_ns.iloc[1:].notna().all()
    assert out.rec_M4_ns.notna().all()


# ------------------------------------------------------------------ 3. start page
def test_go_to_steps_when_all_done(monkeypatch):
    from vtecstudio.gui import app
    monkeypatch.setattr(app, "workflow_status", lambda s: {k: (True, "") for _, k, *_ in app.FLOW})
    assert app.first_step_key(None) == "pipe"
    st = {k: (True, "") for _, k, *_ in app.FLOW}
    st["station"] = (False, "")
    monkeypatch.setattr(app, "workflow_status", lambda s: st)
    assert app.first_step_key(None) == "station"


# ------------------------------------------------------------------ 5. the score (WTZZ 2024 rerun: 84, user 13 Dec)
def _wtzz_period(tmp, m3_bad=None, m4_bad=None, missing=(110, 111)):
    T0 = (datetime(2024, 1, 1) - GPS0).total_seconds()
    o = tmp / "WTZZ_2024_DOY100-116" / "outputs"
    fin = o / "FINAL"
    (fin / "HIGHRATE").mkdir(parents=True)
    (o / "P3_02" / "m4").mkdir(parents=True)
    (o / "P3_01").mkdir(parents=True)
    days = list(range(100, 117))
    ok = [d for d in days if d not in missing]
    pd.DataFrame({"doy": days, "status": ["ok" if d in ok else "missing obs" for d in days],
                  "message": ["" if d in ok else f"no observation file for DOY {d}" for d in days],
                  "veq_M3_mean_mslm": [28.0 if d in ok else np.nan for d in days]}).to_csv(
        o / "P3_01" / "batch_status.csv", index=False)
    rng = np.random.default_rng(3)
    for d in ok:
        t = T0 + (d - 1) * 86400 + np.arange(288) * 300
        base = 28 + 5 * np.sin(np.arange(288) / 45)
        m3 = base.copy()
        if d == m3_bad:
            m3[100:110] = -9.0                     # WTZZ DOY 352: M3 VEq down to -9 TECU
        m4 = base + 0.3 if d != m4_bad else 1000 * np.sin(np.arange(288) / 20)
        pd.DataFrame({"t_gps": t, "veq_M4_mslm": m4, "sd_M4_mslm": 0.25 if d != m4_bad else 250.0, "veq_M3_mslm": m3,
                      "sd_M3_mslm": 0.3, "veq_M0_mslm": base - 1, "in_span": 1}).to_csv(
            fin / f"WTZZ_2024{d:03d}_veq.csv", index=False)
        te = T0 + (d - 1) * 86400 + np.arange(0, 86400, 30.0)
        pd.DataFrame({"t_gps": te, "veq_E4": 28 + 5 * np.sin(np.arange(2880) / 450) + rng.normal(0, .3, 2880)}).to_csv(
            fin / "HIGHRATE" / f"WTZZ_2024{d:03d}_veqE4.csv.gz", index=False)
    pd.DataFrame([{"doy": d, "status": "ok", "sig_v_G_mslm": 0.3, "sig_v_R_mslm": 0.3} for d in ok]).to_csv(
        o / "P3_02" / "m4" / "m4_status_2024.csv", index=False)
    pd.DataFrame({"doy": ok, "qc_flags": ""}).to_csv(o / "P3_01" / "year_qc_flags.csv", index=False)
    pd.DataFrame({"doy": ok, "mean|veq_M4_mslm": 0.9}).to_csv(o / "P3_02" / "validation_daily_2024.csv", index=False)
    return o.parent


def test_missing_days_and_secondary_model_do_not_lower_the_score(tmp_path):
    from vtecstudio import registry, runcheck
    per = _wtzz_period(tmp_path, m3_bad=105)
    res = {s: "ok" for s in ("P3_01_C2", "P3_02_C2", "P3_03_C1", "P3_03_C5")}
    c = runcheck.products(per, res, registry.load(), n_days=17)
    assert c["score"] >= 95 and not c.get("cap_reason")
    assert not any("observation file" in p for p in c["problems"])          # not a 'result that looks wrong'
    assert any("no observation file (DOY 110-111)" in x for x in c["nodata"])
    assert any(n.startswith("M3 not usable on 1 day(s) (DOY 105)") and "use M4" in n for n in c["notes"])
    box = runcheck.box_text(c)
    assert "0. DATA NOT AVAILABLE (missing at the source; not counted in the score): 1" in box
    assert "not counted in the score" in runcheck.box_html(c)


def test_main_product_unusable_still_caps(tmp_path):
    from vtecstudio import registry, runcheck
    per = _wtzz_period(tmp_path, m4_bad=105)
    res = {s: "ok" for s in ("P3_01_C2", "P3_02_C2", "P3_03_C1", "P3_03_C5")}
    c = runcheck.products(per, res, registry.load(), n_days=17)
    assert c["score"] <= 84 and "M4, the main product" in c["cap_reason"]
    assert any(p.startswith("M4 not usable") for p in c["problems"])


def test_station_check_missing_days_not_a_problem():
    from vtecstudio import runcheck
    lines = ["L2.1 files: 362 days with observation files (of 366 asked)",
             "L2.2 tracking: share of the visible time (el >= 10 deg) tracked: GPS 100.0 %, GLONASS 99.9 %; x",
             "L2.6 receiver DCB GPS: ours +7.42 ns (day-to-day sd 0.24 ns, 362 days); GIM AUX +7.75 ns; ours - GIM -0.33 +- 0.03 ns",
             "L2.8 P2_04 DOY 077: calibrated VTEC - GIM +0.47 TECU (robust sd 1.77)", "Station check done in 1 s"]
    c = runcheck.station(lines)
    assert c["score"] == 100 and not c["problems"] and c["nodata"] == ["4 of 366 days have no observation file"]


# ------------------------------------------------------------------ v0.22.10: COTE 2014 (no GLONASS), P3_04_C2 runner
def test_every_step_runner_takes_ctx():
    """v0.22.8 put @implements("P3_04_C2") on the helper drop_corrupt_m3: the step called it with ctx only."""
    import inspect
    from vtecstudio import registry
    registry.load()
    bad = [(k, f.__name__) for k, f in registry._IMPL.items() if list(inspect.signature(f).parameters) != ["ctx"]]
    assert not bad, bad
    assert registry._IMPL["P3_04_C2"].__name__ == "receiver_period"


def test_one_system_status_gets_empty_gmr_columns():
    code = cells.cell_source("P3_01_batch#2")
    assert code.count(cells.ONE_SYSTEM[0]) == 1
    ns = {"S": pd.DataFrame({"doy": [1], "status": ["ok"]})}
    exec(cells.ONE_SYSTEM[1].replace("S = batch.status_table(C)\n", ""), ns)
    assert {"GmR_veq_mean_mslm", "GmR_veq_rms_mslm", "GmR_veq_rms_p350"} <= set(ns["S"].columns)
    from vtecstudio import legacy as _lg
    import sys
    sys.path.insert(0, str(_lg.SRC))
    import yearqc
    ok = pd.DataFrame({"doy": [1, 2, 3, 4, 5, 6], "status": "ok", "n_cuts": [5, 6, 7, 5, 6, 40], "sig_v_G_mslm": 0.3,
                       "sig_v_R_mslm": np.nan, "F_mslm": 50.0, "mw_exceed_pct": 0.1, "pct_levelled": 99.0,
                       "GmR_veq_mean_mslm": np.nan, "GmR_veq_rms_mslm": np.nan})
    out = yearqc.flag_days(ok)                                    # no KeyError; no GPS-vs-GLONASS flag
    assert not out.qc_flags.str.contains("GPS-vs-GLONASS").any()


def test_gps_only_note():
    from vtecstudio import runcheck
    S = pd.DataFrame({"doy": [1, 2], "status": "ok", "n_epochs_fit_R": [0, 0]})
    assert runcheck.one_system_note(S).startswith("GPS only")
    assert runcheck.one_system_note(S.assign(n_epochs_fit_R=[0, 120])) == ""
