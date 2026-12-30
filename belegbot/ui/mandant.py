"""Übersicht, das Startfenster (Aussehen seit 2f nach den Designvorlagen).

Der Einrichtungsbereich öffnet sich über den Knopf „Einstellungen“ (Zahnrad, oben rechts) oder Strg+Umschalt+E und,
falls festgelegt, nach dem Kennwort (seit 2e-4). Solange die Einrichtung offen ist, kommt stattdessen der Assistent.
"""

from __future__ import annotations

import html
import logging
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable, List, Optional

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from belegbot.util import anzahl
from belegbot import betrieb
from belegbot import config as cfg
from belegbot import einrichtung
from belegbot import kennwort
from belegbot import neuerungen
from belegbot import paket
from belegbot import programmdateien
from belegbot import models as m
from belegbot import secret_store
from belegbot import update
from belegbot import zustand as zs
from belegbot.ledger import Ledger, LedgerError
from belegbot.mail.autodetect import KEIN_INTERNET, NETZ_GESPERRT
from belegbot.pipeline import RunContext
from belegbot.store import load_config, save_config
from belegbot.ui import theme
from belegbot.ui.manuell import ManuellDialog, hinweis_text
from belegbot.ui.update import UpdateSteuerung, banner_bauen
from belegbot.ui.widgets import (
    LUECKE, RAND, AboutDialog, NeuerungenDialog, abschnitt, art, box_gestalten, describe, dialog_aufbau, fenstergroesse, fusszeile, intro_satz,
    knopf_arten, kopfzeile, link_html, link_label, rolle, svg_icon, version_label,
)

logger = logging.getLogger(__name__)
from belegbot.ui.worker import PipelineWorker

SETUP_SHORTCUT = "Ctrl+Shift+E"

# Ampel: nie nur Farbe, immer Symbol und Text (Farbsehschwäche). Rolle → Farbe in widgets.STIL_MANDANT.
AMPEL = {
    "grau": ("○", "Noch nicht eingerichtet – bitte über „Einstellungen“ (Zahnrad oben rechts) einrichten."),
    "neutral": ("◇", "Noch kein Abruf"),
    "gruen": ("✓", "Alles in Ordnung"),
    "rot": ("✗", "Abruf fehlgeschlagen"),
    "probelauf": ("◇", "Noch nicht aktiv – der Probelauf für diese Firma steht noch aus"),
}
AMPEL_ROLLE = {"probelauf": "neutral"}      # Farbe wie „Noch kein Abruf“
EINSTELLUNGEN = "Einstellungen"
UMSCHALTEN = "Hell/Dunkel umschalten"

# Etikett je Firmen-Kachel (Vorlage Main): Text und Farbfamilie; der Punkt davor ist nie allein der Hinweis.
ETIKETT = {"gruen": "Aktiv", "probelauf": "Probelauf offen", "rot": "Fehler", "neutral": "Noch kein Abruf",
           "grau": "Noch nicht eingerichtet"}
ETIKETT_FARBE = {"gruen": "gruen", "probelauf": "orange", "rot": "rot", "neutral": "grau", "grau": "grau"}
STATUS_SYMBOL = {"gruen": "✓", "orange": "◇", "rot": "!", "grau": "○"}
MONATE = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
          "November", "Dezember")
ABBRUCH_TITEL = "Der letzte Abruf ist abgebrochen"
ABBRUCH_GRUND = "Neue Rechnungen wurden dabei nicht oder nicht vollständig gesendet."
PROTOKOLL_FEHLT = "Das Versandprotokoll ist nicht lesbar."
HINWEIS_OBEN = "Bitte den Hinweis oben beachten."


NEUER_VERSUCH_MINUTEN = 5        # Netzfehler im laufenden Programm: einmal von selbst neu versuchen (2i)

# „Was tun?“ im roten Statusfeld (2i): ein konkreter Schritt je Fehlerart, erkannt am Klartext des Grundes.
# Reihenfolge = Vorrang; jeder Schritt erscheint höchstens einmal.
WAS_TUN = (
    (("Keine Verbindung zum Postfach-Server",), None),          # Schritt mit Uhrzeit, siehe netz_schritt
    (("Keine Internetverbindung",),
     "Internetverbindung prüfen (z. B. WLAN-Symbol unten rechts), dann „Erneut versuchen“ wählen."),
    (("Anmeldung abgelehnt", "kein Kennwort gespeichert"),
     "„Einstellungen“ öffnen, im Reiter „Postfächer“ das Postfach bearbeiten, das Passwort (bei vielen Anbietern "
     "ein App-Passwort) neu eintragen und „Verbindung testen“ wählen."),
    (("IMAP-Zugriff",),
     "Im Webmailer Ihres Anbieters den IMAP-Zugriff einschalten, dann „Erneut versuchen“ wählen."),
    (("Zertifikat", "Port oder Verschlüsselungsart", "Zeitüberschreitung", "Server wurde nicht gefunden",
      "lehnt die Verbindung ab", "Server meldet einen Fehler", "Verbindung fehlgeschlagen"),
     "„Einstellungen“ öffnen und im Reiter „Postfächer“ „Verbindung testen“ wählen; dort steht, was nicht passt."),
    (("Zieladresse",),
     "„Einstellungen“ öffnen und im Reiter „Firmen“ die fehlende Zieladresse eintragen."),
    (("keiner Firma eindeutig zugeordnet",),
     "„Einstellungen“ öffnen und einen Probelauf starten; dort lässt sich die Firma zuordnen."),
    (("DATEV hat",),
     "Den betroffenen Beleg selbst in DATEV Unternehmen online hochladen; die Original-Mail liegt weiter in Ihrem "
     "Postfach."),
    (("nicht aufbereitet",),
     "Den betroffenen Beleg selbst in DATEV Unternehmen online hochladen."),
    ((PROTOKOLL_FEHLT,),
     "BelegBot beenden und neu starten; Ihre Daten bleiben dabei erhalten."),
)
WAS_TUN_SONST = ("„Erneut versuchen“ wählen. Bleibt der Fehler, „Einstellungen“ öffnen und beim Postfach "
                 "„Verbindung testen“ wählen.")
WAS_TUN_ABBRUCH = ("„Erneut versuchen“ wählen. Bricht der Abruf wieder ab, BelegBot beenden und neu starten; "
                   "Einzelheiten stehen unter „Details anzeigen“.")


def netz_schritt(versuch_um: Optional[datetime]) -> str:
    """Netz sperrt: mit geplantem neuen Versuch dessen Uhrzeit, sonst nur der Schritt für später."""
    spaeter = "später oder in einem anderen Netz „Erneut versuchen“ wählen."
    if versuch_um is None:
        return spaeter[0].upper() + spaeter[1:]
    return (f"Nichts tun – BelegBot versucht es um {versuch_um:%H:%M} Uhr von selbst noch einmal. "
            f"Klappt es dann nicht: {spaeter}")


def was_tun_satz(gruende: List[str], abbruch: bool = False, versuch_um: Optional[datetime] = None) -> str:
    """„Was tun?“: nur die Schritte zu den Fehlerarten der Gründe (die Ursache steht im Fehlertext)."""
    schritte = [WAS_TUN_ABBRUCH] if abbruch else []
    for marker, schritt in WAS_TUN:
        if any(m in g for g in gruende for m in marker):
            schritte.append(schritt or netz_schritt(versuch_um))
    if not schritte:
        schritte.append(WAS_TUN_SONST)
    return " ".join(schritte)


