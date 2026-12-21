"""v0.21.9: the summary at the end of every run - problems, errors, skipped (in that order) and a confidence score -
and the stop of the daily processing when its results are physically impossible (TRO1 2024, 7 Dec 2026: VEq of
-5e7 TECU on 352 days, found only after 4 hours)."""
import pandas as pd

from vtecstudio import runcheck

TRO1_STATION_LOG = """22:50:06  L2.1 files: 359 days with observation files (of 366 asked)
22:50:07  L2.2 tracking: share of the visible time (el >= 10 deg) tracked: GPS 98.1 %, GLONASS 99.0 %; satellite-days
22:50:19  L2.6 receiver DCB GPS: ours -16.34 ns (day-to-day sd 0.47 ns, 359 days); GIM AUX -16.06 ns; ours - GIM -0.28 +- 0.06 ns; flagged DOY 281, 296
22:51:27  L2.8 P2_04 DOY 077: F18 F10 F10b F27 F27g; calibrated VTEC - GIM +0.54 TECU (robust sd 2.33); negative VTEC 0.00 %
22:51:55  Station check done in 120 s (0 days scanned now, 359 from the cache)""".splitlines()


def _period(tmp, veq, gim_off):
    o = tmp / "outputs"
    (o / "P3_01").mkdir(parents=True)
    (o / "P3_02").mkdir(parents=True)
    n = len(veq)
    pd.DataFrame({"doy": range(1, n + 2), "status": ["ok"] * n + ["missing obs"],
                  "message": [""] * n + ["no observation file for DOY"],
                  "veq_M3_mean_mslm": veq + [float("nan")], "GmR_veq_mean_mslm": [0.5] * n + [float("nan")],
                  "sig_v_G_mslm": [0.5] * n + [float("nan")], "sig_v_R_mslm": [0.5] * n + [float("nan")]}
                 ).to_csv(o / "P3_01" / "batch_status.csv", index=False)
    pd.DataFrame({"doy": range(1, n + 1), "qc_flags": [None] * n}).to_csv(o / "P3_01" / "year_qc_flags.csv",
                                                                         index=False)
    pd.DataFrame({"doy": range(1, n + 1), "mean|veq_M4_mslm": [gim_off] * n}).to_csv(
        o / "P3_02" / "validation_daily_2024.csv", index=False)
    return tmp


def test_impossible_results_score_not_usable(tmp_path):
    root = _period(tmp_path, [-5.6e7] * 9 + [25.0], 2.0)
    res = {"P3_01_C2": "ok", "P3_02_C2": "error: the cell stopped: regression failed",
           "P3_03_C1": "skipped: needs P3_02_C2"}
    c = runcheck.products(root, res, n_days=11)
    assert c["score"] <= 20 and c["grade"].startswith("NOT USABLE") and c["capped"]
    assert "physically impossible" in c["problems"][0] and "9 of 10" in c["problems"][0]
    assert c["errors"] and "regression failed" in c["errors"][0]
    assert c["skipped"] and "needs P3_02_C2" in c["skipped"][0]
    box = runcheck.box_text(c, "TRO1 2024")
    i1, i2, i3 = box.index("1. PROBLEMS"), box.index("2. ERRORS"), box.index("3. SKIPPED")
    assert i1 < i2 < i3 and "CONFIDENCE SCORE" in box and "HOW THE SCORE IS MADE" in box
    assert "<b>" in runcheck.box_html(c)


def test_good_results_score_high(tmp_path):
    root = _period(tmp_path, [20.0] * 10, 0.6)
    c = runcheck.products(root, {"P3_01_C2": "ok", "P3_02_C2": "ok"}, n_days=11)
    assert c["score"] >= 85 and c["grade"].startswith("HIGH") and not c["errors"] and not c["skipped"]


def test_station_score_from_its_log():
    c = runcheck.station(TRO1_STATION_LOG)
    assert c["score"] >= 85 and not c["errors"]
    assert any("7 of 366 days" in p for p in c["nodata"])      # v0.22.8: missing at the source, not a problem


def test_plausible():
    assert runcheck.plausible({"veq_M3_mean_mslm": 25.0, "GmR_veq_mean_mslm": 1.0, "sig_v_G_mslm": 0.4})
    assert not runcheck.plausible({"veq_M3_mean_mslm": -5.6e7})
    assert not runcheck.plausible({"veq_M3_mean_mslm": 20.0, "GmR_veq_mean_mslm": 2e7})
    assert not runcheck.plausible({"veq_M3_mean_mslm": 20.0, "sig_v_R_mslm": 9e6})
