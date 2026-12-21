"""Recipe = every choice made in the program, saved as JSON with each run so the run can be repeated exactly
(also without the GUI:  python -m vtecstudio.cli run my_recipe.json)."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path

import yaml

from .registry import ROOT

PROFILES = ROOT / "profiles"


def list_profiles() -> list[str]:
    return sorted(p.stem for p in PROFILES.glob("*.yaml"))


TEMPLATE = "COTE"                          # a station without its own profile gets this one's processing choices


def has_profile(site: str) -> bool:
    return (PROFILES / f"{(site or '').upper()}.yaml").exists()


def load_profile(site: str) -> dict:
    """The station profile; a station without profiles/<SITE>.yaml gets an automatic one: the data folders and
    processing choices of the COTE profile, with the station's own position (from its RINEX header or the IGS list)
    and magnetic noon. 'generic' is True then."""
    site = (site or TEMPLATE).upper()
    f = PROFILES / f"{site}.yaml"
    if f.exists():
        return yaml.safe_load(f.read_text(encoding="utf-8"))
    from . import stations
    p = yaml.safe_load((PROFILES / f"{TEMPLATE}.yaml").read_text(encoding="utf-8"))
    st = stations.get(site) or {}
    p.update(site=site, generic=True, years_processed=[], known_activity={"year": 0, "by_doy": {}},
             description=f"{site} - automatic profile (position from the {st.get('source', 'IGS station list')}; "
                         f"data folders and processing choices of the {TEMPLATE} profile)")
    if st.get("lat") is not None:
        p.update(latitude_deg=st["lat"], longitude_deg=st["lon"], height_m=st.get("height"),
                 magnetic_noon_ut=stations.magnetic_noon_ut(st["lat"], st["lon"]))
    else:
        p.update(latitude_deg=None, longitude_deg=None, height_m=None, magnetic_noon_ut=None)
    return p


@dataclass
class Recipe:
    site: str = "COTE"
    years: list[int] = field(default_factory=lambda: [2024])
    months: list[int] = field(default_factory=lambda: list(range(1, 13)))
    days: str = "all"                       # day of month: "all" or "1-10, 15"
    doy_ranges: str = ""                    # alternative: day of year "60-90, 132" (used when not empty)
    date_from: str = ""                     # alternative: "YYYY-MM-DD" to "YYYY-MM-DD" (may cross a year end;
    date_to: str = ""                       #   used when both are set; years then follow from the dates)
    data_root: str = ""
    folders: dict[str, str] = field(default_factory=dict)   # per data item, overrides the profile folder
    output_root: str = ""
    steps: list[str] = field(default_factory=list)          # ticked analyses (required ones are added automatically)
    step_options: dict[str, dict] = field(default_factory=dict)   # per step: option name -> value
    figures: list[str] = field(default_factory=list)
    figures_known: list[str] = field(default_factory=list)   # every figure the program had when the choice was saved
    models: list[str] = field(default_factory=lambda: ["M0", "M3", "M4"])
    geometries: list[str] = field(default_factory=lambda: ["mslm", "p350"])
    references: list[str] = field(default_factory=lambda: ["gim"])
    figure_formats: list[str] = field(default_factory=lambda: ["jpg"])   # jpg | png | pdf | svg (figio.py)
    dpi: int = 300
    plot_from: str = ""                     # display range of the figures, UTC "YYYY-MM-DD HH:MM" (empty = whole period)
    plot_to: str = ""
    run_incomplete: bool = False            # run on the days that have data even if some are missing
    run_name: str = ""                      # optional: a separate results folder for the same days (e.g. "M3only")
    recompute_all: bool = False             # ignore every saved result for this run (not kept for the next run)
    params: dict = field(default_factory=dict)   # processing parameters changed from the accepted values (params.py)
    version: str = "0.1"

    # ---------------------------------------------------------------- dates
    def dates(self) -> list[date]:
        if self.date_from.strip() and self.date_to.strip():
            a, b = date.fromisoformat(self.date_from.strip()), date.fromisoformat(self.date_to.strip())
            if b < a:
                raise ValueError(f"the period ends ({b}) before it starts ({a})")
            return [a + timedelta(days=k) for k in range((b - a).days + 1)]
        out = []
        for y in sorted(self.years):
            if self.doy_ranges.strip():
                n = 366 if date(y, 12, 31).timetuple().tm_yday == 366 else 365
                out += [date(y, 1, 1) + timedelta(days=d - 1) for d in parse_ranges(self.doy_ranges, 1, n)]
                continue
            for m in sorted(self.months):
                last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
                dd = range(1, last + 1) if self.days.strip().lower() in ("", "all") else parse_ranges(self.days, 1, last)
                out += [date(y, m, d) for d in dd]
        return sorted(set(out))

    def year_parts(self) -> list["Recipe"]:
        """One recipe per calendar year of the chosen days (a period across a year end runs as one run per year)."""
        from dataclasses import replace
        by: dict[int, list[date]] = {}
        for d in self.dates():
            by.setdefault(d.year, []).append(d)
        if len(by) <= 1:
            return [self]
        return [replace(self, years=[y], date_from="", date_to="", months=list(range(1, 13)), days="all",
                        doy_ranges=", ".join(f"{d.timetuple().tm_yday}" for d in dd),
                        step_options=json.loads(json.dumps(self.step_options)), folders=dict(self.folders),
                        steps=list(self.steps), figures=list(self.figures)) for y, dd in sorted(by.items())]

    # ---------------------------------------------------------------- files
    def save(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        return p

    @classmethod
    def load(cls, path: str | Path) -> "Recipe":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        known = cls.__dataclass_fields__
        return cls(**{k: v for k, v in d.items() if k in known})


# figures added after the first versions (a saved choice without 'figures_known' never saw them)
FIGURES_ADDED = {"FR5": "0.21.0", "FR6": "0.21.0", "FA": "0.21.12", "F04b": "0.21.12", "F05": "0.21.12", "FR7": "0.21.16", "FR8": "0.21.16",
                 "FH1": "0.22.16", "FH2": "0.22.16", "FH3": "0.22.16"}


def add_new_figures(r: "Recipe", all_ids: list[str]) -> list[str]:
    """A figure added to the program after the choice was saved is ticked (it was never offered, so it was not
    unticked); figures the user unticked stay unticked. Returns the figures added."""
    all_ids = list(dict.fromkeys(all_ids))
    known = set(r.figures_known) if r.figures_known else set(all_ids) - set(FIGURES_ADDED)
    new = [f for f in all_ids if f not in known and f not in r.figures]
    if r.figures:                                 # nothing chosen yet: the screen's own defaults apply
        r.figures = list(r.figures) + new
    else:
        new = []
    r.figures_known = all_ids
    return new


def parse_ranges(text: str, lo: int, hi: int) -> list[int]:
    """'1-10, 15, 20-22' -> [1..10, 15, 20, 21, 22], clipped to lo..hi. Raises ValueError on bad text."""
    out = set()
    for part in text.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = (int(x) for x in part.split("-", 1))
            out.update(range(min(a, b), max(a, b) + 1))
        else:
            out.add(int(part))
    return sorted(x for x in out if lo <= x <= hi)
