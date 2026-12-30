"""Zuordnung Profil → Belegtyp → Zieladresse. Vorgabe ist Rechnungseingang.

Unbekannte oder inaktive Belegtypen werden nicht auf einen anderen umgebogen:
lieber nicht senden als in den falschen Belegtyp.
"""

from __future__ import annotations

import re
from typing import Optional

from belegbot.erechnung import UPLOAD_MAIL_DOMAIN
from belegbot.models import DEFAULT_BELEGTYP_ID, Belegtyp, Config, InvoiceProfile
from belegbot.secret_store import SecretStore

_ADDRESS_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def belegtyp_for(profile: InvoiceProfile, conf: Config) -> Optional[Belegtyp]:
    belegtyp = conf.belegtyp(profile.belegtyp_id or DEFAULT_BELEGTYP_ID)
    return belegtyp if belegtyp and belegtyp.active else None


def is_valid_target(address: str) -> bool:
    return bool(address and _ADDRESS_RE.match(address.strip()))


UPLOAD_DOMAIN = "@" + UPLOAD_MAIL_DOMAIN
WARNUNG_ZIEL = ("Das ist keine DATEV-Upload-Mail-Adresse. Bitte die Adresse aus DATEV Unternehmen online, "
                "Belegtyp → Zieladresse, kopieren.")


def ist_upload_adresse(address: str) -> bool:
    """Zieladresse von DATEV Upload Mail? Andere Adressen sind erlaubt (Testumgebungen), aber nur nach Warnung."""
    return (address or "").strip().lower().endswith(UPLOAD_DOMAIN)


def target_for(belegtyp: Optional[Belegtyp], secrets: SecretStore, firma_id: str) -> Optional[str]:
    """Zieladresse des Belegtyps im DUo-Bestand der Firma; ohne Firma nie eine Adresse."""
    if belegtyp is None or not firma_id:
        return None
    address = secrets.target_address(firma_id, belegtyp.id)
    return address.strip() if address and is_valid_target(address) else None
