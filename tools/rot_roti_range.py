"""ROT and ROTI for any time range, from the VTEC Studio product files - shows the figures, saves nothing.

Edit the SETTINGS block below and run the file (Spyder, Jupyter, VS Code or "python rot_roti_range.py").
After the run, the results stay in memory for your own work:
    S = ROT of every satellite and 30-s epoch      R = ROTI per satellite and window      D = summary per day

Files read:   <RESULTS_ROOT>\\<PERIOD_FOLDER>\\outputs\\FINAL\\<SITE>_<YYYY><DDD>_vtec.csv.gz   (one per day)
              e.g. D:\\GNSS\\VTEC_Studio_results\\POTS_2024_DOY001-366\\
                   outputs\\FINAL\\POTS_2024131_vtec.csv.gz

Method (the same as VTEC Studio, step P3_03_R; checked identical):
  STEC   calibrated slant TEC from the carrier phase (column stec_M4_mslm, TECU), levelled: smooth; its constant
         offsets (biases, levelling) are the same along an arc and cancel in ROT.
  ROT    (STEC_k - STEC_k-1) / dt, dt in minutes, only between CONSECUTIVE epochs (dt <= 31 s) of the SAME satellite
         and the SAME arc (no ROT across a cycle slip or a gap; the first epoch of an arc has none). TECU/min.
  steps  a single ROT > 2 TECU/min and > 4 x both neighbours (undetected slip), or a +/- spike pair: flagged
         (S.step = True) and not used in ROTI.
  ROTI   sqrt(<ROT^2> - <ROT>^2) = population standard deviation (1/N) of the step-free ROT of one satellite in a
         window (Pi et al. 1997; Nguyen et al. 2022, Remote Sens. 14, 10, Eq. 3). Block windows on the GPS-time grid
         (00:00, 00:05 ...), at least 60 % of the possible values (5 min -> >= 6 of 10).
  time   the files are in GPS time; UTC = GPST - 18 s. Solar local time at the pierce point = UT + longitude / 15.
"""
from datetime import datetime, timedelta
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# =============================================== SETTINGS (edit) ===============================================
RESULTS_ROOT = r"D:\GNSS\VTEC_Studio_results"
PERIOD_FOLDER = "POTS_2024_DOY001-366"        # the run folder inside RESULTS_ROOT
SITE = "POTS"
START = "2024-05-10 12:00"                    # UTC
END = "2024-05-12 00:00"                      # UTC, not included
WINDOW_MIN = 5.0                              # ROTI window (minutes): 2.5, 5, 10 ...
SLIDING = False                               # True: one ROTI every 30 s (sliding window) instead of blocks
EL_MIN = 20.0                                 # elevation mask (deg)
THRESHOLD = 0.5                               # ROTI threshold (TECU/min)
TIME_AXIS = "utc"                             # "utc" or "lt" (solar local time at the pierce point)
# ===============================================================================================================

FINAL = Path(RESULTS_ROOT) / PERIOD_FOLDER / "outputs" / "FINAL"
GPS0 = datetime(1980, 1, 6)
LEAP = 18                                     # GPST - UTC (s), 2017 to at least 2026
STEP_MIN, STEP_RATIO = 2.0, 4.0
COLS = ["t_gps", "sv", "arc", "el", "lat_ipp_mslm", "lon_ipp_mslm", "stec_M4_mslm"]


def read_days(t0, t1, window_s):
    """Rows of every day touched by [t0 - window, t1 + window) (UTC), above the elevation mask."""
    out = []
    d = (t0 - timedelta(seconds=window_s)).date()
    while d <= (t1 + timedelta(seconds=window_s)).date():
        f = FINAL / f"{SITE}_{d.year}{d.timetuple().tm_yday:03d}_vtec.csv.gz"
        if f.exists():
            print(f"  read  {f}")
            V = pd.read_csv(f, usecols=lambda c: c in COLS)
            V = V[V.el >= EL_MIN].dropna(subset=["stec_M4_mslm"])
            out.append(V.assign(day=d.toordinal()))          # arc numbers start again every day
        else:
            print(f"  none  {f}")
        d += timedelta(days=1)
    if not out:
        raise SystemExit(f"no product file found in {FINAL} - check RESULTS_ROOT, PERIOD_FOLDER and SITE")
    return pd.concat(out, ignore_index=True)


def rot_series(V):
    V = V.sort_values(["day", "sv", "arc", "t_gps"])
    key = [V.day, V.sv, V.arc]
    g = V.groupby(key)
    dt = g.t_gps.diff()
    V = V.assign(rot=np.where((dt > 0) & (dt <= 31), g.stec_M4_mslm.diff() / (dt / 60.0), np.nan))
    a = V.rot.abs()
    g2 = V.groupby(key).rot
    prev, nxt = g2.shift(1).abs().fillna(0), g2.shift(-1).abs().fillna(0)
    step = (a > STEP_MIN) & (a > STEP_RATIO * np.maximum(prev, nxt))
    n1, n2 = g2.shift(-1), g2.shift(-2).abs().fillna(0)
    b = n1.abs()
    first = ((a > STEP_MIN) & (b > STEP_MIN) & (np.sign(V.rot) == -np.sign(n1)) & (b < 2 * a) & (a < 2 * b)
             & (a > STEP_RATIO * prev) & (b > STEP_RATIO * n2)).fillna(False)
    second = first.groupby(key).shift(1, fill_value=False).astype(bool)
    V["step"] = step | first | second
    V = V.dropna(subset=["rot"]).rename(columns={"lat_ipp_mslm": "lat", "lon_ipp_mslm": "lon"})
    return V[["t_gps", "sv", "arc", "rot", "step", "el", "lat", "lon"]].reset_index(drop=True)


