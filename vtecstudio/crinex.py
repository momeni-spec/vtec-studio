"""Compact RINEX (Hatanaka) decoder in pure Python - a line-by-line port of CRX2RNX ver.4.1.0 (Y. Hatanaka, GSI).

Why (v0.21.14): the `hatanaka` package imports its compiled helper `ncompress` (for .Z files) when it is imported. On
a Windows computer with an Application Control policy (WDAC / Smart App Control) that DLL can be blocked:
    ImportError: DLL load failed while importing ncompress_core: An Application Control policy has blocked this file.
Then every .crx day failed (ONSA 2024, 3 · Station check, 9 Dec 2026). compat.py installs a small stand-in `hatanaka`
module that uses (1) the crx2rnx program shipped inside the hatanaka package, run directly, and (2) if that is blocked
too, this decoder. The output text is the same as CRX2RNX's (tests/test_v02114.py compares them byte by byte).

Also here: .Z (unix compress) through the LZW decoder of legacy/src/dcb.py, and gzip / zip / bz2."""
from __future__ import annotations

import bz2
import gzip
import io
import zipfile
from pathlib import Path


class CrinexError(ValueError):
    pass


def _repair(old: str, diff: str) -> str:
    """Text-field differencing: ' ' keeps the old character, '&' sets a space, any other character replaces."""
    s = list(old)
    n = min(len(s), len(diff))
    for k in range(n):
        c = diff[k]
        if c == " ":
            continue
        s[k] = " " if c == "&" else c
    out = "".join(s)
    if len(diff) > len(old):
        out += diff[len(old):].replace("&", " ")
    return out


def _chop(s: str) -> str:
    """CHOP_BLANK: trailing spaces off, but the first character stays."""
    t = s.rstrip(" ")
    return t if t or not s else s[:1]


def _cint(s: str) -> int:
    """C atoi/atol: leading spaces, optional sign, digits; stops at the first other character."""
    s = s.lstrip(" ")
    k, sign = 0, 1
    if s[:1] in "+-" and s[:1]:
        sign = -1 if s[0] == "-" else 1
        k = 1
    j = k
    while j < len(s) and s[j].isdigit():
        j += 1
    return sign * int(s[k:j]) if j > k else 0


def _field(v: int) -> str:
    """putfield: 14 characters, 3 decimals; |value| < 1 is written without the leading zero ('-.123')."""
    a = abs(v)
    sg = "-" if v < 0 else ""
    body = f"{sg}{a // 1000}.{a % 1000:03d}" if a >= 1000 else f"{sg}.{a:03d}"
    return body.rjust(14)


def _clock(v: int, shift: int) -> str:
    """print_clock of CRX2RNX (RINEX 2: shift 1 -> F12.9; RINEX 3: shift 4 -> F15.12)."""
    yu = int(v / 100000000) if v >= 0 else -int(-v / 100000000)
    yl = v - yu * 100000000
    if yu < 0 and yl > 0:
        yu += 1
        yl -= 100000000
    elif yu > 0 and yl < 0:
        yu -= 1
        yl += 100000000
    sgn = -1 if yl < 0 else 1
    x = yu * 10 + sgn
    tmp = ("-" if x < 0 else "") + str(abs(x)).zfill(shift + 1)
    n = len(tmp) - 1
    tmp = tmp[:n]
    out = list("  ." + tmp[n - shift:n])
    if n > shift:
        out[1] = tmp[n - shift - 1]
        if n > shift + 1:
            out[0] = tmp[n - shift - 2]
            if n > shift + 2:
                raise CrinexError("clock offset out of the RINEX range")
    return "".join(out) + f"{abs(yl):08d}"


