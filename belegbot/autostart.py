"""„Mit Windows starten“: Eintrag nur für den aktuellen Benutzer, ohne Administratorrechte.

Annahme (Stufe 2g): Wert „BelegBot“ unter ``HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run`` mit dem Aufruf
``"…\\BelegBot.exe" --tray``. Der Zugriff läuft über eine austauschbare Schnittstelle (``Ablage``): Tests und
der portable bzw. Testbetrieb mit ``BELEGBOT_HOME`` schreiben nie in die echte Registrierung, sondern in eine Datei.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Callable, Optional, Protocol

from belegbot import config as cfg
from belegbot import paket

logger = logging.getLogger(__name__)
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
WERT = cfg.APP_NAME


class Ablage(Protocol):
    def lesen(self) -> Optional[str]: ...
    def schreiben(self, befehl: str) -> None: ...
    def entfernen(self) -> None: ...


class RegistryAblage:
    """HKCU\\…\\Run (nur der aktuelle Benutzer, keine Adminrechte)."""

    def lesen(self) -> Optional[str]:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                return str(winreg.QueryValueEx(key, WERT)[0])
        except OSError:
            return None

    def schreiben(self, befehl: str) -> None:
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, WERT, 0, winreg.REG_SZ, befehl)

    def entfernen(self) -> None:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, WERT)
        except FileNotFoundError:
            pass


class DateiAblage:
    """Ersatz für Tests und den Betrieb mit BELEGBOT_HOME: eine JSON-Datei statt der Registrierung."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def lesen(self) -> Optional[str]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8")).get(WERT)
        except (OSError, ValueError, AttributeError):
            return None

    def schreiben(self, befehl: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({WERT: befehl}), encoding="utf-8")

    def entfernen(self) -> None:
        self.path.unlink(missing_ok=True)


class PaketAblage:
    """Store-Paket (3a): kein eigener Eintrag, die Startaufgabe des Pakets ruft BelegBot auf (siehe ``paket``)."""

    def lesen(self) -> Optional[str]:
        return None

    def schreiben(self, befehl: str) -> None:
        pass

    def entfernen(self) -> None:
        pass


def standard() -> Ablage:
    """Echte Registrierung nur ohne BELEGBOT_HOME (Tests setzen es immer, siehe tests/conftest.py)."""
    if paket.aktiv():
        return PaketAblage()
    if cfg._home_override() is not None:
        return DateiAblage(cfg.app_data_dir() / "autostart.json")
    return RegistryAblage()


def befehl() -> str:
    """Aufruf beim Windows-Start: nur das Tray-Symbol, kein Fenster."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --tray'
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    return f'"{pythonw if pythonw.exists() else exe}" -m belegbot --tray'


def soll_an(settings) -> bool:
    return bool(settings.tray and settings.autostart)


def abgleichen(settings, ablage: Optional[Ablage] = None, aufruf: Optional[str] = None) -> bool:
    """Eintrag passend zu den Einstellungen schreiben oder entfernen. Gibt zurück, ob er danach besteht."""
    if paket.aktiv():
        return soll_an(settings)
    ablage = ablage or standard()
    try:
        if soll_an(settings):
            ziel = aufruf or befehl()
            if ablage.lesen() != ziel:
                ablage.schreiben(ziel)
                logger.info("Autostart eingetragen")
            return True
        if ablage.lesen() is not None:
            ablage.entfernen()
            logger.info("Autostart entfernt")
    except OSError as exc:
        logger.warning("Autostart nicht änderbar: %s", exc)
    return ablage.lesen() is not None


FRAGE = ("BelegBot kann mit Windows starten und unten rechts im Infobereich weiterlaufen. So werden neue "
         "Rechnungen tagsüber zeitnah weitergeleitet.")
JA, NEIN = "&Ja, mit Windows starten", "&Nein"


def beim_start(settings, fertig: bool, fragen: Callable[[], bool], speichern: Callable[[], None],
               ablage: Optional[Ablage] = None, abgleich: bool = False) -> Optional[bool]:
    """Start (Stufe 2h): Aktualisierung ohne Feld „autostart“ trägt nie still ein, sondern fragt einmal.

    Gibt die Antwort zurück, wenn gefragt wurde, sonst None. Ein schon vorhandener Eintrag (0.6.0 gestartet)
    gilt als Ja, ohne Frage. Vor abgeschlossener Einrichtung oder ohne Infobereich wird nicht gefragt (der
    Assistent bzw. das Einschalten im Reiter „Betrieb“ entscheidet). ``abgleich`` = sonst wie 2g abgleichen (EXE).
    """
    ablage = ablage or standard()
    if not settings.autostart_frage:
        if abgleich:
            abgleichen(settings, ablage)
        return None
    if ablage.lesen() is not None:
        settings.autostart, settings.autostart_frage = True, False
        speichern()
        if abgleich:
            abgleichen(settings, ablage)
        return None
    if not (fertig and settings.tray):
        return None
    antwort = bool(fragen())
    settings.autostart, settings.autostart_frage = antwort, False
    speichern()
    abgleichen(settings, ablage)
    logger.info("Autostart-Rückfrage beantwortet: %s", "ja" if antwort else "nein")
    return antwort
