"""v0.22.3 (ONS1 2024 on the second PC, 12 Dec 2026):
M1 the bias model M4 (P3_02_C2) ran out of memory (MemoryError from DOY 47, crash 3221225477 at DOY 98): a resumable
   cell restarts in a fresh process and keeps its finished days; after a stop it continues instead of redoing all days.
M2 the summary said '366 of 366 days processed - problems: none' (score 84) with a product on 70 days.
M3 the storm page said only 'missing'; now it says why and what to do.
M4 F14a took a quiet window without product files.
M5 gaps inside a day: L2.1 gap list, product days with in_span gaps in the summary, storm models masked there.
M6 time and RAM next to every Run button (measured on this computer).
M7 before every Run: what is already there (done and good / incomplete / changed) with two options."""
import asyncio
import json
import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from vtecstudio import donecheck, gaps, planner, registry, runcheck, runner, storm, sysres
from vtecstudio.recipe import Recipe
from vtecstudio.steps import cells

ROOT = Path(__file__).parent.parent


# ------------------------------------------------------------------ M1 out of memory
def _ctx(tmp_path, sid):
    r = Recipe(site="ONS1", years=[2024], doy_ranges="1-3", output_root=str(tmp_path / "out"),
               data_root=str(tmp_path / "data"))
    (tmp_path / "run").mkdir(exist_ok=True)
    (tmp_path / "data").mkdir(exist_ok=True)
    ctx = runner.Context(recipe=r, profile={}, out_dir=tmp_path / "out", run_dir=tmp_path / "run", plan=[sid],
                         cat=registry.load())
    ctx.step_id = sid
    return ctx


FAKE_CELL = '''
import os, sys
from pathlib import Path
f = Path("attempt.txt")
k = int(f.read_text()) + 1 if f.exists() else 1
f.write_text(str(k))
Path(f"env_{k}.txt").write_text(os.environ["COTE_FORCE"] + "|" + os.environ["VTEC_OPT"])
if k == 1:
    print("  [47/366] DOY 047: error (5.5 s) MemoryError: Unable to allocate 10.8 MiB for an array")
    sys.exit(1)
print("  [47/366] DOY 047: ok")
'''


def test_out_of_memory_restarts_resumable_cell(tmp_path, monkeypatch):
    monkeypatch.setattr(cells, "cell_source", lambda spec: FAKE_CELL)
    monkeypatch.setattr(cells, "station_obs_file", lambda ctx: None)
    ctx = _ctx(tmp_path, "P3_02_C2")
    ctx.shared["sampler"] = sysres.Sampler().start()
    cells.run_cell(ctx, "P3_02_validation#1", [], {"force": True, "el_mask": 20.0})
    root = ctx.year_root(2024)
    assert (root / "attempt.txt").read_text() == "2"
    first = (root / "env_1.txt").read_text()
    second = (root / "env_2.txt").read_text()
    assert '"force": true' in first and second.startswith("0|") and "force" not in second   # finished days kept
    log = "\n".join(ctx._log)
    assert "OUT OF MEMORY" in log and "fresh process" in log and "RAM of this computer" in log
    assert ctx.shared["sampler"].stop() > 0


def test_out_of_memory_not_resumable_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(cells, "cell_source", lambda spec: FAKE_CELL.replace("if k == 1:", "if True:"))
    monkeypatch.setattr(cells, "station_obs_file", lambda ctx: None)
    ctx = _ctx(tmp_path, "P3_03_C4")
    with pytest.raises(RuntimeError, match="OUT OF MEMORY.*Close other programs"):
        cells.run_cell(ctx, "P3_03_export#3", [], None)
    assert (ctx.year_root(2024) / "attempt.txt").read_text() == "1"


