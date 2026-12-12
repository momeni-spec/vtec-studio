"""Plain RINEX 2 observation files (.o, not Hatanaka) are read exactly like the Hatanaka file of the same day."""
import gzip
from pathlib import Path

import pytest

from vtecstudio import legacy, rinex2plain, rinex3

PACK = Path(__file__).parent / "data" / "doy077"
SRC = next((p for p in (PACK / "cote0770.24d.gz", Path("/tmp/t77/data/observation/cote0770.24d.gz")) if p.exists()),
           None)


@pytest.mark.skipif(SRC is None, reason="real DOY 077 test file not available")
def test_plain_rinex2_equals_hatanaka(tmp_path):
    import hatanaka
    legacy.add_paths() if hasattr(legacy, "add_paths") else None
    import sys
    sys.path.insert(0, str(Path(legacy.__file__).parent.parent / "legacy" / "src"))
    import day_chain
    txt = hatanaka.decompress(SRC.read_bytes())
    txt = txt if isinstance(txt, bytes) else txt.encode()
    plain, plain_gz = tmp_path / "cote0770.24o", tmp_path / "cote0770.24o.gz"
    plain.write_bytes(txt)
    plain_gz.write_bytes(gzip.compress(txt))
    assert rinex2plain.is_plain_rinex2_obs(plain) and rinex2plain.is_plain_rinex2_obs(plain_gz)
    assert not rinex2plain.is_plain_rinex2_obs(SRC)
    legacy.enable_rinex3(day_chain, None)
    a, _ = day_chain.decode(str(SRC))
    for f in (plain, plain_gz):
        b, info = day_chain.decode(str(f))
        assert a.equals(b) and info.get("plain_rinex2")
