"""Lokale Test-Mailserver (nur 127.0.0.1) und erfundene Testmails.

SMTP: aiosmtpd mit Anmeldung ohne TLS (nur hier) und DATEV-ähnlicher Abweisung (550 5.7.1).
IMAP: pymap mit In-Memory-Daten (Demo-Benutzer). Keine echten Postfächer, keine echten Daten.
"""

from __future__ import annotations

import imaplib
import socket
import subprocess
import sys
import time
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from datetime import datetime, timezone
from typing import Iterable, Optional, Tuple

from aiosmtpd.controller import Controller
from aiosmtpd.smtp import AuthResult

from tests.dkim_hilfe import signiere

HOST = "127.0.0.1"
IMAP_USER = "demouser"
IMAP_LOGIN_SECRET = "demopass"  # Demo-Zugang von pymap, kein echtes Kennwort. leak-gate: ok
REJECT_TEXT = "5.7.1 Security policy violation: sender address not authorized"


def free_port() -> int:
    with socket.socket() as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


class SmtpSink:
    def __init__(self):
        self.envelopes = []
        self.reject_senders: set = set()

    async def handle_MAIL(self, server, session, envelope, address, mail_options):
        if address.lower() in self.reject_senders:
            return f"550 {REJECT_TEXT}"
        envelope.mail_from = address
        envelope.mail_options.extend(mail_options)
        return "250 OK"

    async def handle_DATA(self, server, session, envelope):
        self.envelopes.append(envelope)
        return "250 OK"


def _accept_all(server, session, envelope, mechanism, auth_data):
    return AuthResult(success=True)


class SmtpServer:
    def __init__(self):
        self.port = free_port()
        self.sink = SmtpSink()
        self.controller = Controller(self.sink, hostname=HOST, port=self.port,
                                     authenticator=_accept_all, auth_require_tls=False)

    def __enter__(self):
        self.controller.start()
        return self

    def __exit__(self, *exc):
        self.controller.stop()


PYMAP_WRAPPER = (
    "import asyncio, sys; "
    "sys.platform == 'win32' and setattr(asyncio.ProactorEventLoop, 'add_signal_handler', lambda *a, **k: None); "
    "from pymap.main import main; "
    "sys.argv = ['pymap', '--host', '127.0.0.1', '--port', sys.argv[1], 'dict', '--demo-data']; "
    "main()"
)


class ImapServer:
    def __init__(self):
        self.port = free_port()
        self.proc: Optional[subprocess.Popen] = None

    def __enter__(self):
        self.proc = subprocess.Popen([sys.executable, "-c", PYMAP_WRAPPER, str(self.port)],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                conn = imaplib.IMAP4(HOST, self.port, timeout=2)
                conn.logout()
                return self
            except OSError:
                time.sleep(0.2)
        self.__exit__()
        raise RuntimeError("pymap nicht erreichbar")

    def __exit__(self, *exc):
        if self.proc:
            self.proc.terminate()
            self.proc.wait(10)

    def client(self) -> imaplib.IMAP4:
        conn = imaplib.IMAP4(HOST, self.port, timeout=10)
        conn.login(IMAP_USER, IMAP_LOGIN_SECRET)
        return conn

    def append(self, message: bytes, folder: str = "INBOX") -> None:
        conn = self.client()
        try:
            typ, data = conn.append(folder, None, None, message)
            assert typ == "OK", data
        finally:
            conn.logout()

    def flags(self, folder: str = "INBOX") -> list:
        conn = self.client()
        try:
            conn.select(folder, readonly=True)
            _, data = conn.uid("fetch", "1:*", "(FLAGS)")
            return [d for d in data if d]
        finally:
            conn.logout()


def build_mail(sender: str = "Rechnungen <rechnung@shop.example.com>", subject: str = "Ihre Rechnung",
               text: Optional[str] = None, html: Optional[str] = None,
               attachments: Iterable[Tuple[str, bytes, str]] = (), message_id: Optional[str] = None,
               date: Optional[datetime] = None, inline_images: Iterable[Tuple[str, bytes]] = (),
               auth: Optional[str] = "pass", to: str = "kunde@example.com") -> bytes:
    """Erfundene Mail. ``attachments``: (Dateiname, Bytes, MIME-Typ). ``inline_images``: (Content-ID, PNG).

    ``auth``: ``pass`` gültige DKIM-Signatur der Absender-Domain (Testschlüssel), ``fail`` Text danach verändert,
    None ohne Signatur. Enthält es ``;``, steht es als ``Authentication-Results`` in einer Mail ohne Signatur.
    """
    msg = EmailMessage()
    if auth and ";" in auth:
        msg["Authentication-Results"] = auth
    msg["From"] = sender
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = format_datetime(date or datetime.now(timezone.utc))
    msg["Message-ID"] = message_id or make_msgid(domain="shop.example.com")
    msg.set_content(text or "Vielen Dank für Ihren Einkauf. Ihre Rechnung finden Sie in dieser Mail.")
    if html:
        msg.add_alternative(html, subtype="html")
        if inline_images:
            html_part = msg.get_payload()[-1]
            for cid, data in inline_images:
                html_part.add_related(data, maintype="image", subtype="png", cid=f"<{cid}>")
    for filename, data, mime in attachments:
        maintype, subtype = mime.split("/", 1)
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    raw = msg.as_bytes()
    if auth in ("pass", "fail"):
        raw = signiere(raw, sender.rsplit("@", 1)[-1].rstrip(">").strip())
    return raw + b"nachtraeglich angehaengt\n" if auth == "fail" else raw
