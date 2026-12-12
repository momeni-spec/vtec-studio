"""Known GNSS stations: the IGS network list (bundled, data/igs_stations.csv) plus stations the user has looked up
(position from the RINEX header, ~/.vtecstudio_stations.json). Gives the station list of the globe and the input,
and the position of a station that has no profile yet."""
from __future__ import annotations

import csv
import json
import math
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).with_name("data") / "igs_stations.csv"
USER = Path.home() / ".vtecstudio_stations.json"
DIPOLE_POLE = (80.8, -72.8)        # geomagnetic north pole (dipole), deg; same as stationinfo

ISO3 = {
    "ARG": "Argentina", "ARM": "Armenia", "ATA": "Antarctica", "ATF": "French Southern Territories",
    "AUS": "Australia", "AUT": "Austria", "BEL": "Belgium", "BEN": "Benin", "BGR": "Bulgaria", "BHR": "Bahrain",
    "BOL": "Bolivia", "BRA": "Brazil", "BRN": "Brunei", "CAN": "Canada", "CHE": "Switzerland", "CHL": "Chile",
    "CHN": "China", "CIV": "Cote d'Ivoire", "COK": "Cook Islands", "COL": "Colombia", "CPV": "Cabo Verde",
    "CUB": "Cuba", "CYP": "Cyprus", "CZE": "Czechia", "DEU": "Germany", "DJI": "Djibouti",
    "DOM": "Dominican Republic", "ECU": "Ecuador", "ESP": "Spain", "ETH": "Ethiopia", "FIN": "Finland", "FJI": "Fiji",
    "FLK": "Falkland Islands", "FRA": "France", "FSM": "Micronesia", "GAB": "Gabon", "GBR": "United Kingdom",
    "GHA": "Ghana", "GLP": "Guadeloupe", "GRC": "Greece", "GRL": "Greenland", "GTM": "Guatemala",
    "GUF": "French Guiana", "GUM": "Guam", "HKG": "Hong Kong", "HUN": "Hungary", "IDN": "Indonesia", "IND": "India",
    "IRN": "Iran", "IRQ": "Iraq", "ISL": "Iceland", "ISR": "Israel", "ITA": "Italy", "JPN": "Japan",
    "KAZ": "Kazakhstan", "KEN": "Kenya", "KGZ": "Kyrgyzstan", "KIR": "Kiribati", "KOR": "South Korea",
    "LKA": "Sri Lanka", "LVA": "Latvia", "MAR": "Morocco", "MDG": "Madagascar", "MEX": "Mexico",
    "MHL": "Marshall Islands", "MKD": "North Macedonia", "MNG": "Mongolia", "MTQ": "Martinique", "MUS": "Mauritius",
    "MYS": "Malaysia", "MYT": "Mayotte", "NAM": "Namibia", "NCL": "New Caledonia", "NGA": "Nigeria",
    "NIC": "Nicaragua", "NIU": "Niue", "NLD": "Netherlands", "NOR": "Norway", "NRU": "Nauru", "NZL": "New Zealand",
    "OMN": "Oman", "PER": "Peru", "PHL": "Philippines", "PNG": "Papua New Guinea", "POL": "Poland",
    "PRT": "Portugal", "PYF": "French Polynesia", "REU": "Reunion", "ROU": "Romania", "RUS": "Russia",
    "SEN": "Senegal", "SGP": "Singapore", "SHN": "Saint Helena", "SLB": "Solomon Islands", "SLV": "El Salvador",
    "SPM": "Saint Pierre and Miquelon", "SVK": "Slovakia", "SWE": "Sweden", "SYC": "Seychelles", "THA": "Thailand",
    "TON": "Tonga", "TUR": "Turkey", "TUV": "Tuvalu", "TWN": "Taiwan", "UGA": "Uganda", "UKR": "Ukraine",
    "URY": "Uruguay", "USA": "USA", "UZB": "Uzbekistan", "VIR": "US Virgin Islands", "VNM": "Vietnam",
    "VUT": "Vanuatu", "WLF": "Wallis and Futuna", "WSM": "Samoa", "ZAF": "South Africa", "ZMB": "Zambia"}


@lru_cache(maxsize=1)
def igs() -> dict[str, dict]:
    """4-character code -> station of the IGS list."""
    out = {}
    with open(DATA, encoding="utf-8") as fh:
        rows = csv.DictReader(r for r in fh if not r.startswith("#"))
        for r in rows:
            try:
                code = r["name9"][:4].upper()
                out[code] = {"site": code, "name9": r["name9"], "lat": float(r["lat"]), "lon": float(r["lon"]),
                             "height": float(r["height_m"]), "receiver": r["receiver"], "systems": r["systems"],
                             "antenna": (r["antenna"] + " " + r["radome"]).strip(),
                             "country": ISO3.get(r["name9"][6:9].upper(), r["name9"][6:9]), "source": "IGS station list"}
            except (KeyError, ValueError):
                continue
    return out


