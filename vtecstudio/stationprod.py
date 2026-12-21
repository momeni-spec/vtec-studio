"""Layer 2 (part A) - the station's own data, before any VTEC processing: what was recorded, by which receiver,
how completely, which signals, and whether every observed satellite has an orbit. Uses layer 1 (the navigation
tables of the year) and reads the observation files without decoding the values (obsscan.py, ~2 s per day).

Parts (results in <results>/_station/<SITE>/<year>/):
  L2.1  Observation inventory and header   per day: the file used (the complete copy when several exist), epochs,
                                           hours covered, largest gap, events; receiver, firmware, antenna, position,
                                           interval and their changes during the period          -> FO1
  L2.2  Tracking vs visibility             per satellite and day: hours above 10 deg elevation (from the layer-1
                                           orbits) and the share of them the receiver tracked     -> FO2
  L2.3  Signals                            per system and observable: share of satellite-epochs with a value, loss-
                                           of-lock indicators; the signals the VTEC chain uses (RINEX 3 priority);
                                           satellites tracked on L1 only (no second frequency)    -> FO3
  L2.4  Navigation readiness               share of the station's satellite-epochs (above 10 deg) with a usable
                                           broadcast ephemeris (health policy of layer 1)         -> FO4
  L2.5  Receiver characterisation      decodes every value (stationchar.py): SNR and code multipath against elevation,
                                           the slip detector's MW noise against C/N0 (the station's noise model, used
                                           by the daily processing), daily SNR and 5-min phase / code TEC noise per
                                           satellite                                        -> FO5, FO6, FO7, FO8, FO9
  L2.6  Receiver DCB                   same pass as L2.5 when a GIM of the day is in the data folder: the
                                           station's P1-P2 from the GIM AUX block vs our estimate (phase-levelled code
                                           GF - GIM slant TEC - satellite DCB of the same GIM)        -> FO10, FO11
  L2.9  Report                             station_<SITE>_<year>_report.html, manifest
Days are kept in days/<doy>.json and redone only when the file or this code changed.
"""
from __future__ import annotations

import html
import gc
import json
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from . import globalprod as gp

PARTS = [
    ("L2.1", "Observation inventory and header", "file per day, epochs, hours covered, gaps; receiver, antenna, changes"),
    ("L2.2", "Tracking vs visibility", "per satellite and day: hours above 10 deg and the share tracked"),
    ("L2.3", "Signals", "observables recorded per system, loss of lock, signals used, L1-only satellites"),
    ("L2.4", "Navigation readiness", "share of observed satellite-epochs with a usable broadcast ephemeris"),
    ("L2.5", "Receiver characterisation", "SNR and multipath vs elevation, MW noise model, SNR / 5-min noise per "
                                          "satellite and day"),
    ("L2.6", "Receiver DCB", "receiver P1-P2 per day: ours (levelled code - GIM - satellite DCB) vs the GIM AUX "
                             "value; per-satellite offsets (GLONASS inter-frequency biases)"),
    ("L2.8", "Reference day", "P2_01-P2_04 figures for the chosen or the geomagnetically quietest complete day"),
    ("L2.9", "Report", "HTML report and manifest of the station"),
]
FIGS = {"FO1": "Hours covered per day, largest gap, receiver / antenna changes",
        "FO2": "Satellite x day: share of the visible time (el >= 10 deg) the receiver tracked",
        "FO3": "Observables recorded per system and day (share of satellite-epochs); L1-only satellites",
        "FO4": "Navigation readiness per day and system",
        "FO5": "SNR (S1, S2) against elevation per system",
        "FO6": "Code multipath MP1 / MP2 RMS against elevation per system",
        "FO7": "Slip-detector noise model: MW noise against C/N0, station vs the built-in reference model",
        "FO8": "Daily mean SNR per satellite (S1, S2 above 30 deg)",
        "FO9": "Daily 5-min noise of the phase TEC and the code TEC per satellite",
        "FO10": "Receiver DCB per day and system: ours vs the GIM AUX value, difference",
        "FO11": "Per-satellite offsets of the receiver DCB estimate (GLONASS channel inter-frequency biases)",
        "FO12": "Per-satellite bias pattern: L2.6 (GIM) vs the layer-3 M3 / M4 satellite biases (no GIM)",
        "F15": "Reference day: raw pseudorange P2 per satellite", "F16": "Reference day: code TEC, uncalibrated",
        "F17": "Reference day: phase TEC, arbitrary arc offsets", "F08": "Reference day: code and phase TEC of one pass",
        "F21": "Reference day: C1 / P2 codes in a 2-h window", "F24a": "Reference day: L1 / L2 phases in a 2-h window",
        "F24b": "Reference day: S1 / S2 in a 2-h window", "F21c": "Reference day: receiver-clock jump test",
        "F09": "Reference day: IPP tracks in magnetic latitude vs MLT and LT", "F11": "Reference day: S1 / S2 along "
        "one pass per group", "F26a": "Reference day: sky plot", "F26b": "Reference day: IPP tracks, 350 km vs MSLM",
        "F26c": "Reference day: shell separation and IPP distance vs elevation",
        "F12": "Reference day: slips in phase TEC and levelled arcs", "F13": "Reference day: 5-min noise along a pass",
        "F18": "Reference day: slant TEC before / after the biases", "F10": "Reference day: VTEC before / after the "
        "calibration and against the GIM", "F10b": "Reference day: VTEC vs IPP local time",
        "F27": "Reference day: 1st / 2nd-order ionospheric terms along a pass",
        "F27g": "Reference day: 2nd-order term over the day"}
CODE = 4                                   # raise when a day's results change for the same file (4: v0.21.18, 0.000 = missing)
EL_MASK = 10.0
SYS = ("G", "R")


def root(results, site: str, year: int) -> Path:
    return Path(results) / "_station" / site.upper() / str(year)


@dataclass
class SOptions:
    site: str
    year: int
    data_root: str
    results: str
    days: list = field(default_factory=list)        # days of year; empty = every day found
    obs_folder: str = ""                             # optional: only this folder (else the whole data folder)
    formats: list = field(default_factory=lambda: ["jpg"])
    dpi: int = 300
    force: bool = False
    characterise: bool = True                       # L2.5 (decodes every value; ~3-15 s per day)
    keep_decoded: bool = True                       # L2.7: keep the decoded days for the daily processing
    reference: bool = True                          # L2.8: reference-day figures
    ref_doy: int = 0                                # L2.8 reference day; 0 = quietest complete day (L2.5)
    gps_l1_code: str = "C1C"                         # L2.6 GPS receiver DCB: "C1C" (C/A, as the product) or "C1W"
                                                     # (P code = the P1-P2 convention of CODE); both are computed


# ------------------------------------------------------------------------------------------------ files
def _usize(p: Path) -> int:
    """Uncompressed size: gzip ISIZE trailer (mod 4 GB), else the file size."""
    try:
        with open(p, "rb") as f:
            if f.read(2) == b"\x1f\x8b":
                f.seek(-4, 2)
                return int.from_bytes(f.read(4), "little")
        return p.stat().st_size
    except OSError:
        return 0


def obs_files(o: SOptions) -> dict:
    """{doy: {'path': chosen, 'copies': [(name, uncompressed bytes)], 'note': ...}} for the station and year.
    Several copies of a day (.crx and .crx.gz, RINEX 2 and 3): the one with the most content is used."""
    from . import datascan
    base = o.obs_folder or o.data_root
    S = datascan.scan(base, o.site.upper())
    out = {}
    for h in S.groups.get("obs", type("x", (), {"hits": []})).hits:
        if h.day is None or h.day.year != o.year:
            continue
        d = h.day.timetuple().tm_yday
        if o.days and d not in o.days:
            continue
        out.setdefault(d, []).append(h.path)
    res = {}
    for d, ps in sorted(out.items()):
        sz = [(p, _usize(p)) for p in ps]
        is_rnx3 = lambda p: "_MO." in p.name.upper() or p.name.lower().endswith((".rnx", ".rnx.gz", ".crx", ".crx.gz"))
        sz.sort(key=lambda x: (-x[1], not is_rnx3(x[0]), x[0].name))
        big = sz[0][1]
        note = ""
        if len(sz) > 1 and any(abs(s - big) > 0.01 * big for _, s in sz[1:] if s):
            note = "copies differ in size: " + ", ".join(f"{p.name} {s / 1e6:.1f} MB" for p, s in sz)
        res[d] = {"path": sz[0][0], "copies": [(p.name, s) for p, s in sz], "note": note}
    return res


# ------------------------------------------------------------------------------------------------ geometry
def ecef_to_llh(x, y, z):
    a, f = 6378137.0, 1 / 298.257223563
    e2 = f * (2 - f)
    lon = np.arctan2(y, x)
    p = np.hypot(x, y)
    lat = np.arctan2(z, p * (1 - e2))
    for _ in range(6):
        N = a / np.sqrt(1 - e2 * np.sin(lat) ** 2)
        h = p / np.cos(lat) - N
        lat = np.arctan2(z, p * (1 - e2 * N / (N + h)))
    return lat, lon, h


