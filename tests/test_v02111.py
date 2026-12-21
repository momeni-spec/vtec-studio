"""v0.21.11 - TRO1 2024 full-year run (4.75 h): COTE traces, P3_05 on the POTS GIM folder, F14a quiet window over a
missing day, the 4.5 'please wait' notice, missing days and what they change. One test per problem found."""
import json
import time
from pathlib import Path

import pandas as pd

from vtecstudio import datacheck, registry, runcheck, runner
from vtecstudio.datacheck import ItemStatus
from vtecstudio.recipe import Recipe
from vtecstudio.steps import cells

NB = Path(__file__).resolve().parents[1] / "legacy" / "notebooks"


def _cell(nb: str, needle: str) -> str:
    for c in json.loads((NB / nb).read_text(encoding="utf-8"))["cells"]:
        s = "".join(c["source"])
        if c["cell_type"] == "code" and needle in s:
            return s
    raise AssertionError(f"{needle!r} not in {nb}")


def test_run_works_on_a_frozen_recipe(monkeypatch):
    """The TRO1 run took the POTS GIM folder in P3_05 and lost the station position in P3_03 Cell 2: the running steps
    shared the recipe object of the GUI, which was changed during the run. The run must use its own copy."""
    seen = {}

    def fake(recipe, cat, plan, state, log_head=None):
        seen["r"] = recipe
        return state
    monkeypatch.setattr(runner, "_start_one", fake)
    r = Recipe(site="TRO1", years=[2024], doy_ranges="1-3", data_root="D:/data/TR01", folders={"gim": "x"})
    runner.start(r, registry.load(), [], runner.RunState())
    assert seen["r"] is not r
    r.data_root, r.folders["gim"] = "D:/data/POTS", "y"               # the GUI changes the project during the run
    assert seen["r"].data_root == "D:/data/TR01" and seen["r"].folders["gim"] == "x"


def test_quiet_window_needs_every_day():
    """F14a: the automatic quiet window accepted a window with one day without data (TRO1: 176-185 with DOY 180)."""
    code = _cell("P3_03_export.ipynb", "Dipole frame")
    assert cells.QUIET_FULL[0] in code                                 # the original rule is still there to patch
    assert cells.QUIET_FULL[1] in code.replace(*cells.QUIET_FULL)


def test_readme_position_from_the_station_file():
    """P3_03 Cell 1: 'station position: nan' - it looked for COTE's RINEX 2 file names only."""
    code = _cell("P3_03_export.ipynb", "f_readme = OUT")
    assert cells.README_OBS[0] in code and cells.README_XYZ[0] in code
    new = code.replace(*cells.README_OBS).replace(*cells.README_XYZ)
    assert "VTEC_OBS_FILE" in new and "except (OSError, ValueError)" in new
    compile(new, "cell", "exec")


def test_file_names_in_text_use_the_station():
    t = ("  COTE_2024DDD_vtec.csv.gz   one row\n  COTE_YYYYDDD_veq.csv\nREADME_COTE_2024_VTEC.txt\n"
         "env COTE_PROJECT and COTE_DAYS stay")
    out = cells.station_text(t, "TRO1")
    assert "TRO1_2024DDD_vtec" in out and "TRO1_YYYYDDD_veq" in out and "README_TRO1_2024" in out
    assert "COTE_PROJECT" in out and "COTE_DAYS" in out


def test_readme_rewritten_for_the_station(tmp_path):
    f = tmp_path / "README_TRO1_2024_VTEC.txt"
    f.write_text("COTE 2024 - FINAL\nStation: COTE  receiver\n  COTE_2024DDD_veq.csv   5-min VEq above COTE\n"
                 "  sdtot_*  ... (daily offsets minus a 31-day running median; GIM days none excluded because the\n"
                 "           GIM is poorly constrained near COTE then). L contains\n", encoding="utf-8")
    cells.fix_readmes(tmp_path, "TRO1", time.time() - 5)
    t = f.read_text(encoding="utf-8")
    assert "COTE" not in t and "Station: TRO1" in t and "TRO1_2024DDD_veq.csv" in t and "above TRO1" in t
    assert "no GIM day excluded)" in t


