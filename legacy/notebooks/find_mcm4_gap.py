#!/usr/bin/env python3
"""
Search other GNSS data centres for MCM4 files on the days still missing and optionally
download what is found. The missing days are read automatically from the MCM4 folder
(the days with no MCM4 file), so run download_mcm4_2024 first, then this.

It reads each centre's DIRECTORY LISTING for the day and looks for any file whose
name starts with mcm4 / MCM4 (RINEX 2 or RINEX 3, any compression), so it does not
depend on guessing exact file names.  Optionally it also looks for MCMD (a second
receiver at McMurdo that, according to the old UNAVCO site page, shares the MCM4
antenna through a splitter) as a last-resort substitute.

Centres checked (public, no login):
    BKG   https://igs.bkg.bund.de/root_ftp/IGS/obs/{year}/{doy}/
    IGN   https://igs.ign.fr/pub/igs/data/{year}/{doy}/
    ESA   https://gssc.esa.int/gnss/data/daily/{year}/{doy}/
    WHU   http://igs.gnsswhu.cn/pub/gps/data/daily/{year}/{doy}/{yy}d/
    SOPAC http://garner.ucsd.edu/pub/rinex/{year}/{doy}/
With an EarthScope token (es login) also:
    GAGE  rinex/obs  and  rinex3/obs  listings (mcm4 and, if include_mcmd, mcmd)

Jupyter:
    import find_mcm4_gap as gap
    gap.search()                         # missing days read from the MCM4 folder automatically
    gap.search(download=True)            # report and download the first hit per day
    gap.search(include_mcmd=True)        # also look for MCMD files
"""

import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import requests

YEAR = 2024
YY = YEAR % 100
MISSING = [320] + list(range(322, 331))
OUT_DIR = r"D:\recent project_data\RTKLIB_softwares_VTEC\group_D_161_E\MCM4_2024"

PUBLIC = {
    "BKG":   "https://igs.bkg.bund.de/root_ftp/IGS/obs/{year}/{doy:03d}/",
    "IGN":   "https://igs.ign.fr/pub/igs/data/{year}/{doy:03d}/",
    "ESA":   "https://gssc.esa.int/gnss/data/daily/{year}/{doy:03d}/",
    "WHU":   "http://igs.gnsswhu.cn/pub/gps/data/daily/{year}/{doy:03d}/{yy:02d}d/",
    "SOPAC": "http://garner.ucsd.edu/pub/rinex/{year}/{doy:03d}/",
}
GAGE = {
    "GAGE-r2": "https://gage-data.earthscope.org/archive/gnss/rinex/obs/{year}/{doy:03d}/",
    "GAGE-r3": "https://gage-data.earthscope.org/archive/gnss/rinex3/obs/{year}/{doy:03d}/",
}
DATA_EXT = (".Z", ".gz", ".crx", ".rnx", ".zip", ".bz2")
TIMEOUT = (15, 60)


def get_token():
    if os.environ.get("ES_TOKEN"):
        return os.environ["ES_TOKEN"].strip()
    for cmd in (["es", "user", "get-access-token"], ["es", "sso", "access", "--token"]):
        try:
            o = subprocess.run(cmd, capture_output=True, text=True, timeout=60,
                               shell=(os.name == "nt"))
            t = o.stdout.strip().splitlines()[-1].strip() if o.stdout.strip() else ""
            if o.returncode == 0 and len(t) > 100 and " " not in t:
                return t
        except Exception:
            pass
    return None


def list_dir(url, headers=None):
    """Return (set_of_names, error). Works on HTML index pages and plain-text lists."""
    try:
        u = url + ("?list" if "gage-data" in url else "")
        r = requests.get(u, headers=headers or {}, timeout=TIMEOUT)
        if r.status_code != 200:
            return set(), f"HTTP {r.status_code}"
        text = r.text
    except Exception as e:
        return set(), type(e).__name__
    found = set()
    for m in re.finditer(r"([A-Za-z0-9_.\-]+)", text):
        name = m.group(1)
        if name.lower().startswith(("mcm4", "mcmd")) and name.endswith(DATA_EXT):
            found.add(name)
    return found, ""


