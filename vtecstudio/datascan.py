"""Scan the chosen data folder (and only it, with all its sub-folders) for the files related to a station:
observation files of the station, broadcast navigation, GIM (IONEX), differential code biases (monthly and daily),
orbit / clock products. Every RINEX 2 short name and RINEX 3 / IGS long name, compressed or not (.gz .Z .zip .bz2,
Hatanaka .d / .crx), is recognised from its NAME (files are not opened), so a folder of a whole year scans in seconds.

scan(root, site) -> Scan: per category the files, days covered, gaps, formats and folders; folder_choices() gives,
for each data item of the station profile, the folder where the files are (a {yyyy} template when they are in one
folder per year), so the data check and the processing find them.
"""
from __future__ import annotations

import os
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

COMP = r"(?:\.(?:gz|z|zip|bz2|7z))?"
R2 = re.compile(rf"^([a-z0-9]{{4}})(\d{{3}})([0-9a-x])\.(\d{{2}})([a-z])({COMP})$", re.I)
R3 = re.compile(rf"^([A-Z0-9]{{4}})(\d{{2}}[A-Z]{{3}})_([RSU])_(\d{{4}})(\d{{3}})(\d{{4}})_(\d{{2}}[A-Z])"
                rf"(?:_(\d{{2}}[A-Z]))?_([A-Z]{{2}})\.(rnx|crx)({COMP})$", re.I)
PROD = re.compile(rf"^([A-Z0-9]{{3}})(\d)([A-Z]{{3}})([A-Z]{{3}})_(\d{{4}})(\d{{3}})(\d{{4}})_(\d{{2}}[A-Z])_(\d{{2}}[A-Z])"
                  rf"_([A-Z]{{3}})\.([A-Z0-9]{{3}})({COMP})$", re.I)
DCBM = re.compile(rf"^(P1P2|P1C1|P2C2)(\d{{2}})(\d{{2}})(_ALL|_RINEX|_GPS)?\.DCB({COMP})$", re.I)
SP3S = re.compile(rf"^([a-z]{{3}})(\d{{4}})([0-7])\.(sp3|eph|clk|clk_30s|erp)({COMP})$", re.I)
GPS0 = date(1980, 1, 6)

LABELS = {
    "obs": "Observation files of the station (RINEX)",
    "obs_other": "Observation files of other stations",
    "nav_gps": "GPS broadcast navigation",
    "nav_glo": "GLONASS broadcast navigation",
    "nav_mixed": "Mixed broadcast navigation (all systems, RINEX 3)",
    "nav_other": "Other navigation (Galileo, BeiDou, QZSS, SBAS ...)",
    "gim": "Global ionosphere maps (IONEX)",
    "dcb_p1p2": "Monthly DCB P1-P2 (CODE)",
    "dcb_p1c1": "Monthly DCB P1-C1 (CODE)",
    "dcb_p2c2": "Monthly DCB P2-C2 (CODE)",
    "bias_daily": "Daily biases (DCB / OSB, Bias-SINEX)",
    "orbit_clock": "Precise orbits / clocks (SP3, CLK)",
    "met": "Meteorological files",
}
USED = {"obs": "used", "nav_gps": "used", "nav_glo": "used", "gim": "used (validation)", "dcb_p1p2": "optional",
        "dcb_p1c1": "optional", "nav_mixed": "used (GPS + GLONASS records)", "nav_other": "not needed (GPS + GLONASS)",
        "dcb_p2c2": "not needed", "bias_daily": "read by Global data (L1.5)", "orbit_clock": "not needed for TEC",
        "obs_other": "other stations", "met": "not needed"}
ITEM_OF = {"obs": "obs", "nav_gps": "nav_gps", "nav_glo": "nav_glo", "gim": "gim", "dcb_p1p2": "dcb_p1p2",
           "dcb_p1c1": "dcb_p1c1"}
NAV2 = {"n": "nav_gps", "g": "nav_glo", "p": "nav_mixed", "l": "nav_other", "q": "nav_other", "h": "nav_other",
        "f": "nav_other", "c": "nav_other"}


