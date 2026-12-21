"""P3_01_C3 - quality flags: the ORIGINAL P3_01 Cell 3 (flags with GmR 5 TECU, satellite-bias stability, common bias
level, flagged-day diagnostics, GLONASS episodes, outages), adapted to the chosen period:
  - its fixed list of GLONASS episodes (R10 DOY 140-144, R23 46, ...) belongs to COTE 2024: other stations or years
    get none; for COTE 2024 it is reduced to the episodes inside the period (any length, a full year included);
  - if none is inside, section 4 (episodes) is replaced by an empty table, so the cell reaches its save section;
  - observation files of the episode days are found and read as in the daily processing (cells.OBS_CALLS).
"""
from ..registry import implements, load
from .cells import CELL_YEAR, run_cell, run_year, short_period_overrides

FLAG_RULES = {"mw_exceed_x_median": 3.0, "robust_z": 4.0, "gmr_rms_abs": 5.0, "levelled_min_pct": 95.0}   # the cell's
LEVELLED_ADAPT_SHARE = 0.5      # the fixed 95 % flags more than half of the days -> it is the station's normal level
LEVELLED_Z = 4.0                # then: flag below median - 4 robust sd (the cell's robust-z rule for the other columns)


def levelled_rule(status_csv, doys=None) -> dict:
    """v0.22.21 (VARS 2024, problem 52): the cell flags a day when less than 95 % of its dual-frequency epochs are
    levelled - a fixed number of the original station. VARS levels about 93 % on EVERY day, so 357 of 359 days were
    flagged 'detector:levelled': M4 found 1 unflagged reference day (M4 = M3, the GIM re-check said so), the storm
    analysis found no quiet day. When the fixed rule flags more than half of the days, the threshold becomes the
    station's own: median - 4 robust sd of the daily share (never above 95). Stations where 95 % flags at most half of
    the days keep exactly the original rule. Nothing of the data is changed - only which days count as flagged."""
    import numpy as np
    import pandas as pd
    out = {"adapted": False, "threshold": FLAG_RULES["levelled_min_pct"],
           "text": "levelled-share flag: the original rule (below 95 % of the epochs levelled)"}
    try:
        S = pd.read_csv(status_csv)
    except (OSError, ValueError, TypeError):
        return out
    if "pct_levelled" not in S:
        return out
    if "status" in S:
        S = S[S.status.astype(str) == "ok"]
    if doys and "doy" in S:
        S = S[S.doy.isin(list(doys))]
    v = pd.to_numeric(S.pct_levelled, errors="coerce").dropna()
    if len(v) < 10:
        return out
    share = float((v < FLAG_RULES["levelled_min_pct"]).mean())
    if share <= LEVELLED_ADAPT_SHARE:
        out["text"] += f" - it flags {100 * share:.0f} % of the days, kept"
        return out
    med = float(v.median())
    rsd = float(1.4826 * (v - med).abs().median())
    thr = round(min(FLAG_RULES["levelled_min_pct"], med - LEVELLED_Z * max(rsd, 0.1)), 2)
    out.update(adapted=True, threshold=thr,
               text=(f"levelled-share flag ADAPTED to the station: below 95 % would flag {100 * share:.0f} % of the "
                     f"days (the station's daily share: median {med:.2f} %, robust sd {rsd:.2f}); a day is now flagged "
                     f"below {thr:.2f} % (median - {LEVELLED_Z:g} robust sd) - nothing of the data is changed"))
    return out


EPISODES = {"R10": [140, 141, 142, 143, 144], "R23": [46], "R13": [200, 208, 209], "R11": [18], "R07": [114],
            "R08": [144], "R22": [363]}                    # = the cell's OPTIONS (P1.05 Cell 2)


@implements("P3_01_C3")
def run(ctx):
    step = load().steps["P3_01_C3"]
    doys = {d.timetuple().tm_yday for d in ctx.recipe.dates() if d.year == run_year(ctx)}
    # the episodes are COTE 2024's own (P1_05 Cell 2): other stations or years start with none
    ep = EPISODES if (run_year(ctx) == CELL_YEAR and ctx.recipe.site.upper() == "COTE") else {}
    inside = {sv: [d for d in dd if d in doys] for sv, dd in ep.items()}
    inside = {sv: dd for sv, dd in inside.items() if dd}
    sections = {}
    # the same rule for every period length (v0.21: a full year of another station got the cell's COTE list)
    if inside:
        ctx.log(f"GLONASS episodes inside the period: {inside}")
    else:
        sections["4. GLONASS episodes"] = (
            "T0y = day_chain.t_day0(YEAR, 1)\n"
            "E = pd.DataFrame(columns=['sv', 'doy'])\n"
            "print('GLONASS episodes: no episode list for this station and period (the list in the original cell "
            "belongs to the original study: its station, 2024) - section skipped')")
    figs = [f.id for f in step.figures if ctx.wants_figure(f.id)]
    ov = {"episodes": inside}
    p01 = (ctx.year_root(run_year(ctx)) / "outputs" / "P3_01") if hasattr(ctx, "year_root") else None
    rule = levelled_rule(p01 / "batch_status.csv", doys) if p01 else levelled_rule(None)
    if rule["adapted"]:                               # v0.22.21 (VARS 2024): see levelled_rule
        ov["flag_rules"] = dict(FLAG_RULES, levelled_min_pct=rule["threshold"])
    ctx.log(rule["text"])
    try:                                              # for the summary (runcheck: a note when adapted)
        import json as _j
        if p01 is not None and p01.is_dir():
            (p01 / "flag_rule.json").write_text(_j.dumps(rule), encoding="utf-8")
    except OSError:
        pass
    ov.update(short_period_overrides(ctx, ["bias_min_days"]))
    return run_cell(ctx, step.cell, figs, ov or None, sections, all_figures=[f.id for f in step.figures])
