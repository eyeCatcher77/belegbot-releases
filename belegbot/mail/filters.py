"""Profil-Filter und Ausnahmeliste."""

from __future__ import annotations

from typing import Optional

from belegbot.models import InvoiceProfile


def _terms(raw: str) -> list:
    return [t.strip().lower() for t in (raw or "").split(",") if t.strip()]


def check_message_filters(profile: InvoiceProfile, subject: str, body_text: str) -> Optional[str]:
    """None, wenn die Mail alle Inhaltsfilter besteht, sonst der Grund in Klartext.

    ``body_text`` ist bereits kleingeschrieben.
    """
    subject_lower = (subject or "").lower()
    for term in _terms(profile.blacklist):
        if term in subject_lower or term in body_text:
            return f"Ausschlussbegriff „{term}“ gefunden"
    must = _terms(profile.body_must_contain)
    if must and not any(term in body_text for term in must):
        return "Text enthält keinen der Pflichtbegriffe"
    for term in _terms(profile.body_must_not_contain):
        if term in body_text:
            return f"Text enthält „{term}“"
    return None


def subject_matches(profile: InvoiceProfile, subject: str) -> bool:
    keywords = _terms(profile.subject_filter)
    return not keywords or any(k in (subject or "").lower() for k in keywords)


def is_excluded(exclusion_key: str, message_id_hash: str, excluded_keys: set, sender: str = "") -> bool:
    """Ausnahmeliste: ein Beleg (Inhalt), die ganze Mail (Message-ID) oder ein Absender (Adresse/Domain)."""
    from belegbot.erkennung import sender_exclusion_keys
    return bool(exclusion_key and exclusion_key in excluded_keys) or bool(
        message_id_hash and f"mail:{message_id_hash}" in excluded_keys) or any(
        k in excluded_keys for k in sender_exclusion_keys(sender))
