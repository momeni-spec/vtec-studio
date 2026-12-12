"""Per-station frozen choices: the slip detector's Melbourne-Wubbena noise model measured on the station's own data.

The frozen file of COTE 2024 (legacy/outputs/frozen_phase3.json) contains two tables of the MW noise (WL cycles) as a
function of the C/N0 S1 (and of the time since acquisition), measured on COTE's receiver. The detector flags a slip
when an MW step exceeds k_sig (5) x that noise. Another receiver can be noisier at the same C/N0 (POTS, JAVAD TRE_3:
GLONASS 2-3 x COTE's) -> false alarms -> needless arc cuts.

For a station other than COTE the program writes <results>/_cache/<SITE>_<year>/frozen_phase3_<SITE>.json: a copy of
COTE's file in which every noise value is max(COTE's value, the station's own value). The station's value is the
robust sigma of the 30-s MW differences / sqrt(2) in the same C/N0 bin, from up to 3 of the chosen days (first,
middle, last; at least 200 differences per bin). Never lower than COTE's: a quieter receiver keeps COTE's thresholds.
Everything else in the file (code pins, GLONASS channels, levelling prior, calibration) is unchanged.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

TEMPLATE_SITE = "COTE"
MIN_N = 200


def legacy_frozen() -> Path:
    from . import legacy
    return legacy.OUTPUTS / "frozen_phase3.json"


def station_file(cache: Path, site: str) -> Path:
    return Path(cache) / f"frozen_phase3_{site.upper()}.json"


def frozen_path(recipe, cache: Path) -> Path:
    """The frozen file a run uses: the step option if set; COTE's for COTE or when the option says 'cote';
    otherwise the station's own file when it exists (made by derive())."""
    o = recipe.step_options.get("P3_01_C2") or {}
    if o.get("frozen_file"):
        return Path(o["frozen_file"])
    if recipe.site.upper() == TEMPLATE_SITE or o.get("noise_model", "auto") == "cote":
        return legacy_frozen()
    f = station_file(cache, recipe.site)
    return f if f.exists() else legacy_frozen()


def _rs(x) -> float:
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    return 1.4826 * float(np.median(np.abs(x - np.median(x)))) / np.sqrt(2) if len(x) else np.nan


def _bin(label: str):
    lo, hi = (float(v) for v in label.strip("([])").split(","))
    return lo, hi


def measure(day_chain, files: list, k_map: dict) -> pd.DataFrame:
    """30-s MW differences with S1 and system from the given observation files."""
    out = []
    for f in files:
        df, _ = day_chain.decode(f)
        df = day_chain.combos(df, k_map)
        d = df.groupby("sv").mw.diff()
        dt = df.groupby("sv").t.diff()
        q = df.assign(dmw=d)[(dt == 30) & d.notna() & df.S1.notna()]
        out.append(q[["sys", "S1", "dmw"]])
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=["sys", "S1", "dmw"])


