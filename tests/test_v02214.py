"""v0.22.14: same station and days with other settings - separate daily cache per configuration, and the question
keep / replace / cancel before 3 and 4 run."""
import json
from pathlib import Path
from types import SimpleNamespace

from vtecstudio import confchange, planner, workspace as ws
from vtecstudio.recipe import Recipe


def _r(**params):
    return Recipe(years=[2024], doy_ranges="77", site="COTE", output_root="/tmp/x", params=params)


def test_cache_tag_per_configuration(tmp_path):
    assert ws.cache_tag(_r()) == ""
    assert ws.cache_tag(_r(systems="G")) == "G"
    assert ws.cache_tag(_r(systems="G", el_mask=15)) == "G_el15"
    assert ws.cache_tag(_r(e4_min_sats=7)) == ""                 # E4 only: not part of the daily processing
    assert ws.cache_root(tmp_path, "cote", 2024).name == "COTE_2024"
    assert ws.cache_root(tmp_path, "cote", 2024, "G_el15").name == "COTE_2024__G_el15"


def test_runner_and_plan_use_the_tagged_cache(tmp_path):
    from vtecstudio import runner
    r = _r(systems="G")
    r.output_root = str(tmp_path)
    ctx = runner.Context(recipe=r, profile={}, out_dir=tmp_path, run_dir=tmp_path / "run", plan=[])
    assert ctx.cache_root(2024).name == "COTE_2024__G"
    ctx2 = runner.Context(recipe=_r(), profile={}, out_dir=tmp_path, run_dir=tmp_path / "run2", plan=[])
    assert ctx2.cache_root(2024).name == "COTE_2024"
    # the period folder of each configuration links to its own cache
    assert ws.is_link(ctx.year_root(2024) / "outputs" / "P3_01" / "days")
    assert (ctx.year_root(2024) / "outputs" / "P3_01" / "days").resolve() == \
        (tmp_path / "_cache" / "COTE_2024__G" / "outputs" / "P3_01" / "days").resolve()


def _period_with_run(tmp_path, recipe) -> Path:
    p = tmp_path / "COTE_2024_DOY077"
    (p / "outputs" / "FINAL").mkdir(parents=True)
    (p / "runs" / "20261214_100000").mkdir(parents=True)
    recipe.save(p / "runs" / "20261214_100000" / "recipe.json")
    return p


def test_products_conflict(tmp_path):
    p = _period_with_run(tmp_path, _r())
    assert confchange.products_conflict(_r(), p) == []
    ch = confchange.products_conflict(_r(systems="G", el_mask=15), p)
    assert "systems: GPS + GLONASS -> GPS only" in ch and "elevation mask: 10 -> 15" in ch
    new = _r()
    new.step_options = {"P3_02_C2": {"m4_iterate": False, "force": True}, "_station": {"x": 1}}
    assert confchange.products_conflict(new, p) == ["option 'm4_iterate' of step P3_02_C2: default -> False"]
    assert confchange.products_conflict(_r(systems="G"), tmp_path / "nothing") == []
    assert confchange.suggest_name(_r(systems="G", el_mask=15), tmp_path, p) == "GPS_el15"
    (tmp_path / "COTE_2024_DOY077_GPS").mkdir()
    assert confchange.suggest_name(_r(systems="G"), tmp_path, p) == "GPS2"
    assert confchange.suggest_name(_r(), tmp_path, p) == "run2"


def _sopt(**k):
    base = dict(site="COTE", year=2014, data_root="d", results="r", days=[], obs_folder="", ref_doy=0,
                gps_l1_code="C1C", characterise=True, reference=True)
    base.update(k)
    return SimpleNamespace(**base)


def test_station_conflict_and_copy(tmp_path):
    root = tmp_path / "_station" / "COTE" / "2014"
    for d in ("tables", "FIGURES", "days", "char"):
        (root / d).mkdir(parents=True)
        (root / d / "a.txt").write_text("x")
    assert confchange.station_conflict(_sopt(), root) == []                 # no manifest yet
    (root / "manifest.json").write_text(json.dumps({"site": "COTE"}))
    assert confchange.station_conflict(_sopt(), root) == []                 # made before v0.22.14
    (root / "manifest.json").write_text(json.dumps({"settings": json.loads(json.dumps(
        confchange.station_settings(_sopt()), default=str))}))
    assert confchange.station_conflict(_sopt(), root) == []
    ch = confchange.station_conflict(_sopt(days=[1, 2, 3], ref_doy=77), root)
    assert any(c.startswith("days: every day found ->") for c in ch) and any("reference day" in c for c in ch)
    kept = confchange.keep_station_copy(root)
    assert kept.name.startswith("2014_kept_")
    assert (kept / "tables" / "a.txt").exists() and (kept / "manifest.json").exists()
    assert not (kept / "days").exists() and not (kept / "char").exists()     # shared per-day scans not copied
    assert (root / "days" / "a.txt").exists()                               # the original is untouched


def test_gui_wiring():
    src = Path(__import__("vtecstudio.gui.app", fromlist=["x"]).__file__).read_text(encoding="utf-8")
    assert "def conflict_dialog(" in src and "def checked_run():" in src
    assert "confchange.products_conflict" in src and "confchange.station_conflict" in src
    assert "_run_now():\n            checked_run()" in src
