"""Storm analysis on a synthetic product: a +10 TECU enhancement and strong irregularities on the storm day must be
found by dVTEC (against automatically chosen quiet days) and by ROTI."""
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from vtecstudio import storm

T2024 = (datetime(2024, 1, 1) - datetime(1980, 1, 6)).total_seconds()


def make_product(folder: Path, days, storm_doy: int, seed=1):
    fin = folder / "outputs" / "FINAL"
    (fin / "HIGHRATE").mkdir(parents=True)
    rng = np.random.default_rng(seed)
    t = np.arange(0, 86400, 30.0)
    for d in days:
        base = 15 + 8 * np.sin(2 * np.pi * (t / 86400 - 0.25))
        bump = 10 * np.exp(-0.5 * ((t - 54000) / 5400) ** 2) if d == storm_doy else 0 * t
        noise = 0.6 if d == storm_doy else 0.05
        vt = base + bump
        rows = []
        for k, sv in enumerate(["G01", "G02", "R03", "R04"]):
            el = 30 + 20 * np.sin(2 * np.pi * (t / 43200 + k / 4)) ** 2
            lat = -77.8 + 6 * np.cos(2 * np.pi * (t / 43200 + k / 4))
            lon = 162 + 20 * np.sin(2 * np.pi * (t / 43200 + k / 4))
            v = vt + 0.5 * k + np.cumsum(rng.normal(0, noise, t.size)) * 0.2
            if d == 70 and sv == "G01":
                v[t >= 30000] += 8.0                   # an undetected cycle slip: one 8-TECU step
            rows.append(pd.DataFrame({"t_gps": T2024 + (d - 1) * 86400 + t, "sv": sv, "arc": 1, "el": el,
                                      "lat_ipp_mslm": lat, "lon_ipp_mslm": lon, "stec_M4_mslm": v * 1.5,
                                      "vtec_M4_mslm": v, "used_M4": 1}))
        pd.concat(rows).to_csv(fin / f"COTE_2024{d:03d}_vtec.csv.gz", index=False)
        t5 = t[::10]
        vq = np.where(t5 < 43200, vt[::10], np.nan) if d == 80 else vt[::10]     # DOY 80: the file covers 12 h
        pd.DataFrame({"t_gps": T2024 + (d - 1) * 86400 + t5, "veq_M4_mslm": vq, "gim": vt[::10] + 2,
                      "qc_day": "fit:F" if d == 68 else ""}).to_csv(
            fin / f"COTE_2024{d:03d}_veq.csv", index=False)
        pd.DataFrame({"t_gps": T2024 + (d - 1) * 86400 + t, "veq_E4": vt + rng.normal(0, 0.1, t.size),
                      "sdtot_E4": 1.3, "n_sat": 4}).to_csv(fin / "HIGHRATE" / f"COTE_2024{d:03d}_veqE4.csv.gz", index=False)


def test_storm_analysis(tmp_path):
    make_product(tmp_path, range(66, 85), storm_doy=75)
    opt = storm.StormOptions(storm_date=date(2024, 3, 15), days_before=1, days_after=1, n_quiet=4)   # DOY 75
    cov = storm.coverage(tmp_path, "COTE", opt)
    assert cov["missing"] == [] and 75 not in cov["quiet_candidates"]
    assert cov["flagged_excluded"] == [68] and 68 not in cov["quiet_candidates"]       # P3_01-flagged day left out
    assert cov["incomplete_excluded"] == [80] and 80 not in cov["quiet_candidates"]    # a 12-h day is not quiet
    s = storm.analyse(tmp_path, "COTE", opt, say=lambda m: None)
    assert len(s["quiet_doys"]) == 4 and 75 not in s["quiet_doys"]
    assert 8 < s["dvtec_max"] < 12 and s["dvtec_max_time"].startswith("2024-03-15 1")      # ~15 UT bump
    assert s["roti_max_time"].startswith("2024-03-15") and s["roti_p90_max"] > 5 * s["roti_quiet_median"]
    out = Path(s["out_dir"])
    for f in ("storm_5min.csv", "quiet_days.csv", "summary.txt", "ST1_COTE_storm_timeseries_20240315.jpg",
              "ST3_COTE_storm_keograms_20240315.jpg", "ST4_COTE_storm_ipp_maps_20240315.jpg",
              "ST6_COTE_storm_models_20240315.jpg", "model_comparison.csv"):
        assert (out / f).exists(), f
    mc = pd.read_csv(out / "model_comparison.csv").set_index("column")
    assert {"veq_M4", "e4", "gim"} <= set(mc.index)                 # every model of the product, E4 and the GIM
    assert abs(mc.mean_minus_gim["veq_M4"] + 2) < 0.5                # the synthetic GIM is the product + 2 TECU
    assert mc.rms_minus_e4["veq_M4"] > 0 and mc.corr_with_e4["veq_M4"] > 0.5
    assert "largest increase" in (out / "summary.txt").read_text()
    # the slip on DOY 70 is a single-epoch step: removed, so DOY 70 is still a quiet day
    q = pd.read_csv(out / "quiet_days.csv").set_index("doy")
    assert q.roti_median[70] < 2 * q.roti_median.drop(70).median()          # not raised by the slip
    from vtecstudio.storm import read_day, rot_roti
    R = rot_roti(read_day(tmp_path, "COTE", 2024, 70, 20)[0])
    assert R.n_steps.sum() >= 1 and R.roti_raw.max() > 1.0 > R.roti.max()


