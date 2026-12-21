"""v0.22.7 (N3) - P3_05 Cells 1-2 keep per-day caches (height fits on sample days, GIM height scans of every day)
whose own check held neither the station position (rec_xyz) nor the input files. A changed position must rebuild the
step; a changed input day must redo only that day's cache."""
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

from vtecstudio import workspace as ws
from vtecstudio.steps import cells

POS_A = [3800689.6, 882077.4, 5028791.3]
POS_B = [-1285757.2528, 417822.1406, -6214231.2114]          # COTE's position (the cells' default)


def _ctx(sid):
    return SimpleNamespace(step_id=sid, shared={})


def _write(p: Path, text: str, stamp: float):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    os.utime(p, (stamp, stamp))


def _c2_tree(root: Path, days, stamp):
    o = root / "outputs"
    for d in days:
        _write(o / "FINAL" / f"WTZZ_2024{d:03d}_vtec.csv.gz", "x", stamp)
        _write(o / "FINAL" / f"WTZZ_2024{d:03d}_veq.csv", "x", stamp)          # not an input of the scan
        _write(o / "P3_05" / "scan" / f"scan_2024{d:03d}.csv", "doy,H_km\n", stamp)


def _c1_tree(root: Path, days, stamp):
    o = root / "outputs"
    for d in days:
        _write(o / "P3_01" / "days" / f"tec_2024{d:03d}.csv.gz", "x", stamp)
        for n in (f"height_bias_2024{d:03d}.csv", f"height_veq_2024{d:03d}.csv", f"height_fit_2024{d:03d}.json"):
            _write(o / "P3_05" / n, "{}", stamp)
    _write(o / "P3_05" / "height_criteria_2024.csv", "x", stamp)            # year table: never pruned


def test_steps_are_forced_on_option_change():
    for sid in ("P3_05_C1", "P3_05_C2"):
        assert ws.FORCE_OPTS[sid] == {"force": True}
        assert sid in cells.CACHE_STEPS and sid in cells.DAY_CACHES


def test_position_change_rebuilds_step(tmp_path):
    t0 = time.time() - 86400
    _c2_tree(tmp_path, range(1, 6), t0)
    opts = {"rec_xyz": POS_B, "heights_km": [300, 350], "dpi": 300, "days": [1, 2]}
    ctx = _ctx("P3_05_C2")
    assert "rebuilt once" in cells.opts_changed(ctx, tmp_path, opts)        # caches made before v0.22.7
    cells.save_opt_record(ctx)
    rec = json.loads(cells._opt_record_file(tmp_path, "P3_05_C2").read_text())
    assert set(rec[cells.DAY_KEY]) == {f"2024{d:03d}" for d in range(1, 6)}
    assert "days" not in rec                                                 # the day choice is not an option change
    assert cells.opts_changed(_ctx("P3_05_C2"), tmp_path, {**opts, "days": [3]}) == ""
    why = cells.opts_changed(_ctx("P3_05_C2"), tmp_path, {**opts, "rec_xyz": POS_A})
    assert "rec_xyz" in why


def test_changed_input_day_redoes_only_that_day(tmp_path):
    t0 = time.time() - 86400
    _c2_tree(tmp_path, range(105, 115), t0)
    opts = {"rec_xyz": POS_A}
    ctx = _ctx("P3_05_C2")
    cells.opts_changed(ctx, tmp_path, opts)
    cells.save_opt_record(ctx)
    # M4 of DOY 109 recomputed (v0.22.4 corrupt-arc removal): its FINAL vtec file is new
    _write(tmp_path / "outputs" / "FINAL" / "WTZZ_2024109_vtec.csv.gz", "new content", time.time())
    ctx = _ctx("P3_05_C2")
    assert cells.opts_changed(ctx, tmp_path, opts) == ""                     # no full rebuild
    now = ctx.shared["opt_records"]["P3_05_C2"][1][cells.DAY_KEY]
    gone = cells.prune_day_caches(tmp_path, "P3_05_C2", now)
    assert gone == ["2024109"]
    scan = tmp_path / "outputs" / "P3_05" / "scan"
    assert not (scan / "scan_2024109.csv").exists() and (scan / "scan_2024110.csv").exists()
    cells.save_opt_record(ctx)
    assert cells.prune_day_caches(tmp_path, "P3_05_C2", now) == []           # stable afterwards


def test_cell1_prunes_all_files_of_a_changed_day(tmp_path):
    t0 = time.time() - 86400
    _c1_tree(tmp_path, (15, 46), t0)
    ctx = _ctx("P3_05_C1")
    cells.opts_changed(ctx, tmp_path, {"rec_xyz": POS_A})
    cells.save_opt_record(ctx)
    _write(tmp_path / "outputs" / "P3_01" / "days" / "tec_2024046.csv.gz", "redone", time.time())
    (tmp_path / "outputs" / "P3_01" / "days" / "tec_2024015.csv.gz").unlink()   # input gone: cache not trusted
    ctx = _ctx("P3_05_C1")
    assert cells.opts_changed(ctx, tmp_path, {"rec_xyz": POS_A}) == ""
    gone = cells.prune_day_caches(tmp_path, "P3_05_C1", ctx.shared["opt_records"]["P3_05_C1"][1][cells.DAY_KEY])
    assert gone == ["2024015", "2024046"]
    left = sorted(p.name for p in (tmp_path / "outputs" / "P3_05").iterdir())
    assert left == ["height_criteria_2024.csv"]


