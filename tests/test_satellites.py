"""Satellite analysis P3_01 Cell 4 on the real DOY 077 day (P1_03 / P1_04 moved to the Station check): the original cells run with the chosen
folders and days only."""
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
def test_satellite_analyses_doy077(tmp_path):
    subprocess.run([sys.executable, str(HERE / "make_doy077.py"), str(PACK), str(tmp_path / "data"),
                    str(tmp_path / "nav")], check=True, capture_output=True)
    cat = registry.load()
    r = Recipe(years=[2024], doy_ranges="77", data_root=str(tmp_path / "data"), output_root=str(tmp_path / "out"),
               models=["M3"], geometries=["mslm"], figures=["FS1", "FS4"], steps=["P3_01_C4"],
               step_options={"P1_05": {"nav_folder": str(tmp_path / "nav")}, "P3_01_C2": {"systems": "G"}})
    plan = registry.resolve(cat, r.steps, r.models)
    plan = [s for s in plan if s in ("P1_01", "P1_05", "P3_01_C2", "P3_01_C4")]
    st = runner.start(r, cat, plan, runner.RunState())
    for _ in range(1500):
        if st.done:
            break
        time.sleep(0.2)
    log = "\n".join(st.ctx._log)
    assert all(st.results[s] == "ok" for s in plan), (st.results, log[-3000:])
    o = tmp_path / "out" / "COTE_2024_DOY077" / "outputs"
    a = pd.read_csv(o / "P3_01" / "cell4" / "arcs_per_sat_day_2024.csv")
    assert set(a.doy) == {77} and a.n_arcs.sum() > 50
    figs = sorted(p.name.split("_P3")[0] for p in (o / "FIGURES").glob("*.jpg"))
    assert figs == ["FS4"], figs          # only the ticked ones kept; v0.22.24: FS1 (satellite x day) needs >= 7 days
    assert "cell adapted: loop over the chosen days" in log

