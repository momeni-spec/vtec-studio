#!/usr/bin/env python3
"""
Download MCM4 (McMurdo) daily RINEX observations for 2024  -- v2

Primary  : EarthScope GAGE  https://gage-data.earthscope.org/archive/gnss/rinex/obs/2024/DDD/mcm4DDD0.24d.Z
           RINEX 2 Hatanaka, GAGE observable set (L1 L2 C1 P1 P2 S1 S2). Needs EarthScope token.
Fallback : NASA CDDIS       https://cddis.nasa.gov/archive/gnss/data/daily/2024/DDD/24d/
           mcm4DDD0.24d.gz (RINEX 2), then MCM400ATA_R_2024DDD0000_01D_30S_MO.crx.gz (RINEX 3).
           Needs NASA Earthdata login in %USERPROFILE%\\_netrc  (machine urs.earthdata.nasa.gov ...)

Target   : D:\\recent project_data\\RTKLIB_softwares_VTEC\\group_D_161_E\\MCM4_2024

What v2 adds
- Failures are classified:  NOT_ON_SERVER (every source answered 404)  vs  NETWORK (reset/DNS/timeout)
  vs  AUTH (token / Earthdata login problem). Only NETWORK days are retried automatically.
- Automatic extra retry passes for NETWORK failures at the end of the run (with a pause).
- Connection-level retries with back-off (handles ConnectionReset 10054, DNS hiccups).
- Token is checked once before starting; on 401 mid-run it is refreshed once and retried.
- prefer_gage=True: days you hold only as a CDDIS file are re-fetched from GAGE; the CDDIS copy
  is moved to  _cddis_backup\\  (kept, not deleted).
- status_2024.csv: one row per DOY with status, file, source, RINEX version, receiver, reason.
  missing_days.txt lists the failures with their class.
- Per-thread HTTP sessions (thread-safe).

Receiver change: Javad Delta 3 -> Septentrio PolaRx5, 2024-11-25 09:48 UTC (DOY 330).
  RX1 = DOY 1-329, RX2 = DOY 330-366; DOY 330 is flagged as mixed.

Token sources (first that works): token=... / --token, env ES_TOKEN,
  `es user get-access-token`, `es sso access --token`, earthscope-sdk.
  One-time setup:  pip install earthscope-cli   then   es login

Jupyter:
    import download_mcm4_2024 as mcm
    mcm.run()                              # whole year, only fetches what is missing
    mcm.missing()                          # list of DOYs with no file in the folder
    mcm.run(days=mcm.missing())            # retry only those
    mcm.run(start=320, end=330)            # the CDDIS-404 block, from GAGE
    mcm.run(prefer_gage=True)              # replace CDDIS-only days by GAGE files
    mcm.run(unzip=True, crx2rnx=r"C:\\tools\\CRX2RNX.exe")
Command line:
    python download_mcm4_2024.py --start 320 --end 330 --prefer-gage
"""

import argparse
import csv
import gzip
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from requests.adapters import HTTPAdapter

try:
    from urllib3.util.retry import Retry
except ImportError:  # very old urllib3
    Retry = None

YEAR = 2024
YY = YEAR % 100
STATION = "mcm4"
STATION9 = "MCM400ATA"
CHANGE_DOY = 330

OUT_DIR = r"D:\recent project_data\RTKLIB_softwares_VTEC\group_D_161_E\MCM4_2024"
GAGE_URL = "https://gage-data.earthscope.org/archive/gnss/rinex/obs/{year}/{doy:03d}/{st}{doy:03d}0.{yy:02d}d.Z"
CDDIS_DIR = "https://cddis.nasa.gov/archive/gnss/data/daily/{year}/{doy:03d}/{yy:02d}d/"
CDDIS_R2 = "{st}{doy:03d}0.{yy:02d}d.gz"
CDDIS_R3 = "{st9}_R_{year}{doy:03d}0000_01D_30S_MO.crx.gz"

TIMEOUT = (20, 120)        # (connect, read) seconds
ATTEMPTS = 4               # per URL, for network errors
NETWORK_PASSES = 2         # extra end-of-run passes for NETWORK failures
PASS_PAUSE = 60            # seconds to wait before each extra pass
MAGIC = {".Z": b"\x1f\x9d", ".gz": b"\x1f\x8b"}

