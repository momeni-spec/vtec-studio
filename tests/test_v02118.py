"""v0.21.18 - reminders M2, M4-M10: crossing note (P3_05), text type of the DDM cache, storm folders _2, confirmation of
'Prepare these days', no empty band above figure titles, quiet-day options (IQD, 27-day median), Start clean
warning, 0.000 fields not counted as recorded in the station check scan."""
import asyncio
import gzip
import io
import warnings
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from vtecstudio import kpindex, obsscan, storm
from vtecstudio.steps import cells

DATA = Path(__file__).parent / "data"


# ---------------------------------------------------------------- M2
def _note_fn():
    ns = {}
    exec(cells.CROSS_NOTE_FN, ns)
    return ns["_vtec_cross_note"]


def test_crossing_note_sides():
    f = _note_fn()
    h = [350, 400, 450, 500, 600, 700, 800, 900]
    assert f(h, [0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4]).startswith("below 350 km")       # TRO1 June: optimum < 350 km
    assert f(h, [-4, -3.5, -3, -2.5, -2, -1.5, -1, -0.5]).startswith("above 900 km")
    assert f(h, [1, -1, 2, 3, 4, 5, 6, 7]) == "inside the grid"
    assert f(h, [3, 2, 1, 0.5, 1, 2, 3, 4]).startswith("none (mean + at every height, smallest |mean| 0.50 TECU at 500")
    assert f([350], [1.0]) == "too few heights"


def test_crossing_note_in_both_cells():
    for spec, n in (("P3_05_height#0", 2), ("P3_05_height#1", 4)):
        code, k = cells.cross_note(cells.cell_source(spec))
        assert k == n, (spec, k)
        assert code.startswith(cells.CROSS_NOTE_FN) and "H_cross_note" in code
        compile(code, spec, "exec")
    from vtecstudio import planner, registry
    cat = registry.load()
    src = planner.cell_src(cat, "P3_05_C2")                 # in the code fingerprint: the step runs once more
    assert src.endswith(cells.ADAPT_REV["P3_05_C2"]) and planner.cell_src(cat, "P3_03_C6") == \
        cells.cell_source("P3_03_export#6")


# ---------------------------------------------------------------- M4
def test_ddm_cache_read_as_text():
    assert cells.cell_source("P3_03_export#6").count(cells.DDM_CACHE_DTYPE[0]) == 1
    n = 300000
    df = pd.DataFrame({"doy": np.ones(n, int), "src": "VEq", "band": np.nan, "hour": 1, "vtec": 1.0, "n": 3, "flag": ""})
    df.loc[n - 5:, "flag"] = "fit:F"
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    ns = {"pd": pd, "OPT": {"use_cache": True}}
    buf.seek(0)
    ns["f_h"] = buf
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        exec(cells.DDM_CACHE_DTYPE[1].replace("f_h.exists()", "True"), ns)
    assert (ns["H"].flag == "fit:F").sum() == 5


# ---------------------------------------------------------------- M5 + M8
def _product(tmp_path, days, storm_doy):
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    from test_storm import make_product
    make_product(tmp_path, days, storm_doy=storm_doy)


def test_storm_folder_per_setting(tmp_path):
    _product(tmp_path, range(60, 85), 75)
    o1 = storm.StormOptions(storm_date=date(2024, 3, 15), days_before=1, days_after=1, n_quiet=4)
    a = Path(storm.analyse(tmp_path, "COTE", o1, say=lambda m: None)["out_dir"])
    msgs = []
    b = Path(storm.analyse(tmp_path, "COTE", o1, say=msgs.append)["out_dir"])
    assert a == b and a.name == "2024-03-15" and any("same settings" in m for m in msgs)
    o2 = storm.StormOptions(storm_date=date(2024, 3, 15), days_before=1, days_after=1, n_quiet=3)
    c = Path(storm.analyse(tmp_path, "COTE", o2, say=lambda m: None)["out_dir"])
    assert c.name == "2024-03-15_2" and (a / "ST1_COTE_storm_timeseries_20240315.jpg").exists()
    (a / storm.OPTIONS_FILE).unlink()                           # a folder of an older version: never overwritten
    d, why = storm.storm_dir(tmp_path, o1)
    assert d.name == "2024-03-15_3" and "new folder" in why


def test_quiet_median27_and_iqd(tmp_path, monkeypatch):
    _product(tmp_path, range(45, 80), 75)
    o = storm.StormOptions(storm_date=date(2024, 3, 15), days_before=1, days_after=1, quiet_mode="median27")
    cov = storm.coverage(tmp_path, "COTE", o)
    assert max(cov["quiet_candidates"]) == 73 and min(cov["quiet_candidates"]) >= 47        # 27 days before DOY 74
    assert 68 not in cov["quiet_candidates"]                                                  # flagged day out
    s = storm.analyse(tmp_path, "COTE", o, say=lambda m: None)
    assert s["quiet_doys"] == cov["quiet_candidates"] and "27 days" in s["quiet_rule"]
    # International Quiet Days: rank 1 first, then the nearest; only days the product has
    monkeypatch.setattr(kpindex, "iqd_doys", lambda y, n=5: {70: 2, 78: 1, 30: 1, 66: 3, 79: 4})
    o = storm.StormOptions(storm_date=date(2024, 3, 15), days_before=1, days_after=1, quiet_mode="iqd", n_quiet=3)
    s = storm.analyse(tmp_path, "COTE", o, say=lambda m: None)
    assert s["quiet_doys"] == [78, 70, 66] and "International Quiet Days" in s["quiet_rule"]

    def no_net(y, n=5):
        raise RuntimeError("offline")
    monkeypatch.setattr(kpindex, "iqd_doys", no_net)
    msgs = []
    s = storm.analyse(tmp_path, "COTE", o, say=msgs.append)
    assert len(s["quiet_doys"]) == 3 and any("automatic choice is used instead" in m for m in msgs)