def elevation(sat: np.ndarray, rx: np.ndarray) -> np.ndarray:
    lat, lon, _ = ecef_to_llh(*rx)
    d = sat - rx[None, :]
    up = np.array([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])
    r = np.linalg.norm(d, axis=1)
    return np.degrees(np.arcsin(np.clip(d @ up / r, -1, 1)))


class Orbits:
    """Satellite positions at given GPS times from the layer-1 navigation tables (nearest record within its validity:
    GPS toe +-2 h, GLONASS tb +-15 min) and the usable flag of that record (health policy)."""

    def __init__(self, nav_dir: Path, year: int):
        from . import legacy
        (self.bo,) = legacy.load("brdc_orbit")
        g = pd.read_csv(nav_dir / f"nav_clean_gps_{year}.csv.gz")
        r = pd.read_csv(nav_dir / f"nav_clean_glo_{year}.csv.gz")
        for T in (g, r):
            T["policy_ok"] = T["policy_ok"].astype(str).str.lower().isin(["true", "1", "1.0"])
        self.T = {"G": g.sort_values(["sv", "t"]).reset_index(drop=True),
                  "R": r.sort_values(["sv", "t"]).reset_index(drop=True)}
        self.idx = {s: {sv: (grp.index.to_numpy(), grp.t.to_numpy(float)) for sv, grp in T.groupby("sv")}
                    for s, T in self.T.items()}

    def at(self, sv: str, t: np.ndarray):
        """-> (positions (n,3) m, NaN where no record; usable bool (n,))"""
        s = sv[0]
        n = len(t)
        pos = np.full((n, 3), np.nan)
        use = np.zeros(n, bool)
        if sv not in self.idx.get(s, {}):
            return pos, use
        ix, tr = self.idx[s][sv]
        k = np.clip(np.searchsorted(tr, t), 1, len(tr) - 1) if len(tr) > 1 else np.zeros(n, int)
        if len(tr) > 1:
            k = np.where(np.abs(tr[k - 1] - t) <= np.abs(tr[k] - t), k - 1, k)
        dt = np.abs(tr[k] - t)
        ok = dt <= gp.HALF[s] + 1
        if not ok.any():
            return pos, use
        rows = self.T[s].loc[ix[k[ok]]]
        if s == "G":
            pos[ok] = self.bo.gps_pos(rows.to_dict("list"), t[ok])
        else:
            pos[ok] = self.bo.glo_pos(self.bo.glo_state_from_df(rows), rows.t.to_numpy(float), t[ok])
        use[ok] = rows.policy_ok.to_numpy()
        return pos, use


def fill_gaps(I: pd.DataFrame) -> pd.DataFrame:
    """v0.22.3: days read before v0.22.3 (cached) have no gap list: their gaps at the start / end of the day come from
    the first / last epoch, the largest gap inside from max_gap_s (times inside: 'rescan' gives them)."""
    if not len(I):
        return I
    I = I.copy()
    for c in ("n_gaps", "gaps_ut", "gap_hours"):
        if c not in I:
            I[c] = np.nan
    from . import gaps as _gaps
    for k, r in I[I.gaps_ut.isna()].iterrows():
        iv = float(r.get("interval_s", 30.0) or 30.0)
        lim = (_gaps.MIN_GAP_EPOCHS + 1) * iv / 3600.0
        gl, txt = [], []
        try:
            d0 = pd.Timestamp(r["date"])
            f = (pd.Timestamp(r["first"]) - d0).total_seconds() / 3600 if r.get("first") else 24.0
            l_ = (pd.Timestamp(r["last"]) - d0).total_seconds() / 3600 if r.get("last") else 0.0
        except (ValueError, TypeError, KeyError):
            continue
        if f > lim:
            gl.append((0.0, f))
        if 24.0 - l_ > lim and l_ > 0:
            gl.append((l_ + iv / 3600, 24.0))
        txt = [_gaps.fmt_gaps(gl, 12)] if gl else []
        mg = float(r.get("max_gap_s", np.nan))
        inside = mg / 3600 if np.isfinite(mg) and mg > (_gaps.MIN_GAP_EPOCHS + 1) * iv else 0.0
        if inside:
            txt.append(f"largest gap inside the day {inside * 60:.0f} min (its time: rescan in 3 · Station check)")
        I.at[k, "n_gaps"] = len(gl) + (1 if inside else 0)
        I.at[k, "gaps_ut"] = "; ".join(txt)
        I.at[k, "gap_hours"] = round(sum(b - a for a, b in gl) + inside, 3)
    return I


# ------------------------------------------------------------------------------------------------ one day
def do_day(d: int, info: dict, o: SOptions, orb: Orbits | None) -> dict:
    from . import obsscan, rinex3
    day0 = datetime(o.year, 1, 1) + timedelta(days=d - 1)
    t0 = time.time()
    r = obsscan.scan(info["path"], day0)
    h = r["header"]
    iv = h["interval"] if np.isfinite(h["interval"]) else (np.median(np.diff(r["epochs"].astype(np.int64)))
                                                         if len(r["epochs"]) > 1 else 30.0)
    ep = r["epochs"]
    in_day = ep[(ep >= np.datetime64(day0)) & (ep < np.datetime64(day0 + timedelta(days=1)))]
    row = {"doy": d, "date": day0.date().isoformat(), "file": Path(info["path"]).name,
           "copies": len(info["copies"]), "copies_note": info["note"], "rinex": h["rinex_version"],
           "crinex": h["crinex_version"], "marker": h["marker"], "receiver": h["rec_type"], "firmware": h["rec_version"],
           "rec_number": h["rec_number"], "antenna": h["ant_type"], "ant_number": h["ant_number"],
           "x": h["approx_xyz"][0], "y": h["approx_xyz"][1], "z": h["approx_xyz"][2], "dH": h["ant_delta_hen"][0],
           "interval_s": float(iv), "epochs": int(len(in_day)), "expected": int(round(86400 / iv)),
           "hours_covered": round(len(in_day) * iv / 3600, 2), "first": str(in_day.min()) if len(in_day) else "",
           "last": str(in_day.max()) if len(in_day) else "", "max_gap_s": r["max_gap_s"], "events": r["n_events"],
           "obs_types": " | ".join(f"{s}: {' '.join(v)}" for s, v in sorted(h["obs3"].items())) if h["major"] >= 3
           else " ".join(h["obs2"])}
    row["complete_pct"] = round(100 * row["epochs"] / row["expected"], 1) if row["expected"] else np.nan
    from . import gaps as _gaps                         # v0.22.3: every gap of the day with its UT
    _gl = _gaps.epoch_gaps(in_day, day0, iv)
    row["n_gaps"] = len(_gl)
    row["gaps_ut"] = _gaps.fmt_gaps(_gl, 12)
    row["gap_hours"] = round(sum(b - a for a, b in _gl), 3)
    # signals
    sig = []
    tot = {s: sum(v for sv, v in r["se"].items() if sv[0] == s) for s in SYS}
    for (s, ob), n in sorted(r["presence"].items()):
        if s in SYS:
            sig.append({"doy": d, "sys": s, "obs": ob, "sat_epochs": n,
                        "pct": round(100 * n / tot[s], 2) if tot[s] else np.nan, "lli": r["lli"].get((s, ob), 0)})
    # signals the VTEC chain uses: RINEX 3 priority lists / RINEX 2 fixed names
    used = {}
    if h["major"] >= 3:
        for s in SYS:
            types = h["obs3"].get(s, [])
            for nm, cands in rinex3.PRIORITY.get(s, {}).items():
                hit = next((c for c in cands if r["presence"].get((s, c), 0) > 0), None) or \
                    next((c for c in cands if c in types), "")
                used[f"{s}_{nm}"] = hit
    else:
        for s in SYS:
            for nm, c in (("L1", "L1"), ("L2", "L2"), ("C1", "C1"), ("P1", "P1"), ("P2", "P2")):
                used[f"{s}_{nm}"] = c if c in h["obs2"] else ""
    # L1-only satellites: L1 phase present, second-frequency phase on less than half of those epochs
    l1only = []
    for sv in sorted(r["se"]):
        s = sv[0]
        if s not in SYS:
            continue
        p1, p2 = used.get(f"{s}_L1", "L1"), used.get(f"{s}_L2", "L2")
        n1, n2 = r["sat_obs"].get((sv, p1), 0), r["sat_obs"].get((sv, p2), 0)
        if n1 > 20 and n2 < 0.5 * n1:
            l1only.append(sv)
    row["signals_used"] = " ".join(f"{k}={v}" for k, v in used.items())
    row["l1_only"] = " ".join(l1only)
    # tracking vs visibility, navigation readiness
    trk, nav = [], []
    if orb is not None and np.all(np.isfinite(h["approx_xyz"])):
        rx = np.array(h["approx_xyz"], float)
        tb = gp.gps_seconds(day0.date()) + 150.0 + 300.0 * np.arange(obsscan.NB)
        svs = sorted(set(list(orb.idx["G"]) + list(orb.idx["R"])))
        acc = {s: [0, 0, 0] for s in SYS}           # tracked bins above mask, of them with usable ephemeris, any eph
        # bins in which the receiver recorded anything: visibility outside them (file shorter than the day)
        # is not a tracking loss and must not count against the share tracked
        rec = np.zeros(obsscan.NB, bool)
        for b in r["bins"].values():
            rec |= b
        for sv in svs:
            pos, use = orb.at(sv, tb)
            el = np.full(len(tb), np.nan)
            okp = np.isfinite(pos[:, 0])
            if okp.any():
                el[okp] = elevation(pos[okp], rx)
            vis_day = el >= EL_MASK
            vis = vis_day & rec
            tr = r["bins"].get(sv, np.zeros(obsscan.NB, bool))
            if not vis_day.any() and not tr.any():
                continue
            trk.append({"doy": d, "sv": sv, "hours_visible_day": vis_day.sum() / 12,
                        "hours_visible": vis.sum() / 12, "hours_tracked": tr.sum() / 12,
                        "hours_tracked_visible": (tr & vis).sum() / 12,
                        "share_tracked": round((tr & vis).sum() / vis.sum(), 3) if vis.any() else np.nan,
                        "hours_tracked_unusable_eph": (tr & vis & ~use).sum() / 12,
                        "hours_tracked_no_ephemeris": (tr & ~okp).sum() / 12})
            s = sv[0]
            if s in acc:
                above = tr & vis
                acc[s][0] += int(above.sum())
                acc[s][1] += int((above & use).sum())
                acc[s][2] += int((tr & ~okp).sum())
        for s in SYS:
            nav.append({"doy": d, "sys": s, "bins_tracked_above_mask": acc[s][0], "with_usable_ephemeris": acc[s][1],
                        "pct_ready": round(100 * acc[s][1] / acc[s][0], 2) if acc[s][0] else np.nan,
                        "bins_tracked_without_orbit": acc[s][2]})
    row["scan_s"] = round(time.time() - t0, 1)
    return {"code": CODE, "file_sig": gp._files_sig([info["path"]]), "nav_sig": orb.sig if orb else "",
            "inv": row, "sig": sig, "trk": trk, "nav": nav}