# outcome classes
OK, NOT_FOUND, NETWORK, AUTH = "ok", "NOT_ON_SERVER", "NETWORK", "AUTH"


# ================================================================ token
class Token:
    """Holds the EarthScope token; can refresh once if the server says 401."""

    def __init__(self, explicit=None):
        self.explicit = explicit
        self.value = None
        self.dead = False                 # set after a refresh also fails
        self._lock = threading.Lock()
        self._refreshed = False

    @staticmethod
    def _lookup(explicit=None):
        if explicit:
            return explicit.strip()
        if os.environ.get("ES_TOKEN"):
            return os.environ["ES_TOKEN"].strip()
        for cmd in (["es", "user", "get-access-token"], ["es", "sso", "access", "--token"]):
            try:
                out = subprocess.run(cmd, capture_output=True, text=True, timeout=60,
                                     shell=(os.name == "nt"))
                lines = out.stdout.strip().splitlines()
                tok = lines[-1].strip() if lines else ""
                if out.returncode == 0 and len(tok) > 100 and " " not in tok:
                    return tok
            except Exception:
                pass
        try:
            from earthscope_sdk import EarthScopeClient
            return EarthScopeClient().ctx.auth_flow.get_access_token_refresh_if_necessary()
        except Exception:
            return None

    def get(self):
        if self.value is None and not self.dead:
            self.value = self._lookup(self.explicit)
            if self.value is None:
                self.dead = True
        return None if self.dead else self.value

    def refresh_after_401(self, used):
        """Returns a new token if one could be obtained, else None (and marks token dead)."""
        with self._lock:
            if self.value != used:        # another thread already refreshed
                return None if self.dead else self.value
            if self._refreshed or self.explicit:
                self.dead = True
                return None
            self._refreshed = True
            new = self._lookup(None)
            if new and new != used:
                self.value = new
                return new
            self.dead = True
            return None


# ================================================================ http
_tls = threading.local()


def session():
    s = getattr(_tls, "s", None)
    if s is None:
        s = requests.Session()
        s.trust_env = True                # lets CDDIS use _netrc on the Earthdata redirect
        if Retry is not None:
            r = Retry(total=3, connect=3, read=2, status=0, backoff_factor=2,
                      allowed_methods=frozenset(["GET"]), raise_on_status=False)
            s.mount("https://", HTTPAdapter(max_retries=r))
        _tls.s = s
    return s


def valid_archive(path, ext):
    try:
        with open(path, "rb") as f:
            return os.path.getsize(path) > 100 and f.read(2) == MAGIC[ext]
    except OSError:
        return False


def fetch(url, dest, ext, token=None):
    """-> (class, message). class in OK / NOT_FOUND / NETWORK / AUTH."""
    tmp = dest + ".part"
    last = ""
    tok = token.get() if token else None
    for attempt in range(1, ATTEMPTS + 1):
        headers = {"Authorization": f"Bearer {tok}"} if tok else {}
        try:
            with session().get(url, headers=headers, stream=True,
                               timeout=TIMEOUT, allow_redirects=True) as r:
                if r.status_code == 404:
                    return NOT_FOUND, "404"
                if r.status_code == 403:          # this file only (permission), token still fine
                    return AUTH, "HTTP 403 (no permission for this file)"
                if r.status_code == 401:
                    if token:
                        new = token.refresh_after_401(tok)
                        if new:
                            tok = new
                            continue
                    return AUTH, f"HTTP {r.status_code}"
                if r.status_code >= 500:
                    raise IOError(f"HTTP {r.status_code}")
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(1 << 16):
                        f.write(chunk)
            if valid_archive(tmp, ext):
                os.replace(tmp, dest)
                return OK, ""
            os.remove(tmp)
            if "cddis" in url:            # HTML login page instead of data
                return AUTH, "got a web page, not data (Earthdata _netrc login?)"
            last = "invalid archive received"
        except (requests.ConnectionError, requests.Timeout,
                requests.exceptions.ChunkedEncodingError, IOError) as e:
            last = type(e).__name__ + ": " + str(e).split("(Caused by")[-1][:120]
        if os.path.exists(tmp):
            os.remove(tmp)
        time.sleep(min(5 * 2 ** (attempt - 1), 60))   # 5, 10, 20, 40 s
    return NETWORK, last


