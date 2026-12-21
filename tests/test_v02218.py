"""v0.22.18 (16 Dec 2026, user request after SOD3): (1) opening a layer shows an EMPTY black log window - the log of
an earlier run of that layer (or of another station) is not shown again; it stays in its log file (Log button). Not
while that layer is running. (2) The green / amber box 'what is already in the results folder' had its own Run / Run
again buttons under the page's Run button - two Run buttons, one of them active while the layer ran. The box is now
information only, says that it is about an EARLIER run, and is hidden while the layer runs; 'Use it' sits in the Run
row and is disabled during a run."""
import asyncio
import inspect
import json
from pathlib import Path

from nicegui.testing import user_simulation

from vtecstudio import stationprod as sp, sysres
from vtecstudio.gui import app as gapp
from vtecstudio.recipe import Recipe


def _el(user, marker):
    from nicegui import ElementFilter
    with user.client:
        return list(ElementFilter(marker=marker, only_visible=False))[0]       # the log is hidden until a run


def _lines(user, marker):
    return [c.text for c in _el(user, marker).default_slot.children]


def _station_done(out: Path, site="ONS1"):
    so = sp.root(out, site, 2024)
    (so / "days").mkdir(parents=True)
    (so / "manifest.json").write_text(json.dumps({"days": 3, "time": "2026-12-12 13:35", "made_by": "v0.22.1"}))
    (so / "summary.json").write_text(json.dumps({"score": 90, "grade": "HIGH", "errors": [], "problems": []}))
    for d in (1, 2, 3):
        (so / "days" / f"{d:03d}.json").write_text("{}")
    sysres.record(out, "station", 366, 13926, 2900, site)


def test_layer_log_is_empty_when_the_layer_is_opened(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("VTEC_OFFLINE", "1")
    out = tmp_path / "res"
    _station_done(out)
    (tmp_path / "data").mkdir()

    async def scenario():
        studio = gapp.Studio()
        studio.r = Recipe(site="ONS1", years=[2024], doy_ranges="1-3", data_root=str(tmp_path / "data"),
                          output_root=str(out), steps=[], figures=[])
        async with user_simulation(root=lambda: gapp.build(studio)) as user:
            await user.open("/")
            user.find(marker="nav_station").click()
            await user.should_see(marker="station_done_title")
            el = _el(user, "station_logwin")
            el.push("L2.1 reading the observation files: 5 of 366 days done (an earlier run)")
            assert _lines(user, "station_logwin")
            user.find(marker="nav_global").click()                 # another layer
            user.find(marker="nav_station").click()                # back: empty log
            await asyncio.sleep(0.2)
            assert _lines(user, "station_logwin") == []
            el.push("a line of the run now")                       # re-clicking the same layer keeps it
            user.find(marker="nav_station").click()
            assert _lines(user, "station_logwin") == ["a line of the run now"]
            studio.set_busy("station")                             # running: never cleared
            user.find(marker="nav_global").click()
            user.find(marker="nav_station").click()
            assert _lines(user, "station_logwin") == ["a line of the run now"]
            studio.set_busy("")
    asyncio.run(scenario())


def test_earlier_result_box_has_no_run_button_and_use_it_is_in_the_run_row(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("VTEC_OFFLINE", "1")
    out = tmp_path / "res"
    _station_done(out)
    (tmp_path / "data").mkdir()

    async def scenario():
        studio = gapp.Studio()
        studio.r = Recipe(site="ONS1", years=[2024], doy_ranges="1-3", data_root=str(tmp_path / "data"),
                          output_root=str(out), steps=[], figures=[])
        async with user_simulation(root=lambda: gapp.build(studio)) as user:
            await user.open("/")
            user.find(marker="nav_station").click()
            await user.should_see("Earlier result in the results folder: Already done - score 90 / 100 (HIGH)")
            await user.should_see("This box is about the results an EARLIER run left in the folder")
            for m in ("station_done_use", "station_done_again", "station_done_run"):
                await user.should_not_see(marker=m)
            use = list(user.find(marker="station_use").elements)[0]
            run_b = list(user.find(marker="station_build").elements)[0]
            assert use.visible and use.parent_slot is run_b.parent_slot      # same row as Run
            studio.set_busy("station")                                       # another run going: both disabled
            await asyncio.sleep(0.8)
            assert not use.enabled and not run_b.enabled
            studio.set_busy("")
            await asyncio.sleep(0.8)
            assert use.enabled and run_b.enabled
            user.find(marker="station_use").click()                          # 'Use it' only changes the page
            await user.should_see("Plan and run")
    asyncio.run(scenario())


def test_card_function_is_information_only():
    src = inspect.getsource(gapp.done_state_card)
    assert "ui.button" not in src
    for key in ("global", "station", "storm", "pipe"):
        assert f'wiz["{key}_clearlog"]' in inspect.getsource(gapp) or key == "pipe" and '"pipe_clearlog"' in \
            inspect.getsource(gapp)