# ------------------------------------------------------------------------------------------------ run
class _Beat:
    """A log line every few minutes during a long loop ('still running'), with the day reached and the time left."""
    EVERY_S = 120

    def __init__(self, log, n: int, what: str):
        self.log, self.n, self.what, self.t0, self.last = log, n, what, time.time(), time.time()

    def __call__(self, k: int, doy: int) -> None:
        now = time.time()
        if k and now - self.last >= self.EVERY_S:
            self.last = now
            el = now - self.t0
            left = el / k * (self.n - k)
            self.log(f"   {self.what}: {k} of {self.n} days done (DOY {doy:03d}), {el / 60:.0f} min so far, about "
                     f"{left / 60:.0f} min left - still running")


def run(o: SOptions, say=None, progress=None, cancel=None) -> dict:
    """Layer 2. Every log line is also written at once to <_station/SITE/year>/station_log.txt, and a fatal error
    is written there with its full traceback (so a stopped run always leaves a log)."""
    import traceback
    out = root(o.results, o.site, o.year)
    out.mkdir(parents=True, exist_ok=True)
    lf = out / "station_log.txt"
    try:
        fh = open(lf, "w", encoding="utf-8")
    except OSError:
        fh = None

    def say2(s):
        if fh is not None:
            try:
                fh.write(f"{datetime.now():%H:%M:%S}  {s}\n")
                fh.flush()
            except OSError:
                pass
        if say:
            say(s)
    try:
        mf = _run(o, say2, progress, cancel)
        _summary(out, o, fh, say)
        return mf
    except gp.Cancelled:
        say2("stopped by the user")
        raise
    except Exception as e:                                      # noqa: BLE001
        say2(f"STOPPED: {type(e).__name__}: {e}")
        if fh is not None:
            fh.write(traceback.format_exc())
        if say:
            say(f"full error in {lf}")
        _summary(out, o, fh, say)
        raise
    finally:
        if fh is not None:
            fh.close()


def _summary(out: Path, o, fh, say=None) -> None:
    """Problems / errors / skipped + confidence score: at the end of station_log.txt, on top of the report,
    summary.json (shown by the program)."""
    try:
        from . import runcheck
        if fh is not None:
            fh.flush()
        lines = (out / "station_log.txt").read_text(encoding="utf-8").splitlines()
        chk = runcheck.station(lines)
        (out / "summary.json").write_text(json.dumps(chk, indent=1, default=str), encoding="utf-8")
        box = runcheck.box_text(chk, f"{o.site.upper()} {o.year}")
        if fh is not None:
            fh.write(box + "\n")
        if say:
            for ln in box.splitlines():
                say(ln)
        rep = out / f"station_{o.site.upper()}_{o.year}_report.html"
        if rep.exists():
            h = rep.read_text(encoding="utf-8")
            h = re.sub(r"<!--vtec-summary-->.*?<!--/vtec-summary-->", "", h, flags=re.S)
            tag = "<!--vtec-summary-->" + runcheck.box_html(chk, f"{o.site.upper()} {o.year}") + "<!--/vtec-summary-->"
            i = h.find("</h1>")
            h = (h[:i + 5] + tag + h[i + 5:]) if i >= 0 else h.replace("<body>", "<body>" + tag, 1)
            rep.write_text(h, encoding="utf-8")
    except Exception as e:                                      # noqa: BLE001 - never spoil the run
        if say:
            say(f"summary not made: {type(e).__name__}: {e}")