@dataclass
class Hit:
    cat: str
    path: Path
    day: date | None = None          # daily files
    month: tuple | None = None       # monthly files (year, month)
    station: str = ""
    fmt: str = ""
    centre: str = ""


def _yy(yy: str) -> int:
    y = int(yy)
    return 1900 + y if y >= 80 else 2000 + y


def _doy(y: int, d: int) -> date | None:
    try:
        return date(y, 1, 1) + timedelta(days=d - 1) if 1 <= d <= 366 and (d < 366 or y % 4 == 0) else None
    except ValueError:
        return None


def classify(name: str, site: str) -> Hit | None:
    site = site.upper()
    m = R2.match(name)
    if m:
        st, d, _, yy, t, comp = m.groups()
        t = t.lower()
        day = _doy(_yy(yy), int(d))
        fmt = f".{yy}{t}{comp}"
        if t in "od":
            return Hit("obs" if st.upper() == site else "obs_other", Path(name), day, None, st.upper(),
                       fmt + (" (Hatanaka)" if t == "d" else ""))
        if t in NAV2:
            return Hit(NAV2[t], Path(name), day, None, st.upper(), fmt)
        if t == "i":
            return Hit("gim", Path(name), day, None, "", fmt, st.upper()[:3])
        if t == "m":
            return Hit("met", Path(name), day, None, st.upper(), fmt)
        return None
    m = R3.match(name)
    if m:
        st, _, _, y, d, _, _, _, typ, ext, comp = m.groups()
        day = _doy(int(y), int(d))
        typ = typ.upper()
        fmt = f"RINEX 3 {typ}.{ext.lower()}{comp}"
        if typ.endswith("O"):
            return Hit("obs" if st.upper() == site else "obs_other", Path(name), day, None, st.upper(), fmt)
        if typ.endswith("N"):
            cat = {"GN": "nav_gps", "RN": "nav_glo", "MN": "nav_mixed"}.get(typ, "nav_other")
            return Hit(cat, Path(name), day, None, st.upper(), fmt)
        if typ.endswith("M"):
            return Hit("met", Path(name), day, None, st.upper(), fmt)
        return None
    m = PROD.match(name)
    if m:
        ac, _, _, _, y, d, _, _, _, cnt, ext, comp = m.groups()
        day = _doy(int(y), int(d))
        cnt = cnt.upper()
        fmt = f"{cnt}.{ext.upper()}{comp}"
        cat = {"GIM": "gim", "ORB": "orbit_clock", "CLK": "orbit_clock", "OSB": "bias_daily", "DCB": "bias_daily",
               "ABS": "bias_daily"}.get(cnt)
        return Hit(cat, Path(name), day, None, "", fmt, ac.upper()) if cat else None
    m = DCBM.match(name)
    if m:
        kind, yy, mm, suf, comp = m.groups()
        if 1 <= int(mm) <= 12:
            return Hit(f"dcb_{kind.lower()}", Path(name), None, (_yy(yy), int(mm)), "", f".DCB{comp}"
                       + (f" ({suf[1:]})" if suf else ""), "CODE")
        return None
    m = SP3S.match(name)
    if m:
        ac, wk, dw, ext, comp = m.groups()
        return Hit("orbit_clock", Path(name), GPS0 + timedelta(days=7 * int(wk) + int(dw)), None, "",
                   f".{ext.lower()}{comp}", ac.upper())
    return None


