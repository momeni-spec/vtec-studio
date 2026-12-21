"""Short periods (v0.22.24, HYDE 2026 one-day test): what needs more days, which figures are drawn, how the score
counts. Nothing here changes a period of 31 days or more (every figure drawn, every part counted, no notice).

C  needs()          the parts that need more days than the period has (notice in 4.1 / 4.7 and the run log)
F  FIG_MIN_DAYS     figures that show days through the period; below the minimum they are not drawn (log line with
                    the reason; their tables / CSV are still written)
D  SHORT_SCORE      below this many days the flags part of the score is 'not applicable' and the score is rescaled
"""
from __future__ import annotations

FULL = 31               # from this many days on: no notice, every figure, normal score
SHORT_SCORE = 10        # below this: flags part not applicable (the robust-z flags compare a day with the others)

# figure -> minimum number of chosen days (from the HYDE one-day log: one point, one row or one column below that)
FIG_MIN_DAYS = {
    "FA": 2,                                            # VEq step at 00 UT between consecutive days
    "F02": 5, "F03": 5, "F19b": 5, "FR4": 5, "F01": 5, "F06": 5, "F07": 5,      # one value per day through the period
    "FS1": 7, "FS2": 7, "FS3": 7, "FE2": 7, "FR1": 7, "FR5": 7, "FR6": 7, "FH1": 7,   # day x UT / satellite x day maps
    "F14a": 10,                                         # 10-day quiet and storm windows
    "F25": 31, "F25b": 31, "F25d": 31,                  # DDM occurrence rates per month
}

# part -> (days needed, what happens with fewer)
PARTS = [
    ("Bias model M4", 10, "each satellite needs >= 10 unflagged days within +-15 days; with fewer, M4 = M3 "
                          "(the day's own level, not stabilised)"),
    ("Quality flags (P3_01)", 10, "the flags compare each day with the other days of the period"),
    ("Station-relative levelled-share threshold", 10, "the fixed 95 % rule is used"),
    ("GIM analyses and regression (P3_02)", 5, "'nothing to analyse' - the daily comparison is still made"),
    ("ROTI-H quiet reference", 7, "needs >= 3 quiet days within +-15 days; the ratio columns and FH2 stay empty"),
    ("Storm analysis (5)", 11, "needs 5 quiet reference days within +-15 days of the storm"),
    ("Level term L of the total uncertainty", 60, "a built-in default is used"),
]


def fig_min(fid: str) -> int:
    return int(FIG_MIN_DAYS.get(fid, 1))


def fig_ok(fid: str, n_days: int) -> bool:
    return int(n_days) >= fig_min(fid)


def fig_reason(fid: str, n_days: int) -> str:
    return f"{fid} not drawn: needs >= {fig_min(fid)} days, the period has {n_days}"


def needs(n_days: int) -> list[tuple[str, int, str]]:
    """The parts that need more days than the period has (empty for >= FULL days except the level term)."""
    if n_days >= FULL:
        return []
    return [p for p in PARTS if n_days < p[1]]


def notice_lines(n_days: int) -> list[str]:
    """Plain lines of the short-period notice (4.1 / 4.7 / run log); [] for a period of FULL days or more."""
    nd = needs(n_days)
    if not nd:
        return []
    out = [f"SHORT PERIOD: {n_days} day{'s' if n_days != 1 else ''} chosen. The daily product (M3, M0, E4, ROTI, export) "
           f"is complete; these parts need more days:"]
    out += [f"  - {name}: >= {k} days - {what}" for name, k, what in nd]
    figs = sorted(f for f in FIG_MIN_DAYS if not fig_ok(f, n_days))
    if figs:
        out.append(f"  - figures not drawn (one point / row / column only): {', '.join(figs)}")
    out.append("  Recommended: about +-15 days around the days of interest (31 days) for M4, flags and storms - or the "
               "option 'reference days' of P3_01_C2 (+-15 / +-30 days processed for the M4 bias reference only).")
    return out


def ref_half(recipe) -> int:
    """v0.22.26 (B2): +-days of reference days chosen in P3_01_C2 (0 = off); only for a period shorter than FULL."""
    try:
        h = int(str((recipe.step_options.get("P3_01_C2") or {}).get("ref_days_around", "0") or "0"))
    except ValueError:
        return 0
    try:
        n = len(recipe.dates())
    except ValueError:
        return 0
    return h if 0 < n < FULL else 0


def ref_days(recipe) -> dict[int, list[int]]:
    """{year: [doy, ...]} reference days within ref_half() of the chosen days, the chosen days excluded, inside the
    same year (the daily cache is per year)."""
    from datetime import date, timedelta
    h = ref_half(recipe)
    if not h:
        return {}
    chosen = set(recipe.dates())
    out: dict[int, set] = {}
    for d in chosen:
        for k in range(-h, h + 1):
            e = d + timedelta(days=k)
            if e not in chosen and e.year == d.year:
                out.setdefault(e.year, set()).add(e.timetuple().tm_yday)
    return {y: sorted(v) for y, v in sorted(out.items())}