def test_missing_position_is_a_problem(tmp_path):
    """Without the station position a cell keeps COTE's (MLAT -79.86): reported, score at most LOW."""
    o = tmp_path / "outputs" / "P3_01"
    o.mkdir(parents=True)
    pd.DataFrame({"doy": [1, 2, 3, 4], "status": ["ok", "ok", "missing obs", "ok"],
                  "message": ["", "", "no observation file for DOY 3", ""],
                  "veq_M3_mean_mslm": [10, 11, None, 12]}).to_csv(o / "batch_status.csv", index=False)
    chk = runcheck.products(tmp_path, {"P3_03_C2": "ok"}, n_days=4, extra=["P3_03_C2: station position not found"])
    assert any("station position not found" in p for p in chk["problems"])
    assert chk["score"] <= 64
    assert any("(DOY 003)" in p and "nothing is filled in" in p for p in chk["nodata"])   # v0.22.8: not a problem


def test_impact_of_missing_days():
    cat = registry.load()
    plan = ["P3_01_C2", "P3_02_C1", "P3_03_C2", "P3_03_C4", "P3_05_C2"]
    obs = ItemStatus("obs", "Observation files", "", 366, 359, missing=[f"2024 DOY {d:03d}" for d in
                                                                         (180, 201, 202, 207, 208, 209, 366)],
                     used_by=["P3_01_C2"])
    txt = datacheck.impact_markdown(obs, cat, plan)
    assert "2024 DOY 180, 201-202, 207-209, 366" in txt and "NO VTEC" in txt and "Nothing is interpolated" in txt
    assert "F14a" in txt and "F19b" in txt and "F06" in txt
    gim = ItemStatus("gim", "CODE GIM", "", 366, 365, missing=["2024 DOY 100"], used_by=["P3_02_C1"])
    assert "does not use the GIM" in datacheck.impact_markdown(gim, cat, plan)
    assert datacheck.impact(ItemStatus("obs", "x", "", 1, 1), cat, plan) == []


def test_check_wait_notice_in_the_gui():
    """4.5: the data check runs in the background with a 'please wait' notice, removed when it ends / 4.6 opens."""
    src = (Path(__file__).resolve().parents[1] / "vtecstudio" / "gui" / "app.py").read_text(encoding="utf-8")
    from vtecstudio.gui import app as gapp
    assert "please wait a moment" in gapp.CHECK_WAIT
    assert "spinner=True, timeout=None" in src and "run.io_bound(datacheck.check" in src
    assert 'wiz["drop_check_note"]()' in src and "the data check is still running" in src


def test_bottleneck_warning_silenced():
    src = (Path(cells.__file__)).read_text(encoding="utf-8")
    assert "ignore:Pandas requires version:UserWarning" in src


def test_missing_days_help():
    from vtecstudio.gui import help as h
    assert "Missing days" in h.pages(registry.load())
    assert "nothing is filled in" in h.MISSING.lower() or "No model fills it" in h.MISSING


def test_gui_data_check_shows_missing_days_and_impact(tmp_path, monkeypatch):
    """4.5 with DOY 3 missing: the check runs in the background, then lists DOY 003 and what it changes."""
    import asyncio
    from nicegui.testing.user_simulation import user_simulation
    from tests.test_core import make_data
    from vtecstudio.gui import app as gapp
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("VTEC_OFFLINE", "1")
    make_data(tmp_path / "data", [1, 2, 4, 5])

    async def scenario():
        studio = gapp.Studio()
        studio.r = Recipe(years=[2024], doy_ranges="1-5", data_root=str(tmp_path / "data"),
                          output_root=str(tmp_path / "out"), steps=[], figures=[])
        async with user_simulation(root=lambda: gapp.build(studio)) as user:
            await user.open("/")
            user.find(marker="nav_pipe").click()
            await user.should_see("Analyses")
            for n in (3, 4, 5):
                user.find(marker=f"next{n}").click()
                await asyncio.sleep(0.1)
            await user.should_see("default values")
            user.find(marker="next6").click()
            await user.should_see("files missing")
            await user.should_see("2024 DOY 3")
            await user.should_see("What the 1 missing files change")
            assert not studio.data_ok()
    asyncio.run(scenario())
