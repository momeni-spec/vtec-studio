"""Figure files and the display time range, shared by every step.

Formats: the recipe's figure_formats (panel 8; default JPG only). The original cells save with pubfig.save(...,
OPT["formats"]); the cell prelude (PRELUDE below) replaces those formats and the dpi by the recipe's. Program-written
figures use save() here.

Display range (panel 4): recipe.plot_from / plot_to, UTC 'YYYY-MM-DD HH:MM' (empty = the whole chosen period). It only
changes what the figures show: every computation still covers the whole period.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

FORMATS = ["jpg", "png", "pdf", "svg"]
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".pdf", ".svg")
PREVIEW_EXT = (".jpg", ".jpeg", ".png")                 # what the browser can show
GPS0 = datetime(1980, 1, 6)
from .timescale import LEAP_NOW as LEAP, leap_at  # noqa: F401  (v0.22.8: GPS - UTC of the date)


def formats(recipe) -> list[str]:
    f = [x.lower().lstrip(".") for x in (getattr(recipe, "figure_formats", None) or []) if x]
    f = ["jpg" if x == "jpeg" else x for x in f if x in FORMATS + ["jpeg"]]
    return list(dict.fromkeys(f)) or ["jpg"]


def save(fig, stem: Path, fmts, dpi: int = 300) -> list[Path]:
    """Saves fig as stem.<fmt> for every format; JPG with quality 92 on a white background."""
    stem = Path(stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    out = []
    for f in fmts:
        p = stem.with_name(f"{stem.name}.{f}")
        kw = {"pil_kwargs": {"quality": 92}, "facecolor": "white"} if f == "jpg" else {}
        fig.savefig(p, dpi=dpi, bbox_inches="tight", **kw)
        out.append(p)
    return out


def previews(folder: Path, prefix: str = "") -> list[Path]:
    """One viewable image per figure in folder (JPG preferred, else PNG), sorted by name."""
    folder = Path(folder)
    if not folder.exists():
        return []
    best: dict[str, Path] = {}
    for p in folder.iterdir():
        if p.suffix.lower() in PREVIEW_EXT and p.name.startswith(prefix):
            if p.stem not in best or p.suffix.lower() in (".jpg", ".jpeg"):
                best[p.stem] = p
    return [best[k] for k in sorted(best)]


def figure_ids(folder: Path) -> list[str]:
    """Figure ids (F02, FR1, ...) of the image files in folder."""
    folder = Path(folder)
    return sorted({p.name.split("_")[0] for p in folder.iterdir() if p.suffix.lower() in IMAGE_EXT}) \
        if folder.exists() else []


# ---------------------------------------------------------------- display range
def parse_time(text: str) -> datetime | None:
    text = (text or "").strip().replace("T", " ")
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    raise ValueError(f"'{text}' is not a time: write YYYY-MM-DD or YYYY-MM-DD HH:MM (UTC)")


def display_range(recipe) -> tuple[datetime, datetime] | None:
    """(start, end) in UTC, clipped to the chosen period; None = the whole period."""
    a, b = parse_time(getattr(recipe, "plot_from", "")), parse_time(getattr(recipe, "plot_to", ""))
    if a is None and b is None:
        return None
    dates = recipe.dates()
    p0, p1 = datetime.combine(dates[0], datetime.min.time()), datetime.combine(dates[-1], datetime.min.time()) + timedelta(days=1)
    a, b = max(a or p0, p0), min(b or p1, p1)
    if b <= a:
        raise ValueError("the display range is empty or outside the chosen period")
    if (a, b) == (p0, p1):
        return None
    return a, b


def range_tgps(rng) -> tuple[float, float] | None:
    """The display range as GPS seconds (the time scale of the product files)."""
    if rng is None:
        return None
    return tuple((t - GPS0).total_seconds() + leap_at(t) for t in rng)


def range_doys(rng) -> tuple[int, int] | None:
    if rng is None:
        return None
    a, b = rng
    b = b - timedelta(seconds=1)
    return a.timetuple().tm_yday, b.timetuple().tm_yday


def range_label(rng) -> str:
    if rng is None:
        return ""
    return f"{rng[0]:%Y-%m-%d %H:%M} - {rng[1]:%Y-%m-%d %H:%M} UTC"


def range_tag(rng) -> str:
    """For file names: '' (whole period) or '_20240302T0000-20240305T0000'."""
    return "" if rng is None else f"_{rng[0]:%Y%m%dT%H%M}-{rng[1]:%Y%m%dT%H%M}"


# executed in every cell process (the formats and dpi reach the cells as OPT["formats"] / OPT["dpi"] overrides,
# cells.run_cell): JPG quality; with a display range, day-of-year and date axes are limited to it
PRELUDE = r'''
import os as _vo4
from matplotlib.figure import Figure as _VF3
_vsave_q = _VF3.savefig
def _vjpg(self, fname, *a, **k):          # JPG: quality 92 on white (matplotlib's default is 75)
    if str(fname).lower().endswith((".jpg", ".jpeg")):
        k.setdefault("pil_kwargs", {"quality": 92})
        k.setdefault("facecolor", "white")
    return _vsave_q(self, fname, *a, **k)
_VF3.savefig = _vjpg
_vrng = _vo4.environ.get("VTEC_PLOT_RANGE")
if _vrng:                                 # display range: limit day-of-year and date axes (computations unchanged)
    import datetime as _vdt
    import matplotlib.dates as _vmd
    from matplotlib.figure import Figure as _VF2
    _vt0, _vt1 = (_vdt.datetime.strptime(x, "%Y-%m-%dT%H:%M") for x in _vrng.split(","))
    _vd0 = _vt0.timetuple().tm_yday + (_vt0.hour * 60 + _vt0.minute) / 1440.0
    _vd1 = _vd0 + (_vt1 - _vt0).total_seconds() / 86400.0
    _vsave_r = _VF2.savefig
    def _vrange(self, *a, **k):
        for _ax in self.axes:
            for _get, _set, _lab in ((_ax.get_xlim, _ax.set_xlim, _ax.get_xlabel()),
                                     (_ax.get_ylim, _ax.set_ylim, _ax.get_ylabel())):
                _lab = (_lab or "").lower()
                _lo, _hi = _get()
                if "day of year" in _lab or _lab.strip() in ("doy", "day") or "doy " in _lab:
                    if _hi > _vd0 - 1 and _lo < _vd1 + 1 and (_hi - _lo) > (_vd1 - _vd0) + 0.5:
                        _set(_vd0 - 0.5, _vd1 - 0.5) if _lo <= _hi else _set(_vd1 - 0.5, _vd0 - 0.5)
            try:
                _conv = _ax.xaxis.get_converter()
            except AttributeError:
                _conv = getattr(_ax.xaxis, "converter", None)
            if _conv is not None and "DateConverter" in type(_conv).__name__:
                _lo, _hi = _ax.get_xlim()
                _a, _b = _vmd.date2num(_vt0), _vmd.date2num(_vt1)
                if _hi > _a and _lo < _b and (_hi - _lo) > (_b - _a) * 1.05:
                    _ax.set_xlim(_a, _b)
        return _vsave_r(self, *a, **k)
    _VF2.savefig = _vrange
'''


def cell_env(recipe) -> dict:
    """Environment variables for a cell process: the display range."""
    env = {}
    try:
        rng = display_range(recipe)
    except ValueError:
        rng = None
    if rng:
        env["VTEC_PLOT_RANGE"] = f"{rng[0]:%Y-%m-%dT%H:%M},{rng[1]:%Y-%m-%dT%H:%M}"
    return env
