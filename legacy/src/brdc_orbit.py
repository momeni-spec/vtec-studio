"""brdc_orbit.py - satellite positions from broadcast navigation records (vectorised, numpy only).

GPS (IS-GPS-200 user algorithm), ECEF WGS84, metres:
    xyz = gps_pos(rec, t)          rec: dict-like of arrays (sqrta, e, m0, dn, omega, omega0, omegadot, i0, idot,
                                   cuc, cus, crc, crs, cic, cis, toe (s of week), toe_s (absolute GPS s)); t absolute GPS s
GLONASS (ICD L1/L2 2008 sec. A.3.1.2, PZ-90 ECEF, RK4 with J2 + Earth rotation + broadcast luni-solar acceleration):
    xyz = glo_pos(state, t0, t, step=60)   state: (N, 9) array x,y,z,vx,vy,vz,ax,ay,az in METRES, m/s, m/s^2
                                           t0, t: arrays of GPS seconds (state epoch and target epoch)
"""
import numpy as np

GM_GPS = 3.986005e14
OMEGA_E = 7.2921151467e-5
GM_GLO = 3.9860044e14
AE_GLO = 6378136.0
J2_GLO = 1.0826257e-3
OMEGA_GLO = 7.292115e-5


def gps_pos(rec, t):
    g = {k: np.asarray(rec[k], float) for k in ("sqrta", "e", "m0", "dn", "omega", "omega0", "omegadot", "i0", "idot",
                                                 "cuc", "cus", "crc", "crs", "cic", "cis", "toe", "toe_s")}
    t = np.asarray(t, float)
    A = g["sqrta"] ** 2
    tk = t - g["toe_s"]
    n = np.sqrt(GM_GPS / A ** 3) + g["dn"]
    M = g["m0"] + n * tk
    E = M.copy()
    for _ in range(12):
        E = E - (E - g["e"] * np.sin(E) - M) / (1 - g["e"] * np.cos(E))
    nu = np.arctan2(np.sqrt(1 - g["e"] ** 2) * np.sin(E), np.cos(E) - g["e"])
    phi = nu + g["omega"]
    s2, c2 = np.sin(2 * phi), np.cos(2 * phi)
    u = phi + g["cus"] * s2 + g["cuc"] * c2
    r = A * (1 - g["e"] * np.cos(E)) + g["crs"] * s2 + g["crc"] * c2
    i = g["i0"] + g["cis"] * s2 + g["cic"] * c2 + g["idot"] * tk
    xp, yp = r * np.cos(u), r * np.sin(u)
    Om = g["omega0"] + (g["omegadot"] - OMEGA_E) * tk - OMEGA_E * g["toe"]
    cO, sO, ci = np.cos(Om), np.sin(Om), np.cos(i)
    return np.stack([xp * cO - yp * ci * sO, xp * sO + yp * ci * cO, yp * np.sin(i)], axis=-1)


def _glo_deriv(s, acc):
    x, y, z, vx, vy, vz = s.T
    r2 = x * x + y * y + z * z
    r = np.sqrt(r2)
    a = GM_GLO / r ** 3
    b = 1.5 * J2_GLO * GM_GLO * AE_GLO ** 2 / r ** 5
    z2r = 5 * z * z / r2
    ax = -a * x - b * x * (1 - z2r) + OMEGA_GLO ** 2 * x + 2 * OMEGA_GLO * vy + acc[:, 0]
    ay = -a * y - b * y * (1 - z2r) + OMEGA_GLO ** 2 * y - 2 * OMEGA_GLO * vx + acc[:, 1]
    az = -a * z - b * z * (3 - z2r) + acc[:, 2]
    return np.stack([vx, vy, vz, ax, ay, az], axis=1)


def glo_pos(state, t0, t, step=60.0):
    state = np.atleast_2d(np.asarray(state, float))
    dt = np.asarray(t, float) - np.asarray(t0, float)
    dt = np.broadcast_to(dt, (state.shape[0],)).astype(float)
    s = state[:, :6].copy(); acc = state[:, 6:9]
    nstep = int(np.ceil(np.max(np.abs(dt)) / step)) if len(dt) else 0
    if nstep == 0:
        return s[:, :3]
    h = (dt / nstep)[:, None]
    for _ in range(nstep):
        k1 = _glo_deriv(s, acc)
        k2 = _glo_deriv(s + 0.5 * h * k1, acc)
        k3 = _glo_deriv(s + 0.5 * h * k2, acc)
        k4 = _glo_deriv(s + h * k3, acc)
        s = s + h / 6.0 * (k1 + 2 * k2 + 2 * k3 + k4)
    return s[:, :3]


def glo_state_from_df(df):
    """(N, 9) state in metres from rnx2nav GLONASS columns (km, km/s, km/s^2)."""
    return 1000.0 * df[["x", "y", "z", "xdot", "ydot", "zdot", "xacc", "yacc", "zacc"]].to_numpy(float)
