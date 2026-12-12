"""Layer 2 part A: obsscan (presence / LLI without decoding) and stationprod (inventory, tracking, signals, nav
readiness). Synthetic plain RINEX 2 / 3 always; the real POTS CRINEX 3 files of 2024 DOY 063 / 077 when present."""
import gzip
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from vtecstudio import globalprod as gp
from vtecstudio import obsscan, rinex3
from vtecstudio import stationprod as sp

UP = Path("/mnt/user-data/uploads")
OBS77 = next(iter(sorted(UP.glob("*POTS00DEU_R_20240770000_01D_30S_MO.crx"))), None) if UP.exists() else None
OBS63 = next(iter(sorted(UP.glob("*POTS00DEU_R_20240630000_01D_30S_MO.crx"))), None) if UP.exists() else None
real = pytest.mark.skipif(OBS77 is None or OBS63 is None, reason="real POTS files not available")


def _rnx3(f: Path):
    hdr = ["     3.04           OBSERVATION DATA    M                   RINEX VERSION / TYPE",
           "TEST00XYZ                                                   MARKER NAME",
           "123                 JAVAD TRE_3         4.2                 REC # / TYPE / VERS",
           "456                 JAVRINGANT_G5T  NONE                    ANT # / TYPE",
           "  3800689.6341   882077.3857  5028791.3179                  APPROX POSITION XYZ",
           "        0.1206        0.0000        0.0000                  ANTENNA: DELTA H/E/N",
           "G    4 C1C L1C C2W L2W                                      SYS / # / OBS TYPES",
           "R    4 C1C L1C C2P L2P                                      SYS / # / OBS TYPES",
           "    30.000                                                  INTERVAL",
           "                                                            END OF HEADER"]
    body = []
    for k in range(4):
        body.append(f"> 2024 03 17 00 {k // 2:02d} {30.0 * (k % 2):10.7f}  0  2")
        l2 = "" if k == 3 else f"{81900000:14.3f} 6"
        body.append("G05" + f"{20000000:14.3f} 7" + f"{105100000:14.3f}{'1' if k == 2 else ' '}7"
                    + f"{20000005:14.3f} 6" + l2)
        body.append("R07" + f"{21000000:14.3f} 7" + f"{112000000:14.3f} 7")          # L1 only
    f.write_text("\n".join(hdr + body) + "\n")


def test_obsscan_plain_rinex3(tmp_path):
    f = tmp_path / "TEST00XYZ_R_20240770000_01D_30S_MO.rnx"
    _rnx3(f)
    r = obsscan.scan(f)
    assert len(r["epochs"]) == 4 and r["se"] == {"G05": 4, "R07": 4}
    assert r["presence"][("G", "L2W")] == 3 and r["presence"][("G", "C1C")] == 4
    assert ("R", "L2P") not in r["presence"] and r["presence"][("R", "L1C")] == 4
    assert r["lli"] == {("G", "L1C"): 1}
    assert r["bins"]["G05"][:1].all() and r["header"]["rec_type"] == "JAVAD TRE_3"


@real
def test_obsscan_equals_full_decode():
    r = obsscan.scan(OBS77)
    df, info = rinex3.read_obs3(OBS77)
    for s in ("G", "R"):
        for nm, c in info["signals"][s].items():
            assert r["presence"][(s, c)] == int(df[df.sv.str[0] == s][nm].notna().sum()), (s, nm, c)
    assert len(r["epochs"]) == 2880