@dataclass
class Group:
    cat: str
    hits: list = field(default_factory=list)

    @property
    def label(self) -> str:
        return LABELS.get(self.cat, self.cat)

    @property
    def monthly(self) -> bool:
        return self.cat.startswith("dcb_p")

    def days(self) -> list[date]:
        return sorted({h.day for h in self.hits if h.day})

    def months(self) -> list[tuple]:
        return sorted({h.month for h in self.hits if h.month})

    def span(self) -> str:
        if self.monthly:
            ms = self.months()
            return f"{ms[0][0]}-{ms[0][1]:02d} to {ms[-1][0]}-{ms[-1][1]:02d}" if ms else ""
        ds = self.days()
        return f"{ds[0]:%Y-%m-%d} to {ds[-1]:%Y-%m-%d}" if ds else ""

    def coverage(self) -> str:
        """'2024: DOY 001-366' per year, or the months."""
        if self.monthly:
            by = defaultdict(list)
            for y, m in self.months():
                by[y].append(m)
            return "; ".join(f"{y}: months {_ranges(ms)}" for y, ms in sorted(by.items()))
        by = defaultdict(list)
        for d in self.days():
            by[d.year].append(d.timetuple().tm_yday)
        return "; ".join(f"{y}: DOY {_ranges(v, 3)}" for y, v in sorted(by.items()))

    def n_units(self) -> int:
        return len(self.months()) if self.monthly else len(self.days())

    def gaps(self) -> int:
        """Missing days (months) between the first and the last."""
        if self.monthly:
            ms = self.months()
            if not ms:
                return 0
            full = (ms[-1][0] - ms[0][0]) * 12 + ms[-1][1] - ms[0][1] + 1
            return full - len(ms)
        ds = self.days()
        return ((ds[-1] - ds[0]).days + 1 - len(ds)) if ds else 0

    def copies(self) -> int:
        """Files per day (month) at most - e.g. 2 when every day is there compressed and uncompressed."""
        c = Counter((h.month if self.monthly else h.day, h.station) for h in self.hits)
        return max(c.values()) if c else 0

    def example(self) -> str:
        return sorted(h.path.name for h in self.hits)[0] if self.hits else ""

    def formats(self) -> str:
        return ", ".join(f"{k} ({v})" for k, v in Counter(h.fmt for h in self.hits).most_common(4))

    def folders(self) -> list[tuple[Path, int]]:
        return Counter(h.path.parent for h in self.hits).most_common()

    def stations(self) -> str:
        c = Counter(h.station for h in self.hits if h.station)
        return ", ".join(f"{k} ({v})" for k, v in c.most_common(8)) + (" ..." if len(c) > 8 else "")

    def centres(self) -> str:
        c = Counter(h.centre for h in self.hits if h.centre)
        return ", ".join(f"{k} ({v})" for k, v in c.most_common(6))

    def size_mb(self) -> float:
        tot = 0
        for h in self.hits:
            try:
                tot += h.path.stat().st_size
            except OSError:
                pass
        return tot / 1e6


def _ranges(v: list[int], width: int = 0) -> str:
    v = sorted(set(v))
    out, i = [], 0
    while i < len(v):
        j = i
        while j + 1 < len(v) and v[j + 1] == v[j] + 1:
            j += 1
        a, b = f"{v[i]:0{width}d}", f"{v[j]:0{width}d}"
        out.append(a if i == j else f"{a}-{b}")
        i = j + 1
    return ", ".join(out)


@dataclass
class Scan:
    root: Path
    site: str
    groups: dict = field(default_factory=dict)
    n_files: int = 0
    n_unknown: int = 0
    truncated: bool = False
    seconds: float = 0.0

    def group(self, cat: str) -> Group | None:
        return self.groups.get(cat)

    def years(self) -> list[int]:
        g = self.group("obs")
        return sorted({d.year for d in g.days()}) if g else []

    def obs_doys(self, year: int) -> list[int]:
        g = self.group("obs")
        return sorted({d.timetuple().tm_yday for d in g.days() if d.year == year}) if g else []

    def stations_found(self) -> list[str]:
        c = Counter(h.station for cat in ("obs", "obs_other") if cat in self.groups for h in self.groups[cat].hits)
        return [k for k, _ in c.most_common()]

    def folder_choices(self) -> dict[str, str]:
        """Data item -> folder (a {yyyy} template when the files are in one folder per year)."""
        out = {}
        for cat, item in ITEM_OF.items():
            g = self.groups.get(cat)
            if not g or not g.hits:
                continue
            ok = READ_NOW.get(cat)
            if ok is not None and any(ok(h) for h in g.hits):     # the folder of the files that can be read
                g = Group(cat, [h for h in g.hits if ok(h)])
            fol = g.folders()
            years = {(h.day.year if h.day else h.month[0]) for h in g.hits}
            if len(fol) == 1:
                out[item] = str(fol[0][0])
                continue
            tmpl = {str(f).replace(str(y), "{yyyy}") for f, _ in fol for y in years if str(y) in f.name}
            if len(tmpl) == 1 and all(any(str(y) in f.name for y in years) for f, _ in fol):
                out[item] = tmpl.pop()
            else:
                out[item] = str(fol[0][0])           # most files; the data check also looks one level deeper
        return out