def crx2rnx(text: str) -> str:
    """Compact RINEX text -> RINEX text (as CRX2RNX without -s: a corrupted record raises CrinexError)."""
    lines = text.replace("\r\n", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    L = iter(enumerate(lines, 1))
    out: list[str] = []

    def nxt():
        try:
            return next(L)[1]
        except StopIteration:
            raise CrinexError("unexpected end of file") from None

    first = nxt()
    if first[:3] not in ("1.0", "3.0") or first[60:79] != "CRINEX VERS   / TYP":
        raise CrinexError("not a Compact RINEX file (first line)")
    crinex_version = _cint(first)
    nxt()                                                   # CRINEX PROG / DATE
    ln = _chop(nxt())
    out.append(ln)
    if ln[60:80] != "RINEX VERSION / TYPE" or ln[5:6] not in ("2", "3", "4"):
        raise CrinexError("RINEX version not 2.x, 3.x or 4.x")
    rinex_version = _cint(ln)
    ntype = 0
    ntype_gnss: dict[str, int] = {}

    def header_types(s: str) -> None:
        nonlocal ntype
        if s[60:79] == "# / TYPES OF OBSERV" and s[5:6] != " ":
            ntype = _cint(s)
        elif s[60:79] == "SYS / # / OBS TYPES" and s[:1] != " ":
            ntype_gnss[s[0]] = _cint(s[3:])

    while True:
        ln = _chop(nxt())
        out.append(ln)
        header_types(ln)
        if ln[60:73] == "END OF HEADER":
            break

    if rinex_version == 2:
        top_from, top_to, i_event, i_nsat, i_sat, shift, offset = "&", " ", 28, 29, 32, 1, 3
    else:
        top_from, top_to, i_event, i_nsat, i_sat, shift, offset = ">", ">", 31, 32, 41, 4, 6

    line = ""                                               # current epoch line (repaired)
    sat_old: list[str] = []
    dy0: list[list[list]] = []                              # per previous satellite: [order, arc_order, [values]]
    flag1: list[str] = []
    clk0: list[int] = [0] * 7
    clk_order, clk_arc_order = 0, 0

    def read_line():
        """next line; None at the end; CRINEX 3 escape lines ('&...') skipped."""
        while True:
            try:
                s = next(L)[1]
            except StopIteration:
                return None
            if crinex_version == 3 and s[:1] == "&":
                continue
            return s

    dline = read_line()
    while dline is not None:
        if dline[:1] == top_from:
            dline = top_to + dline[1:]
            ev = dline[i_event:i_event + 1]
            if ev not in ("0", "1"):
                # event records: copied as they are
                while True:
                    dline = top_to + dline[1:]
                    dl = _chop(dline)
                    out.append(dl)
                    if len(dl) > 29:
                        n = _cint(dl[i_event + 1:])
                        for _ in range(n):
                            h = _chop(nxt())
                            out.append(h)
                            header_types(h)
                    dline = read_line()
                    if dline is None:
                        return "\n".join(out) + "\n"
                    if dline[:1] != top_from or len(dline) < 29 or not dline[i_event:i_event + 1].isdigit():
                        raise CrinexError("the epoch after an event record is not initialized")
                    if dline[i_event:i_event + 1] in ("0", "1"):
                        break
                continue
            line = ""
            sat_old, dy0, flag1 = [], [], []
        elif dline[:1] == "\x1a":
            break
        line = _repair(line, dline)
        p = offset
        if (line[:1] != top_to or len(line) < 26 + offset or line[p + 23:p + 24] != " "
                or line[p + 24:p + 25] != " " or not line[p + 25:p + 26].isdigit()):
            raise CrinexError(f"corrupted epoch line: {line[:40]!r}")
        line = _chop(line)
        nsat = _cint(line[i_nsat:i_nsat + 3])
        sats = [line[i_sat + 3 * k:i_sat + 3 * k + 3] for k in range(nsat)]
        tbl = []
        for s in sats:
            try:
                tbl.append(sat_old.index(s))
            except ValueError:
                tbl.append(-1)
        if rinex_version == 2:
            ntr = [ntype] * nsat
        else:
            ntr = []
            for s in sats:
                if s[:1] not in ntype_gnss:
                    raise CrinexError(f"satellite system of {s!r} has no observation types in the header")
                ntr.append(ntype_gnss[s[0]])
        # clock line
        cl = nxt()
        clk1 = list(clk0)
        if cl == "":
            clk_order = -1
        else:
            q = cl
            if q[1:2] == "&":
                clk_arc_order = _cint(q)
                clk_order = -1
                q = q[2:]
            clk1[0] = _cint(q)
        # satellite lines
        dy1, dflags = [], []
        for i in range(nsat):
            nt = ntr[i]
            raw = nxt()
            parts = raw.split(" ", nt)
            fields = parts[:nt] + [""] * (nt - min(nt, len(parts)))
            dflags.append(parts[nt] if len(parts) > nt else "")
            row = []
            i0 = tbl[i]
            for j in range(nt):
                f = fields[j]
                if f == "":
                    row.append([-1, -1, [0] * 7])
                    continue
                if f[1:2] == "&":
                    order, arc = -1, _cint(f)
                    f = f[2:]
                elif i0 < 0:
                    raise CrinexError("new satellite, but its data arc is not initialized")
                elif dy0[i0][j][1] < 0:
                    raise CrinexError("new data sequence without initialization")
                else:
                    order, arc = dy0[i0][j][0], dy0[i0][j][1]
                u = [0] * 7
                u[0] = _cint(f)
                row.append([order, arc, u])
            dy1.append(row)
        if cl != "":
            if clk_order < clk_arc_order:
                clk_order += 1
                for k in range(clk_order):
                    clk1[k + 1] = clk1[k] + clk0[k]
            else:
                for k in range(clk_order):
                    clk1[k + 1] = clk1[k] + clk0[k + 1]
        # epoch line(s)
        if rinex_version == 2:
            if clk_order >= 0:
                out.append(line[:68].ljust(68) + _clock(clk1[clk_order], shift))
            else:
                out.append(line[:68])
            rest, n = line[68:], nsat - 12
            while n > 0:
                out.append(" " * 32 + rest[:36])
                rest, n = rest[36:], n - 12
        else:
            if clk_order >= 0:
                out.append(line[:41] + _clock(clk1[clk_order], shift))
            else:
                out.append(_chop(line[:41]))
        # data
        flag_now = []
        for i in range(nsat):
            nt = ntr[i]
            i0 = tbl[i]
            if i0 < 0:
                fl = "" if rinex_version >= 3 else dflags[i].ljust(nt * 2)
            else:
                fl = flag1[i0][:nt * 2]
            fl = _repair(fl, dflags[i])
            fl = fl.ljust(nt * 2)
            fl = list(fl)
            buf = sats[i] if rinex_version >= 3 else ""
            for j in range(nt):
                y = dy1[i][j]
                if y[1] >= 0:
                    py0 = dy0[i0][j] if i0 >= 0 else [0, 0, [0] * 7]
                    u = y[2]
                    if y[0] < y[1]:
                        y[0] += 1
                        for k in range(y[0]):
                            u[k + 1] = u[k] + py0[2][k]
                    else:
                        for k in range(y[0]):
                            u[k + 1] = u[k] + py0[2][k + 1]
                    buf += _field(u[y[0]]) + fl[2 * j] + fl[2 * j + 1]
                else:
                    if crinex_version == 1:
                        buf += " " * 16
                        fl[2 * j] = fl[2 * j + 1] = " "
                    else:
                        buf += " " * 14 + fl[2 * j] + fl[2 * j + 1]
                if (j + 1) == nt or (rinex_version == 2 and (j + 1) % 5 == 0):
                    out.append(buf.rstrip(" "))
                    buf = ""
            flag_now.append("".join(fl))
        sat_old, dy0, flag1, clk0 = sats, dy1, flag_now, clk1
        dline = read_line()
    return "\n".join(out) + "\n"


def _unlzw(raw: bytes) -> bytes:
    from . import legacy
    (dcb,) = legacy.load("dcb")
    return dcb.unlzw(raw)


def decompress(content) -> bytes:
    """Like hatanaka.decompress: gzip / .Z / zip / bz2 and Hatanaka compression, in any combination; plain RINEX
    is returned unchanged. Accepts bytes, str or a path."""
    if isinstance(content, (str, Path)) and not (isinstance(content, str) and "\n" in content):
        raw = Path(content).read_bytes()
    elif isinstance(content, str):
        raw = content.encode("latin-1")
    else:
        raw = bytes(content)
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    elif raw[:2] == b"\x1f\x9d":
        raw = _unlzw(raw)
    elif raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            raw = z.read(z.namelist()[0])
    elif raw[:3] == b"BZh":
        raw = bz2.decompress(raw)
    if b"COMPACT RINEX" in raw[:200] or b"CRINEX VERS" in raw[:200]:
        raw = crx2rnx_bytes(raw)
    return raw


def _bundled_crx2rnx():
    """Path of the crx2rnx program inside the installed hatanaka package, found without importing the package."""
    return _bundled("crx2rnx")


_PROGRAM_OK: list = []


def crx2rnx_bytes(raw: bytes) -> bytes:
    """The bundled crx2rnx program when it may run (fast, the reference); else the Python port above."""
    prog = _bundled_crx2rnx()
    if prog is not None and _PROGRAM_OK != [False]:
        import subprocess
        import sys
        kw = {}
        if sys.platform.startswith("win"):
            kw["creationflags"] = 0x08000000                    # CREATE_NO_WINDOW
        try:
            r = subprocess.run([str(prog), "-"], input=raw, capture_output=True, timeout=600, **kw)
            if r.returncode in (0, 2) and r.stdout:
                _PROGRAM_OK[:] = [True]
                return r.stdout
        except OSError:                                         # e.g. blocked by the same Application Control policy
            _PROGRAM_OK[:] = [False]
    return crx2rnx(raw.decode("latin-1")).encode("latin-1")


def _bundled(name: str):
    import importlib.util
    try:
        spec = importlib.util.find_spec("hatanaka")
    except (ImportError, ValueError):
        return None
    for d in (spec.submodule_search_locations or []) if spec else []:
        for n in (f"{name}.exe", name, f"{name.upper()}.exe", name.upper()):
            p = Path(d) / "bin" / n
            if p.exists():
                return p
    return None


def _simple_crinex1(text: str) -> str:
    """Plain RINEX 2 observation text -> a valid CRINEX 1.0 text in which every epoch and every value starts a new
    arc ('0&value'). Larger than RNX2CRX's output, but decoded to exactly the same numbers and flags by any CRINEX
    reader (the original reader legacy/src/crx2_data.py included). Used only when RNX2CRX cannot run."""
    lines = text.replace("\r\n", "\n").split("\n")
    out = ["1.0".ljust(20) + "COMPACT RINEX FORMAT".ljust(40) + "CRINEX VERS   / TYPE",
           "VTEC Studio (built-in)".ljust(40) + "".ljust(20) + "CRINEX PROG / DATE"]
    i, n_obs = 0, 0
    while i < len(lines):
        ln = lines[i]
        out.append(ln.rstrip())
        i += 1
        if ln[60:79] == "# / TYPES OF OBSERV" and ln[:6].strip():
            n_obs = _cint(ln[:6])
        if ln[60:73] == "END OF HEADER":
            break
    if not n_obs:
        raise CrinexError("no '# / TYPES OF OBSERV' in the RINEX 2 header")
    nl = (n_obs + 4) // 5
    while i < len(lines):
        ep = lines[i]
        if not ep.strip():
            i += 1
            continue
        flag = ep[28:29]
        n = _cint(ep[29:32])
        if flag not in ("0", "1"):                  # event records copied
            out.append("&" + ep[1:].rstrip())
            out.extend(x.rstrip() for x in lines[i + 1:i + 1 + n])
            i += 1 + n
            continue
        sats = ep[32:68].rstrip()
        k, i = n - 12, i + 1
        while k > 0:
            sats += lines[i][32:68].rstrip()
            k -= 12
            i += 1
        out.append("&" + ep[1:32] + sats)
        clk = ep[68:80].strip()
        out.append(("0&" + _rinex_int(clk, 9)) if clk else "")
        for _ in range(n):
            rec = "".join(lines[j].ljust(80)[:80] for j in range(i, i + nl))
            i += nl
            fields, flags = [], []
            for j in range(n_obs):
                f = rec[16 * j:16 * j + 16].ljust(16)
                v = f[:14].strip()
                fields.append(("0&" + _rinex_int(v, 3)) if v else "")
                flags.append(f[14:16])
            fl = "".join(flags).rstrip()
            out.append((" ".join(fields) + (" " + fl if fl else "")).rstrip(" ") if fl else " ".join(fields).rstrip(" "))
    return "\n".join(out) + "\n"


def _rinex_int(v: str, dec: int) -> str:
    """'-12.345' -> '-12345' (dec decimals), exactly, without floating point."""
    v = v.strip()
    sg = "-" if v.startswith("-") else ""
    v = v.lstrip("+-")
    a, _, b = v.partition(".")
    b = (b + "0" * dec)[:dec]
    return sg + str(int((a or "0") + b))


def rnx2crx(content, *_a, **_k):
    """Like hatanaka.rnx2crx for a plain RINEX 2 observation text: the bundled RNX2CRX program if it may run, else
    the simple CRINEX 1 encoding above. Returns the type it was given (str or bytes)."""
    as_bytes = isinstance(content, (bytes, bytearray))
    txt = content.decode("latin-1") if as_bytes else str(content)
    prog = _bundled("rnx2crx")
    if prog is not None:
        import subprocess
        import sys
        kw = {"creationflags": 0x08000000} if sys.platform.startswith("win") else {}
        try:
            r = subprocess.run([str(prog), "-"], input=txt.encode("latin-1"), capture_output=True, timeout=600, **kw)
            if r.returncode in (0, 2) and r.stdout:
                return r.stdout if as_bytes else r.stdout.decode("latin-1")
        except OSError:
            pass
    out = _simple_crinex1(txt)
    return out.encode("latin-1") if as_bytes else out


def stand_in(reason: str):
    """A module that replaces `hatanaka` when the real package cannot be imported (compat.py)."""
    import types
    m = types.ModuleType("hatanaka")
    m.decompress = decompress
    m.crx2rnx = lambda c, **k: (crx2rnx_bytes(c) if isinstance(c, (bytes, bytearray))
                                else crx2rnx_bytes(str(c).encode("latin-1")).decode("latin-1"))
    m.rnx2crx = rnx2crx
    m.__version__ = "built-in decoder of VTEC Studio"
    m.VTEC_STAND_IN = reason
    return m
