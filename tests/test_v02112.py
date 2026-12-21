"""v0.21.12 - from the TRO1 2024 rerun on v0.21.11 (09 Dec 2026): E4 from stale caches (COTE's position), the four
small log/README leftovers, the 'ticked / saved' figure counter, and the new elevation-bin diagnostic (P3_05_E)."""
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from vtecstudio import legacy, registry, runcheck, runner
from vtecstudio.recipe import FIGURES_ADDED, Recipe, add_new_figures
from vtecstudio.steps import cells, p_elevation

NB = Path(__file__).resolve().parents[1] / "legacy" / "notebooks"
TESTS = Path(__file__).resolve().parent


def _cell(nb: str, needle: str) -> str:
    for c in json.loads((NB / nb).read_text(encoding="utf-8"))["cells"]:
        s = "".join(c["source"])
        if c["cell_type"] == "code" and needle in s:
            return s
    raise AssertionError(f"{needle!r} not in {nb}")


# ---------------------------------------------------------------- the four small leftovers
README = ("  sdtot_*  = sqrt(sd^2 + L^2). L = robust day-to-day scatter of the daily mean (VEq - CODE GIM) at COTE\n"
          "           (daily offsets minus a 31-day running median; GIM days none excluded because the\n"
          "           GIM is poorly constrained near COTE then). L contains the GIM's own daily noise (~1.1-1.5 TECU), so it\n")


def test_readme_no_false_gim_reason():
    """README: 'GIM days none excluded because the GIM is poorly constrained near TRO1 then' - COTE's reason."""
    out = cells.fix_gim_exclusion(README)
    assert "poorly constrained" not in out and "none excluded because" not in out
    assert "31-day running median; no GIM day excluded).\n           L contains the GIM's own" in out
    old = README.replace("GIM days none excluded because the\n           GIM is poorly constrained near COTE then). ",
                         "GIM days no GIM day excluded)\n           . ")          # what v0.21.11 wrote
    assert cells.fix_gim_exclusion(old) == out
    excl = README.replace("none excluded", "315-332 excluded")        # COTE with real exclusions: unchanged
    assert cells.fix_gim_exclusion(excl) == excl


def test_printed_readme_lines_fixed():
    f = cells.GimExclusionLines()
    lines = [f(ln) for ln in README.splitlines()]
    assert "no GIM day excluded)." in lines[1] and lines[2].lstrip().startswith("L contains")
    assert all("poorly" not in ln for ln in lines)


def test_level_terms_note_not_empty():
    """P3_03 Cell 1: '[OK] Level terms reproduce P3_02 Cell 2: .' when no expected values exist (any station but COTE)."""
    code = _cell("P3_03_export.ipynb", "Level terms reproduce")
    assert cells.LEVEL_NOTE[0] in code
    new = code.replace(*cells.LEVEL_NOTE)
    compile(new, "cell", "exec")
    chk, lm4, t1 = [], pd.DataFrame({"mean_offset": [0.46]}), 0.0
    msg = eval(cells.LEVEL_NOTE[1][len("log.note("):] + '{lm4.mean_offset.iat[0]:+.2f} TECU"',
               {"chk": chk, "lm4": lm4})
    assert "no expected values" in msg and ": ." not in msg


def test_readback_missing_days_are_expected(monkeypatch):
    """P3_03 Cell 2: '[WARN] 7 day(s) fail a read-back check' = the 7 days without observation files."""
    code = _cell("P3_03_export.ipynb", "fail a read-back check")
    assert cells.READBACK_BAD[0] in code and cells.READBACK_OK[0] in code
    new = code.replace(*cells.READBACK_BAD).replace(*cells.READBACK_OK)
    compile(new, "cell", "exec")
    i, j = new.index("bad = RB["), new.index("log.text(f\"in_span hours")
    notes = []
    RB = pd.DataFrame({"doy": [1, 2, 180, 366], "vtec_file": [True, True, False, False],
                       "veq_file": [True, True, False, False], "vtec_cols_ok": True, "veq_cols_ok": True,
                       "grid_ok": True, "error": ""})
    monkeypatch.setenv("VTEC_NO_OBS_DAYS", "180,366")
    log = SimpleNamespace(note=lambda m, lv="info": notes.append((lv, m)), table=lambda *a, **k: None)
    exec(new[i:j], {"RB": RB, "log": log, "ndays": 4})
    assert [lv for lv, _ in notes] == ["info", "ok"] and "180, 366" in notes[0][1] and "all 2 days" in notes[1][1]
    notes.clear()
    monkeypatch.setenv("VTEC_NO_OBS_DAYS", "366")                  # DOY 180 had data but no product: a real failure
    exec(new[i:j], {"RB": RB, "log": log, "ndays": 4})
    assert "warn" in [lv for lv, _ in notes]


