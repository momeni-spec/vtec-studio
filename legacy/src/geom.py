"""geom.py - receiver/satellite geometry for Phase 2.02 (COTE 2024). numpy/pandas only.

v1.1 (P2_02 Cell 2: dipole, solar/magnetic local time, mapping; v1.0 Cell 1). Functions:
  gps_seconds(epochs)                 datetime64 / pandas datetimes (GPS time) -> seconds since 1980-01-06
  ecef2geodetic(x, y, z)              WGS84 latitude, longitude (deg), height (m); iterative, < 1 mm
  azel(rec_xyz, sat_xyz)              azimuth, elevation (deg, geodetic normal), range (m)
  nearest_record(sv, t, rec_sv, rec_t, max_dt)
                                      index of the nearest record of the same satellite with |t - rec_t| <= max_dt
                                      (-1 if none) and t - rec_t; at an exact tie the EARLIER record is used
  gps_positions(nav, sv, t, max_dt)   ECEF (m) from records with columns of rnx2nav / nav_clean_gps (t = toe_s)
  glo_positions(nav, sv, t, max_dt)   ECEF (m) from records with columns of rnx2nav / nav_clean_glo (t = GPS s)
  rtn(d, r, v)                        split position differences into radial, along-track, cross-track
  geometric_passes(grid, el_min=0)   passes from a full-day elevation grid + what the receiver observed in them
  dipole_coeffs(when)                 IGRF g10, g11, h11 (nT) at a date, from ppigrf's bundled IGRF-14 file   [v1.1]
  dipole(lat, lon, coeffs)            centred-dipole magnetic latitude / longitude (deg)                       [v1.1]
  subsolar(t_gps)                     subsolar latitude / longitude (deg) at GPS seconds (low-precision sun)   [v1.1]
  local_times(t_gps, lon, mlon, c)    mean solar local time and dipole magnetic local time (h)                [v1.1]
  mapping_thin_shell(el, h, r_rec, r_shell)   vertical/slant factor cos(z'), sin z' = r_rec/r_shell cos(el)  [v1.1]

Positions are at the reception epoch (no light-time, no Sagnac correction): the satellite moves
~0.25 km during the ~70 ms signal travel time -> < 0.001 deg in elevation, irrelevant for IPP.
"""
import numpy as np
import pandas as pd

import brdc_orbit

__version__ = "1.1"
GPS_EPOCH = np.datetime64("1980-01-06T00:00:00", "ns")
A_WGS, F_WGS = 6378137.0, 1 / 298.257223563
E2_WGS = F_WGS * (2 - F_WGS)


def gps_seconds(epochs):
    e = pd.to_datetime(pd.Series(epochs))
    if getattr(e.dt, "tz", None) is not None:
        e = e.dt.tz_localize(None)
    return (e.to_numpy("datetime64[ns]") - GPS_EPOCH) / np.timedelta64(1, "s")


def ecef2geodetic(x, y, z):
    x, y, z = (np.asarray(v, float) for v in (x, y, z))
    lon = np.arctan2(y, x)
    p = np.hypot(x, y)
    lat = np.arctan2(z, p * (1 - E2_WGS))
    h = np.zeros_like(p)
    for _ in range(10):
        n = A_WGS / np.sqrt(1 - E2_WGS * np.sin(lat) ** 2)
        h = p / np.cos(lat) - n
        lat = np.arctan2(z, p * (1 - E2_WGS * n / (n + h)))
    return np.degrees(lat), np.degrees(lon), h


def azel(rec_xyz, sat_xyz):
    rec = np.asarray(rec_xyz, float).reshape(3)
    s = np.atleast_2d(np.asarray(sat_xyz, float))
    lat, lon, _ = ecef2geodetic(*rec)
    la, lo = np.radians(lat), np.radians(lon)
    d = s - rec
    e = -np.sin(lo) * d[:, 0] + np.cos(lo) * d[:, 1]
    n = -np.sin(la) * np.cos(lo) * d[:, 0] - np.sin(la) * np.sin(lo) * d[:, 1] + np.cos(la) * d[:, 2]
    u = np.cos(la) * np.cos(lo) * d[:, 0] + np.cos(la) * np.sin(lo) * d[:, 1] + np.sin(la) * d[:, 2]
    rng = np.sqrt(e * e + n * n + u * u)
    az = np.degrees(np.arctan2(e, n)) % 360.0
    el = np.degrees(np.arcsin(np.clip(u / rng, -1, 1)))
    return az, el, rng