# ================================================================ post-processing
def decompress(path):
    if path.endswith(".Z"):
        out = path[:-2]
        if not os.path.exists(out):
            try:
                import unlzw3
            except ImportError:
                print("   ! pip install unlzw3 to unzip .Z files")
                return None
            with open(path, "rb") as f:
                data = unlzw3.unlzw(f.read())
            with open(out, "wb") as f:
                f.write(data)
        return out
    if path.endswith(".gz"):
        out = path[:-3]
        if not os.path.exists(out):
            with gzip.open(path, "rb") as fi, open(out, "wb") as fo:
                shutil.copyfileobj(fi, fo)
        return out
    return None


def post(path, cfg):
    if not (cfg.unzip or cfg.crx2rnx):
        return
    plain = decompress(path)
    if plain and cfg.crx2rnx:
        obs = plain[:-1] + "o" if plain.endswith("d") else plain.replace(".crx", ".rnx")
        if not os.path.exists(obs):
            try:
                subprocess.run([cfg.crx2rnx, "-f", plain], check=True,
                               capture_output=True, timeout=300)
            except Exception as e:
                print(f"   ! CRX2RNX failed on {os.path.basename(plain)}: {e}")


# ================================================================ per day
def segment(doy):
    return "RX1_JAVAD" if doy < CHANGE_DOY else "RX2_SEPT"


def day_dir(cfg, doy):
    if not cfg.split:
        return cfg.out
    return os.path.join(cfg.out, "RX1_JAVAD_DOY001-329" if doy < CHANGE_DOY
                        else "RX2_SEPT_DOY330-366")


def day_files(d, doy):
    """Any MCM4 data file for this DOY in folder d (any source / format), excluding partials."""
    pre = (f"{STATION}{doy:03d}0.", f"{STATION9}_R_{YEAR}{doy:03d}".lower())
    try:
        return sorted(n for n in os.listdir(d)
                      if n.lower().startswith(pre) and not n.endswith(".part")
                      and os.path.getsize(os.path.join(d, n)) > 100)
    except OSError:
        return []


def missing(out=OUT_DIR, split=False, start=1, end=None):
    """DOYs of the year that have NO MCM4 file in the folder (checks both flat and split layout)."""
    end = end or (366 if YEAR % 4 == 0 else 365)
    dirs = [out, os.path.join(out, "RX1_JAVAD_DOY001-329"), os.path.join(out, "RX2_SEPT_DOY330-366")]
    return [d for d in range(start, end + 1) if not any(day_files(x, d) for x in dirs)]


def names(doy):
    kw = dict(year=YEAR, yy=YY, doy=doy, st=STATION, st9=STATION9)
    return (f"{STATION}{doy:03d}0.{YY:02d}d.Z",
            CDDIS_R2.format(**kw), CDDIS_R3.format(**kw), kw)


