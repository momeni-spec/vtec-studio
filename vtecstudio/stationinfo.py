"""Station information for the map panel: position from the RINEX header (or the profile), receiver / antenna,
place names (OpenStreetMap reverse geocoding, cached; offline: the nearest of a built-in list of research stations
and reference places), geomagnetic (dipole) latitude and the local-solar-time offset."""
from __future__ import annotations

import fnmatch
import json
import math
import os
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

from .datacheck import _fill
from .recipe import Recipe, has_profile, list_profiles, load_profile

CACHE = Path.home() / ".vtecstudio_geocache.json"


def ecef_to_geodetic(x: float, y: float, z: float) -> tuple[float, float, float]:
    """WGS84; returns lat, lon (deg), ellipsoidal height (m)."""
    a, f = 6378137.0, 1 / 298.257223563
    e2 = f * (2 - f)
    lon = math.atan2(y, x)
    p = math.hypot(x, y)
    lat = math.atan2(z, p * (1 - e2))
    for _ in range(10):
        n = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
        h = p / math.cos(lat) - n
        lat = math.atan2(z, p * (1 - e2 * n / (n + h)))
    n = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
    return math.degrees(lat), math.degrees(lon), p / math.cos(lat) - n


def first_obs_file(r: Recipe, site: str, profile: dict | None) -> Path | None:
    """First observation file of the station in the data folder (selected days first, else any)."""
    spec = (profile or load_profile(list_profiles()[0]))["data_items"]["obs"]
    days = []
    try:
        days = r.dates()[:5]
    except ValueError:
        pass
    probe = days or [date(y, 1, 1) + timedelta(days=k) for y in (r.years or [2024]) for k in range(0, 366, 30)]
    for d in probe:
        folder = Path(_fill(r.folders.get("obs") or spec["folder"], site, d, r.data_root))
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for p in spec["patterns"]:
            pat = _fill(p, site, d, r.data_root)
            hit = next((n for n in names if fnmatch.fnmatch(n, pat) and n.lower().startswith(site.lower()[:4])), None)
            if hit:
                return folder / hit
    return None


def read_header(path: Path) -> dict:
    from . import legacy
    (stainv,) = legacy.load("stainv")
    h = stainv.read_obs_header(stainv.header_lines(path))
    return h


# reference places used offline and in Antarctica (OpenStreetMap has no addresses there); public coordinates
PLACES = [
    ("McMurdo Station", "USA", -77.846, 166.676), ("Scott Base", "New Zealand", -77.849, 166.768),
    ("Mario Zucchelli Station", "Italy", -74.694, 164.112), ("Jang Bogo Station", "South Korea", -74.624, 164.229),
    ("Concordia Station", "France / Italy", -75.100, 123.333), ("Vostok Station", "Russia", -78.464, 106.837),
    ("Amundsen-Scott South Pole Station", "USA", -90.0, 0.0), ("Casey Station", "Australia", -66.282, 110.527),
    ("Dumont d'Urville Station", "France", -66.663, 140.001), ("Davis Station", "Australia", -68.577, 77.969),
    ("Mawson Station", "Australia", -67.603, 62.874), ("Zhongshan Station", "China", -69.373, 76.371),
    ("Progress Station", "Russia", -69.379, 76.388), ("Bharati Station", "India", -69.408, 76.195),
    ("Mirny Station", "Russia", -66.553, 93.003), ("Syowa Station", "Japan", -69.004, 39.582),
    ("Princess Elisabeth Station", "Belgium", -71.950, 23.347), ("Troll Station", "Norway", -72.012, 2.535),
    ("Maitri Station", "India", -70.767, 11.731), ("Novolazarevskaya Station", "Russia", -70.777, 11.823),
    ("Neumayer Station III", "Germany", -70.667, -8.267), ("Halley VI Station", "UK", -75.581, -26.660),
    ("Rothera Station", "UK", -67.568, -68.124), ("Palmer Station", "USA", -64.774, -64.053),
    ("Esperanza Base", "Argentina", -63.398, -56.997), ("Marambio Base", "Argentina", -64.241, -56.627),
    ("Bellingshausen Station", "Russia", -62.200, -58.963), ("King Sejong Station", "South Korea", -62.223, -58.787),
    ("Great Wall Station", "China", -62.216, -58.964), ("Ushuaia", "Argentina", -54.801, -68.303),
    ("Punta Arenas", "Chile", -53.163, -70.917), ("Hobart", "Australia", -42.882, 147.327),
    ("Christchurch", "New Zealand", -43.532, 172.637), ("Cape Town", "South Africa", -33.925, 18.424),
    ("Longyearbyen", "Norway", 78.223, 15.647), ("Ny-Alesund", "Norway", 78.923, 11.930),
    ("Tromso", "Norway", 69.649, 18.956), ("Kiruna", "Sweden", 67.856, 20.225), ("Thule", "Greenland", 76.531, -68.703),
    ("Resolute", "Canada", 74.697, -94.830), ("Reykjavik", "Iceland", 64.147, -21.942),
    ("Fairbanks", "USA", 64.838, -147.716), ("Madrid", "Spain", 40.417, -3.704), ("Rome", "Italy", 41.903, 12.496),
    ("Tehran", "Iran", 35.689, 51.389), ("Beijing", "China", 39.904, 116.407), ("Tokyo", "Japan", 35.690, 139.692),
    ("Washington", "USA", 38.907, -77.037), ("Sao Paulo", "Brazil", -23.551, -46.633),
    ("Nairobi", "Kenya", -1.292, 36.822), ("Singapore", "Singapore", 1.352, 103.820),
]
SECTORS = [(-150, -60, "Amundsen / Bellingshausen sector"), (-60, -20, "Weddell Sea / Antarctic Peninsula sector"),
           (-20, 45, "Dronning Maud Land sector"), (45, 160, "East Antarctica (Indian Ocean coast) sector")]