def derive(ctx, say=print) -> Path | None:
    """Writes the station's frozen file if it does not exist (or the option asks to measure again). Returns its path."""
    site = ctx.recipe.site.upper()
    o = ctx.options("P3_01_C2")
    if site == TEMPLATE_SITE or o.get("frozen_file") or o.get("noise_model", "auto") == "cote":
        return None
    y = ctx.years()[0]
    dest = station_file(ctx.cache_root(y), site)
    from . import stationchar, stationprod
    l25_file = stationprod.root(getattr(ctx.recipe, "output_root", "") or ".", site, y) / "tables" / \
        f"L2_5_mw_noise_vs_s1_{y}.csv"
    l25 = stationchar.noise_table(getattr(ctx.recipe, "output_root", "") or ".", site, y)
    newer = l25 is not None and dest.exists() and l25_file.stat().st_mtime > dest.stat().st_mtime
    if dest.exists() and not o.get("remeasure_noise") and not newer:
        return dest
    if l25 is not None and (l25.n >= MIN_N).any():
        return _from_l25(l25, dest, site, l25_file, say)
    from . import legacy
    _, day_chain = legacy.load("batch", "day_chain")
    legacy.enable_rinex3(day_chain)
    find = legacy.find_obs_for(ctx.recipe, ctx.profile)
    dates = ctx.recipe.dates()
    pick = sorted({dates[0], dates[len(dates) // 2], dates[-1]})
    files = [f for d in pick if (f := find(ctx.recipe.data_root, d.year, d.timetuple().tm_yday)) is not None]
    if not files:
        return None
    FR = json.loads(legacy_frozen().read_text(encoding="utf-8"))
    say(f"slip-detector noise model of {site}: measuring the MW noise on {len(files)} days "
        f"({', '.join(Path(f).name for f in files)})")
    Q = measure(day_chain, files, FR["glonass_k"])
    det = FR["detector_A"]
    rows = []
    for key, col in (("mw_noise_model", "sigma_WLcyc"), ("mw_noise_vs_s1", "sigma")):
        tab = pd.DataFrame(det[key])
        for i, r in tab.iterrows():
            lo, hi = _bin(r.S1_bin)
            m = Q[(Q.sys == r.sys) & (Q.S1 > lo) & (Q.S1 <= hi)]
            if len(m) >= MIN_N:
                own = _rs(m.dmw)
                if np.isfinite(own) and own > r[col]:
                    tab.loc[i, col] = round(own, 5)
                if key == "mw_noise_vs_s1":
                    rows.append((r.sys, r.S1_bin, len(m), float(r[col]), own))
        det[key] = tab.to_dict("records")
    FR["station_noise_model"] = {
        "site": site, "files": [Path(f).name for f in files], "rule": "max(reference value, station value) per S1 bin",
        "bins": [{"sys": s, "S1_bin": b, "n": n, "cote": c, "station": round(v, 5)} for s, b, n, c, v in rows]}
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(FR, indent=1), encoding="utf-8")
    for s in ("G", "R"):
        rr = [x for x in rows if x[0] == s]
        if rr:
            ratio = np.nanmedian([v / c for _, _, _, c, v in rr if c > 0])
            say(f"  {'GPS' if s == 'G' else 'GLONASS'}: station / reference MW noise, median over C/N0 bins = {ratio:.2f}"
                + (" -> thresholds raised" if ratio > 1.05 else " -> reference thresholds kept"))
    say(f"station frozen choices: {dest}")
    return dest


def _from_l25(l25: pd.DataFrame, dest: Path, site: str, src: Path, say=print) -> Path:
    """Station frozen file from the layer-2 noise model (L2.5, every day of the station's period) - same rule:
    max(COTE value, station value) per S1 bin, only bins with at least MIN_N 30-s differences."""
    FR = json.loads(legacy_frozen().read_text(encoding="utf-8"))
    det = FR["detector_A"]
    own = {(r.sys, r.S1_bin): float(r.sigma_station) for r in l25.itertuples()
           if r.n >= MIN_N and np.isfinite(r.sigma_station)}
    rows = []
    for key, col in (("mw_noise_model", "sigma_WLcyc"), ("mw_noise_vs_s1", "sigma")):
        tab = pd.DataFrame(det[key])
        nmap = l25.set_index(["sys", "S1_bin"]).n
        for i, r in tab.iterrows():
            v = own.get((r.sys, r.S1_bin))
            cote = float(r[col])
            if v is not None and v > cote:
                tab.loc[i, col] = round(v, 5)
            if key == "mw_noise_vs_s1" and v is not None:
                rows.append((r.sys, r.S1_bin, int(nmap.loc[(r.sys, r.S1_bin)]), cote, v))
        det[key] = tab.to_dict("records")
    FR["station_noise_model"] = {
        "site": site, "files": [], "source": str(src), "rule": "max(reference value, station value) per S1 bin",
        "bins": [{"sys": s, "S1_bin": b, "n": n, "cote": c, "station": round(v, 5)} for s, b, n, c, v in rows]}
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(FR, indent=1), encoding="utf-8")
    for s in ("G", "R"):
        rr = [x for x in rows if x[0] == s]
        if rr:
            ratio = np.nanmedian([v / c for _, _, _, c, v in rr if c > 0])
            say(f"  {'GPS' if s == 'G' else 'GLONASS'}: station / reference MW noise (layer 2, L2.5), median over C/N0 bins = "
                f"{ratio:.2f}" + (" -> thresholds raised" if ratio > 1.05 else " -> reference thresholds kept"))
    say(f"station frozen choices from the layer-2 noise model: {dest}")
    return dest
