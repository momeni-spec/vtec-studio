"""Whole chain on the real DOY 077 day: daily processing -> GIM comparison -> M4 -> final export -> E4, with the
original notebook cells run unchanged by the program (needs the test pack, see test_core.PACK)."""
import json
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd
import pytest

from tests.test_core import PACK
from vtecstudio import registry, runner
from vtecstudio.recipe import Recipe

HERE = Path(__file__).parent


@pytest.mark.skipif(not (PACK / "cote0770.24d.gz").exists(), reason="real DOY 077 test pack not available")
def test_full_chain_doy077(tmp_path):
    for args in ([HERE / "make_doy077.py", PACK, tmp_path / "data", tmp_path / "nav"],
                 [HERE / "make_gim.py", tmp_path / "data", 76, 77, 78]):
        subprocess.run([sys.executable] + [str(a) for a in args], check=True, capture_output=True)
    cat = registry.load()
    r = Recipe(years=[2024], doy_ranges="77", data_root=str(tmp_path / "data"), output_root=str(tmp_path / "out"),
               models=["M3", "M4", "E4"], geometries=["mslm"], figures=["FE1", "FE2"], steps=["P3_03_C5"],
               step_options={"P1_05": {"nav_folder": str(tmp_path / "nav")}, "P3_01_C2": {"systems": "GR"}})
    plan = registry.resolve(cat, r.steps, r.models)
    assert plan.index("P3_02_C1") < plan.index("P3_03_C1") < plan.index("P3_03_C5")
    st = runner.start(r, cat, plan, runner.RunState())
    for _ in range(900):
        if st.done:
            break
        time.sleep(0.2)
    assert all(v in ("ok", "not wired yet") for v in st.results.values()), st.results
    fin = tmp_path / "out" / "COTE_2024_DOY077" / "outputs" / "FINAL"
    v = pd.read_csv(fin / "COTE_2024077_veq.csv")
    assert "veq_M4_mslm" in v and "sdtot_M4_mslm" in v and "gim" in v
    assert "veq_M4_p350" not in v and "veq_M0_pyt" not in v           # 350 km and M0 not chosen
    assert 5 < v.veq_M4_mslm.mean() < 60                                # synthetic GLONASS: code path, not values
    assert (fin.parent / "P3_01" / "cell3" / "system_bias_level_daily.csv").exists()   # original P3_01 Cell 3 ran
    assert abs(v.sdtot_M4_mslm.median() ** 2 - v.sd_M4_mslm.median() ** 2 - 1.296 ** 2) < 0.05   # accepted L
    assert json.loads((fin / "vtecstudio_export_choice.json").read_text())["groups"] == []
    assert (fin / "HIGHRATE" / "COTE_2024077_veqE4.csv.gz").exists()
    figs = sorted(p.name for p in (fin.parent / "FIGURES").iterdir() if not p.name.endswith("_data.txt"))
    notes = sorted(p.name for p in (fin.parent / "FIGURES").glob("*_data.txt"))
    assert notes and all(n[:-9] + ".jpg" in figs for n in notes), notes   # a data-source note per kept figure
    rep = fin.parent.parent / "products_COTE_2024_report.html"                # the layer-3 report
    h = rep.read_text(encoding="utf-8")
    assert "Steps of the last run" in h and "P3_03_C5" in h and "daily_summary" in h and "FE1" in h
    assert any(n.startswith("FE1_") for n in figs) and not any(n.startswith("FE2_") for n in figs)   # v0.22.24: FE2 needs >= 7 days
    assert all(n.endswith(".jpg") for n in figs), figs                 # JPG only (recipe default)
    assert not any(n.startswith("FE3_") for n in figs)                 # not ticked -> not kept
    script = (st.ctx.run_dir / "executed_cells" / "P3_03_C5.py").read_text()
    assert "VTEC Studio prelude" in script and "OPT.update" in script
    assert any("'days': [77]" in l for l in st.ctx._log)               # example day = a day of the period
    # the plan for the same settings: everything reused; another M4 option: M4 and what reads it recompute
    from vtecstudio import planner
    rows = {x.sid: x.action for x in planner.make(r, cat, plan).rows}
    assert rows["P3_02_C2"] == "reuse" and rows["P3_03_C1"] == "reuse", rows
    r.models = ["M3", "M4"]
    rows = {x.sid: x for x in planner.make(r, cat, plan).rows}
    assert rows["P3_03_C1"].action == "recompute" and "models" in rows["P3_03_C1"].detail
    rep, keep = planner.make(r, cat, plan).effects()                 # panel 8: what is replaced / kept
    assert any(x.startswith("the VTEC product (FINAL)") for x in rep) and "M4 bias model files (P3_02\\m4)" in keep
    # run it: the forced steps get their cells' own recompute options and finish
    st = runner.start(r, cat, plan, runner.RunState())
    for _ in range(900):
        if st.done:
            break
        time.sleep(0.2)
    assert all(v in ("ok", "not wired yet") for v in st.results.values()), st.results
    log = "\n".join(st.ctx._log)
    assert "recomputes everything for the period (changed: models / geometries" in log
    assert "'overwrite': True" in log                                  # P3_03_C5 forced through its OPTIONS
    assert "1 days reused (fingerprint matches)" in log                # daily processing not repeated
    assert len(list((fin.parent.parent / "runs").iterdir())) == 2
    # processing parameters: elevation mask 15 deg -> the day is processed again and every cell gets the new mask
    r.params = {"el_mask": 15.0}
    st = runner.start(r, cat, plan, runner.RunState())
    for _ in range(1500):
        if st.done:
            break
        time.sleep(0.2)
    assert all(v in ("ok", "not wired yet") for v in st.results.values()), st.results
    log = "\n".join(st.ctx._log)
    # v0.22.14: another configuration -> its own daily cache (the default cache of the earlier runs stays as it was)
    assert "processing parameters: elevation mask 15.0" in log and "1 new, 0 to recompute" in log
    assert "_cache/COTE_2024__el15" in log.replace("\\", "/")
    days0 = fin.parent.parent.parent / "_cache" / "COTE_2024" / "outputs" / "P3_01" / "days"
    assert (days0 / "veq_2024077.csv").exists() and (days0.parent.parent.parent.parent / "COTE_2024__el15").is_dir()
    assert "VTEC Studio processing parameters (changed from the accepted values): {'el_mask': 15.0}" in log
    assert "'el_min': 15.0" in log                                    # E4 cell follows the mask