def test_unfinished_resumable_step_continues(tmp_path):
    """The rerun after the ONS1 stop recomputed all 366 M4 days: a resumable step must not get FORCE_OPTS."""
    assert {"P3_02_C2", "P3_03_C1", "P3_02_C1"} <= cells.RESUMABLE
    assert runner.UNFINISHED == cells.UNFINISHED
    src = (ROOT / "vtecstudio" / "steps" / "cells.py").read_text(encoding="utf-8")
    assert "if why == UNFINISHED and ctx.step_id in RESUMABLE:" in src
    per = tmp_path / "P"
    (per / "outputs" / "P3_02" / "m4").mkdir(parents=True)
    pd.DataFrame({"doy": [1, 2, 3, 47], "status": ["ok", "ok", "error", "ok"]}).to_csv(
        per / "outputs" / "P3_02" / "m4" / "m4_status_2024.csv", index=False)
    assert planner.done_days(per, "P3_02_C2", 2024, [1, 2, 3]) == 2


def test_memory_helpers(tmp_path, monkeypatch):
    r = sysres.ram()
    assert r["total_mb"] > 0 and 0 < r["free_mb"] <= r["total_mb"]
    assert sysres.rss_mb() > 0
    assert sysres.out_of_memory("ParserError: Error tokenizing data. C error: out of memory")
    assert not sysres.out_of_memory("DOY 047: ok")
    sysres.record(tmp_path, "P3_02_C2", 46, 46 * 7.0, 3500, "ONS1")
    m = sysres.measured(tmp_path, "P3_02_C2")
    assert m["here"] and abs(m["sec_per_day"] - 7.0) < 1e-6 and m["peak_mb"] == 3500
    monkeypatch.setattr(sysres, "ram", lambda: {"total_mb": 8192.0, "free_mb": 2048.0})
    txt, warn = sysres.estimate_line(42.0, 3500, True)
    assert warn and "NOT ENOUGH FREE RAM" in txt and "RAM ≈ 3.4 GB" in txt and "8 GB" in txt
    txt, warn = sysres.estimate_line(130.0, None, False)
    assert not warn and "2 h 10 min" in txt and "measured after the first run" in txt and "rough" in txt


# ------------------------------------------------------------------ M2 honest score
def _period(tmp_path, prod_days, n=366):
    o = tmp_path / "ONS1_2024_DOY001-366" / "outputs"
    (o / "P3_01").mkdir(parents=True)
    (o / "FINAL").mkdir()
    (o / "P3_02" / "m4").mkdir(parents=True)
    pd.DataFrame({"doy": range(1, n + 1), "status": "ok", "message": "", "veq_M3_mean_mslm": 20.0}).to_csv(
        o / "P3_01" / "batch_status.csv", index=False)
    ok4 = list(range(1, 47)) + list(range(50, 74))
    pd.DataFrame({"doy": range(1, 99), "status": ["ok" if d in ok4 else "error" for d in range(1, 99)],
                  "message": ["" if d in ok4 else "MemoryError: Unable to allocate 10.8 MiB" for d in range(1, 99)]}
                 ).to_csv(o / "P3_02" / "m4" / "m4_status_2024.csv", index=False)
    t0 = 1388016000.0
    for d in prod_days:
        ins = np.ones(288, int)
        if d == 5:
            ins[38:71] = 0                                  # 03:10-05:55 UT without data
        pd.DataFrame({"t_gps": t0 + (d - 1) * 86400 + np.arange(288) * 300 + 18, "veq_M4_mslm": 15.0,
                      "in_span": ins}).to_csv(o / "FINAL" / f"ONS1_2024{d:03d}_veq.csv", index=False)
    return o.parent