@real
def test_station_layer(tmp_path):
    data = tmp_path / "data"
    (data / "POTS_2024").mkdir(parents=True)
    (data / "NAV").mkdir()
    for f in (OBS77, OBS63):
        shutil.copy(f, data / "POTS_2024" / f.name.split("-", 1)[-1])
    big = data / "POTS_2024" / "POTS00DEU_R_20240770000_01D_30S_MO.crx"
    (data / "POTS_2024" / (big.name + ".gz")).write_bytes(gzip.compress(big.read_bytes()[:3_000_000]))  # truncated copy
    shutil.copy(Path(__file__).parent / "data" / "BRDC00IGS_R_20240770000_01D_MN.rnx.gz", data / "NAV")
    import gim_aux                                     # model GIM with the real CODE March satellite DCBs
    gim_aux.write_gim(data / "GIM_2024" / "COD0OPSFIN_20240770000_01D_01H_GIM.INX.gz", 77, gim_aux.code_sat_p1p2(),
                      {("G", "POTS"): 5.0})
    gp.run(gp.GOptions(year=2024, data_root=str(data), results=str(tmp_path / "res"), nav_mode="rebuild", online=False,
                       parts=["L1.1", "L1.2"]))
    say = []
    mf = sp.run(sp.SOptions(site="POTS", year=2024, data_root=str(data), results=str(tmp_path / "res")),
                say=say.append)
    out = sp.root(tmp_path / "res", "POTS", 2024)
    I = pd.read_csv(out / "tables" / "L2_1_days_2024.csv").set_index("doy")
    assert I.loc[77, "file"] == "POTS00DEU_R_20240770000_01D_30S_MO.crx"            # the complete copy, not the .gz
    assert I.loc[77, "copies"] == 2 and "copies differ" in I.loc[77, "copies_note"]
    assert I.loc[77, "epochs"] == 2880 and I.loc[77, "receiver"] == "JAVAD TRE_3"
    assert set(I.loc[77, "l1_only"].split()) == {"R06", "R10", "R23"}            # checked with the full decoder
    T = pd.read_csv(out / "tables" / "L2_2_tracking_2024.csv")
    t77 = T[T.doy == 77]
    assert t77[t77.sv.str[0] == "G"].hours_visible.sum() > 200 and (t77.share_tracked.dropna() > 0.95).mean() > 0.9
    N = pd.read_csv(out / "tables" / "L2_4_nav_readiness_2024.csv")
    assert N[(N.doy == 77) & (N.sys == "R")].pct_ready.iloc[0] > 99
    assert "G01" in mf["L2.4"]["satellites_unusable"]                              # tracked while unhealthy
    # L2.5 receiver characterisation (real POTS values, DOY 063 + 077)
    E = pd.read_csv(out / "tables" / "L2_5_elevation_profile_2024.csv")
    g = E[E.sys == "G"].set_index("el")
    assert g.S1_mean.loc[67.5] > g.S1_mean.loc[12.5] + 10                         # SNR rises with elevation
    assert g.MP1_rms_m.loc[12.5] > 2 * g.MP1_rms_m.loc[67.5] and 0.05 < g.MP1_rms_m.loc[67.5] < 0.4
    M = pd.read_csv(out / "tables" / "L2_5_mw_noise_vs_s1_2024.csv")
    assert (M.n >= 200).all() and M[M.sys == "R"].ratio.median() > 1.5              # POTS GLONASS noisier than COTE
    S = pd.read_csv(out / "tables" / "L2_5_satellite_daily_2024.csv")
    assert not S.sv.isin(["R25", "R26"]).any() and S[S.sv == "R06"].noise5_phase_tecu.isna().all()   # L1 only
    assert 0.005 < S.noise5_phase_tecu.median() < 0.1 and 1 < S.noise5_code_tecu.median() < 10
    for fid in ("FO5", "FO6", "FO7", "FO8", "FO9"):
        assert list((out / "FIGURES").glob(f"{fid}_*.jpg")), fid
    # L2.6 receiver DCB: one day with a GIM; the real satellite DCBs fit the data only with the right sign
    R6 = pd.read_csv(out / "tables" / "L2_6_receiver_dcb_2024.csv")
    g = R6[R6.sys == "G"].iloc[0]
    assert g.doy == 77 and g.gim_aux_ns == 5.0 and np.isfinite(g.ours_ns) and g.n > 5000
    assert mf["L2.6"]["days_with_gim"] == 1 and mf["L2.6"]["days_without_gim"] == 1
    O = pd.read_csv(out / "tables" / "L2_6_satellite_offsets_2024.csv")
    assert O[O.sv.str[0] == "G"].offset_ns.std() < 4                                # flipped sign: about 10 ns
    for fid in ("FO10", "FO11"):
        assert list((out / "FIGURES").glob(f"{fid}_*.jpg")), fid
    # L2.8 reference day: the quietest complete day with an orbit -> DOY 077 here; P2_01 figures and clock test
    assert mf["L2.8"]["doy"] == 77 and mf["L2.8"]["positive_control_ok"]
    assert mf["L2.8"]["clock_jumps"] == 6 and mf["L2.8"]["clock_jump_kinds"] == ["code (any)", "phase"]
    assert 51 < mf["L2.8"]["mlat_station"] < 53.5                                     # POTS centred-dipole latitude
    for fid in ("F15", "F16", "F17", "F08", "F21", "F24a", "F24b", "F21c", "F09", "F11", "F26a", "F26b", "F26c", "F12",
                "F13", "F18", "F10", "F10b", "F27", "F27g"):
        assert list((out / "FIGURES").glob(f"{fid}_*.jpg")), fid
    # the daily processing's noise model comes from L2.5
    from vtecstudio import stationcfg
    dest = stationcfg._from_l25(M, tmp_path / "frozen_phase3_POTS.json", "POTS", out / "tables", say=lambda s: None)
    FR = __import__("json").loads(dest.read_text())
    s1 = pd.DataFrame(FR["detector_A"]["mw_noise_vs_s1"]).set_index(["sys", "S1_bin"]).sigma
    m = M.set_index(["sys", "S1_bin"])
    assert (s1 >= m.sigma_reference - 1e-9).all() and abs(s1.loc[("R", "(39, 42]")] - m.sigma_station.loc[("R", "(39, 42]")]) < 1e-4
    for fid in ("FO1", "FO2", "FO3", "FO4"):
        assert list((out / "FIGURES").glob(f"{fid}_*.jpg")), fid
    assert (out / "station_POTS_2024_report.html").exists()
    assert sp.chosen_file(tmp_path / "res", "POTS", 2024, 77) == "POTS00DEU_R_20240770000_01D_30S_MO.crx"
    again = []
    sp.run(sp.SOptions(site="POTS", year=2024, data_root=str(data), results=str(tmp_path / "res")), say=again.append)
    assert "0 days scanned now, 2 from the cache" in "\n".join(again)
    assert "0 days decoded now, 2 from the cache" in "\n".join(again)


