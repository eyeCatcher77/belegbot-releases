"""„Was ist neu?“ (Stufe 2w): die Neuerungen für Nutzer aus ``belegbot/data/neuerungen.json``, neueste Version zuerst.

Die Datei liegt im Programm und wird nie aus dem Netz geholt. Ihre Texte sind reiner Text, kein HTML und keine Links;
auch die Webseite und ``scripts/release-paket.ps1`` lesen sie. ``CHANGELOG.md`` bleibt daneben für Entwickler.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import List, Tuple

from belegbot import config as cfg
from belegbot import update
from belegbot.erkennung import library_file

TITEL = "Was ist neu?"
NICHT_LESBAR = ("Die Neuerungen lassen sich nicht anzeigen, weil eine Programmdatei fehlt oder beschädigt ist. Bitte "
                "installieren Sie BelegBot neu; Ihre Einstellungen bleiben dabei erhalten.")
MAX_SATZ = 180


@dataclass(frozen=True)
class Neuerung:
    version: str
    datum: str                    # JJJJ-MM-TT
    saetze: Tuple[str, ...]

    def titel(self) -> str:
        return f"Version {self.version} vom {date.fromisoformat(self.datum):%d.%m.%Y}"


def datei() -> Path:
    return library_file().with_name("neuerungen.json")


def _neuerung(roh: dict) -> Neuerung:
    version, datum, saetze = roh["version"], roh["datum"], roh["saetze"]
    update.version_zahlen(version)
    if date.fromisoformat(datum).isoformat() != datum:
        raise ValueError("Datum nicht als JJJJ-MM-TT")
    if not isinstance(saetze, list) or not 2 <= len(saetze) <= 5:
        raise ValueError("zwei bis fünf Sätze erwartet")
    for satz in saetze:
        if not isinstance(satz, str) or not satz.strip() or len(satz) > MAX_SATZ or not satz.isprintable():
            raise ValueError(f"Satz leer, länger als {MAX_SATZ} Zeichen oder mit Steuerzeichen")
    return Neuerung(version, datum, tuple(saetze))


def laden() -> List[Neuerung]:
    """Alle Versionen, neueste zuerst. ``OSError``: Datei nicht lesbar, ``ValueError``: Inhalt stimmt nicht."""
    try:
        liste = [_neuerung(roh) for roh in json.loads(datei().read_text(encoding="utf-8"))["versionen"]]
    except (KeyError, TypeError, RecursionError, update.UpdateFehler) as exc:
        raise ValueError(f"neuerungen.json: {type(exc).__name__}: {exc}") from exc
    if not liste or any(not update.ist_neuer(a.version, b.version) for a, b in zip(liste, liste[1:])):
        raise ValueError("neuerungen.json: leer oder nicht nach Version geordnet (neueste zuerst)")
    return liste


def erster_satz(version: str) -> str:
    """Kurzer Update-Hinweis für ``scripts/release-paket.ps1``; "" = kein Eintrag für diese Version."""
    return next((n.saetze[0] for n in laden() if n.version == version), "")


def aktualisiert(gesehen: str) -> bool:
    """Läuft eine neuere Version als die zuletzt gesehene? Nichts gemerkt oder unlesbar (bis 0.18.0) zählt als ja."""
    try:
        return update.ist_neuer(cfg.VERSION, gesehen)
    except update.UpdateFehler:
        return True
