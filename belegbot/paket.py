"""Läuft BelegBot als Paket aus dem Microsoft Store (MSIX, Stufe 3a)? Nur hier wird Windows danach gefragt.

Ein Programm, zwei Vertriebswege: Ohne Paketidentität (Installer-Fassung, Entwicklung) bleibt alles wie bisher. Mit
Paketidentität sucht BelegBot nicht selbst nach Updates, trägt nichts in die Registrierung ein und legt keine Aufgabe in
der Aufgabenplanung an. „Mit Windows starten“ übernimmt die Startaufgabe des Pakets (``packaging/msix``): Sie ruft
``BelegBot-Autostart.exe`` auf, eine Kopie von ``BelegBot.exe``, weil sich dort keine Argumente mitgeben lassen.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

AUTOSTART_EXE = "BelegBot-Autostart"
UPDATES = "Updates für BelegBot kommen über den Microsoft Store."
AUTOSTART_HINWEIS = ("Damit das wirkt, muss BelegBot auch in den Windows-Einstellungen unter „Apps“, „Autostart“ "
                     "eingeschaltet sein.")
ANDERE_FASSUNG = ("BelegBot ist auf diesem PC schon mit dem Installer eingerichtet. Damit keine Rechnung doppelt gesendet "
                  "wird, startet die Fassung aus dem Microsoft Store erst, wenn Sie die andere Fassung in den "
                  "Windows-Einstellungen unter „Apps“ deinstalliert haben.")


def paketname() -> str:
    """Voller Paketname oder "" ohne Paketidentität (``GetCurrentPackageFullName``)."""
    if sys.platform != "win32":  # pragma: no cover – BelegBot läuft nur unter Windows
        return ""
    import ctypes
    frage = ctypes.WinDLL("kernel32").GetCurrentPackageFullName
    laenge = ctypes.c_uint32(0)
    if frage(ctypes.byref(laenge), None) != 122:             # ERROR_INSUFFICIENT_BUFFER; 15700 = keine Paketidentität
        return ""
    puffer = ctypes.create_unicode_buffer(laenge.value)
    return puffer.value if frage(ctypes.byref(laenge), puffer) == 0 else ""


def aktiv() -> bool:
    return bool(paketname())


def durch_startaufgabe() -> bool:
    """Von der Startaufgabe des Pakets aufgerufen (nur sie benutzt diese EXE)."""
    return Path(sys.executable).stem.lower() == AUTOSTART_EXE.lower()


def andere_fassung() -> bool:
    """Im Store-Paket: Liegt daneben die Installer-Fassung? Beide zusammen könnten doppelt senden."""
    lokal = os.environ.get("LOCALAPPDATA", "")
    return bool(lokal) and aktiv() and (Path(lokal) / "Programs" / "BelegBot" / "BelegBot.exe").is_file()