def test_station_panel(tmp_path, monkeypatch):
    import asyncio
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    from nicegui.testing.user_simulation import user_simulation
    from vtecstudio.gui import app as gapp
    from vtecstudio.recipe import Recipe

    async def scenario():
        studio = gapp.Studio()
        studio.r = Recipe(site="POTS", years=[2024], data_root=str(tmp_path), output_root=str(tmp_path / "res"))
        async with user_simulation(root=lambda: gapp.build(studio)) as user:
            await user.open("/")
            await user.should_see("Station check")
            await user.should_see("VTEC products")
            user.find(marker="nav_station").click()
            await user.should_see("Settings and run")
            await user.should_see("Not checked yet.")
    asyncio.run(scenario())


@real
def test_incomplete_day_tracking(tmp_path):
    """A file shorter than the day: the time outside the file is not a tracking loss (POTS DOY 050/051 case)."""
    data = tmp_path / "data"
    (data / "POTS_2024").mkdir(parents=True)
    (data / "NAV").mkdir()
    (data / "POTS_2024" / "POTS00DEU_R_20240770000_01D_30S_MO.crx").write_bytes(OBS77.read_bytes()[:3_000_000])
    shutil.copy(Path(__file__).parent / "data" / "BRDC00IGS_R_20240770000_01D_MN.rnx.gz", data / "NAV")
    gp.run(gp.GOptions(year=2024, data_root=str(data), results=str(tmp_path / "res"), nav_mode="rebuild", online=False,
                       parts=["L1.1", "L1.2"]))
    mf = sp.run(sp.SOptions(site="POTS", year=2024, data_root=str(data), results=str(tmp_path / "res")))
    out = sp.root(tmp_path / "res", "POTS", 2024)
    I = pd.read_csv(out / "tables" / "L2_1_days_2024.csv").set_index("doy")
    assert I.loc[77, "hours_covered"] < 20
    T = pd.read_csv(out / "tables" / "L2_2_tracking_2024.csv")
    assert T.hours_visible.sum() < 0.9 * T.hours_visible_day.sum()
    assert mf["L2.2"]["share_tracked"]["G"] > 0.95 and mf["L2.2"]["satellite_days_below_80pct"] <= 3


