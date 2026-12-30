"""Einrichtungsbereich: Firmen, Postfächer, Absender, Belegtypen, Ausnahmen, Betrieb, Protokoll.

Erreichbar über die Übersicht (ui/mandant.py) und, falls festgelegt, durch ein Kennwort geschützt.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable, List, Optional, Sequence

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFormLayout, QFrame, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QListWidget, QListWidgetItem, QMainWindow, QMenu, QPlainTextEdit, QPushButton, QScrollArea,
    QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from belegbot import stichtag
from belegbot import autostart, betrieb, mailanbieter, paket, update
from belegbot import config as cfg
from belegbot import models as m
from belegbot import secret_store
from belegbot import zustand as zs
from belegbot.firma import remember
from belegbot.erkennung import load_library, sender_address, suggest_profile
from belegbot.ledger import Ledger, LedgerError, schon_gesendet
from belegbot.pipeline import RunContext, freigegeben, zieladressen
from belegbot.store import load_config, save_config
from belegbot.ui.dialogs import (
    AbsenderDialog, AccountDialog, BelegtypDialog, FirmaDialog, ProfileDialog, edit_profile, firma_dialog_fuer, firma_dialog_uebernehmen,
)
from belegbot.ui import dry_run
from belegbot.ui.dry_run import DryRunDialog
from belegbot.ui.erkennung_dialogs import ProfileTestDialog, SenderOverviewDialog
from belegbot.ui import theme
from belegbot.ui import update as update_ui
from belegbot.ui.manuell import ERKLAERUNG as MANUELL_ERKLAERUNG, TITEL as MANUELL_TITEL, ManuellTabelle
from belegbot.ui.stichwort_listen import StichwortListen
from belegbot.ui.widgets import (
    RAND, AboutDialog, AccessibleListWidget, KachelListe, ShortcutsDialog, abschnitt, apply_style, art, describe,
    fenstergroesse, fusszeile, intro_satz, kopfzeile, link_html, link_label, rolle, rueckfrage_box, tipp_kasten,
    version_label,
)
from belegbot.ui.worker import PipelineWorker
from belegbot.util import anzahl

FIRMEN_INTRO = ("Jede Firma hat eigene Postfächer und eigene Zieladressen (eigener DATEV-Bestand). Eine weitere "
                "Firma legen Sie mit „Firma hinzufügen …“ an; BelegBot sendet für sie erst nach einem bestätigten "
                "Probelauf.")
ABSENDER_INTRO = ("Von diesen Absendern sendet BelegBot Rechnungen, zusätzlich zu den mitgelieferten Vorlagen für bekannte "
                  "Anbieter. Neue Absender lernen Sie hier oder im Probelauf an; sie gelten ab dem nächsten Abruf.")
ANBIETER_HINWEIS = ("Diese Einträge nennen einen ganzen Mail-Anbieter: {}. Dort kann jeder eine Adresse haben, deshalb sendet "
                    "BelegBot solche Mails nicht mehr automatisch, sondern schlägt sie nur vor. Bitte mit „Auf Adresse "
                    "ändern …“ die volle Mailadresse des Absenders eintragen.")
EIGENE_HINWEIS = ("{}: " + mailanbieter.EIGENE_DOMAIN_HINWEIS + " BelegBot sendet unverändert weiter. Mit „Auf Adresse "
                  "ändern …“ geben Sie nur einzelne Adressen frei.")
AUSNAHME_ALT = "  –  Mail-Anbieter: sperrt nicht mehr alle Adressen, bitte einzelne Absender sperren"


def _zu_weit(profile: m.InvoiceProfile) -> List[str]:
    return mailanbieter.zu_weit(profile.sender_filter.split(","))


TRAY_MINUTEN = (15, 30, 60)
TRAY_ERKLAERUNG = ("Beim Schließen des Fensters läuft BelegBot als Symbol unten rechts weiter und ruft tagsüber "
                   "häufiger ab. „Beenden“ im Menü des Symbols beendet es; die Windows-Aufgabe läuft weiter.")
TRAY_ERKLAERUNG_STORE = ("Beim Schließen des Fensters läuft BelegBot als Symbol unten rechts weiter und ruft tagsüber "
                         "ab. „Beenden“ im Menü des Symbols beendet es.")          # ohne Windows-Aufgabe (3a)

SHORTCUTS = [
    ("Strg+P", "Probelauf starten (nichts wird ohne Bestätigung gesendet)", "Hauptfenster"),
    ("F5", "Jetzt senden", "Hauptfenster"),
    ("Strg+N", "Neues Postfach", "Hauptfenster"),
    ("Strg+Bild ab / Strg+Bild auf", "Nächster / vorheriger Reiter", "Hauptfenster"),
    ("Eingabetaste", "Eintrag bearbeiten bzw. PDF-Vorschau", "Listen, Probelauf"),
    ("Entf", "Eintrag löschen", "Listen"),
    ("Leertaste", "Häkchen setzen oder entfernen", "Probelauf"),
    ("F1", "Diese Hilfe", "überall"),
    ("Esc", "Dialog schließen", "Dialoge"),
    ("Strg+Q", "Beenden", "Hauptfenster"),
]


logger = logging.getLogger(__name__)
LEERLAUF_MINUTEN = 15          # Einstellungen ohne Eingabe: danach selbst schließen, damit der Takt weiterläuft (2i)
EINGABEN = (QEvent.Type.KeyPress, QEvent.Type.MouseButtonPress, QEvent.Type.Wheel)


class Statuszeile(QWidget):
    """Fuß wie im Hauptfenster: „Über BelegBot“, Meldung, Version. Lange Meldungen brechen um, statt abgeschnitten zu
    werden (2i). showMessage/currentMessage wie bei Qt."""

    def __init__(self, show_about: Callable, parent=None):
        super().__init__(parent)
        _fuss, row = fusszeile("main_status_bar", self)
        row.setSpacing(20)
        self.lbl_about = link_label("", "Über BelegBot", "Version, Lizenz und Haftungshinweis.", "main_about_link",
                                    show_about)
        self.link_erneuern()
        row.addWidget(self.lbl_about)
        self.lbl = rolle(describe(QLabel(""), "Statuszeile", object_name="main_status_text"), "meldung")
        self.lbl.setWordWrap(True)
        self.lbl.setTextFormat(Qt.TextFormat.PlainText)
        row.addWidget(self.lbl, 1)
        row.addWidget(version_label("main_version"))

    def link_erneuern(self) -> None:
        """Linkfarbe des aktiven Farbschemas."""
        self.lbl_about.setText(link_html("about", "Über BelegBot"))

    def showMessage(self, text: str, timeout: int = 0) -> None:  # noqa: N802 – Qt-Name
        self.lbl.setText(text)

    def currentMessage(self) -> str:  # noqa: N802 – Qt-Name
        return self.lbl.text()

    def clearMessage(self) -> None:  # noqa: N802 – Qt-Name
        self.lbl.clear()


class SetupWindow(QMainWindow):
    def __init__(self, config_path: Optional[Path] = None, secrets: Optional[secret_store.SecretStore] = None,
                 context_factory: Optional[Callable] = None, ledger_path: Optional[Path] = None,
                 zustand_path: Optional[Path] = None, task_runner: Optional[betrieb.Runner] = None,
                 autostart_ablage: Optional[autostart.Ablage] = None):
        super().__init__()
        self.autostart_ablage = autostart_ablage
        self.config_path = config_path or cfg.config_file()
        self.ledger_path = ledger_path or cfg.ledger_file()
        self.zustand_path = zustand_path or cfg.zustand_file()
        self.secrets = secrets or secret_store.SecretStore()
        self.context_factory = context_factory or self._default_context
        self.task_runner = task_runner or betrieb._run
        self.conf = load_config(self.config_path)
        self.library = load_library()
        self.worker: Optional[PipelineWorker] = None
        self.last_belege: List[m.Beleg] = []
        self._pending_dry_run = False
        self._only_firma = ""
        self.setWindowTitle(f"{cfg.APP_NAME} – Einrichtung")
        fenstergroesse(self, 1000, 680)
        self._build_ui()
        self._build_shortcuts()
        self.refresh_all()
        theme.signale().geaendert.connect(self._schema_gewechselt)
        self.ck_task.setChecked(betrieb.is_enabled(self.task_runner))
        # Leerlauf (2i): Solange die Einstellungen offen sind, ruht der Takt im Infobereich. Ohne Eingabe schließen
        # sie sich nach 15 Minuten selbst; nicht gespeicherte Eingaben werden verworfen (steht im Protokoll).
        self.leerlauf = QTimer(self)
        self.leerlauf.setObjectName("setup_leerlauf")
        self.leerlauf.setSingleShot(True)
        self.leerlauf.setInterval(LEERLAUF_MINUTEN * 60_000)
        self.leerlauf.timeout.connect(self._leerlauf_ende)
        self.leerlauf.start()
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 – Qt-Name
        """Jede Tastatur-, Maus- oder Radeingabe in diesem Fenster oder seinen Dialogen startet die 15 Minuten neu."""
        if event.type() in EINGABEN and isinstance(obj, QWidget):
            fenster = obj.window()
            if fenster is self or fenster.parentWidget() is not None and fenster.parentWidget().window() is self:
                self.leerlauf.start()
        return False

    def _leerlauf_ende(self) -> None:
        if (self.worker is not None and self.worker.isRunning()) or QApplication.activeModalWidget() is not None:
            logger.info("Einstellungen ohne Eingabe, aber Abruf oder Dialog offen: Schließen verschoben")
            self.leerlauf.start()
            return
        logger.info("Einstellungen nach %d Minuten ohne Eingabe geschlossen; nicht gespeicherte Eingaben verworfen",
                    LEERLAUF_MINUTEN)
        self.close()

    # ---------- Aufbau ----------
    def _build_ui(self) -> None:
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._kopf())

        self.tabs = QTabWidget()
        describe(self.tabs, "Einrichtungsbereiche",
                 "Firmen, Postfächer, Absender, Belegtypen, Ausnahmen, Betrieb und Protokoll.", object_name="main_tabs")
        self.list_firmen, tab = self._list_tab("firma", "Firmen", None, self.edit_firma, self.delete_firma,
                                               intro=FIRMEN_INTRO, knopf_bearbeiten=False,
                                               extras=[("Firma &hinzufügen …", self.add_firma_gefuehrt,
                                                        "firma_assistent_button", "Firma hinzufügen",
                                                        "Führt Schritt für Schritt durch Name, Postfach, "
                                                        "Zieladressen, Vorlagen und Probelauf der neuen Firma."),
                                                       ("Nur diese Firma &abrufen", self.run_only_firma,
                                                        "firma_run_button", "Nur diese Firma jetzt abrufen",
                                                        "Ruft nur die Postfächer der markierten Firma ab "
                                                        "(mit Probelauf).")])
        self.tabs.addTab(tab, "&Firmen")
        self.list_accounts, tab = self._list_tab("account", "Postfächer", self.add_account, self.edit_account,
                                                 self.delete_account, extras=[
                                                     ("Verbindung &testen", self.test_account, "account_test_button",
                                                      "Postfächer: Verbindung testen",
                                                      "Prüft Lesen und Senden des markierten Postfachs."),
                                                     ("Absender-&Übersicht", self.show_sender_overview,
                                                      "account_overview_button", "Absender-Übersicht",
                                                      "Zeigt die Absender des markierten Postfachs nach Domain; "
                                                      "nur Kopfzeilen, es wird nichts gesendet.")])
        self.tabs.addTab(tab, "&Postfächer")
        self.list_profiles, tab = self._list_tab("profile", "Absender", self.add_profile, self.edit_profile,
                                                 self.delete_profile, intro=ABSENDER_INTRO,
                                                 neu="Absender &hinzufügen …", weg="Entfer&nen",
                                                 knopf_bearbeiten=False, extras=[
                                                     ("Profil te&sten", self.show_profile_test,
                                                      "profile_test_button", "Profil testen",
                                                      "Zeigt die Treffer des markierten Absenders im Zeitraum "
                                                      "(Vorgabe 90 Tage); es wird nichts gesendet.")])
        # direkt unter den Hinweisen, zu denen er gehört: in der Knopfreihe wäre der Reiter bei 125 % zu breit
        self.btn_adresse = describe(QPushButton("Auf Adresse än&dern …"), "Absender auf Adresse ändern",
                                    "Öffnet den Eintrag, der einen ganzen Mail-Anbieter oder Ihre eigene Firmen-Domain "
                                    "nennt.", object_name="profile_adresse_button")
        self.btn_adresse.clicked.connect(self.adresse_statt_anbieter)
        tab.layout().insertWidget(1, self.btn_adresse, 0, Qt.AlignmentFlag.AlignLeft)
        self.setTabOrder(self.btn_adresse, self.list_profiles)
        self.lbl_anbieter = tipp_kasten("profile_anbieter_hinweis_label")
        self.lbl_eigene = rolle(tipp_kasten("profile_eigene_domain_label"), "warnung")
        for kasten in (self.lbl_eigene, self.lbl_anbieter):
            kasten.setTextFormat(Qt.TextFormat.PlainText)
            tab.layout().insertWidget(1, kasten)
        self.tabs.addTab(tab, "Absende&r")
        self.list_belegtypen, tab = self._list_tab("belegtyp", "Belegtypen", None, self.edit_belegtyp, None)
        self.tabs.addTab(tab, "&Belegtypen")
        self.list_exclusions, tab = self._list_tab("exclusion", "Ausnahmeliste", None, None, self.delete_exclusion,
                                                   intro="Einzelne Belege, Mails und Absender, die nie gesendet werden:")
        self.list_exclusions.setMinimumHeight(80)
        self.list_exclusions.setMaximumHeight(160)
        self.stichwoerter = StichwortListen(self.conf.listen, self.conf.firmen)
        self.stichwoerter.geaendert.connect(self._stichwoerter_speichern)
        tab.layout().insertWidget(tab.layout().count() - 1, self.stichwoerter)
        ausnahmen_scroll = QScrollArea()
        ausnahmen_scroll.setWidgetResizable(True)
        ausnahmen_scroll.setFrameShape(QFrame.Shape.NoFrame)
        ausnahmen_scroll.setWidget(tab)
        self.tabs.addTab(ausnahmen_scroll, "&Ausnahmen")
        betrieb_scroll = QScrollArea()          # bei 125/150 % Skalierung scrollt der Reiter statt abzuschneiden
        betrieb_scroll.setWidgetResizable(True)
        betrieb_scroll.setFrameShape(QFrame.Shape.NoFrame)
        betrieb_scroll.setWidget(self._betrieb_tab())
        self.tabs.addTab(betrieb_scroll, "Betri&eb")
        self.tabs.addTab(self._protocol_tab(), "Pr&otokoll")
        layout.addWidget(self.tabs, 1)
        self.fuss = Statuszeile(self.show_about, self)
        self.btn_close = art(describe(QPushButton("S&chließen"), "Einstellungen schließen",
                                      "Zurück zur Übersicht. Änderungen sind schon gespeichert.",
                                      object_name="setup_close_button"), "haupt")
        self.btn_close.clicked.connect(lambda: self.close())
        self.fuss.layout().addWidget(self.btn_close)
        layout.addWidget(self.fuss)
        self.setCentralWidget(central)
        self.statusBar().showMessage("Bereit")

    def statusBar(self) -> Statuszeile:  # noqa: N802 – Qt-Name; Meldungen stehen im Fuß
        return self.fuss

    def _kopf(self) -> QWidget:
        """Kopf wie im Hauptfenster; rechts die Aktionen, hinter „…“ alle Einträge der früheren Menüleiste (2n)."""
        kopf, actions = kopfzeile("Einstellungen", intro_satz(), "setup", "Was BelegBot tut")
        self.lbl_intro = kopf.findChild(QLabel, "setup_intro")
        self.lbl_intro.setObjectName("intro_label")
        self.btn_dry_run = describe(QPushButton("&Probelauf"), "Probelauf starten",
                                    "Ruft Mails ab und zeigt die Belege zur Prüfung. Gesendet wird erst nach Bestätigung.",
                                    "Probelauf (Strg+P)", "dry_run_button")
        self.btn_dry_run.clicked.connect(lambda: self.start_run(force_dry_run=True))
        self.btn_run = describe(QPushButton("&Jetzt senden"), "Jetzt senden",
                                "Ruft Mails ab und sendet neue Belege. Beim ersten Lauf immer mit Probelauf.",
                                "Jetzt senden (F5)", "run_button")
        self.btn_run.clicked.connect(lambda: self.start_run(force_dry_run=False))
        self.btn_mehr = describe(QPushButton("…"), "Weitere Aktionen",
                                 "Probelauf, Jetzt senden, Neues Postfach, Tastaturkürzel, Über BelegBot, Beenden.",
                                 "Weitere Aktionen", "setup_mehr_button")
        self.menu_mehr = QMenu(self.btn_mehr)
        self.menu_mehr.setObjectName("setup_mehr_menu")
        for eintrag in (("&Probelauf", "Ctrl+P", lambda: self.start_run(force_dry_run=True)),
                        ("&Jetzt senden", "F5", lambda: self.start_run(force_dry_run=False)),
                        ("&Neues Postfach …", "Ctrl+N", self.add_account), None,
                        ("&Tastaturkürzel …", "F1", self.show_shortcuts), ("Ü&ber BelegBot …", "", self.show_about), None,
                        ("&Beenden", "Ctrl+Q", self.close)):
            if eintrag is None:
                self.menu_mehr.addSeparator()
                continue
            text, kuerzel, handler = eintrag
            action = QAction(text, self)
            action.setShortcut(QKeySequence(kuerzel))
            action.triggered.connect(lambda _checked=False, h=handler: h())
            self.menu_mehr.addAction(action)
            self.addAction(action)                # Kürzel gelten im ganzen Fenster, auch bei geschlossenem Menü
        self.btn_mehr.setMenu(self.menu_mehr)
        rolle(self.btn_mehr, "kopf_symbol")
        for knopf in (self.btn_dry_run, self.btn_run):          # blau ist hier nur „Schließen“ im Fuß (2t)
            actions.addWidget(art(rolle(knopf, "kopf_knopf"), "ruhig"), 0, Qt.AlignmentFlag.AlignVCenter)
        actions.addWidget(self.btn_mehr, 0, Qt.AlignmentFlag.AlignVCenter)
        return kopf

    def _schema_gewechselt(self, _name: str) -> None:
        """Links tragen ihre Farbe im Text: nach einem Wechsel des Farbschemas neu setzen."""
        if self.isVisible():
            self.fuss.link_erneuern()
            self.refresh_all()

    def _list_tab(self, prefix: str, title: str, on_add, on_edit, on_delete, extras=(), intro: str = "",
                  neu: str = "&Neu", weg: str = "&Löschen",knopf_bearbeiten: bool = True):
        """``knopf_bearbeiten=False``: nur der Link „Bearbeiten“ auf der Kachel (und die Eingabetaste)."""
        widget, layout = self._seite()
        if intro:
            label = QLabel(intro)
            label.setObjectName(f"{prefix}_intro_label")
            label.setWordWrap(True)
            layout.addWidget(label)
        klasse = KachelListe if on_edit else AccessibleListWidget      # Ausnahmen sind lange Zeilen: einfache Liste
        lst = klasse(on_edit_callback=(lambda _item: on_edit()) if on_edit else None, on_delete_callback=on_delete)
        describe(lst, title, "Eingabetaste: bearbeiten, Entf: löschen.", object_name=f"{prefix}_list")
        if on_edit:
            lst.itemDoubleClicked.connect(lambda _item: on_edit())
        layout.addWidget(lst, 1000)
        if on_edit:
            layout.addWidget(lst.leer)
        if extras and extras[0][2] == "firma_assistent_button":        # gestrichelte Kachel wie in der Übersicht
            text, handler, obj, name, description = extras[0]
            button = rolle(describe(QPushButton(text), name, description, object_name=obj), "neu_kachel")
            button.clicked.connect(handler)
            layout.addWidget(button)
            extras = extras[1:]
        row = QHBoxLayout()
        for text, handler, name, obj in (
            (neu, on_add, f"{title}: neu", f"{prefix}_add_button"),
            ("Bearbei&ten", on_edit if knopf_bearbeiten else None, f"{title}: bearbeiten", f"{prefix}_edit_button"),
            (weg, on_delete, f"{title}: {weg.replace('&', '').lower()}",f"{prefix}_delete_button"),
        ):
            if handler:
                button = describe(QPushButton(text), name, object_name=obj)
                art(button, "gefahr" if handler is on_delete else "ruhig").clicked.connect(handler)
                row.addWidget(button)
        layout.addLayout(row)
        if extras and knopf_bearbeiten:        # zweite Reihe: passt auch bei 125/150 % Skalierung in die Breite
            row.addStretch()
            row = QHBoxLayout()
            layout.addLayout(row)
        for text, handler, obj, name, description in extras:
            button = describe(QPushButton(text), name, description, object_name=obj)
            button.clicked.connect(handler)
            row.addWidget(button)
        row.addStretch()
        layout.addStretch(1)
        return lst, widget

    @staticmethod
    def _seite():
        """Seite eines Reiters: überall derselbe Rand wie in der Übersicht."""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(RAND, 18, RAND, 14)
        layout.setSpacing(10)
        return widget, layout

    @staticmethod
    def _links(*knoepfe) -> QHBoxLayout:
        """Knöpfe in ihrer eigenen Breite nebeneinander, linksbündig."""
        row = QHBoxLayout()
        for knopf in knoepfe:
            row.addWidget(knopf)
        row.addStretch()
        return row

    def _betrieb_tab(self) -> QWidget:
        widget, layout = self._seite()
        group = QGroupBox("Darstellung")
        form = QFormLayout(group)
        self.cb_farbschema = describe(QComboBox(), "Farbschema",
                                      "Wie Windows folgt dem hellen oder dunklen Modus von Windows. "
                                      "Der Wechsel gilt sofort für alle Fenster.", object_name="farbschema_combo")
        for wert, text in theme.WAHL:
            self.cb_farbschema.addItem(text, wert)
        index = self.cb_farbschema.findData(self.conf.settings.farbschema)
        self.cb_farbschema.setCurrentIndex(max(index, 0))
        self.cb_farbschema.currentIndexChanged.connect(self.set_farbschema)
        label = QLabel("&Farbschema:")
        label.setBuddy(self.cb_farbschema)
        form.addRow(label, self.cb_farbschema)
        layout.addWidget(group)

        layout.addWidget(self._infobereich_gruppe())
        layout.addWidget(update_ui.einstellungen_gruppe(self))

        group = QGroupBox("Hintergrundlauf (Windows-Aufgabenplanung, nur dieser Benutzer)")
        group.setObjectName("hintergrundlauf_gruppe")
        group.setHidden(paket.aktiv())            # im Store-Paket gibt es keine Aufgabe (3a)
        form = QFormLayout(group)
        self.ck_task = describe(QCheckBox("Automatisch &abrufen und senden"), "Hintergrundlauf",
                                "Legt eine Aufgabe für diesen Windows-Benutzer an (keine Adminrechte). "
                                "Windows-Benachrichtigung nur bei Fehlern.", object_name="task_checkbox")
        form.addRow(self.ck_task)
        self.spin_hours = describe(QSpinBox(), "Abstand in Stunden", object_name="task_hours_spin")
        self.spin_hours.setRange(1, 23)          # schtasks /SC HOURLY erlaubt /MO 1–23
        self.spin_hours.setMaximumWidth(120)
        self.spin_hours.setValue(self.conf.settings.hintergrund_stunden)
        label = QLabel("Alle &Stunden:")
        label.setBuddy(self.spin_hours)
        form.addRow(label, self.spin_hours)
        btn = describe(QPushButton("Hintergrundlauf ü&bernehmen"), "Hintergrundlauf übernehmen",
                       "Schaltet die Aufgabe ein oder aus.", object_name="task_apply_button")
        btn.clicked.connect(self.apply_task)
        form.addRow(self._links(btn))
        self.lbl_task = describe(QLabel(""), "Stand Hintergrundlauf", object_name="task_status_label")
        self.lbl_task.setWordWrap(True)
        form.addRow(self.lbl_task)
        layout.addWidget(group)

        group = QGroupBox("Rückläufer von DATEV (Erkennung ungeprüft)")
        box = QVBoxLayout(group)
        self.list_ruecklaeufer = describe(QListWidget(), "Rückläufer von DATEV",
                                          "Abweisungen aus dem Postfach. Solange nicht erledigt, ist die Ampel rot.",
                                          object_name="ruecklaeufer_list")
        self.list_ruecklaeufer.setMaximumHeight(110)
        box.addWidget(self.list_ruecklaeufer)
        btn = describe(QPushButton("Alle als &erledigt markieren"), "Rückläufer erledigt",
                       "Erst nach Behebung der Ursache; danach wird die Ampel wieder grün.",
                       object_name="ruecklaeufer_done_button")
        btn.clicked.connect(self.ruecklaeufer_done)
        box.addLayout(self._links(btn))
        layout.addWidget(group)

        btn = describe(QPushButton("Kennwort des Einrichtungsbereichs festlegen oder ä&ndern …"),
                       "Kennwort festlegen oder ändern", object_name="password_change_button")
        btn.clicked.connect(self.change_password)
        self.btn_remove_password = describe(QPushButton("Kenn&wort entfernen"), "Kennwort entfernen",
                                            "Danach öffnen der Knopf „Einstellungen“ und Strg+Umschalt+E die "
                                            "Einrichtung ohne Kennwort.",
                                            object_name="password_remove_button")
        self.btn_remove_password.clicked.connect(self.remove_password)
        self.btn_remove_password.setEnabled(bool(self.conf.settings.einrichtung_hash))
        layout.addLayout(self._links(btn, art(self.btn_remove_password, "gefahr")))
        layout.addStretch()
        return widget

    def _infobereich_gruppe(self) -> QGroupBox:
        s, im_store = self.conf.settings, paket.aktiv()
        group = QGroupBox("Infobereich (unten rechts)")
        form = QFormLayout(group)
        self.ck_tray = describe(QCheckBox("Im &Infobereich (unten rechts) weiterlaufen"), "Im Infobereich weiterlaufen",
                                TRAY_ERKLAERUNG_STORE if im_store else TRAY_ERKLAERUNG, object_name="tray_checkbox")
        self.ck_tray.setChecked(s.tray)
        form.addRow(self.ck_tray)
        self.ck_autostart = describe(QCheckBox("Mit &Windows starten"), "Mit Windows starten",
                                     "Startet BelegBot bei der Anmeldung nur als Symbol im Infobereich, ohne Fenster. "
                                     "Nur für diesen Windows-Benutzer, keine Adminrechte.",
                                     object_name="autostart_checkbox")
        self.ck_autostart.setChecked(s.autostart)
        form.addRow(self.ck_autostart)
        self.lbl_store_autostart: Optional[QLabel] = None
        if im_store:                              # Windows hat dort einen eigenen Schalter, der vorgeht (3a)
            self.lbl_store_autostart = describe(QLabel(paket.AUTOSTART_HINWEIS), "Hinweis zum Autostart",
                                                paket.AUTOSTART_HINWEIS, object_name="store_autostart_label")
            self.lbl_store_autostart.setProperty("rolle", "hinweis")
            self.lbl_store_autostart.setWordWrap(True)
            form.addRow(self.lbl_store_autostart)
        self.cb_minuten = describe(QComboBox(), "Abruf tagsüber alle … Minuten",
                                   "Solange BelegBot im Infobereich läuft."
                                   + ("" if im_store else " Die Windows-Aufgabe bleibt als Rückfall."),
                                   object_name="tray_minuten_combo")
        for minuten in TRAY_MINUTEN:
            self.cb_minuten.addItem(f"{minuten} Minuten", minuten)
        self.cb_minuten.setCurrentIndex(max(self.cb_minuten.findData(s.tray_minuten), 0))
        self.cb_minuten.setMaximumWidth(160)
        self.lbl_minuten = QLabel("Abruf tagsüber &alle:")
        self.lbl_minuten.setBuddy(self.cb_minuten)
        form.addRow(self.lbl_minuten, self.cb_minuten)
        self.ck_versand_melden = describe(QCheckBox("Bei gesendeten Belegen &benachrichtigen"),
                                          "Bei gesendeten Belegen benachrichtigen",
                                          "Windows-Benachrichtigung nach jedem Abruf mit gesendeten Belegen. Bei "
                                          "Fehlern kommt immer eine Benachrichtigung.",
                                          object_name="tray_versand_checkbox")
        self.ck_versand_melden.setChecked(s.tray_versand_melden)
        form.addRow(self.ck_versand_melden)
        for widget in (self.ck_tray, self.ck_autostart, self.ck_versand_melden):
            widget.toggled.connect(self.set_infobereich)
        self.cb_minuten.currentIndexChanged.connect(self.set_infobereich)
        self._infobereich_sichtbarkeit()
        return group

    def _infobereich_sichtbarkeit(self) -> None:
        an = self.ck_tray.isChecked()
        for widget in (self.ck_autostart, self.cb_minuten, self.lbl_minuten, self.ck_versand_melden):
            widget.setVisible(an)
            widget.setEnabled(an)
        if self.lbl_store_autostart is not None:
            self.lbl_store_autostart.setVisible(an)

    def set_infobereich(self, *_args) -> None:
        """Einstellungen „Infobereich“ speichern; der Autostart-Eintrag folgt sofort (aus = Eintrag entfernt)."""
        s = self.conf.settings
        s.tray = self.ck_tray.isChecked()
        s.autostart = self.ck_autostart.isChecked()
        s.tray_minuten = int(self.cb_minuten.currentData() or 30)
        s.tray_versand_melden = self.ck_versand_melden.isChecked()
        s.autostart_frage = False                 # ausdrücklich entschieden: keine Rückfrage mehr (2h)
        self.save()
        self._infobereich_sichtbarkeit()
        autostart.abgleichen(s, self.autostart_ablage)
        self.statusBar().showMessage("Einstellungen für den Infobereich gespeichert")

    def _protocol_tab(self) -> QWidget:
        widget, layout = self._seite()
        self.table_protocol = QTableWidget(0, 6)
        describe(self.table_protocol, "Versandprotokoll", "Was wann an welchen Belegtyp gesendet wurde.",
                 object_name="protocol_table")
        self.table_protocol.setHorizontalHeaderLabels(["Zeit", "Status", "Datei", "Absender", "Ziel", "Hinweis"])
        self.table_protocol.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table_protocol.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_protocol.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.table_protocol.verticalHeader().setVisible(False)
        self.table_protocol.setWordWrap(False)
        layout.addWidget(self.table_protocol, 2)
        label = abschnitt("&Ablauf des letzten Laufs:", "Ablauf des letzten Laufs")
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        describe(self.log_view, "Ablaufprotokoll", "Meldungen des Abrufs und Versands.", object_name="log_view")
        label.setBuddy(self.log_view)
        layout.addWidget(label)
        layout.addWidget(self.log_view, 1)
        titel = abschnitt(MANUELL_TITEL, object_name="manual_titel")
        layout.addWidget(titel)
        text = describe(QLabel(MANUELL_ERKLAERUNG), "Erklärung", object_name="manual_erklaerung")
        text.setWordWrap(True)
        layout.addWidget(text)
        self.list_manual = ManuellTabelle()
        titel.setBuddy(self.list_manual)
        layout.addWidget(self.list_manual, 1)
        self.btn_manual_done = describe(QPushButton("Erle&digt"), "Erledigt",
                                        "Nimmt die markierten Rechnungen aus der Liste (z. B. nach dem eigenen Hochladen).",
                                        object_name="manual_done_button")
        self.btn_manual_done.clicked.connect(self.manual_done)
        layout.addLayout(self._links(self.btn_manual_done))
        return widget

    def _build_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+PgDown"), self,
                  activated=lambda: self.tabs.setCurrentIndex((self.tabs.currentIndex() + 1) % self.tabs.count()))
        QShortcut(QKeySequence("Ctrl+PgUp"), self,
                  activated=lambda: self.tabs.setCurrentIndex((self.tabs.currentIndex() - 1) % self.tabs.count()))

    # ---------- Anzeige ----------
    def _firma_name(self, firma_id: str, empty: str = "mehrere Firmen") -> str:
        firma = self.conf.firma(firma_id)
        return firma.name if firma else empty

    def _firma_des_absenders(self, profile: m.InvoiceProfile) -> str:
        """Firma des Profils, sonst die seines Postfachs."""
        account = self.conf.account(profile.account_id)
        return self._firma_name(profile.firma_id or (account.firma_id if account else ""))

    def refresh_all(self) -> None:
        self.list_firmen.clear()
        for firma in self.conf.firmen:
            filled = sum(1 for b in self.conf.belegtypen if self.secrets.target_address(firma.id, b.id))
            detail = (f"{anzahl(filled, 'Zieladresse', 'Zieladressen')}"
                      f"{', E-Rechnungspostfach' if firma.erechnung_aktiv else ''}"
                      + (f", sendet ab {stichtag.anzeigen(firma.stichtag)}" if firma.stichtag else ""))
            self.list_firmen.eintrag(f"{firma.name}  –  {detail}", firma.id, firma.name, detail, firma.name)
        self.list_accounts.clear()
        for account in self.conf.accounts:
            firma_name = self._firma_name(account.firma_id)
            self.list_accounts.eintrag(f"{account.name}  ({account.email})  →  {firma_name}", account.id,
                                       account.name, f"{account.email}  →  {firma_name}", account.name)
        self.list_profiles.clear()
        for profile in sorted(self.conf.profiles, key=lambda p: (self._firma_des_absenders(p).lower(), p.name.lower())):
            account = self.conf.account(profile.account_id)
            belegtyp = self.conf.belegtyp(profile.belegtyp_id)
            regel = f" (wenn „{profile.firma_regel}“)" if profile.firma_id and profile.firma_regel else ""
            absender = f" · Absender: {profile.sender_filter}" if profile.sender_filter not in ("", profile.name) else ""
            detail = (f"{self._firma_des_absenders(profile)}{regel} · {account.name if account else 'ohne Postfach'} → "
                      f"{belegtyp.name if belegtyp else '?'}{absender}"
                      + (" · Mail-Anbieter: nur Vorschläge, bitte auf Adresse ändern" if _zu_weit(profile) else "")
                      + (" · eigene Firmen-Domain: alle Kolleginnen und Kollegen" if self._eigene(profile) else ""))
            self.list_profiles.eintrag(       # Kachel: schlichte Zeichen, ✔/✖ zeichnet Windows als buntes Bild
                f"{'✔' if profile.enabled else '✖'} {profile.name} – {detail}", profile.id,
                f"{'✓' if profile.enabled else '✗'} {profile.name}", detail, profile.name)
        betroffen = dict.fromkeys(b for p in self.conf.profiles for b in _zu_weit(p))
        self.lbl_anbieter.setText(ANBIETER_HINWEIS.format(", ".join(betroffen)))
        self.lbl_anbieter.setAccessibleDescription(self.lbl_anbieter.text())
        self.lbl_anbieter.setHidden(not betroffen)
        eigene = dict.fromkeys(b.lstrip("@") for p in self.conf.profiles for b in self._eigene(p))
        self.lbl_eigene.setText(EIGENE_HINWEIS.format(", ".join(eigene)))
        self.lbl_eigene.setAccessibleDescription(self.lbl_eigene.text())
        self.lbl_eigene.setHidden(not eigene)
        self.btn_adresse.setHidden(not betroffen and not eigene)
        self.list_belegtypen.clear()
        for belegtyp in self.conf.belegtypen:
            text = f"{belegtyp.name}{'' if belegtyp.active else ' (inaktiv)'}"
            self.list_belegtypen.eintrag(text, belegtyp.id, text, bearbeiten=belegtyp.name)
        for liste in (self.list_firmen, self.list_accounts, self.list_profiles, self.list_belegtypen):
            liste.anpassen()
        self.list_exclusions.clear()
        for entry in self.conf.exclusions:
            alt = entry.key.startswith("absender:") and "@" not in entry.key and mailanbieter.ist_anbieter(
                entry.key.removeprefix("absender:"))
            self._add_item(self.list_exclusions, f"{entry.added}  {entry.label}" + (AUSNAHME_ALT if alt else ""),
                           entry.key)
        self.stichwoerter.setzen(self.conf.listen, self.conf.firmen)
        self.refresh_ruecklaeufer()
        self.refresh_protocol()
        self.show_manual()

    def refresh_ruecklaeufer(self) -> None:
        state = zs.load(self.zustand_path)
        self.list_ruecklaeufer.clear()
        for r in state.ruecklaeufer:
            if not r.get("erledigt"):
                self.list_ruecklaeufer.addItem(f"{r.get('datum', '')}  {self._firma_name(r.get('firma_id', ''), '?')}"
                                               f": {r.get('grund', '')}"
                                               f"{'  (Muster ungeprüft)' if r.get('ungeprueft') else ''}")

    @staticmethod
    def _add_item(lst: QListWidget, text: str, key: str) -> None:
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, key)
        lst.addItem(item)

    def refresh_protocol(self) -> None:
        try:
            entries = Ledger(self.ledger_path).entries
        except LedgerError as exc:
            self.append_log(str(exc))
            entries = []
        self.table_protocol.setRowCount(len(entries))
        for row, e in enumerate(reversed(entries)):
            for col, value in enumerate([e.finished or e.started, m.STATUS_TEXT.get(e.status, e.status),
                                         e.filename, e.sender, e.target,
                                         (f"{e.smtp_code} " if e.smtp_code else "") + e.detail]):
                self.table_protocol.setItem(row, col, QTableWidgetItem(value))
        if entries:                               # Spalten lesbar breit, der Rest gehört dem Hinweis
            self.table_protocol.resizeColumnsToContents()
            for col in range(5):
                self.table_protocol.setColumnWidth(col, min(self.table_protocol.columnWidth(col), 210))

    def append_log(self, line: str) -> None:
        self.log_view.appendPlainText(line)

    def save(self) -> None:
        save_config(self.conf, self.config_path)

    @staticmethod
    def _current_key(lst: QListWidget) -> Optional[str]:
        item = lst.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _confirm(self, text: str) -> bool:
        box = rueckfrage_box(self, cfg.APP_NAME, text)
        box.exec()
        return box.clickedButton() is box.btn_ja

    # ---------- Postfächer ----------
    def add_account(self) -> None:
        self._edit_account_dialog(None)

    def edit_account(self) -> None:
        account = self.conf.account(self._current_key(self.list_accounts) or "")
        if account:
            self._edit_account_dialog(account)

    def _edit_account_dialog(self, account: Optional[m.MailAccount]) -> None:
        dialog = AccountDialog(account, self, library=self.library, firmen=self.conf.firmen)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        new_account, password = dialog.get_account()
        if password and not secret_store.set_password(new_account.id, password):
            self.statusBar().showMessage("Kennwort konnte nicht gespeichert werden")
        self.conf.accounts = [a for a in self.conf.accounts if a.id != new_account.id] + [new_account]
        self.save()
        self.refresh_all()

    def delete_account(self) -> None:
        key = self._current_key(self.list_accounts)
        if key and self._confirm("Postfach und seine Profile löschen?"):
            self.conf.accounts = [a for a in self.conf.accounts if a.id != key]
            self.conf.profiles = [p for p in self.conf.profiles if p.account_id != key]
            secret_store.set_password(key, "")
            self.save()
            self.refresh_all()

    def test_account(self) -> None:
        account = self.conf.account(self._current_key(self.list_accounts) or "")
        if not account:
            self.statusBar().showMessage("Bitte zuerst ein Postfach markieren")
            return
        from belegbot.mail.autodetect import check_account
        ok, message = check_account(account, self.secrets.password(account.id) or "")
        self.statusBar().showMessage(message)
        self.append_log(f"Test „{account.name}“: {message}")

    def _header_loader(self, account: m.MailAccount, profile: Optional[m.InvoiceProfile] = None):
        """Nur Kopfzeilen lesen (Absender-Übersicht, Profil testen); nichts wird gesendet."""
        from belegbot.mail.imap_fetch import fetch_headers, settings_for_days
        password = self.secrets.password(account.id) or ""
        return lambda days: fetch_headers(account, password, settings_for_days(days), profile=profile)

    def _profile_editor(self, profile: m.InvoiceProfile) -> Optional[m.InvoiceProfile]:
        return edit_profile(profile, self.conf.accounts, self.conf.belegtypen, self, firmen=self.conf.firmen,
                            ziele=zieladressen(self.conf, self.secrets))

    def _apply_learned(self, profiles: List[m.InvoiceProfile], exclusions: List[m.ExclusionEntry],
                       removed: Sequence[str] = ()) -> None:
        if not profiles and not exclusions and not removed:
            return
        self.conf.profiles.extend(profiles)
        self.conf.exclusions = [e for e in self.conf.exclusions if e.key not in set(removed)]
        known = self.conf.excluded_keys()
        self.conf.exclusions.extend(e for e in exclusions if e.key not in known)
        self.save()
        self.refresh_all()
        self.statusBar().showMessage(f"{len(profiles)} Absender angelernt, "
                                     f"{anzahl(len(exclusions), 'Ausnahme', 'Ausnahmen')} ergänzt")

    def show_sender_overview(self) -> None:
        account = self.conf.account(self._current_key(self.list_accounts) or "")
        if not account:
            self.statusBar().showMessage("Bitte zuerst ein Postfach markieren")
            return
        dialog = SenderOverviewDialog(account, self.library.rechnungswoerter, self._header_loader(account),
                                      self._profile_editor, self)
        dialog.exec()
        self._apply_learned(dialog.new_profiles, dialog.new_exclusions)

    def show_profile_test(self) -> None:
        key = self._current_key(self.list_profiles)
        profile = next((p for p in self.conf.profiles if p.id == key), None)
        account = self.conf.account(profile.account_id) if profile else None
        if not profile or not account:
            self.statusBar().showMessage("Bitte zuerst einen Absender mit Postfach markieren")
            return
        ProfileTestDialog(profile, self._header_loader(account, profile), self).exec()

    # ---------- Absender: angelernte Suchprofile (``conf.profiles``), auch die aus dem Probelauf ----------
    def add_profile(self) -> None:
        """„Absender hinzufügen …“: Adresse oder Domain, dann derselbe Vorschlag und Dialog wie beim Anlernen (2t)."""
        if not self.conf.accounts:
            self.statusBar().showMessage("Bitte zuerst ein Postfach anlegen")
            return
        dialog = AbsenderDialog(self.conf.accounts, zieladressen(self.conf, self.secrets), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        profile = self._profile_editor(suggest_profile(dialog.absender(), dialog.account_id(),
                                                       self.library.rechnungswoerter[:3]))
        if profile:
            self._apply_learned([profile], [])

    def _markierter_absender(self) -> Optional[m.InvoiceProfile]:
        key = self._current_key(self.list_profiles)
        return next((p for p in self.conf.profiles if p.id == key), None)

    def adresse_statt_anbieter(self) -> None:
        """„Auf Adresse ändern …“ (2u): markierter Eintrag mit ganzem Mail-Anbieter oder eigener Firmen-Domain (2z),
        sonst der erste solche; Mail-Anbieter zuerst, weil sie nicht mehr automatisch senden."""
        markiert = self._markierter_absender()
        betroffen = [p for p in self.conf.profiles if _zu_weit(p)] + [p for p in self.conf.profiles if self._eigene(p)]
        if betroffen:
            self._edit_profile_dialog(markiert if markiert in betroffen else betroffen[0], bestand=False)

    def _eigene(self, profile: m.InvoiceProfile) -> List[str]:
        """Begriffe des Eintrags, die eine eigene Firmen-Domain (Postfächer aller Firmen) ganz freigeben (2z)."""
        return mailanbieter.eigene_in(profile.sender_filter,
                                      mailanbieter.eigene_domains(a.email for a in self.conf.accounts))

    def edit_profile(self) -> None:
        profile = self._markierter_absender()
        if profile:
            self._edit_profile_dialog(profile)

    def _edit_profile_dialog(self, profile: m.InvoiceProfile, bestand: bool = True) -> None:
        dialog = ProfileDialog(self.conf.accounts, self.conf.belegtypen, profile, self, title="Absender bearbeiten",
                               firmen=self.conf.firmen, ziele=zieladressen(self.conf, self.secrets), bestand=bestand)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        new_profile = dialog.get_profile()
        self.conf.profiles = [p for p in self.conf.profiles if p.id != new_profile.id] + [new_profile]
        self.save()
        self.refresh_all()

    def delete_profile(self) -> None:
        profile = self._markierter_absender()
        if profile and self._confirm(f"Absender „{profile.name}“ entfernen? BelegBot nutzt diesen Eintrag ab dem nächsten "
                                     "Abruf nicht mehr. Schon gesendete Belege bleiben in DATEV."):
            self.conf.profiles = [p for p in self.conf.profiles if p.id != profile.id]
            self.save()
            self.refresh_all()

    # ---------- Belegtypen und Ausnahmen ----------
    def edit_belegtyp(self) -> None:
        belegtyp = self.conf.belegtyp(self._current_key(self.list_belegtypen) or "")
        if not belegtyp:
            return
        dialog = BelegtypDialog(belegtyp, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        new_belegtyp = dialog.get_result()
        self.conf.belegtypen = [new_belegtyp if b.id == new_belegtyp.id else b for b in self.conf.belegtypen]
        self.save()
        self.refresh_all()

    # ---------- Firmen ----------
    def make_firma_dialog(self, firma: Optional[m.Firma]) -> FirmaDialog:
        return firma_dialog_fuer(self.conf, self.secrets, firma, self, library=self.library)

    def edit_firma(self) -> None:
        firma = self.conf.firma(self._current_key(self.list_firmen) or "")
        if firma:
            self._edit_firma_dialog(firma)

    def _edit_firma_dialog(self, firma: Optional[m.Firma]) -> None:
        dialog = self.make_firma_dialog(firma)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.apply_firma_dialog(dialog)

    def apply_firma_dialog(self, dialog: FirmaDialog) -> None:
        for fehler in firma_dialog_uebernehmen(self.conf, dialog):
            self.statusBar().showMessage(fehler)
        self.save()
        self.refresh_all()

    def add_firma_gefuehrt(self) -> None:
        """„Firma hinzufügen …“: kurzer Assistent; legt die Firma erst nach bestätigtem Probelauf an."""
        from belegbot.ui.firma_assistent import FirmaAssistent
        self.save()
        FirmaAssistent(self.config_path, self.secrets, ledger_path=self.ledger_path, zustand_path=self.zustand_path,
                       task_runner=self.task_runner, parent=self).exec()
        self.conf = load_config(self.config_path)
        self.refresh_all()

    def delete_firma(self) -> None:
        key = self._current_key(self.list_firmen)
        if not key:
            return
        if len(self.conf.firmen) <= 1:
            self.statusBar().showMessage("Die letzte Firma kann nicht gelöscht werden")
            return
        if any(a.firma_id == key for a in self.conf.accounts):
            self.statusBar().showMessage("Bitte zuerst die Postfächer dieser Firma einer anderen Firma zuordnen")
            return
        if self._confirm("Firma löschen? Ihre Zieladressen werden aus dem Anmeldeinformationsspeicher entfernt."):
            for belegtyp in self.conf.belegtypen:
                secret_store.set_target_address(key, belegtyp.id, "")
            secret_store.set_erechnung_address(key, "")
            self.conf.firmen = [f for f in self.conf.firmen if f.id != key]
            for profile in self.conf.profiles:   # Profile bleiben, gelten dann wieder für die Firma des Postfachs
                if profile.firma_id == key:
                    profile.firma_id, profile.firma_regel = "", ""
            self.conf.zuordnungen = {k: v for k, v in self.conf.zuordnungen.items() if v != key}
            self.conf.listen = [e for e in self.conf.listen if e.firma_id != key]
            for account in self.conf.accounts:
                account.empfaenger_firmen = {a: f for a, f in account.empfaenger_firmen.items() if f != key}
            self.save()
            self.refresh_all()

    def run_only_firma(self) -> None:
        key = self._current_key(self.list_firmen)
        if not key:
            self.statusBar().showMessage("Bitte zuerst eine Firma markieren")
            return
        self.start_run(force_dry_run=True, only_firma=key)

    # ---------- Betrieb ----------
    def set_farbschema(self, _index: int = 0) -> None:
        """Farbschema speichern und sofort anwenden (ohne Neustart)."""
        self.conf.settings.farbschema = self.cb_farbschema.currentData() or theme.SYSTEM
        self.save()
        app = QApplication.instance()
        if app is not None:
            apply_style(app, self.conf.settings.farbschema)
        self.statusBar().showMessage("Farbschema übernommen")

    def set_update_suchen(self, an: bool) -> None:
        self.conf.settings.update_suchen = an
        self.save()
        self.statusBar().showMessage("Tägliche Suche nach Updates ist " + ("eingeschaltet" if an else "ausgeschaltet"))

    def jetzt_nach_updates_suchen(self) -> None:
        """„Jetzt nach Updates suchen“: auch bei ausgeschalteter täglicher Suche, aber nie während eines Abrufs."""
        if update_ui.abruf_laeuft(self):
            self.lbl_update.setText(update_ui.ABRUF_LAEUFT)
            return
        self.btn_update.setEnabled(False)
        self.lbl_update.setText("Suche läuft …")
        self._update_suche = update_ui.Hintergrund(lambda _h: update.suchen(von_hand=True))
        self._update_suche.fertig.connect(self._update_gesucht)
        self._update_suche.starten()

    def _update_gesucht(self, angebot, fehler) -> None:
        self.btn_update.setEnabled(True)
        self.lbl_update.setText(update_ui.ergebnis_text(angebot, fehler))

    def apply_task(self) -> None:
        self.conf.settings.hintergrund_stunden = self.spin_hours.value()
        self.save()
        if self.ck_task.isChecked():
            ok, out = betrieb.enable(self.spin_hours.value(), self.task_runner)
            stunden = self.spin_hours.value()
            takt = "jede Stunde" if stunden == 1 else f"alle {stunden} Stunden"
            text = (f"Hintergrundlauf eingeschaltet: {takt}, solange Sie "
                    "angemeldet sind." if ok else f"Hintergrundlauf konnte nicht eingerichtet werden: {out}")
        else:
            ok, out = betrieb.disable(self.task_runner)
            text = "Hintergrundlauf ausgeschaltet." if ok else f"Hintergrundlauf war nicht eingerichtet ({out})."
        if ok or not self.ck_task.isChecked():      # gemerkt für die Neuinstallation (2v); „aus“ gilt immer
            self.conf.settings.hintergrund = "an" if self.ck_task.isChecked() else "aus"
            self.save()
        self.lbl_task.setText(text)
        self.ck_task.setChecked(betrieb.is_enabled(self.task_runner))
        self.append_log(text)

    def ruecklaeufer_done(self) -> None:
        state = zs.load(self.zustand_path)
        count = zs.ruecklaeufer_erledigt(state)
        zs.save(state, self.zustand_path)
        self.refresh_ruecklaeufer()
        self.statusBar().showMessage(f"{count} Rückläufer als erledigt markiert")

    def change_password(self) -> None:
        from belegbot.ui.mandant import KennwortDialog
        dialog = KennwortDialog(self, set_new=True)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.conf.settings.einrichtung_hash = dialog.new_hash
            self.conf.settings.schutz_aus = False
            self.save()
            self.btn_remove_password.setEnabled(True)
            self.statusBar().showMessage("Kennwort gespeichert")

    def remove_password(self) -> None:
        if not self.conf.settings.einrichtung_hash or not self._confirm(
                "Kennwort entfernen? Danach öffnen der Knopf „Einstellungen“ und Strg+Umschalt+E die Einrichtung ohne "
                "Kennwort."):
            return
        self.conf.settings.einrichtung_hash = ""
        self.conf.settings.schutz_aus = True
        self.save()
        self.btn_remove_password.setEnabled(False)
        self.statusBar().showMessage("Kennwort entfernt")

    def _stichwoerter_speichern(self) -> None:
        self.conf.listen = list(self.stichwoerter.listen)
        self.save()
        self.statusBar().showMessage("Eigene Stichwörter gespeichert")

    def delete_exclusion(self) -> None:
        key = self._current_key(self.list_exclusions)
        if key:
            self.conf.exclusions = [e for e in self.conf.exclusions if e.key != key]
            self.save()
            self.refresh_all()

    # ---------- Lauf ----------
    def _default_context(self, log, should_stop) -> RunContext:
        from belegbot.render.edge import EdgeRenderer
        return RunContext(conf=self.conf, secrets=self.secrets, renderer=EdgeRenderer(),
                          ledger=Ledger(self.ledger_path), outbox=cfg.outbox_dir(), log=log,
                          should_stop=should_stop, only_firma=self._only_firma)

    def _set_busy(self, busy: bool) -> None:
        self.btn_dry_run.setEnabled(not busy)
        self.btn_run.setEnabled(not busy)

    def start_run(self, force_dry_run: bool, only_firma: str = "") -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        self._only_firma = only_firma
        self._pending_dry_run = force_dry_run or not self.conf.settings.first_run_done
        self.append_log("— Abruf gestartet —" if not only_firma else
                        f"— Abruf nur für „{self._firma_name(only_firma)}“ gestartet —")
        self.statusBar().showMessage("Mails werden abgerufen …")
        self._set_busy(True)
        self.worker = PipelineWorker(self.context_factory, "collect")
        self.worker.log.connect(self.append_log)
        self.worker.done.connect(self.on_collected)
        self.worker.failed.connect(self.on_failed)
        self.worker.start()

    def on_failed(self, message: str) -> None:
        self._set_busy(False)
        self.append_log(f"Fehler: {message}")
        self.statusBar().showMessage(f"Fehler: {message}")

    def show_manual(self, belege: Optional[List[m.Beleg]] = None) -> None:
        """Tabelle aus dem Zustand; Treffer eines Laufs nur für eine Firma kommen dazu (dort wird nichts gespeichert)."""
        state = zs.load(self.zustand_path)
        eintraege = state.manuell_eintraege()
        bekannt = {e["schluessel"] for e in eintraege} | set(state.manuell_erledigt)
        for b in belege or []:
            if b.status == m.MANUELL:
                eintrag = zs._manuell_aus_beleg(b)
                if eintrag["schluessel"] not in bekannt:
                    bekannt.add(eintrag["schluessel"])
                    eintraege.append(dict(eintrag, firma_id=b.firma_id))
        self.list_manual.fuellen(eintraege, self.conf)
        self.btn_manual_done.setEnabled(bool(eintraege))

    def manual_done(self) -> None:
        keys = self.list_manual.markierte_schluessel()
        if not keys:
            self.statusBar().showMessage("Bitte zuerst eine Zeile markieren")
            return
        state = zs.load(self.zustand_path)
        for key in keys:
            zs.manuell_erledigen(state, key)
        zs.save(state, self.zustand_path)
        self.show_manual()
        self.statusBar().showMessage(f"{anzahl(len(keys), 'Eintrag', 'Einträge')} als erledigt markiert")

    def record_state(self, belege: List[m.Beleg]) -> None:
        """Ergebnis für die Übersicht festhalten (Ampel, manuell hochladen, Rückläufer).

        Fehler und Rückläufer stammen aus dem Abruf; nach dem Versand kommen die Versandergebnisse dazu.
        """
        ctx = self.worker.context if self.worker is not None else None
        if ctx is not None and self.worker.mode == "collect":
            self._run_errors, self._run_ruecklaeufer = list(ctx.errors), list(ctx.ruecklaeufer)
        state = zs.load(self.zustand_path)
        zs.update_from_run(state, self.conf, belege, getattr(self, "_run_errors", []),
                           getattr(self, "_run_ruecklaeufer", []))
        zs.save(state, self.zustand_path)
        self.refresh_ruecklaeufer()

    def apply_zuordnungen(self, zuordnungen) -> None:
        for beleg, firma_id, for_sender in zuordnungen:
            remember(self.conf, beleg, firma_id, for_sender, sender_address(beleg.sender))
        if zuordnungen:
            self.save()

    def on_collected(self, belege: List[m.Beleg]) -> None:
        self._set_busy(False)
        self.last_belege = belege
        self.show_manual(belege)
        if not self._only_firma:
            self.record_state(belege)
        if self._pending_dry_run:
            while True:
                dialog = DryRunDialog(belege, self.conf, first_run=not self.conf.settings.first_run_done,
                                      parent=self, profile_editor=self._profile_editor,
                                      words=self.library.rechnungswoerter,
                                      schon_gesendet=schon_gesendet(self.ledger_path))
                accepted = dialog.exec() == QDialog.DialogCode.Accepted
                self._apply_learned(dialog.new_profiles, dialog.new_exclusions, dialog.removed_exclusions)
                self.apply_zuordnungen(dialog.new_zuordnungen)
                if dialog.einstellungen_geaendert:
                    self.save()
                    self.stichwoerter.setzen(self.conf.listen, self.conf.firmen)
                if not accepted:                # Schließen/Abbrechen: nichts eintragen
                    self.statusBar().showMessage("Probelauf beendet, nichts gesendet")
                    return
                selected = dialog.selected_belege()
                # bestätigt (auch ganz ohne Auswahl): Nicht Gesendetes einzeln auf die Ausnahmeliste (nach Hinweis)
                entries = dry_run.nicht_gesendet(belege, selected, self.conf)
                if entries and not dry_run.frage_nicht_gesendet(self, len(entries)):
                    continue                     # „Zurück zur Vorschau“
                self._apply_learned([], entries)
                self._probelauf_bestaetigt()
                break
            if not selected:
                self.statusBar().showMessage(f"Probelauf bestätigt, nichts gesendet, {anzahl(len(entries), 'Beleg', 'Belege')} "
                                             "auf der Ausnahmeliste")
                return
        else:
            selected = [b for b in freigegeben(self.conf, belege) if b.selected and b.status == m.NEU]
        if not selected:
            self.statusBar().showMessage("Keine neuen Belege")
            return
        self.start_send(selected)

    def _probelauf_bestaetigt(self) -> None:
        """Bestätigter Probelauf: neue Firmen (nur diese bzw. alle abgerufenen) dürfen ab jetzt senden."""
        offen = [f for f in self.conf.firmen if f.probelauf_offen and self._only_firma in ("", f.id)]
        for firma in offen:
            firma.probelauf_offen = False
        if offen:
            self.save()
            self.refresh_all()

    def start_send(self, belege: List[m.Beleg]) -> None:
        self._set_busy(True)
        self.statusBar().showMessage(f"{anzahl(len(belege), 'Beleg wird', 'Belege werden')} gesendet …")
        self.worker = PipelineWorker(self.context_factory, "send", belege)
        self.worker.log.connect(self.append_log)
        self.worker.done.connect(self.on_sent)
        self.worker.failed.connect(self.on_failed)
        self.worker.start()

    def on_sent(self, belege: List[m.Beleg]) -> None:
        self._set_busy(False)
        sent = sum(1 for b in belege if b.status == m.GESENDET)
        rejected = sum(1 for b in belege if b.status == m.ABGEWIESEN)
        if sent and not self.conf.settings.first_run_done:
            self.conf.settings.probelauf_bestaetigen()
            self.save()
        self.refresh_protocol()
        if not self._only_firma:
            sent_ids = {b.id for b in belege}
            self.record_state([b for b in self.last_belege if b.id not in sent_ids] + list(belege))
        self.statusBar().showMessage(f"{sent} gesendet, {rejected} abgewiesen")

    # ---------- Hilfe ----------
    def show_shortcuts(self) -> None:
        ShortcutsDialog(SHORTCUTS, self).exec()

    def show_about(self) -> None:
        AboutDialog(self).exec()

    def closeEvent(self, event) -> None:
        self.leerlauf.stop()
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        if self.worker is not None and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(5000)
        super().closeEvent(event)