def test_score_counts_product_days(tmp_path):
    per = _period(tmp_path, list(range(1, 47)) + list(range(50, 74)))
    res = {s: "ok" for s in ("P1_01", "P3_01_C2", "P3_02_C1", "P3_03_C1", "P3_03_R", "P3_03_S")}
    res["P3_02_C2"] = "error: the cell stopped with an error (code 3221225477): MemoryError"
    c = runcheck.products(per, res, registry.load(), n_days=366)
    msg = " ".join(c["problems"])
    assert "296 of 366 processed days have NO final VTEC product (DOY 047-049, 074-366)" in msg
    assert "M4 (P3_02_C2) stopped" in msg and "out of memory" in msg
    assert "ran on only 70 of 366 days" in msg and "P3_03_R" in msg
    assert c["score"] <= 45 and c["grade"].startswith("LOW") and "no final product" in c["cap_reason"]
    assert "70 of 366 days with data have a final product" in c["parts"][0][3]
    assert c["gaps"] and c["gaps"][0].startswith("DOY 005:") and "03:10-05:55" in c["gaps"][0]
    box = runcheck.box_text(c)
    assert "4. DAYS WITH GAPS INSIDE THE DAY" in box and "no final product" in box
    assert (per / "outputs" / "FINAL" / "days_with_gaps_inside.csv").exists()
    from vtecstudio import products_report
    assert products_report._runs_txt([1, 2, 3, 50, 51]) == "001-003, 050-051"


# ------------------------------------------------------------------ M3 storm page
def test_storm_says_why_days_are_missing(tmp_path):
    per = _period(tmp_path, list(range(1, 47)) + list(range(50, 74)))
    (per / "last_summary.json").write_text(json.dumps({"score": 84, "errors": [
        "P3_02_C2 Bias model M4 (running 31-day prior): the cell stopped with an error: MemoryError"]}))
    o = storm.StormOptions(storm_date=date(2024, 5, 10))
    cov = storm.coverage(per, "ONS1", o)
    why = storm.missing_reason(per, "ONS1", o, cov["missing"])
    assert "M4 (P3_02_C2) stopped" in why and "Run 4 · VTEC products again" in why
    with pytest.raises(RuntimeError, match="M4 \\(P3_02_C2\\) stopped"):
        storm.analyse(per, "ONS1", o)
    src = (ROOT / "vtecstudio" / "gui" / "app.py").read_text(encoding="utf-8")
    assert 'mark("storm_missing_why")' in src


def test_storm_masks_unsupported_epochs_and_coverage(tmp_path):
    per = _period(tmp_path, [4, 5])
    assert storm.day_coverage(per, "ONS1", 2024, 4) == 1.0
    assert abs(storm.day_coverage(per, "ONS1", 2024, 5) - (288 - 33) / 288) < 1e-9     # in_span, not 'has a value'
    Q = pd.read_csv(per / "outputs" / "FINAL" / "ONS1_2024005_veq.csv").assign(doy=5)
    said = []
    M = storm.mask_unsupported(Q, said.append)
    assert M.veq_M4_mslm.isna().sum() == 33 and Q.veq_M4_mslm.notna().all()
    assert "03:10-05:55" in said[0] and "left empty" in said[0]
    note = storm.roti_settings_note(per, storm.StormOptions(storm_date=date(2024, 1, 5)))
    assert "no record" in note
    (per / "runs" / "20261212_154226").mkdir(parents=True)
    (per / "runs" / "20261212_154226" / "recipe.json").write_text(json.dumps(
        {"step_options": {"P3_03_R": {"window_min": 2.5, "sliding": True, "el_min": 20}}}))
    note = storm.roti_settings_note(per, storm.StormOptions(storm_date=date(2024, 1, 5)))
    assert "NOTE" in note and "2.5-min sliding" in note


# ------------------------------------------------------------------ M4 F14a window
def test_f14a_quiet_window_fallback():
    src = cells.cell_source("P3_03_export#1")
    assert cells.QUIET_FALLBACK[0] in src
    new = src.replace(*cells.QUIET_FULL).replace(*cells.QUIET_FALLBACK)
    compile(new, "P3_03_C2", "exec")
    assert "quietest complete window of the whole period" in new and "most product days" in new
    assert "has a product on {_sn} of {W} days" in new
    assert "P3_03_C2" in cells.ADAPT_REV                     # the step is redone once with the new rule
    # the rule itself on the ONS1 pattern: product only on DOY 1-46, 50-73, storm window 129-138
    W, ndays, s0 = 10, 366, 129
    dev = pd.Series(np.nan, index=range(1, ndays + 1))
    dev.loc[list(range(1, 47)) + list(range(50, 74))] = 1.0
    fday = pd.Series(False, index=range(1, ndays + 1))
    ns = {"W": W, "ndays": ndays, "s0": s0, "dev": dev, "fday": fday, "np": np, "best": None,
          "OPT": {"quiet_search_days": 60}, "log": SimpleNamespace(note=lambda *a: ns.setdefault("notes", []).append(a))}
    exec(cells.QUIET_FALLBACK[1].replace("\n    ", "\n").lstrip(), ns)
    assert ns["q0"] + W - 1 <= 73 and dev.loc[ns["q0"]:ns["q0"] + W - 1].notna().all()
    assert any("has a product on 0 of 10 days" in n[0] for n in ns["notes"])


