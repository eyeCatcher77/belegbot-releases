"""Datenmodelle: Postfach, Profil, Belegtyp, Ausnahme, Einstellungen, Beleg."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from typing import ClassVar, Dict, List, Optional

from belegbot import config as cfg

DEFAULT_BELEGTYP_ID = "rechnungseingang"
DEFAULT_FIRMA_ID = "firma-1"


# Zahlen aus einer beschädigten oder von Hand geänderten Einstellungsdatei bleiben in diesen Grenzen (2d)
_GRENZEN = {"max_emails_per_run": (1, 10_000), "date_filter_months": (0, 1200), "keep_outbox_days": (0, 36_500),
            "hintergrund_stunden": (1, 23), "tray_minuten": (1, 1440), "imap_port": (0, 65_535), "smtp_port": (0, 65_535)}


def _typ_passt(typ: str, wert) -> bool:
    if typ == "int":
        return isinstance(wert, int) and not isinstance(wert, bool)
    if typ == "List[str]":
        return isinstance(wert, list) and all(isinstance(w, str) for w in wert)
    if typ == "Dict[str, str]":
        return isinstance(wert, dict) and all(isinstance(w, str) for w in wert.values())
    return isinstance(wert, {"str": str, "bool": bool}.get(typ, object))


class _DictMixin:
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def _falscher_typ(cls, name: str) -> dict:
        """Feld mit falschem Typ: weglassen, es gilt die Vorgabe (fehlt ein Pflichtfeld, entfällt der Eintrag)."""
        return {}

    @classmethod
    def from_dict(cls, d: dict):
        werte = {}
        for f in fields(cls):
            if f.name not in d:
                continue
            wert = d[f.name]
            if not _typ_passt(f.type, wert):
                werte.update(cls._falscher_typ(f.name))
                continue
            if f.name in _GRENZEN:
                wert = min(max(wert, _GRENZEN[f.name][0]), _GRENZEN[f.name][1])
            werte[f.name] = wert
        return cls(**werte)


@dataclass
class MailAccount(_DictMixin):
    """Postfach mit Lese- (IMAP) und Sendezugang (SMTP). Kennwort liegt im keyring."""
    id: str
    name: str
    email: str = ""
    username: str = ""
    imap_host: str = ""
    imap_port: int = 993
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_security: str = "ssl"  # ssl | starttls | none (none nur für 127.0.0.1)
    provider: str = ""
    vorlagen_aus: List[str] = field(default_factory=list)  # abgewählte Vorlagen-IDs; Vorgabe: alle an
    firma_id: str = ""             # fest zugeordnete Firma; "" = gemeinsames Postfach mehrerer Firmen
    empfaenger_firmen: Dict[str, str] = field(default_factory=dict)  # Empfänger-/Alias-Adresse → Firma

    @property
    def login(self) -> str:
        return self.username or self.email


@dataclass
class InvoiceProfile(_DictMixin):
    """Suchprofil: welche Mails eines Postfachs als Beleg gelten."""
    id: str
    name: str
    account_id: str
    sender_filter: str = ""
    subject_filter: str = ""
    blacklist: str = ""
    body_must_contain: str = ""
    body_must_not_contain: str = ""
    enabled: bool = True
    belegtyp_id: str = DEFAULT_BELEGTYP_ID
    vorlage_id: str = ""          # aus der Vorlagen-Bibliothek (belegbot/data/vorlagen.json) erzeugt
    dkim_pflicht: bool = True     # False: Echtheit wird nicht geprüft, Treffer sind nur Vorschläge (2d-1)
    firma_id: str = ""            # Profil gehört zu einer Firma ("" = Firma des Postfachs)
    firma_regel: str = ""         # kommagetrennt: Betreff oder Text enthält → diese Firma
    lern_adresse: ClassVar[str] = ""    # nur beim Anlernen: Adresse für die Wahl „nur diese Adresse“, nie gespeichert

    @classmethod
    def _falscher_typ(cls, name: str) -> dict:
        raise ValueError(f"Feld {name} hat einen falschen Typ")     # ohne seine Filter fände ein Profil zu viel


@dataclass
class Firma(_DictMixin):
    """Oberste Ebene: eigener DUo-Bestand. Zieladressen und E-Rechnungspostfach im keyring."""
    id: str
    name: str
    erechnung_aktiv: bool = False
    vorlagen_aus: List[str] = field(default_factory=list)
    probelauf_offen: bool = False     # neue Firma: erst nach bestätigtem Probelauf senden (fehlt = bestätigt)
    stichtag: str = ""                # JJJJ-MM-TT: ältere Mails nie senden (belegbot.stichtag)

    @classmethod
    def _falscher_typ(cls, name: str) -> dict:
        return {name: True} if name == "probelauf_offen" else {}    # im Zweifel nicht senden


@dataclass
class Belegtyp(_DictMixin):
    """Belegtyp in DUo. Die Zieladresse je Firma liegt im keyring, nicht hier."""
    id: str
    name: str
    active: bool = True


DEFAULT_BELEGTYPEN = [
    Belegtyp(DEFAULT_BELEGTYP_ID, "Rechnungseingang", True),
    Belegtyp("rechnungsausgang", "Rechnungsausgang", False),
]


@dataclass
class ExclusionEntry(_DictMixin):
    """Ausnahmeliste: diese Mail bzw. diesen Anhang nie senden."""
    key: str
    label: str = ""
    added: str = ""


LISTE_NIE, LISTE_VORSCHLAG = "nie", "vorschlag"


@dataclass
class ListenEintrag(_DictMixin):
    """Eigene Stichwortliste (2l): Dokumente mit diesem Begriff „nie senden“ oder „nur vorschlagen“."""
    begriff: str
    liste: str = LISTE_NIE        # im Zweifel die strengere Liste; nie ein Weg zum automatischen Senden
    firma_id: str = ""            # "" = alle Firmen

    def __post_init__(self) -> None:
        self.begriff = " ".join(self.begriff.split())[:60]
        if not any(c.isalnum() for c in self.begriff):
            raise ValueError("Stichwort ist leer")
        if self.liste != LISTE_VORSCHLAG:
            self.liste = LISTE_NIE


@dataclass
class AppSettings(_DictMixin):
    max_emails_per_run: int = 100
    date_filter_months: int = 3
    date_from: str = ""
    date_to: str = ""
    include_trash: bool = False
    excluded_attachment_keywords: List[str] = field(default_factory=list)  # bis 0.11; seit 2l in Config.listen, bleibt stehen
    first_run_done: bool = False
    keep_outbox_days: int = 90
    support_contact: str = ""         # bis 0.7: Kontakt bei Fehlern; seit 2i ungenutzt, bleibt in der Datei
    einrichtung_hash: str = ""        # Kennwort des Einrichtungsbereichs: nur Hash mit Salz (belegbot.kennwort)
    hintergrund_stunden: int = 3      # Abstand der Aufgabenplanung
    hintergrund: str = ""             # Hintergrundlauf „an“ oder „aus“; leer = vor 0.18.0 eingerichtet (2v)
    haftung_bestaetigt: str = ""      # Zeitpunkt (ISO), zu dem der Haftungshinweis bei der Einrichtung bestätigt wurde
    haftung_fassung: str = ""         # Kennung der bestätigten Fassung (config.HAFTUNG_FASSUNG)
    schutz_aus: bool = False       # bewusst ohne Kennwort eingerichtet (Strg+Umschalt+E öffnet direkt)
    beratung: str = ""                # bis 0.7: Anzeigetext des Empfängers; seit 2i ungenutzt, bleibt in der Datei
    assistent_erledigt: List[str] = field(default_factory=list)  # Schritte des Assistenten ohne eigenes Merkmal
    farbschema: str = "system"        # „system“ (Wie Windows), „hell“ oder „dunkel“; fehlt = Wie Windows
    # Stufe 2g: Infobereich (Tray). Fehlende Felder in älteren Dateien = diese Vorgaben.
    tray: bool = True                 # „Im Infobereich (unten rechts) weiterlaufen“
    autostart: bool = True            # „Mit Windows starten“ (nur wirksam, wenn tray an ist)
    tray_minuten: int = 30            # „Abruf tagsüber alle … Minuten“ (15, 30 oder 60)
    tray_versand_melden: bool = False  # „Bei gesendeten Belegen benachrichtigen“
    autostart_frage: bool = False     # Aktualisierung ohne Feld „autostart“: einmal fragen statt still eintragen
    tray_hinweis_gezeigt: bool = False  # einmalige Benachrichtigung beim ersten Schließen ins Tray
    pdf_hinweis_aus: bool = False     # Hinweis vor dem Öffnen einer PDF aus einer Mail: „Nicht mehr anzeigen“ (2d-1)
    update_suchen: bool = True        # „Einmal am Tag nach Updates suchen“ (2o)
    gesehene_version: str = ""        # „BelegBot wurde aktualisiert“ ist bis zu dieser Version erledigt; leer = bis 0.18.0 (2w)
    postfach_betrieblich: bool = False  # Häkchen „nur betrieblich genutzte E-Mail-Konten“ im Assistenten (2y)

    def probelauf_bestaetigen(self) -> None:
        """Einrichtung fertig: Eine neue Einrichtung kennt die laufende Version schon, kein Hinweis auf ein Update."""
        if not self.first_run_done:
            self.first_run_done, self.gesehene_version = True, cfg.VERSION


# Zustände eines Kandidaten im Probelauf
NEU = "neu"
DUBLETTE = "dublette"
AUSGESCHLOSSEN = "ausgeschlossen"
BEIGABE = "beigabe"          # keine Rechnung: AGB, Auftragsbestätigung, Vertrag ... (belegbot.belegart)
MANUELL = "manuell"          # XML-Rechnung, Altformat: bitte manuell hochladen
UNKLAR = "unklar"            # früherer Versand ohne Ergebnis ("in Arbeit")
OHNE_ZIEL = "ohne_ziel"      # Belegtyp ohne Zieladresse
FEHLER = "fehler"
GESENDET = "gesendet"
ABGEWIESEN = "abgewiesen"
VORSCHLAG = "vorschlag"      # nie automatisch senden, nur im Probelauf von Hand
IN_PDF = "in_pdf"            # separate XML ist dieselbe Rechnung wie die eingebettete
PDF_ZUR_XML = "pdf_zur_xml"  # PDF ohne E-Rechnung neben einer XML: nicht senden (Dublette)
FIRMA_OFFEN = "firma_offen"  # Firma nicht eindeutig: nicht senden, im Probelauf wählen
DATEV = "datev"              # Mitteilung von DATEV bzw. Mail an/von einer Zieladresse: nie senden (belegbot.datev_sperre)

STATUS_TEXT = {
    FIRMA_OFFEN: "Firma nicht eindeutig – bitte im Probelauf wählen",
    VORSCHLAG: "Vorschlag – wird nicht automatisch gesendet",
    IN_PDF: "XML ist in der PDF enthalten, wird nicht gesendet",
    PDF_ZUR_XML: "PDF nicht gesendet – die E-Rechnung ist die XML",
    GESENDET: "gesendet",
    ABGEWIESEN: "von DATEV abgewiesen",
    NEU: "bereit zum Senden",
    DUBLETTE: "bereits gesendet",
    AUSGESCHLOSSEN: "auf der Ausnahmeliste",
    BEIGABE: "Beigabe, wird nicht gesendet",
    MANUELL: "bitte manuell hochladen",
    UNKLAR: "früherer Versand ohne Ergebnis – bitte prüfen",
    OHNE_ZIEL: "keine Zieladresse für den Belegtyp",
    FEHLER: "Fehler bei der Aufbereitung",
    DATEV: "DATEV-Mitteilung – wird nie gesendet",
}

# Kurzer Status für die Probelauf-Tabelle (Stufe 2j); die lange Erklärung steht im Tooltip und unter der Tabelle.
STATUS_KURZ = {
    NEU: "Neu",
    VORSCHLAG: "Vorschlag",
    AUSGESCHLOSSEN: "Ausnahme",
    GESENDET: "Gesendet",
    DATEV: "DATEV-Mitteilung",
    FEHLER: "Fehler",
    ABGEWIESEN: "Fehler",
    DUBLETTE: "Schon gesendet",
    BEIGABE: "Beigabe",
    MANUELL: "Manuell",
    UNKLAR: "Prüfen",
    OHNE_ZIEL: "Ohne Ziel",
    IN_PDF: "In der PDF",
    PDF_ZUR_XML: "Zur XML",
    FIRMA_OFFEN: "Firma offen",
}


@dataclass
class Beleg(_DictMixin):
    """Ein aufbereiteter Beleg (ein PDF) oder ein Hinweis aus einem Lauf."""
    id: str
    account_id: str
    profile_id: str
    profile_name: str
    belegtyp_id: str
    sender: str
    subject: str
    date: str
    message_id_hash: str
    content_hash: str
    kind: str                 # anhang | umgewandelt | mailtext | xml | altformat
    source_name: str = ""
    filename: str = ""
    path: str = ""
    status: str = NEU
    detail: str = ""
    key: str = ""             # Dubletten- und Ausnahme-Schlüssel (siehe ledger.ledger_key)
    send_subject: str = ""
    selected: bool = True
    firma_id: str = ""        # "" = noch keiner Firma zugeordnet
    unbestaetigt: bool = False    # Echtheitsprüfung nicht bestanden oder abgeschaltet: vor dem Senden nachfragen (2d-1)
    von_hand: bool = False    # im Probelauf angehakt und, wenn unbestätigt, die Rückfrage mit „Ja“ beantwortet
    titel: str = ""           # erkannter Dokumenttitel oder Stichwort, Vorschlag beim Anlernen (2l)
    inhalt_unklar: bool = False   # nicht eindeutig eine Rechnung: vor dem Senden nachfragen (2l)
    stichwort_fest: str = ""  # Beigabe nach fester Regel: dieses Stichwort
    stichwort_eigen: str = ""     # Beigabe oder Vorschlag nach eigener Liste: dieser Begriff

    @property
    def sendable(self) -> bool:
        """Lässt sich anhaken. Was ``nur_von_hand`` ist, sendet ``send_selected`` erst mit ``von_hand``."""
        return self.status in (NEU, UNKLAR, VORSCHLAG) and bool(self.path) and bool(self.firma_id)

    @property
    def nur_von_hand(self) -> bool:
        return self.status == VORSCHLAG or self.unbestaetigt


@dataclass
class Config:
    accounts: List[MailAccount] = field(default_factory=list)
    profiles: List[InvoiceProfile] = field(default_factory=list)
    belegtypen: List[Belegtyp] = field(default_factory=lambda: [Belegtyp(**asdict(b)) for b in DEFAULT_BELEGTYPEN])
    exclusions: List[ExclusionEntry] = field(default_factory=list)
    settings: AppSettings = field(default_factory=AppSettings)
    firmen: List[Firma] = field(default_factory=lambda: [Firma(DEFAULT_FIRMA_ID, "Firma 1")])
    zuordnungen: Dict[str, str] = field(default_factory=dict)  # gemerkte Antworten: "mail:<hash>"/"absender:<adr>" → Firma
    listen: List[ListenEintrag] = field(default_factory=list)  # eigene Stichwörter „Nie senden“/„Nur vorschlagen“

    def account(self, account_id: str) -> Optional[MailAccount]:
        return next((a for a in self.accounts if a.id == account_id), None)

    def firma(self, firma_id: str) -> Optional[Firma]:
        return next((f for f in self.firmen if f.id == firma_id), None)

    def belegtyp(self, belegtyp_id: str) -> Optional[Belegtyp]:
        return next((b for b in self.belegtypen if b.id == belegtyp_id), None)

    def excluded_keys(self) -> set:
        return {e.key for e in self.exclusions}