def test_parse_gfz_quiet_days():
    t = ("# header line\n"
         " Jan 2024    7  13   6  17   8    12  27   5  21  26     3*  1*  2* 24* 29*\n"
         " Mar 2024   17  16  30  11  20    18   2  29  12   6K   24  23   3  25  21 \n"
         " May 2024   22  28   9   4K 25     8  29  20   7  14    11  10  12   2  13 \n")
    q = kpindex.parse_qd(t, 2024)
    assert sorted(q) == [1, 3, 5] and q[5]["Q"][:5] == [(22, ""), (28, ""), (9, ""), (4, "K"), (25, "")]
    assert q[3]["Q"][9] == (6, "K") and q[1]["D"][0] == (3, "*")
    assert kpindex.parse_qd(t, 2023) == {}


# ---------------------------------------------------------------- M7
def test_data_line_just_above_the_title(tmp_path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from vtecstudio import provenance
    provenance.reset()
    src = tmp_path / "t.csv"
    pd.DataFrame({"a": [1]}).to_csv(src)
    pd.read_csv(src)
    fig, axs = plt.subplots(4, 1, figsize=(12, 10))
    axs[0].set_title("a title")
    fig.savefig(tmp_path / "f.png", bbox_inches="tight")
    txt = getattr(fig, "_vtec_src", None)
    if txt is None:
        pytest.skip("no data line drawn in this test environment")
    title_top = axs[0].title.get_window_extent(fig.canvas.get_renderer()).y1 / fig.bbox.height
    assert txt.get_position()[1] < 0.95 and txt.get_position()[1] - title_top < 0.02    # was 0.999: an empty band


# ---------------------------------------------------------------- M10
def test_zero_fields_not_recorded(tmp_path):
    txt = gzip.decompress((DATA / "TRO100NOR_S_20240770000_01D_30S_MO_0130-0150.rnx.gz").read_bytes())
    f = tmp_path / "TRO100NOR_S_20240770000_01D_30S_MO.rnx"
    f.write_bytes(txt)
    r = obsscan.scan(f, datetime(2024, 3, 17))
    assert r["n_zero_fields"] > 0
    # the counted L2W fields are exactly those with a non-zero value
    lines = txt.decode("latin-1").splitlines()
    k = next(i for i, ln in enumerate(lines) if "SYS / # / OBS TYPES" in ln and ln.startswith("G"))
    types = lines[k][7:60].split() + (lines[k + 1][7:60].split() if "SYS / # / OBS TYPES" in lines[k + 1] and
                                      not lines[k + 1][0].strip() else [])
    j = types.index("L2W")
    n = sum(1 for ln in lines if ln[:1] == "G" and ln[1:3].isdigit() and ln[3 + 16 * j:17 + 16 * j].strip()
            and float(ln[3 + 16 * j:17 + 16 * j]) != 0)
    assert r["presence"][("G", "L2W")] == n
    hat = pytest.importorskip("hatanaka")
    c = tmp_path / "TRO100NOR_S_20240770000_01D_30S_MO.crx"
    c.write_bytes(hat.rnx2crx(txt))
    rc = obsscan.scan(c, datetime(2024, 3, 17))
    assert rc["header"]["crinex_version"] and rc["presence"] == r["presence"]
    assert rc["n_zero_fields"] == r["n_zero_fields"]
    from vtecstudio import stationprod
    assert stationprod.CODE >= 4                                # stored station-check days are scanned again


# ---------------------------------------------------------------- M6 + M9 (GUI)
def test_prepare_asks_and_clean_warns(tmp_path, monkeypatch):
    from nicegui.testing.user_simulation import user_simulation
    from vtecstudio.gui import app as gapp
    from vtecstudio.recipe import Recipe
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("VTEC_OFFLINE", "1")

    async def scenario():
        studio = gapp.Studio()
        studio.r = Recipe(site="TRO1", years=[2024], doy_ranges="1-10", output_root=str(tmp_path / "out"),
                          data_root=str(tmp_path / "data"), steps=[], figures=[])
        async with user_simulation(root=lambda: gapp.build(studio)) as user:
            await user.open("/")
            user.find(marker="nav_storm").click()
            await user.should_see("Prepare these days (VTEC products)")
            user.find("Prepare these days (VTEC products)").click()
            await user.should_see("Change the period of the project?")
            await user.should_see(marker="prepare_summary")
            assert studio.r.doy_ranges == "1-10"                       # nothing changed before 'Change'
            user.find(marker="prepare_ok").click()
            await asyncio.sleep(0.2)
            assert studio.r.doy_ranges != "1-10" and "P3_03_C5" in studio.r.steps
            user.find(marker="factory_reset").click()
            next(iter(user.find(marker="clean_level").elements)).value = "results"     # the level that deletes
            await user.should_see(marker="clean_warning")
            w = next(iter(user.find(marker="clean_warning").elements))
            assert "<b>TRO1</b>" in w.content
    asyncio.run(scenario())
