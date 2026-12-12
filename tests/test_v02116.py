"""v0.21.16: FR7 / FR8 (Nguyen et al. 2022 Fig. 8 / Fig. 4) in the ROTI step, the ROTI-events table, figure options
that do not recompute the ROTI days, and the GPS L1 code (C1C / C1W) of the receiver DCB (L2.6 and P3_04)."""
import numpy as np
import pandas as pd

from tests.test_storm import make_product


def _ctx(tmp_path, figures, opts):
    from vtecstudio import registry, runner
    from vtecstudio.recipe import Recipe
    r = Recipe(site="COTE", years=[2024], doy_ranges="66-84", output_root=str(tmp_path / "out"), figures=figures,
               step_options={"P3_03_R": opts})
    ctx = runner.Context(recipe=r, profile={"latitude_deg": -77.8, "longitude_deg": 162.0, "magnetic_noon_ut": 22},
                         out_dir=tmp_path / "out", run_dir=tmp_path / "run", plan=["P3_03_R"], cat=registry.load())
    (tmp_path / "run").mkdir(exist_ok=True)
    return r, ctx


def test_fr7_fr8_and_events(tmp_path):
    from vtecstudio import registry
    per = tmp_path / "out" / "COTE_2024_DOY066-084"
    make_product(per, range(66, 85), storm_doy=75)
    r, ctx = _ctx(tmp_path, ["FR7", "FR8"], {"el_min": 20, "threshold": 0.5, "fr7_days": 7})
    registry.load().steps["P3_03_R"].run(ctx)
    roti = per / "outputs" / "ROTI"
    E = pd.read_csv(roti / "roti_events_2024.csv").set_index("doy")
    assert {"n_windows", "n_ge_thr", "pct_ge_thr", "threshold"} <= set(E.columns)
    assert E.pct_ge_thr.idxmax() == 75 and E.pct_ge_thr[75] > 1 and E.pct_ge_thr.drop(75).max() < 0.5 * E.pct_ge_thr[75]
    R = pd.read_csv(roti / "roti_5min_2024075.csv.gz")
    assert E.n_ge_thr[75] == int((R.roti >= 0.5).sum()) and E.n_windows[75] == len(R)    # >= as Nguyen et al.
    figs = sorted(p.name for p in (per / "outputs" / "FIGURES").glob("*.jpg"))
    assert any(f.startswith("FR7_ROTI_satellites_days_2024_DOY072-078") for f in figs), figs   # 7 days around 75
    assert any(f.startswith("FR8_ROT_ROTI_day_2024075") for f in figs), figs                  # most disturbed day
    assert (roti / "roti_5min_2024_days_signature.txt").exists()
    # a typed day and another stretch / time axis: only figures change - the per-day files are not rewritten
    t0 = {p.name: p.stat().st_mtime_ns for p in roti.glob("roti_5min_2024*.csv.gz")}
    r.step_options["P3_03_R"].update(fr_day="70", fr7_days=3, fr8_time="ut")
    ctx.shared.clear()
    registry.load().steps["P3_03_R"].run(ctx)
    assert t0 == {p.name: p.stat().st_mtime_ns for p in roti.glob("roti_5min_2024*.csv.gz")}
    figs = sorted(p.name for p in (per / "outputs" / "FIGURES").glob("*.jpg"))
    assert any(f.startswith("FR7_ROTI_satellites_days_2024_DOY069-071") for f in figs), figs
    assert any(f.startswith("FR8_ROT_ROTI_day_2024070") for f in figs), figs


