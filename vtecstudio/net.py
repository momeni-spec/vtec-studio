"""What needs the internet, and what to tell the user when a download fails.

Only these are ever downloaded; everything else works offline:
  - the Kp index and the International Quiet Days (GFZ, kp.gfz.de / datapub.gfz.de): storm table of the Project page,
    reference day of 3 (L2.8), Storm page; kept on disk after the first download (~/.vtecstudio_kp);
  - the IGS satellite metadata (files.igs.org): 2 Global data part L1.4, downloaded once and kept in <results>/_global;
  - the place name of a station (OpenStreetMap) and the NGL station list: Project page, information only.
A failed download is recorded here; the pages and the run logs then say so in plain words.

v0.22.2 (N1, found 12 Dec 2026 on a fresh Windows 11 + python.org Python 3.13): urllib failed with
SSL: CERTIFICATE_VERIFY_FAILED for GFZ and IGS because the Windows certificate store had not yet fetched their root
certificates. Every download now goes through urlopen() below, which verifies the server with
  1. the Windows / macOS certificate store through 'truststore' (when installed: Windows then fetches a missing
     root itself, as a browser does), and, if that fails or truststore is missing,
  2. Python's own store plus the certifi bundle (installed with nicegui).
Verification is never switched off. If every way fails on the certificate, the message says "CERTIFICATE PROBLEM"
with the fix, not "INTERNET INTERRUPTED".
"""
from __future__ import annotations

import os
import ssl
import urllib.error
import urllib.request

NEEDS = {
    "project": "Internet: needed only for the storm table (Kp from GFZ) and the place name of the station; "
               "both are kept after the first time.",
    "global": "Internet: needed only by L1.4 (IGS satellite metadata), the first time; every other part works "
              "offline.",
    "station": "Internet: needed only by L2.8, to read Kp (GFZ) for the quietest day, if the Kp of this year is not "
               "stored yet; every other part works offline.",
    "pipe": "Internet: not needed (everything is read from your data folder and the results folder).",
    "storm": "Internet: needed only for the Kp of the year if it is not stored yet.",
}
CERT_TAG = "certificate problem"
CERT_FIX = ("fix: in the program's environment run  pip install truststore certifi  and start the program again; "
            "if it still fails, run once  setx SSL_CERT_FILE \"<venv>\\Lib\\site-packages\\certifi\\cacert.pem\"  "
            "(with the folder of your environment), open a new window and start again")
_FAILED: list[str] = []
_CTX: list | None = None


def _contexts() -> list:
    """[(name, SSLContext)] tried in order: SSL_CERT_FILE when the user set it, the system store via truststore,
    Python's store + certifi."""
    global _CTX
    if _CTX is not None:
        return _CTX
    out = []
    if os.environ.get("SSL_CERT_FILE"):
        try:
            out.append(("SSL_CERT_FILE", ssl.create_default_context(cafile=os.environ["SSL_CERT_FILE"])))
        except (OSError, ssl.SSLError):
            pass
    try:
        import truststore
        out.append(("system store (truststore)", truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)))
    except Exception:                                                   # noqa: BLE001 - optional library
        pass
    ctx = ssl.create_default_context()
    name = "Python store"
    try:
        import certifi
        ctx.load_verify_locations(cafile=certifi.where())
        name += " + certifi"
    except Exception:                                                   # noqa: BLE001
        pass
    out.append((name, ctx))
    _CTX = out
    return out


def is_cert_error(e: BaseException | str) -> bool:
    """True when a download failed on the server certificate (not on the connection)."""
    if isinstance(e, str):
        return CERT_TAG in e.lower() or "certificate_verify_failed" in e.lower()
    r = getattr(e, "reason", None)
    return (isinstance(e, ssl.SSLCertVerificationError) or isinstance(r, ssl.SSLCertVerificationError)
            or "CERTIFICATE_VERIFY_FAILED" in str(e) or "CERTIFICATE_VERIFY_FAILED" in str(r))


def urlopen(req, timeout: float = 30):
    """urllib.request.urlopen with certificate verification that also works on a fresh Windows (see the top)."""
    last = None
    for _, ctx in _contexts():
        try:
            return urllib.request.urlopen(req, timeout=timeout, context=ctx)
        except Exception as e:                                          # noqa: BLE001
            if not is_cert_error(e):
                raise                                                   # no connection, timeout, HTTP error: stop
            last = e
    raise last                                                          # every store refused the certificate


def why(err: BaseException | str) -> str:
    """Short reason for a log line: 'certificate problem' or the error type."""
    if isinstance(err, str):
        return err
    return CERT_TAG if is_cert_error(err) else type(err).__name__


def failed(what: str, err: Exception | str) -> None:
    """Record a download that did not work (no connection, server down, timeout, certificate)."""
    item = f"{what} ({why(err)})"
    if item not in _FAILED:
        _FAILED.append(item)


def take() -> list[str]:
    """The failed downloads since the last call (and forget them)."""
    out = list(_FAILED)
    _FAILED.clear()
    return out


def message(items: list[str]) -> str:
    cert = [x for x in items if is_cert_error(x)]
    other = [x for x in items if not is_cert_error(x)]
    parts = []
    if cert:
        parts.append("CERTIFICATE PROBLEM - the internet works, but this computer could not check the server's "
                     "certificate for: " + "; ".join(cert) + ". " + CERT_FIX + ".")
    if other:
        parts.append("INTERNET INTERRUPTED - could not download: " + "; ".join(other) + ".")
    return (" ".join(parts) + " The run went on without it (see the log for what was used instead)." +
            ("" if cert and not other else " Check the connection and run again later to complete it."))
