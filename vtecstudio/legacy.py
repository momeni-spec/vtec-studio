"""Bridge to the original, validated modules in legacy/src (used unchanged).

load() puts legacy/src on the import path once and applies the same start-up as the notebooks
(gnss_comb.np_compat, gnss_comb.numba_fallback). find_obs_for(recipe) returns an observation-file finder that uses the
station profile and the folder settings of the program, so the legacy chain sees the same files as the data check.
"""
from __future__ import annotations

import fnmatch
import importlib
import os
import sys
from pathlib import Path

from .registry import ROOT

SRC = ROOT / "legacy" / "src"
OUTPUTS = ROOT / "legacy" / "outputs"
_STATE: dict = {}


def load(*names: str) -> list:
    """Imports legacy modules by name (e.g. load('batch', 'day_chain')). Start-up runs once per program run."""
    if not _STATE:
        if str(SRC) not in sys.path:
            sys.path.insert(0, str(SRC))
        from . import compat
        compat.apply()                               # library-version adaptations (pandas 3, numpy 2.4, ...)
        gc = importlib.import_module("gnss_comb")
        gc.np_compat()
        _STATE["numba"] = gc.numba_fallback()
    return [importlib.import_module(n) for n in names]


def numba_state() -> str:
    return str(_STATE.get("numba", "not loaded"))


DECODE_VERSION = 1                       # bump when the decoders change what they return


OBS_COLS = ("L1", "L2", "C1", "P1", "P2", "S1", "S2")


def zero_to_nan(df):
    """RINEX: a missing observation may be written as 0.0 instead of blank ("Missing observations are written as
    0.0 or blanks", RINEX 3.05 sect. 5.1). Real-time stream files do this (TRO1 2024, gl_Rinex: L2 = C2W = S2W = 0.000
    whenever L2 is not tracked); read as a value, one such epoch makes a 2.5e7 m geometry-free jump and the whole day
    impossible (VEq -5e7 TECU). A phase, code or SNR of exactly 0 is never a measurement: it becomes NaN here, after
    the decode and after the cache, for RINEX 2 and 3 alike. Returns (df, number of values replaced)."""
    import numpy as np
    n = 0
    for c in OBS_COLS:
        if c in df.columns:
            z = df[c].to_numpy() == 0
            k = int(np.count_nonzero(z))
            if k:
                df[c] = df[c].mask(z)
                n += k
    return df, n


def _decode_sig(path) -> dict:
    st = Path(path).stat()
    return {"name": Path(path).name, "size": st.st_size, "mtime_ns": st.st_mtime_ns, "v": DECODE_VERSION}


_KEEP = object()


def enable_rinex3(day_chain, cache_dir=_KEEP) -> None:
    """day_chain.decode reads RINEX 2.11 Hatanaka only; RINEX 3 files (.rnx / .crx, any compression) go through
    vtecstudio.rinex3 and leave as the same table (G and R rows, t = GPS seconds, sorted by sv, t).

    cache_dir: decoded days are kept there as Parquet (zstd, ~3 MB a day, exact round trip) keyed by the file's
    name, size and time; a later decode of the same file reads it (~0.05 s instead of 2-12 s). Layer 2 (L2.5) fills
    it, the daily processing reads it. Without pyarrow, or on any cache error, the file is decoded as before."""
    import numpy as np
    from . import rinex2plain, rinex3
    orig = getattr(day_chain, "_decode_rinex2", None) or day_chain.decode
    day_chain._decode_rinex2 = orig
    if cache_dir is not _KEEP:                 # a call without cache_dir leaves the current cache setting alone
        day_chain._decode_cache = Path(cache_dir) if cache_dir else None

    def raw_decode(path):
        if not rinex3.is_rinex3(path):
            if rinex2plain.is_plain_rinex2_obs(path):           # plain RINEX 2 (.o): read as CRINEX, same reader
                import tempfile
                with tempfile.TemporaryDirectory() as td:
                    df, info = orig(rinex2plain.plain_to_crinex(path, td))
                if isinstance(info, dict):
                    info = {**info, "file": Path(path).name, "plain_rinex2": True}
                return df, info
            return orig(path)
        raw, info = rinex3.read_obs3(path)
        df = raw[raw.sv.str[0].isin(["G", "R"])].copy()
        df["t"] = ((df.epoch - day_chain.GPS_EPOCH).dt.total_seconds()).round().astype(np.int64)
        df = df.sort_values(["sv", "t"]).reset_index(drop=True)
        df["sys"] = df.sv.str[0]
        return df, info

    def decode(path):
        cdir = getattr(day_chain, "_decode_cache", None)
        if cdir is None:
            return decode_nocache(path)
        import pickle
        import pandas as pd
        fp, fm = cdir / (Path(path).name + ".parquet"), cdir / (Path(path).name + ".meta")
        try:
            sig = _decode_sig(path)
            if fp.exists() and fm.exists():
                meta = pickle.loads(fm.read_bytes())
                if meta.get("sig") == sig:
                    day_chain._decode_hits = getattr(day_chain, "_decode_hits", 0) + 1
                    return _clean(pd.read_parquet(fp), meta["info"])
        except Exception:                                         # noqa: BLE001 - a bad cache file: decode again
            sig = None
        df, info = raw_decode(path)
        if sig is not None:
            try:
                cdir.mkdir(parents=True, exist_ok=True)
                tmp = fp.with_suffix(".tmp")
                df.to_parquet(tmp, compression="zstd", index=False)
                tmp.replace(fp)
                fm.write_bytes(pickle.dumps({"sig": sig, "info": info}))
            except Exception:                                     # noqa: BLE001 - no pyarrow / disk full: no cache
                pass
        return _clean(df, info)

    def _clean(df, info):
        df, nz = zero_to_nan(df)
        if nz and isinstance(info, dict):
            info = {**info, "zero_obs_as_missing": nz}
        return df, info

    def decode_nocache(path):
        return _clean(*raw_decode(path))
    day_chain.decode = decode


def decode_cache_dir(results, site) -> Path:
    """<results>/_station/<SITE>/decoded - one folder per station, all years."""
    return Path(results) / "_station" / str(site).upper() / "decoded"


def find_obs_for(recipe, profile):
    """finder(data, year, doy) -> Path | None with the profile patterns and the program's folder settings."""
    from datetime import date, timedelta
    from .datacheck import _fill
    spec = profile["data_items"]["obs"]

    def finder(data, year, doy):
        d = date(int(year), 1, 1) + timedelta(days=int(doy) - 1)
        tmpl = recipe.folders.get("obs") or spec["folder"]
        folder = Path(_fill(tmpl, recipe.site, d, recipe.data_root))
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            return None
        pats = [_fill(p, recipe.site, d, recipe.data_root) for p in spec["patterns"]]
        hit = None
        if getattr(recipe, "output_root", ""):                 # layer 2 chose the complete copy of this day
            from . import stationprod
            ch = stationprod.chosen_file(recipe.output_root, recipe.site, d.year, d.timetuple().tm_yday)
            if ch and ch in names:
                hit = ch
        hit = hit or next((n for p in pats for n in names if fnmatch.fnmatch(n, p)), None)
        return folder / hit if hit else None
    return finder
