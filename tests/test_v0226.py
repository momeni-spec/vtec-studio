"""v0.22.6 - public release: tools/make_public.py builds a clean copy (no scratch files, notebook outputs cleared,
no personal log-in name) without changing any code cell that the application runs. Skipped in the public copy,
which does not contain the release script."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "make_public.py"


@pytest.mark.skipif(not TOOL.exists() or not (ROOT / ".git").exists(), reason="release script / git repo not present")
def test_make_public(tmp_path):
    out = tmp_path / "pub"
    subprocess.run([sys.executable, str(TOOL), str(out)], check=True, capture_output=True)
    assert not list((out / "legacy" / "notebooks").glob("Untitled*.ipynb"))
    assert not (out / "tools" / "make_public.py").exists()
    for f in ("LICENSE", "README.md", "CITATION.cff", "CONTRIBUTING.md", ".github/workflows/tests.yml"):
        assert (out / f).exists(), f
    for f in (out / "legacy" / "notebooks").glob("*.ipynb"):
        nb = json.loads(f.read_text(encoding="utf-8"))
        assert all(not c.get("outputs") for c in nb["cells"] if c["cell_type"] == "code"), f.name
        if not f.name.startswith(("P1_05_get_cddis", "Download", "download")):   # cells run by the app: identical
            src = json.loads((ROOT / "legacy" / "notebooks" / f.name).read_text(encoding="utf-8"))
            a = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
            b = ["".join(c["source"]) for c in src["cells"] if c["cell_type"] == "code"]
            assert a == b, f.name
    assert "momeny8902\"" not in (out / "legacy" / "notebooks" / "P1_05_get_cddis_brdc.ipynb").read_text(encoding="utf-8")
