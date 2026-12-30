"""Feste DATEV-Sperre (Stufe 2j): keine Schleife über Bestätigungsmails von DATEV Unternehmen online.

Mails, deren Absender (From, Reply-To, Return-Path, Sender) oder DKIM-Domain auf ``datev.de`` oder eine Subdomain
lautet, und Mails an oder von einer eigenen Zieladresse werden nie gesendet, nie vorgeschlagen und nie angelernt.
Nicht konfigurierbar: weder Profile noch „Immer senden“, „Anlernen“ oder die Ausnahmeliste heben das auf.
"""

from __future__ import annotations

import re
from email.message import Message
from email.utils import getaddresses
from typing import Iterable, List, Optional

from belegbot import mailanbieter
from belegbot.erkennung import domain_in, domain_of, sender_address

DATEV_DOMAIN = "datev.de"
GRUND = "DATEV-Mitteilung – wird nie gesendet"
MELDUNG = ("Mitteilungen von DATEV und Mails an oder von Ihren DATEV-Upload-Adressen sendet BelegBot nie, "
           "sonst würde jede Bestätigung von DATEV wieder an DATEV gehen (Schleife). Das lässt sich nicht abschalten.")

_ABSENDER = ("From", "Reply-To", "Return-Path", "Sender")
_EMPFAENGER = ("To", "Cc", "Delivered-To", "X-Original-To")
_DKIM_D = re.compile(r"(?:^|;)\s*d\s*=\s*([^\s;]+)", re.IGNORECASE)
_AUTH_D = re.compile(r"\bheader\.(?:d|i)\s*=\s*@?([^\s;()]+)", re.IGNORECASE)


def ist_datev_domain(domain: str) -> bool:
    return domain_in(domain, [DATEV_DOMAIN])


def ist_datev_absender(absender: str) -> bool:
    """Für Anzeige und Anlernen: Absender (Kopfzeile ``From``) bei DATEV."""
    return ist_datev_domain(domain_of(sender_address(absender)))


def anlernen_verboten(domains: Iterable[str], ziele: Iterable[str] = ()) -> Optional[str]:
    """Eine Prüfung für jeden Weg (Anlernen, Absender-Übersicht, Einstellungen): ``MELDUNG``, wenn eine der Domains
    oder Adressen zu DATEV gehört oder eine eigene Zieladresse ist (2t); die Meldung aus ``mailanbieter``, wenn sie
    einen ganzen Mail-Anbieter träfe (2u); sonst None."""
    teile = [d.strip().lower() for d in domains if d and d.strip()]
    eigene = {z.strip().lower() for z in ziele if z and z.strip()}
    if any(d in eigene or ist_datev_domain(domain_of(d) if "@" in d.strip("@") else d.strip("@")) for d in teile):
        return MELDUNG
    return mailanbieter.meldung(teile)


def _adressen(msg: Message, koepfe) -> List[str]:
    werte = [str(v) for k in koepfe for v in (msg.get_all(k) or [])]
    return [a.strip().lower() for _name, a in getaddresses(werte) if a.strip()]


def _dkim_domains(msg: Message) -> List[str]:
    found = [d for v in (msg.get_all("DKIM-Signature") or []) for d in _DKIM_D.findall(str(v))]
    found += [d.split("@")[-1] for v in (msg.get_all("Authentication-Results") or []) for d in _AUTH_D.findall(str(v))]
    return [d.strip().lower() for d in found]


def grund(msg: Message, eigene_ziele: Iterable[str] = ()) -> str:
    """``GRUND``, wenn die Mail gesperrt ist, sonst ""."""
    absender = _adressen(msg, _ABSENDER)
    if any(ist_datev_domain(domain_of(a)) for a in absender) or any(ist_datev_domain(d) for d in _dkim_domains(msg)):
        return GRUND
    ziele = {z.strip().lower() for z in eigene_ziele if z and z.strip()}
    if ziele & set(absender + _adressen(msg, _EMPFAENGER)):
        return GRUND
    return ""


def grund_absender(absender: str) -> str:
    """Nur der Absender ist bekannt (Kopfzeilen ohne weitere Felder, Versand)."""
    msg = Message()
    msg["From"] = absender or ""
    return grund(msg)