# ------------------------------------------------------------------ M5 L2.1 gaps
def test_epoch_gaps_and_cached_rows():
    day0 = datetime(2024, 3, 17)
    ep = np.array([np.datetime64(day0) + np.timedelta64(30 * k, "s") for k in range(2880)
                   if not (380 <= k < 711) and k >= 20])
    g = gaps.epoch_gaps(ep, day0, 30.0)
    assert len(g) == 2 and abs(g[0][1] - 1 / 6) < 1e-6 and abs(g[1][0] - 380 / 120) < 1e-6
    assert "03:10-05:56" in gaps.fmt_gaps(g)          # next epoch 05:55:30
    assert gaps.epoch_gaps(np.array([], "datetime64[s]"), day0, 30) == [(0.0, 24.0)]
    from vtecstudio import stationprod as sp
    I = pd.DataFrame([{"doy": 77, "date": "2024-03-17", "interval_s": 30.0, "first": "2024-03-17T01:00:00",
                       "last": "2024-03-17T23:59:30", "max_gap_s": 1800.0},
                      {"doy": 78, "date": "2024-03-18", "interval_s": 30.0, "first": "2024-03-18T00:00:00",
                       "last": "2024-03-18T23:59:30", "max_gap_s": 30.0, "n_gaps": 0, "gaps_ut": "", "gap_hours": 0.0}])
    J = sp.fill_gaps(I)
    assert "00:00-01:00" in J.gaps_ut[0] and "largest gap inside the day 30 min" in J.gaps_ut[0]
    assert J.gap_hours[1] == 0.0 and J.n_gaps[0] == 2
    src = (ROOT / "vtecstudio" / "stationprod.py").read_text(encoding="utf-8")
    assert "L2_1_gaps_{y}.csv" in src and "L2.1 gaps inside the day" in src


# ------------------------------------------------------------------ M7 already done
def test_products_done_states(tmp_path):
    per = _period(tmp_path, range(1, 367))
    row = lambda a, d="", m=0.0: planner.Row("P3_02_C2", "M4", a, d, m)
    P = SimpleNamespace(new_folder=False, folder=per, working=[])
    (per / "last_summary.json").write_text(json.dumps({"score": 92, "grade": "HIGH - the results can be used",
                                                       "errors": [], "problems": []}))
    st = donecheck.products(P)
    assert st["verdict"] == "good" and "nothing new to compute" in st["title"]
    P.working = [row("recompute", "elevation mask changed", 40)]
    assert donecheck.products(P)["verdict"] == "changed"
    (per / "last_summary.json").write_text(json.dumps({"score": 45, "grade": "LOW", "errors": ["P3_02_C2 M4: MemoryError"],
                                                       "problems": ["296 of 366 processed days have NO final VTEC product"]}))
    P.working = [row("compute", "its last run did not finish: continues - 70 of 366 days already done are kept", 35)]
    st = donecheck.products(P)
    assert st["verdict"] == "incomplete" and "finished days are kept" in st["title"]
    P.working = []
    assert donecheck.products(P)["verdict"] == "incomplete"
    assert donecheck.products(SimpleNamespace(new_folder=True, folder=tmp_path / "x", working=[]))["verdict"] == "none"


