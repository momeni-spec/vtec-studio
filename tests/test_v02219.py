"""v0.22.19 - SOD3 2024 products (17 Dec 2026), score 84: (1) N10 / problem 51: the run used elevation mask 20 deg, so
its daily processing lives in _cache/SOD3_2024__el20 (v0.22.14, one cache per configuration), but P3_04_C2 (receiver
DCB through the period) looked for the M3 day files only in the default cache _cache/SOD3_2024 -> 'no bias file of
4 · VTEC products for these days'. (2) User request: every part that stopped gets one sentence 'if you accept this
result, you miss ...', so the user can decide."""
import pandas as pd

from vtecstudio import registry, runcheck, stationchar as sc, workspace as ws


def _bias_files(days_dir, year=2024, doys=(1, 2)):
    days_dir.mkdir(parents=True, exist_ok=True)
    for d in doys:
        pd.DataFrame({"sv": ["G01", "G02"], "b_M3_mslm": [-10.0, -20.0]}).to_csv(
            days_dir / f"bias_{year}{d:03d}.csv", index=False)


def _sat_rows():
    return pd.DataFrame({"doy": [1, 1, 2, 2], "sv": ["G01", "G02", "G01", "G02"], "sys": "G",
                         "tecu_per_ns": [2.85] * 4, "sat_part_ns": [1.0, -1.0, 1.0, -1.0]})


def test_receiver_rows_read_the_configuration_cache(tmp_path):
    tagged = ws.cache_root(tmp_path, "SOD3", 2024, "el20") / "outputs" / "P3_01" / "days"
    _bias_files(tagged)
    assert not (ws.cache_root(tmp_path, "SOD3", 2024) / "outputs" / "P3_01" / "days").exists()
    Q = sc.model_receiver_rows(tmp_path, "SOD3", 2024, _sat_rows(), days_dir=tagged)       # the run passes its own
    assert Q is not None and len(Q) == 4 and Q.rec_M3_ns.notna().all()
    Q2 = sc.model_receiver_rows(tmp_path, "SOD3", 2024, _sat_rows())                      # station page: finds it
    assert Q2 is not None and len(Q2) == 4


def test_default_cache_is_preferred_when_it_has_files(tmp_path):
    d0 = ws.cache_root(tmp_path, "SOD3", 2024) / "outputs" / "P3_01" / "days"
    d1 = ws.cache_root(tmp_path, "SOD3", 2024, "el20") / "outputs" / "P3_01" / "days"
    _bias_files(d0)
    _bias_files(d1)
    assert sc.m3_days_dir(tmp_path, "SOD3", 2024) == d0
    assert sc.m3_days_dir(tmp_path, "SOD3", 2024, d1) == d1


def test_receiver_step_passes_the_run_cache():
    import inspect
    from vtecstudio.steps import p_receiver
    src = inspect.getsource(p_receiver.receiver_period)
    assert "ctx.cache_root(y)" in src and "days_dir=days_dir" in src


def test_if_accepted_sentence_in_the_summary():
    cat = registry.load()
    res = {"P3_03_T": "ok", "P3_04_C2": "error RuntimeError: no bias file", "P3_05_C1": "ok"}
    errs, _, _ = runcheck._step_lists(res, cat)
    e = errs[0]
    assert "If you accept: you miss the receiver DCB through the period" in e
    assert "VTEC product files (FINAL) and the other steps are complete" in e
    core = runcheck.if_accepted("P3_02_C2")
    assert "VTEC product is incomplete" in core and "M4" in core
    # a step others depend on names them
    s = runcheck.if_accepted("P3_02_C2", {"P3_02_C2": "error x", "P3_03_C1": "skipped"}, cat)
    assert "incomplete" in s


def test_if_accepted_station_check():
    c = runcheck.station(["L2.8 reference day: failed - OSError: blocked", "Station check done in 10 s"])
    assert any("reference-day figures only" in e for e in c["errors"])


def test_problem_codes_cover_every_operating_guide_problem():
    """docs/PROBLEM_CODES.md (user, 17 Dec): every numbered problem of the Operating guide has a code."""
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "docs"
    og = {int(m) for m in re.findall(r"^\| (\d+) \|", (root / "OPERATING_GUIDE.md").read_text(encoding="utf-8"), re.M)}
    pc = (root / "PROBLEM_CODES.md").read_text(encoding="utf-8")
    sec = pc.split("## Operating guide problem number -> code")[1]
    mapped = {int(x) for x in re.findall(r"\| (\d+) \| [A-Z]+-\d+", sec)}
    assert og and og <= mapped, sorted(og - mapped)
    codes = re.findall(r"^\| ([A-Z]+-\d\d) \|", pc, re.M)
    assert len(codes) == len(set(codes))                          # each code once


def test_summary_lines_carry_codes_that_exist_in_the_list():
    """v0.22.19 (user): the code in front of every summary line and a CODES line under the score; every code the
    program can give is documented in docs/PROBLEM_CODES.md."""
    import re
    from pathlib import Path
    from vtecstudio import problemcodes as pc
    doc = (Path(__file__).resolve().parents[1] / "docs" / "PROBLEM_CODES.md").read_text(encoding="utf-8")
    listed = set(re.findall(r"\b([A-Z]{3,4}-\d\d)\b", doc))
    used = {c for _, _, c in pc.RULES} | set(pc.FALLBACK.values()) | {c for _, c in pc.CAPS} | {"CAP-08"}
    assert used <= listed, sorted(used - listed)
    c = {"what": "4 · VTEC products", "score": 84, "grade": "MEDIUM", "parts": [("completion", 24, 25, "x")],
         "problems": [], "skipped": [], "capped": False,
         "errors": ["P3_04_C2 Receiver DCB ...: no bias file of 4 · VTEC products for these days"],
         "notes": ["M3 not usable on 4 day(s) (DOY 304)", "M4 bias reference from a wider window (DOY +-30 / +-45) on 66 "
                   "day(s)", "corrupt arcs removed before M4 (M3 unchanged): DOY 235 R04_0154"]}
    t = runcheck.box_text(c)
    assert "CODES: PRO-13 · NOTE-06 · NOTE-02 · NOTE-01 · CAP-08" in t
    assert "x PRO-13 · P3_04_C2" in t and "+ NOTE-02 · M4 bias reference" in t
    h = runcheck.box_html(c)
    assert "<b>Codes:</b> PRO-13 · NOTE-06" in h and "PRO-13 · P3_04_C2" in h
    assert pc.tag("PRO-13 · x", "errors") == "PRO-13 · x"                      # never coded twice
    assert pc.code_of("something nobody has seen", "errors") == "ERR-99"
    assert pc.code_of("L2.5: ... OSError: [WinError 4551] An Application Control policy", "errors") == "WIN-02"