def _run(o: SOptions, say=None, progress=None, cancel=None) -> dict:
    import os
    from . import provenance
    os.environ["VTEC_RESULTS_ROOT"] = str(o.results)
    provenance.reset()
    from . import __version__
    out = root(o.results, o.site, o.year)
    tab, fig, days_dir = out / "tables", out / "FIGURES", out / "days"
    for p in (tab, fig, days_dir):
        p.mkdir(parents=True, exist_ok=True)
    lines = []

    def log(s):
        lines.append(f"{datetime.now():%H:%M:%S}  {s}")
        if say:
            say(s)

    def prog(f, s=""):
        if cancel is not None and cancel.is_set():
            raise gp.Cancelled()
        if progress:
            progress(max(0.0, min(1.0, f)), s)
    t0 = time.time()
    log(f"3 · Station check - {o.site.upper()} {o.year}: data folder {o.obs_folder or o.data_root}; results {out}")
    from . import envinfo
    log(envinfo.line())
    nav_dir = gp.nav_dir(o.results, o.year)
    orb = None
    if (nav_dir / f"nav_clean_gps_{o.year}.csv.gz").exists():
        prog(0.0, "loading the layer-1 navigation tables")
        orb = Orbits(nav_dir, o.year)
        orb.sig = gp._sig(gp._files_sig([nav_dir / f"nav_clean_gps_{o.year}.csv.gz",
                                         nav_dir / f"nav_clean_glo_{o.year}.csv.gz"]))
    else:
        log(f"no layer-1 navigation tables for {o.year} in {nav_dir}: run 2 · Global data first - L2.2 and L2.4 are skipped")
    files = obs_files(o)
    if not files:
        raise FileNotFoundError(f"no observation files of {o.site.upper()} {o.year} in {o.obs_folder or o.data_root}")
    log(f"L2.1 files: {len(files)} days with observation files" + (f" (of {len(o.days)} asked)" if o.days else ""))
    res, n_new = [], 0
    beat = _Beat(log, len(files), "L2.1 reading the observation files")
    for k, (d, info) in enumerate(files.items()):
        prog(0.05 + (0.4 if o.characterise else 0.85) * k / len(files), f"DOY {d:03d}")
        beat(k, d)
        fj = days_dir / f"{d:03d}.json"
        cur = None
        if fj.exists() and not o.force:
            try:
                cur = json.loads(fj.read_text(encoding="utf-8"))
            except ValueError:
                cur = None
            fsig = json.loads(json.dumps(gp._files_sig([info["path"]])))
            if cur and (cur.get("code") != CODE or cur.get("file_sig") != fsig or
                        cur.get("nav_sig") != (orb.sig if orb else "")):
                cur = None
        if cur is None:
            try:
                cur = do_day(d, info, o, orb)
            except Exception as e:                                # noqa: BLE001
                log(f"   DOY {d:03d}: {Path(info['path']).name} could not be read: {type(e).__name__}: {e}")
                continue
            fj.write_text(json.dumps(cur, default=lambda x: x.item() if hasattr(x, "item") else str(x)),
                          encoding="utf-8")
            n_new += 1
        res.append(cur)
    I = pd.DataFrame([r["inv"] for r in res])
    I = fill_gaps(I)
    G = pd.DataFrame([x for r in res for x in r["sig"]])
    T = pd.DataFrame([x for r in res for x in r["trk"]])
    N = pd.DataFrame([x for r in res for x in r["nav"]])
    y = o.year
    I.to_csv(tab / f"L2_1_days_{y}.csv", index=False)
    Gp = I[I.gap_hours > 0][["doy", "date", "hours_covered", "complete_pct", "n_gaps", "gap_hours", "gaps_ut"]] \
        if "gap_hours" in I else pd.DataFrame()
    Gp.to_csv(tab / f"L2_1_gaps_{y}.csv", index=False)        # v0.22.3: one row per day with a gap
    hdr_cols = ["receiver", "firmware", "rec_number", "antenna", "ant_number", "interval_s", "marker"]
    ch = []
    prev = None
    for r in I.itertuples():
        cur = tuple(getattr(r, c) for c in hdr_cols)
        pos = np.array([r.x, r.y, r.z], float)
        if prev is None or cur != prev[0] or np.linalg.norm(pos - prev[1]) > 0.5:
            ch.append({"from_doy": r.doy, **{c: getattr(r, c) for c in hdr_cols}, "x": r.x, "y": r.y, "z": r.z,
                       "obs_types": r.obs_types})
        prev = (cur, pos)
    C = pd.DataFrame(ch)
    C.to_csv(tab / f"L2_1_header_changes_{y}.csv", index=False)
    if len(G):
        G.to_csv(tab / f"L2_3_signals_daily_{y}.csv", index=False)
    if len(T):
        T.round(3).to_csv(tab / f"L2_2_tracking_{y}.csv", index=False)
    if len(N):
        N.to_csv(tab / f"L2_4_nav_readiness_{y}.csv", index=False)
    mf = {"site": o.site.upper(), "year": y, "made_by": f"v{__version__}", "time": f"{datetime.now():%Y-%m-%d %H:%M}",
          "days": int(len(I)), "days_scanned_now": n_new}
    from . import confchange                           # v0.22.14: the settings, to compare with the next run
    mf["settings"] = json.loads(json.dumps(confchange.station_settings(o), default=str))
    inc = I[I.complete_pct < 98] if len(I) else I
    mf["L2.1"] = {"days": int(len(I)), "incomplete_days": {int(r.doy): float(r.hours_covered) for r in inc.itertuples()},
                  "header_versions": int(len(C)), "receivers": sorted(I.receiver.unique().tolist()) if len(I) else [],
                  "copies_differ": [int(r.doy) for r in I.itertuples() if r.copies_note]}
    if len(Gp):
        log(f"L2.1 gaps inside the day (more than {2} epochs missing in a row): {len(Gp)} days, "
            f"{Gp.gap_hours.sum():.1f} h in total -> L2_1_gaps_{y}.csv")
        for r in Gp.sort_values("gap_hours", ascending=False).head(30).itertuples():
            log(f"   DOY {int(r.doy):03d}: {r.hours_covered:.1f} h of data ({r.complete_pct:.1f} %); no data {r.gaps_ut}")
        if len(Gp) > 30:
            log(f"   ... and {len(Gp) - 30} more days (L2_1_gaps_{y}.csv)")
    else:
        log("L2.1 gaps inside the day: none (no day misses more than 2 epochs in a row)")
    log(f"L2.1 inventory: {len(I)} days; receiver {', '.join(mf['L2.1']['receivers'])}; header versions {len(C)}"
        + (f"; incomplete days (hours): " + ", ".join(f"{d:03d} ({h:.1f} h)" for d, h in
                                                     mf['L2.1']['incomplete_days'].items()) if len(inc) else
           "; every day complete") + (f"; copies of different size on DOY {mf['L2.1']['copies_differ']}"
                                       if mf["L2.1"]["copies_differ"] else ""))
    if len(T):
        tg = T.assign(sys=T.sv.str[0]).groupby("sys")[["hours_tracked_visible", "hours_visible"]].sum()
        sh = tg.hours_tracked_visible / tg.hours_visible
        low = T[(T.hours_visible > 2) & (T.share_tracked < 0.8)]
        mf["L2.2"] = {"share_tracked": {s: round(float(v), 3) for s, v in sh.items()},
                      "satellite_days_below_80pct": int(len(low))}
        log("L2.2 tracking: share of the visible time (el >= 10 deg) tracked: " + ", ".join(
            f"{'GPS' if s == 'G' else 'GLONASS' if s == 'R' else s} {100 * v:.1f} %" for s, v in sh.items()) +
            f"; satellite-days below 80 %: {len(low)}")
    if len(G):
        l1o = {r.doy: r.l1_only for r in I.itertuples() if r.l1_only}
        mf["L2.3"] = {"signals_used": I.signals_used.iloc[-1] if len(I) else "", "l1_only_days": len(l1o),
                      "l1_only_satellites": sorted({s for v in l1o.values() for s in v.split()})}
        log(f"L2.3 signals: used {mf['L2.3']['signals_used']}; satellites with L1 only: "
            + (", ".join(mf['L2.3']['l1_only_satellites']) + f" on {len(l1o)} days" if l1o else "none"))
    if len(N):
        ng = N.groupby("sys")[["with_usable_ephemeris", "bins_tracked_above_mask"]].sum()
        rd = 100 * ng.with_usable_ephemeris / ng.bins_tracked_above_mask.clip(lower=1)
        mf["L2.4"] = {"pct_ready": {s: round(float(v), 2) for s, v in rd.items()},
                      "bins_without_orbit": int(N.bins_tracked_without_orbit.sum())}
        bad = {}
        if len(T) and "hours_tracked_unusable_eph" in T:
            for sv, g in T[T.hours_tracked_unusable_eph > 0].groupby("sv"):
                dd = sorted(int(x) for x in g.doy)
                bad[sv] = {"days": len(dd), "doy": _ranges(dd), "hours": round(float(g.hours_tracked_unusable_eph.sum()), 1)}
        mf["L2.4"]["satellites_unusable"] = bad
        log("L2.4 navigation readiness: " + ", ".join(f"{s} {v:.2f} %" for s, v in rd.items()) +
            " of the tracked 5-min satellite bins above 10 deg have a usable ephemeris" +
            ("; tracked without a usable (healthy) ephemeris: " +
             ", ".join(f"{k} DOY {v['doy']} ({v['hours']} h)" for k, v in bad.items()) if bad else ""))
    A = None
    if o.characterise and orb is not None and len(I):
        A = _characterise(o, out, files, I, orb, log, prog, mf)
    if o.reference and orb is not None and len(I):
        prog(0.93, "reference day")
        try:
            _reference(o, out, files, I, orb, A, log, mf)
        except Exception as e:                                  # noqa: BLE001
            mf["L2.8"] = {"status": f"failed: {type(e).__name__}: {e}"}
            log(f"L2.8 reference day: failed - {type(e).__name__}: {e}" + error_hint(f"{type(e).__name__}: {e}"))
    prog(0.95, "figures")
    import traceback as _tb
    try:
        _figs(out, o, I, G, T, N)
    except Exception as e:                                      # noqa: BLE001
        mf["figures_error"] = f"{type(e).__name__}: {e}"
        log(f"L2 figures (days, tracking, noise): failed - {type(e).__name__}: {e}")
        log(_tb.format_exc().rstrip().replace("\n", "\n          "))
    if A is not None:
        from . import stationchar
        try:
            stationchar.figures(out, o, A, I, lambda f, fid, name: _save(f, out, o, fid, name))
        except Exception as e:                                  # noqa: BLE001
            mf["figures_error_char"] = f"{type(e).__name__}: {e}"
            log(f"L2.5-2.7 figures: failed - {type(e).__name__}: {e}")
            log(_tb.format_exc().rstrip().replace("\n", "\n          "))
    from . import net
    lost = net.take()
    if lost:
        mf["internet_failed"] = lost
        log(net.message(lost))
    mf["seconds"] = round(time.time() - t0, 1)
    log(f"Station check done in {mf['seconds']:.0f} s ({n_new} days scanned now, {len(res) - n_new} from the cache)")
    try:
        rep = _report(out, o, mf, I, C, lines)
    except Exception as e:                                      # noqa: BLE001  a plain report: never no report
        log(f"report: the full report failed - {type(e).__name__}: {e}; a plain report with the log is written")
        log(_tb.format_exc().rstrip().replace("\n", "\n          "))
        rep = out / f"station_{o.site.upper()}_{o.year}_report.html"
        rep.write_text("<!DOCTYPE html><html><head><meta charset='utf-8'><title>Station check</title></head><body>"
                       f"<h1>3 · Station check {html.escape(o.site.upper())} {o.year} (plain report)</h1>"
                       f"<p>The full report failed: {html.escape(f'{type(e).__name__}: {e}')}</p><pre>"
                       + html.escape("\n".join(lines)) + "</pre></body></html>", encoding="utf-8")
    mf["report"] = str(rep)
    (out / "manifest.json").write_text(json.dumps(mf, indent=1, default=str), encoding="utf-8")
    return mf


SAME_ERROR_STOP = 3


def error_hint(msg: str) -> str:
    """A plain-language hint for errors that come from the computer, not from the data."""
    m = msg.lower()
    if "application control" in m or "winerror 4551" in m or "blocked this file" in m:
        return (" -> Windows blocks a compiled library or program file on this computer (Application Control / Smart "
                "App Control policy). Not a data problem. VTEC Studio >= 0.22.17 switches to its built-in decoder by "
                "itself; Help > Environment shows which file; or ask your IT to allow it (Operating guide, problems "
                "17 and 49).")
    if "dll load failed" in m:
        return " -> a compiled library could not be loaded on this computer (Help > Environment)."
    if isinstance(msg, str) and "memoryerror" in m:
        return " -> close other programs and run again (finished days are kept)."
    return ""