def test_station_done_states(tmp_path):
    from vtecstudio import stationprod as sp
    out = sp.root(tmp_path, "ONS1", 2024)
    (out / "days").mkdir(parents=True)
    assert donecheck.station(tmp_path, "ONS1", 2024, [1, 2])["verdict"] == "none"
    (out / "manifest.json").write_text(json.dumps({"days": 2, "time": "2026-12-12 13:35", "made_by": "v0.22.1"}))
    (out / "summary.json").write_text(json.dumps({"score": 90, "grade": "HIGH", "errors": [], "problems": []}))
    for d in (1, 2):
        (out / "days" / f"{d:03d}.json").write_text("{}")
    assert donecheck.station(tmp_path, "ONS1", 2024, [1, 2])["verdict"] == "good"
    st = donecheck.station(tmp_path, "ONS1", 2024, [1, 2, 3, 4])
    assert st["verdict"] == "incomplete" and st["todo"] == [3, 4] and "2 of 4 chosen days" in st["lines"][1]
    assert donecheck.station(tmp_path, "ONS1", 2024, [1, 2], force=True)["verdict"] == "changed"


def test_storm_done_states(tmp_path):
    per = _period(tmp_path, [4, 5])
    o = storm.StormOptions(storm_date=date(2024, 1, 5))
    assert donecheck.storm(per, o)["verdict"] == "none"
    p, _ = storm.storm_dir(per, o)
    p.mkdir(parents=True)
    (p / storm.OPTIONS_FILE).write_text(json.dumps(storm.options_record(o)))
    (p / "summary_check.json").write_text(json.dumps({"score": 95, "grade": "HIGH", "errors": [], "problems": []}))
    (p / "summary.txt").write_text("x")
    import os
    import time
    os.utime(p / "summary.txt", (time.time() + 60, time.time() + 60))
    assert donecheck.storm(per, o)["verdict"] == "good"
    os.utime(p / "summary.txt", (time.time() - 3600, time.time() - 3600))
    assert donecheck.storm(per, o)["verdict"] == "changed"            # product newer than the storm analysis


def test_gui_estimate_and_done_cards(tmp_path, monkeypatch):
    """Station page: bold estimate next to Run; a done station check offers 1 use it / 2 run again."""
    from nicegui.testing.user_simulation import user_simulation
    from vtecstudio import stationprod as sp
    from vtecstudio.gui import app as gapp
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("VTEC_OFFLINE", "1")
    out = tmp_path / "res"
    so = sp.root(out, "ONS1", 2024)
    (so / "days").mkdir(parents=True)
    (so / "manifest.json").write_text(json.dumps({"days": 3, "time": "2026-12-12 13:35", "made_by": "v0.22.1"}))
    (so / "summary.json").write_text(json.dumps({"score": 90, "grade": "HIGH", "errors": [], "problems": []}))
    for d in (1, 2, 3):
        (so / "days" / f"{d:03d}.json").write_text("{}")
    sysres.record(out, "station", 366, 13926, 2900, "ONS1")
    (tmp_path / "data").mkdir()

    async def scenario():
        studio = gapp.Studio()
        studio.r = Recipe(site="ONS1", years=[2024], doy_ranges="1-3", data_root=str(tmp_path / "data"),
                          output_root=str(out), steps=[], figures=[])
        async with user_simulation(root=lambda: gapp.build(studio)) as user:
            await user.open("/")
            user.find(marker="nav_station").click()
            await user.should_see(marker="station_done_title")
            await user.should_see("Already done - score 90 / 100 (HIGH) - nothing new to compute")
            await user.should_see(marker="station_est")
            txt = list(user.find(marker="station_est").elements)[0].text
            assert "time ≈ < 1 min" in txt and "RAM ≈ 2.8 GB" in txt
            user.find(marker="station_build").click()
            await user.should_see(marker="ask_done_use")
            user.find(marker="ask_done_use").click()
            await asyncio.sleep(0.3)
            from nicegui import ui as _ui
            b = list(user.find(marker="ask_done_use").elements)[0]
            dlg = next(p for p in b.ancestors() if isinstance(p, _ui.dialog))
            assert dlg.value is False                                   # dialog closed, nothing ran
            assert not (so / "station_log.txt").exists()
    asyncio.run(scenario())