def test_figure_counter_and_attribution():
    """'31 ticked, 33 saved': FA (P3_03 Cell 2) and F04b (P3_05 Cell 1) were saved but not in the catalogue; P3_05_C1
    listed P3_04_C2's F01 (saved in the same second) as its own."""
    cat = registry.load()
    assert "FA" in cat.figures and cat.figures["FA"].step == "P3_03_C2"
    assert "F04b" in cat.figures and cat.figures["F04b"].step == "P3_05_C1"
    assert {"FA", "F04b", "F05"} <= set(FIGURES_ADDED)
    r = Recipe(figures=["F01", "F04"], figures_known=["F01", "F04"])
    add_new_figures(r, [f.id for s in cat.steps.values() for f in s.figures])
    assert {"FA", "F04b", "F05"} <= set(r.figures)                 # ticked, so they are not removed as 'unticked'
    others = {f.id for s in cat.steps.values() for f in s.figures} - {"F04", "F04b"}
    assert cells.other_steps_figure("F01_P3_04_receiver_dcb_TRO1_2024.jpg", others)
    assert not cells.other_steps_figure("F04b_P3_05_veq_vs_height_2024.jpg", others)


# ---------------------------------------------------------------- stale caches of the cells (E4)
def _ctx(tmp_path, sid):
    return SimpleNamespace(step_id=sid, shared={})


def test_cell_caches_rebuilt_when_program_options_change(tmp_path):
    """TRO1: P3_03 Cell 5 reused E4 files and its year table made with COTE's position (rec_lat -77.8) because the
    step fingerprint does not hold the values the program sets itself."""
    root = tmp_path
    ctx = _ctx(tmp_path, "P3_03_C5")
    tro1 = {"rec_lat": 69.66, "rec_lon": 18.94, "days": [1, 132], "formats": ["jpg"], "dpi": 300}
    assert "rebuilt once" in cells.opts_changed(ctx, root, tro1)           # no record yet: rebuild once
    cells.save_opt_record(ctx)
    ctx = _ctx(tmp_path, "P3_03_C5")
    assert cells.opts_changed(ctx, root, {**tro1, "days": [5], "dpi": 150}) == ""   # figure-only options: no rebuild
    ctx = _ctx(tmp_path, "P3_03_C5")
    why = cells.opts_changed(ctx, root, {**tro1, "rec_lat": -77.8})
    assert "rec_lat" in why
    assert cells.ws.FORCE_OPTS["P3_03_C5"] == {"overwrite": True, "use_cache": False}
    # expensive steps: no record = no forced recompute (only a real change forces it)
    ctx = _ctx(tmp_path, "P3_02_C2")
    assert cells.opts_changed(ctx, root, {"gim_exclude": []}) == ""
    ctx = _ctx(tmp_path, "P3_04_C2")      # not a step with own caches (P3_05_C2 has per-day caches since v0.22.7)
    assert cells.opts_changed(ctx, root, {"x": 1}) == ""


def test_score_checks_e4(tmp_path):
    o = tmp_path / "outputs"
    (o / "P3_03").mkdir(parents=True)
    rng = np.random.default_rng(1)
    Y = pd.DataFrame({"doy": np.repeat(np.arange(1, 31), 96), "d2": rng.normal(0, 0.8, 30 * 96)})
    Y.to_csv(o / "P3_03" / "diff_15min_M4_mslm_2024.csv", index=False)
    assert runcheck.e4_check(o) == ""
    Y.loc[5, "d2"] = -125.0                                            # TRO1: 15-min bin of -125 TECU
    Y.to_csv(o / "P3_03" / "diff_15min_M4_mslm_2024.csv", index=False)
    assert "implausible" in runcheck.e4_check(o)
    Y["d2"] = rng.normal(0, 9, len(Y))                                 # TRO1: median daily RMS 8.9
    Y.to_csv(o / "P3_03" / "diff_15min_M4_mslm_2024.csv", index=False)
    msg = runcheck.e4_check(o)
    assert "median daily RMS" in msg and "recompute P3_03 Cell 5" in msg