@real
def test_receiver_dcb_injection(tmp_path):
    """+7 ns on every P2 code lowers the receiver P1-P2 estimate by exactly 7 ns (GPS and GLONASS); a flipped satellite
    DCB sign spreads the per-satellite values ~4x."""
    import types
    import gim_aux
    from vtecstudio import legacy, stationchar as sc
    data = tmp_path / "data"
    (data / "NAV").mkdir(parents=True)
    shutil.copy(Path(__file__).parent / "data" / "BRDC00IGS_R_20240770000_01D_MN.rnx.gz", data / "NAV")
    gp.run(gp.GOptions(year=2024, data_root=str(data), results=str(tmp_path / "res"), nav_mode="rebuild", online=False,
                       parts=["L1.1", "L1.2"]))
    orb = sp.Orbits(gp.nav_dir(str(tmp_path / "res"), 2024), 2024)
    _, dc = legacy.load("batch", "day_chain")
    legacy.enable_rinex3(dc)
    rx = [3800689.6341, 882077.3857, 5028791.3179]
    S = gim_aux.code_sat_p1p2()
    g = gim_aux.write_gim(tmp_path / "g" / "COD0OPSFIN_20240770000_01D_01H_GIM.INX.gz", 77, S)
    k = sc.k_map_for(str(tmp_path / "res"), 2024, 77)

    def est(decoder, gim):
        r = sc.char_day(OBS77, 77, 2024, orb, rx, k, decoder, site="POTS", gim_path=gim)
        return {x["sys"]: x["ours_ns"] for x in r["dcb"]["rows"]}, pd.DataFrame(r["dcb"]["sat"])

    def shifted(p):
        df, info = dc.decode(p)
        df = df.copy()
        df["P2"] = df["P2"] + 299792458.0 * 7e-9
        return df, info

    a, sa = est(dc, g)
    b, _ = est(types.SimpleNamespace(decode=shifted, combos=dc.combos), g)
    for s in ("G", "R"):
        assert abs((b[s] - a[s]) + 7.0) < 0.05, (s, a, b)
    # a GIM AUX block without GLONASS satellites: CODE monthly P1-P2 (layer 1) takes over, same result
    gg = gim_aux.write_gim(tmp_path / "gg" / "COD0OPSFIN_20240770000_01D_01H_GIM.INX.gz", 77, S, systems=("G",))
    r = sc.char_day(OBS77, 77, 2024, orb, rx, k, dc, site="POTS", gim_path=gg,
                    p1c1tab={"p1p2_monthly": {(3, p): v for p, v in S.items()}})
    rr = {x["sys"]: x for x in r["dcb"]["rows"]}
    assert rr["R"]["sat_dcb"].startswith("CODE monthly") and abs(rr["R"]["ours_ns"] - a["R"]) < 1e-6
    assert r["dcb"]["rows_by_step"]["final"]["R"] > 1000
    gf = gim_aux.write_gim(tmp_path / "f" / "COD0OPSFIN_20240770000_01D_01H_GIM.INX.gz", 77, {p: -v for p, v in S.items()})
    _, sf = est(dc, gf)
    assert sf[sf.sv.str[0] == "G"].rec_ns_med.std() > 3 * sa[sa.sv.str[0] == "G"].rec_ns_med.std()


