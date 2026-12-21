"""v0.22.19 (user, 17 Dec 2026): every line of a summary box carries its code from docs/PROBLEM_CODES.md, e.g.
'PRO-13 · P3_04_C2 ...: no bias file ... -> If you accept: ...', and the box lists the codes of the run at the top,
so a user can look up any message directly. Matching is by the message text (first rule that matches); a line no rule
knows gets the group's '-99' code ('new - not in the list yet: send the log')."""
from __future__ import annotations

import re

# (section, regex, code) - order matters: the specific cause before the generic symptom
RULES = [
    ("any", r"DLL load failed", "WIN-01"),
    ("any", r"WinError 4551|Application Control|blocked this file|blocked by group policy", "WIN-02"),
    ("any", r"CERTIFICATE PROBLEM|CERTIFICATE_VERIFY_FAILED", "NET-01"),
    ("any", r"INTERNET INTERRUPTED|internet downloads failed", "NET-02"),
    ("any", r"OUT OF MEMORY|MemoryError|out of memory|3221225477", "MEM-02"),
    ("any", r"no bias file of 4", "PRO-13"),
    ("any", r"drop_corrupt_m3", "PRO-14"),
    ("any", r"GmR_veq_rms_mslm", "PRO-15"),
    ("any", r"[Rr]egression (FAILED|failed)", "PRO-16"),
    ("any", r"[Ss]tation position .*not found|position not found", "PRO-12"),
    ("any", r"[Ii]mportError|No module named", "ENV-01"),
    ("any", r"day-health table not made", "PRO-26"),
    ("any", r"^SHORT PERIOD", "NOTE-15"),
    ("any", r"M4 bias reference included \d+ neighbouring day", "NOTE-18"),
    ("any", r"M4 had no bias reference.* - expected: the period has", "NOTE-16"),
    ("any", r"with fewer than \d+ days the flags are not scored", "NOTE-17"),
    ("any", r"M4 was rebuilt without the corrupt arcs", "NOTE-13"),
    ("any", r"no quiet day available", "STO-05"),
    ("any", r"this results folder \(.*\) holds \d{4}, the storm window is in", "STO-06"),
    ("any", r"mean \(VEq - GIM\) without the hours that have no data|mean offsets \(VEq - GIM\) in the README", "DAT-07"),
    ("any", r"levelled-share flag ADAPTED", "NOTE-12"),
    # station check
    ("any", r"L2\.5 STOPPED|^L2\.5: the same error|the same error on DOY", "STA-01"),
    ("any", r"could not be decoded", "STA-02"),
    ("any", r"Receiver DCB differs from the GIM", "STA-03"),
    ("any", r"Reference day: calibrated VTEC", "STA-04"),
    ("any", r"^L2\.8", "STA-05"),
    ("any", r"full report failed", "STA-09"),
    ("any", r"^L2\.\d+[^:]*: missing days", "STA-07"),
    # products: problems
    ("any", r"physically impossible VEq", "PRO-02"),
    ("any", r"differs from the CODE GIM by", "PRO-03"),
    ("any", r"carry a quality flag", "PRO-04"),
    ("any", r"of the daily processing stopped with an error", "PRO-05"),
    ("any", r"have NO final VTEC product|these steps ran on only", "PRO-06"),
    ("any", r"the year table .* was made by an earlier, shorter run|made from fewer days", "PRO-07"),
    ("any", r"M4 had no bias reference", "PRO-10"),
    ("any", r"^E4 .*(implausible|not usable)|E4 implausible", "PRO-11"),
    ("any", r"^M4 .*not usable", "PRO-08"),
    # notes
    ("any", r"^(M3|M0)[^:]* not usable", "NOTE-06"),
    ("any", r"CORRUPT ARC|corrupt arcs? removed", "NOTE-01"),
    ("any", r"wider window", "NOTE-02"),
    ("any", r"iterative M4", "NOTE-03"),
    ("any", r"receiver-bias step|receiver bias step", "NOTE-04"),
    ("any", r"negative VEq", "NOTE-05"),
    ("any", r"GPS only", "NOTE-08"),
    ("any", r"no longer flagged", "NOTE-09"),
    # data, gaps
    ("any", r"have no observation file", "DAT-06"),
    ("gaps", r".", "DAT-07"),
    ("any", r"not supported by data|VEq left empty", "DAT-07"),
    # skip reasons
    ("any", r"skipped: needs|: needs [A-Z0-9_]+$|^[A-Z0-9_]+ .*: needs ", "SKP-01"),
    ("any", r"not wired", "SKP-02"),
    ("any", r"not available", "SKP-03"),
    ("any", r"no other GIM centre", "SKP-04"),
]
FALLBACK = {"problems": "PRO-99", "errors": "ERR-99", "skipped": "SKP-99", "notes": "NOTE-99", "gaps": "DAT-07",
            "nodata": "DAT-06"}
CAPS = [(r"physically impossible", "CAP-01"), (r"at most 45", "CAP-02"), (r"at most 74 because E4|E4 itself", "CAP-05"),
        (r"at most 74", "CAP-03"), (r"at most 84 because a model", "CAP-04"), (r"position", "CAP-06"),
        (r"at most 94", "CAP-07")]
_CODE = re.compile(r"^[A-Z]{3,4}-\d\d · ")
_RX = [(sec, re.compile(rx), code) for sec, rx, code in RULES]


def code_of(text: str, section: str = "problems") -> str:
    t = str(text)
    for sec, rx, code in _RX:
        if sec in ("any", section) and rx.search(t):
            if sec == "gaps" and section != "gaps":
                continue
            return code
    return FALLBACK.get(section, "ERR-99")


def tag(text: str, section: str) -> str:
    """'CODE · text' (unchanged when it already starts with a code)."""
    t = str(text)
    return t if _CODE.match(t) else f"{code_of(t, section)} · {t}"


def cap_code(c: dict) -> str:
    why = str(c.get("cap_reason") or "")
    for rx, code in CAPS:
        if why and re.search(rx, why):
            return code
    return "CAP-08" if c.get("errors") and c.get("score", 0) <= 84 else ""


def label(c: dict) -> dict:
    """A copy of a summary dict with every line coded and c['codes'] = the run's codes in box order."""
    d = dict(c)
    codes = []
    for key in ("nodata", "problems", "errors", "skipped", "gaps", "notes"):
        items = [tag(x, "gaps" if key == "gaps" else key) for x in (c.get(key) or [])]
        if key in c:
            d[key] = items
        codes += [x.split(" · ", 1)[0] for x in items]
    cc = cap_code(c)
    if cc:
        codes.append(cc)
    d["codes"] = list(dict.fromkeys(codes))
    return d
