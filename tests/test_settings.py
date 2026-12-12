"""v0.7.1: settings report (History_settings) and factory reset."""
import asyncio
from pathlib import Path

from nicegui.testing.user_simulation import user_simulation

from vtecstudio import settings_report
from vtecstudio.recipe import Recipe


def test_settings_report(tmp_path):
    r = Recipe(years=[2024], doy_ranges="50-75", data_root=str(tmp_path / "data"), output_root=str(tmp_path / "out"),
               steps=["P3_03_R", "P3_03_S"], figures=["FR1", "FT1", "F10"], figure_formats=["jpg"],
               plot_from="2024-03-02", plot_to="2024-03-05", params={"el_mask": 15.0},
               step_options={"P3_03_R": {"threshold": 1.0}})
    p = settings_report.save(r, note="test")
    assert p.parent == tmp_path / "out" / "History_settings"
    assert p.name.startswith("settings_COTE_2024_DOY050-075_") and p.suffix == ".html"
    t = p.read_text(encoding="utf-8")
    for s in ("ROTI of the period", "Single CSV files of the period", "threshold", "<b>1.0</b>", "FT1",
              "not made", "2024-03-02 00:00 - 2024-03-05 00:00 UTC", "(changed)", str(tmp_path / "data"),
              "COTE_2024_DOY050-075", "jpg", "\"doy_ranges\": \"50-75\""):
        assert s in t, s


def test_factory_reset(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("VTEC_OFFLINE", "1")
    from vtecstudio.gui import app as gapp
    Recipe(years=[2023], doy_ranges="10-20", data_root="D:/x", output_root=str(tmp_path / "out"),
           steps=["P3_03_R"]).save(tmp_path / ".vtecstudio_last_recipe.json")

    async def scenario():
        studio = gapp.Studio()
        assert studio.r.data_root == "D:/x"
        async with user_simulation(root=lambda: gapp.build(studio)) as user:
            await user.open("/")
            studio.scan, studio.station = object(), {"site": "POTS"}               # traces of the old project
            user.find(marker="factory_reset").click()
            await user.should_see("Your data folder (RINEX, navigation, GIM, DCB files) is never changed or deleted.")
            user.find(marker="factory_reset_confirm").click()
            await asyncio.sleep(0.2)
        assert studio.r.data_root == "" and studio.r.steps == [] and studio.r.doy_ranges == ""
        assert studio.r.models == ["M0", "M3"] and studio.r.figures == []                 # nothing optional ticked
        assert studio.r.site == "" and studio.r.years == [] and studio.r.dates() == []   # no year, no day
        assert studio.scan is None and studio.station == {}                           # no trace of the old search
        assert not (tmp_path / ".vtecstudio_last_recipe.json").exists() or \
            Recipe.load(tmp_path / ".vtecstudio_last_recipe.json").data_root == ""
        assert list((tmp_path / "out" / "History_settings").glob("settings_*.html"))   # saved before the reset
    asyncio.run(scenario())


def test_start_clean_deletes_results_never_data(tmp_path):
    """Start clean, level 'results': only the app's folders of this project inside the results folder go; the data
    folder - even when it lies inside the results folder - and other stations stay."""
    from vtecstudio.gui import app as gapp
    out = tmp_path / "out"
    keep = [out / "data" / "POTS_2024" / "x.crx", out / "_station" / "WTZR" / "2024" / "t.csv",
            out / "WTZR_2024_DOY050-075" / "outputs" / "a.csv", tmp_path / "data2" / "obs.crx"]
    gone = [out / "_global" / "2024" / "t.csv", out / "_station" / "POTS" / "2024" / "t.csv",
            out / "POTS_2024_DOY050-075" / "outputs" / "a.csv", out / "_cache" / "POTS_2024" / "b.csv"]
    for f in keep + gone:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("x")
    s = gapp.Studio.__new__(gapp.Studio)
    s.r = Recipe(site="POTS", data_root=str(out / "data"), output_root=str(out))
    t = gapp.clean_targets(s, ["global", "station", "products", "cache"])
    assert sorted(p.name for p in t) == ["POTS", "POTS_2024", "POTS_2024_DOY050-075", "_global"]
    s.r.data_root = str(out / "_global")                  # a data folder that IS one of the app's folders
    assert "_global" not in [p.name for p in gapp.clean_targets(s, ["global"])]
    s.r.data_root = str(out)                              # data folder = results folder: nothing that contains it
    assert all(out in p.parents for p in gapp.clean_targets(s, ["global", "station", "products", "cache"]))