def scan(root, site: str, max_files: int = 300_000, max_depth: int = 6) -> Scan:
    import time
    t0 = time.time()
    root = Path(root)
    S = Scan(root, site.upper())
    if not root.is_dir():
        return S
    base = len(root.parts)
    for d, dirs, files in os.walk(root):
        if len(Path(d).parts) - base >= max_depth:
            dirs[:] = []
        dirs[:] = sorted(x for x in dirs if not x.startswith((".", "$", "_cache", "_global")))
        for f in files:
            S.n_files += 1
            h = classify(f, site)
            if h is None:
                S.n_unknown += 1
                continue
            h.path = Path(d) / f
            S.groups.setdefault(h.cat, Group(h.cat)).hits.append(h)
        if S.n_files >= max_files:
            S.truncated = True
            break
    order = list(LABELS)
    S.groups = dict(sorted(S.groups.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else 99))
    S.seconds = time.time() - t0
    return S


# ---------------------------------------------------------------- what is needed for VTEC
READ_NOW = {                                   # formats the processing reads today (anything else: found, not read yet)
    "obs": lambda h: True,             # RINEX 2 Hatanaka (.d) and plain (.o, v0.21), RINEX 3 (.crx / .rnx, v0.9)
    "nav_gps": lambda h: True,                                                  # RINEX 2 .n, RINEX 3 _GN
    "nav_glo": lambda h: True,                                                  # RINEX 2 .g, RINEX 3 _RN
    "nav_mixed": lambda h: True,                                                # RINEX 3 _MN (GPS + GLONASS records)
    "gim": lambda h: True,                                                      # IONEX (short or long name)
}
NOT_YET = {"obs": "",
           "nav_gps": "", "nav_glo": ""}


@dataclass
class Need:
    item: str
    level: str          # mandatory | mandatory for GLONASS | recommended | optional | not needed
    status: str         # ok | partial | missing | not readable | -
    found: int          # chosen days (months) covered by readable files
    total: int          # chosen days (months)
    why: str
    note: str = ""