def netz_grund(text: str) -> bool:
    """Grund ist ein Netzfehler (Netz sperrt, kein Internet): dann einmal von selbst neu versuchen."""
    return NETZ_GESPERRT in text or KEIN_INTERNET in text


KEIN_AUTO = "Kein automatischer Abruf eingestellt"
PAUSIERT = "automatischer Abruf pausiert, solange die Einstellungen offen sind"


def naechster_aus_aufgabe(iso: str, stunden: int, jetzt: Optional[datetime] = None) -> Optional[datetime]:
    """Nächste Zeit der Windows-Aufgabe: letzter Abruf plus N Stunden (ohne letzten Abruf unbekannt)."""
    try:
        when = datetime.fromisoformat(iso)
    except ValueError:
        return None
    if stunden <= 0:
        return None
    jetzt = jetzt or datetime.now()
    naechster = when + timedelta(hours=stunden)
    while naechster <= jetzt:
        naechster += timedelta(hours=stunden)
    return naechster


def naechster_text(naechster: datetime, today: date) -> str:
    tag = "" if naechster.date() == today else f" am {naechster:%d.%m.}"
    return f"nächster Abruf{tag} gegen {naechster:%H:%M} Uhr"


def status_zeile(iso: str, today: date, naechster: Optional[datetime] = None, kein_auto: bool = False,
                 pausiert: bool = False) -> str:
    """„Letzter Abruf heute um 17:04 Uhr · nächster Abruf gegen 20:00 Uhr“; ohne Takt und Aufgabe „Kein
    automatischer Abruf eingestellt“; bei offenem Probelauf aller Firmen ohne zweiten Teil; solange die
    Einstellungen offen sind und der Takt deshalb ruht, „automatischer Abruf pausiert, …“ (2i)."""
    if pausiert:
        naechster, kein_auto = None, False
    try:
        when = datetime.fromisoformat(iso)
    except ValueError:
        when = None
    if when is None:
        text, trenner = "Es wurde noch nicht abgerufen.", " "
        weiter = (naechster_text(naechster, today)[0].upper() + naechster_text(naechster, today)[1:] + "."
                  if naechster else (KEIN_AUTO + "." if kein_auto else ""))
        weiter = PAUSIERT[0].upper() + PAUSIERT[1:] + "." if pausiert else weiter
    else:
        tag = "heute" if when.date() == today else f"am {when:%d.%m.%Y}"
        text, trenner = f"Letzter Abruf {tag} um {when:%H:%M} Uhr", " · "
        weiter = naechster_text(naechster, today) if naechster else (KEIN_AUTO if kein_auto else "")
        weiter = PAUSIERT if pausiert else weiter
    return text + (trenner + weiter if weiter else "")


def ampel_text(zustand: str) -> str:
    symbol, text = AMPEL[zustand]
    return f"{symbol}  {text}"


def month_sentence(count: int) -> str:
    if count == 1:
        return "Diesen Monat wurde 1 Beleg an DATEV übermittelt."
    return f"Diesen Monat wurden {count} Belege an DATEV übermittelt."


def last_run_sentence(iso: str) -> str:
    try:
        when = datetime.fromisoformat(iso)
    except ValueError:
        return "Es wurde noch nicht abgerufen."
    return f"Letzter Abruf: {when:%d.%m.%Y} um {when:%H:%M} Uhr"