def nearest_record(sv, t, rec_sv, rec_t, max_dt):
    sv = np.asarray(sv).astype(str)
    t = np.asarray(t, float)
    rec_sv = np.asarray(rec_sv).astype(str)
    rec_t = np.asarray(rec_t, float)
    idx = np.full(len(t), -1, int)
    dt = np.full(len(t), np.nan)
    for s in np.unique(sv):
        m = np.flatnonzero(sv == s)
        r = np.flatnonzero(rec_sv == s)
        if len(r) == 0:
            continue
        r = r[np.argsort(rec_t[r], kind="stable")]
        tr = rec_t[r]
        j = np.searchsorted(tr, t[m])
        jl, jr = np.clip(j - 1, 0, len(r) - 1), np.clip(j, 0, len(r) - 1)
        pick = np.where(np.abs(t[m] - tr[jl]) <= np.abs(t[m] - tr[jr]), jl, jr)
        d = t[m] - tr[pick]
        ok = np.abs(d) <= max_dt
        idx[m[ok]] = r[pick[ok]]
        dt[m[ok]] = d[ok]
    return idx, dt


def _gps_xyz(nav, idx, t):
    rec = {k: nav[k].to_numpy(float)[idx] for k in ("sqrta", "e", "m0", "dn", "omega", "omega0", "omegadot", "i0",
                                                     "idot", "cuc", "cus", "crc", "crs", "cic", "cis", "toe", "toe_s")}
    return brdc_orbit.gps_pos(rec, t)


def gps_positions(nav, sv, t, max_dt, with_velocity=False):
    """nav: DataFrame (rnx2nav or nav_clean_gps; record time column 't' or 'toe_s'). Returns xyz (n,3), idx, dt[, v]."""
    tcol = "t" if "t" in nav.columns else "toe_s"
    t = np.asarray(t, float)
    idx, dt = nearest_record(sv, t, nav["sv"], nav[tcol], max_dt)
    xyz = np.full((len(t), 3), np.nan)
    vel = np.full((len(t), 3), np.nan)
    ok = idx >= 0
    if ok.any():
        xyz[ok] = _gps_xyz(nav, idx[ok], t[ok])
        if with_velocity:
            vel[ok] = (_gps_xyz(nav, idx[ok], t[ok] + 0.5) - _gps_xyz(nav, idx[ok], t[ok] - 0.5))
    return (xyz, idx, dt, vel) if with_velocity else (xyz, idx, dt)


def glo_positions(nav, sv, t, max_dt, step=60.0, with_velocity=False):
    """nav: DataFrame (nav_clean_glo: 't' = GPS seconds; rnx2nav: toc_s UTC -> + leap). Returns xyz, idx, dt[, v]."""
    if "t" in nav.columns:
        tr = nav["t"].to_numpy(float)
    else:
        tr = nav["toc_s"].to_numpy(float) + 18.0
    t = np.asarray(t, float)
    idx, dt = nearest_record(sv, t, nav["sv"], tr, max_dt)
    xyz = np.full((len(t), 3), np.nan)
    vel = np.full((len(t), 3), np.nan)
    ok = np.flatnonzero(idx >= 0)
    if len(ok):
        st = brdc_orbit.glo_state_from_df(nav.iloc[idx[ok]])
        t0 = tr[idx[ok]]
        # glo_pos uses one step count for all rows (set by the largest |dt|): run in |dt| groups of 5 min
        grp = np.floor(np.abs(t[ok] - t0) / 300.0)
        for gval in np.unique(grp):
            m = grp == gval
            xyz[ok[m]] = brdc_orbit.glo_pos(st[m], t0[m], t[ok][m], step=step)
            if with_velocity:
                vel[ok[m]] = (brdc_orbit.glo_pos(st[m], t0[m], t[ok][m] + 0.5, step=step)
                              - brdc_orbit.glo_pos(st[m], t0[m], t[ok][m] - 0.5, step=step))
    return (xyz, idx, dt, vel) if with_velocity else (xyz, idx, dt)


