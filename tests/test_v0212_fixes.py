"""v0.21.2: ROTI step out of memory on the full POTS year; station change kept the previous station's folder."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_roti_kept_compact():
    from vtecstudio.steps import p_roti
    R = pd.DataFrame({"t5": [0.0, 300.0], "sv": ["G01", "R02"], "roti": [0.1, 0.2], "roti_raw": [0.1, 0.2],
                      "n": [10, 10], "n_steps": [0, 0], "rot_max": [1.0, 1.0], "el": [30.0, 40.0], "lat": [50.0, 51.0],
                      "lon": [13.0, 14.0], "ut": [0.0, 0.1], "slt": [1.0, 1.1], "mlat": [52.0, 53.0],
                      "mlt": [2.0, 2.1], "doy": [77, 77]})
    L = p_roti._lean(R)
    assert list(L.columns) == p_roti.KEEP
    assert str(L.roti.dtype) == "float32" and str(L.sv.dtype) == "category" and str(L.doy.dtype) == "int16"


def test_out_of_memory_gives_a_clear_message(monkeypatch):
    from vtecstudio import storm
    from vtecstudio.steps import p_roti
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise pd.errors.ParserError("Error tokenizing data. C error: out of memory")
    monkeypatch.setattr(storm, "read_day", boom)
    with pytest.raises(MemoryError, match="close other programs"):
        p_roti._read_day_lean(Path("."), "POTS", 2024, 77, 20.0)
    assert len(calls) == 2                                   # memory released and tried once more


def test_station_change_drops_the_previous_station_folder(tmp_path):
    from vtecstudio.gui.app import drop_other_station_folder
    from vtecstudio.recipe import Recipe
    pots = tmp_path / "POTS_2024"
    pots.mkdir()
    (pots / "POTS00DEU_R_20240770000_01D_30S_MO.crx.gz").write_bytes(b"x")
    r = Recipe(site="POTS", folders={"obs": str(pots)})
    assert drop_other_station_folder(r, "POTS") == "" and r.folders["obs"] == str(pots)
    assert drop_other_station_folder(r, "TRO1") == str(pots) and "obs" not in r.folders
