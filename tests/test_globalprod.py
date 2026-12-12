"""Layer 1 (global products of a year): real broadcast navigation of 2024 DOY 077 + synthetic GIM / DCB / OSB /
satellite metadata (tests/make_global.py)."""
import asyncio
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tests.make_global import make
from vtecstudio import globalprod as gp
from vtecstudio import rinex3


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("g")
    info = make(base / "data")
    o = gp.GOptions(year=2024, data_root=str(base / "data"), results=str(base / "res"), nav_mode="rebuild",
                    online=False)
    lines = []
    mf = gp.run(o, say=lines.append)
    return base, info, mf, lines


def test_parts_ok(built):
    base, info, mf, lines = built
    for pid, _, _ in gp.PARTS:
        assert mf["parts"][pid]["status"] == "ok", (pid, mf["parts"][pid])
    out = gp.root(base / "res", 2024)
    for f in ("FG1", "FG2", "FG3", "FG4", "FG5", "FG6"):
        assert list((out / "FIGURES").glob(f"{f}_*.jpg")), f
    assert (out / "global_2024_report.html").exists()


def test_inventory_and_calendar(built):
    base, info, mf, lines = built
    it = mf["parts"]["L1.1"]["items"]
    assert it["GPS navigation"] == "1/366" and it["GLONASS navigation"] == "1/366"
    assert it["GIM COD"] == "3/366" and it["GIM IGS"] == "1/366"
    assert it["CODE monthly DCB P1-P2"] == "31/366"          # March
    assert it["daily bias COD OSB"] == "1/366"
    C = pd.read_csv(gp.root(base / "res", 2024) / "tables" / "L1_1_calendar_2024.csv")
    assert C.set_index("item").loc["GPS navigation", "missing_doys"] == "1-76, 78-366"


def test_navigation_tables(built):
    base, info, mf, lines = built
    p = mf["parts"]["L1.2"]
    assert p["mode"] == "rebuilt" and p["gps_final"] == 469 and p["glo_final"] == 1176
    assert p["glo_extra_slots"] == 42 and p["gps_continuity"] == 0 and p["glo_continuity"] == 0
    nav = gp.nav_dir(base / "res", 2024)
    g = pd.read_csv(nav / "nav_clean_gps_2024.csv.gz")
    r = pd.read_csv(nav / "nav_clean_glo_2024.csv.gz")
    assert {"sv", "t", "policy_ok", "cont_err_m", "toe_s", "sqrta"} <= set(g.columns)
    assert {"sv", "t", "policy_ok", "health_flag", "k", "k_slot", "x"} <= set(r.columns)
    assert not g[g.sv == "G01"].policy_ok.any()             # G01 unhealthy (health 63) in March 2024
    assert (r.t - r.toc_s == 18).all()                       # GLONASS UTC -> GPS time with the 2024 leap seconds
    pol = json.loads((nav / "nav_policy_phase2.json").read_text())
    assert pol["glonass_k"]["R01"] == info["glonass_k"]["R01"]


def test_continuity_rejects_bad_records():
    g, r, _ = rinex3.read_nav3(Path(__file__).parent / "data" / "BRDC00IGS_R_20240770000_01D_MN.rnx.gz")
    for d in (g, r):
        d["file_doy"], d["file_date"] = 77, "2024-03-17"
    i = g.index[g.sv == "G05"][5]
    j = r.index[r.sv == "R07"][10]
    g.loc[i, "m0"] += 0.01                                    # ~ 260 km along the orbit
    r.loc[j, "x"] += 5.0                                      # 5 km
    gg, gl, R, info = gp.screen(g, r)
    assert sorted(zip(R.sys, R.sv, R.reason)) == [("G", "G05", "continuity"), ("R", "R07", "continuity")]
    assert np.nanmedian(info["pairs_err_gps"]) < 5 and np.nanmedian(info["pairs_err_glo"]) < 5


def test_catalogue(built):
    base, info, mf, lines = built
    t = gp.root(base / "res", 2024) / "tables"
    D = pd.read_csv(t / "L1_3_satellite_daily_2024.csv")
    d77 = D[D.doy == 77].set_index("sv")
    assert d77.loc["G01", "state"] == "unhealthy all day"
    assert (d77.loc[[f"G{p:02d}" for p in range(2, 33)], "hours_usable"] == 24).all()
    assert (d77.loc[[f"R{p:02d}" for p in range(1, 25)], "state"] == "usable").all()
    K = pd.read_csv(t / "L1_3_glonass_k_by_slot_2024.csv").set_index("sv")
    assert int(K.loc["R02", "k_values_of_year"]) == info["glonass_k"]["R02"]


def test_identity(built):
    base, info, mf, lines = built
    t = gp.root(base / "res", 2024) / "tables"
    P = pd.read_csv(t / "L1_4_prn_svn_block_2024.csv")
    assert set(P[P.prn == "G01"].svn) == {"G100", "G199"}
    ck = pd.read_csv(t / "L1_4_glonass_k_check_2024.csv").set_index("prn")
    assert ck.loc[info["first_glo"], "agree"] == False and ck.loc["R02", "agree"] == True  # noqa: E712
    assert mf["parts"]["L1.4"]["glonass_k_disagree"] == 1


