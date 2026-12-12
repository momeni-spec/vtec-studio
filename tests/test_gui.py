"""GUI test with NiceGUI's simulated user (no browser needed): the wizard from panel 1 to Run, then going back."""
import asyncio
from pathlib import Path

from nicegui.testing.user_simulation import user_simulation

from tests.test_core import make_data
from vtecstudio.gui import app as gapp
from vtecstudio.recipe import Recipe


def test_wizard_flow(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)            # do not touch the real last-recipe file
    monkeypatch.setenv("VTEC_OFFLINE", "1")
    make_data(tmp_path / "data", range(1, 6))

    async def scenario():
        studio = gapp.Studio()
        studio.r = Recipe(years=[2024], doy_ranges="1-5", data_root=str(tmp_path / "data"),
                          output_root=str(tmp_path / "out"), steps=[], figures=[])
        async with user_simulation(root=lambda: gapp.build(studio)) as user:
            await user.open("/")
            await user.should_see("Overview")                       # start page: the six workflow steps
            await user.should_see("Station check")
            await user.should_see("Go on: 2 · Global data")          # project complete, nothing made yet
            user.find(marker="home_project").click()                 # page 1: Project (1.1 and 1.2 open)
            for t in ("Station, data and period", "Folders", "5 days selected", "Quick start"):
                await user.should_see(t)
            for _ in range(60):                                     # the data search of panel 1 runs in the background
                if studio.scan is not None:
                    break
                await asyncio.sleep(0.1)
            assert {k: len(g.hits) for k, g in studio.scan.groups.items()}["obs"] == 5
            await user.should_see("Observation files of the station (RINEX)")
            await user.should_see("Observation files of COTE found for 2024: DOY 001-005 (5 days)")
            user.find(marker="next_page_global").click()             # Next: Global data
            await user.should_see("Satellites and products of the year")
            user.find(marker="nav_pipe").click()                     # page 4: VTEC products, opens at 4.1
            await user.should_see("Analyses")
            await user.should_see("Always computed (mandatory)")
            user.find(marker="goal_roti").click()                    # choose by goal: ROTI ticks P3_03_R + plots
            await asyncio.sleep(0.1)
            assert "P3_03_R" in studio.r.steps and "FR1" in studio.r.figures
            user.find(marker="goal_roti").click()
            await asyncio.sleep(0.1)
            assert "P3_03_R" not in studio.r.steps and "FR1" not in studio.r.figures
            nxt3 = next(iter(user.find(marker="next3").elements))
            assert all(e.visible for e in (nxt3, *nxt3.ancestors()))  # 4.1 is the open panel
            studio.r.steps.append("P3_03_C6")                       # tick DDM: E4 / M4 come with it
            from vtecstudio import registry
            studio.r.models += registry.implied_models(studio.cat, studio.plan(), studio.r.models)
            assert "E4" in studio.r.models and "P3_03_C5" in studio.plan()
            for n in (3, 4, 5):
                user.find(marker=f"next{n}").click()
                if n == 3:
                    await user.should_see("Time span shown in the figures")      # panel 4: display range
            await user.should_see("default values")                  # 4.4: processing parameters
            user.find(marker="next6").click()
            await user.should_see("ready to run")                    # panel 7 checked the data when it opened
            assert studio.data_ok()
            user.find(marker="next7").click()
            await user.should_see("Results of this run")
            user.find(marker="next8").click()
            for _ in range(100):                                    # 4.7 makes the plan in the background
                if studio.last_plan is not None:
                    break
                await asyncio.sleep(0.1)
            await user.should_see("COTE_2024_DOY001-005")
            await user.should_see("computed for these days")
            user.find(marker="run").click()
            for _ in range(100):
                if studio.state.results and not studio.state.running:
                    break
                await asyncio.sleep(0.1)
            assert studio.state.results["P1_01"] == "ok"
            await asyncio.sleep(0.8)
            await user.should_see("Finished")
            assert (tmp_path / "out" / "COTE_2024_DOY001-005" / "runs").is_dir()
            user.find(marker="change3").click()                      # back to 4.1
            user.find(marker="next3").click()
            await user.should_see("Plots")
            user.find(marker="nav_home").click()                     # Overview: the project card
            await user.should_see("Open now: station COTE")

    asyncio.run(scenario())


def test_first_run_welcome(tmp_path, monkeypatch):
    """A first start (no saved settings): the welcome, no station shown, the start button opens the Project page."""
    from nicegui.testing.user_simulation import user_simulation
    from vtecstudio.gui import app as gapp
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    async def scenario():
        studio = gapp.Studio()
        assert studio.r.site == "" and studio.r.data_root == ""
        async with user_simulation(root=lambda: gapp.build(studio)) as user:
            await user.open("/")
            await user.should_see("Welcome")
            await user.should_see("Calibrated ionospheric TEC from any GNSS station")
            await user.should_not_see("COTE")
            user.find(marker="home_start").click()
            await user.should_see("Station, data and period")
            await user.should_see(marker="kp_hint")                    # no year yet: no Kp, only the hint
            await user.should_not_see("Observation files of")
            user.find(marker="back_home_1").click()                   # back to the start page
            await user.should_see("Start a new project")
    asyncio.run(scenario())