def process_day(doy, cfg, token):
    d = day_dir(cfg, doy)
    os.makedirs(d, exist_ok=True)
    gage, c_r2, c_r3, kw = names(doy)
    p_gage = os.path.join(d, gage)

    have_gage = valid_archive(p_gage, ".Z")
    have_cddis = [n for n in (c_r2, c_r3) if valid_archive(os.path.join(d, n), ".gz")]

    if have_gage:
        post(p_gage, cfg)
        return dict(doy=doy, status="skip", file=gage, source="GAGE", rinex="2")
    others = [n for n in day_files(d, doy) if n not in (gage, c_r2, c_r3)]
    if not have_gage and not have_cddis and others and not cfg.prefer_gage:
        return dict(doy=doy, status="skip", file=others[0], source="other",
                    rinex="3" if others[0].upper().startswith(STATION9) else "2")
    if have_cddis and not cfg.prefer_gage:
        n = have_cddis[0]
        post(os.path.join(d, n), cfg)
        return dict(doy=doy, status="skip", file=n, source="CDDIS",
                    rinex="2" if n == c_r2 else "3")

    outcomes = []
    # ---- GAGE
    if token.get():
        cls, msg = fetch(GAGE_URL.format(**kw), p_gage, ".Z", token)
        if cls == OK:
            if have_cddis:                       # prefer_gage: move CDDIS copy aside
                bk = os.path.join(d, "_cddis_backup")
                os.makedirs(bk, exist_ok=True)
                for n in have_cddis:
                    shutil.move(os.path.join(d, n), os.path.join(bk, n))
            post(p_gage, cfg)
            return dict(doy=doy, status="ok", file=gage, source="GAGE", rinex="2")
        outcomes.append((cls, f"GAGE {msg}"))
    else:
        outcomes.append((AUTH, "GAGE no token"))

    # ---- already have CDDIS (prefer_gage but GAGE failed) -> keep it
    if have_cddis:
        n = have_cddis[0]
        post(os.path.join(d, n), cfg)
        return dict(doy=doy, status="skip", file=n, source="CDDIS",
                    rinex="2" if n == c_r2 else "3",
                    reason="GAGE not obtained: " + outcomes[-1][1])

    # ---- CDDIS
    if not cfg.no_cddis:
        base = CDDIS_DIR.format(**kw)
        for n, ver in ((c_r2, "2"), (c_r3, "3")):
            cls, msg = fetch(base + n, os.path.join(d, n), ".gz")
            if cls == OK:
                post(os.path.join(d, n), cfg)
                return dict(doy=doy, status="ok", file=n, source="CDDIS", rinex=ver)
            outcomes.append((cls, f"CDDIS R{ver} {msg}"))

    # ---- classify the failure
    classes = {c for c, _ in outcomes}
    gage_cls = outcomes[0][0]
    cddis_cls = {c for c, _ in outcomes[1:]}
    if NETWORK in classes:
        fail = NETWORK                                   # worth retrying
    elif classes == {NOT_FOUND}:
        fail = NOT_FOUND                                 # every source said 404
    elif gage_cls == AUTH and cddis_cls <= {NOT_FOUND}:
        fail = "NOT_ON_CDDIS_GAGE_UNCHECKED"             # GAGE not tried / rejected
    else:
        fail = AUTH
    return dict(doy=doy, status=fail, reason="; ".join(m for _, m in outcomes))


# ================================================================ driver
def _pass(doys, cfg, token, label):
    res = {}
    print(f"--- {label}: {len(doys)} day(s)")
    with ThreadPoolExecutor(max_workers=cfg.workers) as ex:
        futs = {ex.submit(process_day, d, cfg, token): d for d in doys}
        for fut in as_completed(futs):
            try:
                r = fut.result()
            except Exception as e:           # never lose the whole run on one day
                r = dict(doy=futs[fut], status=NETWORK, reason=f"unexpected: {e!r}")
            res[r["doy"]] = r
            tag = f"{r.get('source', '')} R{r['rinex']}" if r.get("rinex") else ""
            print(f"[{r['doy']:03d}] {r['status']:<14} {tag:<9} "
                  f"{r.get('file', '')} {r.get('reason', '')}".rstrip(), flush=True)
    return res