def user_stations() -> dict[str, dict]:
    try:
        return json.loads(USER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def remember(info: dict) -> None:
    """Keeps a station found in the user's data (position from the RINEX header) for the globe and the profile."""
    if not info.get("site") or info.get("lat") is None:
        return
    d = user_stations()
    keep = {k: info.get(k) for k in ("site", "lat", "lon", "height", "receiver", "antenna", "country", "marker")}
    keep["source"] = info.get("source", "RINEX header")
    if d.get(info["site"]) != keep:
        d[info["site"]] = keep
        try:
            USER.write_text(json.dumps(d, indent=1), encoding="utf-8")
        except OSError:
            pass


# ---------------------------------------------------------------- NGL list (v0.21.14, user request 9 Dec 2026)
# The Nevada Geodetic Laboratory processes ~20 000 GNSS stations (many not in the IGS network, e.g. national
# networks). Its station lists give code, latitude, longitude and height. Downloaded once when a code is not in the
# IGS list (internet), kept in ~/.vtecstudio_ngl_stations.txt; the RINEX header still overrides the position.
NGL_URLS = ("https://geodesy.unr.edu/NGLStationPages/llh.out", "https://geodesy.unr.edu/NGLStationPages/DataHoldings.txt")
NGL_FILE = Path.home() / ".vtecstudio_ngl_stations.txt"


def parse_ngl(text: str) -> dict[str, dict]:
    """Lines 'CODE lat lon height ...' (llh.out, DataHoldings.txt; header lines are skipped); lon in -180..180."""
    out = {}
    for ln in text.splitlines():
        t = ln.split()
        if len(t) < 4 or len(t[0]) != 4 or not t[0].isalnum():
            continue
        try:
            lat, lon, h = float(t[1]), float(t[2]), float(t[3])
        except ValueError:
            continue
        if not (-90 <= lat <= 90) or not (-360 <= lon <= 360):
            continue
        lon = (lon + 180.0) % 360.0 - 180.0
        out[t[0].upper()] = {"site": t[0].upper(), "lat": lat, "lon": lon, "height": h,
                             "source": "NGL station list (Nevada Geodetic Laboratory)"}
    return out


@lru_cache(maxsize=1)
def _ngl_cached() -> dict[str, dict]:
    try:
        return parse_ngl(NGL_FILE.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return {}


def ngl(site: str, online: bool = True) -> dict | None:
    """The station in the NGL list; downloads the list once if allowed and not yet kept."""
    import os
    site = (site or "").strip().upper()[:4]
    d = _ngl_cached()
    if site in d:
        return d[site]
    if not online or os.environ.get("VTEC_OFFLINE") or (NGL_FILE.exists() and d):
        return None
    import urllib.request
    for url in NGL_URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "VTEC-Studio"})
            with _net_open(req, timeout=30) as r:
                txt = r.read().decode("utf-8", "replace")
            if len(parse_ngl(txt)) > 1000:
                NGL_FILE.write_text(txt, encoding="utf-8")
                _ngl_cached.cache_clear()
                return _ngl_cached().get(site)
        except Exception:                                              # noqa: BLE001
            continue
    return None


def similar_codes(site: str) -> list[str]:
    """Known codes that differ from site only by O/0 or I/1 (KIRO -> KIR0, the IGS code with a zero)."""
    site = (site or "").strip().upper()[:4]
    swap = {"O": "0", "0": "O", "I": "1", "1": "I"}
    cand = set()
    for k, c in enumerate(site):
        if c in swap:
            cand.add(site[:k] + swap[c] + site[k + 1:])
    K = known()
    return sorted(c for c in cand if c in K and c != site)


def known() -> dict[str, dict]:
    """All stations: the user's (from their data) override the IGS list."""
    return {**igs(), **user_stations()}


def get(site: str) -> dict | None:
    return known().get((site or "").strip().upper()[:4])


# ---------------------------------------------------------------- dipole coordinates and magnetic noon
def dipole(lat: float, lon: float) -> tuple[float, float]:
    """Geomagnetic (centred dipole) latitude and longitude, deg."""
    p0, l0 = map(math.radians, DIPOLE_POLE)
    p, l = math.radians(lat), math.radians(lon)
    sm = math.sin(p) * math.sin(p0) + math.cos(p) * math.cos(p0) * math.cos(l - l0)
    mlat = math.asin(max(-1.0, min(1.0, sm)))
    y = math.cos(p) * math.sin(l - l0)
    x = (math.cos(p) * math.cos(l - l0) * math.sin(p0) - math.sin(p) * math.cos(p0))
    return math.degrees(mlat), (math.degrees(math.atan2(y, x)) + 180.0) % 360.0 - 180.0


def magnetic_noon_ut(lat: float, lon: float) -> float:
    """UT (h) at which the station is at magnetic local noon (dipole MLT, equinox sun), 0.1-h resolution."""
    _, ml = dipole(lat, lon)
    best, ut_best = 1e9, 0.0
    for k in range(240):
        ut = k / 10.0
        _, ms = dipole(0.0, (12.0 - ut) * 15.0)              # subsolar point at equinox
        d = abs((ml - ms + 180.0) % 360.0 - 180.0)
        if d < best:
            best, ut_best = d, ut
    return round(ut_best, 1)


def _net_open(req, timeout=30):
    """Download with certificate checks that work on a fresh Windows (net.urlopen, v0.22.2)."""
    from . import net
    return net.urlopen(req, timeout=timeout)
