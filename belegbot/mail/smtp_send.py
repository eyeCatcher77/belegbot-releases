"""SMTP-Versand: je Beleg eine neue Mail mit genau einem PDF, Absender = Postfach."""

from __future__ import annotations

import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from typing import Callable, Optional

from belegbot.mail.imap_fetch import LOOPBACK_HOSTS
from belegbot.models import MailAccount
from belegbot.tls import create_context
from belegbot.util import einzeilig, mask_addresses_in_text

GESENDET = "gesendet"
ABGEWIESEN = "abgewiesen"
FEHLER = "fehler"


@dataclass
class SendResult:
    status: str            # gesendet | abgewiesen | fehler
    code: Optional[int] = None
    detail: str = ""


def build_message(sender: str, recipient: str, subject: str, pdf_bytes: bytes, filename: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = recipient
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=sender.rsplit("@", 1)[-1] if "@" in sender else None)
    msg.set_content("Beleg im Anhang (automatisch gesendet mit BelegBot).\n")
    subtype = "xml" if filename.lower().endswith(".xml") else "pdf"   # XML nur an das E-Rechnungspostfach
    msg.add_attachment(pdf_bytes, maintype="application", subtype=subtype, filename=filename)
    return msg


def open_smtp(account: MailAccount, password: str, timeout: float = 30.0) -> smtplib.SMTP:
    from belegbot.mail.autodetect import OUTLOOK_HINWEIS, NichtUnterstuetzt, ist_outlook
    if ist_outlook(account):                 # Outlook.com/Microsoft 365: kein Anmeldeversuch (2k)
        raise NichtUnterstuetzt(OUTLOOK_HINWEIS)
    host, port = account.smtp_host, int(account.smtp_port)
    security = (account.smtp_security or "ssl").lower()
    if security == "ssl":
        conn = smtplib.SMTP_SSL(host, port, timeout=timeout, context=create_context())
    elif security == "starttls":
        conn = smtplib.SMTP(host, port, timeout=timeout)
        conn.starttls(context=create_context())
    elif security == "none" and host in LOOPBACK_HOSTS:
        conn = smtplib.SMTP(host, port, timeout=timeout)
    else:
        raise ValueError("Unverschlüsselter Versand ist nur für 127.0.0.1 erlaubt")
    try:
        if password:
            conn.login(account.login, password)
    except Exception:
        conn.close()
        raise
    return conn


def _classify(code: Optional[int], text: str) -> SendResult:
    status = ABGEWIESEN if code is not None and 500 <= code < 600 else FEHLER
    return SendResult(status, code, mask_addresses_in_text(text))


def send_beleg(
    account: MailAccount,
    password: str,
    recipient: str,
    pdf_path: Path,
    filename: str,
    subject: str,
    connect: Callable[..., smtplib.SMTP] = open_smtp,
) -> SendResult:
    """Sendet genau ein PDF. Antworten 5xx → abgewiesen, sonst Fehler; nie eine Ausnahme nach außen."""
    try:
        pdf_bytes = Path(pdf_path).read_bytes()
    except OSError as exc:
        return SendResult(FEHLER, None, f"PDF nicht lesbar: {exc.strerror or exc}")
    try:
        msg = build_message(account.email, recipient, einzeilig(subject), pdf_bytes, einzeilig(filename))
    except (ValueError, LookupError) as exc:       # z. B. unzulässige Zeichen: nie die ganze Sendung abbrechen
        return SendResult(FEHLER, None, f"Versandmail nicht erstellbar ({type(exc).__name__})")
    try:
        conn = connect(account, password)
    except smtplib.SMTPResponseException as exc:
        return _classify(exc.smtp_code, f"Anmeldung: {exc.smtp_code} {exc.smtp_error!r}")
    except UnicodeError:                           # der Fehlertext nennt ein Zeichen des Kennworts
        return SendResult(FEHLER, None, "Verbindung: Benutzername oder Kennwort enthält unzulässige Zeichen")
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        return SendResult(FEHLER, None, mask_addresses_in_text(f"Verbindung: {exc}"))
    try:
        refused = conn.send_message(msg, from_addr=account.email, to_addrs=[recipient])
        if refused:
            code, text = next(iter(refused.values()))
            return _classify(code, f"{code} {text!r}")
        return SendResult(GESENDET, 250, "")
    except smtplib.SMTPRecipientsRefused as exc:
        code, text = next(iter(exc.recipients.values()))
        return _classify(code, f"{code} {text!r}")
    except smtplib.SMTPResponseException as exc:  # SenderRefused, DataError, …
        return _classify(exc.smtp_code, f"{exc.smtp_code} {exc.smtp_error!r}")
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        return SendResult(FEHLER, None, mask_addresses_in_text(f"Versand: {exc}"))
    finally:
        try:
            conn.quit()
        except Exception:  # noqa: BLE001
            conn.close()