class KennwortDialog(QDialog):
    """Kennwort für den Einrichtungsbereich: festlegen (zweimal) oder prüfen. Nur der Hash wird gespeichert."""

    def __init__(self, parent=None, set_new: bool = False, stored_hash: str = ""):
        super().__init__(parent)
        self.set_new = set_new
        self.stored_hash = stored_hash
        self.new_hash = ""
        self.setWindowTitle("Einrichtung – Kennwort festlegen" if set_new else "Einrichtung – Kennwort")
        self.setMinimumWidth(460)
        layout, fuss = dialog_aufbau(self)
        intro =QLabel("Bitte legen Sie das Kennwort für den Einrichtungsbereich fest (mindestens "
                       f"{kennwort.MIN_LENGTH} Zeichen). Es wird nur verschlüsselt gespeichert."
                       if set_new else "Bitte geben Sie das Kennwort für den Einrichtungsbereich ein.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.inp_password = self._field(layout, "&Kennwort:", "Kennwort", "password_input")
        self.inp_repeat = self._field(layout, "Kennwort &wiederholen:", "Kennwort wiederholen",
                                      "password_repeat_input") if set_new else None
        self.lbl_error = describe(QLabel(""), "Meldung", object_name="password_error_label")
        self.lbl_error.setWordWrap(True)
        layout.addWidget(self.lbl_error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.btn_ok = describe(buttons.button(QDialogButtonBox.StandardButton.Ok), "Bestätigen",
                               object_name="password_ok_button")
        describe(buttons.button(QDialogButtonBox.StandardButton.Cancel), "Abbrechen",
                 object_name="password_cancel_button").setText("Abbrechen")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        fuss.addWidget(buttons)
        knopf_arten(self, self.btn_ok)

    @staticmethod
    def _field(layout, label_text: str, name: str, object_name: str) -> QLineEdit:
        label = QLabel(label_text)
        edit = describe(QLineEdit(), name, object_name=object_name)
        edit.setEchoMode(QLineEdit.EchoMode.Password)
        label.setBuddy(edit)
        layout.addWidget(label)
        layout.addWidget(edit)
        return edit

    def accept(self) -> None:
        password = self.inp_password.text()
        if self.set_new:
            problem = kennwort.check_new_password(password, self.inp_repeat.text())
            if problem:
                self.lbl_error.setText(problem)
                return
            self.new_hash = kennwort.hash_password(password)
            super().accept()
            return
        if kennwort.verify_password(password, self.stored_hash):
            super().accept()
            return
        self.lbl_error.setText("Das Kennwort stimmt nicht.")
        self.inp_password.clear()
        self.btn_ok.setEnabled(False)            # kurze Pause gegen schnelles Durchprobieren
        QTimer.singleShot(1500, lambda: self.btn_ok.setEnabled(True))


class MandantWindow(QMainWindow):
    neu_geladen = Signal()              # nach jedem Neuaufbau (Tray: Symbol, Tooltip, Takt)
    abruf_beendet = Signal(list, int)   # neue Fehler, Anzahl gesendeter Belege

    def __init__(self, config_path: Optional[Path] = None, ledger_path: Optional[Path] = None,
                 zustand_path: Optional[Path] = None, secrets: Optional[secret_store.SecretStore] = None,
                 context_factory: Optional[Callable] = None, setup_factory: Optional[Callable] = None,
                 today: Optional[date] = None, assistent_factory: Optional[Callable] = None,
                 task_runner: Optional[betrieb.Runner] = None):
        super().__init__()
        self.task_runner = task_runner
        self.assistent_factory = assistent_factory or self._default_assistent
        self.config_path = config_path or cfg.config_file()
        self.ledger_path = ledger_path or cfg.ledger_file()
        self.zustand_path = zustand_path or cfg.zustand_file()
        self.secrets = secrets or secret_store.SecretStore()
        self.context_factory = context_factory or self._default_context
        self.setup_factory = setup_factory or self._default_setup
        self.today = today
        self.worker: Optional[PipelineWorker] = None
        self.setup_window = None
        self.details = ""                         # technische Einzelheiten des letzten Abbruchs (nur aufklappbar)
        self.firma_assistent_factory = self._default_firma_assistent
        self.tray = None                          # TrayController, wenn BelegBot im Infobereich weiterläuft
        self._aus_tray = False                    # laufender Abruf kam vom Takt des Infobereichs
        self._beendet = False
        self.neuer_versuch = QTimer(self)         # Netzfehler: ein neuer Versuch nach 5 Minuten, nie mehr (2i)
        self.neuer_versuch.setObjectName("mandant_neuer_versuch")
        self.neuer_versuch.setSingleShot(True)
        self.neuer_versuch.timeout.connect(self._neuer_versuch)
        self.neuer_versuch_um: Optional[datetime] = None
        self._ist_neuer_versuch = False           # laufender Abruf ist selbst der neue Versuch
        self.setWindowTitle(cfg.APP_NAME)
        self.setMinimumSize(560, 480)
        fenstergroesse(self, 900, 760)
        self.conf = load_config(self.config_path)
        theme.signale().geaendert.connect(self._schema_gewechselt)
        QShortcut(QKeySequence(SETUP_SHORTCUT), self, activated=self.open_setup)
        QShortcut(QKeySequence("F1"), self, activated=self.show_about)
        self.reload()

    def _schema_gewechselt(self, _name: str) -> None:
        """Farbschema gewechselt (Einstellung oder Windows): Symbole und Farben neu zeichnen."""
        if self.isVisible() and (self.worker is None or not self.worker.isRunning()):
            self.reload()

    # ---------- Aufbau ----------
    def reload(self) -> None:
        self.conf = load_config(self.config_path)
        self.state = zs.load(self.zustand_path)
        self.fertig = einrichtung.abgeschlossen(self.conf, self.secrets)
        self.hintergrund = self.fertig and betrieb.is_enabled(self.task_runner or betrieb._run)
        farben = theme.farben()
        central = QWidget()
        central.setObjectName("mandant_central")
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._kopf())

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        body.setObjectName("mandant_body")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(RAND, 24, RAND, 24)
        layout.setSpacing(20)

        self._inhalt = layout
        self.counts = {f.id: self._month_count(f) for f in self.conf.firmen}
        self.update_banner: Optional[QFrame] = None
        self.neu_hinweis: Optional[QFrame] = None
        self._update_banner_setzen()
        self.firma_frames: List[QFrame] = []
        layout.addWidget(self._status_feld(farben))
        self.manuell_hinweis = self._manuell_hinweis()
        if self.manuell_hinweis is not None:
            layout.addWidget(self.manuell_hinweis)
        if self.fertig:
            titelzeile = QHBoxLayout()
            titelzeile.addWidget(abschnitt("IHRE FIRMEN", "Ihre Firmen", "mandant_firmen_titel"))
            titelzeile.addStretch()
            monat = self.today or date.today()
            titelzeile.addWidget(describe(QLabel(f"{MONATE[monat.month - 1]} {monat.year}"), "Monat",
                                          object_name="mandant_monat"))
            layout.addLayout(titelzeile)
            grid = QGridLayout()
            grid.setHorizontalSpacing(LUECKE)
            grid.setVerticalSpacing(LUECKE)
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)
            firmen = self.conf.firmen
            for i, firma in enumerate(firmen):
                span = 2 if len(firmen) == 1 else 1          # eine Firma: Kachel über die volle Breite
                grid.addWidget(self._firma_frame(firma, farben), i // 2, i % 2, 1, span)
            self.btn_add_firma = describe(QPushButton("+  Weitere Firma hinzufügen"), "Weitere Firma hinzufügen",
                                          "Führt Schritt für Schritt durch Name, Postfach, Zieladressen, Vorlagen "
                                          "und Probelauf der neuen Firma.", object_name="mandant_add_firma_button")
            rolle(self.btn_add_firma, "neu_kachel").setAutoDefault(False)
            self.btn_add_firma.clicked.connect(self.add_firma)
            grid.addWidget(self.btn_add_firma, (len(firmen) + 1) // 2, 0, 1, 2)
            layout.addLayout(grid)

        layout.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        outer.addWidget(self._fuss())
        self.setCentralWidget(central)
        self._check_ready()
        self.btn_run.setFocus()
        self.neu_geladen.emit()

    def _update_banner_setzen(self) -> None:
        """Ganz oben höchstens ein Kasten: eine wartende neue Version (2o), sonst der Hinweis nach einem Update (2w).
        Ein Fehler geht dem Hinweis vor; er kommt wieder, sobald Angebot und Fehler erledigt sind."""
        angebot = update.sichtbares_angebot()
        self.update_version = angebot.version if angebot else ""
        if angebot is not None:
            self.update_banner = banner_bauen(self, angebot)
            self._inhalt.insertWidget(0, self.update_banner)
        elif self._gesamt() not in ("grau", "rot") and neuerungen.aktualisiert(self.conf.settings.gesehene_version):
            self.neu_hinweis = self._neu_hinweis()
            self._inhalt.insertWidget(0, self.neu_hinweis)

    def update_banner_erneuern(self) -> None:
        """Nur der Kasten oben, kein Neuaufbau: ein laufender Abruf und seine Meldung bleiben stehen."""
        for kasten in (self.update_banner, self.neu_hinweis):
            if kasten is not None:
                kasten.hide()
                self._inhalt.removeWidget(kasten)
                kasten.deleteLater()
        self.update_banner = self.neu_hinweis = None
        self._update_banner_setzen()
        if self.tray is not None:
            self.tray.aktualisieren()

    def _neu_hinweis(self) -> QFrame:
        text = f"BelegBot wurde auf Version {cfg.VERSION} aktualisiert."
        frame = describe(QFrame(), text, object_name="mandant_neu")
        row = QHBoxLayout(frame)
        row.setContentsMargins(20, 12, 20, 12)
        row.setSpacing(12)
        label = describe(QLabel(text), "Hinweis", text, object_name="mandant_neu_text")
        label.setWordWrap(True)
        row.addWidget(label, 1)
        self.btn_neu_zeigen = describe(QPushButton(neuerungen.TITEL), neuerungen.TITEL,
                                       "Zeigt die Neuerungen und blendet den Hinweis aus.", object_name="mandant_neu_zeigen")
        self.btn_neu_schliessen = describe(QPushButton("Schließen"), "Schließen", "Blendet den Hinweis aus.",
                                           object_name="mandant_neu_schliessen")
        for knopf in (self.btn_neu_zeigen, self.btn_neu_schliessen):
            art(knopf, "ruhig").setAutoDefault(False)
            row.addWidget(knopf, 0, Qt.AlignmentFlag.AlignVCenter)
        self.btn_neu_zeigen.clicked.connect(lambda: self._neu_erledigt(zeigen=True))
        self.btn_neu_schliessen.clicked.connect(lambda: self._neu_erledigt())
        return frame

    def _neu_erledigt(self, zeigen: bool = False) -> None:
        """Hinweis nach einem Update für diese Version dauerhaft ausblenden."""
        conf = load_config(self.config_path)
        if conf.settings.first_run_done:            # sonst gerade nicht lesbar: nie mit Vorgaben überschreiben
            conf.settings.gesehene_version = cfg.VERSION
            save_config(conf, self.config_path)
        for offen in (self.conf, getattr(self.setup_window, "conf", None)):     # Einstellungen speichern ihren eigenen Stand
            if offen is not None:
                offen.settings.gesehene_version = cfg.VERSION
        self.update_banner_erneuern()
        self.btn_run.setFocus()
        if zeigen:
            NeuerungenDialog(self).exec()

    def _manuell_hinweis(self) -> Optional[QFrame]:
        """Oranges Feld nur, wenn mindestens eine Rechnung selbst hochzuladen ist; „Anzeigen“ zeigt die Liste lesend."""
        eintraege = self.state.manuell_eintraege()
        if not eintraege:
            return None
        frame = QFrame()
        frame.setObjectName("mandant_manuell_hinweis")
        row = QHBoxLayout(frame)
        row.setContentsMargins(20, 12, 20, 12)
        row.setSpacing(12)
        text = hinweis_text(len(eintraege))
        self.lbl_manuell = describe(QLabel(text), "Hinweis", text, object_name="mandant_manuell_text")
        self.lbl_manuell.setWordWrap(True)
        row.addWidget(self.lbl_manuell, 1)
        self.btn_manuell = describe(QPushButton("Anzeigen"), "Anzeigen",
                                    "Zeigt die Rechnungen, die Sie selbst in DATEV hochladen.",
                                    object_name="mandant_manuell_button")
        self.btn_manuell.setAutoDefault(False)
        self.btn_manuell.clicked.connect(self.zeige_manuell)
        row.addWidget(self.btn_manuell, 0, Qt.AlignmentFlag.AlignVCenter)
        return frame

    def zeige_manuell(self) -> None:
        ManuellDialog(self.state.manuell_eintraege(), self.conf, self).exec()

    def gesamtzustand(self):
        """(Farbe, Titel) wie im Statusfeld: für Tray-Symbol und Tooltip."""
        zustand = self._gesamt()
        return zustand, self._status_titel(zustand)

    def umschalten_farbschema(self) -> None:
        """Knopf mit Sonne/Mond: zwischen Hell und Dunkel wechseln und speichern (von „Wie Windows“ aus das Gegenteil
        des gerade angezeigten Schemas). Kein Kennwort nötig."""
        neu = theme.HELL if theme.aktiv() == theme.DUNKEL else theme.DUNKEL
        conf = load_config(self.config_path)
        conf.settings.farbschema = neu
        save_config(conf, self.config_path)
        self.conf.settings.farbschema = neu
        from belegbot.ui.widgets import apply_style
        apply_style(QApplication.instance(), neu)

    def _kopf(self) -> QWidget:
        kopf, row = kopfzeile(cfg.APP_NAME, intro_satz(), "mandant", "Was BelegBot tut")
        dunkel = theme.aktiv() == theme.DUNKEL
        self.btn_farbschema = describe(QPushButton(), UMSCHALTEN, "Wechselt zwischen hellem und dunklem Aussehen.",
                                       UMSCHALTEN, "mandant_farbschema_button")
        rolle(self.btn_farbschema, "kopf_symbol").setIcon(svg_icon("sonne.svg" if dunkel else "mond.svg"))
        self.btn_farbschema.setIconSize(QSize(18, 18))
        self.btn_farbschema.setAutoDefault(False)
        self.btn_farbschema.clicked.connect(self.umschalten_farbschema)
        row.addWidget(self.btn_farbschema, 0, Qt.AlignmentFlag.AlignVCenter)
        self.btn_settings = describe(QPushButton(EINSTELLUNGEN), EINSTELLUNGEN,
                                     "Öffnet die Einstellungen (auch Strg+Umschalt+E), mit Kennwort, falls festgelegt.",
                                     EINSTELLUNGEN, "mandant_settings_button")
        rolle(self.btn_settings, "kopf_knopf").setIcon(svg_icon("zahnrad.svg"))
        self.btn_settings.setIconSize(QSize(18, 18))
        self.btn_settings.setAutoDefault(False)
        self.btn_settings.clicked.connect(self.open_setup)
        row.addWidget(self.btn_settings, 0, Qt.AlignmentFlag.AlignVCenter)
        return kopf

    def _fuss(self) -> QWidget:
        fuss, row = fusszeile("mandant_fuss")
        self.lbl_about = link_label(link_html("about", "Über BelegBot") + " (F1)", "Über BelegBot",
                                    "Version, Lizenz und Haftungshinweis.", "mandant_about_link", self.show_about)
        row.addWidget(self.lbl_about)
        row.addStretch()
        row.addWidget(version_label("mandant_version"))
        return fuss

    def _gesamt(self) -> str:
        """Gesamtzustand für das Statusfeld: grau, rot, orange oder grün."""
        if not self.fertig:
            return "grau"
        if self._gruende():
            return "rot"
        if any(f.probelauf_offen for f in self.conf.firmen) or not self.state.letzter_abruf:
            return "orange"
        return "gruen"

    def _gruende(self) -> List[str]:
        """Alle Gründe für Rot, jeder genau einmal (der Abbruch als Titel, nicht als Grund)."""
        gruende = [g for g in self.state.allgemeine_fehler() if g != zs.ABRUF_ABGEBROCHEN]
        if zs.ABRUF_ABGEBROCHEN in self.state.allgemeine_fehler():
            gruende.insert(0, ABBRUCH_GRUND)
        mehrere = len(self.conf.firmen) > 1
        for firma in self.conf.firmen:
            eigene = self.state.fehler(firma.id) + ([PROTOKOLL_FEHLT] if self.counts.get(firma.id, 0) is None
                                                    else [])
            gruende += [f"{firma.name}: {g}" if mehrere else g for g in eigene]
        return gruende

    def _status_feld(self, farben) -> QFrame:
        zustand = self._gesamt()
        frame = QFrame()
        frame.setObjectName("mandant_status")
        frame.setProperty("zustand", zustand)
        box = QVBoxLayout(frame)
        box.setContentsMargins(20, 18, 20, 18)
        box.setSpacing(14)
        oben = QHBoxLayout()
        oben.setSpacing(16)
        symbol = QLabel(STATUS_SYMBOL[zustand])
        symbol.setObjectName("mandant_status_symbol")
        symbol.setProperty("zustand", zustand)
        symbol.setFixedSize(44, 44)
        symbol.setAlignment(Qt.AlignmentFlag.AlignCenter)
        oben.addWidget(symbol, 0, Qt.AlignmentFlag.AlignTop)
        texte = QVBoxLayout()
        texte.setSpacing(4)
        gruende = self._gruende() if zustand == "rot" else []
        titel = describe(QLabel(self._status_titel(zustand)), "Gesamtzustand", object_name="mandant_status_titel")
        titel.setProperty("zustand", zustand)
        titel.setWordWrap(True)
        if zustand == "grau":
            titel.setObjectName("mandant_ampel_setup")
            titel.setProperty("rolle", "ampel_grau")
            frame.setProperty("rolle", "status")
        texte.addWidget(titel)
        self.error_box = describe(QLabel("\n".join(gruende)), "Grund", "\n".join(gruende),
                                  object_name="mandant_error_box")
        self.error_box.setProperty("rolle", "status_zeile")
        self.error_box.setProperty("zustand", zustand)
        self.error_box.setWordWrap(True)
        self.error_box.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_last = describe(QLabel(self._status_zeile(zustand)), "Letzter Abruf", object_name="mandant_last_run")
        self.lbl_last.setProperty("rolle", "status_zeile")
        self.lbl_last.setProperty("zustand", zustand)
        self.lbl_last.setWordWrap(True)
        texte.addWidget(self.error_box)
        texte.addWidget(self.lbl_last)
        if zustand == "rot":                     # Grund zuerst, genau einmal; der letzte Abruf tritt zurück
            self.error_box.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self.lbl_last.hide()
        else:
            self.error_box.hide()
        self.lbl_status = describe(QLabel(""), "Stand", object_name="mandant_status_text")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setTextFormat(Qt.TextFormat.PlainText)
        texte.addWidget(self.lbl_status)
        oben.addLayout(texte, 1)
        knopf = "Erneut versuchen" if zustand == "rot" else "Jetzt senden"
        self.btn_run = describe(QPushButton(knopf), knopf,
                                f"Holt neue Rechnungs-Mails und sendet sie an {cfg.ZIEL}.",
                                object_name="mandant_run_button")
        self.btn_run.setDefault(True)
        self.btn_run.setAutoDefault(True)
        self.btn_run.clicked.connect(self.start_run)
        oben.addWidget(self.btn_run, 0, Qt.AlignmentFlag.AlignTop if zustand == "rot" else Qt.AlignmentFlag.AlignVCenter)
        box.addLayout(oben)

        self.btn_details = describe(QPushButton("Details anzeigen"), "Details anzeigen",
                                    "Technische Einzelheiten zum letzten Abbruch (stehen auch im Protokoll).",
                                    object_name="mandant_details_button")
        self.btn_details.setCheckable(True)
        self.btn_details.setAutoDefault(False)
        self.lbl_details = describe(QLabel(self.details), "Technische Einzelheiten", self.details,
                                    object_name="mandant_details_label")
        self.lbl_details.setWordWrap(True)
        self.lbl_details.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_details.hide()
        self.btn_details.toggled.connect(self._toggle_details)
        was = QFrame()
        was.setObjectName("mandant_was_tun")
        was_box = QVBoxLayout(was)
        was_box.setContentsMargins(0, 12, 0, 0)
        was_box.setSpacing(10)
        row = QHBoxLayout()
        versuch_um = self.neuer_versuch_um if self.neuer_versuch.isActive() else None
        text = was_tun_satz(gruende, zs.ABRUF_ABGEBROCHEN in self.state.allgemeine_fehler(), versuch_um)
        self.lbl_was_tun = describe(QLabel(f"<b>Was tun?</b> {html.escape(text)}"), "Was tun?", text,
                                    object_name="mandant_was_tun_label")
        self.lbl_was_tun.setProperty("rolle", "status_zeile")
        self.lbl_was_tun.setProperty("zustand", zustand)
        self.lbl_was_tun.setWordWrap(True)
        row.addWidget(self.lbl_was_tun, 1)
        row.addWidget(self.btn_details, 0, Qt.AlignmentFlag.AlignVCenter)
        was_box.addLayout(row)
        was_box.addWidget(self.lbl_details)
        box.addWidget(was)
        was.setVisible(zustand == "rot")
        self.btn_details.setVisible(zustand == "rot" and bool(self.details))
        lines = [self._status_titel(zustand)] + (gruende if zustand == "rot" else [self.lbl_last.text()])
        describe(frame, ". ".join(lines))
        if not self.fertig:
            frame.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self.firma_frames.append(frame)
        return frame

    def _status_titel(self, zustand: str) -> str:
        if zustand == "grau":
            return AMPEL["grau"][1]
        if zustand == "rot":
            return ABBRUCH_TITEL if zs.ABRUF_ABGEBROCHEN in self.state.allgemeine_fehler() else AMPEL["rot"][1]
        if zustand == "orange":
            offen = sum(1 for f in self.conf.firmen if f.probelauf_offen)
            if offen:
                return "Eine Firma wartet auf den Probelauf" if offen == 1 else f"{offen} Firmen warten auf den Probelauf"
            return AMPEL["neutral"][1]
        return AMPEL["gruen"][1]

    def _status_zeile(self, zustand: str) -> str:
        naechster, kein_auto = self.naechster_abruf()
        return status_zeile(self.state.letzter_abruf, self.today or date.today(), naechster, kein_auto,
                            self.abruf_pausiert())

    def abruf_pausiert(self) -> bool:
        """Takt im Infobereich ruht, weil die Einstellungen offen sind (sichtbar in Statuszeile und Tooltip)."""
        return self.setup_window is not None and self.tray is not None and self.tray.aktiv()

    def naechster_abruf(self, jetzt: Optional[datetime] = None):
        """(nächster automatischer Abruf oder None, „kein automatischer Abruf“). Vorrang: Takt im Infobereich,
        dann Windows-Aufgabe. Bei offenem Probelauf aller Firmen ruft keiner ab: (None, False)."""
        if not self.fertig or all(f.probelauf_offen for f in self.conf.firmen):
            return None, False
        jetzt = jetzt or datetime.now()
        tray = self.tray
        if tray is not None and tray.aktiv():
            minuten = self.conf.settings.tray_minuten if self.conf.settings.tray_minuten in (15, 30, 60) else 30
            rest = tray.timer.remainingTime() if tray.timer.isActive() else -1
            return jetzt + timedelta(milliseconds=rest if rest >= 0 else minuten * 60_000), False
        if self.hintergrund:
            return naechster_aus_aufgabe(self.state.letzter_abruf, self.conf.settings.hintergrund_stunden, jetzt), False
        return None, True

    def status_zeile_erneuern(self) -> None:
        """Nach dem Start oder Ablauf des Takts: „nächster Abruf“ ohne Neuaufbau nachziehen."""
        lbl = getattr(self, "lbl_last", None)
        if lbl is not None:
            try:
                lbl.setText(self._status_zeile(""))
            except RuntimeError:                  # Label schon ersetzt (Neuaufbau)
                pass

    def _month_count(self, firma: m.Firma) -> Optional[int]:
        try:
            ledger = Ledger(self.ledger_path)
        except LedgerError:
            return None
        month = (self.today or date.today()).strftime("%Y-%m")
        return ledger.count_sent(month, firma.id, default_firma=self.conf.firmen[0].id)

    def _firma_zustand(self, firma: m.Firma, reasons: List[str]) -> str:
        if reasons or self.state.allgemeine_fehler():
            return "rot"
        if firma.probelauf_offen:
            return "probelauf"                    # neue Firma: sendet erst nach bestätigtem Probelauf
        if not self.state.letzter_abruf:
            return "neutral"                      # eingerichtet, aber noch nie abgerufen: nicht grün
        return "gruen"

    def _firma_frame(self, firma: m.Firma, farben) -> QFrame:
        frame = QFrame()
        frame.setProperty("rolle", "firma")
        frame.setObjectName(f"mandant_firma_{firma.id}")
        box = QVBoxLayout(frame)
        box.setContentsMargins(20, 18, 20, 18)
        box.setSpacing(12)
        reasons = self.state.fehler(firma.id)
        count = self.counts.get(firma.id)
        if count is None:
            reasons = reasons + [PROTOKOLL_FEHLT]
        zustand = self._firma_zustand(firma, reasons)
        farbe = ETIKETT_FARBE[zustand]
        oben = QHBoxLayout()
        name = QLabel(firma.name)
        name.setProperty("rolle", "firma_name")
        name.setWordWrap(True)
        oben.addWidget(name, 1)
        etikett = QLabel(f'<span style="color:{farben[farbe + "_punkt"]}">●</span>&nbsp;{ETIKETT[zustand]}')
        etikett.setProperty("etikett", farbe)
        etikett.setProperty("rolle", f"ampel_{AMPEL_ROLLE.get(zustand, zustand)}")
        etikett.setObjectName(f"mandant_ampel_{firma.id}")
        etikett.setAccessibleName(ETIKETT[zustand])
        oben.addWidget(etikett, 0, Qt.AlignmentFlag.AlignTop)
        box.addLayout(oben)
        zeile = QHBoxLayout()
        zeile.setSpacing(8)
        zahl = QLabel("–" if count is None else str(count))
        zahl.setProperty("rolle", "zahl")
        zahl.setProperty("leer", "true" if zustand == "probelauf" or not count else "false")
        zahl.setObjectName(f"mandant_count_{firma.id}")
        zeile.addWidget(zahl, 0, Qt.AlignmentFlag.AlignBottom)
        if count is None:
            text = "Versandprotokoll nicht lesbar"
        elif zustand == "probelauf":
            text = "Belege – sendet nach dem Probelauf"
        else:
            text = "Beleg diesen Monat an DATEV übermittelt" if count == 1 else "Belege diesen Monat an DATEV übermittelt"
        zahl_text = QLabel(text)
        zahl_text.setProperty("rolle", "zahl_text")
        zahl_text.setWordWrap(True)
        zeile.addWidget(zahl_text, 1, Qt.AlignmentFlag.AlignBottom)
        box.addLayout(zeile)
        self._firmenangaben(box, firma)
        if zustand == "probelauf":
            link = describe(QLabel(link_html(f"probelauf:{firma.id}", "Probelauf jetzt starten")),
                            "Probelauf jetzt starten", f"Öffnet den Probelauf für {firma.name}.",
                            object_name=f"mandant_probelauf_{firma.id}")
            link.setProperty("rolle", "kachel_link")
            link.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse
                                         | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
            link.linkActivated.connect(lambda _l, fid=firma.id: self.start_probelauf_firma(fid))
            box.addWidget(link)
        else:
            detail = QLabel(HINWEIS_OBEN if zustand == "rot" else self._detail_zeile(firma, count))
            detail.setProperty("rolle", "detail")
            detail.setWordWrap(True)
            box.addWidget(detail)
        lines = [AMPEL[zustand][1]] + reasons + ([month_sentence(count)] if count is not None else [])
        describe(frame, f"{firma.name}: " + ". ".join(lines))
        frame.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.firma_frames.append(frame)
        return frame

    def _firmenangaben(self, box: QVBoxLayout, firma: m.Firma) -> None:
        """Kurzzeile (Stichtag, Ziele) mit „Bearbeiten“ ohne Kennwort; darunter ein
        Hinweis, wenn eine Zieladresse keine DATEV-Upload-Mail-Adresse ist."""
        zeile = QHBoxLayout()
        zeile.setSpacing(12)
        text = kurzzeile(self.conf, firma, self.secrets)
        kurz = describe(QLabel(text), f"Firmenangaben {firma.name}", text, object_name=f"mandant_kurzzeile_{firma.id}")
        kurz.setProperty("rolle", "detail")
        kurz.setWordWrap(True)
        zeile.addWidget(kurz, 1)
        link = describe(QLabel(link_html(f"bearbeiten:{firma.id}", "Bearbeiten")), "Bearbeiten",
                        f"Stichtag, Zieladressen und Vorlagen von {firma.name} bearbeiten.",
                        object_name=f"mandant_bearbeiten_{firma.id}")
        link.setProperty("rolle", "kachel_link")
        link.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse
                                     | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        link.linkActivated.connect(lambda _l, fid=firma.id: self.firma_bearbeiten(fid))
        zeile.addWidget(link, 0, Qt.AlignmentFlag.AlignTop)
        box.addLayout(zeile)
        if fremde_zieladresse(self.conf, firma, self.secrets):
            hinweis = describe(QLabel(ZIEL_HINWEIS), "Hinweis zur Zieladresse", ZIEL_HINWEIS,
                               object_name=f"mandant_ziel_hinweis_{firma.id}")
            hinweis.setProperty("rolle", "hinweis")
            hinweis.setWordWrap(True)
            box.addWidget(hinweis)

    def firma_bearbeiten(self, firma_id: str) -> None:
        """„Bearbeiten“ auf der Firmenkachel: Firmendialog direkt, ohne Kennwort (Firmenangaben gehören dem
        Unternehmer). Postfächer, Firma löschen und Programmeinstellungen bleiben in den Einstellungen."""
        if self.setup_window is not None:          # Einstellungen offen: dort weiter, keine zwei Bearbeitungen
            self.setup_window.raise_()
            self.setup_window.activateWindow()
            return
        from belegbot.ui.dialogs import firma_dialog_fuer, firma_dialog_uebernehmen
        conf = load_config(self.config_path)
        firma = conf.firma(firma_id)
        if firma is None:
            return
        dialog = firma_dialog_fuer(conf, self.secrets, firma, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        fehler = firma_dialog_uebernehmen(conf, dialog)
        save_config(conf, self.config_path)
        self.reload()
        self.lbl_status.setText(fehler[0] if fehler else f"Angaben für {firma.name} gespeichert.")

    def _detail_zeile(self, firma: m.Firma, count: Optional[int]) -> str:
        """Postfächer der Firma (Stichtag und Ziele stehen seit 2j in der Kurzzeile darüber)."""
        return self._postfaecher(firma)

    def _postfaecher(self, firma: m.Firma) -> str:
        adressen = [a.email for a in self.conf.accounts if a.email and (a.firma_id == firma.id or (
            not a.firma_id and len(self.conf.firmen) == 1))]
        adressen += [alias for a in self.conf.accounts for alias, fid in a.empfaenger_firmen.items() if fid == firma.id]
        return " · ".join(dict.fromkeys(adressen))

    def _check_ready(self) -> None:
        if not self.fertig:
            self.btn_run.setEnabled(False)
            self.lbl_status.setText("„Jetzt senden“ geht erst, wenn die Einrichtung abgeschlossen ist.")

    # ---------- Lauf ----------
    def _default_context(self, log, should_stop) -> RunContext:
        from belegbot.render.edge import EdgeRenderer
        return RunContext(conf=self.conf, secrets=self.secrets, renderer=EdgeRenderer(),
                          ledger=Ledger(self.ledger_path), outbox=cfg.outbox_dir(), log=log, should_stop=should_stop,
                          ohne_offene_probelaeufe=self._aus_tray)

    def start_run(self, aus_tray: bool = False) -> bool:
        """„Jetzt senden“ (Knopf oder Tray-Menü) bzw. Takt des Infobereichs (aus_tray: Firmen mit offenem Probelauf
        werden nicht abgerufen, eine besetzte Sperre wird still übersprungen). True, wenn ein Abruf gestartet wurde."""
        if (self.worker is not None and self.worker.isRunning()) or not self.btn_run.isEnabled():
            return False
        if aus_tray:
            self.conf = load_config(self.config_path)       # Einstellungen können sich geändert haben
        if not self._ist_neuer_versuch:                     # eigener Abruf ersetzt den geplanten neuen Versuch
            self.neuer_versuch.stop()
            self.neuer_versuch_um = None
        self._aus_tray = aus_tray
        self.btn_run.setEnabled(False)
        self.lbl_status.setText("Mails werden abgerufen und gesendet … Das kann einige Minuten dauern.")
        self.worker = PipelineWorker(self.context_factory, "run", wer="Takt im Infobereich" if aus_tray
                                     else "Jetzt senden")
        self.worker.done.connect(self.on_done)
        self.worker.failed.connect(self.on_failed)
        self.worker.start()
        return True

    def on_done(self, belege: List[m.Beleg]) -> None:
        ctx = self.worker.context
        state = zs.load(self.zustand_path)
        neu = zs.update_from_run(state, self.conf, belege, ctx.errors if ctx else [],
                                 ctx.ruecklaeufer if ctx else [])
        zs.save(state, self.zustand_path)
        sent = sum(1 for b in belege if b.status == m.GESENDET)
        self.details = ""
        war_versuch, self._ist_neuer_versuch = self._ist_neuer_versuch, False
        netz = any(netz_grund(text) for _fid, text in (ctx.errors if ctx else []))
        if netz and not war_versuch:            # genau ein neuer Versuch; scheitert er, gilt wieder der Takt
            self.neuer_versuch.start(NEUER_VERSUCH_MINUTEN * 60_000)
            self.neuer_versuch_um = datetime.now() + timedelta(minutes=NEUER_VERSUCH_MINUTEN)
            logger.info("Netzfehler beim Abruf: neuer Versuch um %s", f"{self.neuer_versuch_um:%H:%M}")
        self.reload()
        self.abruf_beendet.emit(list(neu), sent)
        gesendet = f"{anzahl(sent, 'Beleg wurde', 'Belege wurden')} an DATEV gesendet."
        if self._gesamt() == "rot":             # nie „Fertig. Es gab nichts Neues.“ nach einem Fehler
            self.lbl_status.setText(gesendet if sent else "")
        else:
            self.lbl_status.setText(f"Fertig. {gesendet}" if sent else "Fertig. Es gab nichts Neues.")

    def _neuer_versuch(self) -> None:
        """Zeitgeber nach einem Netzfehler: einmal abrufen wie der Takt (offene Probeläufe bleiben ausgenommen)."""
        self.neuer_versuch_um = None
        self._ist_neuer_versuch = True
        offen = self.setup_window is not None or QApplication.activeModalWidget() is not None
        if offen or not self.start_run(aus_tray=True):
            self._ist_neuer_versuch = False
            logger.info("Neuer Versuch nach Netzfehler übersprungen (Abruf läuft oder Einrichtung offen)")

    def on_failed(self, message: str) -> None:
        """Abbruch: nie grün. Rote Ampel mit Klartext und Kontakt; Einzelheiten nur unter „Details“ und im Protokoll."""
        if self.worker is not None and self.worker.besetzt:     # anderer Lauf aktiv: kein Fehler, still überspringen
            self.btn_run.setEnabled(self.fertig)
            self.lbl_status.setText("" if self._aus_tray else message)
            return
        state = zs.load(self.zustand_path)
        neu = zs.update_abbruch(state)
        zs.save(state, self.zustand_path)
        self.details = message
        self.reload()                           # Grund steht im roten Feld, genau einmal
        self.abruf_beendet.emit(list(neu), 0)

    def _toggle_details(self, on: bool) -> None:
        self.lbl_details.setVisible(on)
        self.btn_details.setText("Details ausblenden" if on else "Details anzeigen")

    # ---------- Einrichtung ----------
    def start(self) -> None:
        """Programmstart: bei offener Einrichtung zuerst der Assistent, danach die Übersicht."""
        # ein neuer Haftungstext allein öffnet hier kein Fenster; er wird beim Öffnen der Einrichtung bestätigt
        if einrichtung.erster_offener(load_config(self.config_path), self.secrets, fassung=False) is not None:
            self.open_setup()
        self.show()

    def _kennwort_ok(self, conf: m.Config) -> bool:
        stored = conf.settings.einrichtung_hash
        return not stored or KennwortDialog(self, stored_hash=stored).exec() == QDialog.DialogCode.Accepted

    def open_setup(self) -> None:
        """„Einstellungen“ oder Strg+Umschalt+E: Kennwort prüfen (falls festgelegt), dann Assistent oder Einrichtung."""
        if self.setup_window is not None:
            self.setup_window.raise_()
            self.setup_window.activateWindow()
            return
        conf = load_config(self.config_path)
        if not self._kennwort_ok(conf):
            return
        nur_haftung = einrichtung.erster_offener(conf, self.secrets, fassung=False) is None
        if einrichtung.erster_offener(conf, self.secrets) is not None:
            # speichert jeden Schritt selbst; Abbrechen behält den Stand
            accepted = self.assistent_factory().exec() == QDialog.DialogCode.Accepted
            self.reload()
            if not (nur_haftung and accepted):   # nach neu bestätigtem Haftungstext weiter in die Einrichtung
                return
        self.setup_window = self.setup_factory()
        self.setup_window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setup_window.destroyed.connect(self._setup_closed)
        self.setup_window.show()
        if self.tray is not None:                 # Tooltip und Statuszeile: Abruf pausiert
            self.tray.aktualisieren()

    def start_probelauf_firma(self, firma_id: str) -> None:
        """Link „Probelauf jetzt starten“: Einstellungen öffnen (Kennwort wie dort) und den Probelauf dieser Firma."""
        self.open_setup()
        if self.setup_window is not None and hasattr(self.setup_window, "start_run"):
            self.setup_window.start_run(force_dry_run=True, only_firma=firma_id)

    def add_firma(self) -> None:
        """„Weitere Firma hinzufügen“: Kennwort wie bei den Einstellungen, dann der kurze Assistent."""
        if self.setup_window is not None:          # Einstellungen offen: dort weiter, keine zwei Bearbeitungen
            self.setup_window.raise_()
            self.setup_window.activateWindow()
            return
        if not self._kennwort_ok(load_config(self.config_path)):
            return
        self.firma_assistent_factory().exec()
        self.reload()

    def _default_firma_assistent(self):
        from belegbot.ui.firma_assistent import FirmaAssistent
        return FirmaAssistent(self.config_path, self.secrets, ledger_path=self.ledger_path,
                              zustand_path=self.zustand_path, parent=self)

    def _default_assistent(self):
        from belegbot.ui.assistent import EinrichtungsAssistent
        return EinrichtungsAssistent(self.config_path, self.secrets, ledger_path=self.ledger_path,
                                     zustand_path=self.zustand_path, parent=self)

    def show_about(self) -> None:
        AboutDialog(self).exec()

    def _setup_closed(self, *_args) -> None:
        self.setup_window = None
        self.reload()

    def _default_setup(self):
        from belegbot.ui.setup_window import SetupWindow
        return SetupWindow(self.config_path, self.secrets, ledger_path=self.ledger_path,
                           zustand_path=self.zustand_path)

    def closeEvent(self, event) -> None:
        if self.tray is not None and not self._beendet and self.tray.aktiv():
            event.ignore()                          # Infobereich: Fenster verstecken, Programm läuft weiter
            self.hide()
            self.tray.erstmals_versteckt()
            return
        self._worker_anhalten()
        super().closeEvent(event)

    def changeEvent(self, event) -> None:
        """Minimieren bei aktivem Infobereich: wie Schließen in den Infobereich (2i); sonst normal minimieren."""
        super().changeEvent(event)
        if (event.type() == QEvent.Type.WindowStateChange and self.isMinimized() and self.tray is not None
                and not self._beendet and self.tray.aktiv()):
            QTimer.singleShot(0, self._in_infobereich)

    def _in_infobereich(self) -> None:
        if self.isMinimized():
            self.hide()
            self.tray.erstmals_versteckt()

    def _worker_anhalten(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(5000)

    def beenden(self) -> None:
        """„Beenden“ im Tray-Menü: Fenster schließen und Programm beenden (die Windows-Aufgabe bleibt)."""
        self._beendet = True
        if self.setup_window is not None:
            self.setup_window.close()
        self._worker_anhalten()
        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()


def zeige_meldung(text: str, parent=None) -> None:
    """Verständliche Fehlermeldung statt eines Absturzes (Programmdateien, unerwarteter Fehler)."""
    box = QMessageBox(QMessageBox.Icon.Warning, f"{cfg.APP_NAME} – Fehler", text, parent=parent)
    describe(box, "Fehler", text, object_name="fehler_meldung")
    box.addButton("OK", QMessageBox.ButtonRole.AcceptRole)
    box_gestalten(box).exec()


def auffangen(exc_type, exc, tb) -> None:
    """Letzter Auffang (sys.excepthook): Einzelheiten ins Protokoll, eine verständliche Meldung statt Python-Fenster."""
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    programmdateien.protokolliere(exc_type, exc, tb)
    try:
        zeige_meldung(programmdateien.meldung_unerwartet())
    except Exception:  # noqa: BLE001 – die Meldung darf nie selbst einen Fehler auslösen  # nosec B110
        pass


def autostart_box(parent=None) -> QMessageBox:
    """Einmalige Rückfrage nach einer Aktualisierung (2h): „Ja, mit Windows starten“ / „Nein“."""
    from belegbot import autostart
    box = QMessageBox(QMessageBox.Icon.Question, f"{cfg.APP_NAME} – Mit Windows starten", autostart.FRAGE,
                      parent=parent)
    describe(box, "Mit Windows starten", autostart.FRAGE, object_name="autostart_rueckfrage")
    box.btn_ja = describe(box.addButton(autostart.JA, QMessageBox.ButtonRole.YesRole), autostart.JA.replace("&", ""),
                          object_name="autostart_ja")
    nein = describe(box.addButton(autostart.NEIN, QMessageBox.ButtonRole.NoRole), "Nein", object_name="autostart_nein")
    box.setDefaultButton(box.btn_ja)
    box.setEscapeButton(nein)
    for knopf in (box.btn_ja, nein):                # Stylesheet-Rand und Fett: Text nie abschneiden
        knopf.setMinimumWidth(knopf.sizeHint().width() + 24)
    return box_gestalten(box)


def frage_autostart(parent=None) -> bool:
    box = autostart_box(parent)
    box.exec()
    return box.clickedButton() is box.btn_ja


def autostart_beim_start(window, fragen=None, ablage=None, abgleich: bool = False):
    from belegbot import autostart
    return autostart.beim_start(window.conf.settings, bool(window.fertig), fragen or (lambda: frage_autostart(window)),
                                lambda: save_config(window.conf, window.config_path), ablage=ablage, abgleich=abgleich)


def aufgabe_beim_start(window, gebaut: bool = False) -> None:
    """Fehlende Windows-Aufgabe nach einer Neuinstallation wieder einrichten (2v), siehe ``betrieb.aufgabe_beim_start``."""
    if betrieb.aufgabe_beim_start(window.conf.settings, bool(window.fertig),
                                  lambda: save_config(window.conf, window.config_path),
                                  window.task_runner or betrieb._run, gebaut):
        window.reload()                             # „nächster Abruf“ kennt die Aufgabe wieder


BELEGTYP_KURZ = {m.DEFAULT_BELEGTYP_ID: "Eingang", "rechnungsausgang": "Ausgang"}
ZIEL_HINWEIS = "⚠ Eine Zieladresse ist keine DATEV-Upload-Mail-Adresse. Bitte unter „Bearbeiten“ prüfen."


def kurzzeile(conf: m.Config, firma: m.Firma, secrets) -> str:
    """„Ab 01.12.2026 · Eingang und Ausgang an DATEV“; nur aktive Belegtypen, ohne Ziel „Ausgang: keine Adresse“."""
    from belegbot.stichtag import anzeigen
    aktiv = [b for b in conf.belegtypen if b.active]
    mit = [BELEGTYP_KURZ.get(b.id, b.name) for b in aktiv if secrets.target_address(firma.id, b.id)]
    ohne = [BELEGTYP_KURZ.get(b.id, b.name) for b in aktiv if not secrets.target_address(firma.id, b.id)]
    ab = anzeigen(firma.stichtag)
    teile = [f"Ab {ab}"] if ab else []
    if mit:
        teile.append((", ".join(mit[:-1]) + " und " + mit[-1] if len(mit) > 1 else mit[0]) + " an DATEV")
    teile += [f"{name}: keine Adresse" for name in ohne]
    return " · ".join(teile)


def fremde_zieladresse(conf: m.Config, firma: m.Firma, secrets) -> bool:
    """Hinweis auf der Kachel: eine Zieladresse eines aktiven Belegtyps endet nicht auf ``UPLOAD_DOMAIN``."""
    from belegbot.belegtyp import ist_upload_adresse
    return any((t := secrets.target_address(firma.id, b.id)) and not ist_upload_adresse(t)
               for b in conf.belegtypen if b.active)


def protokolliere_start(nur_tray: bool) -> None:
    """Erste Zeile jedes Starts der Oberfläche im Protokoll (Rauchtest prüft sie in „tray“ und „oberflaeche-dunkel“)."""
    logger.info("%s %s gestartet (%s)%s", cfg.APP_NAME, cfg.VERSION, "Infobereich" if nur_tray else "Fenster",
                ", Fassung aus dem Microsoft Store" if paket.aktiv() else "")


def run_gui(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    nur_tray = "--tray" in argv                     # Start mit Windows: nur das Symbol im Infobereich
    protokolliere_start(nur_tray)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(cfg.APP_NAME)
    from belegbot.app_icon import load_qicon
    from belegbot.ui.widgets import apply_style
    try:                                            # Farbschema aus den Einstellungen (nur lesen)
        farbschema = load_config(cfg.config_file()).settings.farbschema
    except Exception:  # noqa: BLE001 – Einstellungen unlesbar: Wie Windows, die Meldung kommt später
        farbschema = theme.SYSTEM
    apply_style(app, farbschema)
    app.setWindowIcon(load_qicon())
    fehlt = programmdateien.fehlende()
    if fehlt:                                       # Einstellungen werden dabei nur gelesen
        logging.getLogger(__name__).error("Programmdateien fehlen oder sind nicht lesbar: %s", ", ".join(fehlt))
        zeige_meldung(programmdateien.meldung_unvollstaendig())
        return 1
    if paket.andere_fassung():                      # nur im Store-Paket (3a): sonst könnten beide doppelt senden
        logging.getLogger(__name__).warning("Nicht gestartet: Die Installer-Fassung ist ebenfalls installiert")
        zeige_meldung(paket.ANDERE_FASSUNG)
        return 1
    from belegbot.ui import tray as tray_mod
    einzel = tray_mod.Einzelinstanz(tray_mod.instanz_name(), app)
    if tray_mod.zweiter_start(einzel, "tray" if nur_tray else "zeigen"):
        logging.getLogger(__name__).info("BelegBot läuft bereits; Übersicht des laufenden Programms geöffnet")
        return 0                                    # Einzelinstanz: kein zweites Programm
    sys.excepthook = auffangen
    try:
        einzel.lauschen()
        window = MandantWindow()
        controller = tray_mod.TrayController(window)
        einzel.nachricht.connect(controller.nachricht)
        UpdateSteuerung(window).starten()
        autostart_beim_start(window, abgleich=getattr(sys, "frozen", False))   # EXE: Pfad abgleichen
        aufgabe_beim_start(window, gebaut=getattr(sys, "frozen", False))
        if nur_tray:
            controller.start_im_infobereich()
        else:
            window.start()
    except Exception:  # noqa: BLE001 – Start darf nicht im Python-Fenster enden
        auffangen(*sys.exc_info())
        return 1
    return app.exec()
