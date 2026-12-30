"""Zertifikatsprüfung über den Windows-Speicher (truststore), Rückfall certifi, Fehler in Klartext.

Keine echten Server: Zertifikatsfehler als Attrappen, Port- und Zeitfehler gegen lokale Sockets auf 127.0.0.1.
"""

from __future__ import annotations

import imaplib
import smtplib
import socket
import ssl
import threading

import pytest

from belegbot import tls
from belegbot.mail import autodetect, imap_fetch, smtp_send
from tests.conftest import make_account
from tests.mailservers import HOST


def _cert_error(message: str, code: int = 20) -> ssl.SSLCertVerificationError:
    exc = ssl.SSLCertVerificationError(1, f"[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: {message}")
    exc.verify_code, exc.verify_message = code, message
    return exc


def test_primary_context_is_truststore_and_verifies():
    import truststore
    ctx = tls.create_context()
    assert isinstance(ctx, truststore.SSLContext)
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True


def test_fallback_to_certifi_when_truststore_fails():
    def broken():
        raise OSError("kein Windows-Speicher")
    ctx = tls.create_context(primary=broken)
    assert not type(ctx).__module__.startswith("truststore")
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True
    assert ctx.cert_store_stats()["x509_ca"] > 50  # Mozilla-Liste aus certifi geladen


def test_verification_cannot_be_disabled_by_a_lax_factory():
    def lax():
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    ctx = tls.create_context(primary=lax)
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True


def test_no_switch_to_disable_verification_exists():
    import inspect
    source = inspect.getsource(tls) + inspect.getsource(imap_fetch) + inspect.getsource(smtp_send)
    assert "CERT_NONE" not in source and "_create_unverified_context" not in source
    assert "check_hostname = False" not in source


@pytest.mark.parametrize("exc, reason", [
    (_cert_error("unable to get local issuer certificate"), tls.UNTRUSTED),
    (_cert_error("self-signed certificate", 18), tls.UNTRUSTED),
    (_cert_error("Hostname mismatch, certificate is not valid for 'mail.example.com'.", 62), tls.NAME_MISMATCH),
    (ssl.SSLError(1, "[SSL: WRONG_VERSION_NUMBER] wrong version number"), tls.WRONG_PORT),
    (smtplib.SMTPNotSupportedError("STARTTLS extension not supported by server."), tls.WRONG_PORT),
    (smtplib.SMTPServerDisconnected("Connection unexpectedly closed"), tls.WRONG_PORT),
    (TimeoutError("timed out"), tls.TIMEOUT),
    (socket.timeout("The read operation timed out"), tls.TIMEOUT),
    (ValueError("anderes"), None),
])
def test_classify_tls_error(exc, reason):
    assert tls.classify_tls_error(exc) == reason


def test_explain_error_uses_four_distinct_plain_texts():
    texts = {
        autodetect.explain_error(_cert_error("unable to get local issuer certificate")),
        autodetect.explain_error(_cert_error("Hostname mismatch", 62)),
        autodetect.explain_error(ssl.SSLError(1, "[SSL: WRONG_VERSION_NUMBER] wrong version number")),
        autodetect.explain_error(TimeoutError(), test=True),
    }
    assert texts == set(tls.REASON_TEXT.values())
    assert "nicht vertrauenswürdig" in tls.REASON_TEXT[tls.UNTRUSTED]
    assert "Servernamen" in tls.REASON_TEXT[tls.NAME_MISMATCH]
    assert "Verschlüsselungsart" in tls.REASON_TEXT[tls.WRONG_PORT]
    assert "Zeitüberschreitung" in tls.REASON_TEXT[tls.TIMEOUT]


def test_wrong_port_against_plain_local_smtp(smtp_server):
    """SSL/TLS auf einen Port ohne TLS: echter Handshake-Fehler → „Port oder Verschlüsselungsart“."""
    account = make_account(smtp_port=smtp_server.port)
    account.smtp_security = "ssl"
    with pytest.raises((ssl.SSLError, OSError)) as info:
        smtp_send.open_smtp(account, "", timeout=5)
    assert tls.classify_tls_error(info.value) == tls.WRONG_PORT


def test_starttls_against_server_without_starttls(smtp_server):
    account = make_account(smtp_port=smtp_server.port)
    account.smtp_host, account.smtp_security = "localhost", "starttls"
    with pytest.raises(smtplib.SMTPException) as info:
        smtp_send.open_smtp(account, "", timeout=5)
    assert tls.classify_tls_error(info.value) == tls.WRONG_PORT


@pytest.fixture
def silent_server():
    """Nimmt Verbindungen an und schweigt (wie ein falscher Port)."""
    srv = socket.socket()
    srv.bind((HOST, 0))
    srv.listen(5)
    conns = []
    stop = threading.Event()

    def accept():
        srv.settimeout(0.2)
        while not stop.is_set():
            try:
                conns.append(srv.accept()[0])
            except OSError:
                continue
    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    yield srv.getsockname()[1]
    stop.set()
    thread.join(2)
    for conn in conns:
        conn.close()
    srv.close()


def test_timeout_against_silent_server_imap(silent_server):
    account = make_account(imap_port=silent_server)
    with pytest.raises((TimeoutError, socket.timeout, imaplib.IMAP4.abort, OSError)) as info:
        imap_fetch.connect_imap(account, "x", timeout=0.5)
    assert tls.classify_tls_error(info.value) == tls.TIMEOUT
    assert "Zeitüberschreitung" in autodetect.explain_error(info.value, test=True)
    assert autodetect.explain_error(info.value) == autodetect.NETZ_GESPERRT       # laufender Betrieb (2i)


def test_imap_ssl_uses_verifying_context(monkeypatch):
    seen = {}

    class FakeImapSsl:
        def __init__(self, host, port, ssl_context=None, timeout=None):
            seen["ctx"] = ssl_context
            raise OSError("Attrappe")

    monkeypatch.setattr(imap_fetch.imaplib, "IMAP4_SSL", FakeImapSsl)
    account = make_account(imap_port=993)
    account.imap_host = "imap.example.com"
    with pytest.raises(OSError):
        imap_fetch.connect_imap(account, "x")
    assert seen["ctx"].verify_mode == ssl.CERT_REQUIRED and seen["ctx"].check_hostname


def test_smtp_ssl_uses_verifying_context(monkeypatch):
    seen = {}

    class FakeSmtpSsl:
        def __init__(self, host, port, timeout=None, context=None):
            seen["ctx"] = context
            raise OSError("Attrappe")

    monkeypatch.setattr(smtp_send.smtplib, "SMTP_SSL", FakeSmtpSsl)
    account = make_account()
    account.smtp_host, account.smtp_security = "smtp.example.com", "ssl"
    with pytest.raises(OSError):
        smtp_send.open_smtp(account, "x")
    assert seen["ctx"].verify_mode == ssl.CERT_REQUIRED and seen["ctx"].check_hostname


def test_autoconfig_fetch_uses_verifying_context(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout=None, context=None):
        seen["ctx"] = context
        raise OSError("Attrappe")

    monkeypatch.setattr(autodetect.urllib.request, "urlopen", fake_urlopen)
    assert autodetect.autoconfig_lookup("name@firma.example.com") is None
    assert seen["ctx"].verify_mode == ssl.CERT_REQUIRED and seen["ctx"].check_hostname
