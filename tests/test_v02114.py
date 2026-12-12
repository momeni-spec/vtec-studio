"""v0.21.14 - ONSA 2024 station check (9 Dec 2026): Windows Application Control blocked hatanaka's compiled helper
('DLL load failed while importing ncompress_core: An Application Control policy has blocked this file'), L2.5 failed
on all 366 days, L2.8 failed, and the summary said 'Errors: none' (score 50)."""
import gzip
import subprocess
import sys
import textwrap
from pathlib import Path

import hatanaka
import pytest

from vtecstudio import crinex, runcheck, stationprod

ROOT = Path(__file__).resolve().parents[1]
TRO1 = ROOT / "tests" / "data" / "TRO100NOR_S_20240770000_01D_30S_MO_0130-0150.rnx.gz"


def _rnx3() -> bytes:
    return gzip.decompress(TRO1.read_bytes())


def _rnx2() -> str:
    """A small plain RINEX 2.11 file: 14 satellites (continuation line), blanks, LLI/SSI flags, clock on one epoch,
    an event record, a satellite that leaves and comes back."""
    hdr = [
        "     2.11           OBSERVATION DATA    M (MIXED)           RINEX VERSION / TYPE",
        "TEST                                                        MARKER NAME",
        "  2102928.8112   721619.3480  5958196.1255                  APPROX POSITION XYZ",
        "     6    L1    L2    C1    P2    S1    S2                  # / TYPES OF OBSERV",
        "    30.000                                                  INTERVAL",
        "  2024     3    17     0     0    0.0000000     GPS         TIME OF FIRST OBS",
        "                                                            END OF HEADER",
    ]
    out = list(hdr)
    sats = [f"G{k:02d}" for k in range(1, 11)] + ["R01", "R02", "R03", "R07"]
    for e in range(5):
        cur = [s for s in sats if not (e == 2 and s == "G05")]
        sec = 30.0 * e
        ep = f" 24  3 17  0{int(sec // 60):3d}{sec % 60:11.7f}  0{len(cur):3d}" + "".join(cur[:12])
        if e == 1:
            ep = ep.ljust(68) + "   -.123456789"[-12:]
        out.append(ep)
        if len(cur) > 12:
            out.append(" " * 32 + "".join(cur[12:]))
        for k, s in enumerate(cur):
            base = 20000000 + 1000 * k + 37 * e
            vals = [f"{base * 5.25 + 0.123:14.3f}", f"{base * 4.09:14.3f}", f"{base:14.3f}",
                    f"{base + 3.21:14.3f}", f"{44.0 + k:14.3f}", f"{38.5:14.3f}"]
            if s == "R03":
                vals[1] = vals[3] = vals[5] = " " * 14
            flg = ["1" if (e == 3 and s == "G02") else " ", "7"]
            rec = "".join(v + (flg[0] if j < 2 else " ") + (flg[1] if v.strip() else " ") for j, v in enumerate(vals))
            out.append(rec[:80].rstrip())
            out.append(rec[80:].rstrip())
        if e == 2:
            out.append(" 24  3 17  0  1  0.0000000  4  1")
            out.append(" *** test comment                                           COMMENT")
    return "\n".join(out) + "\n"


def test_crx2rnx_port_identical_rinex3():
    raw = _rnx3()
    crx = hatanaka.rnx2crx(raw)
    assert crinex.crx2rnx(crx.decode("latin-1")).encode("latin-1") == hatanaka.crx2rnx(crx)


def test_crx2rnx_port_identical_rinex2():
    crx = hatanaka.rnx2crx(_rnx2())
    assert crinex.crx2rnx(crx) == hatanaka.crx2rnx(crx)


def test_simple_crinex1_decodes_to_the_same_rinex():
    """Plain .o files when RNX2CRX cannot run: the simple encoding gives the same RINEX after decoding."""
    txt = _rnx2()
    ref = hatanaka.crx2rnx(hatanaka.rnx2crx(txt))
    mine = crinex._simple_crinex1(txt)
    assert hatanaka.crx2rnx(mine) == ref
    assert crinex.crx2rnx(mine) == ref


BLOCKED = textwrap.dedent('''
    import sys, types, importlib.abc
    class Block(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path, target=None):
            if name == "ncompress" or name.startswith("ncompress"):
                raise ImportError("DLL load failed while importing ncompress_core: An Application Control policy "
                                  "has blocked this file.")
    sys.meta_path.insert(0, Block())
''')


def _run_blocked(code: str, tmp_path) -> str:
    f = tmp_path / "blocked.py"
    f.write_text(BLOCKED + textwrap.dedent(code), encoding="utf-8")
    r = subprocess.run([sys.executable, str(f)], cwd=ROOT, capture_output=True, text=True, timeout=300,
                       env={**__import__("os").environ, "PYTHONPATH": str(ROOT)})
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stdout


