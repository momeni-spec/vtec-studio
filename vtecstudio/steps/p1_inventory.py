"""P1_01 - file inventory: one row per day and data item (file name, size, gzip check)."""
from __future__ import annotations

import gzip
import zlib

import pandas as pd

from .. import datacheck
from ..registry import implements, load


def _gzip_ok(path) -> str:
    try:
        with gzip.open(path, "rb") as fh:
            while fh.read(1 << 20):
                pass
        return "ok"
    except (OSError, EOFError, zlib.error) as e:
        return f"bad: {e}"


@implements("P1_01")
def run(ctx):
    cat = load()
    status = datacheck.check(ctx.recipe, cat, ctx.plan)
    rows = []
    for st in status:
        rows.append(dict(item=st.id, label=st.label, needed=st.needed, found=st.found,
                         missing=datacheck.compact(st.missing), folder=st.folder))
    T = pd.DataFrame(rows)
    out = ctx.year_root(ctx.recipe.dates()[0].year) / "outputs" / "P1_01"
    out.mkdir(parents=True, exist_ok=True)
    ctx.save_table(T, out / "inventory_summary.csv")
    ctx.log("inventory: " + "; ".join(f"{r.item} {r.found}/{r.needed}" for r in T.itertuples()))
    # gzip integrity of the observation files (the slow part: reads every file once)
    import fnmatch, os
    from pathlib import Path
    prof = ctx.profile["data_items"]["obs"]
    dates = ctx.recipe.dates()
    det = []
    for i, d in enumerate(dates):
        if ctx.cancel.is_set():
            break
        folder = Path(datacheck._fill(ctx.recipe.folders.get("obs") or prof["folder"], ctx.recipe.site, d, ctx.recipe.data_root))
        pats = [datacheck._fill(p, ctx.recipe.site, d, ctx.recipe.data_root) for p in prof["patterns"]]
        try:
            names = os.listdir(folder)
        except OSError:
            names = []
        hit = next((n for p in pats for n in names if fnmatch.fnmatch(n, p)), None)
        row = dict(date=d.isoformat(), doy=d.timetuple().tm_yday, file=hit or "", size_kb=None, gzip="")
        if hit:
            f = folder / hit
            row["size_kb"] = round(f.stat().st_size / 1024, 1)
            row["gzip"] = _gzip_ok(f) if hit.lower().endswith(".gz") else "not gz"
        det.append(row)
        ctx.progress((i + 1) / len(dates), f"{d}")
    D = pd.DataFrame(det)
    ctx.save_table(D, out / "inventory_obs_days.csv")
    bad = int(D.gzip.str.startswith("bad").sum()) if len(D) else 0
    return {"days": len(D), "obs_found": int((D.file != "").sum()) if len(D) else 0, "bad_gzip": bad}
