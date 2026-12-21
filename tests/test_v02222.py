"""v0.22.22 - VARS 2024 rerun with v0.22.21 (18 Dec 2026): flags 358 -> 123, storm 66 -> 95, M4 day-to-day vs GIM
2.60 -> 0.73. Left: DOY 326. One impossible G28 arc (~10,800 TECU) moved EVERY M3 bias of the day by ~+165 TECU; the
bias rule left 49 satellites out, M4 kept 3 (VEq -18,885 TECU) and that one day made the GIM re-check WARN
(OLS slope -13.4; Theil-Sen +0.07), the 'systematic M4 - GIM -7.16' and November M4 - GIM -89.95.
DOY 116 (same G28 fault, small shift): M4 was fine but the summary said 'every product built on them is wrong'."""
import numpy as np
import pandas as pd

from vtecstudio import arccheck, problemcodes, runcheck
from vtecstudio.steps import cells

SATS = [f"G{i:02d}" for i in range(1, 25)] + [f"R{i:02d}" for i in range(1, 15)]


def _days(tmp, shift_day=326, shift=165.0, extra_sat=None):
    dd = tmp / "outputs" / "P3_01" / "days"
    dd.mkdir(parents=True)
    rng = np.random.default_rng(7)
    base = {s: rng.normal(30, 20) for s in SATS}
    t = np.arange(0, 3000, 30.0)
    for d in range(306, 347):
        b = []
        parts = []
        for s in SATS:
            v = base[s] + rng.normal(0, 0.5)
            if d == shift_day:
                v += shift + (rng.normal(0, 15) if shift else 0.0)   # the whole day moved, spread ~15 TECU
                if s == extra_sat:
                    v += 300.0                                     # one truly corrupt satellite on top
            b.append((s, v))
            parts.append(pd.DataFrame({"sv": s, "t": t, "arc": 1, "levelled": 40 + rng.normal(0, .5, len(t))}))
        if d == shift_day:
            parts.append(pd.DataFrame({"sv": "G28", "t": t, "arc": 261, "levelled": 10818.0}))
        pd.DataFrame(b, columns=["sv", "b_M3_mslm"]).to_csv(dd / f"bias_2024{d:03d}.csv", index=False)
        pd.concat(parts).to_csv(dd / f"tec_2024{d:03d}.csv.gz", index=False)
    return dd


def test_day_shift_does_not_remove_every_satellite(tmp_path):
    dd = _days(tmp_path)
    F = arccheck.find(dd, 2024, range(306, 347))
    rem = F[F.action == "remove"]
    assert list(zip(rem.doy, rem.arc_id)) == [(326, "G28_0261")]          # only the impossible arc
    sh = F[F.rule == "day-shift"]
    assert set(sh.sv) == {"G", "R"} and "not a satellite fault" in sh.detail.iloc[0]
    assert arccheck.removal_map(F) == {326: {"arcs": ["G28_0261"], "sats": []}}


def test_a_satellite_standing_out_of_the_shifted_day_is_still_found(tmp_path):
    dd = _days(tmp_path, extra_sat="G07")
    F = arccheck.find(dd, 2024, range(306, 347))
    rem = F[(F.action == "remove") & (F.doy == 326)]
    assert set(rem.arc_id.replace("", np.nan).fillna(rem.sv)) == {"G28_0261", "G07"}
    assert "common shift" in rem[rem.sv == "G07"].detail.iloc[0]


def test_normal_days_unchanged(tmp_path):
    dd = _days(tmp_path, shift=0.0)
    F = arccheck.find(dd, 2024, range(306, 347))
    assert list(F[F.action == "remove"].arc_id) == ["G28_0261"] and not len(F[F.rule == "day-shift"])


def test_m4_rescued_day_is_a_note_not_a_problem(tmp_path):
    per = tmp_path / "VARS_2024_DOY001-366"
    o = per / "outputs"
    (o / "P3_01").mkdir(parents=True)
    (o / "FINAL").mkdir()
    pd.DataFrame({"doy": [115, 116, 326], "status": "ok", "message": "",
                  "veq_M3_mean_mslm": [31.0, 29.9, -139.8], "GmR_veq_mean_mslm": [1.0, -383.3, -362.2]}).to_csv(
        o / "P3_01" / "batch_status.csv", index=False)
    for d, v in ((115, 31.2), (116, 33.6), (326, -2649.8)):
        pd.DataFrame({"t_gps": np.arange(288), "veq_M4_mslm": v + np.zeros(288), "in_span": 1}).to_csv(
            o / "FINAL" / f"VARS_2024{d:03d}_veq.csv", index=False)
    assert runcheck.m4_rescued(o, 116) and not runcheck.m4_rescued(o, 326)
    c = runcheck.products(per, {"P3_01_C2": "ok"}, None, n_days=3)
    txt = " ".join(c["problems"])
    assert "1 of 3 processed days have a physically impossible VEq" in txt and "326" in txt and "116" not in txt
    assert any("M4 was rebuilt without the corrupt arcs" in n and "116" in n for n in c["notes"])
    assert problemcodes.code_of(next(n for n in c["notes"] if "M4 was rebuilt" in n), "notes") == "NOTE-13"


def test_gim_recheck_uses_robust_values_too():
    a, b = cells.M4_RECHECK
    assert "slope_ts" in b and "spearman" in b and "abs(_t4) < 0.15" in b
    # VARS numbers: s3 2.60, s4 0.73, r -0.93, OLS -13.415, Spearman +0.28, Theil-Sen +0.071 -> good
    fr = pd.DataFrame({"r": [-0.925], "spearman": [0.281], "slope_ols": [-13.415], "slope_ts": [0.071]},
                      index=["M4 - GIM vs M3 level, day-to-day"])
    env = {"fr": fr, "r4": -0.925, "s3": 2.60, "s4": 0.73}
    exec("if True:\n" + b, {}, env)
    assert env["good"] is True
    env2 = {"fr": fr.assign(spearman=0.9, slope_ts=-0.8), "r4": -0.925, "s3": 2.60, "s4": 0.73}
    exec("if True:\n" + b, {}, env2)
    assert env2["good"] is False
