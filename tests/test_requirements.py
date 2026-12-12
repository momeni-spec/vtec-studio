"""Every figure of the catalogue and of layer 1 is listed in docs/REQUIREMENTS.md (nothing requested gets lost)."""
import re
from pathlib import Path

from vtecstudio import globalprod, registry, stationprod


def test_every_figure_listed():
    txt = (Path(__file__).parent.parent / "docs" / "REQUIREMENTS.md").read_text(encoding="utf-8")
    ids = {f.id for st in registry.load().steps.values() for f in st.figures} | set(globalprod.FIGS) | set(stationprod.FIGS)
    listed = set(re.findall(r"\b(F[A-Z]?\d+[a-z]?|F[A-Z])\b", txt))   # FA: 00 UT step (no number)
    assert not ids - listed, sorted(ids - listed)