def _characterise(o, out, files, I, orb, log, prog, mf):
    """L2.5: per-day cache char/<doy>.json; tables L2_5_*; manifest entry. Returns the aggregate."""
    from . import legacy, stationchar as sc
    cdir = out / "char"
    cdir.mkdir(exist_ok=True)
    _, dc = legacy.load("batch", "day_chain")
    legacy.enable_rinex3(dc, legacy.decode_cache_dir(o.results, o.site) if o.keep_decoded else None)
    pos = I.set_index("doy")[["x", "y", "z"]]
    (gimcmp,) = legacy.load("gimcmp")
    try:
        GI = gimcmp.index_gims(o.data_root, o.year).set_index("doy").path.to_dict()
    except Exception:                                             # noqa: BLE001
        GI = {}
    p1c1 = sc.p1c1_table(o.results, o.year)
    res, n_new, t1, mem_fail = [], 0, time.time(), []
    same_err: list = []                          # v0.21.14: the same error on consecutive days -> stop (ONSA 2024:
    beat5 = _Beat(log, len(files), "L2.5 decoding the days (receiver characterisation)")  # 366 identical lines)
    for k, (d, info) in enumerate(files.items()):
        if d not in pos.index:
            continue
        prog(0.45 + 0.48 * k / len(files), f"L2.5 DOY {d:03d}")
        beat5(k, d)
        fj = cdir / f"{d:03d}.json"
        gim = GI.get(d)
        sig = json.loads(json.dumps({"code": sc.CODE, "file": gp._files_sig([info["path"]]), "nav": orb.sig,
                                     "gim": gp._files_sig([gim]) if gim else None, "p1c1": bool(p1c1)}))
        cur = None
        if fj.exists() and not o.force:
            try:
                cur = json.loads(fj.read_text(encoding="utf-8"))
            except ValueError:
                cur = None
            if cur and cur.get("sig") != sig:
                cur = None
        if cur is None:
            cur = None
            for attempt in (1, 2):                       # a MemoryError is retried once after freeing memory
                try:
                    cur = sc.char_day(info["path"], d, o.year, orb, pos.loc[d].to_numpy(float),
                                      sc.k_map_for(o.results, o.year, d), dc, site=o.site.upper(), gim_path=gim,
                                      p1c1tab=p1c1)
                    break
                except MemoryError as e:
                    gc.collect()
                    log(f"   L2.5 DOY {d:03d}: out of memory ({e}) - " +
                        ("freed memory, trying again" if attempt == 1 else
                         "skipped; close other programs and run again (finished days are kept)"))
                    mem_fail.append(d)
                except Exception as e:                            # noqa: BLE001
                    msg = f"{type(e).__name__}: {e}"
                    log(f"   L2.5 DOY {d:03d}: {msg}")
                    same_err[:] = (same_err + [(d, msg)]) if same_err and same_err[-1][1] == msg else [(d, msg)]
                    break
            gc.collect()
            if cur is None:
                if len(same_err) >= SAME_ERROR_STOP:
                    days = ", ".join(f"{x:03d}" for x, _ in same_err)
                    mf["L2.5"] = {"status": f"failed: {same_err[-1][1]}"}
                    log(f"L2.5 STOPPED: the same error on DOY {days} - every day would fail the same way: "
                        f"{same_err[-1][1]}" + error_hint(same_err[-1][1]))
                    return None
                continue
            same_err.clear()
            cur["sig"] = sig
            fj.write_text(json.dumps(cur), encoding="utf-8")
            n_new += 1
        res.append(cur)
    if not res:
        mf["L2.5"] = {"status": "failed: no day could be decoded"}
        log("L2.5 receiver characterisation: failed - no day could be decoded (see the lines above)")
        return None
    A = sc.aggregate(res)
    y, tab = o.year, out / "tables"
    if "elev" in A:
        A["elev"].to_csv(tab / f"L2_5_elevation_profile_{y}.csv", index=False)
    A["sat"].to_csv(tab / f"L2_5_satellite_daily_{y}.csv", index=False)
    A["mw"].to_csv(tab / f"L2_5_mw_noise_vs_s1_{y}.csv", index=False)
    M, S = A["mw"], A["sat"]
    ratio = {s: round(float(np.nanmedian(M[M.sys == s].ratio)), 2) for s in SYS if M[M.sys == s].ratio.notna().any()}
    e = A.get("elev")
    hi = {}
    if e is not None and len(e):
        for s in SYS:
            q = e[(e.sys == s) & (e.el >= sc.HI_EL)]
            if len(q):
                w = q.S1_n.clip(lower=1)
                hi[s] = {"S1_mean_hi": round(float((q.S1_mean * w).sum() / w.sum()), 1),
                         "MP1_rms_hi_m": round(float(np.sqrt((q.MP1_rms_m ** 2 * q.MP1_n).sum() / q.MP1_n.sum())), 3),
                         "MP2_rms_hi_m": round(float(np.sqrt((q.MP2_rms_m ** 2 * q.MP2_n).sum() / q.MP2_n.sum())), 3)}
    med = S.groupby(S.sv.str[0])[["noise5_phase_tecu", "noise5_code_tecu"]].median().round(4)
    mf["L2.5"] = {"days": len(res), "mw_noise_station_over_reference": ratio, "above_30deg": hi,
                  "noise5_median_tecu": med.to_dict("index"),
                  "seconds": round(time.time() - t1, 1), "days_decoded_now": n_new}
    names = {"G": "GPS", "R": "GLONASS"}
    log("L2.5 receiver: " + "; ".join(
        f"{names[s]} above 30 deg: S1 {v['S1_mean_hi']} dB-Hz, MP1 {v['MP1_rms_hi_m']} m, MP2 {v['MP2_rms_hi_m']} m"
        for s, v in hi.items()))
    log("L2.5 noise model: MW noise station / built-in reference model (median over the C/N0 bins): " +
        ", ".join(f"{names[s]} {v:.2f}" for s, v in ratio.items()) +
        " -> the daily processing uses max(reference, station) per bin")
    log("L2.5 5-min noise (median over satellite-days): " + ", ".join(
        f"{names.get(s, s)} phase {r['noise5_phase_tecu']:.3f} TECU, code {r['noise5_code_tecu']:.2f} TECU"
        for s, r in med.to_dict("index").items()) + f"; {n_new} days decoded now, {len(res) - n_new} from the cache"
        f" ({mf['L2.5']['seconds']:.0f} s)")
    st_rows = []
    for col in ("S2_hi_mean", "S1_hi_mean"):
        st = sc.snr_steps(S, p1c1, col)
        if len(st):
            st.insert(0, "signal", col[:2])
            st_rows.append(st)
    ST = pd.concat(st_rows, ignore_index=True) if st_rows else pd.DataFrame()
    ST.to_csv(tab / f"L2_5_snr_steps_{y}.csv", index=False)
    mf["L2.5"]["snr_steps"] = int(len(ST))
    if len(ST):
        for (sig, d0), g in ST.groupby(["signal", "first_doy_after"]):
            blk = g.block.replace("", "?").value_counts()
            log(f"L2.5 {sig} step from DOY {d0:03d}: {len(g)} satellites, mean {g.step_db.mean():+.1f} dB "
                f"({', '.join(f'{v} {k}' for k, v in blk.items())}): {' '.join(g.sv)}; "
                f"{'S1' if sig == 'S2' else 'S2'} change at the same day "
                f"{g[('S1' if sig == 'S2' else 'S2') + '_step_db'].mean():+.1f} dB")   # (was the last column: NaN for S2)
    else:
        log("L2.5 SNR steps: none (no satellite with a step >= 1 dB in its daily mean above 30 deg)")
    _dcb_summary(o, out, res, A, GI, p1c1, log, mf)
    return A