def test_biases(built):
    base, info, mf, lines = built
    t = gp.root(base / "res", 2024) / "tables"
    O = pd.read_csv(t / "L1_5_satellite_dcb_daily_osb_2024.csv").set_index("prn")
    assert O.loc["G01", "p1p2_ns"] == pytest.approx(-7.146, abs=1e-3)       # C1W - C2W of the real file
    assert not O.index.str.startswith("R").any()                             # CODE: no satellite-only GLONASS code OSB
    p = mf["parts"]["L1.5"]
    assert "note_glonass" in p and p["daily_files"] == 1 and p["daily_stations"] == 2
    assert p["station_osb_c1_minus_c2_max_ns"] == pytest.approx(0, abs=1e-3)  # receiver C1 = C2 in CODE OSB
    bl = p["blocks_osb_minus_monthly_ns"]
    assert bl["GPS-IIIA"] == pytest.approx(1.31, abs=0.05)                    # GPS III: +1.3 ns vs the monthly product
    assert bl["GPS-IIF"] == pytest.approx(-0.29, abs=0.08) and bl["GPS-IIR-M"] == pytest.approx(-0.30, abs=0.08)
    M = pd.read_csv(t / "L1_5_station_dcb_monthly_2024.csv")
    assert M[(M.type == "P1-C1") & (M.sys == "G")].value_ns.iloc[0] == pytest.approx(-0.234, abs=1e-3)
    C = pd.read_csv(t / "L1_5_dcb_compare_2024.csv")
    assert {"monthly", "osb_mean", "block", "osb_minus_monthly"} <= set(C.columns)


def test_gim_index(built):
    base, info, mf, lines = built
    t = gp.root(base / "res", 2024) / "tables"
    I = pd.read_csv(t / "L1_6_gim_index_2024.csv")
    assert set(zip(I.centre, I.doy)) == {("COD", 76), ("COD", 77), ("COD", 78), ("IGS", 77)}
    assert I.ok.all() and (I.maps == 25).all() and I.global_mean_tec.between(5, 30).all()
    cent = json.loads((t / "L1_6_gim_centres_2024.json").read_text())
    assert cent["IGS"]["folders_only_this_centre"] and cent["COD"]["days"] == 3


def test_second_run_reuses(built):
    base, info, mf, lines = built
    more = []
    gp.run(gp.GOptions(year=2024, data_root=str(base / "data"), results=str(base / "res"), nav_mode="auto",
                       online=False), say=more.append)
    txt = "\n".join(more)
    assert "L1.1 inventory: unchanged" in txt and "L1.3 satellite catalogue: unchanged" in txt
    assert "reused from" in txt                               # auto mode finds the tables made by the first run


def test_pipeline_finds_global_tables(built, tmp_path):
    base, info, mf, lines = built
    from types import SimpleNamespace
    from vtecstudio.steps import p1_nav
    ctx = SimpleNamespace(out_dir=base / "res", recipe=SimpleNamespace(site="POTS"),
                          options=lambda sid: {}, cache_root=lambda y: tmp_path / "_cache" / f"POTS_{y}")
    hit = p1_nav.find_tables(ctx, 2024)
    assert hit is not None and hit[0].parent == gp.nav_dir(base / "res", 2024)


def test_global_panel(built, tmp_path, monkeypatch):
    base, info, mf, lines = built
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    from nicegui.testing.user_simulation import user_simulation
    from vtecstudio.gui import app as gapp
    from vtecstudio.recipe import Recipe

    async def scenario():
        studio = gapp.Studio()
        studio.r = Recipe(years=[2024], data_root=str(base / "data"), output_root=str(base / "res"))
        async with user_simulation(root=lambda: gapp.build(studio)) as user:
            await user.open("/")
            await user.should_see("Global data")
            user.find(marker="nav_global").click()
            await user.should_see("Satellites and products of the year")
            await user.should_see("Satellite identity")
            await user.should_see("Always made (mandatory)")
            await user.should_see("Status of 2024")
            rep = gp.root(base / "res", 2024) / "global_2024_report.html"
            t0 = rep.stat().st_mtime
            await asyncio.sleep(1.1)
            user.find(marker="global_build").click()
            for _ in range(300):
                await asyncio.sleep(0.1)
                if rep.stat().st_mtime > t0:
                    break
            assert rep.stat().st_mtime > t0                   # the panel ran layer 1 again (parts reused)
            assert studio.r.step_options["_global"]["year"] == 2024
    asyncio.run(scenario())


def test_code_change_recomputes(built, monkeypatch):
    base, info, mf, lines = built
    o = gp.GOptions(year=2024, data_root=str(base / "data"), results=str(base / "res"), nav_mode="auto", online=False)
    monkeypatch.setitem(gp.PART_CODE, "L1.5", gp.PART_CODE["L1.5"] + 1)
    more = []
    mf2 = gp.run(o, say=more.append)
    txt = "\n".join(more)
    assert "L1.5 satellite biases 2024:" in txt and "L1.3 satellite catalogue: unchanged" in txt
    assert mf2["parts"]["L1.5"]["made_by"].startswith("v")
