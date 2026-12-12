"""v0.22.1: the start page replaces the start window - welcome + 1 New station / 2 Continue / 3 Start clean on the
page itself (nothing locked behind a pop-up), always reachable again; locked while a run is going on. 'Extract a
period' no longer in the top bar (Results tab, start-page card and done banner keep it)."""
import asyncio
import json
from pathlib import Path

from nicegui.testing.user_simulation import user_simulation

from vtecstudio import projects
from vtecstudio.gui import app as gapp
from vtecstudio.recipe import Recipe


def _out(tmp: Path) -> Path:
    out = tmp / "res"
    tro = Recipe(site="TRO1", years=[2024], doy_ranges="1-10", data_root=str(tmp / "d_tro1"), output_root=str(out),
                 steps=[], figures=[])
    per = out / "TRO1_2024_DOY001-010"
    tro.save(per / "runs" / "20261210_100000" / "recipe.json")
    (per / "runs" / "20261210_100000" / "summary.json").write_text(json.dumps({"score": 97.6}))
    (per / "outputs" / "FINAL").mkdir(parents=True)
    (per / "outputs" / "FINAL" / "TRO1_2024_daily_summary.csv").write_text("x\n")
    onsa = Recipe(site="ONSA", years=[2024], doy_ranges="1-5", data_root=str(tmp / "d_onsa"), output_root=str(out),
                  steps=[], figures=[])
    projects.remember(onsa)
    return out


def test_score_in_project_list(tmp_path):
    by = {e["site"]: e for e in projects.find(_out(tmp_path))}
    assert by["TRO1"]["score"] == 98 and by["ONSA"]["score"] is None


def test_start_page_choices_back_and_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("VTEC_OFFLINE", "1")
    out = _out(tmp_path)

    async def scenario():
        studio = gapp.Studio()
        studio.r = Recipe(site="ONSA", years=[2024], doy_ranges="1-5", data_root=str(tmp_path / "d_onsa"),
                          output_root=str(out), steps=[], figures=[])
        async with user_simulation(root=lambda: gapp.build(studio)) as user:
            await user.open("/")
            await user.should_not_see("Welcome back")                    # no pop-up window any more
            await user.should_see("Welcome to VTEC Studio")
            for t in ("1 · New station", "2 · Continue", "3 · Start clean", "Open now: station ONSA"):
                await user.should_see(t)
            await user.should_not_see(marker="hdr_extract")              # removed from the top bar
            await user.should_see(marker="res_tab_ext")                 # still a tab of Results
            user.find(marker="start_continue").click()                   # the list opens on the page
            await user.should_see("TRO1 · 2024 · DOY 001-010 · 10 days")
            await user.should_see("last run score 98")
            user.find(marker="start_back").click()                       # a wrong choice: back
            await user.should_see("1 · New station")
            user.find(marker="nav_station").click()                      # the steps are open without choosing
            await user.should_see("The station's files and receiver")
            user.find(marker="hdr_home").click()                         # top bar: back to the start page
            await user.should_see("1 · New station")
            user.find(marker="start_continue").click()
            i = next(i for i, e in enumerate(projects.find(out)) if e["site"] == "TRO1")
            user.find(marker=f"start_open_{i}").click()
            await asyncio.sleep(0.3)
            assert studio.r.site == "TRO1" and studio.goto is None        # opened, then its next step is shown
            await user.should_see("Satellites and products of the year")   # first step not done: 2 Global data
    asyncio.run(scenario())


def test_start_choices_locked_while_running(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("VTEC_OFFLINE", "1")
    out = _out(tmp_path)

    async def scenario():
        studio = gapp.Studio()
        studio.r = Recipe(site="ONSA", years=[2024], doy_ranges="1-5", data_root=str(tmp_path / "d_onsa"),
                          output_root=str(out), steps=[], figures=[])
        studio.busy = "station"
        async with user_simulation(root=lambda: gapp.build(studio)) as user:
            await user.open("/")
            await user.should_see(marker="start_busy")
            await user.should_see("Running: 3 · Station check")
            card = next(iter(user.find(marker="start_new").elements))
            assert "off" in card.classes
            user.find(marker="start_new").click()                        # ignored while running
            await asyncio.sleep(0.2)
            assert studio.r.site == "ONSA"
            user.find(marker="factory_reset").click()                    # top-bar Start clean: locked too
            await user.should_not_see(marker="factory_reset_confirm")
            user.find(marker="start_running").click()
            await user.should_see("The station's files and receiver")
    asyncio.run(scenario())