def test_roti_period_step(tmp_path):
    """ROTI step over a period of synthetic product days: daily table, the storm day has the highest p90, only the
    ticked figures are saved."""
    from vtecstudio import registry, runner
    from vtecstudio.recipe import Recipe
    per = tmp_path / "out" / "COTE_2024_DOY066-084"
    make_product(per, range(66, 85), storm_doy=75)
    r = Recipe(site="COTE", years=[2024], doy_ranges="66-84", output_root=str(tmp_path / "out"),
               figures=["FR1", "FR3"], step_options={"P3_03_R": {"el_min": 20, "threshold": 0.5}})
    ctx = runner.Context(recipe=r, profile={"latitude_deg": -77.8, "longitude_deg": 162.0, "magnetic_noon_ut": 22},
                         out_dir=tmp_path / "out", run_dir=tmp_path / "run", plan=["P3_03_R"], cat=registry.load())
    (tmp_path / "run").mkdir()
    res = registry.load().steps["P3_03_R"].run(ctx)
    D = pd.read_csv(per / "outputs" / "ROTI" / "roti_daily_2024.csv")
    assert res["days"] == 19 and int(D.doy[D.roti_p90.idxmax()]) == 75
    R = pd.read_csv(per / "outputs" / "ROTI" / "roti_5min_2024075.csv.gz")
    assert R.mlt.between(0, 24).all() and (R.mlat < -60).all()
    figs = sorted(p.name for p in (per / "outputs" / "FIGURES").glob("*.jpg"))
    assert [f[:3] for f in figs] == ["FR1", "FR3"], figs
    S = pd.read_csv(per / "outputs" / "ROTI" / "rot_30s_2024075.csv.gz")        # ROT itself, every 30 s
    assert {"rot", "arc", "step", "ut", "slt", "mlt", "mlat", "utc"} <= set(S.columns) and R["slt"].between(0, 24).all()
    # another window, sliding, the local-time and ROT figures: their own files, the 5-min ones untouched
    r.step_options["P3_03_R"].update(window_min="10", sliding=True)
    r.figures = ["FR5", "FR6"]
    registry.load().steps["P3_03_R"].run(ctx)
    R10 = pd.read_csv(per / "outputs" / "ROTI" / "roti_10min_sliding_2024075.csv.gz")
    assert len(R10) > 5 * len(R) / 2 and R10.n.min() >= 12
    figs = sorted(p.name for p in (per / "outputs" / "FIGURES").glob("*.jpg"))
    assert any(f.startswith("FR5_") for f in figs) and any(f.startswith("FR6_") for f in figs), figs
    # Extract a period from these results: ROTI figures and tables of two days, nothing recomputed, never overwritten
    from vtecstudio import extract as ex
    (per / "runs" / "r1").mkdir(parents=True)
    r.save(per / "runs" / "r1" / "recipe.json")
    (per / "outputs" / "FINAL" / "COTE_2024_daily_summary.csv").write_text("doy\n75\n", encoding="utf-8")
    o1 = ex.extract(per, "2024-03-15", "2024-03-17", csv=False, log=lambda m: None)
    o2 = ex.extract(per, "2024-03-15", "2024-03-17", csv=False, log=lambda m: None)
    assert o2.name == o1.name + "_2"
    names = [p.name for p in (o1 / "FIGURES").glob("*.jpg")]
    assert any(n.startswith("FR1_") for n in names) and any(n.startswith("FR6_") for n in names), names
    Dspan = pd.read_csv(o1 / "TABLES" / "roti_span_daily.csv")
    assert sorted(Dspan.doy) == [75, 76]


def test_rot_never_across_an_arc():
    """ROT is taken only between consecutive epochs of one arc: the first epoch of an arc and a gap give no ROT."""
    from vtecstudio.storm import rot_series, roti_from_rot
    t = np.arange(0, 600, 30.0)
    V = pd.DataFrame({"t_gps": np.r_[t, t + 900], "sv": "G01", "arc": [1] * 20 + [2] * 20,
                      "stec_M4_mslm": np.r_[10 + 0.01 * t, 50 + 0.01 * t], "el": 40.0,
                      "lat_ipp_mslm": 50.0, "lon_ipp_mslm": 13.0})
    S = rot_series(V)
    assert len(S) == 38 and np.allclose(S.rot, 0.6)                 # 19 + 19 values; the +40 TECU arc jump is not a ROT
    assert roti_from_rot(S).roti.max() < 1e-9