# ---------------------------------------------------------------- P3_05_E elevation-bin diagnostic
def test_offset_by_elevation_splits_level_and_mapping(tmp_path):
    """d = VTEC - GIM = a + b (M - 1) with known a, b in June: the step must give them back (and the month table)."""
    data = tmp_path / "data"
    subprocess.run([sys.executable, str(TESTS / "make_gim.py"), str(data), "166", "167"], check=True)
    ionex, = legacy.load("ionex")
    r = Recipe(site="TRO1", years=[2024], doy_ranges="166-167", output_root=str(tmp_path / "out"),
               data_root=str(data), folders={"gim": str(data / "GIM_2024")}, figures=["F05"])
    (tmp_path / "run").mkdir()
    ctx = runner.Context(recipe=r, profile={}, out_dir=tmp_path / "out", run_dir=tmp_path / "run",
                         plan=["P3_05_E"], cat=registry.load())
    root = ctx.year_root(2024)
    fin = root / "outputs" / "FINAL"
    fin.mkdir(parents=True)
    a_true, b_true = 1.2, 2.5
    rng = np.random.default_rng(3)
    T0 = (pd.Timestamp("2024-06-14") - pd.Timestamp("1980-01-06")).total_seconds()
    for d in (166, 167):
        t = T0 + (d - 166) * 86400 + np.repeat(np.arange(0, 86400, 300), 12)
        el = rng.uniform(10, 89, len(t))
        az = rng.uniform(0, 360, len(t))
        lat = 69.66 + (90 - el) / 10 * np.cos(np.radians(az))
        lon = 18.94 + (90 - el) / 4 * np.sin(np.radians(az))
        g = ionex.interp(ionex.read_ionex(sorted((data / "GIM_2024").iterdir())[d - 166]), t, lat, lon, "tec", True)
        v = g + a_true + b_true * (p_elevation.mslm_factor(el) - 1) + rng.normal(0, 0.2, len(t))
        pd.DataFrame({"t_gps": t, "sv": "G01", "el": el, "az": az, "used_M4": 1, "in_fit": 1, "vtec_M4_mslm": v,
                      "lat_ipp_mslm": lat, "lon_ipp_mslm": lon}).to_csv(fin / f"TRO1_2024{d:03d}_vtec.csv.gz",
                                                                       index=False)
    res = registry.load().steps["P3_05_E"].run(ctx)
    assert res["days"] == 2 and res["figures"] == 1
    out = root / "outputs" / "P3_05"
    M = pd.read_csv(out / "gim_offset_mapping_split_2024.csv")
    assert list(M.month) == [6]
    assert abs(M.level_a.iloc[0] - a_true) < 0.1 and abs(M.mapping_b.iloc[0] - b_true) < 0.15
    B = pd.read_csv(out / "gim_offset_by_elevation_2024.csv")
    lo, hi = B[(B.side == "all") & (B.el_lo == 10)], B[(B.side == "all") & (B.el_lo == 60)]
    assert lo["mean"].iloc[0] > hi["mean"].iloc[0] + 2                # grows at low elevation (mapping)
    assert (root / "outputs" / "FIGURES" / "F05_P3_05_gim_offset_elevation_2024.jpg").exists() or \
        any((root / "outputs" / "FIGURES").glob("F05_*"))
    # second run: every day from the cache keyed to the files
    logs = []
    ctx.log = logs.append
    registry.load().steps["P3_05_E"].run(ctx)
    assert any("0 computed" in m for m in logs)


def test_printed_readme_cut_line_dropped():
    """v0.21.13 (TRO1 log 18:29:40): the README preview cuts lines - '... near COTE th' stayed after the fix."""
    f = cells.GimExclusionLines()
    out = [f(x) for x in ["           (daily offsets minus a 31-day running median; GIM days none excluded because the",
                          "           GIM is poorly constrained near COTE th"]]
    assert "no GIM day excluded)." in out[0] and out[1] == ""


def test_plan_shows_one_time_cache_rebuild(tmp_path):
    """v0.21.13: 4.7 said 'reuse' for P3_03_C4/C5/C6 while the run rebuilt their caches (TRO1, 18:26:30)."""
    from vtecstudio import planner, workspace as ws
    r = Recipe(site="TRO1", years=[2024], doy_ranges="77-78", output_root=str(tmp_path))
    cat = registry.load()
    period = ws.period_root(tmp_path, "TRO1", 2024, ws.doys_of(r, 2024), r.run_name)
    (period / "outputs").mkdir(parents=True)
    fp, parts = ws.step_fp(cat, r, "P3_03_C5", "", {}, planner.cell_src(cat, "P3_03_C5"))
    ws.save_step_record(period, "P3_03_C5", fp, parts, True)
    row = planner.make(r, cat, ["P3_03_C5"]).rows[0]
    assert row.action == "recompute" and "rebuilt once" in row.detail
    f = cells._opt_record_file(period, "P3_03_C5")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("{}", encoding="utf-8")
    assert planner.make(r, cat, ["P3_03_C5"]).rows[0].action == "reuse"
