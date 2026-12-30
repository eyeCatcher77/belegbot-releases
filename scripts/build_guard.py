"""Vor dem Bauen: läuft BelegBot noch aus dem Zielordner, abbrechen, bevor PyInstaller etwas löscht (Stufe 2e-4).

PyInstaller löscht den alten Ordner dist\\BelegBot erst am Ende (COLLECT). Ist dann eine Datei gesperrt, weil
BelegBot.exe aus diesem Ordner läuft, bleibt ein halb gelöschter Ordner zurück. Diese Prüfung läuft am Anfang
der Spec-Datei und versucht jede Datei zum Schreiben zu öffnen (ohne etwas zu ändern).
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, List

MELDUNG = ("Abbruch vor dem Bauen: BelegBot läuft noch aus {ordner} (gesperrt: {dateien}). Bitte BelegBot "
           "beenden (auch im Infobereich) und den Bau erneut starten, oder mit --distpath in einen anderen Ordner "
           "bauen. Es wurde nichts gelöscht.")


def gesperrte_dateien(ordner: Path, oeffnen: Callable = open) -> List[str]:
    """Dateien im Ordner, die sich nicht zum Schreiben öffnen lassen (unter Windows: laufendes Programm)."""
    ordner = Path(ordner)
    if not ordner.is_dir():
        return []
    gesperrt = []
    for datei in sorted((p for p in ordner.rglob("*") if p.is_file()), key=lambda p: (len(p.parts), p)):
        try:
            with oeffnen(datei, "r+b"):
                pass
        except PermissionError:
            gesperrt.append(str(datei.relative_to(ordner)))
    return gesperrt


def pruefe_ziel(ordner: Path, oeffnen: Callable = open) -> None:
    gesperrt = gesperrte_dateien(ordner, oeffnen)
    if gesperrt:
        zeigen = ", ".join(gesperrt[:3]) + (f" und {len(gesperrt) - 3} weitere" if len(gesperrt) > 3 else "")
        raise SystemExit(MELDUNG.format(ordner=ordner, dateien=zeigen))