def test_pick_day_and_catalogue():
    from vtecstudio import registry
    from vtecstudio.recipe import FIGURES_ADDED
    from vtecstudio.steps.p_roti import pick_day
    D = pd.DataFrame({"doy": [1, 2, 3], "roti_p90": [0.1, 0.9, 0.2]})
    assert pick_day(D, "") == 2 and pick_day(D, "3") == 3 and pick_day(D, "99") == 2 and pick_day(D, "x") == 2
    st = registry.load().steps["P3_03_R"]
    ids = [f["id"] if isinstance(f, dict) else f.id for f in st.figures]
    assert ids[:8] == ["FR1", "FR2", "FR3", "FR4", "FR5", "FR6", "FR7", "FR8"]          # nothing removed
    assert {"fr_day", "fr7_days", "fr8_time"} <= set(st.option_defaults())
    assert FIGURES_ADDED["FR7"] == FIGURES_ADDED["FR8"] == "0.21.16"
    assert "gps_l1_code" in registry.load().steps["P3_04_C2"].option_defaults()


def _dcb_res():
    """Two days of L2.6 per-day results: C1C receiver value 2.2 ns, C1W 0.5 ns (as ONSA)."""
    res = []
    for d in (77, 78):
        rows = [{"doy": d, "sys": "G", "ours_ns": 2.2, "n": 500, "sd_ns": 0.3, "n_sat": 8,
                 "gim_aux_ns": 0.8, "sat_dcb": "GIM AUX", "p1c1": "daily", "ours_c1w_ns": 0.5},
                {"doy": d, "sys": "R", "ours_ns": -13.3, "n": 400, "sd_ns": 0.5, "n_sat": 6, "gim_aux_ns": None,
                 "sat_dcb": "GIM AUX", "p1c1": ""}]
        sat = [{"doy": d, "sv": f"G{k:02d}", "rec_ns_med": 2.2 + 0.4 * (k % 2), "n": 50, "sat_part_ns": 1.0,
                "tecu_per_ns": 2.8, "rec_ns_med_c1w": 0.5 + 0.05 * (k % 2)} for k in range(1, 9)]
        sat += [{"doy": d, "sv": f"R{k:02d}", "rec_ns_med": -13.3 + 0.2 * k, "n": 50, "sat_part_ns": 0.0,
                 "tecu_per_ns": 2.7, "k": k - 4} for k in range(1, 7)]
        res.append({"doy": d, "dcb": {"rows": rows, "sat": sat, "gim": "COD0OPSFIN.INX", "note": ""}})
    return res


def test_receiver_dcb_c1w_option():
    from vtecstudio import stationchar as sc
    A = sc.aggregate_dcb(_dcb_res())                                    # default: C1C, as before
    R = A["receiver"].set_index("sys")
    assert abs(A["stats"]["G"]["ours_mean_ns"] - 2.2) < 0.05 and "ours_c1c_ns" not in A["receiver"]
    assert A["stats"]["G"]["gps_l1_code"] == "C1C" and (A["receiver"][A["receiver"].sys == "G"].gps_l1_code == "C1C").all()
    assert A["stats"]["G"]["c1w"]["ours_c1w_mean_ns"] == 0.5
    B = sc.aggregate_dcb(_dcb_res(), "C1W")
    G = B["receiver"][B["receiver"].sys == "G"]
    assert (G.gps_l1_code == "C1W").all() and np.allclose(G.ours_ns, 0.5)
    assert np.allclose(G.ours_c1c_ns, G.ours_ns.values * 0 + A["receiver"][A["receiver"].sys == "G"].ours_ns.values)
    assert abs(B["stats"]["G"]["diff_mean_ns"] - (0.5 - 0.8)) < 1e-6                  # against CODE: -0.3 ns
    assert B["stats"]["G"]["ours_c1c_mean_ns"] == A["stats"]["G"]["ours_mean_ns"]
    assert abs(B["stats"]["R"]["ours_mean_ns"] - A["stats"]["R"]["ours_mean_ns"]) < 1e-9   # GLONASS untouched
    off = B["offsets"].set_index("sv")
    assert off.loc["G01", "offset_ns"] == off.loc["G01", "offset_c1w_ns"]            # main offsets are C1W now
    assert off.offset_c1c_ns.notna().any()
    assert np.allclose(off.loc[[f"G{k:02d}" for k in range(1, 9)], "offset_c1c_ns"],
                       A["offsets"].set_index("sv").loc[[f"G{k:02d}" for k in range(1, 9)], "offset_ns"])
    assert B["stats"]["G"]["c1w"]["offset_sd_c1c_ns"] == A["stats"]["G"]["c1w"]["offset_sd_c1c_ns"]
    # files without C1W: C1W asked, C1C kept
    res = _dcb_res()
    for r in res:
        for x in r["dcb"]["rows"]:
            x.pop("ours_c1w_ns", None)
        for x in r["dcb"]["sat"]:
            x.pop("rec_ns_med_c1w", None)
    C = sc.aggregate_dcb(res, "C1W")
    assert C["stats"]["G"]["gps_l1_code"] == "C1C" and C["stats"]["G"]["gps_l1_code_asked"] == "C1W"


