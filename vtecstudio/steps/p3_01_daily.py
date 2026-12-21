"""P3_01_C2 - daily processing (M0 + M3, both geometries) with the original modules batch / day_chain.

Runs batch.run_days day by day (progress bar, Cancel) in the SHARED CACHE <results>/_cache/<SITE>_<year>/outputs/P3_01
(days/{tec,veq,bias,arcs}_YYYYDDD.*, batch_status.csv). A day is reused only if its input fingerprint (observation
file, navigation tables, systems, frozen choices, code - workspace.DailyFingerprint) matches the one stored when it was
processed; otherwise it is processed again (batch's own signature does not contain the systems). Days processed by an
earlier version (no fingerprint) are adopted if batch's signature matches. Afterwards the period folder gets its own
batch_status.csv with the chosen days only, so the later cells see exactly the chosen period.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .. import legacy
from .. import workspace as ws
from ..registry import implements


def frozen_file(ctx) -> Path:
    from .. import stationcfg
    return stationcfg.frozen_path(ctx.recipe, ctx.cache_root(ctx.years()[0]))


def frozen_choices(ctx) -> dict:
    return json.loads(frozen_file(ctx).read_text(encoding="utf-8"))


def contexts(ctx):
    """One batch.Context per year (they share the frozen choices)."""
    batch, day_chain = legacy.load("batch", "day_chain")
    day_chain.find_obs = legacy.find_obs_for(ctx.recipe, ctx.profile)     # program's folders / patterns
    legacy.enable_rinex3(day_chain, legacy.decode_cache_dir(ctx.recipe.output_root, ctx.recipe.site)
                         if getattr(ctx.recipe, "output_root", "") else None)  # RINEX 3 too; days decoded by layer 2
    from .. import stationcfg
    stationcfg.derive(ctx, say=ctx.log)                                   # another station: its own MW noise model
    tabs = ctx.shared.get("nav_tables") or {}
    FR = frozen_choices(ctx)
    from .. import params
    params.apply_modules(ctx.recipe)                     # elevation mask, shell, alpha (accepted values by default)
    systems = tuple(params.effective(ctx.recipe)["systems"])
    out = {}
    for year in sorted({d.year for d in ctx.recipe.dates()}):
        if year not in tabs:
            from .p1_nav import find_tables
            hit = find_tables(ctx, year)
            if hit is None:
                raise FileNotFoundError(f"navigation tables for {year} not available - run P1_05 first")
            tabs[year] = hit
        g, r = tabs[year]
        C = batch.Context(ctx.cache_root(year), ctx.recipe.data_root, FR, year,
                          nav_g=pd.read_csv(g), nav_r=pd.read_csv(r), systems=systems)
        out[year] = C
    return batch, out


STOP_AFTER_IMPOSSIBLE = 10       # days in a row with an impossible VEq after which the daily processing stops


def unhealthy_not_flagged(ctx, S, C, year):
    """The day flag 'nav' = more than 5 % of a system's observed epochs without a satellite position. A satellite that
    the broadcast message declares UNHEALTHY all day (e.g. G01 in 2024, G08 in maintenance) has no position by design:
    it is not a data problem of the day; nor is a satellite outside the navigation tables (GLONASS R25 / R26, not
    in the slots R01-R24). Such satellites are listed in nav_unhealthy and do not raise the flag; a
    satellite without ANY record keeps it (a real navigation gap). COTE keeps its accepted flags unless the option
    says 'ignore'."""
    T_y0 = (pd.Timestamp(f"{year}-01-01") - pd.Timestamp("1980-01-06")).total_seconds()
    nav = {"G": C.nav_g, "R": C.nav_r}
    S["nav_unhealthy"] = ""
    for i, r in S.iterrows():
        if not isinstance(r.get("nav_flag"), str) or not r.nav_flag.strip():
            continue
        t0 = T_y0 + (int(r.doy) - 1) * 86400.0
        unh, gap = [], []
        for sv in str(r.get("nav_sv_without_record") or "").split():
            q = nav[sv[0]]
            if not (q.sv == sv).any():                # not in the tables at all (e.g. GLONASS slots R25 / R26)
                unh.append(sv)
                continue
            q = q[(q.sv == sv) & (q.t > t0 - 7200) & (q.t < t0 + 86400 + 7200)]
            (unh if len(q) and not q.policy_ok.astype(bool).any() else gap).append(sv)
        S.at[i, "nav_unhealthy"] = " ".join(unh)
        if unh and not gap:
            S.at[i, "nav_flag"] = ""
    n = int((S.nav_unhealthy != "").sum())
    if n:
        ctx.log(f"nav flag: {n} days had only satellites declared unhealthy (or outside the tables) without a position "
                f"({', '.join(sorted(set(' '.join(S.nav_unhealthy).split())))}) - not flagged")
    return S


@implements("P3_01_C2")
def run_daily(ctx):
    batch, Cs = contexts(ctx)
    force = bool(ctx.options("P3_01_C2").get("force", False)) or bool(ctx.recipe.recompute_all)
    dates = ctx.recipe.dates()
    C0 = next(iter(Cs.values()))
    ctx.log(f"frozen choices hash {C0.fhash}; systems {C0.systems}; numba {legacy.numba_state()}; cache "
            f"{ctx.cache_root(dates[0].year)}")
    fps, stores, plans = {}, {}, {}
    for y in Cs:
        fps[y] = ctx.daily_fp(y)
        stores[y] = ws.daily_store(ctx.cache_root(y))
        stores[y].setdefault("days", {})
        plans[y] = ws.daily_plan(ctx.cache_root(y), y, ws.doys_of(ctx.recipe, y), fps[y], force)
        p = plans[y]
        ctx.log(f"{y}: {len(p['reuse'])} days reused (fingerprint matches), {len(p['adopt'])} processed by an earlier "
                f"version (adopted if the batch signature matches), {len(p['new'])} new, {len(p['changed'])} to "
                "recompute" + (" (you asked)" if force else " (inputs or settings changed)" if p["changed"] else ""))
    n = {"processed": 0, "reused": 0, "not_ok": 0, "impossible": 0}
    from .. import runcheck
    bad_run = 0                                   # processed days in a row with a physically impossible VEq
    for i, d in enumerate(dates):
        if ctx.cancel.is_set():
            ctx.log("cancelled by the user")
            break
        y, doy = d.year, d.timetuple().tm_yday
        C = Cs[y]
        ctx.progress(i / len(dates), f"{d} (DOY {doy:03d})")
        S, _ = batch.run_days([doy], C, force=doy in plans[y]["changed"], say=lambda m: ctx.log(m.strip()))
        r = S.iloc[0]
        if r.status == "ok" and bool(r.get("skipped", False)) and not runcheck.plausible(r.to_dict()):
            ctx.log(f"DOY {doy:03d}: the stored result is physically impossible (VEq "
                    f"{r.get('veq_M3_mean_mslm', np.nan):.4g} TECU) - not reused, computed again")
            S, _ = batch.run_days([doy], C, force=True, say=lambda m: ctx.log(m.strip()))
            r = S.iloc[0]
            ctx.shared.setdefault("redone_days", []).append(doy)      # the later steps recompute the period
        if r.status == "ok":
            n["reused" if bool(r.get("skipped", False)) else "processed"] += 1
            stores[y]["days"][str(doy)] = fps[y](y, doy)
            if runcheck.plausible(r.to_dict()):
                bad_run = 0
            else:                                 # the ionosphere cannot give this: say it at once, stop if it lasts
                n["impossible"] += 1
                bad_run += 1
                if n["impossible"] <= 3:
                    ctx.log(f"!! PROBLEM DOY {doy:03d}: VEq {r.get('veq_M3_mean_mslm', np.nan):.4g} TECU (GPS - "
                            f"GLONASS {r.get('GmR_veq_mean_mslm', np.nan):.4g}) is physically impossible "
                            f"(possible: {runcheck.VEQ_OK[0]:g} ... {runcheck.VEQ_OK[1]:g} TECU) - this day's "
                            "result is not usable")
                if bad_run >= STOP_AFTER_IMPOSSIBLE:
                    for yy, stv in stores.items():
                        ws.save_daily_store(ctx.cache_root(yy), stv)
                    raise RuntimeError(
                        f"stopped: {bad_run} days in a row give a physically impossible VEq (last DOY {doy:03d}: "
                        f"{r.get('veq_M3_mean_mslm', np.nan):.4g} TECU). The daily processing does not work for "
                        "these data - running the rest would only make wrong results. Send run_log.txt and one "
                        "observation file of these days.")
        else:
            n["not_ok"] += 1
            stores[y]["days"].pop(str(doy), None)
        if i % 10 == 9 or i == len(dates) - 1:
            for yy, stv in stores.items():
                ws.save_daily_store(ctx.cache_root(yy), stv)
    n.update(ref_processed(ctx, batch, Cs, fps, stores))   # v0.22.26 (B2): reference days for M4 only
    for y, C in Cs.items():                       # the period's own status file: the chosen days only
        S = pd.read_csv(C.status_file)
        dest = ctx.year_root(y) / "outputs" / "P3_01"
        dest.mkdir(parents=True, exist_ok=True)
        S = S[S.doy.isin(ws.doys_of(ctx.recipe, y))].copy()
        tcols = [c for c in ("decode_s", "nav_ipp_s", "detector_s", "m0_pytecgg_s", "geometry_s", "fits_s", "write_s",
                             "total_s") if c in S]
        if n["processed"] and tcols:                 # where the time of a day goes (median over the period)
            md = S[tcols].median()
            ctx.log("time per day (median, s): " + ", ".join(f"{c[:-2]} {md[c]:.1f}" for c in tcols))
        if ctx.recipe.site.upper() != "COTE" or ctx.options("P3_01_C2").get("nav_flag_unhealthy") == "ignore":
            S = unhealthy_not_flagged(ctx, S, C, y)
        S.to_csv(dest / "batch_status.csv", index=False)
        (dest / "frozen_phase3.json").write_bytes(frozen_file(ctx).read_bytes())      # read by the later cells
    ctx.progress(1.0, "done")
    return n


def ref_processed(ctx, batch, Cs, fps, stores) -> dict:
    """v0.22.26 (B2): for a short period with the option 'reference days', the days around it are processed into the
    shared daily cache (the same daily processing, settings and cache as the chosen days). They are NOT in the period's
    status file: no product, no figure, no flag of the period - P3_02_C2 finds them as neighbouring cached days (B1)
    and uses their M3 biases for the M4 reference only. Days without an observation file are skipped and counted."""
    from .. import shortperiod
    R = shortperiod.ref_days(ctx.recipe)
    if not R:
        return {}
    finder = legacy.find_obs_for(ctx.recipe, ctx.profile)
    res = {"ref_processed": 0, "ref_reused": 0, "ref_no_file": 0, "ref_not_ok": 0}
    tot = sum(len(v) for v in R.values())
    ctx.log(f"reference days (option of P3_01_C2, +-{shortperiod.ref_half(ctx.recipe)} days): {tot} day(s) around the "
            "period are processed for the M4 bias reference only (no product of these days)")
    k = 0
    for y, doys in R.items():
        if y not in Cs:
            continue
        C = Cs[y]
        plan = ws.daily_plan(ctx.cache_root(y), y, doys, fps[y], False)
        for doy in doys:
            if ctx.cancel.is_set():
                break
            k += 1
            ctx.progress(min(0.99, k / max(1, tot)), f"reference day DOY {doy:03d} ({k}/{tot})")
            if finder(ctx.recipe.data_root, y, doy) is None:
                res["ref_no_file"] += 1
                continue
            S, _ = batch.run_days([doy], C, force=doy in plan["changed"], say=lambda m: None)
            r = S.iloc[0]
            if r.status == "ok":
                res["ref_reused" if bool(r.get("skipped", False)) else "ref_processed"] += 1
                stores[y]["days"][str(doy)] = fps[y](y, doy)
            else:
                res["ref_not_ok"] += 1
                stores[y]["days"].pop(str(doy), None)
        ws.save_daily_store(ctx.cache_root(y), stores[y])
    ctx.log(f"reference days: {res['ref_processed']} processed, {res['ref_reused']} already in the cache, "
            f"{res['ref_no_file']} without an observation file, {res['ref_not_ok']} not usable")
    return res