def requirements(S: Scan, dates: list[date], systems: str = "GR") -> tuple[list[Need], str, str]:
    """The data needed for VTEC on the chosen days and satellite systems (v0.22.13: 'G', 'R' or 'GR').
    Returns (rows, verdict colour, verdict text)."""
    systems = "".join(c for c in "GR" if c in str(systems).upper()) or "GR"
    days = set(dates)
    months = {(d.year, d.month) for d in dates}
    nd, nm = len(days), len(months)

    def cover(cat, readable=True):
        g = S.groups.get(cat)
        if not g:
            return set(), set()
        ok = READ_NOW.get(cat, lambda h: True)
        if g.monthly:
            have = {h.month for h in g.hits}
            return have & months, have & months
        have_all = {h.day for h in g.hits if h.day} & days
        have_ok = {h.day for h in g.hits if h.day and ok(h)} & days
        return (have_ok if readable else have_all), have_all

    def status(ok, allf, total):
        if total == 0:
            return "-"
        if len(ok) == total:
            return "ok"
        if not ok and allf:
            return "not readable"
        return "partial" if ok else "missing"

    rows = []
    o_ok, o_all = cover("obs")
    rows.append(Need("Observation files of the station", "mandatory", status(o_ok, o_all, nd), len(o_ok), nd,
                     "dual-frequency code and carrier phase (and the receiver position from the header): the TEC "
                     "itself", NOT_YET["obs"] if len(o_all) > len(o_ok) else ""))
    mixed = S.groups.get("nav_mixed")
    for cat, lab, lev in (("nav_gps", "GPS broadcast navigation", "mandatory" if "G" in systems else
                           "not needed (GPS not ticked)"),
                          ("nav_glo", "GLONASS broadcast navigation", "mandatory for GLONASS" if "R" in systems else
                           "not needed (GLONASS not ticked)")):
        ok, allf = cover(cat)
        if mixed:
            md = {h.day for h in mixed.hits if h.day} & days
            ok, allf = ok | md, allf | md
        rows.append(Need(lab, lev, status(ok, allf, nd), len(ok), nd,
                         "satellite positions -> elevation, pierce points, mapping function"
                         + ("" if cat == "nav_gps" else "; GLONASS frequency channels"),
                         NOT_YET[cat] if len(allf) > len(ok) else ""))
    g_ok, g_all = cover("gim")
    rows.append(Need("Global ionosphere maps (IONEX)", "recommended", status(g_ok, g_all, nd), len(g_ok), nd,
                     "validation against CODE, the level term L and the total uncertainty sdtot; without them VTEC is "
                     "still computed (sdtot = formal sd only, no GIM comparison)"))
    for cat, lab in (("dcb_p1p2", "Monthly DCB P1-P2"), ("dcb_p1c1", "Monthly DCB P1-C1")):
        ok, allf = cover(cat)
        rows.append(Need(lab, "optional", status(ok, allf, nm), len(ok), nm,
                         "not used by the VTEC chain: M3 / M4 estimate the satellite (+ receiver) biases from the data; "
                         "only the comparison with CODE biases (reference-day analysis) uses them"))
    rows.append(Need("Daily biases (OSB / DCB Bias-SINEX)", "optional",
                     "found" if S.groups.get("bias_daily") else "-", 0, 0, "read by Global data (L1.5, comparison); not needed for VTEC"))
    rows.append(Need("Precise orbits / clocks (SP3 / CLK)", "not needed",
                     "found" if S.groups.get("orbit_clock") else "-", 0, 0,
                     "broadcast orbits are accurate to ~1 m, i.e. ~1e-5 deg at the pierce point; clocks cancel in the "
                     "geometry-free combination"))
    mixed_days = ({h.day for h in mixed.hits if h.day} & days) if mixed else set()
    g_nav = o_ok & (cover("nav_gps")[0] | mixed_days)
    r_nav = o_ok & (cover("nav_glo")[0] | mixed_days)
    if nd == 0:
        return rows, "grey", "Choose the days to see whether the data are complete."
    gim_txt = "" if len(g_ok) == nd else f"; GIM comparison on {len(g_ok)} days"
    if systems == "G":
        if not g_nav:
            why = "no readable observation file" if not o_ok else "no readable GPS navigation file"
            return rows, "red", f"VTEC cannot be computed on the chosen days: {why} for them."
        return rows, ("green" if len(g_nav) == nd else "amber"), \
            f"VTEC can be computed on {len(g_nav)} of {nd} chosen days with GPS only (ticked){gim_txt}."
    if systems == "R":
        if not r_nav:
            why = "no readable observation file" if not o_ok else "no readable GLONASS navigation file"
            return rows, "red", f"VTEC cannot be computed on the chosen days: {why} for them."
        return rows, ("green" if len(r_nav) == nd else "amber"), \
            f"VTEC can be computed on {len(r_nav)} of {nd} chosen days with GLONASS only (ticked){gim_txt}."
    gps_days = g_nav
    glo_days = gps_days & r_nav
    if not gps_days:
        why = "no readable observation file" if not o_ok else "no readable GPS navigation file"
        return rows, "red", f"VTEC cannot be computed on the chosen days: {why} for them."
    txt = (f"VTEC can be computed on {len(gps_days)} of {nd} chosen days"
           + (f" with GPS + GLONASS ({len(glo_days)} days)" if glo_days else " with GPS only (no GLONASS navigation)")
           + gim_txt + ".")
    return rows, ("green" if len(gps_days) == nd and len(glo_days) == nd else "amber"), txt
