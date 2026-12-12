"""obsmask.py - per-day, per-satellite 30-s observation masks from the raw epoch lines, cached on disk.

    masks = load_or_build(obs_dir, cache_path, crx2_epochs)   # {doy: {sv: bool[2880]}}

First call reads the 366 CRINEX files with crx2_epochs.epoch_records (~2 min) and writes a compressed
cache (~5 MB); later calls load the cache in seconds. Delete the cache file to rebuild.
"""
import time
from pathlib import Path
import numpy as np
import pandas as pd

EP = 2880


def _norm_sv(s):
    s = str(s).strip()
    if len(s) == 3 and s[1] == " ":
        s = s[0] + "0" + s[2]
    if s[:1].isdigit():
        s = "G" + s.zfill(2)
    return s


def build_day(path, doy, crx2_epochs, year=2024):
    r = crx2_epochs.epoch_records(path)
    ep = r[0] if isinstance(r, tuple) else r
    satcol = "sats" if "sats" in ep.columns else next(
        c for c in ep.columns if ep[c].map(lambda v: isinstance(v, (list, tuple))).all())
    if len(ep) == EP:
        idx = np.arange(EP)
    else:
        tt = pd.to_datetime(ep["epoch"])
        idx = np.rint((tt - pd.Timestamp(year, 1, 1) - pd.Timedelta(days=doy - 1)).dt.total_seconds() / 30).astype(int).to_numpy()
    m = {}
    for k, lst in zip(idx, ep[satcol]):
        if 0 <= k < EP:
            for s in lst:
                s = _norm_sv(s)
                if s not in m:
                    m[s] = np.zeros(EP, bool)
                m[s][k] = True
    return m


def load_or_build(obs_dir, cache_path, crx2_epochs, ndays=366, year=2024, verbose=True):
    cache_path = Path(cache_path)
    if cache_path.exists():
        z = np.load(cache_path, allow_pickle=False)
        out = {}
        for d in range(1, ndays + 1):
            k = f"d{d:03d}"
            if k + "_sv" in z:
                svs = [str(s) for s in z[k + "_sv"]]
                bits = np.unpackbits(z[k + "_bits"], axis=1)[:, :EP].astype(bool)
                out[d] = dict(zip(svs, bits))
        if verbose:
            print(f"  observation masks loaded from cache {cache_path.name} ({len(out)} days)")
        return out
    t0, out, arrs = time.time(), {}, {}
    for d in range(1, ndays + 1):
        p = Path(obs_dir) / f"cote{d:03d}0.{year % 100:02d}d.gz"
        if not p.exists():
            continue
        m = build_day(p, d, crx2_epochs, year)
        out[d] = m
        svs = sorted(m)
        arrs[f"d{d:03d}_sv"] = np.array(svs)
        arrs[f"d{d:03d}_bits"] = np.packbits(np.array([m[s] for s in svs]), axis=1)
        if verbose and d % 61 == 0:
            print(f"  obs epochs: DOY {d} ({time.time() - t0:.0f} s)")
    np.savez_compressed(cache_path, **arrs)
    if verbose:
        print(f"  observation masks built in {time.time() - t0:.0f} s, cached in {cache_path}")
    return out
