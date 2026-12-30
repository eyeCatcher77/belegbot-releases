"""Kennwörter und Zieladressen im Windows-Anmeldeinformationsspeicher (keyring).

Nichts davon landet in config.json, im Protokoll oder in Fehlermeldungen.
"""

from __future__ import annotations

import logging
from typing import Optional

from belegbot import config as cfg

logger = logging.getLogger(__name__)

try:
    import keyring
    import keyring.errors
    KEYRING_AVAILABLE = True
except ImportError:  # pragma: no cover
    keyring = None
    KEYRING_AVAILABLE = False


def _get(key: str) -> Optional[str]:
    if not KEYRING_AVAILABLE:
        return None
    try:
        return keyring.get_password(cfg.keyring_service(), key)
    except (OSError, RuntimeError, keyring.errors.KeyringError) as exc:
        logger.warning("Anmeldeinformationsspeicher nicht lesbar: %s", type(exc).__name__)
        return None


def _set(key: str, value: str) -> bool:
    if not KEYRING_AVAILABLE:
        return False
    try:
        if value:
            keyring.set_password(cfg.keyring_service(), key, value)
        else:
            try:
                keyring.delete_password(cfg.keyring_service(), key)
            except keyring.errors.PasswordDeleteError:
                pass
        return True
    except (OSError, RuntimeError, keyring.errors.KeyringError) as exc:
        logger.warning("Anmeldeinformationsspeicher nicht beschreibbar: %s", type(exc).__name__)
        return False


def get_password(account_id: str) -> Optional[str]:
    return _get(f"postfach:{account_id}")


def set_password(account_id: str, password: str) -> bool:
    return _set(f"postfach:{account_id}", password)


def get_target_address(firma_id: str, belegtyp_id: str) -> Optional[str]:
    return _get(f"zieladresse:{firma_id}:{belegtyp_id}")


def set_target_address(firma_id: str, belegtyp_id: str, address: str) -> bool:
    return _set(f"zieladresse:{firma_id}:{belegtyp_id}", address.strip())


def get_erechnung_address(firma_id: str) -> Optional[str]:
    return _get(f"erechnung:firma:{firma_id}")


def set_erechnung_address(firma_id: str, address: str) -> bool:
    return _set(f"erechnung:firma:{firma_id}", address.strip())


def get_legacy(key: str) -> Optional[str]:
    """Schlüssel aus 0.2.0 (``zieladresse:<belegtyp>``, ``erechnung:<postfach>``), nur für die Übernahme."""
    return _get(key)


_ANFAENGE = ("postfach:", "zieladresse:", "erechnung:")
_NICHT_GEFUNDEN = 1168                      # Windows: ERROR_NOT_FOUND


def _win32cred():
    """Dieselbe Windows-Schnittstelle, die keyring nutzt; keyring selbst kann Einträge nicht auflisten."""
    from win32ctypes.pywin32 import win32cred
    return win32cred


def alle_loeschen() -> tuple[int, int]:
    """Alle eigenen Einträge entfernen (Deinstallation mit „Einstellungen löschen“, 2r): (gelöscht, nicht löschbar).

    Findet auch Einträge, die in den Einstellungen nicht mehr stehen. keyring legt sie unter dem Dienstnamen oder als
    „<Schlüssel>@<Dienst>“ ab; gelöscht wird nur, wo Zielname und Schlüssel genau dazu passen. Mit BELEGBOT_HOME ist
    der Dienst der Testnamensraum, die echten Einträge bleiben dann unberührt."""
    cred, dienst = _win32cred(), cfg.keyring_service()
    ziele = set()
    for suche in (dienst, *(f"{anfang}*" for anfang in _ANFAENGE)):      # nie alles auflisten: fremde Kennwörter
        try:
            gefunden = cred.CredEnumerate(suche, 0)
        except Exception as exc:  # noqa: BLE001 – die Fehlerklasse hängt von win32ctypes ab
            if getattr(exc, "winerror", None) == _NICHT_GEFUNDEN:
                continue
            raise
        for eintrag in gefunden:
            schluessel, ziel = eintrag.get("UserName") or "", eintrag["TargetName"]
            if (eintrag["Type"] == cred.CRED_TYPE_GENERIC and schluessel.startswith(_ANFAENGE)
                    and ziel in (dienst, f"{schluessel}@{dienst}")):
                ziele.add(ziel)
    offen = 0
    for ziel in ziele:
        try:
            cred.CredDelete(TargetName=ziel, Type=cred.CRED_TYPE_GENERIC)
        except Exception as exc:  # noqa: BLE001 – übrige Einträge trotzdem löschen
            offen += 1
            logger.warning("Eintrag im Anmeldeinformationsspeicher nicht löschbar: %s", type(exc).__name__)
    return len(ziele) - offen, offen


class SecretStore:
    """Schnittstelle für die Pipeline; Tests reichen ein Wörterbuch-Double hinein."""

    def password(self, account_id: str) -> Optional[str]:
        return get_password(account_id)

    def target_address(self, firma_id: str, belegtyp_id: str) -> Optional[str]:
        return get_target_address(firma_id, belegtyp_id)

    def erechnung_address(self, firma_id: str) -> Optional[str]:
        return get_erechnung_address(firma_id)


class MemorySecretStore(SecretStore):
    """Test-Double. ``targets``: ``"<firma>:<belegtyp>"`` oder kurz ``"<belegtyp>"`` (gilt für jede Firma)."""

    def __init__(self, passwords: dict | None = None, targets: dict | None = None, erechnung: dict | None = None):
        self.passwords = dict(passwords or {})
        self.targets = dict(targets or {})
        self.erechnung = dict(erechnung or {})

    def password(self, account_id: str) -> Optional[str]:
        return self.passwords.get(account_id)

    def target_address(self, firma_id: str, belegtyp_id: str) -> Optional[str]:
        return self.targets.get(f"{firma_id}:{belegtyp_id}", self.targets.get(belegtyp_id))

    def erechnung_address(self, firma_id: str) -> Optional[str]:
        return self.erechnung.get(firma_id)