def test_snr_steps():
    """a +1.5 dB S2 step from DOY 065 on two satellites is found at the right day; S1 unchanged; noise alone is not."""
    from vtecstudio import stationchar as sc
    rng = np.random.default_rng(1)
    rows = []
    for sv, step in (("G01", 1.5), ("G08", 1.6), ("G05", 0.0)):
        for d in range(50, 76):
            rows.append({"sv": sv, "doy": d, "hours_hi": 6.0, "S1_hi_mean": 48 + rng.normal(0, 0.15),
                         "S2_hi_mean": 45 + (step if d >= 65 else 0) + rng.normal(0, 0.15)})
    st = sc.snr_steps(pd.DataFrame(rows))
    assert sorted(st.sv) == ["G01", "G08"] and (st.first_doy_after == 65).all()
    assert (st.step_db.between(1.3, 1.8)).all() and (st.S1_step_db.abs() < 0.3).all()


@real
def test_decode_cache(tmp_path):
    """L2.7: a decoded day is kept as Parquet and read back identical; a changed file is decoded again."""
    from vtecstudio import legacy
    _, dc = legacy.load("batch", "day_chain")
    legacy.enable_rinex3(dc, tmp_path / "dec")
    legacy.enable_rinex3(dc)                               # a later call without cache_dir keeps the cache
    f = tmp_path / OBS77.name
    shutil.copy(OBS77, f)
    a, ia = dc.decode(f)
    h0 = getattr(dc, "_decode_hits", 0)
    b, ib = dc.decode(f)
    assert dc._decode_hits == h0 + 1 and a.equals(b) and ia["approx_xyz"] == ib["approx_xyz"]
    import os
    os.utime(f, ns=(1, 1))                                 # the file changed: no hit
    dc.decode(f)
    assert dc._decode_hits == h0 + 1
    legacy.enable_rinex3(dc, None)


def test_choose_reference_day():
    """Kp first (a low-noise storm-recovery day must not win), noise only as tie-break / fallback."""
    from vtecstudio import refday
    I = pd.DataFrame({"doy": [50, 63, 65, 77], "complete_pct": [49.6, 100, 100, 100]})
    S = pd.DataFrame({"doy": [63, 65, 77], "noise5_phase_tecu": [0.06, 0.015, 0.02]})
    assert refday.choose_day(I, S, kp={50: 3, 63: 40, 65: 25, 77: 8})[0] == 77
    assert refday.choose_day(I, S, kp={})[0] == 65                      # no Kp: lowest noise
    assert refday.choose_day(I, None, kp={})[0] == 63                   # nothing: first complete day


def test_arc_breaks_second_difference():
    """a steep but smooth phase-TEC trend (low elevation) is no slip; a 3-TECU jump is one, its echo is not."""
    from vtecstudio import stationchar as sc
    t = np.arange(0, 3000, 30.0)
    gf = 0.02 * (t / 30) ** 2                     # up to ~200 TECU, first differences up to 4 TECU per epoch
    gf[50:] += 3.0
    q = pd.DataFrame({"sv": "G01", "t": t, "gf": gf, "mw": np.zeros_like(t)})
    b = sc.arc_breaks(q, 30)
    assert b[0] and b[50] and b.sum() == 2


