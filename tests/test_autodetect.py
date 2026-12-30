"""Servererkennung und verständliche Fehlertexte."""

from __future__ import annotations

import imaplib
import smtplib
import socket
import ssl

from belegbot.mail.autodetect import ISPDB_URL, autoconfig_lookup, check_account, detect, explain_error
from tests.conftest import make_account
from tests.mailservers import IMAP_LOGIN_SECRET, free_port

AUTOCONFIG = b"""<?xml version="1.0"?>
<clientConfig version="1.1"><emailProvider id="eigene-domain.example">
<incomingServer type="imap"><hostname>imap.eigene-domain.example</hostname><port>993</port><socketType>SSL</socketType></incomingServer>
<outgoingServer type="smtp"><hostname>smtp.eigene-domain.example</hostname><port>587</port><socketType>STARTTLS</socketType></outgoingServer>
</emailProvider></clientConfig>"""


def test_detect_known_providers():
    assert detect("jemand@gmail.com").imap_host == "imap.gmail.com"  # erfundene Adresse, Anbieter-Erkennung. leak-gate: ok
    assert detect("Jemand@GMX.DE").smtp_host == "mail.gmx.net"  # erfundene Adresse, Anbieter-Erkennung. leak-gate: ok
    assert detect("jemand@t-online.de").smtp_port == 465  # erfundene Adresse, Anbieter-Erkennung. leak-gate: ok
    assert detect("jemand@eigene-domain.example") is None
    assert detect("keine-adresse") is None


def test_autoconfig_lookup_sends_only_domain():
    urls = []

    def fetch(url, timeout):
        urls.append(url)
        return AUTOCONFIG

    found = autoconfig_lookup("info@eigene-domain.example", fetch=fetch)
    assert urls == [ISPDB_URL.format(domain="eigene-domain.example")]
    assert "info" not in urls[0]
    assert (found.imap_host, found.smtp_port, found.smtp_security) == ("imap.eigene-domain.example", 587, "starttls")


def test_autoconfig_lookup_handles_errors():
    def offline(url, timeout):
        raise OSError("offline")

    assert autoconfig_lookup("info@eigene-domain.example", fetch=offline) is None
    assert autoconfig_lookup("info@eigene-domain.example", fetch=lambda u, t: b"<kaputt") is None


def test_explain_error_plain_language():
    # Testknopf der Einrichtung (test=True): Hinweise auf Serveradresse, Port und Verschlüsselung
    assert "nicht gefunden" in explain_error(socket.gaierror(11001, "getaddrinfo failed"), test=True)
    assert "antwortet nicht" in explain_error(TimeoutError(), test=True)
    assert "lehnt die Verbindung ab" in explain_error(ConnectionRefusedError(), test=True)
    assert "Verschlüsselungsart" in explain_error(ssl.SSLError("bad"))
    assert "App-Passwort" in explain_error(imaplib.IMAP4.error("[AUTHENTICATIONFAILED] Invalid credentials"), "Gmail")
    assert "App-Passwort" in explain_error(smtplib.SMTPAuthenticationError(535, b"5.7.8"), "iCloud")
    assert "nicht freigeschaltet" in explain_error(imaplib.IMAP4.error("IMAP access is disabled"))


def test_explain_error_masks_addresses():
    text = explain_error(smtplib.SMTPException("rejected a1b2c3d4-1111-2222-3333-444444444001@ziel.example.invalid"))
    assert "1111-2222" not in text


def test_check_account_against_local_servers(imap_server, smtp_server):
    ok, message = check_account(make_account(imap_port=imap_server.port, smtp_port=smtp_server.port), IMAP_LOGIN_SECRET)
    assert ok, message
    assert smtp_server.sink.envelopes == []  # der Test sendet keine Mail


def test_check_account_reports_unreachable_server():
    ok, message = check_account(make_account(imap_port=free_port(), smtp_port=free_port()), "x")
    assert not ok and message.startswith("Lesen (IMAP):")
