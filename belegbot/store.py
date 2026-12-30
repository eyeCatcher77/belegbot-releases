"""Konfiguration laden und speichern (atomar, robust gegen beschädigte Einträge)."""

from __future__ import annotations

import json
import logging
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from belegbot import config as cfg
from belegbot import secret_store
from belegbot.atomic_io import atomic_write_json
from belegbot.models import (
    DEFAULT_BELEGTYPEN, DEFAULT_FIRMA_ID, LISTE_NIE, AppSettings, Belegtyp, Config, ExclusionEntry, Firma,
    InvoiceProfile, ListenEintrag, MailAccount,
)

logger = logging.getLogger(__name__)


def _load_list(raw, cls, label: str) -> list:
    items = []
    for entry in raw if isinstance(raw, list) else []:
        try:
            items.append(cls.from_dict(entry))
        except (TypeError, ValueError, AttributeError) as exc:
            logger.warning("Ungültiger Eintrag in %s übersprungen: %s", label, exc)
    return items


def load_config(path: Optional[Path] = None) -> Config:
    path = Path(path) if path else cfg.config_file()
    if not path.exists():       # neue Einrichtung: eigene Kennung, nie Reste einer früheren „firma-1“ (2k)
        return Config(firmen=[Firma(uuid.uuid4().hex[:12], "Firma 1")])
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        logger.error("Konfiguration nicht lesbar (%s), starte mit Vorgaben", exc)
        return Config()
    if not isinstance(data, dict):
        return Config()
    schema = data.get("schema") or 1
    if isinstance(schema, int) and schema < 2:
        data = migrate_v1(path, data)

    conf = Config()
    firmen = _load_list(data.get("firmen"), Firma, "firmen")
    if firmen:
        conf.firmen = firmen
    zuordnungen = data.get("zuordnungen")
    if isinstance(zuordnungen, dict):
        conf.zuordnungen = {str(k): str(v) for k, v in zuordnungen.items()}
    conf.accounts = _load_list(data.get("accounts"), MailAccount, "accounts")
    conf.profiles = _load_list(data.get("profiles"), InvoiceProfile, "profiles")
    belegtypen = _load_list(data.get("belegtypen"), Belegtyp, "belegtypen")
    if belegtypen:
        conf.belegtypen = belegtypen
    conf.exclusions = _load_list(data.get("exclusions"), ExclusionEntry, "exclusions")
    try:
        raw_settings = data.get("settings") or {}
        conf.settings = AppSettings.from_dict(raw_settings)
        if "assistent_erledigt" not in raw_settings and conf.settings.first_run_done:
            conf.settings.assistent_erledigt = ["betrieb"]    # vor 0.4.0 eingerichtet: Betrieb gilt als erledigt
        if "autostart" not in raw_settings:
            conf.settings.autostart_frage = True              # bis 0.5.x: Autostart erst nach Rückfrage (2h)
    except (TypeError, ValueError, AttributeError) as exc:
        logger.warning("Einstellungen ungültig, nutze Vorgaben: %s", exc)
    conf.listen = _load_list(data["listen"] if "listen" in data else [
        {"begriff": b, "liste": LISTE_NIE} for b in dict.fromkeys(conf.settings.excluded_attachment_keywords)],
        ListenEintrag, "listen")          # bis 0.11: eigene Stichwörter für Dateinamen → „Nie senden“ (2l)
    if conf.settings.first_run_done and _stichtage_ergaenzen(conf, path):
        save_config(conf, path)
    return conf


def _stichtage_ergaenzen(conf: Config, path: Path) -> bool:
    """Bis 0.6.x eingerichtet: Stichtag je Firma aus dem Versandprotokoll daneben, sonst heute (2h)."""
    from belegbot import stichtag
    from belegbot.ledger import Ledger
    if all(stichtag.lesen(f.stichtag) for f in conf.firmen):
        return False
    try:
        eintraege = Ledger(path.with_name(cfg.ledger_file().name)).entries
    except Exception as exc:  # noqa: BLE001 – unlesbares Protokoll: dann „ab heute“
        logger.warning("Versandprotokoll nicht lesbar, Stichtag = heute: %s", exc)
        eintraege = []
    for firma_id in stichtag.ergaenzen(conf, eintraege):
        logger.info("Stichtag ergänzt (%s): %s", firma_id, conf.firma(firma_id).stichtag)
    return True


def save_config(conf: Config, path: Optional[Path] = None) -> Path:
    path = Path(path) if path else cfg.config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "schema": cfg.CONFIG_SCHEMA,
        "accounts": [a.to_dict() for a in conf.accounts],
        "profiles": [p.to_dict() for p in conf.profiles],
        "belegtypen": [b.to_dict() for b in conf.belegtypen],
        "exclusions": [e.to_dict() for e in conf.exclusions],
        "settings": conf.settings.to_dict(),
        "firmen": [f.to_dict() for f in conf.firmen],
        "zuordnungen": dict(conf.zuordnungen),
        "listen": [e.to_dict() for e in conf.listen],
    }
    return atomic_write_json(path, data)


def migrate_v1(path: Path, data: dict) -> dict:
    """0.2.0 → 0.3.0: alles in „Firma 1“. Vorher Sicherung der alten Datei; nichts wird gelöscht.

    Zieladressen (``zieladresse:<belegtyp>``) und E-Rechnungspostfach (``erechnung:<postfach>``) werden im
    Anmeldeinformationsspeicher auf die neuen Schlüssel der Firma kopiert; die alten Einträge bleiben stehen.
    """
    backup = path.with_name(f"config.vor-0.3.0-{datetime.now():%Y%m%d-%H%M%S}.json")
    shutil.copy2(path, backup)
    def eintraege(name: str) -> list:
        return [e for e in data[name] if isinstance(e, dict)] if isinstance(data.get(name), list) else []

    accounts = eintraege("accounts")
    belegtypen = [b.get("id") for b in eintraege("belegtypen") if b.get("id")]
    for belegtyp_id in belegtypen or [b.id for b in DEFAULT_BELEGTYPEN]:
        old = secret_store.get_legacy(f"zieladresse:{belegtyp_id}")
        if old and not secret_store.get_target_address(DEFAULT_FIRMA_ID, belegtyp_id):
            secret_store.set_target_address(DEFAULT_FIRMA_ID, belegtyp_id, old)
    active = [a for a in accounts if a.get("erechnung_aktiv")]
    addresses = []
    for account in active:
        address = (secret_store.get_legacy(f"erechnung:{account.get('id')}") or "").strip()
        if address and address.lower() not in [a.lower() for a in addresses]:
            addresses.append(address)
    if addresses and not secret_store.get_erechnung_address(DEFAULT_FIRMA_ID):
        secret_store.set_erechnung_address(DEFAULT_FIRMA_ID, addresses[0])
    if len(addresses) > 1:
        logger.warning("Übernahme: %d verschiedene E-Rechnungspostfächer, verwendet wird das erste. "
                       "Bitte in der Einrichtung prüfen.", len(addresses))
    for account in accounts:
        account.setdefault("firma_id", DEFAULT_FIRMA_ID)
    migrated = dict(data, schema=2, accounts=accounts, zuordnungen={},
                    firmen=[Firma(DEFAULT_FIRMA_ID, "Firma 1", erechnung_aktiv=bool(active)).to_dict()])
    atomic_write_json(path, migrated)
    logger.info("Einstellungen aus 0.2.0 in „Firma 1“ übernommen, Sicherung: %s", backup.name)
    return migrated
