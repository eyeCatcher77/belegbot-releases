"""Pfade und Konstanten.

Alle Datenpfade lassen sich über ``BELEGBOT_HOME`` umlenken (Tests, portabler Betrieb).
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

APP_NAME = "BelegBot"
VERSION = "0.20.2"
KEYRING_SERVICE = "BelegBot"
CONFIG_SCHEMA = 2
# Öffentliche Schlüssel für Updates (2v): Hauptschlüssel, Ersatzschlüssel, je 64 Zeichen 0-9 und a-f. Jeder allein genügt.
# Leer = keine Update-Suche. Nur hier ändern; nichts zur Laufzeit ergänzt sie. Anleitung: docs/RELEASE.md
UPDATE_SCHLUESSEL: tuple = (
    "0a0ab76d4d16d3882866ddaa9ed38e1555acd1929c8d9220350fc1f766cee939",
    "d213ef458f9702f8456ce3f4e9e1356fe606b57cbc058c1b08f8c9a9bfd31e5c",
)
# Wohin BelegBot sendet: fester Satz in Übersicht, Assistent und „Über BelegBot“ (2i).
ZIEL = "DATEV Unternehmen online"

# Markenhinweis (2t), gleichlautend in „Über BelegBot“, README und docs/TECHNIK.md.
MARKENHINWEIS = "DATEV ist eine Marke der DATEV eG. BelegBot ist kein Produkt der DATEV eG."
# Hinweis zur Herkunft (2y), gleichlautend im Assistenten (Schritt 1), in „Über BelegBot“ und oben in docs/TECHNIK.md.
HERKUNFTSHINWEIS = ("Keine offizielle DATEV-Software. BelegBot ist ein privates Hobbyprojekt, kostenlos und ohne "
                    "Gewähr.")

# Kein privates Postfach (2y): Warnkasten überall, wo eine Postfach-Adresse eingegeben wird (ui/widgets.postfach_warnung);
# das Häkchen nur im Assistenten, einmal je Einrichtung (AppSettings.postfach_betrieblich).
POSTFACH_WARNUNG_TITEL = "Bitte kein privates Postfach verbinden."
POSTFACH_WARNUNG_TEXT = (
    "Sonst können auch private Rechnungen bei Ihrer Steuerkanzlei landen. "
    "Am besten nehmen Sie ein eigenes Postfach nur für Rechnungen, zum Beispiel rechnung@, rechnungen@ oder invoice@ "
    "Ihrer Firma."
)
POSTFACH_BEWUSST = "Mir ist bewusst, dass ich nur betrieblich genutzte E-Mail-Konten verwenden soll."

# Haftungshinweis, fester Wortlaut. Nur hier ändern; README und docs/TECHNIK.md (Abschnitt „Haftung“, per Test
# geprüft) sind wortgleich, Dialog „Über BelegBot“ und Schritt 1 des Assistenten lesen ihn von hier.
HAFTUNGSHINWEIS = (
    "BelegBot ist kostenlos und wird ohne Gewähr bereitgestellt. Bitte prüfen Sie selbst, welche Belege an "
    "DATEV Unternehmen online übermittelt werden, und bewahren Sie die Original-E-Mails auf. BelegBot ersetzt "
    "keine Steuer- oder Rechtsberatung. Für Schäden durch unsachgemäße Nutzung, eine fehlerhafte eigene "
    "Einrichtung oder eigene Änderungen am Programm wird keine Haftung übernommen. Im Übrigen besteht eine "
    "Haftung nur im gesetzlich vorgeschriebenen Umfang, insbesondere bei Vorsatz und grober Fahrlässigkeit."
)
# Kennung der Fassung; weicht die gespeicherte ab, wird beim Öffnen der Einrichtung einmal neu bestätigt.
HAFTUNG_FASSUNG = hashlib.sha256(HAFTUNGSHINWEIS.encode("utf-8")).hexdigest()[:16]

# Warum es BelegBot gibt, fester Wortlaut. Nur hier ändern; steht nur im Dialog „Über BelegBot“ und in
# docs/TECHNIK.md (wortgleich, per Test geprüft), nie beim Start, im Assistenten oder als Benachrichtigung.
WARUM_TITEL = "Warum es BelegBot gibt"
WARUM_TEXT = (
    "Ich erlebe immer wieder, dass Unternehmerinnen und Unternehmer mit ihren Belegen allein gelassen werden: "
    "Rechnungen kommen per Mail, manche ohne PDF, und am Monatsende fehlt die Hälfte. BelegBot soll diese Arbeit "
    "abnehmen – kostenlos und ohne Abo.\n\n"
    "Wenn BelegBot Ihnen hilft, freue ich mich über einen Kaffee. Die Spende ist freiwillig und schaltet nichts "
    "frei.\n\n"
    "– Stefan"
)
SPENDEN_KNOPF = "Kaffee spendieren (PayPal)"
# Öffnet nur der Browser auf Klick; BelegBot ruft die Seite nie selbst ab.
SPENDEN_URL = "https://www.paypal.com/paypalme/StefanDiller"  # leak-gate: ok

# Hinweis zum E-Rechnungspostfach (2s), gleichlautend im Assistenten und im Firmendialog (ui/widgets.erechnung_hinweis).
ERECHNUNG_WOZU = "Für E-Rechnungen, die nur als XML-Datei kommen (z. B. XRechnung)."
ERECHNUNG_WARNUNG = "Upload Mail nimmt solche Dateien nicht an."
ERECHNUNG_OHNE = "Ohne Eintrag landen sie unter „bitte manuell hochladen“."
ERECHNUNG_LINK = "Noch kein E-Rechnungspostfach? Registrierung bei DATEV"
ERECHNUNG_KONTO = ("Nötig sind ein DATEV-Konto und einmalig die Identifizierung des Unternehmers mit Ausweis. "
                   "Registrierung und Empfang sind kostenfrei.")
# Öffnet nur der Browser auf Klick; BelegBot ruft die Seite nie selbst ab.
ERECHNUNG_REGISTRIERUNG_URL = "https://e-rechnungsplattform.apps.datev.de/register"


def _home_override() -> Path | None:
    raw = os.environ.get("BELEGBOT_HOME", "").strip()
    return Path(raw) if raw else None


def keyring_service() -> str:
    """Dienstname im Anmeldeinformationsspeicher. Mit BELEGBOT_HOME (Testbetrieb) je Datenordner ein eigener
    Namensraum: ein Test liest und überschreibt nie die echten Einträge (Stufe 2k)."""
    override = _home_override()
    if override is None:
        return KEYRING_SERVICE
    kennung = hashlib.sha256(str(override.resolve()).lower().encode("utf-8")).hexdigest()[:12]
    return f"{KEYRING_SERVICE}-test-{kennung}"


def app_data_dir() -> Path:
    """Konfiguration und Versandprotokoll: ``%APPDATA%\\BelegBot``."""
    override = _home_override()
    if override:
        return override / "roaming"
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(base) / APP_NAME


def local_data_dir() -> Path:
    """Arbeitsdateien (Ausgang, Edge-Profil): ``%LOCALAPPDATA%\\BelegBot``."""
    override = _home_override()
    if override:
        return override / "local"
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / APP_NAME


def config_file() -> Path:
    return app_data_dir() / "config.json"


def ledger_file() -> Path:
    return app_data_dir() / "versandprotokoll.json"


def log_file() -> Path:
    return app_data_dir() / "belegbot.log"


def zustand_file() -> Path:
    """Letzter Abruf, Ampel je Firma, Liste „bitte manuell hochladen“, Rückläufer."""
    return app_data_dir() / "zustand.json"


def lock_file() -> Path:
    """Sperre: nie zwei Läufe gleichzeitig (Oberfläche und Aufgabenplanung)."""
    return app_data_dir() / "lauf.lock"


def outbox_dir() -> Path:
    return local_data_dir() / "ausgang"


def edge_profile_root() -> Path:
    return local_data_dir() / "edge"


PDF_ATTACHMENT_EXTENSIONS = {".pdf"}
IMAGE_ATTACHMENT_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
OFFICE_ATTACHMENT_EXTENSIONS = {".docx", ".xlsx"}
LEGACY_ATTACHMENT_EXTENSIONS = {".doc", ".xls"}
XML_ATTACHMENT_EXTENSIONS = {".xml"}

# DATEV Upload Mail: höchstens 20 MB je Datei bzw. Mail (Dok.-Nr. 1007550, Stand 2022).
MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024