def missing_from_folder(out=OUT_DIR):
    """Days with no MCM4 file in the folder (uses download_mcm4_2024 if importable,
    else reads missing_days.txt)."""
    try:
        import download_mcm4_2024 as mcm
        return mcm.missing(out)
    except ImportError:
        path = os.path.join(out, "missing_days.txt")
        if os.path.exists(path):
            with open(path) as f:
                return [int(line.split()[0]) for line in f if line.strip()]
        return list(MISSING)


def search(doys=None, download=False, include_mcmd=False, out=OUT_DIR, token=None):
    """doys=None -> take the missing days automatically from the MCM4 folder."""
    if doys is None:
        doys = missing_from_folder(out)
        if not doys:
            print("No missing days in", out)
            return {}
        print(f"Missing days taken from folder: {len(doys)}")
    token = token or get_token()
    centres = dict(PUBLIC)
    if token:
        centres.update(GAGE)
    else:
        print("(no EarthScope token: GAGE listings skipped)")
    hdr = {"Authorization": f"Bearer {token}"} if token else {}

    jobs = [(c, d) for d in doys for c in centres]

    def work(job):
        c, d = job
        url = centres[c].format(year=YEAR, yy=YY, doy=d)
        names, err = list_dir(url, hdr if c.startswith("GAGE") else None)
        if not include_mcmd:
            names = {n for n in names if n.lower().startswith("mcm4")}
        return c, d, url, names, err

    with ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(work, jobs))

    # ---- report
    by_day = {d: [] for d in doys}
    errors = {}
    for c, d, url, names, err in results:
        if err:
            errors.setdefault(c, set()).add(err)
        for n in sorted(names):
            by_day[d].append((c, url, n))

    print(f"\nMCM4 search, {YEAR} DOY {', '.join(f'{d:03d}' for d in doys)}\n")
    for d in doys:
        hits = by_day[d]
        if hits:
            print(f"[{d:03d}] " + "; ".join(f"{c}: {n}" for c, _, n in hits))
        else:
            print(f"[{d:03d}] nothing found")
    if errors:
        print("\nListing problems (centre could not be read):")
        for c, e in errors.items():
            print(f"  {c:<8} {', '.join(sorted(e))}")
    found_days = [d for d in doys if by_day[d]]
    print(f"\nFound files for {len(found_days)}/{len(doys)} day(s).")

    # ---- download: first MCM4 hit per day (MCMD only if no MCM4)
    if download and found_days:
        os.makedirs(out, exist_ok=True)
        for d in found_days:
            hits = sorted(by_day[d], key=lambda h: (not h[2].lower().startswith("mcm4"),
                                                    h[0].startswith("GAGE") is False))
            c, url, n = hits[0]
            dest = os.path.join(out, n if n.lower().startswith("mcm4") else f"MCMD_{n}")
            if os.path.exists(dest):
                print(f"[{d:03d}] already have {os.path.basename(dest)}")
                continue
            try:
                r = requests.get(url + n, timeout=TIMEOUT, stream=True,
                                 headers=hdr if c.startswith("GAGE") else {})
                r.raise_for_status()
                with open(dest + ".part", "wb") as f:
                    for ch in r.iter_content(1 << 16):
                        f.write(ch)
                os.replace(dest + ".part", dest)
                print(f"[{d:03d}] downloaded {n} from {c}")
            except Exception as e:
                print(f"[{d:03d}] download of {n} from {c} failed: {e}")
                if os.path.exists(dest + ".part"):
                    os.remove(dest + ".part")
        # record the new files in status_2024.csv / missing_days.txt
        try:
            import download_mcm4_2024 as mcm
            print("\nUpdating status table ...")
            mcm.run(out=out, days=found_days, token=token)
        except ImportError:
            pass
    return by_day


if __name__ == "__main__":
    search(download="--download" in sys.argv, include_mcmd="--mcmd" in sys.argv)
