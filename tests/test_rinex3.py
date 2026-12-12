"""v0.9: RINEX 3 observation / navigation files and a whole chain for a new station (POTS, real files when present)."""
import json
import time
from pathlib import Path

import pandas as pd
import pytest

from vtecstudio import registry, rinex3, runner
from vtecstudio.recipe import Recipe

UP = Path("/mnt/user-data/uploads")
OBS = next(iter(sorted(UP.glob("*POTS00DEU_R_20240770000_01D_30S_MO.crx"))), None) if UP.exists() else None
NAV = next(iter(sorted(UP.glob("*BRDC00IGS_R_20240770000_01D_MN.rnx"))), None) if UP.exists() else None
RINEX3_V0207 = "70f72c389c15"          # sha256[:12] of vtecstudio/rinex3.py in v0.20.7 (main, PR #46)
LEGACY_V0207 = "abc4355beded8942"      # workspace.code_hash() (legacy/src) in v0.20.7
real = pytest.mark.skipif(OBS is None or NAV is None, reason="real POTS DOY 077 files not available")


def test_header_and_detection(tmp_path):
    f = tmp_path / "ABCD00XYZ_R_20240770000_01D_30S_MO.rnx"
    hdr = ["     3.04           OBSERVATION DATA    M                   RINEX VERSION / TYPE",
           "ABCD00XYZ                                                   MARKER NAME",
           "  3800689.6341   882077.3857  5028791.3179                  APPROX POSITION XYZ",
           "G    4 C1C L1C C2W L2W                                      SYS / # / OBS TYPES",
           "R    4 C1P L1C C2P L2P                                      SYS / # / OBS TYPES",
           "    30.000                                                  INTERVAL",
           "                                                            END OF HEADER",
           "> 2024 03 17 00 00  0.0000000  0  2",
           "G05" + "".join(f"{v:14.3f} {q}" for v, q in ((20000000, 7), (105100000, 7), (20000005, 6), (81900000, 6))),
           "R07" + "".join(f"{v:14.3f} {q}" for v, q in ((21000000, 7), (112000000, 7), (21000004, 6), (87100000, 6)))]
    f.write_text("\n".join(hdr) + "\n")
    assert rinex3.is_rinex3(f)
    df, info = rinex3.read_obs3(f)
    assert info["signals"]["G"] == {"L1": "L1C", "L2": "L2W", "C1": "C1C", "P2": "C2W"}
    assert info["signals"]["R"]["P1"] == "C1P" and info["approx_xyz"][0] == 3800689.6341
    g = df[df.sv == "G05"].iloc[0]
    assert g.C1 == 20000000.0 and g.P2 == 20000005.0 and g.L2 == 81900000.0 and g.SSI_L1 == 7


@real
def test_real_pots_observations():
    df, info = rinex3.read_obs3(OBS)
    assert info["n_epochs"] == 2880 and info["interval"] == 30.0 and "JAVAD" in info["receiver"]
    assert info["signals"]["G"]["L2"] == "L2W" and info["signals"]["R"]["P2"] == "C2P"
    assert df.sv.str[0].isin(["G", "R"]).all() and df.sv.nunique() >= 55


@real
def test_real_pots_navigation_equals_rinex2_values():
    G, R, inf = rinex3.read_nav3(NAV)
    assert inf["n_bad"] == 0 and len(G) > 400 and len(R) > 1000
    k = R.groupby("sv").k.agg(lambda s: s.mode().iat[0]).to_dict()
    assert k["R01"] == 1 and k["R02"] == -4 and k["R10"] == -7          # frequency channels of the frozen table


