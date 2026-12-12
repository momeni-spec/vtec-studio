"""Synthetic CODE-style IONEX files (code-path tests only): usage  python tests/make_gim.py <data_dir> <doy> [<doy> ...]
Writes <data_dir>/GIM_2024/COD0OPSFIN_2024DDD0000_01D_01H_GIM.INX.gz with 25 hourly TEC + RMS maps, 2.5 x 5 deg,
HGT 450 km, exponent -1; TEC = 14 + 12 * cos(local-time angle) (+ latitude taper), RMS 3 TECU."""
import gzip
import sys
from pathlib import Path

import numpy as np
import pandas as pd

data, days = Path(sys.argv[1]), [int(a) for a in sys.argv[2:]]
L_ = lambda body, lab: f"{body:<60}{lab:<20}"
lats, lons = np.arange(87.5, -87.6, -2.5), np.arange(-180.0, 180.1, 5.0)
(data / "GIM_2024").mkdir(parents=True, exist_ok=True)
for doy in days:
    day = pd.Timestamp("2024-01-01") + pd.Timedelta(days=doy - 1)
    out = [L_("     1.0            IONOSPHERE MAPS     GNSS", "IONEX VERSION / TYPE"),
           L_("synthetic test map", "PGM / RUN BY / DATE"),
           L_(f"  {day.year:4d}{day.month:6d}{day.day:6d}     0     0     0", "EPOCH OF FIRST MAP"),
           L_(f"  {day.year:4d}{day.month:6d}{day.day + 1 if day.day < 28 else day.day:6d}     0     0     0", "EPOCH OF LAST MAP"),
           L_("  3600", "INTERVAL"), L_("    25", "# OF MAPS IN FILE"), L_("  NONE", "MAPPING FUNCTION"),
           L_("     0.0", "ELEVATION CUTOFF"), L_("  6371.0", "BASE RADIUS"), L_("     2", "MAP DIMENSION"),
           L_("   450.0 450.0   0.0", "HGT1 / HGT2 / DHGT"), L_("    87.5 -87.5  -2.5", "LAT1 / LAT2 / DLAT"),
           L_("  -180.0 180.0   5.0", "LON1 / LON2 / DLON"), L_("    -1", "EXPONENT"), L_("", "END OF HEADER")]
    LA, LO = np.meshgrid(lats, lons, indexing="ij")
    for kind in ("TEC", "RMS"):
        for k in range(25):
            t = day + pd.Timedelta(hours=k)
            lt = (k + LO / 15.0) % 24
            G = (14 + 12 * np.cos(2 * np.pi * (lt - 14) / 24)) * (0.6 + 0.4 * np.cos(np.radians(LA))) \
                if kind == "TEC" else np.full(LA.shape, 3.0)
            V = np.round(np.clip(G, 0.5, None) * 10).astype(int)
            out.append(L_(f"{k + 1:6d}", f"START OF {kind} MAP"))
            out.append(L_(f"  {t.year:4d}{t.month:6d}{t.day:6d}{t.hour:6d}     0     0", "EPOCH OF CURRENT MAP"))
            for i, lat in enumerate(lats):
                out.append(L_(f"  {lat:6.1f}{-180.0:6.1f}{180.0:6.1f}{5.0:6.1f}{450.0:6.1f}", "LAT/LON1/LON2/DLON/H"))
                for j in range(0, V.shape[1], 16):
                    out.append("".join(f"{v:5d}" for v in V[i, j:j + 16]))
            out.append(L_(f"{k + 1:6d}", f"END OF {kind} MAP"))
    out.append(L_("", "END OF FILE"))
    (data / "GIM_2024" / f"COD0OPSFIN_2024{doy:03d}0000_01D_01H_GIM.INX.gz").write_bytes(
        gzip.compress(("\n".join(out) + "\n").encode()))
print("GIM files:", days)
