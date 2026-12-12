"""v0.22.0 - Help: mathematical description of the models (typeset equations), plots with figure file and CSV data;
Results page: only the current station."""
import asyncio
import re
from datetime import date
from pathlib import Path

from vtecstudio import registry, storm
from vtecstudio import workspace as ws
from vtecstudio.gui import helpfigs, helpmath
from vtecstudio.recipe import Recipe


def test_model_equations_typeset():
    assert helpmath.failed_equations() == []                         # every formula renders with matplotlib mathtext
    html = helpmath.math_html(helpmath.MODELS_MATH)
    assert "$$" not in html and html.count("data:image/png;base64,") > 100
    for must in ("M0 - PyTECGg baseline", "M3 - the program", "M4 - M3 with a running 31-day prior", "E4 - storm",
                 "0.9782", "506.7", "30-min batch", "d-15", "sin^2 el", "rotated-map", "level term", "Approximations"):
        assert must in helpmath.MODELS_MATH, must
    from vtecstudio.gui import help as helpdoc
    pages = helpdoc.pages(registry.load())
    assert "data:image/png" in pages["Models"] and "The models and geometries you can choose" in pages["Models"]
    assert "Plots: files and data" in pages


def test_every_figure_has_description_and_data():
    from vtecstudio import globalprod, stationprod
    from vtecstudio.gui.guide import STORM_FIGS
    cat = registry.load()
    ids = {f.id for st in cat.steps.values() for f in st.figures} | set(globalprod.FIGS) | set(stationprod.FIGS) \
        | set(STORM_FIGS)
    rows = helpfigs.all_figures(cat)
    assert {r[0] for r in rows} == ids and len(rows) == len(ids)
    for fid in ids:
        assert fid in helpfigs.FIG_DATA or fid in helpfigs.REFDAY, fid
    md = helpfigs.markdown_figures(cat, None)
    for fid in ids:
        assert f"| {fid} |" in md, fid
    assert "validation_daily_&lt;year&gt;.csv" in md and "L2_6_receiver_dcb_&lt;year&gt;.csv" in md


def test_plots_page_shows_real_paths(tmp_path):
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    from test_storm import make_product
    r = Recipe(site="COTE", years=[2024], doy_ranges="66-84", output_root=str(tmp_path / "out"))
    per = ws.period_root(tmp_path / "out", "COTE", 2024, ws.doys_of(r, 2024), "")
    make_product(per, range(66, 85), 75)
    storm.analyse(per, "COTE", storm.StormOptions(storm_date=date(2024, 3, 15), n_quiet=4), say=lambda m: None)
    other = tmp_path / "out" / "POTS_2024_DOY066-084" / "outputs" / "STORM" / "2024-03-15"   # another station
    other.mkdir(parents=True)
    (other / "ST1_POTS_storm_timeseries_20240315.jpg").write_bytes(b"x")
    md = helpfigs.markdown_figures(registry.load(), r)
    st1 = next(ln for ln in md.splitlines() if ln.startswith("| **ST1**"))
    assert str(per / "outputs" / "STORM" / "2024-03-15" / "storm_5min.csv") in st1 and "_data.txt" in st1
    assert "POTS" not in st1
    f19 = next(ln for ln in md.splitlines() if ln.startswith("| F19 "))
    assert "(19 files" in f19 and str(per / "outputs" / "FINAL" / "COTE_2024066_vtec.csv.gz") in f19
    fr1 = next(ln for ln in md.splitlines() if ln.startswith("| FR1 "))
    assert "not made yet" in fr1


def test_results_only_current_station(tmp_path, monkeypatch):
    from nicegui.testing.user_simulation import user_simulation
    from vtecstudio.gui import app as gapp
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("VTEC_OFFLINE", "1")
    out = tmp_path / "out"
    for name in ("TRO1_2024_DOY001-010", "POTS_2024_DOY001-366", "ONSA_2024_DOY001-366"):
        (out / name / "outputs" / "FINAL").mkdir(parents=True)
    for st in ("TRO1", "POTS"):
        (out / "_station" / st / "2024").mkdir(parents=True)
        (out / "_station" / st / "2024" / f"station_{st}_2024_report.html").write_text("x")

    async def scenario():
        studio = gapp.Studio()
        studio.r = Recipe(site="TRO1", years=[2024], doy_ranges="1-10", output_root=str(out),
                          data_root=str(tmp_path / "data"), steps=[], figures=[])
        async with user_simulation(root=lambda: gapp.build(studio)) as user:
            await user.open("/")
            user.find(marker="nav_results").click()
            await user.should_see("TRO1  2024  DOY001-010")
            await user.should_not_see("POTS  2024  DOY001-366")
            await user.should_not_see("station POTS 2024")
            await user.should_see(marker="results_scope")
            sc = next(iter(user.find(marker="results_scope").elements)).text
            assert "Showing only TRO1" in sc and "ONSA" in sc and "POTS" in sc
            next(iter(user.find(marker="results_all").elements)).value = True
            await user.should_see("POTS  2024  DOY001-366")
            await user.should_see("ONSA  2024  DOY001-366")
    asyncio.run(scenario())