def _dcb_summary(o, out, res, A, GI, p1c1, log, mf):
    """L2.6: tables, manifest and log of the receiver DCB."""
    from . import stationchar as sc
    names = {"G": "GPS", "R": "GLONASS"}
    D = sc.aggregate_dcb(res, getattr(o, "gps_l1_code", "C1C"))
    n_gim = sum(1 for r in res if r.get("dcb"))
    if D is None:
        why = ("no GIM (IONEX) file of these days in the data folder" if not n_gim else
               "; ".join(sorted({r["dcb"].get("note", "") for r in res if r.get("dcb")}))[:300])
        mf["L2.6"] = {"status": "not available", "why": why}
        log(f"L2.6 receiver DCB: not available - {why}")
        return
    A["dcb"] = D
    y, tab = o.year, out / "tables"
    D["receiver"].to_csv(tab / f"L2_6_receiver_dcb_{y}.csv", index=False)
    if len(D["sat"]):
        D["sat"].to_csv(tab / f"L2_6_receiver_dcb_per_satellite_{y}.csv", index=False)
    if D["offsets"] is not None:
        D["offsets"].to_csv(tab / f"L2_6_satellite_offsets_{y}.csv", index=False)
    srcs = sorted({x.get("p1c1") for x in D["receiver"].to_dict("records") if x.get("sys") == "G"} - {"", None})
    mf["L2.6"] = {"days_with_gim": n_gim, "days_without_gim": len(res) - n_gim, "gim_centre":
                  sorted({str(f)[:3] for f in D["receiver"].gim_file.dropna()}), "gps_p1c1": srcs, **D["stats"]}
    gst = D["stats"].get("G") or {}
    if gst.get("gps_l1_code_asked") == "C1W":
        if gst.get("gps_l1_code") == "C1W":
            log(f"L2.6 GPS receiver DCB with the code C1W (P code, P1-P2 convention as CODE), as chosen; the C1C (C/A) "
                f"value is kept beside it: mean {gst.get('ours_c1c_mean_ns', float('nan')):+.2f} ns (column "
                f"ours_c1c_ns)" + (f"; {gst['days_c1c_kept']} day(s) without C1W data keep C1C" if
                                   gst.get("days_c1c_kept") else ""))
        else:
            log("L2.6 GPS receiver DCB: C1W was chosen but the files have no C1W (P code on L1) - C1C is used")
    mf["L2.6"]["gps_l1_code"] = gst.get("gps_l1_code", "C1C")
    for s_, st in D["stats"].items():
        msg = f"L2.6 receiver DCB {names[s_]}: ours {st['ours_mean_ns']:+.2f} ns (day-to-day sd " \
              f"{st.get('ours_day_to_day_sd_ns') or 0:.2f} ns, {st['days']} days)"
        if "diff_mean_ns" in st:
            msg += f"; GIM AUX {st['gim_aux_mean_ns']:+.2f} ns; ours - GIM {st['diff_mean_ns']:+.2f} +- " \
                   f"{st.get('diff_sd_ns') or 0:.2f} ns" + (f"; flagged DOY {', '.join(f'{x:03d}' for x in st['days_flagged'])}"
                                                           if st["days_flagged"] else "")
        else:
            msg += f"; {st.get('gim_aux', '')}"
        log(msg)
    if D["offsets"] is not None:
        r = D["offsets"][D["offsets"].sv.str[0] == "R"]
        g = D["offsets"][D["offsets"].sv.str[0] == "G"]
        log(f"L2.6 per-satellite offsets (sd over satellites): GPS {g.offset_ns.std():.2f} ns" +
            (f", GLONASS {r.offset_ns.std():.2f} ns (channel inter-frequency biases)" if len(r) else
             ", GLONASS none") + "; GPS P1-C1: "
            f"{', '.join(srcs) if srcs else 'none'}" + ("" if p1c1 else " - run layer 1 L1.5 for the satellite P1-C1"))
    srcs_sat = {}
    for r in res:
        for k, v in ((r.get("dcb") or {}).get("sat_dcb") or {}).items():
            srcs_sat.setdefault(k, set()).add(v)
    notes = sorted({(r.get("dcb") or {}).get("note", "") for r in res} - {""})
    for s_ in ("G", "R"):
        if s_ not in D["stats"]:                    # a system without an estimate: say at which step its rows went
            steps = [(r["doy"], r["dcb"].get("rows_by_step", {})) for r in res if r.get("dcb")]
            if steps:
                d0, st0 = steps[len(steps) // 2]
                notes.append(f"{names[s_]} rows per step on DOY {d0:03d}: " +
                             ", ".join(f"{k} {v.get(s_, 0)}" for k, v in st0.items()))
    mf["L2.6"]["satellite_dcb_source"] = {k: sorted(v) for k, v in srcs_sat.items()}
    log("L2.6 satellite DCBs from: " + "; ".join(f"{names[k]} {', '.join(sorted(v))}" for k, v in srcs_sat.items()) +
        ("; " + "; ".join(notes) if notes else ""))
    for s_, st in D["stats"].items():
        if "offset_by_block_ns" in st:
            alt = "offset_alt_ns" in next(iter(st["offset_by_block_ns"].values()))
            log(f"L2.6 {names[s_]} per-satellite offset by block (mean, ns" + (", main / other P1-C1 source" if alt else "")
                + "): " + ", ".join(f"{b} {v['offset_ns']:+.2f}" + (f" / {v['offset_alt_ns']:+.2f}" if alt else "")
                                    + f" ({v['n']})" for b, v in st["offset_by_block_ns"].items()))
    c1w = D["stats"].get("G", {}).get("c1w")
    if c1w and (D["stats"].get("G") or {}).get("gps_l1_code") == "C1W":
        log(f"L2.6 GPS the other code, C1C (C/A) instead of C1W: receiver "
            f"{D['stats']['G'].get('ours_c1c_mean_ns', float('nan')):+.2f} ns; spread of the per-satellite offsets "
            f"{c1w['offset_sd_c1w_ns']:.2f} ns (C1W, main) -> {c1w['offset_sd_c1c_ns']:.2f} ns (C1C)")
    elif c1w:
        log(f"L2.6 GPS with C1W instead of C1C: receiver {c1w['ours_c1w_mean_ns']:+.2f} ns; spread of the per-satellite "
            f"offsets {c1w['offset_sd_c1c_ns']:.2f} ns (C1C) -> {c1w['offset_sd_c1w_ns']:.2f} ns (C1W)" +
            (" - the block pattern comes from the C/A code (signal deformation seen by this receiver)"
             if c1w["offset_sd_c1w_ns"] < 0.6 * c1w["offset_sd_c1c_ns"] else
             " - not explained by the C/A code"))
    fit = D["stats"].get("R", {}).get("ifb_fit")
    if fit:
        log(f"L2.6 GLONASS offsets against the channel number k: {fit['slope_ns_per_channel']:+.3f} ns per k "
            f"(span {fit['span_ns']:.1f} ns over the channels used), rms about the line {fit['rms_about_line_ns']:.2f} ns "
            f"(sd before {fit['sd_before_ns']:.2f} ns, {fit['n_sat']} satellites) - receiver inter-frequency code bias")
    if len(res) - n_gim:
        log(f"   L2.6: {len(res) - n_gim} days without a GIM file in the data folder")
    try:
        M = sc.m3_check(o.results, o.site, o.year, D)
    except Exception as ex:                                       # noqa: BLE001 - a check, never stops layer 2
        M = None
        log(f"L2.6 check with the layer-3 bias models: failed ({ex})")
    if M is None:
        log("L2.6 check with the layer-3 bias models: no bias file of 4 · VTEC products for these days yet (run it, then this "
            "page again)")
        return
    A["m3"] = M
    M["table"].to_csv(tab / f"L2_6_m3_check_{y}.csv", index=False)
    mf["L2.6"]["m3_check"] = M["stats"]
    for s_ in ("G", "R"):
        st = M["stats"].get(s_)
        if not st:
            continue
        msg = f"L2.6 vs layer-3 {names[s_]} ({st['n_sat']} satellites, {M['stats']['days']} days): " + "; ".join(
            f"{m} pattern rms diff {st[m]['rms_diff_ns']:.2f} ns, r = {st[m]['corr']}, spread {st[m]['spread_ns']:.2f} ns "
            f"(L2.6 {st['spread_L26_ns']:.2f}), receiver level {st[m]['receiver_minus_l26_ns']:+.2f} ns"
            for m in M["stats"]["models"])
        if s_ == "G" and (D["stats"].get("G") or {}).get("gps_l1_code") == "C1W":
            msg += " [compared in the C1C convention of the product, although L2.6 reports C1W]"
        if "by_block_ns" in st:
            msg += "; by block (L2.6 / " + " / ".join(M["stats"]["models"]) + "): " + ", ".join(
                f"{b} " + " / ".join(f"{v[k]:+.2f}" for k in ["L26"] + M["stats"]["models"]) for b, v in st["by_block_ns"].items())
        if "slope_ns_per_k" in st:
            msg += "; slope per channel k: " + ", ".join(f"{k} {v:+.3f}" for k, v in st["slope_ns_per_k"].items())
        log(msg)


def _reference(o, out, files, I, orb, A, log, mf):
    """L2.8: reference-day figures (P2_01 for now) on the chosen or the quietest complete day."""
    from . import legacy, refday, stationchar as sc
    S = A.get("sat") if A else None
    if o.ref_doy:
        d, why = int(o.ref_doy), "chosen"
    else:
        d, why = refday.choose_day(I, S, year=o.year)
    if d not in files or d not in set(I.doy.astype(int)):
        mf["L2.8"] = {"status": f"DOY {d:03d} has no observation file"}
        log(f"L2.8 reference day: DOY {d:03d} has no observation file")
        return
    _, dc = legacy.load("batch", "day_chain")
    legacy.enable_rinex3(dc, legacy.decode_cache_dir(o.results, o.site) if o.keep_decoded else None)
    rx = I.set_index("doy").loc[d, ["x", "y", "z"]].to_numpy(float)
    df, info, T0 = refday.load_day(files[d]["path"], d, o.year, orb, rx, sc.k_map_for(o.results, o.year, d), dc)
    log(f"L2.8 reference day DOY {d:03d} ({why})")
    sv_ = lambda f, fid, name: _save(f, out, o, fid, name)
    site = o.site.upper()
    r = refday.p2_01(df, info, T0, site, o.year, d, sv_, log)
    figs = ["F15", "F16", "F17", "F08", "F21", "F24a", "F24b", "F21c"]
    # weak GLONASS group (L2.5): daily mean S1 above 30 deg more than 5 dB below the GLONASS median
    weak = []
    if S is not None and len(S) and "S1_hi_mean" in S:
        m = S[S.sv.str[0] == "R"].groupby("sv").S1_hi_mean.median().dropna()
        l1o = set()
        if "noise5_phase_tecu" in S:                       # L1-only satellites (no phase TEC) are not a 'group'
            l1o = set(S[S.sv.str[0] == "R"].groupby("sv").noise5_phase_tecu.count().loc[lambda v: v == 0].index)
        weak = sorted(set(m[m < m.median() - 5].index) - l1o)
    extra = {}
    for name, fn, fl in (("p2_02", lambda: refday.p2_02(df, rx, T0, site, o.year, d, sv_, log, weak=weak),
                          ["F09", "F11", "F26a", "F26b", "F26c"]),
                         ("p2_03", lambda: refday.p2_03(df, T0, site, o.year, d, sv_, log, weak=weak), ["F12", "F13"])):
        try:
            extra[name] = fn()
            figs += fl
        except Exception as e:                                  # noqa: BLE001
            log(f"L2.8 {name.upper()}: failed - {type(e).__name__}: {e}")
    cal = _calibration_inputs(o, d, A)
    if cal:
        try:
            extra["p2_04"] = refday.p2_04(df, rx, T0, site, o.year, d, sv_, log, kmap=sc.k_map_for(o.results, o.year, d),
                                          **cal)
            figs += ["F18", "F10", "F10b", "F27", "F27g"]
        except Exception as e:                                  # noqa: BLE001
            log(f"L2.8 P2_04: failed - {type(e).__name__}: {e}")
    else:
        log("L2.8 P2_04 skipped: needs the GIM of the day and the receiver DCB of L2.6")
    tab = out / "tables"
    for part in [r] + list(extra.values()):
        for k, v in part.items():
            if isinstance(v, pd.DataFrame) and len(v):
                v.to_csv(tab / f"L2_8_{k}_doy{d:03d}_{o.year}.csv", index=False)
    J = r.get("jumps")
    mf["L2.8"] = {"doy": d, "why": why, "figures": figs, "weak_glonass": weak,
                  "mlat_station": extra.get("p2_02", {}).get("mlat_station"),
                  "p2_04": extra["p2_04"]["summary"].iloc[0].to_dict() if "p2_04" in extra else None,
                  "passes": r["passes"].to_dict("records") if len(r["passes"]) else [],
                  "clock_jumps": int(len(J)) if J is not None else 0,
                  "clock_jump_kinds": sorted(set(J.test)) if J is not None and len(J) else [],
                  "positive_control_ok": bool(r["control"].attrs.get("ok")) if r.get("control") is not None else None}


def _calibration_inputs(o, d, A):
    """GIM file, satellite DCBs (GIM AUX, else CODE monthly), GPS P1-C1, receiver DCB per system and the GLONASS
    channel fit of L2.6 for day d; None when L2.6 has no value for that day."""
    from . import legacy, stationchar as sc
    D = (A or {}).get("dcb")
    if not D:
        return None
    R = D["receiver"]
    R = R[R.doy == d]
    if not len(R):
        return None
    (gimcmp, ionex) = legacy.load("gimcmp", "ionex")
    gi = gimcmp.index_gims(o.data_root, o.year).set_index("doy").path.to_dict()
    gp_ = gi.get(d)
    if not gp_:
        return None
    ix = ionex.read_ionex(gp_)
    X = ix["dcb"]
    sat = {r.prn: r.bias_ns for r in X[X.kind == "sat"].itertuples()} if len(X) else {}
    tabs = sc.p1c1_table(o.results, o.year)
    for s_ in ("G", "R"):
        if not any(k[0] == s_ for k in sat) and tabs and "p1p2_monthly" in tabs:
            mo = sc._month(d, o.year)
            sat.update({p: v for (m_, p), v in tabs["p1p2_monthly"].items() if m_ == mo and p[0] == s_})
    pc, _ = sc._p1c1_for(tabs, d, o.year, [k for k in sat if k[0] == "G"])
    # the reference-day calibration uses C1C code (as the product) with the satellite P1-C1: always the C1C value
    rec = (R.ours_c1c_ns.fillna(R.ours_ns) if "ours_c1c_ns" in R else R.ours_ns)
    return {"gim_path": gp_, "rec_ns": dict(zip(R.sys, rec)), "sat_ns": sat, "p1c1_ns": pc,
            "ifb": D["stats"].get("R", {}).get("ifb_fit")}


def status(results, site, year) -> dict:
    try:
        return json.loads((root(results, site, year) / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def chosen_file(results, site: str, year: int, doy: int) -> Path | None:
    """The observation file layer 2 chose for a day (the complete copy), if layer 2 ran."""
    f = root(results, site, year) / "days" / f"{doy:03d}.json"
    try:
        inv = json.loads(f.read_text(encoding="utf-8"))["inv"]
    except (OSError, ValueError, KeyError):
        return None
    return None if not inv.get("file") else inv["file"]


# ------------------------------------------------------------------------------------------------ figures
def _save(fig, out: Path, o: SOptions, fid: str, name: str):
    from . import figio
    import matplotlib.pyplot as plt
    figio.save(fig, out / "FIGURES" / f"{fid}_{name}_{o.site.upper()}_{o.year}", o.formats, o.dpi)
    plt.close(fig)


def _ranges(dd):
    """[53, 54, 55, 58] -> '053-055, 058'"""
    out, a = [], None
    for i, x in enumerate(dd):
        if a is None:
            a = x
        if i == len(dd) - 1 or dd[i + 1] != x + 1:
            out.append(f"{a:03d}" if a == x else f"{a:03d}-{x:03d}")
            a = None
    return ", ".join(out)


def _figs(out, o, I, G, T, N):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    site = o.site.upper()
    if len(I):
        fig, axs = plt.subplots(2, 1, figsize=(12, 6), sharex=True)
        col = np.where(I.complete_pct >= 98, "#2e7d5b", "#c62828")
        axs[0].bar(I.doy, I.hours_covered, color=col, width=0.9)
        axs[0].axhline(24, c="k", lw=0.6)
        axs[0].set_ylabel("hours covered")
        axs[0].set_title(f"{site}: hours of the day with observations (red = less than 98 % of the epochs)", fontsize=9)
        itv = float(I.interval_s.median()) if "interval_s" in I and I.interval_s.notna().any() else 30.0
        axs[1].bar(I.doy, I.max_gap_s, color="#1e5a8a", width=0.9)
        axs[1].set_yscale("log")
        axs[1].set_ylim(itv / 2, max(itv * 10, float(I.max_gap_s.max()) * 3))
        axs[1].axhline(itv, c="k", lw=0.6, ls="--")
        axs[1].text(I.doy.min() - 0.4, itv * 1.1, f"sampling interval {itv:.0f} s", fontsize=7, va="bottom")
        for r in I[I.max_gap_s > 1.5 * itv].itertuples():
            g = r.max_gap_s
            axs[1].text(r.doy, g * 1.15, f"{g / 60:.1f} min" if g < 3600 else f"{g / 3600:.1f} h",
                        ha="center", fontsize=7)
        axs[1].set_ylabel("largest gap between epochs (s)")
        axs[1].xaxis.set_major_locator(plt.MaxNLocator(integer=True))
        axs[1].set_xlabel("day of year")
        prev = None
        for r in I.itertuples():
            cur = (r.receiver, r.firmware, r.antenna)
            if prev is not None and cur != prev:
                for ax in axs:
                    ax.axvline(r.doy - 0.5, c="#c77700", ls="--")
                axs[0].text(r.doy, 25, f"{r.receiver} {r.firmware} / {r.antenna}", fontsize=7, rotation=90, va="bottom")
            prev = cur
        r0 = I.iloc[0]
        fig.suptitle(f"FO1 - {site} {o.year}: observation days ({r0.receiver} {r0.firmware}, {r0.antenna}, "
                     f"{r0.interval_s:g} s)", fontsize=10)
        _save(fig, out, o, "FO1", "obs_days")
    if len(T):
        fig, axs = plt.subplots(2, 1, figsize=(12, 10), gridspec_kw={"height_ratios": [32, 24]}, sharex=True)
        for ax, s, name in ((axs[0], "G", "GPS"), (axs[1], "R", "GLONASS")):
            t = T[T.sv.str[0] == s]
            if t.empty:
                continue
            P = t.pivot(index="sv", columns="doy", values="share_tracked")
            P = P.reindex(columns=range(int(P.columns.min()), int(P.columns.max()) + 1))     # days without data blank
            im = ax.imshow(100 * P.to_numpy(float), aspect="auto", cmap="viridis", vmin=50, vmax=100,
                           interpolation="nearest", extent=(P.columns.min() - 0.5, P.columns.max() + 0.5,
                                                            len(P) - 0.5, -0.5))
            ax.set_yticks(range(len(P)))
            ax.set_yticklabels(P.index, fontsize=6)
            ax.set_title(f"{name}: share of the time above {EL_MASK:g} deg the receiver tracked the satellite (%)",
                         fontsize=9)
            fig.colorbar(im, ax=ax, pad=0.01, label="%")
        axs[1].set_xlabel("day of year")
        fig.suptitle(f"FO2 - {site} {o.year}: tracking vs visibility (layer-1 orbits)", fontsize=10)
        _save(fig, out, o, "FO2", "tracking")
    if len(G):
        fig, axs = plt.subplots(3, 1, figsize=(12, 11), sharex=True, gridspec_kw={"height_ratios": [5, 5, 1.4]})
        for ax, s, name in ((axs[0], "G", "GPS"), (axs[1], "R", "GLONASS")):
            g = G[G.sys == s]
            if g.empty:
                continue
            P = g.pivot(index="obs", columns="doy", values="pct").fillna(0)
            P = P.reindex(columns=range(int(P.columns.min()), int(P.columns.max()) + 1))
            im = ax.imshow(P.to_numpy(float), aspect="auto", cmap="magma", vmin=0, vmax=100, interpolation="nearest",
                           extent=(P.columns.min() - 0.5, P.columns.max() + 0.5, len(P) - 0.5, -0.5))
            ax.set_yticks(range(len(P)))
            ax.set_yticklabels(P.index, fontsize=7)
            ax.set_title(f"{name}: share of satellite-epochs with each observable (%)", fontsize=9)
            fig.colorbar(im, ax=ax, pad=0.01, label="%")
        if len(I):
            l1 = I.l1_only.fillna("").astype(str).str.split().map(len)
            axs[2].bar(I.doy, l1, color="#c77700", width=0.8)
            names = sorted({x for v in I.l1_only.fillna("").astype(str) for x in v.split()})
            axs[2].set_title("satellites tracked on L1 only (no second-frequency phase): " + (" ".join(names) or "none"),
                             fontsize=9)
            axs[2].set_ylabel("number")
        axs[2].set_xlabel("day of year")
        fig.suptitle(f"FO3 - {site} {o.year}: observables recorded", fontsize=10)
        _save(fig, out, o, "FO3", "signals")
    if len(N):
        U = T[T.hours_tracked_unusable_eph > 0] if len(T) and "hours_tracked_unusable_eph" in T else T.iloc[:0]
        if len(U):
            fig, (ax, ax2) = plt.subplots(2, 1, figsize=(12, 3.5 + 0.28 * U.sv.nunique() + 1.2), sharex=True,
                                          gridspec_kw={"height_ratios": [3.5, 0.28 * U.sv.nunique() + 1.2]})
        else:
            fig, ax = plt.subplots(figsize=(12, 3.5))
        for s, name, c in (("G", "GPS", "#1e5a8a"), ("R", "GLONASS", "#c62828")):
            n = N[N.sys == s]
            ax.plot(n.doy, n.pct_ready, ".-", c=c, label=name)
        ax.set_ylabel("% ready")
        ax.set_xlabel("day of year")
        ax.legend(fontsize=8)
        ax.grid(alpha=0.3)
        ax.set_title(f"FO4 - {site} {o.year}: tracked satellite-time above {EL_MASK:g} deg with a usable broadcast "
                     "ephemeris (layer-1 health policy)", fontsize=9)
        if len(U):
            P = U.pivot_table(index="sv", columns="doy", values="hours_tracked_unusable_eph", aggfunc="sum")
            P = P.reindex(columns=range(int(I.doy.min()), int(I.doy.max()) + 1))
            im = ax2.imshow(P.values, aspect="auto", cmap="Reds", vmin=0,
                            extent=(P.columns[0] - 0.5, P.columns[-1] + 0.5, len(P) - 0.5, -0.5))
            ax2.set_yticks(range(len(P)))
            ax2.set_yticklabels(P.index, fontsize=8)
            ax2.set_title("satellites tracked above the mask without a usable (healthy) ephemeris: hours per day",
                          fontsize=9)
            fig.colorbar(im, ax=ax2, pad=0.01, label="h")
            ax.set_xlabel("")
            ax2.set_xlabel("day of year")
        ax.xaxis.set_major_locator(plt.MaxNLocator(integer=True))
        _save(fig, out, o, "FO4", "nav_readiness")


def _report(out, o, mf, I, C, lines) -> Path:
    from . import __version__, figio
    e = html.escape
    h = ["<!DOCTYPE html><html><head><meta charset='utf-8'><title>Station " + e(o.site.upper()) + "</title><style>"
         "body{font-family:Segoe UI,Arial,sans-serif;margin:28px;color:#222;max-width:1250px}h1,h2{color:#1e5a8a}"
         "h2{border-bottom:1px solid #ccd;padding-bottom:3px;margin-top:28px}table{border-collapse:collapse;"
         "font-size:12px}td,th{border:1px solid #dde;padding:3px 7px;text-align:left}th{background:#eef3f8}"
         "img{max-width:100%;border:1px solid #eee}.sub{color:#666}</style></head><body>",
         f"<h1>3 · Station check - {e(o.site.upper())} {o.year}</h1><div class='sub'>VTEC Studio v{__version__} · "
         f"{datetime.now():%Y-%m-%d %H:%M} · {mf['days']} days</div>"]
    h.append("<h2>L2.1 Receiver, antenna and their changes</h2>" + (C.drop(columns=["obs_types"]).to_html(
        index=False, border=0) if len(C) else "<p>-</p>"))
    if len(C):
        h.append("<p class='sub'>Observation types: " + e(str(C.iloc[-1].obs_types)) + "</p>")
    cols = ["doy", "date", "file", "epochs", "hours_covered", "complete_pct", "max_gap_s", "events", "l1_only",
            "copies_note"]
    h.append("<h2>L2.1 Days</h2>" + (I[[c for c in cols if c in I]].to_html(index=False, border=0) if len(I) else ""))
    for fid in ("FO1", "FO2", "FO3", "FO4"):
        for f in figio.previews(out / "FIGURES", fid + "_"):
            h.append(f"<p><img src='FIGURES/{e(f.name)}'></p>")
    if "L2.5" in mf:
        h.append("<h2>L2.5 Receiver characterisation</h2>")
        mw = out / "tables" / f"L2_5_mw_noise_vs_s1_{o.year}.csv"
        if mw.exists():
            h.append("<p class='sub'>Slip-detector noise model (MW noise per epoch, WL cycles, per C/N0 bin). The daily "
                     "processing of this station uses max(built-in reference, station) in each bin.</p>" +
                     pd.read_csv(mw).to_html(index=False, border=0))
        for fid in ("FO5", "FO6", "FO7", "FO8", "FO9"):
            for f in figio.previews(out / "FIGURES", fid + "_"):
                h.append(f"<p><img src='FIGURES/{e(f.name)}'></p>")
    if "L2.6" in mf:
        h.append("<h2>L2.6 Receiver DCB</h2>")
        rf = out / "tables" / f"L2_6_receiver_dcb_{o.year}.csv"
        if mf["L2.6"].get("status") == "not available":
            h.append(f"<p>Not available: {e(mf['L2.6'].get('why', ''))}</p>")
        elif rf.exists():
            h.append("<p class='sub'>Receiver P1-P2 in ns. Ours = phase-levelled code GF minus the GIM slant TEC (single "
                     "layer 506.7 km, MSLM) minus the satellite DCB of the same GIM, rows above 30 deg. GPS uses C1 "
                     "(C/A): ours is the receiver C1-P2 bias, i.e. P1-P2 plus the receiver's P1-C1, which no product "
                     "gives. Storm days depart more because the GIM is smooth.</p>" +
                     pd.read_csv(rf).to_html(index=False, border=0))
            for fid in ("FO10", "FO11", "FO12"):
                for f in figio.previews(out / "FIGURES", fid + "_"):
                    h.append(f"<p><img src='FIGURES/{e(f.name)}'></p>")
    if "L2.8" in mf and "doy" in mf["L2.8"]:
        r8 = mf["L2.8"]
        h.append(f"<h2>L2.8 Reference day DOY {r8['doy']:03d}</h2><p class='sub'>{e(r8['why'])}. P2_01: observables "
                 "and combinations, P2_02 geometry, P2_03 arcs and noise, P2_04 calibration with external biases. "
                 "Receiver-clock jumps: " + str(r8["clock_jumps"]) +
                 (" (" + ", ".join(r8["clock_jump_kinds"]) + "; a jump in code and phase together cancels in the "
                  "geometry-free combinations)" if r8["clock_jumps"] else "") + "</p>")
        for fid in r8["figures"]:
            for f in figio.previews(out / "FIGURES", fid + "_"):
                if f.name.startswith(fid + "_"):
                    h.append(f"<p><img src='FIGURES/{e(f.name)}'></p>")
    h.append("<h2>Summary</h2><pre>" + e(json.dumps({k: v for k, v in mf.items() if k.startswith("L2")}, indent=1,
                                                       default=str)) + "</pre>")
    h.append("<h2>Log</h2><pre style='font-size:11px;background:#f6f8fa;padding:10px'>" + e("\n".join(lines)) +
             "</pre></body></html>")
    f = out / f"station_{o.site.upper()}_{o.year}_report.html"
    f.write_text("".join(h), encoding="utf-8")
    return f