@real
def test_pots_whole_chain_with_rebuilt_navigation(tmp_path):
    """POTS DOY 077, RINEX 3 observations and navigation only: tables rebuilt, daily chain, GIM step, M4, export."""
    import subprocess
    import sys
    data = tmp_path / "data"
    (data / "POTS_2024").mkdir(parents=True)
    (data / "NAV_2024").mkdir()
    (data / "POTS_2024" / OBS.name.split("-", 1)[-1]).symlink_to(OBS)
    (data / "NAV_2024" / NAV.name.split("-", 1)[-1]).symlink_to(NAV)
    subprocess.run([sys.executable, str(Path(__file__).parent / "make_gim.py"), str(data), "76", "77", "78"],
                   check=True, capture_output=True)
    cat = registry.load()
    r = Recipe(site="POTS", years=[2024], doy_ranges="77", data_root=str(data), output_root=str(tmp_path / "out"),
               models=["M3", "M4", "E4"], geometries=["mslm"], figures=[], steps=["P3_03_C5", "P3_03_S"],
               folders={"obs": str(data / "POTS_2024")})
    st = runner.start(r, cat, registry.resolve(cat, r.steps, r.models), runner.RunState())
    for _ in range(1200):
        if st.done:
            break
        time.sleep(0.2)
    assert all(v == "ok" for v in st.results.values()), st.results
    S = pd.read_csv(tmp_path / "out" / "_cache" / "POTS_2024" / "outputs" / "P3_01" / "batch_status.csv")
    assert S.status[0] == "ok" and S.pct_levelled[0] > 97 and 15 < S.veq_M3_mean_mslm[0] < 26
    fin = tmp_path / "out" / "POTS_2024_DOY077" / "outputs" / "FINAL"
    assert (fin / "POTS_2024077_veq.csv").exists() and (fin / "HIGHRATE" / "POTS_2024077_veqE4.csv.gz").exists()
    rd = (fin / "README_POTS_2024_VTEC.txt").read_text()
    assert "POTS 2024" in rd and "315-332" not in rd and "~2.6 slant TECU" not in rd
    E = pd.read_csv(fin / "HIGHRATE" / "POTS_2024077_veqE4.csv.gz")       # E4 around POTS, not around COTE
    Q = pd.read_csv(fin / "POTS_2024077_veq.csv")
    assert abs(E.veq_E4.mean() - Q.veq_M4_mslm.mean()) < 2.0
    fz = json.loads((tmp_path / "out" / "_cache" / "POTS_2024" / "frozen_phase3_POTS.json").read_text())
    ratios = {b["sys"]: [] for b in fz["station_noise_model"]["bins"]}
    for b in fz["station_noise_model"]["bins"]:
        ratios[b["sys"]].append(b["station"] / b["cote"])
    assert sorted(ratios["R"])[len(ratios["R"]) // 2] > 2.0                 # JAVAD GLONASS MW noise 2-3 x COTE's
    P = pd.read_csv(tmp_path / "out" / "POTS_2024_DOY077" / "outputs" / "P3_01" / "batch_status.csv")
    assert not isinstance(P.nav_flag[0], str) and "G01" in P.nav_unhealthy[0]   # unhealthy G01 does not flag the day


def test_every_cell_that_reads_observations_is_redirected():
    """Original cells that look for / decode observation files themselves must use the program's finder and the
    RINEX 2/3 reader (v0.21: P3_01 Cell 3 found no POTS RINEX 3 file -> KeyError 'sv' on a full year)."""
    import re
    from vtecstudio.steps import cells
    cat = registry.load()
    for s in cat.steps.values():
        if not getattr(s, "cell", None) or getattr(s, "moved", None):
            continue
        src = cells.cell_source(s.cell)
        if cells.OBS_CALLS[0][0] in src:
            for a, b in cells.OBS_CALLS:
                src = src.replace(a, b)
        left = re.findall(r"day_chain\.(?:find_obs|decode)\(|crx2_data\.read_crx_obs\(", src)
        assert not left, (s.id, left)


@real
def test_cell_finds_and_reads_rinex3_after_reload(tmp_path):
    """OBS_PRELUDE in a separate process: the station's RINEX 3 name is found, decoded (G and R, header position) and
    the redirection survives importlib.reload(day_chain), as P3_01 Cell 3 does."""
    import subprocess
    import sys
    from vtecstudio.recipe import load_profile
    from vtecstudio.steps import cells
    data = tmp_path / "data"
    (data / "POTS_2024").mkdir(parents=True)
    name = OBS.name.split("-", 1)[-1]
    (data / "POTS_2024" / name).symlink_to(OBS)
    r = Recipe(site="POTS", years=[2024], doy_ranges="77", data_root=str(data), output_root=str(tmp_path / "out"),
               folders={"obs": str(data / "POTS_2024")})
    env = dict(**__import__("os").environ, **{k: v for k, v in cells.obs_env(
        r, load_profile("POTS"), 2024, tmp_path / "cell").items() if k != "_n"})
    m = json.loads(Path(env["VTEC_OBS_MAP"]).read_text())
    assert m == {"2024-077": str(data / "POTS_2024" / name)}
    code = ("import os as _vo\n" + cells.OBS_PRELUDE + "import importlib, day_chain\nimportlib.reload(day_chain)\n"
            "DATA, YEAR = None, 2024\n"
            "for d in (76, 77):\n"
            "    f = _vtec_find_obs(DATA, YEAR, d)\n"
            "    print(d, f is not None)\n"
            "    if f is not None:\n"
            "        df, info = _vtec_decode(f)\n"
            "        print('rows', len(df), sorted(df.sys.unique()), round(info['approx_xyz'][0]))\n")
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=600)
    assert out.returncode == 0, out.stderr[-2000:]
    lines = out.stdout.split("\n")
    assert "76 False" in lines and "77 True" in lines
    rows = next(ln for ln in lines if ln.startswith("rows"))
    assert "['G', 'R']" in rows and int(rows.split()[1]) > 50000 and rows.endswith("3800690")


def test_day_fingerprint_code_unchanged_since_full_year_run():
    """Cached days stay valid: legacy/src and rinex3.py (part of every RINEX 3 day's fingerprint) are byte-identical
    to v0.20.7, the version of the user's full-year POTS run (366 days processed 2026-12-05)."""
    import hashlib
    from vtecstudio import workspace
    root = Path(__file__).resolve().parents[1]
    assert hashlib.sha256((root / "vtecstudio" / "rinex3.py").read_bytes()).hexdigest()[:12] == RINEX3_V0207
    assert workspace.code_hash() == LEGACY_V0207
