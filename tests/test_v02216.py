"""v0.22.16 - ROTI-H (hourly ROTI after Kermarrec, an extra method), friendlier reconnect message, M4 GIM re-check rule."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from test_storm import make_product  # noqa: E402

from vtecstudio import registry, runner  # noqa: E402
from vtecstudio.recipe import Recipe  # noqa: E402
from vtecstudio.steps import p_rotih  # noqa: E402

PROFILE = {"latitude_deg": -77.8, "longitude_deg": 162.0, "magnetic_noon_ut": 22}


def _ctx(tmp_path, figures=("FH1", "FH2", "FH3"), **opts):
    r = Recipe(site="COTE", years=[2024], doy_ranges="66-84", output_root=str(tmp_path / "out"),
               figures=list(figures), step_options={"P3_03_H": dict(opts)})
    (tmp_path / "run").mkdir(exist_ok=True)
    return r, runner.Context(recipe=r, profile=PROFILE, out_dir=tmp_path / "out", run_dir=tmp_path / "run",
                             plan=["P3_03_H"], cat=registry.load())


def test_rot_roti_definition():
    t = 1.4e9 + 30.0 * np.arange(40)
    stec = np.r_[np.zeros(20), 3.0 * np.arange(20)]                      # 0 TECU/min, then 6 TECU/min
    V = pd.DataFrame({"t_gps": t, "sv": "G01", "arc": 1, "el": 45.0, "lat_ipp_mslm": 0.0, "lon_ipp_mslm": 0.0,
                      "stec_M4_mslm": stec})
    S = p_rotih.rot_raw(V)
    assert len(S) == 39 and np.isclose(S.rot.max(), 6.0) and np.isclose(S.rot.min(), 0.0)
    V2 = V.copy(); V2.loc[25:, "arc"] = 2                              # a new arc: no ROT across the arc boundary
    assert len(p_rotih.rot_raw(V2)) == 38
    R = p_rotih.roti_blocks(S, 6)
    assert (R.n >= 6).all() and R.roti.min() >= 0
    x = S.rot.to_numpy()[:10]
    assert np.isclose(np.sqrt(np.mean(x ** 2) - np.mean(x) ** 2), np.std(x))   # population sd (1/N)
    assert list(p_rotih.classify([0.05, 0.1, 0.45, 2.0, np.nan], p_rotih.BOUNDS)) == ["<0.1", "0.1-0.3", "0.3-0.6",
                                                                                     ">=1.5", None]
    assert p_rotih.parse_bounds("1, 0.2") == (0.2, 1.0) and p_rotih.parse_bounds("x") == p_rotih.BOUNDS


def test_quiet_reference_running_window():
    H = pd.DataFrame({"doy": [1, 2, 3, 4, 40], "hour_ut": 5, "roti": [0.1, 0.2, 0.9, 0.15, 0.25]})
    ref, n = p_rotih.quiet_reference(H, "roti", half=15, quiet_max=0.3, min_days=3)
    assert np.isclose(ref[2], 0.15) and n[2] == 3                       # the disturbed day 3 against days 1, 2, 4
    assert np.isnan(ref[4]) and n[4] == 1                               # DOY 40: only itself within +-15 d


def test_rotih_step(tmp_path):
    per = tmp_path / "out" / "COTE_2024_DOY066-084"
    make_product(per, range(66, 85), storm_doy=75)
    r, ctx = _ctx(tmp_path, el_min=30)
    res = registry.load().steps["P3_03_H"].run(ctx)
    o = per / "outputs" / "ROTI_H"
    T = pd.read_csv(o / "roti_h_hourly_2024.csv", comment="#")
    assert list(T.columns[:6]) == ["station", "date", "doy", "hour_ut", "roti_tecu_per_min", "n_values"]
    assert res["days"] == 19 and (T.n_values >= 10).all()
    R5 = pd.read_csv(o / "rotih_5min_2024075.csv.gz")
    assert set(R5.sv.str[0]) == {"G"} and (R5.el >= 30).all() and (R5.n >= 6).all()   # GPS only, el >= 30
    storm = T[T.doy == 75].roti_tecu_per_min.median()
    quiet = T[T.doy != 75].roti_tecu_per_min.median()
    assert storm > 5 * quiet
    # the storm day stands out against the station's own quiet reference
    assert T[T.doy == 75].ratio_roti.median() > 3 and abs(T[T.doy == 70].ratio_roti.median() - 1) < 1.5
    assert {"ref_veq", "ratio_veq", "class", "quiet_hour"} <= set(T.columns)
    C = pd.read_csv(o / "roti_h_classes_2024.csv")
    assert (C.hours <= 24).all() and len(C) == 19
    figs = sorted(p.name[:3] for p in (per / "outputs" / "FIGURES").glob("FH*.jpg"))
    assert figs == ["FH1", "FH2", "FH3"]
    # P3_03_R files are not touched
    assert not (per / "outputs" / "ROTI").exists()
    # second run: every day reused
    t0 = (o / "rotih_hourly_2024075.csv").stat().st_mtime
    registry.load().steps["P3_03_H"].run(ctx)
    assert (o / "rotih_hourly_2024075.csv").stat().st_mtime == t0
    # GPS + GLONASS option recomputes the days
    r.step_options["P3_03_H"]["systems"] = "GR"
    registry.load().steps["P3_03_H"].run(ctx)
    assert set(pd.read_csv(o / "rotih_5min_2024075.csv.gz").sv.str[0]) == {"G", "R"}


def test_rotih_in_catalog_and_goal():
    cat = registry.load()
    st = cat.steps["P3_03_H"]
    assert {f.id for f in st.figures} == {"FH1", "FH2", "FH3"} and "P3_03_R" in cat.steps
    from vtecstudio.gui.guide import GOALS
    g = {k: s for k, _, _, s, _ in GOALS}
    assert g["rotih"] == ["P3_03_H"] and g["roti"] == ["P3_03_R"]       # the existing ROTI goal is unchanged


def test_m4_recheck_rule_n12():
    from vtecstudio.steps.cells import M4_RECHECK, cell_source
    src = cell_source("P3_02_validation#1")
    assert src.count(M4_RECHECK[0]) == 1
    import ast
    ast.parse(src.replace(*M4_RECHECK))
    code = M4_RECHECK[1].replace("\n    ", "\n").lstrip()
    fr = pd.DataFrame({"slope_ols": [0.102]}, index=["M4 - GIM vs M3 level, day-to-day"])
    ns = {"fr": fr, "r4": 0.41, "s3": 2.43, "s4": 0.80}                  # KIR0 2024: small slope -> accepted
    exec(code, ns)
    assert bool(ns["good"]) is True
    fr.loc[:, "slope_ols"] = 0.5
    exec(code, ns)
    assert bool(ns["good"]) is False                                         # a large remaining dependence still warns
    ns.update(r4=0.1, s4=2.6)
    exec(code, ns)
    assert bool(ns["good"]) is False                                         # scatter not reduced -> warns


def test_connection_message_and_page_times(tmp_path):
    from nicegui import translations as tr
    from vtecstudio.gui import connection
    connection.apply()
    for lang in ("en-US", "en-GB", "de"):
        assert tr.translations[lang]["connection_lost"] == connection.MESSAGE
        assert "Connection lost" not in tr.translations[lang]["trying_to_reconnect"]
    assert connection.run_kwargs()["reconnect_timeout"] >= 20
    connection.log_page_time("results", 0.2, tmp_path)                 # fast pages are not logged
    assert not (tmp_path / connection.LOG_NAME).exists()
    for _ in range(connection.LOG_KEEP + 5):
        connection.log_page_time("results", 2.5, tmp_path)
    lines = (tmp_path / connection.LOG_NAME).read_text().splitlines()
    assert len(lines) == connection.LOG_KEEP and "results" in lines[-1] and "2.50 s" in lines[-1]
    import inspect
    from vtecstudio import launcher
    assert "connection.apply()" in inspect.getsource(launcher) and "run_kwargs()" in inspect.getsource(launcher)
