"""dcb.py - CODE differential code bias (DCB) files for COTE 2024: pure-Python reader, no extra packages.

v1.0 (P2_04 Cell 2, 2026-11-19).
  unlzw(data)            decompress Unix 'compress' (.Z, LZW, magic 1F 9D) bytes in memory
  open_text(path)        text of a .DCB / .DCB.Z / .DCB.gz file
  read_code_dcb(path)    -> (DataFrame kind, sys, prn, station, value_ns, rms_ns; header dict)
                            kind = 'sat' (e.g. G05) or 'station' (e.g. 'G    COTE ...')
  sat_part_tecu(...)     expected satellite part of the levelled GF code bias (TECU)

CODE convention (Dach et al., Bernese 5.2 manual; CODE DCB README): DCB_XY = d_X - d_Y in ns, satellite DCBs
of each constellation constrained to zero mean. GF code used in this project = c2 - c1 (P2 - C1 for GPS, P2 - P1
for GLONASS), so its hardware part is (d_P2 - d_C1) = DCB_P1C1 - DCB_P1P2 (GPS) and (d_P2 - d_P1) = -DCB_P1P2
(GLONASS), times kappa*c (TECU per ns: kappa*c*1e-9).
"""
import gzip
import re
from pathlib import Path

import numpy as np
import pandas as pd

__version__ = "1.0 (P2_04 Cell 2)"
C = 299792458.0


def unlzw(data):
    """Decompress .Z (Unix compress, LZW with variable code width 9..maxbits, block mode with CLEAR = 256).
    Follows the reference decoder (gzip unlzw.c / ncompress): codes are packed LSB first in groups of 8 codes;
    when the code width grows or a CLEAR code arrives, the rest of the current group of 8 codes is skipped."""
    data = bytes(data)
    if data[:2] != b"\x1f\x9d":
        raise ValueError("not a .Z (compress) stream: magic 1F 9D missing")
    flags = data[2]
    maxbits = flags & 0x1F
    block = bool(flags & 0x80)
    if not 9 <= maxbits <= 16:
        raise ValueError(f".Z: unsupported maxbits {maxbits}")
    total = len(data) * 8
    buf = data + b"\x00\x00\x00"              # a code (<= 16 bits) spans at most 3 bytes
    pos = 24
    nbits, count = 9, 0
    maxcode = (1 << nbits) - 1                   # as gzip unlzw.c: MAXCODE(n) - 1
    prefix = [0] * (1 << maxbits)
    suffix = list(range(256)) + [0] * ((1 << maxbits) - 256)
    free_ent = 257 if block else 256
    out = bytearray()
    old = -1
    fin = 0
    while True:
        if free_ent > maxcode and nbits < maxbits:
            pos += ((8 - count % 8) % 8) * nbits
            count = 0
            nbits += 1
            maxcode = (1 << nbits) - 1 if nbits < maxbits else (1 << maxbits)
        if pos + nbits > total:
            break
        b = pos >> 3
        code = ((buf[b] | (buf[b + 1] << 8) | (buf[b + 2] << 16)) >> (pos & 7)) & ((1 << nbits) - 1)
        pos += nbits
        count += 1
        if old == -1:
            if code >= 256:
                raise ValueError(".Z: first code is not a literal")
            out.append(code)
            old = fin = code
            continue
        if code == 256 and block:
            pos += ((8 - count % 8) % 8) * nbits
            count = 0
            nbits = 9
            maxcode = (1 << nbits) - 1
            free_ent = 256
            continue
        inc = code
        stack = bytearray()
        if code >= free_ent:                     # KwKwK case
            if code > free_ent:
                raise ValueError(f".Z: corrupt input (code {code} > next free {free_ent})")
            stack.append(fin)
            code = old
        while code >= 256:
            stack.append(suffix[code])
            code = prefix[code]
        fin = suffix[code]
        stack.append(fin)
        stack.reverse()
        out += stack
        if free_ent < (1 << maxbits):
            prefix[free_ent] = old
            suffix[free_ent] = fin
            free_ent += 1
        old = inc
    return bytes(out)


def open_text(path):
    raw = Path(path).read_bytes()
    if raw[:2] == b"\x1f\x9d":
        raw = unlzw(raw)
    elif raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw.decode("ascii", errors="replace")


_SAT = re.compile(r"^([GREC])(\d{2})\s+(-?\d+\.\d+)\s+(\d+\.\d+)\s*$")
_STA = re.compile(r"^([GREC])\s{2,}(\S.*?)\s+(-?\d+\.\d+)\s+(\d+\.\d+)\s*$")


def read_code_dcb(path):
    """CODE monthly DCB file -> (DataFrame, header). Lines 'G05   -7.794  0.007' (satellite) and
    'G    COTE 66019M001   -12.345  0.012' (station: system letter, blanks, name + DOMES, value, rms)."""
    txt = open_text(path)
    lines = txt.splitlines()
    hdr = {"title": lines[0].strip() if lines else "", "n_lines": len(lines)}
    m = re.search(r"\b(P1-P2|P1-C1|P2-C2)\b", txt[:2000])
    hdr["type"] = m.group(1) if m else ""
    rows = []
    for ln in lines:
        s = ln.rstrip()
        a = _SAT.match(s)
        if a:
            rows.append({"kind": "sat", "sys": a.group(1), "prn": f"{a.group(1)}{a.group(2)}", "station": "",
                         "value_ns": float(a.group(3)), "rms_ns": float(a.group(4))})
            continue
        b = _STA.match(s)
        if b:
            rows.append({"kind": "station", "sys": b.group(1), "prn": "", "station": b.group(2).strip(),
                         "value_ns": float(b.group(3)), "rms_ns": float(b.group(4))})
    df = pd.DataFrame(rows, columns=["kind", "sys", "prn", "station", "value_ns", "rms_ns"])
    hdr["n_sat"] = int((df.kind == "sat").sum())
    hdr["n_station"] = int((df.kind == "station").sum())
    return df, hdr


def sat_part_tecu(sv, kappa, p1p2_ns, p1c1_ns=None):
    """Expected satellite (or receiver) part of the GF-code bias in TECU: GPS (C1/P2): kappa*c*(P1C1 - P1P2);
    GLONASS (P1/P2): -kappa*c*P1P2. kappa = TECU per metre of (c2 - c1); arrays aligned with sv."""
    sv = np.asarray(sv).astype(str)
    k = np.asarray(kappa, float) * C * 1e-9
    p12 = np.asarray(p1p2_ns, float)
    p1c1 = np.zeros_like(p12) if p1c1_ns is None else np.asarray(p1c1_ns, float)
    return np.where(np.char.startswith(sv, "G"), k * (p1c1 - p12), -k * p12)
