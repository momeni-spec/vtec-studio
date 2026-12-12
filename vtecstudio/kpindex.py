"""Geomagnetic storms of a period from the official Kp index (GFZ Potsdam, IAGA-endorsed; CC BY 4.0), classified with
the NOAA space-weather G-scale.

Kp comes from the GFZ web service  https://kp.gfz.de/app/json/?start=...&end=...&index=Kp  (3-hourly values in thirds:
5- = 4.667, 5o = 5.0, 5+ = 5.333 ...) and is cached per year in ~/.vtecstudio_kp/ (definitive values do not change;
the current year is fetched again after a day). Offline, the cache is used, or a Kp file the user downloaded from
kp.gfz.de (the 'Kp_ap_since_1932.txt' or a JSON answer of the web service) can be given.

NOAA G-scale from Kp (rounded to the integer: 5- 5o 5+ -> 5):  G1 Kp 5 (minor), G2 Kp 6 (moderate), G3 Kp 7 (strong),
G4 Kp 8 including 9- (severe), G5 Kp 9 (extreme).
A storm EVENT = consecutive 3-h intervals with Kp >= 5- (G1 or more); events separated by 6 h or less are merged.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

CACHE = Path.home() / ".vtecstudio_kp"
URL = "https://kp.gfz.de/app/json/"
G_NAMES = {1: "minor", 2: "moderate", 3: "strong", 4: "severe", 5: "extreme"}


def kp_text(kp: float) -> str:
    """4.667 -> '5-', 5.0 -> '5o', 5.333 -> '5+'."""
    n = round(kp)
    d = kp - n
    return f"{n}{'-' if d < -0.1 else '+' if d > 0.1 else 'o'}"


def g_level(kp: float) -> int:
    n = round(kp)
    if n < 5:
        return 0
    return 5 if kp > 8.9 else min(4, n - 4)          # 9- (8.667) is still G4; only 9o is G5


def _cache_file(year: int) -> Path:
    return CACHE / f"Kp_{year}.json"


def fetch_year(year: int, online: bool = True) -> list[tuple[datetime, float, str]]:
    """[(start of the 3-h interval UTC, Kp, status)] for one year, from the cache or the GFZ web service."""
    import os
    online = online and not os.environ.get("VTEC_OFFLINE")
    f = _cache_file(year)
    if not online and not f.exists():
        raise RuntimeError("offline and no stored Kp for this year")
    fresh = f.exists() and (year < date.today().year - 1 or time.time() - f.stat().st_mtime < 86400)
    if not fresh and online:
        q = urllib.parse.urlencode({"start": f"{year}-01-01T00:00:00Z", "end": f"{year}-12-31T23:59:59Z", "index": "Kp"})
        req = urllib.request.Request(f"{URL}?{q}", headers={"User-Agent": "VTEC-Studio (GNSS research software)"})
        try:
            with _net_open(req, timeout=15) as r:
                js = json.loads(r.read().decode("utf-8"))
            CACHE.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(js), encoding="utf-8")
        except Exception as e:
            from . import net
            if not f.exists():
                net.failed(f"Kp index {year} from GFZ (kp.gfz.de)", e)
                if net.is_cert_error(e):
                    raise RuntimeError(f"Kp index {year} not available ({net.CERT_TAG}: {e})") from e
                raise
    js = json.loads(f.read_text(encoding="utf-8"))
    return parse_json(js)


def parse_json(js: dict) -> list[tuple[datetime, float, str]]:
    st = js.get("status") or ["?"] * len(js["datetime"])
    return [(datetime.fromisoformat(t.replace("Z", "")), float(k), s) for t, k, s in zip(js["datetime"], js["Kp"], st)]


def parse_gfz_txt(path: Path) -> list[tuple[datetime, float, str]]:
    """GFZ 'Kp_ap_since_1932.txt' / 'Kp_ap_Ap_SN_F107' style: YYYY MM DD hh.h hh._m days days_m Kp ap D."""
    out = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        p = line.split()
        try:
            t = datetime(int(p[0]), int(p[1]), int(p[2])) + timedelta(hours=float(p[3]))
            out.append((t, float(p[7]), "def" if p[-1].strip() == "2" else "?"))
        except (ValueError, IndexError):
            continue
    return out


@dataclass
class Storm:
    start: datetime
    end: datetime
    kp_max: float
    t_max: datetime
    g: int

    @property
    def label(self) -> str:
        return f"G{self.g} ({G_NAMES[self.g]})"

    def doys(self) -> list[int]:
        d, out = self.start.date(), []
        while d <= (self.end - timedelta(seconds=1)).date():
            out.append(d.timetuple().tm_yday)
            d += timedelta(days=1)
        return out


def storms(kp: list[tuple[datetime, float, str]], merge_h: float = 6.0) -> list[Storm]:
    ev: list[Storm] = []
    for t, k, _ in sorted(kp):
        if g_level(k) < 1:
            continue
        if ev and (t - ev[-1].end) <= timedelta(hours=merge_h):
            e = ev[-1]
            e.end = t + timedelta(hours=3)
            if k > e.kp_max:
                e.kp_max, e.t_max, e.g = k, t, g_level(k)
        else:
            ev.append(Storm(t, t + timedelta(hours=3), k, t, g_level(k)))
    return ev


def period(dates: list[date], online: bool = True, local_file: str | None = None) -> dict:
    """Kp series and storm events for the chosen days: {'kp': [...], 'storms': [...], 'source': str}."""
    if not dates:
        return {"kp": [], "storms": [], "source": ""}
    d0, d1 = min(dates), max(dates)
    if local_file:
        rows, src = (parse_json(json.loads(Path(local_file).read_text(encoding="utf-8")))
                     if str(local_file).lower().endswith(".json") else parse_gfz_txt(Path(local_file))), str(local_file)
    else:
        rows = []
        for y in range(d0.year, d1.year + 1):
            rows += fetch_year(y, online)
        src = "GFZ Potsdam Kp (kp.gfz.de, CC BY 4.0)"
    t0, t1 = datetime.combine(d0, datetime.min.time()), datetime.combine(d1 + timedelta(days=1), datetime.min.time())
    days = set(dates)
    sel = [r for r in rows if t0 <= r[0] < t1]
    ev = [s for s in storms(sel) if any(d in days for d in
                                        [s.start.date() + timedelta(days=i) for i in range((s.end - s.start).days + 1)])]
    return {"kp": sel, "storms": ev, "source": src,
            "preliminary": sum(1 for r in sel if r[2] not in ("def", "?"))}


# ---------------------------------------------------------------- International Quiet Days (v0.21.18, reminder M8)
QD_URL = "https://datapub.gfz.de/download/10.5880.Kp.0001/Quiet_Disturbed_Days/QD_days{year}.txt"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def parse_qd(text: str, year: int) -> dict:
    """GFZ 'QD_days<year>.txt' -> {month: {"Q": [(day, mark), ... Q1..Q10], "D": [(day, mark), ... D1..D5]}}.
    mark: '' or 'A' (Ap > 6) / 'K' (a Kp > 3 or two > 2+) for Q days, '*' (Ap < 20) for D days."""
    import re
    out = {}
    for ln in text.splitlines():
        m = re.match(r"\s*([A-Z][a-z]{2})\s+(\d{4})\s+(.*)$", ln)
        if not m or m.group(1) not in MONTHS or int(m.group(2)) != year:
            continue
        tok = re.findall(r"(\d{1,2})([AK*]?)", m.group(3))
        if len(tok) < 15:
            continue
        days = [(int(d), k) for d, k in tok[:15]]
        out[MONTHS.index(m.group(1)) + 1] = {"Q": days[:10], "D": days[10:15]}
    return out


def quiet_days(year: int, online: bool = True, local_file: str | None = None) -> dict:
    """The International Quiet / Disturbed Days of a year (GFZ, from Kp; CC BY 4.0), cached in ~/.vtecstudio_kp/.
    Raises RuntimeError when neither the cache, a local file nor the internet has them."""
    import os
    if local_file:
        return parse_qd(Path(local_file).read_text(encoding="utf-8", errors="replace"), year)
    online = online and not os.environ.get("VTEC_OFFLINE")
    f = CACHE / f"QD_days{year}.txt"
    complete = f.exists() and len(parse_qd(f.read_text(encoding="utf-8", errors="replace"), year)) == 12
    if not complete and online:
        req = urllib.request.Request(QD_URL.format(year=year), headers={"User-Agent": "VTEC-Studio (GNSS research software)"})
        try:
            with _net_open(req, timeout=15) as r:
                txt = r.read().decode("utf-8", errors="replace")
            if parse_qd(txt, year):
                CACHE.mkdir(parents=True, exist_ok=True)
                f.write_text(txt, encoding="utf-8")
        except Exception as e:
            from . import net
            if not f.exists():
                net.failed(f"International Quiet Days {year} from GFZ (datapub.gfz.de)", e)
                raise RuntimeError(f"International Quiet Days {year} not available ({net.why(e)})") from e
    if not f.exists():
        raise RuntimeError(f"offline and no stored International Quiet Days for {year}")
    return parse_qd(f.read_text(encoding="utf-8", errors="replace"), year)


def iqd_doys(year: int, n: int = 5, online: bool = True) -> dict:
    """DOY -> rank (1 = quietest) of the n quietest International Quiet Days of every month of the year."""
    qd = quiet_days(year, online)
    out = {}
    for mon, v in qd.items():
        for rank, (day, _) in enumerate(v["Q"][:n], start=1):
            try:
                out[date(year, mon, day).timetuple().tm_yday] = rank
            except ValueError:
                pass
    return out


def _net_open(req, timeout=30):
    """Download with certificate checks that work on a fresh Windows (net.urlopen, v0.22.2)."""
    from . import net
    return net.urlopen(req, timeout=timeout)
