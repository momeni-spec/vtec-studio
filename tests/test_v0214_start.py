"""v0.21.4: the start window - 1 New station, 2 Continue (list of the projects in the results folder), 3 Start clean.
Choices 1 and 2 must delete nothing."""
import asyncio
from pathlib import Path

from nicegui.testing.user_simulation import user_simulation

from vtecstudio import projects
from vtecstudio.gui import app as gapp
from vtecstudio.recipe import Recipe


def _results(tmp: Path) -> Path:
    """A results folder like the user's: POTS 2024 full year finished (layer 3 + one storm), TRO1 2024 checked only."""
    out = tmp / "VTEC_Studio_results"
    pots = Recipe(site="POTS", years=[2024], doy_ranges="1-366", data_root=str(tmp / "data_pots"),
                  output_root=str(tmp / "elsewhere"), steps=["P3_03_R"], figures=["FR1"])
    per = out / "POTS_2024_DOY001-366"
    pots.save(per / "runs" / "20261206_135200" / "recipe.json")
    (per / "outputs" / "FINAL").mkdir(parents=True)
    (per / "outputs" / "FINAL" / "POTS_2024_daily_summary.csv").write_text("x\n")
    (per / "outputs" / "STORM" / "2024-05-11").mkdir(parents=True)
    for d in ("_global/2024", "_station/POTS/2024", "_station/TRO1/2024"):
        (out / d).mkdir(parents=True)
    tro = Recipe(site="TRO1", years=[2024], doy_ranges="128-137", data_root=str(tmp / "data_tro1"),
                 output_root=str(out), steps=[], figures=[])
    assert projects.remember(tro) == out / "History_settings" / "projects" / "TRO1_2024_DOY128-137.json"
    return out


def test_find_lists_every_project_with_its_state(tmp_path):
    out = _results(tmp_path)
    found = projects.find(out)
    by = {e["site"]: e for e in found}
    assert set(by) == {"POTS", "TRO1"}
    assert by["POTS"]["label"] == "POTS · 2024 · DOY 001-366 · 366 days"
    assert by["POTS"]["global"] and by["POTS"]["station"] and by["POTS"]["products"]
    assert by["POTS"]["storms"] == ["2024-05-11"]
    assert by["POTS"]["recipe"].output_root == str(out)        # moved folder: the current one is used
    assert by["TRO1"]["station"] and not by["TRO1"]["products"] and by["TRO1"]["storms"] == []
    assert projects.find(tmp_path / "missing") == [] and projects.find("") == []


def _snapshot(root: Path) -> set:
    return {str(p.relative_to(root)) for p in root.rglob("*")}


def test_start_window_new_station_and_continue(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("VTEC_OFFLINE", "1")
    out = _results(tmp_path)
    before = _snapshot(out)

    async def scenario():
        studio = gapp.Studio()
        studio.r = Recipe(site="POTS", years=[2024], doy_ranges="1-366", data_root=str(tmp_path / "data_pots"),
                          output_root=str(out), steps=[], figures=[])
        async with user_simulation(root=lambda: gapp.build(studio)) as user:
            await user.open("/")
            for t in ("1 · New station", "2 · Continue", "3 · Start clean"):
                await user.should_see(t)
            user.find(marker="start_continue").click()               # 2: the list of the projects
            await user.should_see("POTS · 2024 · DOY 001-366 · 366 days")
            await user.should_see("TRO1 · 2024 · DOY 128-137 · 10 days")
            await user.should_see("storms: 2024-05-11")
            user.find(marker="start_back").click()
            await user.should_see("1 · New station")
            user.find(marker="start_continue").click()
            i = next(i for i, e in enumerate(projects.find(out)) if e["site"] == "TRO1")
            user.find(marker=f"start_open_{i}").click()               # open TRO1: its own settings come back
            await asyncio.sleep(0.2)
            assert studio.r.site == "TRO1" and studio.r.doy_ranges == "128-137"
            assert studio.r.data_root == str(tmp_path / "data_tro1")

        studio2 = gapp.Studio()                                      # next start: 1 New station
        studio2.r = Recipe(site="POTS", years=[2024], doy_ranges="1-366", data_root=str(tmp_path / "data_pots"),
                           output_root=str(out), steps=["P3_03_R"], figures=[])
        async with user_simulation(root=lambda: gapp.build(studio2)) as user:
            await user.open("/")
            user.find(marker="start_new").click()
            await asyncio.sleep(0.2)
            assert studio2.r.site == "" and studio2.r.data_root == "" and studio2.r.years == []
            assert studio2.r.output_root == str(out) and studio2.r.steps == ["P3_03_R"]   # choices kept
            assert studio2.goto is None                              # used by the reload: Project page opened
            await user.should_see("Station, data and period")

    asyncio.run(scenario())
    assert before <= _snapshot(out)                                  # nothing deleted by choices 1 and 2