DIPOLE_POLE = (80.8, -72.8)        # IGRF-14 geomagnetic north pole 2025 (dipole), deg


def distance_bearing(lat1, lon1, lat2, lon2) -> tuple[float, float]:
    """Great-circle distance (km) and initial bearing (deg) from point 1 to point 2."""
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    d = 2 * 6371.0 * math.asin(min(1.0, math.sqrt(a)))
    b = math.degrees(math.atan2(math.sin(dl) * math.cos(p2), math.cos(p1) * math.sin(p2) -
                                math.sin(p1) * math.cos(p2) * math.cos(dl))) % 360
    return d, b


def compass(b: float) -> str:
    return ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][int((b + 22.5) // 45) % 8]


def nearest_places(lat: float, lon: float, n: int = 3) -> list[dict]:
    rows = []
    for name, ctry, la, lo in PLACES:
        d, b = distance_bearing(la, lo, lat, lon)          # bearing FROM the place TO the station
        rows.append({"name": name, "country": ctry, "lat": la, "lon": lo, "km": d, "dir": compass(b)})
    return sorted(rows, key=lambda r: r["km"])[:n]


def geomagnetic_lat(lat: float, lon: float) -> float:
    """Dipole geomagnetic latitude (deg)."""
    pl, po = map(math.radians, DIPOLE_POLE)
    la, lo = math.radians(lat), math.radians(lon)
    return math.degrees(math.asin(math.sin(la) * math.sin(pl) + math.cos(la) * math.cos(pl) * math.cos(lo - po)))


def region_of(lat: float, lon: float) -> str:
    if lat < -60:
        lo = ((lon + 180) % 360) - 180
        sec = "Ross Sea sector" if lo >= 160 or lo < -150 else next((t for a, b, t in SECTORS if a <= lo < b), "")
        return f"Antarctica - {sec}"
    if lat > 66.5:
        return "Arctic (north of the Arctic Circle)"
    return ""


def place_of(lat: float, lon: float, online: bool = True) -> dict:
    """{'country', 'region', 'place', 'nearest' (list), 'source'}; online names from OpenStreetMap (cached)."""
    key = f"v2:{lat:.2f},{lon:.2f}"
    try:
        cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    except (OSError, ValueError):
        cache = {}
    res = dict(cache.get(key) or {})
    online = online and not os.environ.get("VTEC_OFFLINE")
    if not res and online:
        try:
            q = urllib.parse.urlencode({"lat": lat, "lon": lon, "format": "jsonv2", "zoom": 10, "accept-language": "en"})
            req = urllib.request.Request(f"https://nominatim.openstreetmap.org/reverse?{q}",
                                         headers={"User-Agent": "VTEC-Studio/0.4 (GNSS research software)"})
            with _net_open(req, timeout=6) as resp:
                js = json.loads(resp.read().decode("utf-8"))
            a = js.get("address", {}) or {}
            res = {"country": a.get("country", ""),
                   "region": ", ".join(x for x in (a.get("state") or a.get("region"), a.get("county")) if x),
                   "place": next((a[k] for k in ("city", "town", "village", "hamlet", "locality", "suburb",
                                                 "natural", "island") if a.get(k)), ""),
                   "source": "OpenStreetMap"}
            cache[key] = res
            try:
                CACHE.write_text(json.dumps(cache), encoding="utf-8")
            except OSError:
                pass
        except Exception as e:
            from . import net
            net.failed("place name of the station (OpenStreetMap)", e)
            res = {}
    res.setdefault("source", "built-in list (offline)")
    if not res.get("country") and lat < -60:
        res["country"] = "Antarctica (no country - Antarctic Treaty area)"
    if not res.get("region"):
        res["region"] = region_of(lat, lon)
    res["nearest"] = nearest_places(lat, lon)
    if not res.get("place"):
        nb = res["nearest"][0]
        res["place"] = f"{nb['km']:.0f} km {nb['dir']} of {nb['name']} ({nb['country']})"
    if not res.get("country"):
        res["country"] = "unknown (offline)"
    return res


def country_of(lat: float, lon: float, online: bool = True) -> str:
    return place_of(lat, lon, online)["country"]


def lookup(site: str, r: Recipe, online: bool = True, obs_file: Path | None = None) -> dict:
    """Everything known about a 4-character station code. Keys: site, lat, lon, height, country, receiver, antenna,
    marker, source, file, profile (bool: own profile file), igs (9-character IGS name), systems, note.
    Position: the RINEX header of the station's data (obs_file or the data folder), else the IGS station list or a
    station found before in the user's data, else the profile."""
    from . import stations
    site = site.strip().upper()[:4]
    out = {"site": site, "profile": has_profile(site), "note": ""}
    prof = load_profile(site) if out["profile"] else None
    known = stations.get(site)
    if known and known.get("name9"):
        out.update(igs=known["name9"], systems=known.get("systems", ""))
    f = obs_file
    if f is None:
        try:
            f = first_obs_file(r, site, prof or load_profile(site))
        except Exception:
            f = None
    if f is not None:
        try:
            h = read_header(f)
            x, y, z = h["approx_xyz"]
            if all(math.isfinite(v) for v in (x, y, z)) and abs(x) + abs(y) + abs(z) > 1e6:
                out["lat"], out["lon"], out["height"] = ecef_to_geodetic(x, y, z)
                out["source"] = "RINEX header"
            out.update(receiver=f"{h.get('rec_type', '')} {h.get('rec_version', '')}".strip(),
                       antenna=h.get("ant_type", ""), marker=h.get("marker", ""), file=str(f))
        except Exception as e:                      # unreadable header: fall back to the IGS list / profile
            out["note"] = f"RINEX header of {Path(f).name} not readable ({e}) - position from the station list"
    if "lat" in out:
        stations.remember({**out, "country": (known or {}).get("country")})
    if "lat" not in out and known and known.get("lat") is not None:
        out.update(lat=known["lat"], lon=known["lon"], height=known.get("height"), source=known.get("source", ""))
        for k in ("receiver", "antenna"):
            if not out.get(k) and known.get(k):
                out[k] = known[k]
    if "lat" not in out and not known:                # v0.21.14: the NGL list (~20 000 stations), downloaded once
        try:
            ng = stations.ngl(site, online)
        except Exception:                                              # noqa: BLE001
            ng = None
        if ng:
            out.update(lat=ng["lat"], lon=ng["lon"], height=ng["height"], source=ng["source"])
    if "lat" not in out and prof:
        out.update(lat=prof["latitude_deg"], lon=prof["longitude_deg"], height=prof.get("height_m"), source="profile")
    if "lat" not in out:
        sim = stations.similar_codes(site)
        out["note"] = (out["note"] + " " if out["note"] else "") + \
            (f"{site} is not in the IGS or NGL station lists and no observation file of it was found yet: choose the "
             "data folder below - its position is then read from the RINEX header.") + \
            (f" Did you mean {' or '.join(sim)}? (letter O and digit 0 look alike: the IGS code of Kiruna is KIR0)"
             if sim else "")
        return out
    if prof and out["source"] == "RINEX header" and prof.get("latitude_deg") is not None:
        dlat = (out["lat"] - prof["latitude_deg"]) * 111.2
        dlon = (out["lon"] - prof["longitude_deg"]) * 111.2 * math.cos(math.radians(out["lat"]))
        out["note"] = f"header vs profile position: {math.hypot(dlat, dlon) * 1000:.0f} m"
    pl = place_of(out["lat"], out["lon"], online)
    from .stations import dipole, magnetic_noon_ut
    out.update(mlon=dipole(out["lat"], out["lon"])[1], noon_ut=magnetic_noon_ut(out["lat"], out["lon"]))
    kc = (known or {}).get("country", "")
    country = pl["country"] if pl["country"] and not str(pl["country"]).startswith("unknown") else (kc or pl["country"])
    out.update(country=country, region=pl["region"], place=pl["place"], nearest=pl["nearest"],
               names_from=pl["source"], gmlat=geomagnetic_lat(out["lat"], out["lon"]),
               lst=f"UT {'+' if out['lon'] >= 0 else '-'} {abs(out['lon']) / 15:.1f} h")
    return out


def _net_open(req, timeout=30):
    """Download with certificate checks that work on a fresh Windows (net.urlopen, v0.22.2)."""
    from . import net
    return net.urlopen(req, timeout=timeout)