def rtn(d, r, v):
    """Radial, along-track, cross-track components (m) of difference vectors d at positions r, velocity v."""
    d, r, v = (np.atleast_2d(np.asarray(a, float)) for a in (d, r, v))
    er = r / np.linalg.norm(r, axis=1, keepdims=True)
    ec = np.cross(r, v)
    ec /= np.linalg.norm(ec, axis=1, keepdims=True)
    ea = np.cross(ec, er)
    return (d * er).sum(1), (d * ea).sum(1), (d * ec).sum(1)


def geometric_passes(grid, dt_s=30.0, el_min=0.0):
    """grid: DataFrame sv, t (GPS s), el (deg, NaN = no position), observed (bool), sorted by sv, t.
    A geometric pass = run of epochs with el > el_min (use a negative value for an elevated station: horizon dip). For each pass: start/end, whether it is cut by the day
    edges or by missing positions, max elevation, first/last observed epoch and their elevations,
    epochs above 0 and 10 deg and how many of them were observed, observed gaps (> 1 epoch) inside the pass."""
    rows = []
    for s, g in grid.groupby("sv", sort=True):
        t = g.t.to_numpy(float)
        el = g.el.to_numpy(float)
        ob = g.observed.to_numpy(bool)
        up = np.nan_to_num(el, nan=-90.0) > el_min
        if not up.any():
            continue
        e = np.diff(np.r_[0, up.astype(int), 0])
        starts, ends = np.flatnonzero(e == 1), np.flatnonzero(e == -1) - 1
        for a, b in zip(starts, ends):
            sl = slice(a, b + 1)
            o = np.flatnonzero(ob[sl])
            cut_start = a == 0 or np.isnan(el[a - 1])
            cut_end = b == len(t) - 1 or np.isnan(el[b + 1])
            r = {"sv": s, "t_start": t[a], "t_end": t[b], "dur_h": (t[b] - t[a] + dt_s) / 3600.0,
                 "cut_start": bool(cut_start), "cut_end": bool(cut_end),
                 "el_max": float(np.nanmax(el[sl])), "n_up": b - a + 1,
                 "n_up0": int((el[sl] > 0).sum()), "n_up10": int((el[sl] >= 10).sum()), "n_obs": len(o),
                 "n_obs10": int((ob[sl] & (el[sl] >= 10)).sum())}
            if len(o):
                i0, i1 = a + o[0], a + o[-1]
                r.update(t_first_obs=t[i0], t_last_obs=t[i1], el_first_obs=el[i0], el_last_obs=el[i1])
                inner = ob[i0:i1 + 1]
                ee = np.diff(np.r_[1, inner.astype(int), 1])
                gl = np.flatnonzero(ee == 1) - np.flatnonzero(ee == -1)
                r.update(n_gaps_inside=int((gl > 1).sum()), epochs_gaps_inside=int(gl[gl > 1].sum()),
                         n_single_missing=int((gl == 1).sum()))
            else:
                r.update(t_first_obs=np.nan, t_last_obs=np.nan, el_first_obs=np.nan, el_last_obs=np.nan,
                         n_gaps_inside=0, epochs_gaps_inside=0, n_single_missing=0)
            rows.append(r)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- v1.1: magnetic coordinates, local time, mapping
_IGRF_FALLBACK = {"2024-03-17": (-29358.48, -1416.82, 4562.62)}       # IGRF-14, used only if ppigrf is missing
# IGRF dipole terms g10, g11, h11 (nT) at the epochs (IGRF-13 DGRF 2000-2015, IGRF-14 DGRF 2020 / IGRF 2025) and the
# 2025-2030 secular variation (nT / yr): used, linearly interpolated, only if ppigrf is missing
_IGRF_DIPOLE = {2000: (-29619.4, -1728.2, 5186.1), 2005: (-29554.63, -1669.05, 5077.99),
                2010: (-29496.57, -1586.42, 4944.26), 2015: (-29441.46, -1501.77, 4795.99),
                2020: (-29403.41, -1451.37, 4653.35), 2025: (-29350.0, -1410.3, 4545.5)}
_IGRF_SV = (12.6, 10.0, -21.5)


