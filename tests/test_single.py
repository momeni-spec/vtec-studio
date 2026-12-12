"""v0.7: single-file CSV export, time-series figures over a display range, JPG-only figures, spike screening."""
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tests.test_storm import T2024, make_product
from vtecstudio import figio, registry, runner, storm
from vtecstudio.recipe import Recipe

PROF = {"latitude_deg": -77.8, "longitude_deg": 162.0, "magnetic_noon_ut": 22}


def ctx_for(tmp_path, steps, **kw):
    r = Recipe(site="COTE", years=[2024], doy_ranges="66-70", output_root=str(tmp_path / "out"), **kw)
    (tmp_path / "run").mkdir(exist_ok=True)
    return runner.Context(recipe=r, profile=PROF, out_dir=tmp_path / "out", run_dir=tmp_path / "run", plan=steps,
                          cat=registry.load())


def test_single_csv_files(tmp_path):
    per = tmp_path / "out" / "COTE_2024_DOY066-070"
    make_product(per, range(66, 71), storm_doy=68)
    ctx = ctx_for(tmp_path, ["P3_03_S"], step_options={"P3_03_S": {"satellites": "both"}})
    res = registry.load().steps["P3_03_S"].run(ctx)
    out = per / "outputs" / "FINAL" / "SINGLE"
    assert res["days"] == 5
    Q = pd.read_csv(out / "COTE_2024_DOY066-070_veq_all_models.csv")
    assert list(Q.columns[:8]) == ["time_gpst", "year", "month", "day", "hour", "minute", "second", "doy"]
    assert len(Q) == 5 * 288 and Q.doy.min() == 66 and Q.doy.max() == 70
    assert (Q.year.iloc[0], Q.month.iloc[0], Q.day.iloc[0], Q.hour.iloc[0]) == (2024, 3, 6, 0)   # DOY 66 = 6 March
    assert "veq_E4" in Q and Q.veq_E4.notna().all() and "veq_M4_mslm" in Q
    L = pd.read_csv(out / "COTE_2024_DOY066-070_satellites_long.csv.gz")
    assert len(L) == 5 * 4 * 2880 and {"sv", "vtec_M4_mslm", "el"} <= set(L.columns)
    W = pd.read_csv(out / "COTE_2024_DOY066-070_satellites_wide_vtecM4.csv")
    assert len(W) == 5 * 2880 and {"G01", "G02", "R03", "R04"} <= set(W.columns)
    E = pd.read_csv(out / "COTE_2024_DOY066-070_E4_30s.csv")
    assert len(E) == 5 * 2880
    assert "veq_all_models" in (out / "README_SINGLE.txt").read_text()


def test_single_csv_display_range_and_utc(tmp_path):
    per = tmp_path / "out" / "COTE_2024_DOY066-070"
    make_product(per, range(66, 71), storm_doy=68)
    ctx = ctx_for(tmp_path, ["P3_03_S"], plot_from="2024-03-07 12:00", plot_to="2024-03-08 12:00",
                  step_options={"P3_03_S": {"satellites": "none", "range": "display", "time_scale": "UTC"}})
    registry.load().steps["P3_03_S"].run(ctx)
    f = per / "outputs" / "FINAL" / "SINGLE" / "COTE_2024_DOY067-068_20240307T1200-20240308T1200_veq_all_models.csv"
    Q = pd.read_csv(f)
    assert len(Q) == 288 and Q.time_utc.iloc[0] == "2024-03-07 11:59:42"     # GPST 12:00:00 = UTC 11:59:42


def test_display_range():
    r = Recipe(years=[2024], doy_ranges="66-70")
    assert figio.display_range(r) is None
    r.plot_from, r.plot_to = "2024-03-01", "2024-03-07 06:00"                 # clipped to the period start
    a, b = figio.display_range(r)
    assert a.day == 6 and b.hour == 6 and figio.range_doys((a, b)) == (66, 67)
    r.plot_from, r.plot_to = "2024-04-01", "2024-04-02"
    with pytest.raises(ValueError):
        figio.display_range(r)
    r.plot_from = "March"
    with pytest.raises(ValueError):
        figio.display_range(r)
    assert figio.formats(Recipe()) == ["jpg"] and figio.formats(Recipe(figure_formats=["PDF", "jpeg"])) == ["pdf", "jpg"]


def test_time_series_figures_jpg_in_range(tmp_path):
    per = tmp_path / "out" / "COTE_2024_DOY066-070"
    make_product(per, range(66, 71), storm_doy=68)
    ctx = ctx_for(tmp_path, ["P3_03_T"], figures=["FT1", "FT2", "FT3"], plot_from="2024-03-08", plot_to="2024-03-09")
    res = registry.load().steps["P3_03_T"].run(ctx)
    figs = sorted(p.name for p in (per / "outputs" / "FIGURES").iterdir() if not p.name.endswith("_data.txt"))
    assert res["figures"] == 3 and all(f.endswith(".jpg") for f in figs), figs
    assert any("20240308T0000-20240309T0000" in f for f in figs)


def test_cell_prelude_formats_and_range(tmp_path):
    """The cell prelude saves JPG on white and limits day-of-year axes to the display range (the formats reach the
    cells as OPT overrides - checked in test_chain)."""
    code = figio.PRELUDE + """
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt, pubfig, sys
fig, ax = plt.subplots(); ax.plot([1, 366], [0, 1]); ax.set_xlim(0, 367); ax.set_xlabel("day of year")
importlib = __import__("importlib"); importlib.reload(pubfig)          # the cells reload pubfig
pubfig.save(fig, "F99_test", sys.argv[1], 50, ("jpg",))
print("XLIM", ax.get_xlim())
"""
    s = tmp_path / "c.py"
    s.write_text(code)
    env = {**os.environ, "PYTHONPATH": str(Path(registry.ROOT) / "legacy" / "src"),
           "VTEC_PLOT_RANGE": "2024-03-02T00:00,2024-03-05T00:00"}
    out = subprocess.run([sys.executable, str(s), str(tmp_path)], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert sorted(p.name for p in tmp_path.glob("F99*") if not p.name.endswith("_data.txt")) == ["F99_test.jpg"]
    lo, hi = eval(out.stdout.split("XLIM")[1])
    assert (lo, hi) == (61.5, 64.5)


def test_spike_removed_before_roti():
    """One bad epoch (+20 TECU for 30 s) gives ROT +40 / -40 TECU/min; it must not make a large ROTI."""
    t = np.arange(0, 3600, 30.0)
    v = 20 + 0.001 * t
    v[60] += 20
    V = pd.DataFrame({"t_gps": T2024 + t, "sv": "G05", "arc": 1, "el": 50.0, "lat_ipp_mslm": -78.0,
                      "lon_ipp_mslm": 160.0, "stec_M4_mslm": v})
    R = storm.rot_roti(V)
    assert R.roti.max() < 0.1 and R.roti_raw.max() > 10 and R.n_steps.sum() == 2
