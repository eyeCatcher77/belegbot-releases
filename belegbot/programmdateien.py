"""Programmdateien beim Start prüfen und unerwartete Fehler auffangen (Stufe 2e-4).

Fehlt eine Datei des Pakets oder ist sie nicht lesbar, zeigt BelegBot eine verständliche Meldung statt eines
Absturzes. Einstellungen und gespeicherte Daten werden dabei nur gelesen, nie verändert. Einzelheiten gehen ins
Protokoll, Mailadressen darin gekürzt; Kennwörter stehen in keiner Ausnahme von BelegBot.
"""

from __future__ import annotations

import logging
import traceback
from pathlib import Path
from typing import List, Optional


logger = logging.getLogger(__name__)

UNVOLLSTAENDIG = "Die Programmdateien von BelegBot sind unvollständig. Bitte installieren Sie BelegBot neu."
UNERWARTET = ("In BelegBot ist ein unerwarteter Fehler aufgetreten. Ihre Einstellungen und gespeicherten Daten "
              "bleiben erhalten. Bitte starten Sie BelegBot neu. Tritt der Fehler wieder auf, installieren Sie "
              "BelegBot bitte neu; Einstellungen und Daten bleiben dabei ebenfalls erhalten.")
ASSETS = ("belegbot.ico", "belegbot.png", "haekchen.svg", "punkt.svg", "zahnrad.svg", "beleg.svg",
          "pfeil_hoch.svg", "pfeil_runter.svg", "sonne.svg", "mond.svg")


def fehlende(assets_dir: Optional[Path] = None, library_file: Optional[Path] = None) -> List[str]:
    """Fehlende oder nicht lesbare Programmdateien (relativ zum Paket); leer = alles da."""
    from belegbot.app_icon import resource_root
    from belegbot.erkennung import library_file as default_library, load_library
    problems: List[str] = []
    try:
        load_library(library_file or default_library())
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        problems.append("belegbot/data/vorlagen.json")
    assets_dir = assets_dir or resource_root() / "assets"
    for name in ASSETS:
        try:
            if not (assets_dir / name).read_bytes():
                problems.append(f"assets/{name}")
        except OSError:
            problems.append(f"assets/{name}")
    return problems


def meldung_unvollstaendig() -> str:
    return UNVOLLSTAENDIG


def meldung_unerwartet() -> str:
    return UNERWARTET


def protokolliere(exc_type, exc, tb) -> str:
    """Einzelheiten ins Protokoll (Adressen gekürzt); gibt den geschriebenen Text zurück."""
    from belegbot.util import mask_addresses_in_text
    text = mask_addresses_in_text("".join(traceback.format_exception(exc_type, exc, tb)))
    logger.error("Unerwarteter Fehler:\n%s", text)
    return text
