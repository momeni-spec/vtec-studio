"""Layer 1 - global products of a year: everything that depends only on the satellites and the date, not on a
station or a receiver. Made once per year in <results>/_global/<year>/ and shared by every station.

Parts (each can be run alone; a part reuses its saved result unless its inputs changed):
  L1.1  Inventory of the global files      navigation (GPS, GLONASS, mixed RINEX 3), GIM per centre, CODE monthly
                                            DCB, daily OSB / DCB (Bias-SINEX), IGS satellite metadata: days found,
                                            missing days, duplicates, unreadable files.          -> FG1
  L1.2  Navigation tables                   screened broadcast records (nav_clean_gps / nav_clean_glo): reuse the
                                            accepted tables or rebuild them with the full screening of the P1_05
                                            notebook (slots, foreign GLONASS channels, duplicates, invalid states,
                                            orbit continuity between consecutive records, health policy).   -> FG2
  L1.3  Satellite catalogue                 per satellite and day: broadcast records, usable records, hours covered
                                            by a usable ephemeris, unhealthy days; GLONASS frequency channel k per
                                            slot and day (and its changes).                      -> FG3, FG4
  L1.4  Satellite identity                  PRN -> SVN -> block / GLONASS type and channel from the IGS satellite
                                            metadata (SINEX); cross-check of the GLONASS channels with the broadcast.
  L1.5  Satellite biases (CODE)             CODE monthly P1-P2 / P1-C1 DCB (satellites and the stations in the files),
                                            daily OSB (Bias-SINEX) -> daily satellite DCB.        -> FG5
  L1.6  GIM index                           per centre and day: maps, interval, global mean TEC and RMS, the DCBs in
                                            the IONEX AUX block (satellites and stations).        -> FG6
  L1.7  Report                              global_<year>_report.html (status, numbers, tables, figures), manifest.

Nothing here reads an observation file. The station layer (layer 2) and the products (layer 3) read these results:
the navigation tables (P1_05), the satellite list and health, the GLONASS channels, the station DCBs, the GIM centres.
"""
from __future__ import annotations

import gzip
import hashlib
import html
import json
import math
import shutil
import time
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

GLOBAL_DIR = "_global"
PARTS = [
    ("L1.1", "Inventory of the global files", "navigation, GIM, DCB / OSB, satellite metadata: days found and missing"),
    ("L1.2", "Navigation tables (screened broadcast orbits)", "reuse existing tables or rebuild with the full screening"),
    ("L1.3", "Satellite catalogue", "coverage and health per satellite and day, GLONASS channels per slot"),
    ("L1.4", "Satellite identity", "PRN -> SVN -> block / type (IGS satellite metadata), GLONASS channel check"),
    ("L1.5", "Satellite biases (CODE)", "CODE monthly DCB and daily OSB: satellite and station DCBs"),
    ("L1.6", "GIM index", "per centre and day: maps, global mean TEC, RMS, AUX-block DCBs"),
    ("L1.7", "Report", "HTML report and manifest of the year"),
]
FIGS = {
    "FG1": "Calendar of the global files (days found per kind)",
    "FG2": "Continuity of consecutive broadcast records (screening of the navigation tables)",
    "FG3": "Satellite x day: hours covered by a usable ephemeris, unhealthy days",
    "FG4": "GLONASS frequency channel k per slot through the year",
    "FG5": "Satellite DCB P1-P2 through the year (monthly CODE, daily OSB / GIM)",
    "FG6": "GIM: global mean TEC and RMS per day and centre",
}
# version of the computation of each part: a part whose code changed is recomputed even when its input files did not
# (raise the number whenever a part's results change for the same inputs)
PART_CODE = {"L1.1": 1, "L1.2": 1, "L1.3": 1, "L1.4": 1, "L1.5": 2, "L1.6": 1}
META_URL = "https://files.igs.org/pub/station/general/igs_satellite_metadata.snx"
HALF = {"G": 7200.0, "R": 900.0}            # nominal ephemeris validity (GPS toe +-2 h, GLONASS tb +-15 min)
THR = {"G": 100.0, "R": 500.0}              # continuity threshold between consecutive records (m)
GPS_SV = [f"G{p:02d}" for p in range(1, 33)]
GLO_SV = [f"R{p:02d}" for p in range(1, 25)]
GPS0 = datetime(1980, 1, 6)
# GPS - UTC (s) from the date on (IERS leap seconds since 1990)
LEAPS = [(date(1990, 1, 1), 6), (date(1991, 1, 1), 7), (date(1992, 7, 1), 8), (date(1993, 7, 1), 9),
         (date(1994, 7, 1), 10), (date(1996, 1, 1), 11), (date(1997, 7, 1), 12), (date(1999, 1, 1), 13),
         (date(2006, 1, 1), 14), (date(2009, 1, 1), 15), (date(2012, 7, 1), 16), (date(2015, 7, 1), 17),
         (date(2017, 1, 1), 18)]


def leap_seconds(d: date) -> int:
    """GPS - UTC in seconds on date d."""
    v = LEAPS[0][1]
    for d0, s in LEAPS:
        if d >= d0:
            v = s
    return v


def gps_seconds(d: date) -> float:
    return (datetime(d.year, d.month, d.day) - GPS0).total_seconds()


def root(results, year: int) -> Path:
    return Path(results) / GLOBAL_DIR / str(year)


@dataclass
class GOptions:
    year: int
    data_root: str
    results: str
    nav_mode: str = "auto"          # auto (reuse, else rebuild) | reuse | rebuild
    nav_folder: str = ""            # folder with existing nav_clean_* tables (e.g. ...\PyTecGg\outputs\P1_05)
    parts: list = field(default_factory=lambda: [p[0] for p in PARTS])
    formats: list = field(default_factory=lambda: ["jpg"])
    dpi: int = 300
    online: bool = True             # download the IGS satellite metadata when it is not in the data folder
    force: bool = False             # recompute parts whose inputs did not change


class Cancelled(Exception):
    pass