def _run(cfg):
    os.makedirs(cfg.out, exist_ok=True)
    token = Token(cfg.token)
    if token.get():
        print("EarthScope token: found")
    else:
        print("EarthScope token: NOT found -> GAGE skipped.  Setup: pip install earthscope-cli ; es login")

    doys = sorted(set(cfg.days)) if getattr(cfg, "days", None) else list(range(cfg.start, cfg.end + 1))
    print(f"MCM4 {YEAR} DOY {_ranges(doys)} -> {cfg.out}"
          f"{'   [prefer_gage]' if cfg.prefer_gage else ''}\n")
    results = _pass(doys, cfg, token, "main pass")

    for i in range(1, NETWORK_PASSES + 1):
        retry = sorted(d for d, r in results.items() if r["status"] == NETWORK)
        if not retry:
            break
        print(f"\n{len(retry)} day(s) failed on network; waiting {PASS_PAUSE}s, then retry pass {i}")
        time.sleep(PASS_PAUSE)
        results.update(_pass(retry, cfg, token, f"retry pass {i}"))

    if token.dead and token.explicit is None and token.value is not None:
        print("\n! GAGE token rejected and could not be refreshed: run `es login` and re-run.")

    # ---- status file (merge with earlier runs)
    stat_path = os.path.join(cfg.out, f"status_{YEAR}.csv")
    fields = ["doy", "status", "file", "source", "rinex", "receiver", "note", "reason"]
    table = {}
    if os.path.exists(stat_path):
        with open(stat_path, newline="") as f:
            for row in csv.DictReader(f):
                table[int(row["doy"])] = row
    for d, r in results.items():
        row = {k: r.get(k, "") for k in fields}
        row["receiver"] = segment(d)
        row["note"] = "mixed day: receiver change 09:48 UTC" if d == CHANGE_DOY else ""
        if row["status"] == "skip" and d in table and table[d].get("status") == "ok":
            row["status"] = "ok"
        table[d] = row
    with open(stat_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for d in sorted(table):
            w.writerow(table[d])

    # ---- summary
    got = [r for r in results.values() if r["status"] in ("ok", "skip")]
    fails = sorted((r for r in results.values() if r["status"] not in ("ok", "skip")),
                   key=lambda r: r["doy"])
    n_gage = sum(r.get("source") == "GAGE" for r in got)
    n_r3 = sum(r.get("rinex") == "3" for r in got)
    n_oth = sum(r.get("source") == "other" for r in got)
    print(f"\nHave {len(got)}/{len(doys)} days  (GAGE {n_gage}, CDDIS {len(got) - n_gage - n_oth}, "
          f"other centres {n_oth}; "
          f"{n_r3} are RINEX 3 -> need obs-code mapping)")
    by_cls = {}
    for r in fails:
        by_cls.setdefault(r["status"], []).append(r["doy"])
    for cls, ds in by_cls.items():
        print(f"  {cls:<28} {len(ds):3d}: {_ranges(ds)}")
    hint = {
        NETWORK: "re-run later (connection problems)",
        NOT_FOUND: "not on any server checked -> probably a real data gap",
        "NOT_ON_CDDIS_GAGE_UNCHECKED": "CDDIS has no file and GAGE was not checked or refused; "
                                       "fix the token (es login) and re-run: GAGE may have them",
        AUTH: "check token (es login) / Earthdata _netrc",
    }
    for cls in by_cls:
        print(f"  -> {cls}: {hint.get(cls, '')}")

    # missing list for the WHOLE YEAR, from what is actually in the folder
    still = missing(cfg.out)
    miss = os.path.join(cfg.out, "missing_days.txt")
    if still:
        with open(miss, "w") as f:
            for d in still:
                r = table.get(d, {})
                f.write(f"{d:03d}\t{r.get('status', 'NOT_TRIED')}\t{r.get('reason', '')}\n")
        print(f"\nWhole year: {len(still)} day(s) still missing: {_ranges(still)}")
        print(f"List: {miss}   (find_mcm4_gap.search() reads the folder automatically)")
    else:
        if os.path.exists(miss):
            os.remove(miss)
        print("\nWhole year: all days present.")
    print(f"Status table: {stat_path}")
    return still


def _ranges(ds):
    ds = sorted(ds)
    out, s = [], None
    for i, d in enumerate(ds):
        if s is None:
            s = d
        if i == len(ds) - 1 or ds[i + 1] != d + 1:
            out.append(f"{s:03d}" if s == d else f"{s:03d}-{d:03d}")
            s = None
    return ", ".join(out)


def run(out=OUT_DIR, start=1, end=366, days=None, workers=3, token=None, no_cddis=False,
        prefer_gage=False, unzip=False, crx2rnx=None, split=False):
    """Notebook-friendly entry point. Returns the list of DOYs still missing (whole year).
    days=[...] overrides start/end, e.g. run(days=mcm.missing())."""
    return _run(argparse.Namespace(out=out, start=start, end=end, days=days, workers=workers,
                                   token=token,
                                   no_cddis=no_cddis, prefer_gage=prefer_gage, unzip=unzip,
                                   crx2rnx=crx2rnx, split=split))


def main():
    p = argparse.ArgumentParser(description="Download MCM4 2024 RINEX (GAGE first, CDDIS fallback)")
    p.add_argument("--out", default=OUT_DIR)
    p.add_argument("--start", type=int, default=1)
    p.add_argument("--end", type=int, default=366)
    p.add_argument("--days", type=int, nargs="+", default=None, help="explicit DOY list")
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--token", default=None)
    p.add_argument("--no-cddis", action="store_true")
    p.add_argument("--prefer-gage", action="store_true",
                   help="re-fetch CDDIS-only days from GAGE (CDDIS copy moved to _cddis_backup)")
    p.add_argument("--unzip", action="store_true")
    p.add_argument("--crx2rnx", default=None)
    p.add_argument("--split", action="store_true")
    cfg, _ = p.parse_known_args()          # ignore Jupyter's "-f kernel.json"
    return 1 if _run(cfg) else 0


if __name__ == "__main__":
    if "ipykernel" in sys.modules:
        main()
    else:
        sys.exit(main())