def test_blocked_ncompress_reads_crx_identically(tmp_path):
    """The ONSA case: with ncompress blocked, a RINEX 3 .crx day reads to the same table as with hatanaka."""
    crx = tmp_path / "TRO100NOR_S_20240770000_01D_30S_MO.crx"
    crx.write_bytes(hatanaka.rnx2crx(_rnx3()))
    from vtecstudio import rinex3
    ref, _ = rinex3.read_obs3(crx)
    ref.to_pickle(tmp_path / "ref.pkl")
    out = _run_blocked(f'''
        try:
            import hatanaka
            print("REAL-LOADED")
        except ImportError as e:
            print("BLOCKED", e)
        from vtecstudio import compat, crinex
        compat.apply()
        import hatanaka, pandas as pd
        print("STANDIN", bool(getattr(hatanaka, "VTEC_STAND_IN", "")))
        print("NOTE", compat.notices()[0][:40])
        crinex._PROGRAM_OK[:] = [False]          # the bundled crx2rnx program blocked too: pure Python
        from vtecstudio import rinex3
        df, _ = rinex3.read_obs3(r"{crx}")
        ref = pd.read_pickle(r"{tmp_path / 'ref.pkl'}")
        print("EQUAL", df.equals(ref))
        from vtecstudio import envinfo
        print("LINE", "built-in decoder" in envinfo.line())
    ''', tmp_path)
    assert "BLOCKED DLL load failed" in out
    assert "STANDIN True" in out and "EQUAL True" in out and "LINE True" in out


def test_station_summary_reports_l25_and_l28_failures():
    """ONSA log: 366 x 'L2.5 DOY nnn: ImportError ...' + 'L2.8 reference day: failed - ...' -> errors, not 'none'."""
    err = "ImportError: DLL load failed while importing ncompress_core: An Application Control policy has blocked " \
          "this file."
    lines = ["L2.1 files: 366 days with observation files (of 366 asked)",
             "L2.2 tracking: share of the visible time (el >= 10 deg) tracked: GPS 97.2 %, GLONASS 99.2 %; x"]
    lines += [f"   L2.5 DOY {d:03d}: {err}" for d in (1, 2, 3)]
    lines += [f"L2.5 STOPPED: the same error on DOY 001, 002, 003 - every day would fail the same way: {err}"
              + stationprod.error_hint(err),
              f"L2.8 reference day: failed - {err}", "Station check done in 3399 s"]
    S = runcheck.station(lines)
    errs = " | ".join(S.get("errors", S.get("errs", [])) if isinstance(S, dict) else [])
    assert "L2.5" in errs and "L2.8" in errs and "Application Control" in errs
    assert "Windows blocks a compiled library" in stationprod.error_hint(err)


def test_same_error_stops_after_three_days():
    assert stationprod.SAME_ERROR_STOP == 3


def test_station_codes_o_zero_and_ngl(tmp_path, monkeypatch):
    """KIRO (letter O) was 'not an IGS station'; the IGS code is KIR0 (zero). And the NGL list as a second source."""
    from vtecstudio import stations
    assert stations.similar_codes("KIRO") == ["KIR0"]
    txt = ("Sta Lat(deg) Long(deg) Hgt(m) X(m) Y(m) Z(m)\n"
           "ONSA  57.3953   11.9255   45.5 3370658.6 711877.1 5349787.0\n"
           "AB01  52.1946  -174.2050  116.4\n"
           "XYZ9  10.0  350.0  5.0\n")
    D = stations.parse_ngl(txt)
    assert D["ONSA"]["lat"] == 57.3953 and D["AB01"]["lon"] == -174.205 and D["XYZ9"]["lon"] == -10.0
    monkeypatch.setattr(stations, "NGL_FILE", tmp_path / "ngl.txt")
    (tmp_path / "ngl.txt").write_text(txt, encoding="utf-8")
    stations._ngl_cached.cache_clear()
    assert stations.ngl("AB01", online=False)["height"] == 116.4
    stations._ngl_cached.cache_clear()


def test_no_station_trace_in_pages_and_report():
    """v0.21.15 (ONSA, 10 Dec 2026): storm page header 'ROTI, keograms and maps' (high-latitude wording), report
    columns gim_cote_mean / GIM_cote, notes of the original study in the main log of the report."""
    import re as _re
    from vtecstudio import products_report
    from vtecstudio.steps import cells
    app = (ROOT / "vtecstudio" / "gui" / "app.py").read_text(encoding="utf-8")
    for m in _re.finditer(r'page_head\(\d, "[^"]*", "((?:[^"]|"\s*\n\s*")*)"', app):
        assert not _re.search(r"COTE|POTS|TRO1|ONSA|keogram|polar|auroral|cusp", m.group(1)), m.group(1)
    assert cells.column_text("month  days  GIM_cote  gim_rms_cote_mean") == "month  days  GIM_station  gim_rms_station_mean"
    assert cells.column_text("COTE file cote.txt") == "COTE file cote.txt"
    main, notes = products_report.split_notes(["a", "   " + cells.NOTE_MARK + "WHY: x", "b"])
    assert main == ["a", "b"] and len(notes) == 1
