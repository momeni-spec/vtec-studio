"""docs/ENVIRONMENT.md and requirements.txt list every library the program imports (nothing needed gets lost), and
compat.apply() keeps the original code running on newer numpy / pandas."""
import re
import sys
from pathlib import Path

from vtecstudio import compat

ROOT = Path(__file__).parent.parent
NOT_PROGRAM = {"requests", "urllib3", "unlzw3", "earthscope_sdk", "IPython"}      # only legacy/notebooks downloaders
OWN = {"vtecstudio", "tests", "gim_aux", "make_gim", "make_global", "make_doy077", "pythoncom", "_winapi"}


def _imports() -> set:
    mods = set()
    files = list((ROOT / "vtecstudio").rglob("*.py")) + list((ROOT / "legacy" / "src").glob("*.py"))
    local = {p.stem for p in (ROOT / "legacy" / "src").glob("*.py")}
    for f in files:
        for m in re.finditer(r"^\s*(?:import|from)\s+([A-Za-z_][A-Za-z0-9_]*)", f.read_text(encoding="utf-8"), re.M):
            mods.add(m.group(1))
    return {m for m in mods if m not in sys.stdlib_module_names and m not in local and m not in OWN
            and m not in NOT_PROGRAM and m != "__future__"}


def test_every_imported_library_is_listed():
    listed = {mod for _, mod, *_ in compat.PACKAGES if mod}
    assert not _imports() - listed, sorted(_imports() - listed)


def test_environment_doc_and_requirements_in_step():
    doc = (ROOT / "docs" / "ENVIRONMENT.md").read_text(encoding="utf-8")
    req = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    for name, mod, role, ess, tested, without in compat.PACKAGES:
        assert f"| {name} |" in doc, name
        if mod and ess:
            assert re.search(rf"^{re.escape(name.lower())}\s*$", req, re.M), name


def test_check_reports_versions():
    rows = {r["name"]: r for r in compat.check()}
    assert rows["numpy"]["ok"] and rows["pandas"]["ok"] and rows["pymap3d"]["ok"]      # pymap3d needs the aliases
    assert compat.problems() == []


def test_apply_numpy_aliases_and_writable_pandas():
    import numpy as np
    import pandas as pd
    compat.apply()
    assert np.in1d([1, 2], [2]).tolist() == [False, True] and np.trapz([1.0, 1.0]) == 1.0
    x = pd.Series([1.0, 2.0]).to_numpy()
    x[0] = 5.0                                                                       # pandas 3: was read-only
    assert x[0] == 5.0