def test_m3_check_recovers_pattern(tmp_path):
    """M3 biases built from a known receiver + per-satellite pattern give back that pattern and the GLONASS slope."""
    from vtecstudio import stationchar as sc, workspace as ws
    rng = np.random.default_rng(3)
    svs = [f"G{i:02d}" for i in range(1, 11)] + [f"R{i:02d}" for i in range(1, 11)]
    k = {f"R{i:02d}": i - 6 for i in range(1, 11)}
    pat = {sv: (0.4 * k[sv] if sv[0] == "R" else (1.0 if int(sv[1:]) <= 5 else -1.0)) for sv in svs}
    rows = []
    days = ws.cache_root(tmp_path, "POTS", 2024) / "outputs" / "P3_01" / "days"
    days.mkdir(parents=True)
    for d in (70, 71):
        B = []
        for sv in svs:
            rec = (10.5 if sv[0] == "G" else 6.1) + pat[sv]
            part, tpn = rng.normal(0, 5), 2.85 + (0.01 * k.get(sv, 0))
            rows.append({"doy": d, "sv": sv, "rec_ns_med": rec + rng.normal(0, 0.05), "sat_part_ns": part,
                         "tecu_per_ns": tpn, "k": k.get(sv), "block": "A" if sv[0] == "G" and int(sv[1:]) <= 5 else ""})
            B.append({"sv": sv, "b_M3_mslm": -(rec + 0.7 - part) * tpn})      # M3 level 0.7 ns off: a common shift
        pd.DataFrame(B).to_csv(days / f"bias_2024{d:03d}.csv", index=False)
    M = sc.m3_check(tmp_path, "POTS", 2024, {"sat": pd.DataFrame(rows)})
    st = M["stats"]
    assert st["days"] == 2 and st["models"] == ["M3"]
    assert st["G"]["M3"]["rms_diff_ns"] < 0.1 and abs(st["G"]["M3"]["receiver_minus_l26_ns"] - 0.7) < 0.05
    assert abs(st["R"]["slope_ns_per_k"]["M3"] - 0.4) < 0.02


def test_stopped_run_leaves_a_log_with_traceback(tmp_path, monkeypatch):
    """v0.21.5: a fatal error (e.g. an ImportError of the Python installation) is written to station_log.txt."""
    def boom(o, say, progress, cancel):
        say("L2.1 files: 3 days")
        from pandas.errors import NoSuchWarning           # noqa: F401  - fails like 'Pandas4Warning'
    monkeypatch.setattr(sp, "_run", boom)
    with pytest.raises(ImportError):
        sp.run(sp.SOptions(site="TRO1", year=2024, data_root=str(tmp_path), results=str(tmp_path / "res")))
    txt = (sp.root(tmp_path / "res", "TRO1", 2024) / "station_log.txt").read_text()
    assert "L2.1 files: 3 days" in txt and "STOPPED: ImportError" in txt and "Traceback" in txt and "boom" in txt


@real
def test_figure_failure_does_not_stop_layer2(tmp_path, monkeypatch):
    """A failing figure step is logged (with traceback); tables, report and manifest are still written."""
    data = tmp_path / "data"
    (data / "POTS_2024").mkdir(parents=True)
    (data / "NAV").mkdir()
    shutil.copy(OBS77, data / "POTS_2024" / OBS77.name.split("-", 1)[-1])
    shutil.copy(Path(__file__).parent / "data" / "BRDC00IGS_R_20240770000_01D_MN.rnx.gz", data / "NAV")
    gp.run(gp.GOptions(year=2024, data_root=str(data), results=str(tmp_path / "res"), nav_mode="rebuild", online=False,
                       parts=["L1.1"]))

    def bad(*a, **k):
        raise ImportError("cannot import name 'Pandas4Warning' from 'pandas.errors'")
    monkeypatch.setattr(sp, "_figs", bad)
    mf = sp.run(sp.SOptions(site="POTS", year=2024, data_root=str(data), results=str(tmp_path / "res"),
                            characterise=False, reference=False))
    out = sp.root(tmp_path / "res", "POTS", 2024)
    assert "Pandas4Warning" in mf["figures_error"]
    assert (out / "manifest.json").exists() and (out / "station_POTS_2024_report.html").exists()
    log = (out / "station_log.txt").read_text()
    assert "L2 figures (days, tracking, noise): failed" in log and "Traceback" in log and "Station check done" in log
