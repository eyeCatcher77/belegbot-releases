"""TLS für IMAP, SMTP und den Autoconfig-Abruf.

Zertifikate werden über den Windows-Zertifikatspeicher geprüft (Paket ``truststore``; Windows lädt
fehlende Stamm- und Zwischenzertifikate dabei selbst nach). Lässt sich dieser Kontext nicht erzeugen,
gilt die mitgelieferte Mozilla-Liste (``certifi``). Die Prüfung wird nie abgeschaltet; es gibt keine
Option dafür.
"""

from __future__ import annotations

import logging
import smtplib
import socket
import ssl
from typing import Callable, Optional

logger = logging.getLogger(__name__)

UNTRUSTED = "untrusted"
NAME_MISMATCH = "name"
WRONG_PORT = "port"
TIMEOUT = "timeout"

REASON_TEXT = {
    UNTRUSTED: "Das Zertifikat des Servers ist nicht vertrauenswürdig. Bitte die Serveradresse prüfen; "
               "bei einem Firmen-Server ggf. dessen Stammzertifikat in Windows installieren.",
    NAME_MISMATCH: "Das Zertifikat passt nicht zum Servernamen. Bitte die Serveradresse genau so eintragen, "
                   "wie der Anbieter sie angibt.",
    WRONG_PORT: "Port oder Verschlüsselungsart passen nicht zusammen (z. B. 465 mit SSL/TLS, "
                "587 mit STARTTLS). Bitte beides prüfen.",
    TIMEOUT: "Zeitüberschreitung: Der Server antwortet nicht. Bitte Internetverbindung, Port und "
             "Verschlüsselungsart prüfen.",
}

_NAME_MARKERS = ("hostname mismatch", "doesn't match", "does not match", "cn_no_match", "name mismatch",
                 "not valid for", "ip address mismatch")
_PORT_MARKERS = ("wrong_version_number", "wrong version number", "unknown protocol", "http request",
                 "record layer failure", "packet length too long", "unexpected eof", "eof occurred",
                 "starttls extension not supported", "connection unexpectedly closed", "tlsv1 alert protocol",
                 "unsupported protocol")


def _truststore_context() -> ssl.SSLContext:
    import truststore
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def _certifi_context() -> ssl.SSLContext:
    import certifi
    return ssl.create_default_context(cafile=certifi.where())


def create_context(primary: Callable[[], ssl.SSLContext] = _truststore_context,
                   fallback: Callable[[], ssl.SSLContext] = _certifi_context) -> ssl.SSLContext:
    """Prüfender Client-Kontext: Windows-Speicher, sonst certifi. Prüfung immer an."""
    try:
        ctx = primary()
    except Exception as exc:  # noqa: BLE001 – jeder Fehler beim Erzeugen führt zum Rückfall
        logger.warning("Windows-Zertifikatspeicher nicht nutzbar (%s), nutze certifi", type(exc).__name__)
        ctx = fallback()
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    if ctx.minimum_version < ssl.TLSVersion.TLSv1_2:      # unabhängig von den Vorgaben der OpenSSL-Version (2d)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def classify_tls_error(exc: BaseException) -> Optional[str]:
    """Grund eines Verbindungsfehlers (UNTRUSTED, NAME_MISMATCH, WRONG_PORT, TIMEOUT) oder None."""
    text = f"{getattr(exc, 'reason', '') or ''} {getattr(exc, 'verify_message', '') or ''} {exc}".lower()
    if isinstance(exc, ssl.SSLCertVerificationError):
        if getattr(exc, "verify_code", None) == 62 or any(m in text for m in _NAME_MARKERS):
            return NAME_MISMATCH
        return UNTRUSTED
    if isinstance(exc, (socket.timeout, TimeoutError)) or "timed out" in text:
        return TIMEOUT
    if isinstance(exc, ssl.SSLError):
        if "certificate verify failed" in text:
            return NAME_MISMATCH if any(m in text for m in _NAME_MARKERS) else UNTRUSTED
        return WRONG_PORT
    if isinstance(exc, (smtplib.SMTPServerDisconnected, smtplib.SMTPNotSupportedError)) \
            and any(m in text for m in _PORT_MARKERS):
        return WRONG_PORT
    if isinstance(exc, ConnectionResetError):
        return WRONG_PORT
    return None


def explain_tls_error(exc: BaseException) -> Optional[str]:
    reason = classify_tls_error(exc)
    return REASON_TEXT[reason] if reason else None
