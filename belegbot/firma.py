"""Zuordnung Rechnung → Firma. Nicht eindeutig = nicht senden.

Reihenfolge: gemerkte Antwort zur Mail → Regel je Profil („Betreff oder Text enthält …“) →
Empfänger-/Alias-Adresse → gemerkte Antwort zum Absender → feste Firma des Postfachs →
einzige Firma. Treffen zwei Regeln oder zwei Empfänger verschiedener Firmen, ist das nicht eindeutig.
"""

from __future__ import annotations

from email.message import Message
from email.utils import getaddresses
from typing import Optional, Set, Tuple

from belegbot import models as m

RECIPIENT_HEADERS = ("To", "Cc", "Delivered-To", "X-Original-To")


def recipients(msg: Message) -> Set[str]:
    values = [v for h in RECIPIENT_HEADERS for v in msg.get_all(h, [])]
    return {addr.strip().lower() for _name, addr in getaddresses([str(v) for v in values]) if "@" in addr}


def _terms(text: str):
    return [t.strip().casefold() for t in text.split(",") if t.strip()]


def _single(candidates: Set[str], what: str) -> Tuple[Optional[str], str]:
    if len(candidates) == 1:
        return next(iter(candidates)), ""
    return None, f"Firma nicht eindeutig ({what} passen zu mehreren Firmen)"


def resolve_firma(conf: m.Config, account: m.MailAccount, profile: m.InvoiceProfile, msg: Message,
                  subject: str, body: str, mid_hash: str, sender: str) -> Tuple[Optional[str], str]:
    """Gibt (Firma-ID, "") oder (None, Grund) zurück."""
    known = {f.id for f in conf.firmen}

    def ok(firma_id: str) -> bool:
        return bool(firma_id) and firma_id in known

    remembered = conf.zuordnungen.get(f"mail:{mid_hash}", "") if mid_hash else ""
    if ok(remembered):
        return remembered, ""

    haystack = f"{subject}\n{body}".casefold()
    rules = {p.firma_id for p in conf.profiles
             if p.account_id == account.id and p.enabled and ok(p.firma_id) and p.firma_regel
             and any(t in haystack for t in _terms(p.firma_regel))}
    if rules:
        return _single(rules, "Regeln")
    if ok(profile.firma_id) and not profile.firma_regel:
        return profile.firma_id, ""

    aliases = {a.strip().lower(): f for a, f in account.empfaenger_firmen.items() if ok(f)}
    by_recipient = {aliases[r] for r in recipients(msg) if r in aliases}
    if by_recipient:
        return _single(by_recipient, "Empfängeradressen")

    by_sender = conf.zuordnungen.get(f"absender:{sender.strip().lower()}", "") if sender else ""
    if ok(by_sender):
        return by_sender, ""
    if ok(account.firma_id):
        return account.firma_id, ""
    if len(known) == 1:
        return next(iter(known)), ""
    return None, "Firma nicht eindeutig – bitte im Probelauf wählen"


def remember(conf: m.Config, beleg: m.Beleg, firma_id: str, for_sender: bool, sender_addr: str = "") -> None:
    """Antwort aus dem Probelauf merken: für diese Mail, auf Wunsch für alle Mails des Absenders."""
    if beleg.message_id_hash:
        conf.zuordnungen[f"mail:{beleg.message_id_hash}"] = firma_id
    if for_sender and sender_addr:
        conf.zuordnungen[f"absender:{sender_addr.strip().lower()}"] = firma_id
