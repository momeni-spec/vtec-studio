"""P3_03_C1 - final export: the original cell (P3_03_export#0) with one choice made by the program, the level term L
of the VEq total uncertainty (sigma_tot = sqrt(sigma_formal^2 + L^2)).

L is a DAY-TO-DAY scatter (VEq - GIM), so it can only be measured on a long period. Option 'level_term':
  auto      measured if the run covers >= 60 days, otherwise the accepted COTE 2024 values (default)
  measured  always measured on the chosen days (the original behaviour)
  accepted  the accepted COTE 2024 year values: M4 MSLM 1.296, M3 MSLM 1.985 TECU (P3_03 Cell 1 user run 2026-11-21)

Model / geometry choice (section 5) -> the cell's own OPTIONS: 'groups' (p350 if the 350-km geometry is chosen, M0 if
M0 is chosen) and 'require_m4' (False if M4 is not chosen: M4 columns stay empty). M3 and MSLM are the base of the
product format and always written. If the column choice differs from the last export, the days are rewritten.
"""
import json
from ..registry import implements
from .cells import run_cell, run_year as _run_year

ACCEPTED_L = {"veq_M4_mslm": 1.296, "veq_M3_mslm": 1.985}
MIN_DAYS_MEASURED = 60
MIN_DAYS_OTHER = 20          # another station: COTE's L does not apply; measured from 20 days on (flagged in the log)


@implements("P3_03_C1")
def run(ctx):
    from ..registry import load
    step = load().steps["P3_03_C1"]
    mode = ctx.options("P3_03_C1").get("level_term", "auto")
    n = len(ctx.recipe.dates())
    other = ctx.recipe.site.upper() != "COTE"
    use_acc = mode == "accepted" or (mode == "auto" and n < (MIN_DAYS_OTHER if other else MIN_DAYS_MEASURED))
    ov = {"level_term": ACCEPTED_L} if use_acc else {}
    if other:                                 # COTE-specific checks / exclusions do not apply to another station
        ov.update(level_expected={}, gim_exclude=[])
        if not use_acc:
            ctx.log(f"level term L: measured on the {n} chosen days of {ctx.recipe.site.upper()} (the built-in "
                    "default values are not used)" + ("" if n >= MIN_DAYS_MEASURED else
                                         f"; with < {MIN_DAYS_MEASURED} days L is a first estimate"))
    groups = (["p350"] if "p350" in ctx.recipe.geometries else []) + (["M0"] if "M0" in ctx.recipe.models else [])
    ov.update(groups=groups, require_m4="M4" in ctx.recipe.models)
    cfg_file = ctx.year_root(_run_year(ctx)) / "outputs" / "FINAL" / "vtecstudio_export_choice.json"
    choice = {"groups": groups, "require_m4": "M4" in ctx.recipe.models}
    try:
        last = json.loads(cfg_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        last = None
    if last is not None and last != choice:
        ov["force"] = True
        ctx.log(f"column choice changed {last} -> {choice}: the chosen days are rewritten")
    ctx.log(f"product columns: MSLM M4 + M3 (base){' + ' + ', '.join(groups) if groups else ''}"
            f"{'' if choice['require_m4'] else ' (M4 not chosen: M4 columns empty)'}")
    if use_acc:
        ctx.log(f"level term L: built-in default values {ACCEPTED_L} TECU (from a one-year reference run)" +
                (f" ({n} days < {MIN_DAYS_MEASURED}: too few to measure a day-to-day scatter)" if mode == "auto" else ""))
        from .. import params as _params
        if _params.changed(ctx.recipe):
            ctx.log("NOTE: these L values were measured with the accepted processing parameters; with yours "
                    f"({_params.describe(ctx.recipe)}) sigma_tot is an approximation - process >= 60 days to measure L")
    figs = [f.id for f in step.figures if ctx.wants_figure(f.id)]
    res = run_cell(ctx, step.cell, figs, ov, all_figures=[f.id for f in step.figures])
    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    cfg_file.write_text(json.dumps(choice), encoding="utf-8")
    fix_readme(ctx)
    from .cells import mask_veq_gaps
    mask_veq_gaps(ctx)
    from .. import negflag                   # v0.22.11: neg_flag per epoch (values never clipped)
    negflag.apply(ctx)
    return res


def fix_readme(ctx) -> None:
    """final_export writes 'DOY 1-366' in the README header (a year run); write the days of this period."""
    from .. import workspace as ws
    y = ctx.years()[0]
    for f in (ctx.year_root(y) / "outputs" / "FINAL").glob("README_*.txt"):
        try:
            t = f.read_text(encoding="utf-8")
            doys = ws.doys_of(ctx.recipe, y)
            new = t.replace(f"{y} DOY 1-366.", f"{y} DOY {ws.compact_days(doys)} ({len(doys)} days).")
            site = ctx.recipe.site.upper()
            if site != "COTE":                      # final_export writes the station name of the original project
                import re
                new = new.replace("COTE_", f"{site}_").replace("COTE ", f"{site} ").replace("at COTE", f"at {site}") \
                         .replace("above COTE", f"above {site}")
                # findings of the COTE 2024 study that are not this station's
                new = re.sub(r"; GIM days [^\n]*excluded because the\n\s+GIM is poorly constrained near \w+ then\)",
                             ")", new)
                new = new.replace(" (~1.1-1.5 TECU)", "")
                new = re.sub(r"  NOT included: the systematic mean offset from the GIM \(below\).*?documented, not corrected\.",
                             "  NOT included: the systematic mean offset from the GIM (column mean (VEq - GIM) below);\n"
                             "           documented, not corrected.", new, flags=re.S)
                new = new.replace("its daily\n             absolute level scatters by ~2.6 slant TECU (P3_02 Cell 1).",
                                  "its daily\n             absolute level scatters from day to day (P3_02 Cell 1).")
            if new != t:
                f.write_text(new, encoding="utf-8")
        except OSError:
            pass
