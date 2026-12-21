"""Core tests (no GUI): catalogue, dependency resolution, dates, data check, runner.  Run:  python -m pytest tests"""
import gzip
import os
import time
from datetime import date
from pathlib import Path

import pytest

from vtecstudio import datacheck, registry, runner
from vtecstudio.recipe import Recipe, parse_ranges


def make_data(root: Path, doys, year=2024, missing_nav=(), dcb_months=(3,)):
    """Fake data tree with the COTE file names (gzip files with a few bytes)."""
    yy = year % 100
    for sub in ("observation", "navigation", "navigation_glonass", f"GIM_{year}", "DCB"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    for d in doys:
        (root / "observation" / f"cote{d:03d}0.{yy}d.gz").write_bytes(gzip.compress(b"x" * 100))
        if d not in missing_nav:
            (root / "navigation" / f"cote{d:03d}0.{yy}n.gz").write_bytes(gzip.compress(b"n"))
        (root / "navigation_glonass" / f"brdc{d:03d}0.{yy}g.gz").write_bytes(gzip.compress(b"g"))
        (root / f"GIM_{year}" / f"COD0OPSFIN_{year}{d:03d}0000_01D_01H_GIM.INX.gz").write_bytes(gzip.compress(b"i"))
    for m in dcb_months:
        (root / "DCB" / f"P1P2{yy}{m:02d}.DCB").write_text("dcb")
        (root / "DCB" / f"P1C1{yy}{m:02d}.DCB.gz").write_bytes(gzip.compress(b"dcb"))
    (root / "observation" / f"cote0050.{yy}d.gz").write_bytes(b"\x1f\x8bbroken")   # corrupt gzip on DOY 5


def test_catalog_loads_and_is_consistent():
    cat = registry.load()
    assert "P3_03_C1" in cat.steps and cat.steps["P3_03_C1"].required
    assert len(cat.figures) >= 35
    assert cat.steps["P1_01"].run is not None            # wired in v0.1
    for s in cat.steps.values():
        for d in s.depends_on:
            assert d in cat.steps


def test_resolve_adds_required_dependencies_and_model_steps():
    cat = registry.load()
    plan = registry.resolve(cat, ["P3_03_C6"], ["M0", "M3"])
    assert "P3_03_C5" in plan and "P3_02_C2" in plan       # DDM needs E4, E4 needs M4
    assert set(registry.implied_models(cat, plan, ["M0", "M3"])) == {"E4", "M4"}
    plan2 = registry.resolve(cat, [], ["M0", "M3"])
    assert "P3_02_C2" not in plan2 and "P3_03_C1" in plan2  # M4 step only if M4 chosen
    assert plan2.index("P3_01_C2") < plan2.index("P3_03_C1")
    assert "P3_02_C2" in registry.resolve(cat, [], ["M4"])


def test_dates():
    assert parse_ranges("1-3, 7, 5-4", 1, 10) == [1, 2, 3, 4, 5, 7]
    r = Recipe(years=[2024], months=[2], days="all")
    assert len(r.dates()) == 29
    r = Recipe(years=[2023, 2024], doy_ranges="365-366")
    assert r.dates() == [date(2023, 12, 31), date(2024, 12, 30), date(2024, 12, 31)]
    with pytest.raises(ValueError):
        Recipe(days="a-b", months=[1]).dates()


def test_datacheck_counts_and_missing(tmp_path):
    make_data(tmp_path, range(1, 11), missing_nav=(4, 7), dcb_months=(1,))
    cat = registry.load()
    r = Recipe(years=[2024], doy_ranges="1-12", data_root=str(tmp_path))
    st = {x.id: x for x in datacheck.check(r, cat, registry.resolve(cat, [], ["M4"]))}
    assert st["obs"].needed == 12 and st["obs"].found == 10
    assert datacheck.compact(st["obs"].missing) == "2024 DOY 11-12"
    assert st["nav_gps"].found == 8 and datacheck.compact(st["nav_gps"].missing) == "2024 DOY 4, 7, 11-12"
    assert "dcb_p1p2" not in st                        # only the reference-day calibration step needs DCBs
    assert registry.resolve(cat, ["P2_04"], ["M4"]) == registry.resolve(cat, [], ["M4"])   # moved to Station check
    r.folders["obs"] = str(tmp_path / "nowhere")
    st3 = {x.id: x for x in datacheck.check(r, cat, ["P1_01"])}
    assert st3["obs"].found == 0 and not st3["obs"].folder_exists


def test_runner_inventory_and_unwired_steps(tmp_path):
    make_data(tmp_path / "data", range(1, 8))
    cat = registry.load()
    r = Recipe(years=[2024], doy_ranges="1-8", data_root=str(tmp_path / "data"), output_root=str(tmp_path / "out"))
    assert not [x.id for x in cat.steps.values() if x.run is None and not x.moved]   # every offered step is wired
    plan = registry.resolve(cat, ["P3_01_C1"], r.models)                              # moved: not planned
    st = runner.start(r, cat, plan, runner.RunState())
    for _ in range(200):
        if st.done:
            break
        time.sleep(0.05)
    assert st.done and st.results["P1_01"] == "ok"
    assert "P3_01_C1" not in st.results
    assert "nav_clean_gps_2024" in st.results["P1_05"]            # no navigation tables in the fake tree: clear error
    assert st.results["P3_01_C2"].startswith("skipped") and st.results["P3_03_C1"].startswith("skipped")
    run_dir = st.ctx.run_dir
    assert (run_dir / "recipe.json").exists() and "P1_01" in (run_dir / "run_log.txt").read_text()
    import pandas as pd
    assert run_dir.parent.parent.name == "COTE_2024_DOY001-008" and (run_dir / "plan.txt").exists()
    D = pd.read_csv(tmp_path / "out" / "COTE_2024_DOY001-008" / "outputs" / "P1_01" / "inventory_obs_days.csv")
    assert len(D) == 8 and D.gzip.str.startswith("bad").sum() == 1 and D.file.isna().sum() == 1
    assert Recipe.load(run_dir / "recipe.json").doy_ranges == "1-8"


def test_save_table_when_file_is_locked(tmp_path, monkeypatch):
    import pandas as pd
    ctx = runner.Context(recipe=Recipe(), profile={}, out_dir=tmp_path, run_dir=tmp_path, plan=[])
    target = tmp_path / "x" / "t.csv"
    real = pd.DataFrame.to_csv

    def locked(self, path, *a, **k):
        if Path(path) == target:
            raise PermissionError(13, "Permission denied", str(path))
        return real(self, path, *a, **k)
    monkeypatch.setattr(pd.DataFrame, "to_csv", locked)
    out = ctx.save_table(pd.DataFrame({"a": [1]}), target)
    assert out != target and out.exists() and "open in another program" in ctx._log[-1]


PACK = Path(os.environ.get("VTEC_TESTPACK", "/tmp/pack"))


@pytest.mark.skipif(not (PACK / "cote0770.24d.gz").exists(), reason="real DOY 077 test pack not available")
def test_daily_chain_reproduces_doy077(tmp_path):
    """Original chain through the program on the real DOY 077 day = accepted P3_01 regression numbers."""
    import subprocess
    import sys
    subprocess.run([sys.executable, str(Path(__file__).parent / "make_doy077.py"), str(PACK), str(tmp_path / "data"),
                    str(tmp_path / "nav")], check=True, capture_output=True)
    cat = registry.load()
    r = Recipe(years=[2024], doy_ranges="77", data_root=str(tmp_path / "data"), output_root=str(tmp_path / "out"),
               step_options={"P1_05": {"nav_folder": str(tmp_path / "nav")}, "P3_01_C2": {"systems": "G"}})
    plan = ["P1_05", "P3_01_C2"]
    st = runner.start(r, cat, plan, runner.RunState())
    for _ in range(600):
        if st.done:
            break
        time.sleep(0.2)
    assert all(v == "ok" for v in st.results.values()), st.results
    import pandas as pd
    per = tmp_path / "out" / "COTE_2024_DOY077"
    S = pd.read_csv(per / "outputs" / "P3_01" / "batch_status.csv").iloc[0]        # the period's own status file
    assert (S.n_cuts, S.n_arcs, S.n_valid_arcs, round(S.pct_levelled, 2)) == (76, 215, 127, 98.56)
    assert S.frozen == "5b0dd7e5918e6212"
    assert 3.2 < S.veq_M0_min_pyt < 3.4 and 40.9 < S.veq_M0_max_pyt < 41.1
    for k in ("tec_2024077.csv.gz", "veq_2024077.csv", "bias_2024077.csv", "arcs_2024077.csv"):
        assert (tmp_path / "out" / "_cache" / "COTE_2024__G" / "outputs" / "P3_01" / "days" / k).exists()  # v0.22.14
        assert (per / "outputs" / "P3_01" / "days" / k).exists()                       # through the link
    # same settings again: the day is reused by fingerprint; other systems: it would be recomputed
    from vtecstudio import planner
    rows = {x.sid: x for x in planner.make(r, cat, plan).rows}
    assert rows["P3_01_C2"].action == "reuse" and "1 reused" in rows["P3_01_C2"].detail
    st2 = runner.start(r, cat, plan, runner.RunState())
    for _ in range(300):
        if st2.done:
            break
        time.sleep(0.1)
    assert st2.ctx.shared and any("1 days reused (fingerprint matches)" in l for l in st2.ctx._log)
    # v0.22.14: other systems / parameters -> a cache of their own: the day is new there, the G cache is kept
    r.step_options["P3_01_C2"]["systems"] = "GR"
    rows = {x.sid: x for x in planner.make(r, cat, plan).rows}
    assert rows["P3_01_C2"].action == "compute" and "1 new" in rows["P3_01_C2"].detail
    r.step_options["P3_01_C2"]["systems"] = "G"
    r.params = {"el_mask": 15.0}                       # a processing parameter changes the day's fingerprint too
    P_ = planner.make(r, cat, plan)
    rows = {x.sid: x for x in P_.rows}
    assert rows["P3_01_C2"].action == "compute" and "1 new" in rows["P3_01_C2"].detail
    assert P_.cache.name == "COTE_2024__G_el15"
    assert (tmp_path / "out" / "_cache" / "COTE_2024__G" / "outputs" / "P3_01" / "days" / "veq_2024077.csv").exists()


def test_params():
    from types import SimpleNamespace
    from vtecstudio import params
    r = SimpleNamespace(params={"el_mask": 15, "e4_min_sats": 5}, step_options={"P3_01_C2": {"systems": "G"}})
    assert params.changed(r) == {"el_mask": 15.0, "systems": "G"}
    assert params.cell_overrides(r, "P3_03_C5") == {"el_min": 15.0} and params.cell_overrides(r, "P3_01_C3") == {}
    assert params.describe(SimpleNamespace(params={}, step_options={})) == "default values"


def test_old_layout_is_moved(tmp_path):
    from vtecstudio import workspace as ws
    o = tmp_path / "COTE_2024" / "outputs"
    (o / "P3_01" / "days").mkdir(parents=True)
    (o / "P3_01" / "days" / "veq_2024050.csv").write_text("x")
    (o / "P3_01" / "batch_status.csv").write_text("doy,status\n50,ok\n51,ok\n")
    (o / "P1_05").mkdir()
    (o / "P1_05" / "nav_clean_gps_2024.csv.gz").write_text("n")
    (o / "FINAL").mkdir()
    (tmp_path / "2024" / "outputs" / "P3_01").mkdir(parents=True)
    (tmp_path / "2024" / "outputs" / "P3_01" / "batch_status.csv").write_text("doy,status\n50,ok\n")
    import os
    os.utime(tmp_path / "2024" / "outputs" / "P3_01" / "batch_status.csv", (1e9, 1e9))   # the older one
    msgs = []
    ws.migrate(tmp_path, "COTE", 2024, log=msgs.append)
    per, cache = tmp_path / "COTE_2024_DOY050-051", tmp_path / "_cache" / "COTE_2024" / "outputs"
    assert (cache / "P3_01" / "days" / "veq_2024050.csv").exists() and (cache / "P1_05").is_dir()
    assert (per / "outputs" / "FINAL").is_dir() and not (tmp_path / "COTE_2024").exists()
    assert ws.is_link(per / "outputs" / "P3_01" / "days") and (per / "outputs" / "P3_01" / "days" / "veq_2024050.csv").exists()
    assert any("no longer used" in m and "2024" in m for m in msgs)
    ws.remove_tree(per)                                     # deleting a period folder keeps the cache
    assert not per.exists() and (cache / "P3_01" / "days" / "veq_2024050.csv").exists()


def test_period_names():
    from vtecstudio import workspace as ws
    assert ws.period_key(list(range(50, 76))) == "DOY050-075"
    assert ws.period_key([1, 2, 3, 10, 132]) == "DOY001-003+010+132"
    assert ws.period_root(Path("r"), "cote", 2024, [77], "M3 only!").name == "COTE_2024_DOY077_M3-only-"


def test_plan_order_respects_dependencies():
    cat = registry.load()
    plan = registry.resolve(cat, list(cat.steps), ["M0", "M3", "M4", "E4"])
    pos = {s: i for i, s in enumerate(plan)}
    for s in plan:
        for d in cat.steps[s].depends_on:
            assert d not in pos or pos[d] < pos[s], (d, s)
    assert pos["P3_02_C3"] > pos["P3_03_C1"]          # the validation figures read the exported VEq files


def test_failed_migration_deletes_nothing(tmp_path, monkeypatch):
    from vtecstudio import workspace as ws
    o = tmp_path / "COTE_2024" / "outputs"
    (o / "P3_01" / "days").mkdir(parents=True)
    (o / "P3_01" / "days" / "veq_2024050.csv").write_text("x")
    (o / "P3_01" / "batch_status.csv").write_text("doy,status\n50,ok\n")
    (o / "P1_05").mkdir()
    real = Path.rename

    def rename(self, target):                       # the top folder is locked (open in Explorer)
        if Path(self) == tmp_path / "COTE_2024":
            raise PermissionError("[WinError 5] Access is denied")
        return real(self, target)
    monkeypatch.setattr(Path, "rename", rename)
    monkeypatch.setattr(ws.time, "sleep", lambda s: None)
    msgs = []
    ws.migrate(tmp_path, "COTE", 2024, log=msgs.append)
    assert (o / "P3_01" / "days" / "veq_2024050.csv").exists() and (o / "P1_05").is_dir()
    assert not (tmp_path / "_cache" / "COTE_2024").exists()
    assert any("Nothing was deleted" in m for m in msgs)


def test_datacheck_finds_files_in_subfolders(tmp_path):
    """DCB files kept in a sub-folder (user layout DCB/DCB_monthy) are found."""
    (tmp_path / "DCB" / "DCB_monthy").mkdir(parents=True)
    (tmp_path / "DCB" / "P1P22401.DCB").write_text("x")
    (tmp_path / "DCB" / "DCB_monthy" / "P1P22402.DCB.Z").write_text("x")
    cat = registry.load()
    cat.steps["P1_01"].needs_data = ["dcb_p1p2"]
    r = Recipe(years=[2024], doy_ranges="20-40", data_root=str(tmp_path))
    st = {s.id: s for s in datacheck.check(r, cat, ["P1_01"])}["dcb_p1p2"]
    assert (st.needed, st.found, st.missing) == (2, 2, [])


def test_kp_storms():
    from datetime import datetime, timedelta
    from vtecstudio import kpindex as K
    assert [K.kp_text(x) for x in (4.667, 5.0, 5.333, 8.667)] == ["5-", "5o", "5+", "9-"]
    assert [K.g_level(x) for x in (4.333, 4.667, 5.667, 7.0, 8.667, 9.0)] == [0, 1, 2, 3, 4, 5]
    t0 = datetime(2024, 3, 3)
    kp = [(t0 + timedelta(hours=3 * i), v, "def") for i, v in
          enumerate([2.0, 3.0, 4.667, 5.667, 6.0, 4.0, 3.0, 5.0, 2.0, 2.0, 2.0, 2.0, 5.333, 1.0])]
    ev = K.storms(kp)
    assert len(ev) == 2                                # the 3-h gap after 6o is merged, the later G1 is separate
    assert ev[0].start == t0 + timedelta(hours=6) and ev[0].end == t0 + timedelta(hours=24)
    assert ev[0].g == 2 and K.kp_text(ev[0].kp_max) == "6o" and ev[0].doys() == [63]
    assert ev[1].g == 1 and ev[1].start == t0 + timedelta(hours=36)


def test_period_across_year_end(tmp_path):
    """2024-12-30 to 2025-01-02: four days, run as one part per year, each with its own results folder."""
    make_data(tmp_path / "data", [365, 366], year=2024)
    make_data(tmp_path / "data", [1, 2], year=2025)
    cat = registry.load()
    r = Recipe(years=[2024], date_from="2024-12-30", date_to="2025-01-02", data_root=str(tmp_path / "data"),
               output_root=str(tmp_path / "out"))
    assert [d.isoformat() for d in r.dates()] == ["2024-12-30", "2024-12-31", "2025-01-01", "2025-01-02"]
    parts = r.year_parts()
    assert [(p.years, p.dates()[0].isoformat(), len(p.dates())) for p in parts] == [
        ([2024], "2024-12-30", 2), ([2025], "2025-01-01", 2)]
    st = runner.start(r, cat, ["P1_01"], runner.RunState())
    for _ in range(300):
        if st.done:
            break
        time.sleep(0.05)
    assert st.done and st.results["P1_01"] == "ok"
    assert (tmp_path / "out" / "COTE_2024_DOY365-366").exists() and (tmp_path / "out" / "COTE_2025_DOY001-002").exists()
    assert "part 2 of 2 = 2025" in "\n".join(st.ctx._log)