@pytest.mark.skipif(not (PACK / "cote0770.24d.gz").exists(), reason="real DOY 077 test pack not available")
def test_chain_gps_only(tmp_path):
    """v0.22.10 (COTE 2014, no GLONASS in the files): P3_01 Cell 3 stopped (KeyError 'GmR_veq_rms_mslm') and all 15
    later steps were skipped. GPS only must run through the export and E4."""
    for args in ([HERE / "make_doy077.py", PACK, tmp_path / "data", tmp_path / "nav"],
                 [HERE / "make_gim.py", tmp_path / "data", 76, 77, 78]):
        subprocess.run([sys.executable] + [str(a) for a in args], check=True, capture_output=True)
    cat = registry.load()
    r = Recipe(years=[2024], doy_ranges="77", data_root=str(tmp_path / "data"), output_root=str(tmp_path / "out"),
               models=["M3", "M4", "E4"], geometries=["mslm"], figures=[], steps=["P3_03_C5"],
               step_options={"P1_05": {"nav_folder": str(tmp_path / "nav")}, "P3_01_C2": {"systems": "G"}},
               params={"systems": "G"})
    plan = registry.resolve(cat, r.steps, r.models)
    st = runner.start(r, cat, plan, runner.RunState())
    for _ in range(900):
        if st.done:
            break
        time.sleep(0.2)
    assert all(v in ("ok", "not wired yet") for v in st.results.values()), st.results
    fin = tmp_path / "out" / "COTE_2024_DOY077" / "outputs" / "FINAL"
    assert (fin / "COTE_2024077_veq.csv").exists() and (fin / "HIGHRATE" / "COTE_2024077_veqE4.csv.gz").exists()
    S = pd.read_csv(fin.parent / "P3_01" / "batch_status.csv")
    assert int(S.n_epochs_fit_R.fillna(0).sum()) == 0                  # really GPS only