def roti(S, window_s, sliding):
    need = max(3, int(np.ceil(0.6 * window_s / 30.0)))
    S = S.assign(ok=S.rot.where(~S.step))
    if not sliding:
        S = S.assign(t5=(S.t_gps // window_s) * window_s, ok2=S.ok ** 2)
        R = S.groupby(["t5", "sv"]).agg(m=("ok", "mean"), m2=("ok2", "mean"), n=("ok", "count"),
                                        n_steps=("step", "sum"), el=("el", "mean"), lat=("lat", "mean"),
                                        lon=("lon", "mean"))
        R["roti"] = np.sqrt(np.clip(R.m2 - R.m ** 2, 0, None))
        return R[R.n >= need].reset_index().drop(columns=["m", "m2"])
    out = []
    for sv, g in S.sort_values("t_gps").groupby("sv"):
        g = g.set_index(pd.to_datetime(g.t_gps, unit="s"))
        w = f"{int(window_s)}s"
        r = pd.DataFrame({"roti": g.ok.rolling(w).std(ddof=0), "n": g.ok.rolling(w).count(),
                          "n_steps": g.step.astype(float).rolling(w).sum(), "el": g.el.rolling(w).mean(),
                          "lat": g.lat.rolling(w).mean(), "lon": g.lon.rolling(w).mean()})
        r["t5"], r["sv"] = g.t_gps.values - window_s + 30.0, sv
        out.append(r[r.n >= need])
    return pd.concat(out, ignore_index=True)


def add_times(T, tcol):
    utc = pd.to_datetime(GPS0) + pd.to_timedelta(T[tcol] - LEAP, unit="s")
    ut = utc.dt.hour + utc.dt.minute / 60 + utc.dt.second / 3600
    return T.assign(utc=utc, ut=ut, slt=(ut + T.lon / 15.0) % 24)


t0, t1 = pd.Timestamp(START).to_pydatetime(), pd.Timestamp(END).to_pydatetime()
win = WINDOW_MIN * 60.0
print(f"{SITE}  {t0} to {t1} UTC  -  product folder: {FINAL}")
V = read_days(t0, t1, win)
S = add_times(rot_series(V), "t_gps")
R = add_times(roti(S, win, SLIDING), "t5")
S = S[(S.utc >= t0) & (S.utc < t1)].reset_index(drop=True)
R = R[(R.utc >= t0) & (R.utc < t1)].reset_index(drop=True)          # windows labelled by their start
D = R.assign(date=R.utc.dt.date).groupby("date").roti.agg(
    n="count", median="median", p90=lambda v: v.quantile(0.9),
    n_above=lambda v: int((v >= THRESHOLD).sum()), pct_above=lambda v: 100 * (v >= THRESHOLD).mean())
n_ab = int((R.roti >= THRESHOLD).sum())
pct = 100 * n_ab / max(len(R), 1)
print(f"ROT values {len(S):,} ({int(S.step.sum())} steps flagged)  ROTI values {len(R):,}  "
      f"ROTI >= {THRESHOLD:g}: {n_ab} ({pct:.2f} %)  median ROTI {R.roti.median():.3f} TECU/min")
print(D.round(3).to_string())

x = "slt" if TIME_AXIS == "lt" else "utc"
fig, (a1, a2) = plt.subplots(2, 1, figsize=(13, 7), sharex=(TIME_AXIS != "lt"))
svs = sorted(S.sv.unique())
cm = plt.get_cmap("tab20", max(len(svs), 1))
for i, sv in enumerate(svs):
    s_, r_ = S[(S.sv == sv) & ~S.step], R[R.sv == sv]
    a1.plot(s_[x], s_.rot, ".", ms=1.5, color=cm(i), label=sv)
    a2.plot(r_[x], r_.roti, ".", ms=2.5, color=cm(i))
a2.axhline(THRESHOLD, color="r", ls="--", lw=1, label=f"{THRESHOLD:g} TECU/min")
a1.set_ylabel("ROT (TECU/min)")
a2.set_ylabel(f"ROTI {WINDOW_MIN:g} min{' sliding' if SLIDING else ''} (TECU/min)")
a2.set_xlabel("solar local time at the pierce point (h)" if TIME_AXIS == "lt" else "UTC")
a1.legend(fontsize=6, ncol=max(1, len(svs) // 12 + 1), markerscale=5, loc="upper right")
a2.legend(fontsize=8, loc="upper right")
for ax in (a1, a2):
    ax.grid(alpha=0.3)
fig.suptitle(f"{SITE}  {t0:%Y-%m-%d %H:%M} to {t1:%Y-%m-%d %H:%M} UTC  ·  elevation >= {EL_MIN:g} deg  ·  "
             f"ROTI >= {THRESHOLD:g}: {n_ab} of {len(R)} ({pct:.2f} %)", fontsize=11)
fig.text(0.005, 0.995, f"Data: {FINAL}\\{SITE}_<YYYY><DDD>_vtec.csv.gz", fontsize=6.5, color="0.35", va="top",
         family="monospace")
fig.tight_layout(rect=(0, 0, 1, 0.96))
plt.show()                                    # shown only - nothing is written to disk
