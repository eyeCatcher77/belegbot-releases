"""Update-Hinweis (Stufe 2o, 2v): einmal am Tag nachsehen, ob es eine neue Version gibt, und sie auf Wunsch laden.

Der einzige Internetabruf ist die feste Adresse ``VERSION_URL``; der Installer wird nur auf Klick geladen, nach einem
zweiten Blick auf dieselbe Adresse (``neuestes``, 3e). Nur https mit
Zertifikatsprüfung (``belegbot.tls``), jede Weiterleitung nur auf ``ERLAUBTE_HOSTS``. Gesendet wird nichts außer der
normalen HTTP-Anfrage. Inhalte der Versionsdatei werden geprüft und nur angezeigt, nie ausgeführt.

Seit 2v zählt nur, was mit einem der fest eingebauten Schlüssel (``config.UPDATE_SCHLUESSEL``) unterschrieben ist
(Ed25519). ``version.json`` ist ein Umschlag ``{"angaben": base64, "unterschrift": base64}``; unterschrieben sind
``KONTEXT`` und die exakten Bytes der Angaben. Erst wird die Unterschrift geprüft, dann der Inhalt gelesen, und beides
noch einmal vor der Anzeige, vor dem Laden und direkt vor dem Start. Ohne eingebaute Schlüssel gibt es keine Suche.

Damit genügt ein übernommenes Release-Repo oder GitHub-Konto nicht mehr, um ein fremdes Programm zu verteilen. Was bleibt:
Wer das Repo beherrscht, kann Updates zurückhalten (auch eine ältere, echte Version anbieten, die neuer ist als die
laufende). Die Erstinstallation prüft diese Unterschrift nicht. Und auf einem schon befallenen Rechner schützt sie nicht.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import subprocess  # nur der geprüfte Installer mit vollem Pfad, ohne Shell  # nosec B404
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import weakref
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import date
from http.client import HTTPException
from pathlib import Path
from typing import Callable, Iterator, Optional
from urllib.parse import urlsplit

from belegbot import config as cfg
from belegbot import paket as store
from belegbot.atomic_io import atomic_write_json

logger = logging.getLogger(__name__)

VERSION_URL = "https://github.com/eyeCatcher77/belegbot-releases/releases/latest/download/version.json"
# github.com leitet Release-Downloads auf einen dieser beiden Speicher weiter (der zweite Name ist der ältere).
ERLAUBTE_HOSTS = frozenset({"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"})
MAX_VERSIONSDATEI = 16 * 1024
MAX_INSTALLER = 300 * 1024 * 1024
MAX_HINWEIS = 500
PRUEF_ABSTAND = 24 * 3600
_STUECK = 64 * 1024
KONTEXT = b"BelegBot-Update-v1\n"           # steht vor den unterschriebenen Bytes: die Unterschrift gilt nur für Updates

UNTERSCHRIFT_UNGUELTIG = ("Die Update-Datei ist nicht gültig unterschrieben und stammt vielleicht nicht von BelegBot. "
                          "Es wurde nichts installiert. Bitte installieren Sie im Moment auch von Hand kein Update und "
                          "versuchen Sie es in ein paar Tagen noch einmal.")
KEINE_SCHLUESSEL = "In dieser Version ist die Suche nach Updates noch nicht eingerichtet."
NICHT_NEUER = "Diese Version ist schon installiert. Es wurde nichts gestartet."


class UpdateFehler(Exception):
    """Suche oder Download nicht möglich; der Text ist für die Anzeige gedacht."""


class UnterschriftFehler(UpdateFehler):
    """Unterschrift fehlt oder passt zu keinem eingebauten Schlüssel; ``grund`` steht nur im Protokoll."""

    def __init__(self, grund: str):
        super().__init__(UNTERSCHRIFT_UNGUELTIG)
        self.grund = grund


class Abgebrochen(UpdateFehler):
    """Vom Nutzer oder durch einen beginnenden Abruf beendet."""


class ZuGross(UpdateFehler):
    """Mehr Daten als erlaubt bzw. angekündigt."""


@dataclass(frozen=True)
class Quelle:
    """Woher die Versionsdatei kommt, welche Adressen erlaubt sind und wessen Unterschrift gilt. Im Programm immer
    ``QUELLE``; Tests und der Selbsttest bauen eine eigene für 127.0.0.1 mit einem Testschlüssel."""
    url: str = VERSION_URL
    installer_anfang: str = VERSION_URL.partition("latest/")[0] + "download/"
    hosts: frozenset = ERLAUBTE_HOSTS
    schema: str = "https"
    zeitlimit: float = 15.0             # je Lesevorgang
    gesamt: float = 30.0                # ganze Versionsdatei
    schluessel: tuple = cfg.UPDATE_SCHLUESSEL


QUELLE = Quelle()


@dataclass(frozen=True)
class Angebot:
    """Geprüfter Inhalt der Versionsdatei; ``umschlag`` ist sie selbst, damit jeder Schritt neu prüfen kann."""
    version: str
    datum: str
    installer_url: str
    sha256: str
    groesse: int
    hinweis: str = ""
    umschlag: str = ""


# ---------- Adressen und Abruf ----------
def adresse_erlaubt(url: str, quelle: Quelle = QUELLE) -> bool:
    """Schema, Host und Port müssen passen; keine Anmeldedaten in der Adresse."""
    try:
        teile = urlsplit(url)
        port = teile.port
    except ValueError:
        return False
    return (teile.scheme == quelle.schema and teile.hostname in quelle.hosts and teile.username is None
            and teile.password is None and (quelle.schema != "https" or port in (None, 443)))


class _Weiterleitung(urllib.request.HTTPRedirectHandler):
    max_redirections = 5

    def __init__(self, quelle: Quelle):
        self.quelle = quelle

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not adresse_erlaubt(newurl, self.quelle):
            raise UpdateFehler("Weiterleitung auf eine nicht erlaubte Adresse")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _oeffnen(url: str, quelle: Quelle):
    """GET mit Zertifikatsprüfung. Eigener Opener: kein file:, ftp: oder data:, keine Cookies, keine Anmeldung."""
    from belegbot.tls import create_context
    if not adresse_erlaubt(url, quelle):
        raise UpdateFehler("Die Download-Adresse ist nicht erlaubt")
    if quelle.schema == "https":
        netz = [urllib.request.ProxyHandler(), urllib.request.HTTPSHandler(context=create_context())]
    else:                                                    # nur 127.0.0.1 in Tests und Selbsttest, ohne Proxy
        netz = [urllib.request.HTTPHandler()]
    opener = urllib.request.OpenerDirector()
    opener.addheaders = [("User-Agent", cfg.APP_NAME)]
    for handler in (*netz, _Weiterleitung(quelle), urllib.request.HTTPDefaultErrorHandler(),
                    urllib.request.HTTPErrorProcessor(), urllib.request.UnknownHandler()):
        opener.add_handler(handler)
    return opener.open(url, timeout=quelle.zeitlimit)


def _lesen(url: str, quelle: Quelle, grenze: int, gesamt: Optional[float], schreiben: Callable[[bytes], object],
           abbruch: Optional[threading.Event] = None, fortschritt: Optional[Callable[[int], None]] = None) -> None:
    """Stückweise lesen, höchstens ``grenze`` Bytes. Jeder Netzfehler wird ein ``UpdateFehler``."""
    ende = time.monotonic() + gesamt if gesamt else None
    menge = 0
    try:
        with _oeffnen(url, quelle) as antwort:
            while True:
                stueck = antwort.read1(_STUECK)
                if abbruch is not None and abbruch.is_set():         # auch nach dem letzten Stück
                    raise Abgebrochen("Abgebrochen")
                if ende and time.monotonic() > ende:
                    raise UpdateFehler("Zeitüberschreitung")
                if not stueck:
                    return
                menge += len(stueck)
                if menge > grenze:
                    raise ZuGross("Die Datei ist größer als erlaubt")
                schreiben(stueck)
                if fortschritt is not None:
                    fortschritt(menge)
    except urllib.error.HTTPError as exc:
        exc.close()
        raise UpdateFehler(f"Der Server meldet Fehler {exc.code}") from exc
    except (OSError, HTTPException, ValueError) as exc:
        raise UpdateFehler(f"Keine Verbindung ({type(getattr(exc, 'reason', exc)).__name__})") from exc


# ---------- Versionsdatei ----------
def version_zahlen(text: object) -> tuple:
    """„0.14.0“ → (0, 14, 0); Vergleich nach Zahlen, nicht nach Text."""
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){2}", text):
        raise UpdateFehler("Versionsdatei: ungültige Version")
    return tuple(int(teil) for teil in text.split("."))


def ist_neuer(version: str, als: str) -> bool:
    return version_zahlen(version) > version_zahlen(als)


def angebot_aus(daten: object, quelle: Quelle = QUELLE) -> Angebot:
    """Alle Felder prüfen; unbekannte Felder werden ignoriert, fehlende oder falsche brechen ab."""
    if not isinstance(daten, dict):
        raise UpdateFehler("Versionsdatei: kein gültiger Inhalt")
    version, datum, url, summe, groesse, hinweis = (
        daten.get(k) for k in ("version", "datum", "installer_url", "sha256", "groesse", "hinweis"))
    version_zahlen(version)
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", datum):
            raise ValueError
        date.fromisoformat(datum)
    except (TypeError, ValueError):
        raise UpdateFehler("Versionsdatei: ungültiges Datum") from None
    if (not isinstance(url, str) or not adresse_erlaubt(url, quelle) or not url.startswith(quelle.installer_anfang)
            or not re.fullmatch(r"[A-Za-z0-9._/:-]+\.exe", url) or ".." in url):
        raise UpdateFehler("Versionsdatei: ungültige Download-Adresse")
    if not isinstance(summe, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", summe):
        raise UpdateFehler("Versionsdatei: ungültige Prüfsumme")
    if not isinstance(groesse, int) or isinstance(groesse, bool) or not 0 < groesse <= MAX_INSTALLER:
        raise UpdateFehler("Versionsdatei: ungültige Größe")
    if not isinstance(hinweis, str):
        raise UpdateFehler("Versionsdatei: ungültiger Hinweis")
    hinweis = " ".join("".join(z if z.isprintable() else " " for z in hinweis).split())[:MAX_HINWEIS]
    return Angebot(version, datum, url, summe.lower(), groesse, hinweis)


def _json_eindeutig(roh: bytes) -> object:
    """JSON ohne doppelte Felder: zwei Programme dürfen dieselbe Datei nie verschieden lesen. ValueError bei Fehlern."""
    def felder(paare: list) -> dict:
        if len(dict(paare)) != len(paare):
            raise ValueError("doppeltes Feld")
        return dict(paare)
    try:
        return json.loads(roh.decode("utf-8"), object_pairs_hook=felder)
    except RecursionError as exc:
        raise ValueError("zu tief verschachtelt") from exc


def _base64(text: object) -> bytes:
    """Nur die eine übliche Schreibweise, ohne Leerraum und ohne überzählige Bits."""
    if not isinstance(text, str):
        raise ValueError("kein Text")
    daten = base64.b64decode(text, validate=True)
    if base64.b64encode(daten).decode("ascii") != text:
        raise ValueError("ungewöhnliche Schreibweise")
    return daten


def schluessel_gueltig(quelle: Quelle) -> list:
    """Brauchbare öffentliche Schlüssel der Quelle; ein falsch eingetragener zählt nicht."""
    return [bytes.fromhex(s) for s in quelle.schluessel if isinstance(s, str) and re.fullmatch(r"[0-9a-f]{64}", s)]


def eingerichtet() -> bool:
    """Ohne eingebaute Schlüssel gibt es weder Suche noch Angebot, im Store-Paket (3a) auch nicht."""
    return bool(schluessel_gueltig(QUELLE)) and not store.aktiv()


def _schluessel_noetig(quelle: Quelle) -> None:
    """Steht vor jeder Suche, jedem Download und jedem Start. Der Selbsttest (127.0.0.1, http) läuft auch im Store-Paket."""
    if quelle.schema == "https" and store.aktiv():
        raise UpdateFehler(store.UPDATES)
    if not schluessel_gueltig(quelle):
        raise UpdateFehler(KEINE_SCHLUESSEL)


def umschlag_oeffnen(roh: bytes, quelle: Quelle) -> bytes:
    """Unterschrift prüfen und erst dann die unterschriebenen Bytes herausgeben, sonst ``UnterschriftFehler``."""
    from nacl.exceptions import CryptoError
    from nacl.signing import VerifyKey
    if len(roh) > MAX_VERSIONSDATEI:
        raise UnterschriftFehler("Datei zu groß")
    try:
        daten = _json_eindeutig(roh)
        if not isinstance(daten, dict) or set(daten) != {"angaben", "unterschrift"}:
            raise ValueError("Felder angaben und unterschrift erwartet")
        angaben, unterschrift = _base64(daten["angaben"]), _base64(daten["unterschrift"])
        if len(unterschrift) != 64:
            raise ValueError("falsche Länge")
    except ValueError as exc:
        raise UnterschriftFehler(f"keine unterschriebene Versionsdatei ({exc})") from exc
    for schluessel in schluessel_gueltig(quelle):
        try:
            VerifyKey(schluessel).verify(KONTEXT + angaben, unterschrift)
        except (CryptoError, ValueError):
            continue
        return angaben
    raise UnterschriftFehler("passt zu keinem eingebauten Schlüssel")


def angaben_lesen(roh: bytes, quelle: Quelle = QUELLE) -> Angebot:
    """Inhalt der Angaben prüfen, noch **ohne** Unterschrift (auch für ``scripts/update_schluessel.py``)."""
    try:
        daten = _json_eindeutig(roh)
    except ValueError as exc:
        raise UpdateFehler("Versionsdatei: nicht lesbar") from exc
    return angebot_aus(daten, quelle)


def angebot_lesen(roh: bytes, quelle: Quelle = QUELLE) -> Angebot:
    """Unterschriebene Versionsdatei: der einzige Weg zu einem Angebot."""
    angebot = angaben_lesen(umschlag_oeffnen(roh, quelle), quelle)
    return replace(angebot, umschlag=roh.decode("utf-8"))


def _noch_gueltig(angebot: Angebot) -> None:
    """Vor dem Laden und direkt vor dem Start: Unterschrift, unveränderte Angaben und neuere Version noch einmal prüfen."""
    _schluessel_noetig(QUELLE)
    if angebot_lesen(angebot.umschlag.encode("utf-8", "replace"), QUELLE) != angebot:
        raise UnterschriftFehler("Angebot weicht von der unterschriebenen Datei ab")
    if not ist_neuer(angebot.version, cfg.VERSION):
        raise UpdateFehler(NICHT_NEUER)


# ---------- Gemerkter Stand (update.json im Datenordner, getrennt von den Einstellungen) ----------
@dataclass
class Stand:
    letzte_pruefung: float = 0.0
    spaeter: str = ""                       # diese Version wurde mit „Später“ ausgeblendet
    angebot: Optional[str] = None           # die unterschriebene Versionsdatei, unverändert


def stand_datei() -> Path:
    return cfg.app_data_dir() / "update.json"


def stand_laden() -> Stand:
    try:
        daten = json.loads(stand_datei().read_text(encoding="utf-8"))
        zeit, spaeter, angebot = (daten.get(k) for k in ("letzte_pruefung", "spaeter", "angebot"))
    except FileNotFoundError:
        return Stand()
    except (OSError, ValueError, AttributeError, RecursionError):
        logger.warning("Update-Stand nicht lesbar, beginne neu")
        return Stand()
    return Stand(float(zeit) if isinstance(zeit, (int, float)) and abs(zeit) < 1e12 else 0.0,
                 spaeter if isinstance(spaeter, str) else "", angebot if isinstance(angebot, str) else None)


def stand_speichern(stand: Stand) -> None:
    stand_datei().parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(stand_datei(), asdict(stand))


def faellig(jetzt: Optional[float] = None) -> bool:
    """Höchstens einmal je 24 Stunden; eine zurückgestellte Uhr zählt als fällig."""
    vergangen = (time.time() if jetzt is None else jetzt) - stand_laden().letzte_pruefung
    return vergangen < 0 or vergangen >= PRUEF_ABSTAND


def sichtbares_angebot() -> Optional[Angebot]:
    """Gemerkte neue Version, sofern sie neuer als das laufende Programm und nicht mit „Später“ ausgeblendet ist."""
    stand = stand_laden()
    if stand.angebot is None or not eingerichtet():
        return None
    try:                                                     # die Datei könnte verändert sein: gleiche Prüfung
        angebot = angebot_lesen(stand.angebot.encode("utf-8", "replace"), QUELLE)
    except UpdateFehler as exc:
        logger.warning("Gemerktes Update verworfen: %s", _fuers_protokoll(exc))
        stand.angebot = None
        stand_speichern(stand)
        return None
    return angebot if ist_neuer(angebot.version, cfg.VERSION) and angebot.version != stand.spaeter else None


def spaeter(version: str) -> None:
    """„Später“: bis zur nächsten neuen Version ausblenden."""
    stand = stand_laden()
    stand.spaeter = version
    stand_speichern(stand)


class _SuchAbbruch(threading.Event):
    """Gesetzt durch ``suche_abbrechen``, durch ``nutzer`` („Abbrechen“ im Download-Fenster) oder sobald irgendein
    BelegBot-Prozess abruft (Laufsperre)."""

    def __init__(self, nutzer: Optional[threading.Event] = None):
        super().__init__()
        self.nutzer = nutzer

    def is_set(self) -> bool:
        from belegbot import betrieb
        return super().is_set() or (self.nutzer is not None and self.nutzer.is_set()) or betrieb.lauf_aktiv()


_suchen: "weakref.WeakSet[threading.Event]" = weakref.WeakSet()


def suche_abbrechen() -> None:
    """Ein Abruf oder Versand beginnt: laufende Update-Suchen enden, damit beides nicht zugleich läuft."""
    for ereignis in list(_suchen):
        ereignis.set()


def _fuers_protokoll(exc: UpdateFehler) -> str:
    return f"Unterschrift ungültig, {exc.grund}" if isinstance(exc, UnterschriftFehler) else str(exc)


def versionsdatei_holen(quelle: Quelle, abbruch: Optional[threading.Event] = None) -> Angebot:
    _schluessel_noetig(quelle)
    puffer = bytearray()
    _lesen(quelle.url, quelle, MAX_VERSIONSDATEI, quelle.gesamt, puffer.extend, abbruch)
    return angebot_lesen(bytes(puffer), quelle)


def _abrufen(jetzt: Optional[float] = None, nutzer: Optional[threading.Event] = None) -> Angebot:
    """Versionsdatei holen und prüfen. Der Zeitpunkt wird vor dem Abruf gespeichert: auch ein Fehlschlag zählt, es
    bleibt bei einem selbsttätigen Abruf je 24 Stunden."""
    _schluessel_noetig(QUELLE)
    abbruch = _SuchAbbruch(nutzer)
    _suchen.add(abbruch)
    stand = stand_laden()
    stand.letzte_pruefung = time.time() if jetzt is None else jetzt
    stand_speichern(stand)
    try:
        return versionsdatei_holen(QUELLE, abbruch)
    except UpdateFehler as exc:
        logger.log(logging.WARNING if isinstance(exc, UnterschriftFehler) else logging.INFO,
                   "Suche nach Updates nicht möglich: %s", _fuers_protokoll(exc))
        raise


def suchen(von_hand: bool = False, jetzt: Optional[float] = None) -> Optional[Angebot]:
    """Gibt die neue Version zurück oder None (aktuell)."""
    angebot = _abrufen(jetzt)
    neu = ist_neuer(angebot.version, cfg.VERSION)
    stand = stand_laden()                                    # „Später“ kann inzwischen geklickt worden sein
    stand.angebot = angebot.umschlag if neu else None
    if von_hand:                                             # ausdrücklich gesucht: auch Ausgeblendetes wieder zeigen
        stand.spaeter = ""
    stand_speichern(stand)
    logger.info("Suche nach Updates: %s", f"Version {angebot.version} ist verfügbar" if neu else "kein Update")
    return angebot if neu else None


def neuestes(gemerkt: Angebot, abbruch: Optional[threading.Event] = None) -> Angebot:
    """Klick auf „Herunterladen und installieren“ (3e): Der Hinweis kann bis zu 24 Stunden alt sein, deshalb noch einmal
    nachsehen. Klappt das nicht oder ist das Ergebnis älter, bleibt es beim gemerkten Angebot; eine ungültige
    Unterschrift bricht ab. Der Download prüft das Ergebnis wie immer selbst noch einmal."""
    try:
        _noch_gueltig(gemerkt)
    except UpdateFehler as exc:
        logger.warning("Update nicht geladen: %s", _fuers_protokoll(exc))
        raise
    try:
        angebot = _abrufen(nutzer=abbruch)
    except UnterschriftFehler:
        raise
    except UpdateFehler:                                     # steht schon im Protokoll
        if abbruch is not None and abbruch.is_set():
            raise
        return gemerkt
    if ist_neuer(gemerkt.version, angebot.version):
        logger.info("Suche nach Updates: Version %s ist älter als das gemerkte Angebot", angebot.version)
        return gemerkt
    stand = stand_laden()
    stand.angebot = angebot.umschlag
    stand_speichern(stand)
    logger.info("Suche nach Updates: Version %s wird geladen", angebot.version)
    return angebot


# ---------- Download und Start des Installers ----------
PRUEFSUMME_FALSCH = ("Die heruntergeladene Datei ist beschädigt oder wurde verändert (Prüfsumme oder Größe stimmt "
                     "nicht). Sie wurde gelöscht und nicht gestartet. Bitte versuchen Sie es später noch einmal.")
SPEICHER_FEHLER = "Die Datei konnte nicht gespeichert werden. Ist genug Speicherplatz frei?"


@dataclass(frozen=True)
class Paket:
    """Geladener und geprüfter Installer im eigenen temporären Ordner."""
    pfad: Path
    angebot: Angebot

    def stimmt(self) -> bool:
        try:
            if self.pfad.stat().st_size != self.angebot.groesse:
                return False
            with open(self.pfad, "rb") as datei:
                return hashlib.file_digest(datei, "sha256").hexdigest() == self.angebot.sha256
        except OSError:
            return False

    def entfernen(self) -> None:
        from belegbot.render.edge import ordner_loeschen
        ordner_loeschen(self.pfad.parent, 1.0)


def herunterladen(angebot: Angebot, abbruch: Optional[threading.Event] = None,
                  fortschritt: Optional[Callable[[int], None]] = None) -> Paket:
    """Installer in einen neuen temporären Ordner laden. Nur bei passender Größe und Prüfsumme kommt ein Paket zurück,
    sonst ist der Ordner wieder gelöscht. Ohne gültige Unterschrift wird gar nichts geladen."""
    try:
        _noch_gueltig(angebot)                               # prüft auch die Version, sie wird Teil des Dateinamens
    except UpdateFehler as exc:
        logger.warning("Update nicht geladen: %s", _fuers_protokoll(exc))
        raise
    paket = Paket(Path(tempfile.mkdtemp(prefix="belegbot-update-")) / f"BelegBot-Setup-{angebot.version}.exe", angebot)

    def schreiben(stueck: bytes) -> None:
        try:
            datei.write(stueck)
        except OSError as exc:
            raise UpdateFehler(SPEICHER_FEHLER) from exc

    try:
        with open(paket.pfad, "xb") as datei:
            try:
                _lesen(angebot.installer_url, QUELLE, angebot.groesse, None, schreiben, abbruch, fortschritt)
            except ZuGross:
                raise UpdateFehler(PRUEFSUMME_FALSCH) from None
        if not paket.stimmt():
            raise UpdateFehler(PRUEFSUMME_FALSCH)
    except BaseException as exc:
        paket.entfernen()
        logger.warning("Version %s nicht geladen: %s", angebot.version, exc)
        raise
    logger.info("Version %s geladen, Prüfsumme stimmt", angebot.version)
    return paket


def installer_befehl(paket: Paket, neustart: str) -> list:
    """Stiller Ablauf mit Fortschrittsfenster (zugestimmt wurde in BelegBot); ``neustart``: „tray“ oder „fenster“."""
    return [str(paket.pfad), "/SP-", "/SILENT", "/NORESTART", f"/NEUSTART={neustart}"]


@contextmanager
def _unveraenderbar(pfad: Path) -> Iterator[None]:
    """Solange offen, kann kein Programm die Datei ändern, löschen oder ihren Ordner umbenennen; Lesen und Starten geht."""
    if sys.platform != "win32":  # pragma: no cover – BelegBot läuft nur unter Windows
        yield
        return
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                     wintypes.DWORD, wintypes.HANDLE]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    griff = kernel32.CreateFileW(str(pfad), 0x80000000, 1, None, 3, 0, None)     # GENERIC_READ, nur FILE_SHARE_READ
    if griff == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield
    finally:
        kernel32.CloseHandle(griff)


def installer_starten(paket: Paket, neustart: str) -> None:
    """Unterschrift, Version und Prüfsumme unmittelbar vor dem Start noch einmal prüfen (die Rückfrage kann lange offen
    gestanden haben). Von der Prüfsumme bis zum Start ist die Datei gesperrt, dazwischen kann sie niemand austauschen."""
    try:
        _noch_gueltig(paket.angebot)
        try:
            with _unveraenderbar(paket.pfad):
                if not paket.stimmt():
                    raise UpdateFehler(PRUEFSUMME_FALSCH)
                _starten(paket, neustart)
        except OSError as exc:                               # Datei fehlt oder ist gerade zum Schreiben offen
            raise UpdateFehler(PRUEFSUMME_FALSCH) from exc
    except UpdateFehler as exc:
        paket.entfernen()
        logger.warning("Installation nicht gestartet: %s", _fuers_protokoll(exc))
        raise
    logger.info("Installation von Version %s gestartet", paket.angebot.version)


def _starten(paket: Paket, neustart: str) -> None:
    # Der Installer startet später das neue BelegBot: keine Verweise auf den alten Programmordner vererben
    umgebung = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI", "_MEIPASS"))}
    umgebung["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        subprocess.Popen(installer_befehl(paket, neustart), cwd=paket.pfad.parent, env=umgebung,  # geprüfte Datei, voller Pfad, ohne Shell  # nosec B603
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        raise UpdateFehler("Die Installation konnte nicht gestartet werden.") from exc
