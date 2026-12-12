"""Test data for the wired chain from the real DOY 077 test pack (Claude's tests; not needed by users).

usage: python tests/make_doy077.py <pack_dir> <data_dir> <navtables_dir>
  <data_dir>/observation/cote0770.24d.gz      real COTE observations of 2024-03-17
  <navtables_dir>/nav_clean_gps_2024.csv.gz   real GPS records of brdc0770.24n.gz (policy_ok = health 0)
  <navtables_dir>/nav_clean_glo_2024.csv.gz   SYNTHETIC GLONASS (GPS orbits rotated 120 deg; code-path only),
                                              as in the P3_01 fixture make_p301_fixture.py
"""
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "legacy" / "src"))
import brdc_orbit  # noqa: E402
import rnx2nav  # noqa: E402

pack, data, navd = (Path(a) for a in sys.argv[1:4])
(data / "observation").mkdir(parents=True, exist_ok=True)
navd.mkdir(parents=True, exist_ok=True)
shutil.copy(pack / "cote0770.24d.gz", data / "observation" / "cote0770.24d.gz")
shutil.copy(pack / "nav_policy_phase2.json", navd / "nav_policy_phase2.json")
T_DAY0 = int(round((pd.Timestamp("2024-03-17") - pd.Timestamp("1980-01-06")).total_seconds()))
_, ng, _ = rnx2nav.read_nav2(pack / "brdc0770.24n.gz")
ng["t"] = ng.toe_s
ng["policy_ok"] = ng.health.astype(int) == 0
ng.drop(columns=["toc"]).to_csv(navd / "nav_clean_gps_2024.csv.gz", index=False)
ok = ng[ng.policy_ok].drop_duplicates(["sv", "t"])
ang = np.radians(120.0)
Rz = np.array([[np.cos(ang), -np.sin(ang), 0], [np.sin(ang), np.cos(ang), 0], [0, 0, 1]])
rows = []
for n in range(1, 25):
    gsv = f"G{(n - 1) % 32 + 1:02d}"
    if gsv not in set(ok.sv):
        gsv = sorted(set(ok.sv))[n % len(set(ok.sv))]
    g = ok[ok.sv == gsv].sort_values("t")
    for tc in np.arange(T_DAY0 - 3600, T_DAY0 + 86400 + 3600, 1800.0):
        k = int(np.argmin(np.abs(g.t.to_numpy() - tc)))
        rec = {c: g[c].to_numpy(float)[k:k + 1] for c in ("sqrta", "e", "m0", "dn", "omega", "omega0", "omegadot", "i0",
                                                          "idot", "cuc", "cus", "crc", "crs", "cic", "cis", "toe", "toe_s")}
        p = brdc_orbit.gps_pos(rec, [tc])[0] @ Rz.T
        v = (brdc_orbit.gps_pos(rec, [tc + 0.5])[0] - brdc_orbit.gps_pos(rec, [tc - 0.5])[0]) @ Rz.T
        rows.append({"sv": f"R{n:02d}", "x": p[0] / 1e3, "y": p[1] / 1e3, "z": p[2] / 1e3, "xdot": v[0] / 1e3,
                     "ydot": v[1] / 1e3, "zdot": v[2] / 1e3, "xacc": 0.0, "yacc": 0.0, "zacc": 0.0, "health": 0,
                     "toc_s": tc - 18.0, "t": tc, "policy_ok": True})
pd.DataFrame(rows).to_csv(navd / "nav_clean_glo_2024.csv.gz", index=False)
print("fixture: GPS records", len(ng), "- synthetic GLONASS records", len(rows))