def test_storm_uses_epochs_rejected_by_the_fit(tmp_path):
    """Levelled epochs that the M4 fit rejected as outliers (used_M4 = 0) still carry a calibrated slant TEC; the
    storm analysis keeps them (the outlier rule removes exactly the steepest storm gradients)."""
    make_product(tmp_path, [75], storm_doy=75)
    f = tmp_path / "outputs" / "FINAL" / "COTE_2024075_vtec.csv.gz"
    V = pd.read_csv(f)
    V.loc[V.index % 7 == 0, "used_M4"] = 0
    V.to_csv(f, index=False)
    from vtecstudio.storm import read_day
    got = read_day(tmp_path, "COTE", 2024, 75, 20)[0]
    assert len(got) == len(V) and (got.used_M4 == 0).sum() == (V.used_M4 == 0).sum()


def test_roti_station_threshold(tmp_path, monkeypatch):
    """the station threshold comes from quiet COMPLETE days: the storm day and the 12-h day are not used."""
    from vtecstudio.steps import p_roti
    make_product(tmp_path, range(66, 85), storm_doy=75)
    monkeypatch.setattr(storm, "daily_kp_sum", lambda y: {d: (40.0 if d == 75 else 5.0 + 0.1 * d) for d in range(66, 85)})
    Rs, rows = [], []
    for d in range(66, 85):
        R = storm.rot_roti(storm.read_day(tmp_path, "COTE", 2024, d, 20)[0]).assign(doy=d)
        Rs.append(R)
        rows.append({"doy": d, "roti_median": R.roti.median()})
    R, D = pd.concat(Rs), pd.DataFrame(rows)
    thr, why = p_roti.station_threshold(R, D, tmp_path, "COTE", 2024, 0.5)
    assert "066, 067, 069, 070, 071" in why                                   # lowest Kp, 068 flagged, 80 incomplete
    quiet = R[R.doy.isin([66, 67, 69, 70, 71])].roti.quantile(0.95)
    assert thr == max(0.1, quiet) and thr < R[R.doy == 75].roti.median()


def test_day_boundary_steps_and_continuity():
    """a 2-TECU jump at 00 UT on top of a smooth curve is measured and removed by the continuity ramps."""
    from vtecstudio import boundary
    t5 = np.arange(0, 86400, 300.0)
    days = {}
    for k, d in enumerate((70, 71, 72)):
        t = T2024 + (d - 1) * 86400 + t5
        v = 10 + 5 * np.sin(2 * np.pi * (t - T2024) / 86400) + (2.0 if d == 71 else 0.0)
        days[d] = pd.DataFrame({"t_gps": t, "veq_M4_mslm": v})
    S = boundary.steps(days, ["veq_M4_mslm"])
    assert len(S) == 2
    assert abs(S.veq_M4_mslm_step[0] - 2.0) < 0.05 and abs(S.veq_M4_mslm_step[1] + 2.0) < 0.05
    C = boundary.continuity(days, S, ["veq_M4_mslm"])
    S2 = boundary.steps({d: q.drop(columns="veq_M4_mslm").rename(columns={"veq_M4_mslm_cont": "veq_M4_mslm"})
                         for d, q in C.items()}, ["veq_M4_mslm"])
    assert S2.veq_M4_mslm_step.abs().max() < 0.05                   # continuous after the ramps
    assert (C[70].veq_M4_mslm_cont.iloc[:100] == C[70].veq_M4_mslm.iloc[:100]).all()   # far from 00 UT unchanged


def test_roti_is_population_std_as_pi_1997():
    """ROTI = sqrt(<ROT^2> - <ROT>^2) (1/N), Pi et al. 1997 / Nguyen et al. 2022 Eq. 3 - not the N-1 sample std."""
    import numpy as np
    import pandas as pd
    from vtecstudio import storm
    rng = np.random.default_rng(3)
    t = np.arange(0, 1800, 30.0)
    V = pd.DataFrame({"t_gps": t, "sv": "G05", "arc": 1, "stec_M4_mslm": np.cumsum(rng.normal(0, .3, t.size)),
                      "el": 40.0, "lat_ipp_mslm": 50.0, "lon_ipp_mslm": 13.0})
    S = storm.rot_series(V)
    R = storm.roti_from_rot(S)
    w = S[(S.t_gps >= 600) & (S.t_gps < 900)].rot
    assert len(w) == 10
    assert abs(R.loc[R.t5 == 600, "roti"].item() - w.std(ddof=0)) < 1e-9
