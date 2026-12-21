"""Where results live, and what can be reused (v0.4).

    <results>\\
       COTE_2024_DOY050-075\\            ONE FOLDER PER STATION, YEAR AND PERIOD (+ optional run name)
           outputs\\FINAL\\                the VTEC product of these days
           outputs\\FIGURES\\              the figures ticked in the last run (only those)
           outputs\\logs\\                 the HTML reports of the last run
           outputs\\P1_01, P3_01 ... P3_03 intermediate tables of THIS period (flags, GIM comparison, M4, ...)
           outputs\\P3_01\\days, P1_05     links to the shared cache (below), not copies
           runs\\<date_time>\\              recipe.json (all settings), run_log.txt, plan.txt, executed_cells\\
       _cache\\COTE_2024\\outputs\\        shared, expensive, period-independent work:
           P3_01\\days, batch_status.csv  the daily processing (M0 + M3), one set of files per day
           P1_05\\                         the screened navigation tables
           vtecstudio_cache.json         one fingerprint per processed day

Reuse rules
  * A processed day in the cache is reused only if its fingerprint matches: observation file (name, size, time),
    navigation tables, satellite systems, frozen choices, program code. Otherwise the day is processed again.
  * Every step of a period has a fingerprint: its code, its options, the models and geometries, the days, the
    fingerprints of the daily processing of those days and of the steps it reads. If a fingerprint differs from the
    last run of this folder, the step recomputes everything for the period ('force'); if it matches, the step's
    own restart logic reuses what it saved. 'Recompute everything' (last panel) forces every step and every day.
  * The results of a period depend only on that period and the settings: the flags, the M4 window and the yearly
    statistics see the chosen days only, never days left in the cache by other runs.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import time
from datetime import date, timedelta
from pathlib import Path

from .registry import ROOT

CACHE_DIR = "_cache"
DAILY_STORE = "vtecstudio_cache.json"
STEP_STORE = "vtecstudio_steps.json"
DAILY_STEP = "P3_01_C2"
# what 'recompute' means for each original cell (their own OPTIONS)
FORCE_OPTS = {"P3_02_C1": {"reuse": False}, "P3_02_C2": {"force": True}, "P3_03_C1": {"force": True},
              "P3_03_C4": {"use_cache": False}, "P3_03_C5": {"overwrite": True, "use_cache": False},
              "P3_03_C6": {"use_cache": False}, "P3_05_C1": {"force": True}, "P3_05_C2": {"force": True}}
SHARED = ("P3_01/days", "P1_05")          # period folders that are links into the cache


# ===================================================================== small helpers
def h(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def file_sig(p) -> list | None:
    try:
        st = Path(p).stat()
        return [Path(p).name, st.st_size, int(st.st_mtime)]
    except (OSError, TypeError):
        return None


_CODE: dict = {}


def code_hash() -> str:
    """Hash of the original modules (legacy/src) - a change there invalidates every fingerprint."""
    if "legacy" not in _CODE:
        src = ROOT / "legacy" / "src"
        _CODE["legacy"] = h(*[(p.name, hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(src.glob("*.py"))])
    return _CODE["legacy"]


def read_json(p: Path) -> dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_json(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, p)


def compact_days(doys: list[int]) -> str:
    """[50, 51, ..., 75, 132] -> '050-075+132'."""
    doys = sorted(set(int(d) for d in doys))
    out, i = [], 0
    while i < len(doys):
        j = i
        while j + 1 < len(doys) and doys[j + 1] == doys[j] + 1:
            j += 1
        out.append(f"{doys[i]:03d}" if i == j else f"{doys[i]:03d}-{doys[j]:03d}")
        i = j + 1
    return "+".join(out)


def period_key(doys: list[int]) -> str:
    c = compact_days(doys)
    return "DOY" + (c if len(c) <= 40 else f"{c[:24]}_{h(doys)[:6]}")


def safe_name(name: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in (name or "").strip())[:40]


# ===================================================================== links (junctions on Windows)
def is_link(p: Path) -> bool:
    """True for a symlink or a Windows directory junction (any Python version)."""
    p = Path(p)
    if p.is_symlink():
        return True
    try:
        return getattr(os.lstat(p), "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)
    except OSError:
        return False


def link_dir(link: Path, target: Path) -> None:
    """link -> target (a directory junction on Windows: no administrator rights needed; a symlink elsewhere)."""
    target.mkdir(parents=True, exist_ok=True)
    if is_link(link):
        try:
            if link.resolve() == target.resolve():
                return
        except OSError:
            pass
        os.rmdir(link) if os.name == "nt" else link.unlink()
    elif link.exists():
        if any(link.iterdir()):
            raise RuntimeError(f"{link} should be a link to the cache {target} but is a folder with files")
        link.rmdir()
    link.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def remove_tree(p: Path) -> None:
    """Deletes a results folder without following its links into the cache."""
    for rel in SHARED:
        q = p / "outputs" / rel
        if is_link(q):
            os.rmdir(q) if os.name == "nt" else q.unlink()
    shutil.rmtree(p)


# ===================================================================== folders
def cache_tag(recipe) -> str:
    """v0.22.14: the part of the configuration that changes the daily processing itself (satellite systems,
    elevation mask, shell height, mapping alpha). '' for the default configuration. A run with another configuration
    keeps its daily processing in a cache of its own (<SITE>_<year>__<tag>), so it never overwrites the days that an
    earlier results folder links to."""
    from . import params
    p, d = params.effective(recipe), params.DEFAULTS
    parts = []
    if p["systems"] != d["systems"]:
        parts.append(p["systems"])
    for k, lab in (("el_mask", "el"), ("shell_h_km", "h"), ("mslm_alpha", "a")):
        if float(p[k]) != float(d[k]):
            parts.append(f"{lab}{float(p[k]):g}")
    return "_".join(parts)


def cache_root(out: Path, site: str, year: int, tag: str = "") -> Path:
    return Path(out) / CACHE_DIR / (f"{site.upper()}_{year}" + (f"__{safe_name(tag)}" if tag else ""))


def period_root(out: Path, site: str, year: int, doys: list[int], name: str = "") -> Path:
    n = safe_name(name)
    return Path(out) / (f"{site.upper()}_{year}_{period_key(doys)}" + (f"_{n}" if n else ""))


def _ok_days(status_csv: Path) -> list[int]:
    import pandas as pd
    try:
        S = pd.read_csv(status_csv)
        return sorted(int(d) for d in S.doy[S.status == "ok"])
    except (OSError, ValueError, KeyError, AttributeError):
        return []


def _retry(fn, tries=3):
    for k in range(tries):
        try:
            return fn()
        except OSError:
            if k == tries - 1:
                raise
            time.sleep(1.0)


def migrate(out: Path, site: str, year: int, log=print) -> None:
    """One-time move of the v0.2-v0.3.2 layout (<results>/<SITE>_<year> or <results>/<year>) into the v0.4 layout:
    the daily processing and the navigation tables go to the cache, the rest becomes the period folder of the days
    it holds. Nothing is recomputed. Runs only if the cache does not exist yet."""
    cache = cache_root(out, site, year)
    if cache.exists():
        return
    cands = [p for p in (Path(out) / f"{site.upper()}_{year}", Path(out) / str(year))
             if (p / "outputs" / "P3_01" / "batch_status.csv").exists()]
    if not cands:
        return
    src = max(cands, key=lambda p: (p / "outputs" / "P3_01" / "batch_status.csv").stat().st_mtime)
    days = _ok_days(src / "outputs" / "P3_01" / "batch_status.csv")
    dest = period_root(out, site, year, days) if days else None
    moved: list[tuple[Path, Path]] = []                  # (from, to) - undone if a later move fails

    def mv(a: Path, b: Path):
        _retry(lambda: a.rename(b))
        moved.append((a, b))
    co, so = cache / "outputs", src / "outputs"
    try:
        (co / "P3_01").mkdir(parents=True, exist_ok=True)
        if (so / "P3_01" / "days").is_dir() and not is_link(so / "P3_01" / "days"):
            mv(so / "P3_01" / "days", co / "P3_01" / "days")
        if (so / "P1_05").is_dir() and not is_link(so / "P1_05"):
            mv(so / "P1_05", co / "P1_05")
        shutil.copy2(so / "P3_01" / "batch_status.csv", co / "P3_01" / "batch_status.csv")
        if dest is not None and not dest.exists():
            mv(src, dest)
            log(f"results moved to the v0.4 layout: {src.name} -> {dest.name} (period folder) + "
                f"{CACHE_DIR}\\{cache.name} (daily processing and navigation tables) - nothing recomputed")
        else:
            dest = src
        for rel in SHARED:
            link_dir(dest / "outputs" / rel, co / rel)
    except OSError as e:
        for a, b in reversed(moved):                      # put everything back where it was - nothing is deleted
            try:
                b.rename(a)
            except OSError:
                log(f"could not move {b} back to {a} - please move it by hand")
        if not any((co / "P3_01" / "days").glob("*")):
            shutil.rmtree(cache, ignore_errors=True)
        log(f"could not move {src} into the new layout ({e}). A file or folder inside it is open (Explorer, Excel, an "
            "image viewer?). Nothing was deleted. Close it and run again; until then this run starts a new cache.")
        return
    for c in cands:
        if c != src and c.exists():
            log(f"the older results folder {c} is no longer used - you can delete it")


# ===================================================================== fingerprints of the daily processing
class DailyFingerprint:
    """Fingerprint of the INPUTS of one processed day: observation file, navigation tables, systems, frozen choices,
    program code. Computable before the day is processed (so the plan can say what will be reused)."""

    def __init__(self, recipe, profile, cache: Path, systems: str, frozen_file: Path, nav_files: list | None = None,
                 physics: dict | None = None):
        from . import legacy
        self.find = legacy.find_obs_for(recipe, profile)
        self.data = recipe.data_root
        self.systems = "".join(sorted(systems))
        self.frozen = hashlib.sha256(Path(frozen_file).read_bytes()).hexdigest()[:16] if Path(frozen_file).exists() else "none"
        nav = nav_files if nav_files is not None else sorted((cache / "outputs" / "P1_05").glob("nav_clean_*.csv.gz"))
        self.nav = [file_sig(p) for p in nav]
        self.code = code_hash()
        self.physics = physics or {}            # changed elevation mask / shell height / alpha (params.py)

    def __call__(self, year: int, doy: int) -> str:
        f = self.find(self.data, year, doy)
        sig = file_sig(f)
        if f is not None and Path(f).name[:9].isalnum() and len(Path(f).name) > 30:      # RINEX 3: + its reader
            from . import rinex3
            sig = [sig, "rinex3", hashlib.sha256(Path(rinex3.__file__).read_bytes()).hexdigest()[:12]]
        parts = ("daily", self.code, self.systems, self.frozen, self.nav, sig)
        return h(*parts, self.physics) if self.physics else h(*parts)


def daily_store(cache: Path) -> dict:
    return read_json(cache / DAILY_STORE)


def save_daily_store(cache: Path, store: dict) -> None:
    write_json(cache / DAILY_STORE, store)


def daily_plan(cache: Path, year: int, doys: list[int], fp: DailyFingerprint, force_all: bool = False) -> dict:
    """{'reuse': [...], 'new': [...], 'changed': [...], 'adopt': [...]} for the daily processing."""
    import pandas as pd
    store = daily_store(cache).get("days", {})
    st = cache / "outputs" / "P3_01" / "batch_status.csv"
    try:
        S = pd.read_csv(st)
        okd = set(int(d) for d in S.doy[S.status == "ok"])
    except (OSError, ValueError, KeyError, AttributeError):
        okd = set()
    days_dir = cache / "outputs" / "P3_01" / "days"
    res = {"reuse": [], "new": [], "changed": [], "adopt": []}
    for d in doys:
        have = d in okd and (days_dir / f"veq_{year}{d:03d}.csv").exists()
        rec = store.get(str(d))
        if not have:
            res["new"].append(d)
        elif force_all:
            res["changed"].append(d)
        elif rec is None:
            res["adopt"].append(d)                     # processed before v0.4: trusted if its batch signature matches
        elif rec == fp(year, d):
            res["reuse"].append(d)
        else:
            res["changed"].append(d)
    return res


def period_daily_hash(cache: Path, year: int, doys: list[int], fp: DailyFingerprint) -> str:
    """What the later steps of a period depend on: the fingerprints of all its days (as they will be after the
    daily step - the current inputs)."""
    return h([(d, fp(year, d)) for d in sorted(doys)])


# ===================================================================== fingerprints of the period steps
MODEL_STEPS = {"P3_03_C1"}               # the step whose output columns follow the model / geometry choice
PART_NAMES = {"code": "program code", "options": "step options", "models": "models / geometries",
              "daily": "daily processing of the days", "upstream": "an earlier step",
              "params": "processing parameters", "flag_rule": "the station's levelled-share flag threshold",
              "m4_context": "neighbouring cached days used as M4 bias reference"}


# options added in a later version, at their default value, do not change a step's fingerprint (a new version must not
# recompute steps whose settings the user did not change): v0.22.4 reject_corrupt_arcs (P3_02_C2); v0.22.11 m4_iterate,
# rx_step_detect, rx_step_dates (P3_02_C2; only the days whose result changes are redone, m4fix.prepare), clip_zero;
# v0.22.15 m4_ref_widen (P3_02_C2; only days with satellites without a prior are redone, m4fix.prepare)
LATE_OPTIONS = {"reject_corrupt_arcs": True, "m4_iterate": True, "rx_step_detect": True, "rx_step_dates": "",
                "clip_zero": False, "m4_ref_widen": True, "m4_context": True, "ref_days_around": "0"}


def step_fp(cat, recipe, sid: str, daily_hash: str, fps: dict, cell_src: str = "", period=None) -> tuple[str, dict]:
    """(fingerprint, parts) of a period step; parts tell WHY two fingerprints differ.
    period: the period folder - v0.22.21: P3_01_C3 gets a part 'flag_rule' when its levelled-share threshold is
    adapted to the station (absent otherwise, so other stations keep their fingerprints)."""
    st = cat.steps[sid]
    opts = {k: v for k, v in {**st.option_defaults(), **(recipe.step_options.get(sid) or {})}.items() if k != "force"
            and not (k in LATE_OPTIONS and v == LATE_OPTIONS[k])}
    parts = {"code": h(code_hash(), hashlib.sha256(cell_src.encode("utf-8")).hexdigest() if cell_src else ""),
             "options": h(opts),
             "models": h(sorted(recipe.models), sorted(recipe.geometries)) if sid in MODEL_STEPS else "",
             "daily": daily_hash, "upstream": h({d: fps.get(d, "") for d in st.depends_on})}
    # elevation mask, shell and alpha are in the DAILY fingerprint (so every later step follows through "daily");
    # here only the parameters that act on one step alone (absent for the accepted values)
    from . import params as _p
    own = {k: v for k, v in _p.changed(recipe).items() if sid in _p.OWN_STEP.get(k, ())}
    if own:
        parts["params"] = h(own)
    if sid == "P3_02_C2" and period is not None:      # v0.22.25 (B1): only when neighbouring cached days are used
        try:
            from .m4fix import context_days
            if (recipe.step_options.get("P3_02_C2") or {}).get("m4_context", True):
                cx = context_days(Path(period), cache_root(Path(period).parent, recipe.site, recipe.years[0],
                                                           cache_tag(recipe)), recipe.years[0],
                                  doys_of(recipe, recipe.years[0]))
                if cx["days"]:
                    parts["m4_context"] = h(cx["days"])
        except Exception:                              # noqa: BLE001 - a fingerprint never stops a run
            pass
    if sid == "P3_01_C3" and period is not None:
        try:
            from .steps.p3_01_flags import levelled_rule
            r = levelled_rule(Path(period) / "outputs" / "P3_01" / "batch_status.csv", set(doys_of(recipe, recipe.years[0])))
            if r["adapted"]:
                parts["flag_rule"] = h(r["threshold"])
        except Exception:                              # noqa: BLE001 - a fingerprint never stops a run
            pass
    return h(sid, parts), parts


def why_changed(old: dict | None, parts: dict) -> str:
    if not old or "parts" not in old:
        return "settings or inputs changed"
    diff = [PART_NAMES[k] for k in PART_NAMES if old["parts"].get(k) != parts.get(k)]
    return "changed: " + ", ".join(diff) if diff else "settings or inputs changed"


def step_records(period: Path) -> dict:
    return read_json(period / STEP_STORE).get("steps", {})


def save_step_record(period: Path, sid: str, fp: str, parts: dict, ok: bool) -> None:
    d = read_json(period / STEP_STORE)
    d.setdefault("steps", {})[sid] = {"fp": fp if ok else "failed", "parts": parts,
                                      "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    write_json(period / STEP_STORE, d)


def doys_of(recipe, year: int) -> list[int]:
    return [d.timetuple().tm_yday for d in recipe.dates() if d.year == year]


def day_date(year: int, doy: int) -> date:
    return date(year, 1, 1) + timedelta(days=doy - 1)
