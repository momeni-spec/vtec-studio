"""v0.22.20 (user, 17 Dec 2026): 5 · Storm analysis gets a SECOND interactive panel - VTEC (M4) and ROTI p90 on two
left y axes, each in its own colour, Kp of the same time span as 3-h bars on the right y axis; axis titles, ticks and
legend in the colour of their curve; large fonts. The first interactive panel is unchanged. Kp of the window is saved
as kp_3h.csv in the storm folder (works offline later)."""
import inspect
from datetime import datetime

import numpy as np
import pandas as pd

from vtecstudio import kpindex, storm
from vtecstudio.gui import app as gapp


def _S():
    t = pd.date_range("2024-05-10", "2024-05-12", freq="5min", inclusive="left")
    return pd.DataFrame({"time_utc": t.strftime("%Y-%m-%d %H:%M"), "veq_M4": np.linspace(5, 40, len(t)),
                         "roti_p90": np.linspace(0.1, 2.0, len(t)), "e4": np.linspace(5, 40, len(t))})


def test_figure_has_vtec_roti_left_and_kp_right(monkeypatch):
    monkeypatch.setattr(kpindex, "fetch_year", lambda y, online=True: [
        (datetime(2024, 5, 10, h), 2.0 + h / 9, "def") for h in range(0, 24, 3)] + [
        (datetime(2024, 5, 11, h), 8.667, "def") for h in range(0, 24, 3)])
    S = _S()
    K = storm.kp_window(S.time_utc.iloc[0], S.time_utc.iloc[-1])
    assert len(K) == 16 and K.kp.max() == 8.667 and set(K.columns) >= {"time_utc", "kp", "kp_text", "g"}
    f = storm.vtec_roti_kp_figure(S, K)
    kinds = {d["yaxis"]: d["type"] for d in f["data"]}
    assert kinds == {"y": "bar", "y2": "scatter", "y3": "scatter"}
    L = f["layout"]
    assert L["yaxis"]["side"] == "right" and L["yaxis"]["range"] == [0, 9]
    assert L["yaxis2"]["side"] == "left" and L["yaxis3"]["side"] == "left" and L["yaxis3"]["anchor"] == "free"
    c = storm.VRK_COLORS
    assert L["yaxis2"]["title"]["font"]["color"] == c["vtec"] and L["yaxis3"]["tickfont"]["color"] == c["roti"]
    assert L["yaxis"]["title"]["font"]["color"] == c["kp"]
    names = [d["name"] for d in f["data"]]
    assert c["kp"] in names[0] and c["vtec"] in names[1] and c["roti"] in names[2]     # legend in the axis colour
    assert L["xaxis"]["tickfont"]["size"] >= 16 and L["yaxis2"]["title"]["font"]["size"] >= 18
    assert L["shapes"][0]["y0"] == 4.667                                                # G1 line


def test_figure_without_kp_or_roti():
    S = _S().drop(columns=["roti_p90"])
    f = storm.vtec_roti_kp_figure(S, None)
    assert [d["yaxis"] for d in f["data"]] == ["y2"] and f["layout"]["shapes"] == []
    f2 = storm.vtec_roti_kp_figure(S.drop(columns=["veq_M4"]), None)
    assert "E4" in f2["data"][0]["name"]


def test_kp_window_none_offline(monkeypatch):
    def no(y, online=True):
        raise RuntimeError("offline and no stored Kp for this year")
    monkeypatch.setattr(kpindex, "fetch_year", no)
    assert storm.kp_window("2024-05-10 00:00", "2024-05-11 00:00") is None


def test_first_panel_kept_and_second_added():
    src = inspect.getsource(gapp)
    assert "Interactive: zoom with the mouse, double-click to reset" in src          # the first panel
    assert "storm_vrk_panel" in src and "vtec_roti_kp_figure" in src
    assert src.index("Interactive: zoom with the mouse, double-click") < src.index("storm_vrk_panel")
    assert "kp_3h.csv" in inspect.getsource(storm.analyse)