class Job:
    """Logging, progress and the folders of one run of layer 1."""

    def __init__(self, o: GOptions, say=None, progress=None, cancel=None):
        self.o, self.say_, self.progress_, self.cancel = o, say, progress, cancel
        self.out = root(o.results, o.year)
        self.tab = self.out / "tables"
        self.fig = self.out / "FIGURES"
        self.nav = self.out / "nav"
        for p in (self.tab, self.fig, self.nav):
            p.mkdir(parents=True, exist_ok=True)
        self.mf_path = self.out / "manifest.json"
        try:
            self.mf = json.loads(self.mf_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.mf = {}
        self.mf.setdefault("parts", {})
        self.mf["year"] = o.year
        self.lines: list[str] = []
        self.scan = None
        self.log_file = self.out / "global_log.txt"            # written line by line (kept if the run stops)
        try:
            self.log_file.write_text("", encoding="utf-8")
        except OSError:
            self.log_file = None

    def say(self, s: str) -> None:
        line = f"{datetime.now():%H:%M:%S}  {s}"
        self.lines.append(line)
        if self.log_file is not None:
            try:
                with open(self.log_file, "a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
            except OSError:
                pass
        if self.say_:
            self.say_(s)

    BEAT_S = 120                                       # a 'still running' log line at most every 2 min

    def progress(self, f: float, s: str = "") -> None:
        if self.cancel is not None and self.cancel.is_set():
            raise Cancelled()
        if self.progress_:
            self.progress_(max(0.0, min(1.0, f)), s)
        now = time.time()
        t0 = getattr(self, "_t0", None) or setattr(self, "_t0", now) or now
        last = getattr(self, "_beat", t0)
        if now - last >= self.BEAT_S:
            self._beat = now
            self.say(f"   {s or 'working'}: {100 * max(0.0, min(1.0, f)):.0f} % of Global data, {(now - t0) / 60:.0f} min "
                     "so far - still running")

    def save_fig(self, fig, fid: str, name: str) -> list[Path]:
        from . import figio
        import matplotlib.pyplot as plt
        paths = figio.save(fig, self.fig / f"{fid}_{name}_{self.o.year}", self.o.formats, self.o.dpi)
        plt.close(fig)
        return paths

    def part(self, pid: str) -> dict:
        return self.mf["parts"].setdefault(pid, {})

    def done(self, pid: str, info: dict, sig: str = "") -> None:
        p = self.part(pid)
        p.clear()
        from . import __version__
        p.update(info, status=info.get("status", "ok"), sig=sig, time=f"{datetime.now():%Y-%m-%d %H:%M}",
                 made_by=f"v{__version__}")
        self.write_manifest()

    def write_manifest(self) -> None:
        self.mf["options"] = {k: v for k, v in asdict(self.o).items() if k not in ("results",)}
        self.mf_path.write_text(json.dumps(self.mf, indent=1, default=str), encoding="utf-8")


def _sig(*items) -> str:
    h = hashlib.sha1()
    for it in items:
        h.update(json.dumps(it, sort_keys=True, default=str).encode())
    return h.hexdigest()[:16]


def _files_sig(paths) -> list:
    out = []
    for p in sorted(paths, key=str):
        try:
            st = Path(p).stat()
            out.append((Path(p).name, st.st_size, int(st.st_mtime)))
        except OSError:
            out.append((str(p), -1, 0))
    return out


def _readable(p: Path) -> bool:
    """Opens the start of a file (gzip / zip / unix-compress / plain) without reading it all."""
    try:
        with open(p, "rb") as f:
            head = f.read(4)
        if head[:2] == b"\x1f\x8b":
            with gzip.open(p, "rb") as f:
                return len(f.read(256)) > 0
        if head[:2] == b"PK":
            import zipfile
            with zipfile.ZipFile(p) as z:
                return len(z.namelist()) > 0
        if head[:2] == b"\x1f\x9d":
            return p.stat().st_size > 100
        return p.stat().st_size > 0
    except Exception:
        return False


# =========================================================================================== L1.1 inventory
KIND_LABEL = {"nav_gps": "GPS navigation", "nav_glo": "GLONASS navigation", "nav_mixed": "mixed navigation (RINEX 3)",
              "gim": "GIM", "dcb_p1p2": "CODE monthly DCB P1-P2", "dcb_p1c1": "CODE monthly DCB P1-C1",
              "dcb_p2c2": "CODE monthly DCB P2-C2", "bias_daily": "daily biases (OSB / DCB)"}


def find_metadata(data_root, extra: list[Path] = ()) -> Path | None:
    cands = []
    for base in [Path(data_root), *extra]:
        if base and Path(base).is_dir():
            cands += [p for p in Path(base).rglob("*") if p.is_file() and p.name.lower().startswith(
                "igs_satellite_metadata") and ".snx" in p.name.lower()]
    return max(cands, key=lambda p: p.stat().st_mtime) if cands else None


def inventory(job: Job) -> pd.DataFrame:
    from . import datascan
    y = job.o.year
    job.progress(0.0, "searching the data folder")
    S = datascan.scan(job.o.data_root, "----")
    job.scan = S
    rows = []
    for cat, g in S.groups.items():
        if cat not in KIND_LABEL:
            continue
        for h in g.hits:
            if h.day is not None and not (date(y - 1, 12, 31) <= h.day <= date(y + 1, 1, 1)):
                continue
            if h.month is not None and h.month[0] != y:
                continue
            rows.append({"kind": cat, "label": KIND_LABEL[cat], "centre": h.centre, "station": h.station,
                         "date": h.day.isoformat() if h.day else "", "doy": h.day.timetuple().tm_yday if h.day else np.nan,
                         "in_year": bool(h.day is None or h.day.year == y), "month": h.month[1] if h.month else np.nan,
                         "fmt": h.fmt, "file": h.path.name, "folder": str(h.path.parent),
                         "size_kb": round(h.path.stat().st_size / 1024, 1) if h.path.exists() else np.nan,
                         "path": str(h.path)})
    meta = find_metadata(job.o.data_root, [job.out.parent])
    if meta:
        rows.append({"kind": "metadata", "label": "IGS satellite metadata (SINEX)", "centre": "IGS", "station": "",
                     "date": "", "doy": np.nan, "in_year": True, "month": np.nan, "fmt": "SINEX", "file": meta.name,
                     "folder": str(meta.parent), "size_kb": round(meta.stat().st_size / 1024, 1), "path": str(meta)})
    F = pd.DataFrame(rows, columns=["kind", "label", "centre", "station", "date", "doy", "in_year", "month", "fmt",
                                    "file", "folder", "size_kb", "path"])
    sig = _sig(PART_CODE["L1.1"], job.o.year, _files_sig(F.path.tolist()))
    prev = job.part("L1.1")
    f_inv = job.tab / f"L1_1_files_{y}.csv"
    if not job.o.force and prev.get("sig") == sig and f_inv.exists():
        job.say(f"L1.1 inventory: unchanged since {prev.get('time')} - reused")
        return pd.read_csv(f_inv)
    rd = []
    for k, p in enumerate(F.path):
        if k % 50 == 0:
            job.progress(0.05 + 0.9 * k / max(1, len(F)), f"checking files {k}/{len(F)}")
        rd.append(_readable(Path(p)))
    F["readable"] = rd
    F.to_csv(f_inv, index=False)
    # calendar: one row per kind (and GIM / bias centre), one column per day of the year
    nd = 366 if y % 4 == 0 else 365
    Fy = F[F.in_year & F.readable]
    cal = {}
    navg = set(Fy[Fy.kind.isin(["nav_gps", "nav_mixed"])].doy.dropna().astype(int))
    navr = set(Fy[Fy.kind.isin(["nav_glo", "nav_mixed"])].doy.dropna().astype(int))
    cal["GPS navigation"] = navg
    cal["GLONASS navigation"] = navr
    for c, g in Fy[Fy.kind == "gim"].groupby("centre"):
        cal[f"GIM {c}"] = set(g.doy.dropna().astype(int))
    for c, g in Fy[Fy.kind == "bias_daily"].groupby(["centre", "fmt"]):
        cal[f"daily bias {c[0]} {c[1].split('.')[0]}"] = set(g.doy.dropna().astype(int))
    nmon = {}
    for kind in ("dcb_p1p2", "dcb_p1c1"):
        months = set(Fy[Fy.kind == kind].month.dropna().astype(int))
        nmon[KIND_LABEL[kind]] = len(months)
        cal[KIND_LABEL[kind]] = {d for d in range(1, nd + 1) if (date(y, 1, 1) + timedelta(days=d - 1)).month in months}
    C = pd.DataFrame({"item": list(cal), "days_found": [len(v) for v in cal.values()],
                      "days_missing": [nd - len(v) for v in cal.values()],
                      "missing_doys": [_ranges(sorted(set(range(1, nd + 1)) - v)) for v in cal.values()],
                      "note": [f"days covered by {nmon[k]} of 12 monthly files" if k in nmon else "" for k in cal]})
    dup = F[F.in_year].groupby(["kind", "centre", "doy", "month"], dropna=False).size()
    D = _duplicates(F[F.in_year])
    D.to_csv(job.tab / f"L1_1_duplicates_{y}.csv", index=False)
    C.to_csv(job.tab / f"L1_1_calendar_{y}.csv", index=False)
    n_bad = int((~F.readable).sum())
    info = {"files": int(len(F)), "unreadable": n_bad, "duplicates": int((dup > 1).sum()),
            "items": {r.item: f"{r.days_found}/{nd}" for r in C.itertuples()}, "metadata": str(meta) if meta else ""}
    job.say(f"L1.1 inventory: {len(F)} global files in {job.o.data_root} ({S.seconds:.1f} s scan); " +
            "; ".join(f"{r.item} {r.days_found}/{nd}" + (f" days ({nmon[r.item]}/12 monthly files)" if r.item in nmon
                                                           else "") for r in C.itertuples()) +
            (f"; {n_bad} unreadable" if n_bad else "") +
            (f"; {info['duplicates']} day-items found more than once - each used once ("
             + ", ".join(f"{n} {w}" for w, n in D.why.value_counts().items()) + f"; list L1_1_duplicates_{y}.csv)"
             if info["duplicates"] else "") + ("" if meta else "; IGS satellite metadata: not in the folder"))
    _fig_calendar(job, cal, nd)
    job.done("L1.1", info, sig)
    return F


def _duplicates(F: pd.DataFrame) -> pd.DataFrame:
    """Files that give the same item (kind, centre, day / month) more than once, and why: a packed and an unpacked
    copy of one file, the same file in two folders, or two different files (e.g. RINEX 2 and RINEX 3 names)."""
    import re as _re
    rows = []
    for key, g in F.groupby(["kind", "centre", "doy", "month"], dropna=False):
        if len(g) < 2:
            continue
        names = [Path(p).name for p in g.path]
        bare = {_re.sub(r"\.(z|gz|zip|bz2)$", "", n, flags=_re.I).lower() for n in names}
        if len(bare) == 1:
            why = ("packed + unpacked copy" if len({n.lower() for n in names}) > 1 else "same file in two folders")
        else:
            why = "different files for the same item"
        rows.append({"kind": key[0], "centre": key[1], "doy": key[2], "month": key[3], "n_files": len(g),
                     "why": why, "files": " | ".join(str(p) for p in g.path)})
    return pd.DataFrame(rows, columns=["kind", "centre", "doy", "month", "n_files", "why", "files"])


def _ranges(v: list[int]) -> str:
    if not v:
        return ""
    out, a, b = [], v[0], v[0]
    for x in v[1:]:
        if x == b + 1:
            b = x
            continue
        out.append(f"{a}" if a == b else f"{a}-{b}")
        a = b = x
    out.append(f"{a}" if a == b else f"{a}-{b}")
    return ", ".join(out)


def _fig_calendar(job: Job, cal: dict, nd: int) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    names = list(cal)
    M = np.zeros((len(names), nd))
    for i, k in enumerate(names):
        for d in cal[k]:
            if 1 <= d <= nd:
                M[i, d - 1] = 1
    fig, ax = plt.subplots(figsize=(11, 0.45 * len(names) + 1.6))
    ax.imshow(M, aspect="auto", cmap=ListedColormap(["#f2c4c4", "#2e7d5b"]), vmin=0, vmax=1,
              extent=(0.5, nd + 0.5, len(names) - 0.5, -0.5), interpolation="nearest")
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels([f"{n}  ({int(M[i].sum())}/{nd})" for i, n in enumerate(names)], fontsize=8)
    ax.set_xlabel("day of year")
    ms = [date(job.o.year, m, 1).timetuple().tm_yday for m in range(1, 13)]
    ax.set_xticks(ms)
    ax.set_xticklabels([date(job.o.year, m, 1).strftime("%b") for m in range(1, 13)], fontsize=8)
    ax.set_title(f"FG1 - global files of {job.o.year}: green = found and readable, red = missing", fontsize=10)
    job.save_fig(fig, "FG1", "global_files_calendar")


# =========================================================================================== L1.2 navigation tables
def find_tables(job: Job) -> tuple[Path, Path] | None:
    y = job.o.year
    folders = []
    if job.o.nav_folder:
        folders.append(Path(job.o.nav_folder))
    folders.append(job.nav)
    cache = Path(job.o.results) / "_cache"
    if cache.exists():
        folders += sorted(p / "outputs" / "P1_05" for p in cache.glob(f"*_{y}"))
    for f in folders:
        g, r = f / f"nav_clean_gps_{y}.csv.gz", f / f"nav_clean_glo_{y}.csv.gz"
        if g.exists() and r.exists():
            return g, r
    return None


def nav_files(job: Job, F: pd.DataFrame) -> dict:
    """One file per (kind, day) for the year and its two neighbouring days: global merged files first (BRDC / IGS),
    RINEX 3 mixed before RINEX 2 GPS + GLONASS."""
    N = F[F.kind.isin(["nav_gps", "nav_glo", "nav_mixed"]) & F.readable.astype(bool)].copy()
    N["rank"] = (~N.station.fillna("").str.upper().isin(["BRDC", "BRDM", "IGS"])).astype(int)
    best = {}
    for r in N.sort_values(["date", "rank", "kind", "file"]).itertuples():
        best.setdefault((r.date, r.kind), r.path)
    out = {}
    for (d, kind), p in best.items():
        if kind == "nav_mixed":
            out.setdefault(d, {})["mixed"] = p
        else:
            out.setdefault(d, {})[kind] = p
    return out


def _read_day_nav(day_files: dict, d: date):
    from . import legacy, rinex3
    (rnx2nav,) = legacy.load("rnx2nav")
    G, R, bad = [], [], []
    srcs = [day_files["mixed"]] if "mixed" in day_files else [day_files.get("nav_gps"), day_files.get("nav_glo")]
    for p in [s for s in srcs if s]:
        try:
            if rinex3.is_rinex3(p):
                g, r, _ = rinex3.read_nav3(p)
                G.append(g), R.append(r)
            else:
                _, df, _ = rnx2nav.read_nav2(p)
                (R if "toc_s" in df and "x" in df else G).append(df)
        except Exception as e:
            bad.append(f"{Path(p).name}: {type(e).__name__}: {e}")
    doy = d.timetuple().tm_yday
    g = pd.concat(G, ignore_index=True).assign(file_doy=doy, file_date=d.isoformat()) if G else None
    r = pd.concat(R, ignore_index=True).assign(file_doy=doy, file_date=d.isoformat()) if R else None
    return g, r, bad


def continuity(df: pd.DataFrame, sys_: str):
    """Consecutive records of the same satellite must give the same position half-way between their reference
    times (P1_05 notebook Cell 4). -> (error of each record vs its predecessor, bad flag per record, pair errors)."""
    from . import legacy
    (bo,) = legacy.load("brdc_orbit")
    n = len(df)
    err = np.full(n, np.nan)
    if n < 2:
        return err, np.zeros(n, bool), np.array([])
    sv = df["sv"].to_numpy()
    t = df["t"].to_numpy(float)
    same = sv[1:] == sv[:-1]
    dt = t[1:] - t[:-1]
    ok = same & (dt >= 0) & (dt <= (4 * 3600 if sys_ == "G" else 3600))
    i1 = np.where(ok)[0] + 1
    i0 = i1 - 1
    if not len(i1):
        return err, np.zeros(n, bool), np.array([])
    tm = 0.5 * (t[i0] + t[i1])
    if sys_ == "G":
        cols = ["sqrta", "e", "m0", "dn", "omega", "omega0", "omegadot", "i0", "idot", "cuc", "cus", "crc", "crs",
                "cic", "cis", "toe", "toe_s"]
        p0 = bo.gps_pos(df.iloc[i0][cols].to_dict("list"), tm)
        p1 = bo.gps_pos(df.iloc[i1][cols].to_dict("list"), tm)
    else:
        st = bo.glo_state_from_df(df)
        p0 = np.empty((len(i0), 3))
        p1 = np.empty((len(i0), 3))
        for a in range(0, len(i0), 20000):                    # chunks: bounded memory for a whole year
            s_ = slice(a, a + 20000)
            p0[s_] = bo.glo_pos(st[i0[s_]], t[i0[s_]], tm[s_])
            p1[s_] = bo.glo_pos(st[i1[s_]], t[i1[s_]], tm[s_])
    e = np.linalg.norm(p0 - p1, axis=1)
    err[i1] = e
    flag = ~(e <= THR[sys_])                                   # NaN (invalid state) counts as flagged
    npair = np.zeros(n, int)
    nflag = np.zeros(n, int)
    for idx in (i0, i1):
        np.add.at(npair, idx, 1)
        np.add.at(nflag, idx, flag.astype(int))
    return err, (npair > 0) & (nflag == npair), e


def screen(gps: pd.DataFrame, glo: pd.DataFrame, job: Job | None = None):
    """Full screening of the P1_05 notebook (Cell 4) on global broadcast records -> (gps, glo, rejected, info)."""
    info = {}
    say = job.say if job else (lambda s: None)
    # ---- GLONASS
    g = glo[glo["sv"].isin(GLO_SV)].copy()
    info["glo_records"], info["glo_extra_slots"] = int(len(glo)), int(len(glo) - len(g))
    # channel k of a slot: the most frequent value of the DAY (a slot can get another satellite during a year)
    g["k"] = pd.to_numeric(g["k"], errors="coerce")
    kday = g.groupby(["sv", "file_doy"])["k"].agg(lambda x: x.mode().iloc[0] if x.notna().any() else np.nan)
    kslot = g.set_index(["sv", "file_doy"]).index.map(kday)
    g["k_slot"] = np.asarray(kslot, float)
    leap = g["file_date"].map(lambda s: leap_seconds(date.fromisoformat(s)))
    g["t"] = g["toc_s"] + leap.to_numpy(float)
    foreign = g["k"].to_numpy(float) != g["k_slot"].to_numpy(float)
    rej = [g[foreign].assign(reason="foreign k (another slot's message)")]
    g = g[~foreign]
    n0 = len(g)
    g = g.drop_duplicates(["sv", "t", "x", "y", "z", "xdot", "ydot", "zdot", "health"]).sort_values(["sv", "t"])
    g = g.reset_index(drop=True)
    info["glo_duplicates"] = int(n0 - len(g))
    g["r_km"] = np.sqrt(g["x"] ** 2 + g["y"] ** 2 + g["z"] ** 2)
    inval = ~g["r_km"].between(25000, 26100)
    rej.append(g[inval].assign(reason="invalid state (orbit radius outside 25 000-26 100 km)"))
    g = g[~inval].reset_index(drop=True)
    if job:
        job.progress(0.55, "GLONASS continuity test")
    g["cont_err_m"], gbad, gerr = continuity(g, "R")
    rej.append(g[gbad].assign(reason="continuity"))
    g = g[~gbad].copy()
    info["glo_same_time_kept_once"] = int(g.duplicated(["sv", "t"]).sum())
    g = g.drop_duplicates(["sv", "t"], keep="first")
    g["policy_ok"] = g["health"].astype(float).fillna(9) < 4
    g["health_flag"] = g["health"].astype(float).fillna(9).between(1, 3)
    info.update(glo_foreign_k=int(foreign.sum()), glo_invalid=int(inval.sum()), glo_continuity=int(gbad.sum()),
                glo_final=int(len(g)), glo_usable=int(g.policy_ok.sum()),
                glo_pairs_above_thr=int((gerr > THR["R"]).sum()) if len(gerr) else 0)
    # ---- GPS
    gg = gps[gps["sv"].isin(GPS_SV)].copy()
    info["gps_records"] = int(len(gps))
    rnd = {"m0": 9, "e": 11, "sqrta": 6, "af0": 14, "crs": 3, "i0": 9, "omega0": 9}
    for c, nd in rnd.items():
        gg[c + "_r"] = gg[c].round(nd)
    n0 = len(gg)
    gg = gg.drop_duplicates(["sv", "toe_s", "iode"] + [c + "_r" for c in rnd], keep="first")
    gg = gg.drop(columns=[c + "_r" for c in rnd])
    info["gps_duplicates"] = int(n0 - len(gg))
    inv_g = ~(gg["sqrta"].between(5100, 5200) & (gg["e"] < 0.05))
    rej_g = [gg[inv_g].assign(reason="invalid elements (sqrt A or e)")]
    gg = gg[~inv_g]
    gg["t"] = gg["toe_s"]
    gg = gg.sort_values(["sv", "t"]).reset_index(drop=True)
    if job:
        job.progress(0.75, "GPS continuity test")
    gg["cont_err_m"], pbad, perr = continuity(gg, "G")
    rej_g.append(gg[pbad].assign(reason="continuity"))
    gg = gg[~pbad].copy()
    gg = gg.sort_values(["sv", "t"]).drop_duplicates(["sv", "toe_s", "iode"], keep="first")
    gg["policy_ok"] = gg["health"].astype(float).fillna(1) == 0
    info.update(gps_invalid=int(inv_g.sum()), gps_continuity=int(pbad.sum()), gps_final=int(len(gg)),
                gps_usable=int(gg.policy_ok.sum()), gps_pairs_above_thr=int((perr > THR["G"]).sum()) if len(perr) else 0)
    R = pd.concat([pd.concat(rej_g, ignore_index=True).assign(sys="G"),
                   pd.concat(rej, ignore_index=True).assign(sys="R")], ignore_index=True)
    keep = [c for c in ["sys", "sv", "file_doy", "toc", "health", "reason", "cont_err_m", "k"] if c in R]
    R = R[keep]
    if "toc" in R:
        R["toc"] = pd.to_datetime(R["toc"], errors="coerce").dt.strftime("%Y-%m-%d %H:%M:%S")
    info["pairs_err_gps"] = perr.tolist() if len(perr) < 400_000 else perr[:: max(1, len(perr) // 400_000)].tolist()
    info["pairs_err_glo"] = gerr.tolist() if len(gerr) < 400_000 else gerr[:: max(1, len(gerr) // 400_000)].tolist()
    say(f"   GPS: {info['gps_records']} records -> {info['gps_final']} after screening ({info['gps_usable']} healthy); "
        f"rejected: invalid {info['gps_invalid']}, continuity {info['gps_continuity']}")
    say(f"   GLONASS: {info['glo_records']} records -> {info['glo_final']} ({info['glo_usable']} usable, health < 4); "
        f"rejected: slots > R24 {info['glo_extra_slots']}, foreign k {info['glo_foreign_k']}, invalid "
        f"{info['glo_invalid']}, continuity {info['glo_continuity']}")
    return gg, g, R, info


def nav_tables(job: Job, F: pd.DataFrame) -> dict:
    y = job.o.year
    mode = job.o.nav_mode
    fg, fr = job.nav / f"nav_clean_gps_{y}.csv.gz", job.nav / f"nav_clean_glo_{y}.csv.gz"
    hit = find_tables(job) if mode != "rebuild" else None
    if hit is not None:
        g, r = hit
        if g.parent.resolve() != job.nav.resolve():
            for p in (g, r):
                if not (job.nav / p.name).exists() or (job.nav / p.name).stat().st_size != p.stat().st_size:
                    shutil.copy2(p, job.nav / p.name)
            for extra in ("nav_policy_phase2.json", f"nav_rejected_{y}.csv", f"nav_file_span_{y}.csv"):
                if (g.parent / extra).exists():
                    shutil.copy2(g.parent / extra, job.nav / extra)
        sig = _sig(PART_CODE["L1.2"], "reuse", _files_sig([fg, fr]))
        info = {"mode": "reused", "source": str(g.parent), "gps_mb": round(fg.stat().st_size / 1e6, 1),
                "glo_mb": round(fr.stat().st_size / 1e6, 1)}
        job.say(f"L1.2 navigation tables {y}: reused from {g.parent} (screening as made there)")
        if job.part("L1.2").get("sig") != sig or not list(job.fig.glob("FG2_*")):
            _fig_continuity_from_tables(job, fg, fr)
        job.done("L1.2", info, sig)
        return info
    if mode == "reuse":
        raise FileNotFoundError(f"no navigation tables nav_clean_gps_{y} / nav_clean_glo_{y} found (folder option, "
                                f"{job.nav}, the station caches). Choose 'auto' or 'rebuild'.")
    files = nav_files(job, F)
    days = sorted(d for d in files if d)
    sig = _sig(PART_CODE["L1.2"], "rebuild", 2, [(d, sorted(_files_sig(v.values()))) for d, v in sorted(files.items())])
    if not job.o.force and job.part("L1.2").get("sig") == sig and fg.exists() and fr.exists():
        job.say(f"L1.2 navigation tables {y}: rebuilt earlier from the same files - reused")
        return job.part("L1.2")
    G, R, bad = [], [], []
    for k, d in enumerate(days):
        job.progress(0.5 * k / max(1, len(days)), f"reading navigation {d}")
        g, r, b = _read_day_nav(files[d], date.fromisoformat(d))
        if g is not None:
            G.append(g)
        if r is not None:
            R.append(r)
        bad += b
    if not G or not R:
        raise FileNotFoundError(f"no navigation tables nav_clean_gps_{y} / nav_clean_glo_{y} found, and no readable "
                                f"GPS and GLONASS broadcast files for {y} in {job.o.data_root} to build them"
                                + (f" ({'; '.join(bad[:3])})" if bad else ""))
    gps, glo = pd.concat(G, ignore_index=True), pd.concat(R, ignore_index=True)
    gg, g, rej, info = screen(gps, glo, job)
    in_y = lambda d: d.startswith(str(y))
    nd = 366 if y % 4 == 0 else 365
    # daily file spans (hours of the file's day): a file that ends early leaves the rest of the day without orbits
    spans = []
    for df, kind, tcol in ((gps, "GPS", "toe_s"), (glo.assign(tt=glo["toc_s"] + 18.0), "GLONASS", "tt")):
        d0 = df["file_date"].map(lambda s: gps_seconds(date.fromisoformat(s)))
        h = (df[tcol] - d0) / 3600.0
        s_ = pd.DataFrame({"date": df["file_date"], "h": h}).groupby("date")["h"].agg(first_h="min", last_h="max", n="size")
        spans.append(s_.reset_index().assign(file=kind))
    spn = pd.concat(spans, ignore_index=True)
    spn.round(2).to_csv(job.nav / f"nav_file_span_{y}.csv", index=False)
    lim = spn["file"].map({"GLONASS": (0.5, 23.5), "GPS": (2.0, 22.0)})
    incomplete = spn[(spn.first_h > lim.str[0]) | (spn.last_h < lim.str[1])]
    gk = gg.copy()
    gk["toc"] = pd.to_datetime(gk["toc"], errors="coerce").dt.strftime("%Y-%m-%d %H:%M:%S")
    rk = g.copy()
    rk["toc"] = pd.to_datetime(rk["toc"], errors="coerce").dt.strftime("%Y-%m-%d %H:%M:%S")
    gk.to_csv(fg, index=False)
    rk.to_csv(fr, index=False)
    rej.to_csv(job.nav / f"nav_rejected_{y}.csv", index=False)
    kmaj = g[g.file_date.map(in_y)].groupby("sv")["k"].agg(lambda x: int(x.mode().iloc[0]))
    policy = {
        "created": f"{datetime.now():%Y-%m-%d %H:%M}", "made_by": "VTEC Studio layer 1 (L1.2 rebuild)",
        "sources": "global broadcast files of the data folder (RINEX 3 mixed or RINEX 2 GPS + GLONASS)",
        "time": "GPS records: toe in GPS time; GLONASS records: tb in UTC, t = UTC + GPS-UTC leap seconds of the date",
        "screening": {"GLONASS slots": "R01-R24 only", "foreign_k": "dropped (k differs from the slot's k of the day)",
                      "continuity_threshold_m": THR, "rule": "record rejected when all neighbour pairs exceed the threshold"},
        "health_policy": {"GPS": "health == 0", "GLONASS": "health < 4 (Bn MSB); 1-3 kept with health_flag"},
        "validity_s": {"nominal": HALF},
        "glonass_k": {k: int(v) for k, v in kmaj.items()},
        "files": {"GPS": fg.name, "GLONASS": fr.name, "rejected": f"nav_rejected_{y}.csv"},
    }
    (job.nav / "nav_policy_phase2.json").write_text(json.dumps(policy, indent=2), encoding="utf-8")
    _fig_continuity(job, np.asarray(info.pop("pairs_err_gps")), np.asarray(info.pop("pairs_err_glo")))
    info.update(mode="rebuilt", days_read=len(days), days_in_year=sum(map(in_y, days)), of_days=nd,
                unreadable=bad[:20], incomplete_files=int(len(incomplete)))
    job.say(f"L1.2 navigation tables {y}: rebuilt from {info['days_in_year']}/{nd} days (+ neighbours) - "
            f"GPS {info['gps_final']} records, GLONASS {info['glo_final']}; rejected {len(rej)} "
            f"(table nav_rejected_{y}.csv); incomplete daily files {len(incomplete)}"
            + (f"; unreadable files {len(bad)}" if bad else ""))
    job.done("L1.2", info, sig)
    return info


def _fig_continuity(job: Job, eg: np.ndarray, er: np.ndarray) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, 2, figsize=(11, 3.8))
    for ax, e, s, name in ((axs[0], eg, "G", "GPS"), (axs[1], er, "R", "GLONASS")):
        e = e[np.isfinite(e) & (e > 0)]
        if len(e):
            ax.hist(np.log10(e), bins=80, color="#1e5a8a")
            ax.axvline(np.log10(THR[s]), c="#c62828", ls="--", label=f"threshold {THR[s]:.0f} m")
            ax.set_title(f"{name}: {len(e)} pairs, median {np.median(e):.2f} m, above threshold "
                         f"{int((e > THR[s]).sum())}", fontsize=9)
            ax.legend(fontsize=8)
        ax.set_xlabel("log10 position difference between consecutive records (m)")
    axs[0].set_ylabel("pairs")
    fig.suptitle(f"FG2 - continuity of consecutive broadcast records, {job.o.year}", fontsize=10)
    job.save_fig(fig, "FG2", "nav_continuity")


def _fig_continuity_from_tables(job: Job, fg: Path, fr: Path) -> None:
    try:
        eg = pd.read_csv(fg, usecols=["cont_err_m"]).cont_err_m.to_numpy(float)
        er = pd.read_csv(fr, usecols=["cont_err_m"]).cont_err_m.to_numpy(float)
    except (ValueError, KeyError):
        return                                   # tables without the continuity column
    _fig_continuity(job, eg, er)


# =========================================================================================== L1.3 satellite catalogue
def catalogue(job: Job) -> dict:
    y = job.o.year
    fg, fr = job.nav / f"nav_clean_gps_{y}.csv.gz", job.nav / f"nav_clean_glo_{y}.csv.gz"
    if not (fg.exists() and fr.exists()):
        raise FileNotFoundError("L1.3 needs the navigation tables (L1.2)")
    sig = _sig(PART_CODE["L1.3"], _files_sig([fg, fr]))
    f_day = job.tab / f"L1_3_satellite_daily_{y}.csv"
    if not job.o.force and job.part("L1.3").get("sig") == sig and f_day.exists():
        job.say(f"L1.3 satellite catalogue: unchanged - reused (made {job.part('L1.3').get('time')} by {job.part('L1.3').get('made_by', 'an earlier version')})")
        return job.part("L1.3")
    nd = 366 if y % 4 == 0 else 365
    t_y0 = gps_seconds(date(y, 1, 1))
    rows, cov_all = [], {}
    for s_, f, svs in (("G", fg, GPS_SV), ("R", fr, GLO_SV)):
        job.progress(0.1 if s_ == "G" else 0.5, f"catalogue {s_}")
        cols = ["sv", "t", "health", "policy_ok"] + (["k"] if s_ == "R" else [])
        T = pd.read_csv(f, usecols=lambda c: c in cols)
        T = T[T.sv.isin(svs)]
        T["policy_ok"] = T.policy_ok.astype(str).str.lower().isin(["true", "1", "1.0"])
        # 5-min grid of the year: covered by any record / by a usable record (nominal validity window)
        n5 = nd * 288
        idx = {sv: i for i, sv in enumerate(svs)}
        any_ = np.zeros((len(svs), n5), bool)
        use_ = np.zeros((len(svs), n5), bool)
        tt = ((T.t.to_numpy(float) - t_y0) / 300.0)
        h = HALF[s_] / 300.0
        a = np.clip(np.floor(tt - h).astype(int), 0, n5)
        b = np.clip(np.ceil(tt + h).astype(int) + 1, 0, n5)
        si = T.sv.map(idx).to_numpy()
        ok = T.policy_ok.to_numpy()
        for i, a_, b_, o_ in zip(si, a, b, ok):
            if b_ > a_:
                any_[i, a_:b_] = True
                if o_:
                    use_[i, a_:b_] = True
        T["doy"] = np.floor((T.t - t_y0) / 86400).astype(int) + 1
        T = T[(T.doy >= 1) & (T.doy <= nd)]
        agg = T.groupby(["sv", "doy"]).agg(records=("t", "size"), usable=("policy_ok", "sum"),
                                           health_values=("health", lambda x: " ".join(str(int(v)) for v in sorted(
                                               set(x.dropna().astype(float))))))
        if s_ == "R":
            agg["k"] = T.groupby(["sv", "doy"]).k.agg(lambda x: " ".join(str(int(v)) for v in sorted(set(x.dropna()))))
        for sv in svs:
            i = idx[sv]
            ha = any_[i].reshape(nd, 288).sum(1) * 5 / 60.0
            hu = use_[i].reshape(nd, 288).sum(1) * 5 / 60.0
            cov_all[sv] = hu
            for d in range(1, nd + 1):
                r = agg.loc[(sv, d)] if (sv, d) in agg.index else None
                rows.append({"sys": s_, "sv": sv, "doy": d, "date": (date(y, 1, 1) + timedelta(days=d - 1)).isoformat(),
                             "records": int(r.records) if r is not None else 0,
                             "usable_records": int(r.usable) if r is not None else 0,
                             "hours_any_record": round(float(ha[d - 1]), 2), "hours_usable": round(float(hu[d - 1]), 2),
                             "health_values": r.health_values if r is not None else "",
                             **({"k": r.k if r is not None else ""} if s_ == "R" else {})})
    D = pd.DataFrame(rows)
    D["state"] = np.select([D.records == 0, D.usable_records == 0, D.hours_usable < 20],
                           ["no records", "unhealthy all day", "partly covered"], "usable")
    D.to_csv(f_day, index=False)
    S = D.groupby(["sys", "sv"]).agg(
        days_with_records=("records", lambda x: int((x > 0).sum())),
        days_usable=("state", lambda x: int((x == "usable").sum())),
        days_partly=("state", lambda x: int((x == "partly covered").sum())),
        days_unhealthy=("state", lambda x: int((x == "unhealthy all day").sum())),
        days_no_records=("state", lambda x: int((x == "no records").sum())),
        mean_hours_usable=("hours_usable", "mean")).reset_index()
    S["mean_hours_usable"] = S.mean_hours_usable.round(2)
    S.to_csv(job.tab / f"L1_3_satellite_summary_{y}.csv", index=False)
    # GLONASS channel per slot and day; changes during the year
    R = D[(D.sys == "R") & (D.k != "")]
    K = R.pivot_table(index="sv", columns="doy", values="k", aggfunc="first")
    K.to_csv(job.tab / f"L1_3_glonass_k_by_day_{y}.csv")
    changes = []
    for sv, row in K.iterrows():
        vals = [(d, v) for d, v in row.items() if isinstance(v, str) and v]
        for (d0, v0), (d1, v1) in zip(vals, vals[1:]):
            if v0 != v1:
                changes.append({"sv": sv, "doy_before": d0, "k_before": v0, "doy_after": d1, "k_after": v1})
    multi = R[R.k.str.contains(" ")]
    pd.DataFrame(changes, columns=["sv", "doy_before", "k_before", "doy_after", "k_after"]).to_csv(
        job.tab / f"L1_3_glonass_k_changes_{y}.csv", index=False)
    kslot = {sv: " ".join(sorted({v for v in row.dropna() if v})) for sv, row in K.iterrows()}
    pd.DataFrame({"sv": list(kslot), "k_values_of_year": list(kslot.values())}).to_csv(
        job.tab / f"L1_3_glonass_k_by_slot_{y}.csv", index=False)
    _fig_coverage(job, D, nd)
    _fig_glonass_k(job, K, nd)
    st = D.groupby("sys").state.value_counts().unstack(fill_value=0)
    info = {"satellite_days": {s: {k: int(v) for k, v in st.loc[s].items()} for s in st.index},
            "glonass_k_changes": len(changes), "glonass_days_two_k": int(len(multi)),
            "satellites_unhealthy_days": {r.sv: int(r.days_unhealthy) for r in S.itertuples() if r.days_unhealthy}}
    job.say(f"L1.3 satellite catalogue {y}: " + "; ".join(
        f"{'GPS' if s == 'G' else 'GLONASS'} usable {info['satellite_days'][s].get('usable', 0)}, partly "
        f"{info['satellite_days'][s].get('partly covered', 0)}, unhealthy all day "
        f"{info['satellite_days'][s].get('unhealthy all day', 0)}, no records {info['satellite_days'][s].get('no records', 0)} "
        "satellite-days" for s in info["satellite_days"]) +
        f"; GLONASS channel changes {len(changes)}" + (f", days with two channels in one slot {len(multi)}" if len(multi) else ""))
    job.done("L1.3", info, sig)
    return info


def _fig_coverage(job: Job, D: pd.DataFrame, nd: int) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    fig, axs = plt.subplots(2, 1, figsize=(12, 10), gridspec_kw={"height_ratios": [32, 24]}, sharex=True)
    for ax, s_, name in ((axs[0], "G", "GPS"), (axs[1], "R", "GLONASS")):
        d = D[D.sys == s_]
        svs = sorted(d.sv.unique())
        H = d.pivot(index="sv", columns="doy", values="hours_usable").reindex(svs).to_numpy(float)
        U = d.pivot(index="sv", columns="doy", values="state").reindex(svs).to_numpy()
        im = ax.imshow(H, aspect="auto", cmap="viridis", vmin=0, vmax=24, interpolation="nearest",
                       extent=(0.5, nd + 0.5, len(svs) - 0.5, -0.5))
        for state, colr in (("unhealthy all day", "#d62728"), ("no records", "#e6e6e6")):
            m = np.where(U == state, 1.0, np.nan)
            ax.imshow(m, aspect="auto", cmap=ListedColormap([colr]), interpolation="nearest",
                      extent=(0.5, nd + 0.5, len(svs) - 0.5, -0.5))
        ax.set_yticks(range(len(svs)))
        ax.set_yticklabels(svs, fontsize=6)
        ax.set_title(f"{name}: hours of the day covered by a usable broadcast ephemeris (red = records, but unhealthy "
                     "all day; grey = no broadcast records)", fontsize=9)
        fig.colorbar(im, ax=ax, label="hours", pad=0.01)
    ms = [date(job.o.year, m, 1).timetuple().tm_yday for m in range(1, 13)]
    axs[1].set_xticks(ms)
    axs[1].set_xticklabels([date(job.o.year, m, 1).strftime("%b") for m in range(1, 13)])
    axs[1].set_xlabel("day of year")
    fig.suptitle(f"FG3 - satellite x day coverage and health, {job.o.year}", fontsize=10)
    job.save_fig(fig, "FG3", "satellite_coverage")


def _fig_glonass_k(job: Job, K: pd.DataFrame, nd: int) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    if K.empty:
        return
    V = K.apply(lambda col: col.map(lambda v: float(v.split()[0]) if isinstance(v, str) and v else np.nan))
    V = V.reindex(columns=range(1, nd + 1))
    fig, ax = plt.subplots(figsize=(12, 6))
    im = ax.imshow(V.to_numpy(float), aspect="auto", cmap="coolwarm", vmin=-7.5, vmax=6.5, interpolation="nearest",
                   extent=(0.5, nd + 0.5, len(V) - 0.5, -0.5))
    for i, (sv, row) in enumerate(V.iterrows()):
        vals = row.dropna()
        if len(vals):
            ax.text(nd + 3, i, f"k = {' '.join(str(int(x)) for x in sorted(set(vals)))}", va="center", fontsize=7)
    ax.set_yticks(range(len(V)))
    ax.set_yticklabels(V.index, fontsize=7)
    ax.set_xlim(0.5, nd + 40)
    ms = [date(job.o.year, m, 1).timetuple().tm_yday for m in range(1, 13)]
    ax.set_xticks(ms)
    ax.set_xticklabels([date(job.o.year, m, 1).strftime("%b") for m in range(1, 13)], fontsize=8)
    ax.set_xlabel("day of year")
    fig.colorbar(im, ax=ax, label="frequency channel k", pad=0.01)
    ax.set_title(f"FG4 - GLONASS frequency channel per slot, {job.o.year} (blank = no broadcast record that day)",
                 fontsize=10)
    job.save_fig(fig, "FG4", "glonass_channels")


# =========================================================================================== L1.4 satellite identity
def _sinex_blocks(text: str) -> dict:
    blocks, cur, lines = {}, None, []
    for ln in text.splitlines():
        if ln.startswith("+"):
            cur, lines = ln[1:].strip(), []
        elif ln.startswith("-") and cur:
            blocks[cur] = lines
            cur = None
        elif cur and ln and not ln.startswith("*"):
            lines.append(ln)
    return blocks


def _ydoy(s: str) -> pd.Timestamp:
    y, d, sec = s.split(":")
    if int(y) == 0:
        return pd.Timestamp.max
    return pd.Timestamp(int(y), 1, 1) + pd.Timedelta(days=int(d) - 1, seconds=int(sec))


def _k_days(f: Path) -> dict:
    """{slot: {k: 'DOY ranges'}} from the layer-1 table of the broadcast channel per day."""
    try:
        K = pd.read_csv(f, index_col=0)
    except (OSError, ValueError):
        return {}
    out = {}
    for sv, row in K.iterrows():
        g: dict = {}
        for d, v in row.dropna().items():
            try:
                g.setdefault(int(float(str(v).split("/")[0])), []).append(int(d))
            except ValueError:
                pass
        out[str(sv)] = {k: _ranges(sorted(v)) for k, v in g.items()}
    return out


def identity(job: Job) -> dict:
    y = job.o.year
    meta = find_metadata(job.o.data_root, [job.out.parent])
    status = "found in the data folder" if meta else ""
    if meta is None and job.o.online:
        dest = job.out.parent / "igs_satellite_metadata.snx"
        try:
            req = urllib.request.Request(META_URL, headers={"User-Agent": "VTEC-Studio (GNSS research software)"})
            with _net_open(req, timeout=30) as r:
                data = r.read()
            if b"+SATELLITE/IDENTIFIER" in data:
                dest.write_bytes(data)
                meta, status = dest, "downloaded from IGS"
            else:
                status = "download did not return the SINEX file"
        except Exception as e:
            from . import net
            net.failed("IGS satellite metadata for L1.4 (files.igs.org)", e)
            status = f"download failed ({net.why(e)})"
    if meta is None:
        info = {"status": "not available", "why": f"IGS satellite metadata not found ({status or 'offline'}): save "
                f"{META_URL} into the data folder (any sub-folder) and run L1.4 again"}
        job.say("L1.4 satellite identity: " + info["why"])
        job.done("L1.4", info)
        return info
    sig = _sig(PART_CODE["L1.4"], y, _files_sig([meta]), _files_sig([job.tab / f"L1_3_glonass_k_by_slot_{y}.csv"]))
    f_out = job.tab / f"L1_4_prn_svn_block_{y}.csv"
    if not job.o.force and job.part("L1.4").get("sig") == sig and f_out.exists():
        job.say(f"L1.4 satellite identity: unchanged - reused (made {job.part('L1.4').get('time')} by {job.part('L1.4').get('made_by', 'an earlier version')})")
        return job.part("L1.4")
    B = _sinex_blocks(Path(meta).read_text(errors="replace"))
    ident = pd.DataFrame([{"svn": l.split()[0], "cospar": l.split()[1], "block": l.split()[3],
                           "comment": " ".join(l.split()[4:])} for l in B.get("SATELLITE/IDENTIFIER", [])
                          if len(l.split()) >= 4])
    prn = pd.DataFrame([{"svn": l.split()[0], "from": _ydoy(l.split()[1]), "to": _ydoy(l.split()[2]), "prn": l.split()[3]}
                        for l in B.get("SATELLITE/PRN", []) if len(l.split()) >= 4])
    chn = pd.DataFrame([{"svn": l.split()[0], "from": _ydoy(l.split()[1]), "to": _ydoy(l.split()[2]),
                         "k_meta": int(l.split()[3])} for l in B.get("SATELLITE/FREQUENCY_CHANNEL", [])
                        if len(l.split()) >= 4])
    if prn.empty or ident.empty:
        info = {"status": "not available", "why": f"{meta.name}: no SATELLITE/PRN or SATELLITE/IDENTIFIER block"}
        job.say("L1.4 satellite identity: " + info["why"])
        job.done("L1.4", info, sig)
        return info
    y0, y1 = pd.Timestamp(y, 1, 1), pd.Timestamp(y + 1, 1, 1)
    nd = 366 if y % 4 == 0 else 365
    P = prn[(prn["from"] < y1) & (prn["to"] > y0) & prn["prn"].str[0].isin(["G", "R", "E", "C"])].merge(
        ident, on="svn", how="left")
    P["from_doy"] = P["from"].map(lambda t: 1 if t < y0 else t.day_of_year)
    P["to_doy"] = P["to"].map(lambda t: nd if t >= y1 else t.day_of_year)
    if len(chn):
        c = chn[(chn["from"] < y1) & (chn["to"] > y0)]
        P["k_meta"] = P["svn"].map(c.groupby("svn")["k_meta"].agg(lambda x: " ".join(map(str, sorted(set(x))))))
    P = P.sort_values(["prn", "from_doy"])
    cols = ["prn", "svn", "block", "from_doy", "to_doy", "cospar", "comment"] + (["k_meta"] if "k_meta" in P else [])
    P[cols].to_csv(f_out, index=False)
    changed = P[P["prn"].duplicated(keep=False)][cols]
    changed.to_csv(job.tab / f"L1_4_prn_changes_{y}.csv", index=False)
    check = pd.DataFrame()
    fk = job.tab / f"L1_3_glonass_k_by_slot_{y}.csv"
    if fk.exists() and "k_meta" in P:
        kb = pd.read_csv(fk, dtype=str).fillna("")
        R = P[P.prn.str.startswith("R")].groupby("prn").k_meta.agg(lambda x: " ".join(sorted({v for v in x.dropna()})))
        check = kb.rename(columns={"sv": "prn", "k_values_of_year": "k_broadcast"})
        check["k_metadata"] = check.prn.map(R).fillna("")
        check["agree"] = [set(a.split()) == set(b.split()) if a and b else None
                          for a, b in zip(check.k_broadcast, check.k_metadata)]
        check.to_csv(job.tab / f"L1_4_glonass_k_check_{y}.csv", index=False)
    blocks = P[P.prn.str[0].isin(["G", "R"])].groupby("block").prn.nunique().to_dict()
    info = {"metadata": str(meta), "source": status, "assignments": int(len(P)), "prn_changes": int(len(changed)),
            "blocks": {k: int(v) for k, v in blocks.items()},
            "glonass_k_disagree": int((check.agree == False).sum()) if len(check) else None}  # noqa: E712
    job.say(f"L1.4 satellite identity {y}: {len(P)} PRN assignments ({status}); blocks / types (GPS, GLONASS): "
            + ", ".join(f"{k} {v}" for k, v in sorted(blocks.items())) +
            f"; PRNs that change satellite during the year {changed.prn.nunique() if len(changed) else 0}" +
            (f"; GLONASS channels metadata vs broadcast: {info['glonass_k_disagree']} slots disagree"
             if info["glonass_k_disagree"] is not None else ""))
    if len(check) and (check.agree == False).any():                                       # noqa: E712
        kd = _k_days(job.tab / f"L1_3_glonass_k_by_day_{y}.csv")
        for c_ in check[check.agree == False].itertuples():                               # noqa: E712
            odd = {k: v for k, v in kd.get(c_.prn, {}).items() if str(k) not in str(c_.k_metadata).split()}
            info.setdefault("glonass_k_episodes", {})[c_.prn] = {"metadata": c_.k_metadata, "broadcast": odd}
            job.say(f"   CHECK {c_.prn}: IGS metadata channel {c_.k_metadata}, broadcast "
                    + ", ".join(f"{k} on DOY {v}" for k, v in odd.items()) + " - Station check and VTEC products use the broadcast "
                    "value of each day; if you process these days, look at this satellite there (L2.6 offsets)")
    job.done("L1.4", info, sig)
    return info


# =========================================================================================== L1.5 satellite biases
def read_bias_sinex(path) -> pd.DataFrame:
    """Bias-SINEX (OSB / DSB) -> one row per bias: kind, prn, station, obs1, obs2, start, end, unit, value, std.
    Columns are located from the '*BIAS SVN_ PRN STATION__ OBS1 OBS2 ...' header line."""
    from . import legacy
    (dcbm,) = legacy.load("dcb")
    lines = dcbm.open_text(path).splitlines()
    hdr = next((l for l in lines if l.startswith("*BIAS")), None)
    starts = None
    if hdr:
        names = ["BIAS", "SVN", "PRN", "STATION", "OBS1", "OBS2", "BIAS_START", "BIAS_END", "UNIT", "VALUE", "STD"]
        toks = []
        i = 0
        for t in hdr.split():
            j = hdr.index(t, i)
            toks.append(j)
            i = j + len(t)
        if len(toks) >= 11:
            starts = dict(zip(names, toks[:11]))
    rows = []
    in_sol = False
    for ln in lines:
        if ln.startswith("+BIAS/SOLUTION"):
            in_sol = True
            continue
        if ln.startswith("-BIAS/SOLUTION"):
            break
        if not in_sol or ln.startswith("*") or not ln.strip():
            continue
        if starts:
            cut = lambda a, b: ln[starts[a]:starts[b]].strip() if b else ln[starts[a]:].strip()
            rec = {"kind": cut("BIAS", "SVN"), "svn": cut("SVN", "PRN"), "prn": cut("PRN", "STATION"),
                   "station": cut("STATION", "OBS1"), "obs1": cut("OBS1", "OBS2"), "obs2": cut("OBS2", "BIAS_START"),
                   "start": cut("BIAS_START", "BIAS_END"), "end": cut("BIAS_END", "UNIT"), "unit": cut("UNIT", "VALUE")}
            tail = ln[starts["UNIT"]:].split()[1:3]
        else:                                             # no header: whitespace split (satellite lines)
            p = ln.split()
            if len(p) < 9:
                continue
            rec = {"kind": p[0], "svn": p[1], "prn": p[2], "station": "", "obs1": p[3], "obs2": "", "start": p[4],
                   "end": p[5], "unit": p[6]}
            tail = p[7:9]
        try:
            vals = [float(x) for x in tail if _isfloat(x)]
            rec["value"], rec["std"] = vals[-2], vals[-1]
        except (IndexError, ValueError):
            continue
        rows.append(rec)
    return pd.DataFrame(rows, columns=["kind", "svn", "prn", "station", "obs1", "obs2", "start", "end", "unit",
                                       "value", "std"])


def _isfloat(x: str) -> bool:
    try:
        float(x)
        return True
    except ValueError:
        return False


def biases(job: Job, F: pd.DataFrame) -> dict:
    from . import legacy
    (dcbm,) = legacy.load("dcb")
    y = job.o.year
    M = F[F.kind.isin(["dcb_p1p2", "dcb_p1c1"]) & F.readable.astype(bool)]
    O = F[(F.kind == "bias_daily") & F.readable.astype(bool) & F.in_year.astype(bool)]
    sig = _sig(PART_CODE["L1.5"], _files_sig(M.path.tolist() + O.path.tolist() + [
        job.tab / f"L1_4_prn_svn_block_{y}.csv", job.tab / f"L1_6_gim_aux_dcb_{y}.csv.gz"]))
    f_m = job.tab / f"L1_5_satellite_dcb_monthly_{y}.csv"
    if not job.o.force and job.part("L1.5").get("sig") == sig and (f_m.exists() or (M.empty and O.empty)):
        job.say(f"L1.5 satellite biases: unchanged - reused (made {job.part('L1.5').get('time')} by {job.part('L1.5').get('made_by', 'an earlier version')})")
        return job.part("L1.5")
    out = {}
    rows = []
    for r in M.drop_duplicates(["kind", "month"]).itertuples():
        try:
            df, hdr = dcbm.read_code_dcb(r.path)
        except Exception as e:
            job.say(f"   unreadable DCB file {r.file}: {e}")
            continue
        rows.append(df.assign(type=hdr.get("type") or ("P1-P2" if r.kind == "dcb_p1p2" else "P1-C1"),
                              month=int(r.month), file=r.file))
    if rows:
        D = pd.concat(rows, ignore_index=True)
        D[D.kind == "sat"][["type", "month", "sys", "prn", "value_ns", "rms_ns", "file"]].sort_values(
            ["type", "prn", "month"]).to_csv(f_m, index=False)
        D[D.kind == "station"][["type", "month", "sys", "station", "value_ns", "rms_ns", "file"]].sort_values(
            ["type", "station", "month"]).to_csv(job.tab / f"L1_5_station_dcb_monthly_{y}.csv", index=False)
        out["monthly_files"] = int(len(rows))
        out["monthly_months"] = sorted(D.month.unique().tolist())
        out["monthly_stations"] = int(D[D.kind == "station"].station.nunique())
    daily = []
    ostations = []
    # one bias file per centre and day (the .gz copy of the same file is not read twice)
    O = O.assign(_gz=O.file.str.lower().str.endswith((".gz", ".z"))).sort_values(["doy", "_gz"]).drop_duplicates(
        ["centre", "doy"])
    for k, r in enumerate(O.itertuples()):
        job.progress(k / max(1, len(O)), f"daily biases {r.file}")
        try:
            B = read_bias_sinex(r.path)
        except Exception as e:
            job.say(f"   unreadable bias file {r.file}: {e}")
            continue
        B = B[(B.kind == "OSB") & B.obs1.str.startswith("C")]               # code biases (phase biases L.. skipped)
        sat = B[(B.prn.str.len() == 3) & (B.station == "")]                 # satellite biases
        piv = sat.pivot_table(index="prn", columns="obs1", values="value", aggfunc="first")
        dif = lambda a, b: (piv[a] - piv[b]) if a in piv and b in piv else pd.Series(np.nan, index=piv.index)
        isg = piv.index.str[0] == "G"
        dd = pd.DataFrame({"prn": piv.index, "doy": int(r.doy), "centre": r.centre,
                           # P1-P2 = OSB(P1) - OSB(P2); P1-C1 = OSB(P1) - OSB(C1)  (GPS P = C?W, GLONASS P = C?P)
                           "p1p2_ns": np.where(isg, dif("C1W", "C2W"), dif("C1P", "C2P")).round(4),
                           "p1c1_ns": np.where(isg, dif("C1W", "C1C"), dif("C1P", "C1C")).round(4)})
        daily.append(dd[dd.p1p2_ns.notna() | dd.p1c1_ns.notna()])
        st = B[B.station != ""]
        if len(st):
            # CODE: receiver biases per system (PRN field = system letter); GLONASS per receiver-satellite pair.
            # C1 and C2 biases of a receiver are equal in these files (the receiver DCB is not in the OSB product).
            ostations.append(pd.DataFrame({"doy": int(r.doy), "station": st.station, "sys": st.svn.str[:1],
                                           "prn": st.prn, "obs": st.obs1, "osb_ns": st.value}))
    nglo = 0
    if daily:
        Dd = pd.concat(daily, ignore_index=True)
        Dd.to_csv(job.tab / f"L1_5_satellite_dcb_daily_osb_{y}.csv", index=False)
        out["daily_files"] = int(len(O))
        out["daily_days"] = int(Dd.doy.nunique())
        nglo = int(Dd.prn.str.startswith("R").sum())
    if ostations:
        So = pd.concat(ostations, ignore_index=True)
        So.to_csv(job.tab / f"L1_5_station_osb_daily_{y}.csv.gz", index=False, compression={"method": "gzip",
                                                                                              "compresslevel": 3})
        out["daily_stations"] = int(So.station.nunique())
        w = So.pivot_table(index=["doy", "station", "sys", "prn"], columns="obs", values="osb_ns", aggfunc="first")
        pairs = [("C1W", "C2W"), ("C1P", "C2P")]
        eq = [float((w[a] - w[b]).abs().max()) for a, b in pairs if a in w and b in w]
        out["station_osb_c1_minus_c2_max_ns"] = round(max(eq), 4) if eq else None
    if out.get("daily_files") and not nglo:
        out["note_glonass"] = ("the daily OSB files have no satellite-only GLONASS code biases (GLONASS is given per "
                               "receiver-satellite pair): the daily GLONASS satellite DCB comes from the GIM AUX block")
    # daily satellite and station P1-P2 DCB of the GIM AUX block (L1.6), the source of the receiver DCB
    fa = job.tab / f"L1_6_gim_aux_dcb_{y}.csv.gz"
    if fa.exists():
        A = pd.read_csv(fa, dtype={"prn": str, "station": str})
        A[A.kind == "station"][["centre", "doy", "sys", "station", "bias_ns", "rms_ns"]].to_csv(
            job.tab / f"L1_5_station_dcb_daily_gim_{y}.csv.gz", index=False,
            compression={"method": "gzip", "compresslevel": 3})
        out["gim_aux_stations"] = int(A[A.kind == "station"].station.nunique())
    cmp_ = _dcb_compare(job)
    if cmp_:
        out.update(cmp_)
    if not rows and not daily:
        out = {"status": "not available", "why": "no CODE monthly DCB and no daily OSB files of this year in the folder"}
        job.say("L1.5 satellite biases: " + out["why"])
    else:
        job.say(f"L1.5 satellite biases {y}: monthly DCB files {out.get('monthly_files', 0)} (months "
                f"{_ranges(out.get('monthly_months', []))}, {out.get('monthly_stations', 0)} stations); daily OSB "
                f"files {out.get('daily_files', 0)} ({out.get('daily_days', 0)} days)"
                + (f"; station biases in the OSB files: {out['daily_stations']} stations, C1 = C2 for each receiver "
                   f"(max |C1-C2| {out.get('station_osb_c1_minus_c2_max_ns')} ns) - receiver DCB from the GIM AUX "
                   f"block ({out.get('gim_aux_stations', 0)} stations)" if out.get("daily_stations") else "")
                + (f"; {out['note_glonass']}" if out.get("note_glonass") else ""))
        if cmp_.get("blocks_osb_minus_monthly_ns"):
            job.say("   daily OSB - monthly DCB by GPS block (ns): " + ", ".join(
                f"{k} {v:+.2f}" for k, v in cmp_["blocks_osb_minus_monthly_ns"].items()))
        _fig_dcb(job)
    job.done("L1.5", out, sig)
    return out


def _dcb_compare(job: Job) -> dict:
    """Per satellite and month: CODE monthly P1-P2, mean of the daily OSB-derived and of the GIM AUX values, and
    the differences by GPS block / GLONASS type (L1.4). -> summary for the manifest."""
    y = job.o.year
    fm = job.tab / f"L1_5_satellite_dcb_monthly_{y}.csv"
    if not fm.exists():
        return {}
    M = pd.read_csv(fm)
    M = M[M.type == "P1-P2"][["prn", "month", "value_ns"]].rename(columns={"value_ns": "monthly"})
    parts = [M.set_index(["prn", "month"])]
    to_month = lambda d: d.map(lambda x: (date(y, 1, 1) + timedelta(days=int(x) - 1)).month)
    fd = job.tab / f"L1_5_satellite_dcb_daily_osb_{y}.csv"
    if fd.exists():
        D = pd.read_csv(fd)
        D["month"] = to_month(D.doy)
        parts.append(D.groupby(["prn", "month"]).p1p2_ns.mean().rename("osb_mean"))
    fa = job.tab / f"L1_6_gim_aux_dcb_{y}.csv.gz"
    if fa.exists():
        A = pd.read_csv(fa, dtype={"prn": str})
        A = A[A.kind == "sat"].copy()
        A["month"] = to_month(A.doy)
        parts.append(A.groupby(["prn", "month"]).bias_ns.mean().rename("gim_aux_mean"))
    C = pd.concat(parts, axis=1).reset_index()
    fb = job.tab / f"L1_4_prn_svn_block_{y}.csv"
    if fb.exists():
        Bk = pd.read_csv(fb)
        def blk(prn, month):
            d = date(y, int(month), 15).timetuple().tm_yday
            b = Bk[(Bk.prn == prn) & (Bk.from_doy <= d) & (Bk.to_doy >= d)]
            return b.block.iloc[-1] if len(b) else ""
        C["block"] = [blk(p, m) for p, m in zip(C.prn, C.month)]
    for c in ("osb_mean", "gim_aux_mean"):
        if c in C:
            C[c.replace("_mean", "") + "_minus_monthly"] = (C[c] - C.monthly).round(3)
    C.round(3).to_csv(job.tab / f"L1_5_dcb_compare_{y}.csv", index=False)
    out = {}
    if "osb_minus_monthly" in C and "block" in C:
        g = C[C.prn.str.startswith("G")].groupby("block").osb_minus_monthly.median().dropna()
        out["blocks_osb_minus_monthly_ns"] = {k: round(float(v), 2) for k, v in g.items() if k}
    return out


def _fig_dcb(job: Job) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    y = job.o.year
    fm = job.tab / f"L1_5_satellite_dcb_monthly_{y}.csv"
    fd = job.tab / f"L1_5_satellite_dcb_daily_osb_{y}.csv"
    fa = job.tab / f"L1_6_gim_aux_dcb_{y}.csv.gz"
    Mm = pd.read_csv(fm) if fm.exists() else pd.DataFrame()
    Dd = pd.read_csv(fd) if fd.exists() else pd.DataFrame()
    Ax = pd.read_csv(fa) if fa.exists() else pd.DataFrame()
    if Mm.empty and Dd.empty and Ax.empty:
        return
    fc = job.tab / f"L1_5_dcb_compare_{y}.csv"
    Cm = pd.read_csv(fc) if fc.exists() else pd.DataFrame()
    third = len(Cm) and ("osb_minus_monthly" in Cm or "gim_aux_minus_monthly" in Cm)
    fig = plt.figure(figsize=(12, 11 if third else 8))
    gsp = fig.add_gridspec(3 if third else 2, 1, height_ratios=[1, 1, 0.8] if third else [1, 1], hspace=0.35)
    axs = [fig.add_subplot(gsp[0])]
    axs.append(fig.add_subplot(gsp[1], sharex=axs[0]))
    cmap = plt.get_cmap("tab20")
    for ax, s_, name in ((axs[0], "G", "GPS"), (axs[1], "R", "GLONASS")):
        allp = set()
        for T in (Mm, Dd):
            if len(T):
                allp |= set(T.prn.dropna().astype(str))
        if len(Ax):
            allp |= set(Ax[Ax.kind == "sat"].prn.dropna().astype(str))
        prns = sorted(p for p in allp if p.startswith(s_))
        col = {p: cmap(i % 20) for i, p in enumerate(prns)}
        for p in prns:
            if len(Dd):
                d = Dd[Dd.prn == p]
                ax.plot(d.doy, d.p1p2_ns, "o", ms=2.5, color=col[p])
            if len(Mm):
                m = Mm[(Mm.prn == p) & (Mm.type == "P1-P2")].sort_values("month")
                if len(m):
                    x0 = [date(y, int(mm), 1).timetuple().tm_yday for mm in m.month]
                    x1 = [(date(y, int(mm) % 12 + 1, 1) - timedelta(days=1)).timetuple().tm_yday if mm < 12 else
                          (366 if y % 4 == 0 else 365) for mm in m.month]
                    ax.hlines(m.value_ns, x0, x1, colors=[col[p]], lw=1.6)
            if len(Ax):
                q = Ax[(Ax.kind == "sat") & (Ax.prn.astype(str) == p)]
                if len(q):
                    ax.plot(q.doy, q.bias_ns, "x", ms=2.5, mew=0.6, color=col[p], alpha=0.8)
        ax.set_ylabel("P1-P2 DCB (ns)")
        ax.set_xlim(0.5, (366 if y % 4 == 0 else 365) + 0.5)
        ax.set_title(f"{name}: lines = CODE monthly DCB, dots = daily OSB (C1-C2), crosses = daily GIM AUX block "
                     "(one colour per satellite)", fontsize=9)
        ax.grid(alpha=0.3)
    axs[1].set_xlabel("day of year")
    if third:
        ax = fig.add_subplot(gsp[2])
        col_ = "osb_minus_monthly" if "osb_minus_monthly" in Cm else "gim_aux_minus_monthly"
        g = Cm[Cm.prn.str.startswith("G")].groupby("prn").agg(d=(col_, "median"), block=("block", "last")) \
            if "block" in Cm else Cm[Cm.prn.str.startswith("G")].groupby("prn").agg(d=(col_, "median"))
        blocks = sorted(g["block"].fillna("").unique()) if "block" in g else [""]
        bcol = {b: plt.get_cmap("Set1")(i % 9) for i, b in enumerate(blocks)}
        ax.bar(g.index, g.d, color=[bcol[b] for b in (g["block"].fillna("") if "block" in g else [""] * len(g))])
        from matplotlib.patches import Patch
        ax.axhline(0, c="k", lw=0.6)
        ax.legend(handles=[Patch(color=bcol[b], label=b or "block unknown") for b in blocks], fontsize=7, ncol=6)
        ax.tick_params(axis="x", labelsize=6, rotation=90)
        ax.set_ylabel("ns")
        ax.set_title(f"GPS: median over the year of ({'daily OSB' if col_ == 'osb_minus_monthly' else 'GIM AUX'} "
                     "- CODE monthly) P1-P2 per satellite, coloured by block (L1.4)", fontsize=9)
        ax.grid(alpha=0.3, axis="y")
    fig.suptitle(f"FG5 - satellite P1-P2 differential code biases, {y}", fontsize=10)
    job.save_fig(fig, "FG5", "satellite_dcb")


# =========================================================================================== L1.6 GIM index
def gim_index(job: Job, F: pd.DataFrame) -> dict:
    from . import legacy
    (ionex,) = legacy.load("ionex")
    y = job.o.year
    Gf = F[(F.kind == "gim") & F.readable.astype(bool) & F.in_year.astype(bool)].copy()
    if Gf.empty:
        info = {"status": "not available", "why": "no IONEX file of this year in the folder"}
        job.say("L1.6 GIM index: " + info["why"])
        job.done("L1.6", info)
        return info
    Gf = Gf.sort_values(["centre", "doy", "file"]).drop_duplicates(["centre", "doy"])
    f_idx = job.tab / f"L1_6_gim_index_{y}.csv"
    old = pd.read_csv(f_idx) if f_idx.exists() and not job.o.force else pd.DataFrame()
    done = set(zip(old.centre, old.doy, old.file)) if len(old) else set()
    f_aux = job.tab / f"L1_6_gim_aux_dcb_{y}.csv.gz"
    aux_old = pd.read_csv(f_aux) if f_aux.exists() and len(old) else pd.DataFrame()
    rows, aux = [], []
    todo = [r for r in Gf.itertuples() if (r.centre, r.doy, r.file) not in done]
    for k, r in enumerate(todo):
        job.progress(k / max(1, len(todo)), f"GIM {r.centre} DOY {int(r.doy):03d}")
        try:
            ix = ionex.read_ionex(r.path)
        except Exception as e:
            rows.append({"centre": r.centre, "doy": int(r.doy), "file": r.file, "folder": r.folder, "ok": False,
                         "error": f"{type(e).__name__}: {e}"})
            continue
        tec, rms, lat = ix["tec"], ix["rms"], ix["lat"]
        w = np.cos(np.radians(lat))[None, :, None] * np.ones_like(tec)
        okm = np.isfinite(tec)
        gm = float(np.nansum(tec * w) / np.nansum(w * okm)) if okm.any() else np.nan
        okr = np.isfinite(rms)
        gr = float(np.nansum(rms * w) / np.nansum(w * okr)) if okr.any() and ix["n_rms_maps"] else np.nan
        tt = ix["t"]
        dcb = ix["dcb"]
        rows.append({"centre": r.centre, "doy": int(r.doy), "file": r.file, "folder": r.folder, "ok": True,
                     "maps": int(len(tt)), "interval_s": float(np.median(np.diff(tt))) if len(tt) > 1 else np.nan,
                     "mapping": ix["mapping"], "hgt_km": ix["hgt"], "grid": f"{ix['lat'][1] - ix['lat'][0]:g} x "
                     f"{ix['lon'][1] - ix['lon'][0]:g}" if len(ix["lat"]) > 1 and len(ix["lon"]) > 1 else "",
                     "global_mean_tec": round(gm, 2), "max_tec": round(float(np.nanmax(tec)), 1) if okm.any() else np.nan,
                     "global_mean_rms": round(gr, 2) if np.isfinite(gr) else np.nan,
                     "n_sat_dcb": int((dcb.kind == "sat").sum()) if len(dcb) else 0,
                     "n_station_dcb": int((dcb.kind == "station").sum()) if len(dcb) else 0, "error": ""})
        if len(dcb):
            aux.append(dcb.assign(centre=r.centre, doy=int(r.doy)))
    I = pd.concat([old, pd.DataFrame(rows)], ignore_index=True) if len(old) else pd.DataFrame(rows)
    I = I.sort_values(["centre", "doy"]).drop_duplicates(["centre", "doy"], keep="last")
    I.to_csv(f_idx, index=False)
    if aux or len(aux_old):
        A = pd.concat(([aux_old] if len(aux_old) else []) + aux, ignore_index=True)
        A = A.drop_duplicates(["centre", "doy", "kind", "prn", "station", "sys"], keep="last")
        A.to_csv(f_aux, index=False, compression={"method": "gzip", "compresslevel": 3})
    # centres and their folders (a folder that holds only one centre's files can be given to the validation cell)
    cent = {}
    for c, g in Gf.groupby("centre"):
        fol = sorted(g.folder.unique())
        excl = [f for f in fol if set(Gf[Gf.folder == f].centre) == {c}]
        cent[c] = {"days": int(g.doy.nunique()), "folders": fol, "folders_only_this_centre": excl}
    (job.tab / f"L1_6_gim_centres_{y}.json").write_text(json.dumps(cent, indent=1), encoding="utf-8")
    bad = I[I.ok == False] if "ok" in I else pd.DataFrame()  # noqa: E712
    _fig_gim(job, I)
    if aux:
        _fig_dcb(job)
    info = {"centres": {c: v["days"] for c, v in cent.items()}, "unreadable": int(len(bad)),
            "read_now": len(todo), "station_dcbs_in_aux": int(I.n_station_dcb.max()) if "n_station_dcb" in I else 0}
    job.say(f"L1.6 GIM index {y}: " + ", ".join(f"{c} {v['days']} days" for c, v in cent.items()) +
            f"; read now {len(todo)} files (others from the index)" + (f"; unreadable {len(bad)}" if len(bad) else "") +
            (f"; IONEX AUX blocks list up to {info['station_dcbs_in_aux']} station DCBs" if info["station_dcbs_in_aux"]
             else ""))
    job.done("L1.6", info, _sig(PART_CODE["L1.6"], _files_sig(Gf.path.tolist())))
    return info


def _fig_gim(job: Job, I: pd.DataFrame) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    I = I[I.ok == True] if "ok" in I else I  # noqa: E712
    if I.empty:
        return
    fig, axs = plt.subplots(2, 1, figsize=(12, 6.5), sharex=True)
    for c, g in I.groupby("centre"):
        g = g.sort_values("doy")
        axs[0].plot(g.doy, g.global_mean_tec, ".-", ms=2, lw=0.8, label=f"{c} ({len(g)} days)")
        if g.global_mean_rms.notna().any():
            axs[1].plot(g.doy, g.global_mean_rms, ".-", ms=2, lw=0.8, label=c)
    axs[0].set_ylabel("global mean TEC (TECU)")
    axs[1].set_ylabel("global mean RMS (TECU)")
    axs[1].set_xlabel("day of year")
    axs[0].legend(fontsize=8, ncol=4)
    for ax in axs:
        ax.grid(alpha=0.3)
    fig.suptitle(f"FG6 - global ionosphere maps of {job.o.year}: daily area-weighted mean of all maps per centre",
                 fontsize=10)
    job.save_fig(fig, "FG6", "gim_global_mean")


# =========================================================================================== L1.7 report
def report(job: Job) -> Path:
    from . import __version__, figio
    y = job.o.year
    P = job.mf["parts"]
    e = html.escape
    h = ["<!DOCTYPE html><html><head><meta charset='utf-8'><title>Global products " + str(y) + "</title><style>"
         "body{font-family:Segoe UI,Arial,sans-serif;margin:28px;color:#222;max-width:1250px}h1,h2{color:#1e5a8a}"
         "h2{border-bottom:1px solid #ccd;padding-bottom:3px;margin-top:28px}table{border-collapse:collapse;font-size:12px;"
         "margin:6px 0}td,th{border:1px solid #dde;padding:3px 7px;text-align:left}th{background:#eef3f8}"
         ".ok{color:#1f8a70;font-weight:600}.na{color:#c77700;font-weight:600}img{max-width:100%;border:1px solid #eee}"
         ".sub{color:#666}</style></head><body>",
         f"<h1>2 · Global data - global products of {y}</h1><div class='sub'>VTEC Studio v{__version__} · {datetime.now():%Y-%m-%d %H:%M}"
         f" · data folder <code>{e(job.o.data_root)}</code> · results <code>{e(str(job.out))}</code></div>",
         "<p>Independent of any station or receiver: made once per year and used by every station.</p>",
         "<h2>Parts</h2><table><tr><th>Part</th><th>Title</th><th>Status</th><th>When</th><th>Key numbers</th></tr>"]
    for pid, title, _ in PARTS[:-1]:
        p = P.get(pid, {})
        st = p.get("status", "not run")
        nums = {k: v for k, v in p.items() if k not in ("status", "sig", "time", "why", "unreadable", "made_by") and not
                isinstance(v, (list, dict))}
        h.append(f"<tr><td>{pid}</td><td>{e(title)}</td><td class='{'ok' if st == 'ok' else 'na'}'>{e(st)}</td>"
                 f"<td>{e(p.get('time', ''))} {e(p.get('made_by', ''))}</td><td>{e(p.get('why', '') or ', '.join(f'{k}: {v}' for k, v in nums.items()))}"
                 "</td></tr>")
    h.append("</table>")
    sections = [("L1.1", [f"L1_1_calendar_{y}.csv"], "FG1"), ("L1.2", [f"../nav/nav_rejected_{y}.csv"], "FG2"),
                ("L1.3", [f"L1_3_satellite_summary_{y}.csv", f"L1_3_glonass_k_changes_{y}.csv"], "FG3"),
                ("L1.4", [f"L1_4_prn_changes_{y}.csv", f"L1_4_glonass_k_check_{y}.csv"], None),
                ("L1.5", [f"L1_5_satellite_dcb_monthly_{y}.csv"], "FG5"), ("L1.6", [f"L1_6_gim_index_{y}.csv"], "FG6")]
    for pid, tabs, fid in sections:
        title = dict((a, b) for a, b, _ in PARTS)[pid]
        h.append(f"<h2>{pid} {e(title)}</h2>")
        p = P.get(pid, {})
        if p.get("why"):
            h.append(f"<p class='na'>{e(p['why'])}</p>")
        for t in tabs:
            f = (job.tab / t).resolve()
            if f.exists():
                try:
                    T = pd.read_csv(f)
                    h.append(f"<div class='sub'>{e(f.name)} ({len(T)} rows{', first 40 shown' if len(T) > 40 else ''})</div>")
                    h.append(T.head(40).to_html(index=False, border=0, na_rep=""))
                except Exception:
                    pass
        for fig in ([x for x in figio.previews(job.fig, fid)] if fid else []):
            h.append(f"<p><img src='FIGURES/{e(fig.name)}'></p>")
        if pid == "L1.3":
            for fig in figio.previews(job.fig, "FG4"):
                h.append(f"<p><img src='FIGURES/{e(fig.name)}'></p>")
    h.append("<h2>Files</h2><ul>" + "".join(f"<li><code>{e(str(p.relative_to(job.out)))}</code></li>" for p in
                                             sorted(job.out.rglob("*")) if p.is_file() and p.suffix != ".html") + "</ul>")
    h.append("<h2>Log</h2><pre style='font-size:11px;background:#f6f8fa;padding:10px'>" + e("\n".join(job.lines)) +
             "</pre></body></html>")
    f = job.out / f"global_{y}_report.html"
    f.write_text("".join(h), encoding="utf-8")
    job.done("L1.7", {"report": str(f)})
    return f


# =========================================================================================== run
def run(o: GOptions, say=None, progress=None, cancel=None) -> dict:
    import os
    from . import provenance
    os.environ["VTEC_RESULTS_ROOT"] = str(o.results)
    provenance.reset()
    """Runs the chosen parts of layer 1 for one year; returns the manifest."""
    job = Job(o, say, progress, cancel)
    t0 = time.time()
    job.say(f"2 · Global data - global products of {o.year}: data folder {o.data_root}; results {job.out}")
    want = set(o.parts)
    F = inventory(job)                                  # every part needs the file list
    steps = [("L1.2", lambda: nav_tables(job, F)), ("L1.3", lambda: catalogue(job)), ("L1.4", lambda: identity(job)),
             ("L1.6", lambda: gim_index(job, F)), ("L1.5", lambda: biases(job, F))]
    for pid, fn in steps:
        if pid not in want:
            continue
        try:
            fn()
        except Cancelled:
            job.say("cancelled")
            job.write_manifest()
            raise
        except Exception as e:
            job.say(f"{pid} failed: {type(e).__name__}: {e}")
            job.done(pid, {"status": "failed", "why": f"{type(e).__name__}: {e}"})
    from . import net
    lost = net.take()
    if lost:
        job.mf["internet_failed"] = lost
        job.say(net.message(lost))
    job.mf["seconds"] = round(time.time() - t0, 1)
    rep = report(job)
    job.say(f"Global data done in {time.time() - t0:.0f} s - report {rep}")
    rep.write_text(rep.read_text(encoding="utf-8").replace("</pre></body>", "\n" + html.escape(job.lines[-1]) + "</pre></body>"),
                   encoding="utf-8")
    job.write_manifest()
    try:                                               # problems / errors / skipped + score
        from . import runcheck
        chk = runcheck.global_(job.mf)
        (job.out / "summary.json").write_text(json.dumps(chk, indent=1, default=str), encoding="utf-8")
        box = runcheck.box_text(chk, str(o.year))
        if job.log_file is not None:
            with open(job.log_file, "a", encoding="utf-8") as fh:
                fh.write(box + "\n")
        if job.say_:
            for ln in box.splitlines():
                job.say_(ln)
        h = rep.read_text(encoding="utf-8")
        i = h.find("</h1>")
        if i >= 0:
            rep.write_text(h[:i + 5] + runcheck.box_html(chk, str(o.year)) + h[i + 5:], encoding="utf-8")
    except Exception as e:                             # noqa: BLE001 - never spoil the run
        job.say(f"summary not made: {type(e).__name__}: {e}")
    return job.mf


def status(results, year: int) -> dict:
    """Manifest of a year (empty when layer 1 has not run)."""
    try:
        return json.loads((root(results, year) / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


MANDATORY = ("L1.1", "L1.2")                 # what 3 · Station check and 4 · VTEC products need from this step


def _doy_set(txt) -> set:
    """'1-3, 7' -> {1, 2, 3, 7}"""
    out = set()
    for part in str(txt or "").replace(";", ",").split(","):
        part = part.strip()
        if not part or part.lower() == "nan":
            continue
        a, _, b = part.partition("-")
        try:
            out.update(range(int(a), int(b or a) + 1))
        except ValueError:
            continue
    return out


def reuse_check(results, year: int, data_root: str = "", doys=()) -> dict:
    """v0.22.2: is 2 · Global data of this year already made, so that a new station of the same year needs no run?
    Global data depends only on the year (satellites, orbits, CODE biases, GIM index) - never on the station.
    Returns {exists, ok, time, folder, same_folder, parts_ok, parts, bad, missing (item -> DOYs of the project days
    without that file), verdict 'reuse' | 'run' | 'none', why}."""
    mf = status(results, year)
    out = {"exists": bool(mf), "ok": False, "time": "", "folder": "", "same_folder": True, "parts_ok": 0, "parts": 0,
           "bad": [], "missing": {}, "verdict": "none", "why": "not made yet for this year"}
    if not mf:
        return out
    parts = {k: v for k, v in mf.get("parts", {}).items() if isinstance(v, dict) and "status" in v}
    good = {k for k, v in parts.items() if v.get("status") in ("ok", "reused")}
    out.update(parts=len(parts), parts_ok=len(good), bad=sorted(set(parts) - good),
               time=max((str(v.get("time", "")) for v in parts.values()), default=""),
               folder=str((mf.get("options") or {}).get("data_root") or ""))
    if data_root and out["folder"]:
        try:
            out["same_folder"] = Path(data_root).resolve() == Path(out["folder"]).resolve()
        except OSError:
            out["same_folder"] = str(data_root).rstrip("\\/").lower() == out["folder"].rstrip("\\/").lower()
    cal = root(results, year) / "tables" / f"L1_1_calendar_{year}.csv"
    want = {int(d) for d in doys or ()}
    if want and cal.exists():
        try:
            C = pd.read_csv(cal)
            for r in C.itertuples():
                if str(r.item) in ("GPS navigation", "GLONASS navigation") or str(r.item).startswith("GIM "):
                    miss = sorted(want & _doy_set(r.missing_doys))
                    if miss:
                        out["missing"][str(r.item)] = _ranges(miss)
        except (OSError, ValueError, AttributeError):
            pass
    nav_ok = all(m in good for m in MANDATORY)
    out["ok"] = nav_ok and (root(results, year) / f"global_{year}_report.html").exists()
    if not out["ok"]:
        out.update(verdict="run", why="the mandatory parts (" + ", ".join(m for m in MANDATORY if m not in good) +
                   ") are not complete" if not nav_ok else "the report of the year is missing")
    elif "GPS navigation" in out["missing"]:
        out.update(verdict="run", why=f"GPS navigation is missing for DOY {out['missing']['GPS navigation']} of this "
                                      "project's days - run again only if this data folder has those files")
    else:
        out.update(verdict="reuse", why="made for this year; it does not depend on the station")
    return out


def nav_dir(results, year: int) -> Path:
    return root(results, year) / "nav"


def _net_open(req, timeout=30):
    """Download with certificate checks that work on a fresh Windows (net.urlopen, v0.22.2)."""
    from . import net
    return net.urlopen(req, timeout=timeout)