def test_p304_both_conventions():
    from vtecstudio.steps.p_receiver import gps_code_columns
    D = pd.DataFrame({"doy": [77, 77], "sys": ["G", "R"], "M3_ns": [2.4, -13.0], "M4_ns": [2.51, -13.1],
                      "L26_ns": [2.24, -13.3], "CODE_ns": [0.80, np.nan]})
    R = pd.DataFrame({"doy": [77, 77], "sys": ["G", "R"], "ours_ns": [2.24, -13.3], "ours_c1w_ns": [0.54, np.nan],
                      "gps_l1_code": ["C1C", ""]})
    X, note = gps_code_columns(D, R, "station")                     # station chose C1C: main columns unchanged
    assert note == "" and X.M4_ns[0] == 2.51 and abs(X.M4_c1w_ns[0] - (2.51 - 1.70)) < 1e-9
    assert abs(X.rx_c1c_minus_c1w_ns[0] - 1.70) < 1e-9 and np.isnan(X.M4_c1w_ns[1])
    Y, note = gps_code_columns(D, R, "C1W")
    assert "C1W" in note and abs(Y.M4_ns[0] - 0.81) < 1e-9 and Y.M4_c1c_ns[0] == 2.51 and Y.L26_ns[0] == 0.54
    assert Y.M4_ns[1] == -13.1 and Y.gps_l1_code.tolist() == ["C1W", ""]           # GLONASS untouched
    # an L2.6 table written with C1W as the main value: 'station' follows it
    R2 = R.assign(ours_ns=[0.54, -13.3], ours_c1c_ns=[2.24, -13.3], gps_l1_code=["C1W", ""])
    Z, _ = gps_code_columns(D.assign(L26_ns=[0.54, -13.3]), R2, "station")
    assert abs(Z.M4_ns[0] - 0.81) < 1e-9 and Z.L26_c1c_ns[0] == 2.24


def test_reference_day_keeps_c1c():
    """The reference-day calibration uses C1C code with the satellite P1-C1: it must get the C1C receiver value even
    when L2.6 reports C1W."""
    import inspect
    from vtecstudio import stationprod
    src = inspect.getsource(stationprod._calibration_inputs)
    assert "ours_c1c_ns" in src


def test_layer3_check_compares_c1c_when_l26_reports_c1w(monkeypatch):
    """ONSA run 10 Dec: with C1W chosen, 'L2.6 vs layer-3 ... receiver level +2.01 ns' compared M3 (C1C convention)
    with L2.6 in C1W. The check must use the C1C per-satellite values."""
    from vtecstudio import stationchar as sc
    seen = {}

    def fake(results, site, year, sat):
        seen["sat"] = sat
        return None
    monkeypatch.setattr(sc, "model_receiver_rows", fake)
    B = sc.aggregate_dcb(_dcb_res(), "C1W")
    sc.m3_check([], "ONSA", 2024, B)
    g = seen["sat"][seen["sat"].sv.str[0] == "G"]
    assert np.allclose(g.rec_ns_med, g.rec_ns_med_c1c) and (g.rec_ns_med > 2).all()
    A = sc.aggregate_dcb(_dcb_res())
    sc.m3_check([], "ONSA", 2024, A)
    assert (seen["sat"][seen["sat"].sv.str[0] == "G"].rec_ns_med > 2).all()