def test_no_record_prunes_nothing(tmp_path):
    _c2_tree(tmp_path, (1, 2), time.time())
    assert cells.prune_day_caches(tmp_path, "P3_05_C2", {}) == []
    assert cells.prune_day_caches(tmp_path, "P3_03_C4", {}) == []
    assert len(list((tmp_path / "outputs" / "P3_05" / "scan").iterdir())) == 2


def test_cells_still_have_the_cache_logic_this_relies_on():
    """If a cell's own cache names change, the regexes of DAY_CACHES must follow."""
    c1, c2 = cells.cell_source("P3_05_height#0"), cells.cell_source("P3_05_height#1")
    assert 'height_bias_{YEAR}{d:03d}.csv' in c1 and 'height_fit_{YEAR}{d:03d}.json' in c1
    assert 'tec_{YEAR}{d:03d}.csv.gz' in c1 and '"rec_xyz"' in c1 and 'OPT["force"]' in c1
    assert 'scan_{YEAR}{d:03d}.csv' in c2 and '_vtec.csv.gz' in c2 and 'OPT["force"]' in c2


FAKE_SCAN_CELL = '''
import os
from pathlib import Path
k = len(list(Path(".").glob("env_*.txt"))) + 1
Path(f"env_{k}.txt").write_text(os.environ["COTE_FORCE"])
scan = Path("outputs/P3_05/scan")
scan.mkdir(parents=True, exist_ok=True)
for f in sorted(Path("outputs/FINAL").glob("*_vtec.csv.gz")):
    d = f.name.split("_")[1]
    out = scan / f"scan_{d}.csv"
    if os.environ["COTE_FORCE"] == "1" or not out.exists():
        out.write_text(f"run {k}")
'''


def test_run_cell_sequence(tmp_path, monkeypatch):
    from vtecstudio import registry, runner
    from vtecstudio.recipe import Recipe
    monkeypatch.setattr(cells, "cell_source", lambda spec: FAKE_SCAN_CELL)
    monkeypatch.setattr(cells, "station_obs_file", lambda ctx: None)
    r = Recipe(site="WTZZ", years=[2024], doy_ranges="108-110", output_root=str(tmp_path / "out"),
               data_root=str(tmp_path / "data"))
    (tmp_path / "data").mkdir()

    def run(k):
        (tmp_path / f"run{k}").mkdir()
        ctx = runner.Context(recipe=r, profile={}, out_dir=tmp_path / "out", run_dir=tmp_path / f"run{k}",
                             plan=["P3_05_C2"], cat=registry.load())
        ctx.step_id = "P3_05_C2"
        logs = []
        ctx.log = lambda m, *a, **kw: logs.append(str(m))
        cells.run_cell(ctx, "P3_05_height#1", [], {"rec_xyz": POS_A})
        return ctx.year_root(2024), " | ".join(logs)

    t0 = time.time() - 86400
    root = (tmp_path / "out")
    # the period folder is made by run(); write the FINAL files after the first look-up of the root
    (tmp_path / "run0").mkdir()
    ctx0 = runner.Context(recipe=r, profile={}, out_dir=root, run_dir=tmp_path / "run0", plan=["P3_05_C2"],
                          cat=registry.load())
    yroot = ctx0.year_root(2024)
    for d in (108, 109, 110):
        _write(yroot / "outputs" / "FINAL" / f"WTZZ_2024{d:03d}_vtec.csv.gz", "x", t0)
    for d in (108, 109, 110):                                  # caches of an old version (COTE's position?)
        _write(yroot / "outputs" / "P3_05" / "scan" / f"scan_2024{d:03d}.csv", "old", t0)
    rr, log = run(1)
    assert rr == yroot and (yroot / "env_1.txt").read_text() == "1" and "rebuilt once" in log
    scan = yroot / "outputs" / "P3_05" / "scan"
    assert {p.read_text() for p in scan.iterdir()} == {"run 1"}
    _, log = run(2)                                            # nothing changed: caches used
    assert (yroot / "env_2.txt").read_text() == "0" and "redone" not in log and "recomputes" not in log
    assert {p.read_text() for p in scan.iterdir()} == {"run 1"}
    _write(yroot / "outputs" / "FINAL" / "WTZZ_2024109_vtec.csv.gz", "M4 recomputed", time.time())
    _, log = run(3)
    assert (yroot / "env_3.txt").read_text() == "0" and "only these days are redone: DOY 109" in log
    assert {p.name: p.read_text() for p in scan.iterdir()} == {
        "scan_2024108.csv": "run 1", "scan_2024109.csv": "run 3", "scan_2024110.csv": "run 1"}
