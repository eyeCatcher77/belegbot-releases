"""Rückläufer von DATEV Upload Mail im Postfach erkennen.

Alle Muster sind „ungeprüft“: Sie stammen aus DATEV-Hilfe und Community-Zitaten, nicht aus
einer echten Abweisung an BelegBot. Sobald eine echte Rückmeldung vorliegt, Muster anpassen
und ``ungeprueft`` auf False setzen.
"""

from __future__ import annotations

import email
import re
from dataclasses import dataclass, field
from typing import List, Optional

from belegbot.models import InvoiceProfile
from belegbot.util import dekodiere, message_id_hash, parse_mail_date

UPLOAD_DOMAIN = "uploadmail.datev.de"
BOUNCE_SENDERS = ("mailer-daemon", "postmaster")
# Ohne Anfangsprüfung und Obergrenze bräuchte ein langer Text ohne „@“ quadratisch viel Zeit (2d)
_TARGET_RE = re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@uploadmail\.datev\.de", re.IGNORECASE)


@dataclass(frozen=True)
class Muster:
    id: str
    texte: tuple
    grund: str
    quelle: str
    ungeprueft: bool = True


MUSTER = [
    Muster("absender", ("sender address not authorized", "security policy violation"),
           "DATEV hat die Absenderadresse nicht angenommen (Absender in DATEV nicht freigegeben).",
           "DATEV Dok.-Nr. 1022975 laut DATEV-Community"),
    Muster("anhang", ("keinen gültigen anhang", "keinen gueltigen anhang", "no valid attachment"),
           "DATEV hat in der Mail keinen gültigen Anhang gefunden.",
           "DATEV-Community (Meldung bei Mails ohne PDF/TIFF)"),
]
UNBEKANNT = "DATEV hat eine Mail abgewiesen (Grund nicht erkannt)."


@dataclass
class Ruecklaeufer:
    mid_hash: str
    datum: str
    grund: str
    muster_id: str = ""
    ungeprueft: bool = True
    firma_id: str = ""
    ziel_adressen: List[str] = field(default_factory=list)


def bounce_profile(account_id: str) -> InvoiceProfile:
    return InvoiceProfile(id="", name="Rückläufer", account_id=account_id, sender_filter=",".join(BOUNCE_SENDERS),
                          dkim_pflicht=False)


def _text(msg) -> str:
    parts = []
    for part in msg.walk():
        if part.get_content_maintype() == "text":
            payload = part.get_payload(decode=True) or b""
            parts.append(dekodiere(payload, part.get_content_charset()))
        elif part.get_content_type() in ("message/delivery-status", "message/rfc822", "text/rfc822-headers"):
            parts.append(str(part))
    return "\n".join(parts)


def erkennen(raw: bytes) -> Optional[Ruecklaeufer]:
    """Rückläufer einer Mail an Upload Mail? Sonst None. Liest nur."""
    msg = email.message_from_bytes(raw)
    sender = str(msg.get("From", "")).lower()
    is_report = msg.get_content_type() == "multipart/report"
    if not (is_report or any(s in sender for s in BOUNCE_SENDERS)):
        return None
    text = _text(msg)
    lowered = text.casefold()
    if not _TARGET_RE.search(text):   # nur Rückläufer von Mails an eine Upload-Mail-Adresse
        return None
    muster = next((mu for mu in MUSTER if any(t in lowered for t in mu.texte)), None)
    from belegbot.mail.parse import message_id
    return Ruecklaeufer(
        mid_hash=message_id_hash(message_id(msg)), datum=parse_mail_date(msg.get("Date", "")),
        grund=muster.grund if muster else UNBEKANNT, muster_id=muster.id if muster else "",
        ungeprueft=muster.ungeprueft if muster else True,
        ziel_adressen=sorted({a.lower() for a in _TARGET_RE.findall(text)}))
