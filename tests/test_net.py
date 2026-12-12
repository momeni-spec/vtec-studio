"""Internet: failed downloads are named in one message; long layer-2 loops say they are still running."""
from vtecstudio import net, stationprod


def test_failed_downloads_message():
    net.take()
    net.failed("Kp index 2024 from GFZ (kp.gfz.de)", TimeoutError())
    net.failed("Kp index 2024 from GFZ (kp.gfz.de)", TimeoutError())          # same problem once
    items = net.take()
    assert items == ["Kp index 2024 from GFZ (kp.gfz.de) (TimeoutError)"] and net.take() == []
    assert "INTERNET INTERRUPTED" in net.message(items) and "again later" in net.message(items)
    assert all(k in net.NEEDS for k in ("project", "global", "station", "pipe", "storm"))


def test_still_running_lines():
    lines = []
    b = stationprod._Beat(lines.append, 100, "L2.1 reading")
    b.last -= 999
    b.t0 -= 600
    b(50, 120)
    assert len(lines) == 1 and "50 of 100 days" in lines[0] and "still running" in lines[0]
    b(51, 121)                                       # not again within two minutes
    assert len(lines) == 1


def test_duplicates_explained():
    import pandas as pd
    from vtecstudio import globalprod as gp
    F = pd.DataFrame({"path": ["a/brdc0500.24n.Z", "a/brdc0500.24n", "a/x/COD0500.INX", "b/x/COD0500.INX",
                               "a/BRDC00IGS_R_20240500000_01D_MN.rnx", "a/brdc0510.24n"],
                      "kind": ["nav_gps", "nav_gps", "gim", "gim", "nav_gps", "nav_gps"],
                      "centre": ["", "", "COD", "COD", "", ""], "doy": [50, 50, 50, 50, 50, 51],
                      "month": [2, 2, 2, 2, 2, 2]})
    D = gp._duplicates(F)
    assert set(D.why) == {"different files for the same item", "same file in two folders"}
    D2 = gp._duplicates(F.iloc[[0, 1]])
    assert list(D2.why) == ["packed + unpacked copy"]


def test_period_text_and_busy():
    from vtecstudio.gui import app as gapp
    from vtecstudio.recipe import Recipe
    s = gapp.Studio()
    s.r = Recipe(site="pots", years=[2024], doy_ranges="50-75")
    assert s.period_text() == "POTS · 2024 · DOY 050-075 · 26 days"
    assert s.busy_layer() == ""
    s.set_busy("global")
    assert s.busy_layer() == "global"
    s.set_busy("")
    assert s.busy_layer() == ""