def _dipole_fallback(when):
    t = pd.Timestamp(when)
    y = t.year + (t.dayofyear - 1) / (366 if t.is_leap_year else 365)
    ks = sorted(_IGRF_DIPOLE)
    if y >= ks[-1]:
        return tuple(a + b * (y - ks[-1]) for a, b in zip(_IGRF_DIPOLE[ks[-1]], _IGRF_SV))
    y = max(y, ks[0])
    k0 = max(k for k in ks if k <= y)
    k1 = min(k for k in ks if k > y)
    f = (y - k0) / (k1 - k0)
    return tuple(a + f * (b - a) for a, b in zip(_IGRF_DIPOLE[k0], _IGRF_DIPOLE[k1]))


def dipole_coeffs(when):
    """g10, g11, h11 (nT) interpolated to `when` from ppigrf's IGRF file; source string."""
    try:
        import ppigrf
        g, h = ppigrf.ppigrf.read_shc()
        t = pd.Timestamp(when)
        gi = g.reindex(g.index.union([t])).interpolate(method="time").loc[t]
        hi = h.reindex(h.index.union([t])).interpolate(method="time").loc[t]
        return (float(gi[(1, 0)]), float(gi[(1, 1)]), float(hi[(1, 1)])), "ppigrf IGRF file"
    except Exception as e:                                             # noqa: BLE001
        return _dipole_fallback(when), f"built-in IGRF dipole terms ({type(e).__name__})"


def dipole(lat, lon, coeffs):
    """Centred-dipole (geomagnetic) latitude and longitude in deg. Geographic lat is used as geocentric
    (difference < 0.2 deg, negligible for a dipole frame)."""
    g10, g11, h11 = coeffs
    b0 = np.sqrt(g10 ** 2 + g11 ** 2 + h11 ** 2)
    th0 = np.arccos(-g10 / b0)                      # colatitude of the boreal geomagnetic pole
    ph0 = np.arctan2(-h11, -g11)                    # its longitude
    la, lo = np.radians(np.asarray(lat, float)), np.radians(np.asarray(lon, float))
    x, y, z = np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)
    # rotate about z by -ph0, then about y by -th0
    x1, y1 = x * np.cos(ph0) + y * np.sin(ph0), -x * np.sin(ph0) + y * np.cos(ph0)
    x2, z2 = x1 * np.cos(th0) - z * np.sin(th0), x1 * np.sin(th0) + z * np.cos(th0)
    return np.degrees(np.arcsin(np.clip(z2, -1, 1))), np.degrees(np.arctan2(y1, x2))


def subsolar(t_gps, leap=18.0):
    """Subsolar point (deg) from a low-precision solar ephemeris (Astronomical Almanac, ~0.01 deg)."""
    t = np.asarray(t_gps, float) - leap
    jd = t / 86400.0 + 2444244.5                   # GPS epoch 1980-01-06 = JD 2444244.5
    n = jd - 2451545.0
    L = np.radians((280.460 + 0.9856474 * n) % 360)
    g = np.radians((357.528 + 0.9856003 * n) % 360)
    lam = L + np.radians(1.915) * np.sin(g) + np.radians(0.020) * np.sin(2 * g)
    eps = np.radians(23.439 - 4e-7 * n)
    dec = np.arcsin(np.sin(eps) * np.sin(lam))
    ra = np.arctan2(np.cos(eps) * np.sin(lam), np.cos(lam))
    gmst = np.radians((280.46061837 + 360.98564736629 * n) % 360)
    lon = np.degrees((ra - gmst + np.pi) % (2 * np.pi) - np.pi)
    return np.degrees(dec), lon


def local_times(t_gps, lon, mlon, coeffs, leap=18.0):
    """Mean solar local time LT = UT + lon/15 and dipole MLT = 12 + (mlon - mlon_subsolar)/15 (hours)."""
    t = np.asarray(t_gps, float) - leap
    ut = (t % 86400.0) / 3600.0
    lt = (ut + np.asarray(lon, float) / 15.0) % 24
    slat, slon = subsolar(t_gps, leap)
    _, smlon = dipole(slat, slon, coeffs)
    mlt = (12.0 + (np.asarray(mlon, float) - smlon) / 15.0) % 24
    return lt, mlt


def mapping_thin_shell(el, h, r_rec=6371e3, r_shell_base=6371e3):
    """cos(z') with sin z' = r_rec / (r_shell_base + h) * cos(el). PyTECGg uses r_rec = r_shell_base = 6371 km."""
    return np.cos(np.arcsin(r_rec / (r_shell_base + h) * np.cos(np.radians(np.asarray(el, float)))))
