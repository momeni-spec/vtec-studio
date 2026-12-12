"""P3_01_C3 - quality flags: the ORIGINAL P3_01 Cell 3 (flags with GmR 5 TECU, satellite-bias stability, common bias
level, flagged-day diagnostics, GLONASS episodes, outages), adapted to the chosen period:
  - its fixed list of GLONASS episodes (R10 DOY 140-144, R23 46, ...) belongs to COTE 2024: other stations or years
    get none; for COTE 2024 it is reduced to the episodes inside the period (any length, a full year included);
  - if none is inside, section 4 (episodes) is replaced by an empty table, so the cell reaches its save section;
  - observation files of the episode days are found and read as in the daily processing (cells.OBS_CALLS).
"""
from ..registry import implements, load
from .cells import CELL_YEAR, run_cell, run_year, short_period_overrides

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
    ov.update(short_period_overrides(ctx, ["bias_min_days"]))
    return run_cell(ctx, step.cell, figs, ov or None, sections, all_figures=[f.id for f in step.figures])
