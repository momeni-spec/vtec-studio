"""Synthetic CODE-style IONEX with an AUX block of real CODE satellite DCBs (tests only).

write_gim(dest, doy, sat_ns, station=None, scale=1.0): 25 hourly maps 2.5 x 5 deg, TEC = scale * (8 + 14 cos(LT angle))
x latitude taper; AUX 'DIFFERENTIAL CODE BIASES' with the given satellite P1-P2 (ns) and optional station lines
{(sys, name): ns}. The map is a model, not the real ionosphere: absolute receiver DCBs estimated against it are only
as good as the model; differences (injected biases, satellite sign) are exact."""
import gzip
from pathlib import Path

import numpy as np
import pandas as pd

L_ = lambda body, lab: f"{body:<60}{lab:<20}"


def write_gim(dest, doy, sat_ns, station=None, scale=1.0, systems=("G", "R")):
    lats, lons = np.arange(87.5, -87.6, -2.5), np.arange(-180.0, 180.1, 5.0)
    day = pd.Timestamp("2024-01-01") + pd.Timedelta(days=doy - 1)
    nxt = day + pd.Timedelta(days=1)
    out = [L_("     1.0            IONOSPHERE MAPS     GNSS", "IONEX VERSION / TYPE"),
           L_(f"  {day.year:4d}{day.month:6d}{day.day:6d}     0     0     0", "EPOCH OF FIRST MAP"),
           L_(f"  {nxt.year:4d}{nxt.month:6d}{nxt.day:6d}     0     0     0", "EPOCH OF LAST MAP"),
           L_("  3600", "INTERVAL"), L_("    25", "# OF MAPS IN FILE"), L_("  MSLM", "MAPPING FUNCTION"),
           L_("     0.0", "ELEVATION CUTOFF"), L_("  6371.0", "BASE RADIUS"), L_("     2", "MAP DIMENSION"),
           L_("   506.7 506.7   0.0", "HGT1 / HGT2 / DHGT"), L_("    87.5 -87.5  -2.5", "LAT1 / LAT2 / DLAT"),
           L_("  -180.0 180.0   5.0", "LON1 / LON2 / DLON"), L_("    -1", "EXPONENT"),
           L_("DIFFERENTIAL CODE BIASES", "START OF AUX DATA")]
    for prn, v in sorted(sat_ns.items()):
        if prn[0] not in systems:
            continue
        out.append(L_(f"   {prn}{v:10.3f}{0.01:10.3f}", "PRN / BIAS / RMS"))
    for (s, name), v in (station or {}).items():
        out.append(L_(f"   {s}  {name:<4} 14106M003{v:10.3f}{0.05:10.3f}", "STATION / BIAS / RMS"))
    out += [L_("DIFFERENTIAL CODE BIASES", "END OF AUX DATA"), L_("", "END OF HEADER")]
    LA, LO = np.meshgrid(lats, lons, indexing="ij")
    for kind in ("TEC", "RMS"):
        for k in range(25):
            t = day + pd.Timedelta(hours=k)
            lt = (k + LO / 15.0) % 24
            G = scale * (8 + 14 * np.clip(np.cos(2 * np.pi * (lt - 13) / 24), -0.3, None)) * \
                (0.5 + 0.5 * np.cos(np.radians(LA - 15))) if kind == "TEC" else np.full(LA.shape, 2.0)
            V = np.round(np.clip(G, 0.5, None) * 10).astype(int)
            out.append(L_(f"{k + 1:6d}", f"START OF {kind} MAP"))
            out.append(L_(f"  {t.year:4d}{t.month:6d}{t.day:6d}{t.hour:6d}     0     0", "EPOCH OF CURRENT MAP"))
            for i, lat in enumerate(lats):
                out.append(L_(f"  {lat:6.1f}{-180.0:6.1f}{180.0:6.1f}{5.0:6.1f}{506.7:6.1f}", "LAT/LON1/LON2/DLON/H"))
                for j in range(0, V.shape[1], 16):
                    out.append("".join(f"{v:5d}" for v in V[i, j:j + 16]))
            out.append(L_(f"{k + 1:6d}", f"END OF {kind} MAP"))
    out.append(L_("", "END OF FILE"))
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(gzip.compress(("\n".join(out) + "\n").encode()))
    return dest


def code_sat_p1p2():
    """real CODE monthly P1-P2 satellite DCBs of March 2024 (tests/data/P1P22403.DCB)."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "legacy" / "src"))
    import dcb
    df, _ = dcb.read_code_dcb(Path(__file__).parent / "data" / "P1P22403.DCB")
    return {r.prn: r.value_ns for r in df[df.kind == "sat"].itertuples()}
