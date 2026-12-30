"""Probelauf: gefundene Belege mit Häkchen und PDF-Vorschau; gesendet wird erst nach Bestätigung.

Jeder Anhang steht in einer eigenen Zeile. „Nicht senden“ setzt den Beleg auf die Ausnahmeliste, „Nie
senden“ den Absender eines Vorschlags ohne Dokument.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from PySide6.QtCore import QEvent, QSize, Qt, QUrl
from PySide6.QtGui import QAction, QBrush, QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QListWidget, QMenu,
    QMessageBox, QPushButton, QScrollArea, QSizePolicy, QTableWidgetItem, QVBoxLayout, QWidget,
)

from belegbot.util import anzahl
from belegbot import belegart, datev_sperre
from belegbot import models as m
from belegbot.erkennung import (
    anlern_absender, domain_of, invoice_words_in, sender_address, sender_exclusion_keys, suggest_profile,
)
from belegbot.mail.filters import is_excluded
from belegbot.ui import theme
from belegbot.ui.stichwort_listen import frage_stichwort
from belegbot.ui.widgets import (
    AccessibleTable, box_gestalten, describe, dialog_aufbau, fenstergroesse, hinweis_zeigen, klartext_tipp,
    knopf_anpassen, knopf_arten, rolle,
)

COLUMNS = ["Senden", "Status", "Datum", "Absender", "Betreff", "Datei / Anhang", "Belegtyp", "Postfach", "Firma"]
SPALTE_MAX = {1: 150, 3: 200, 5: 160, 6: 140, 7: 160}   # Status, Absender, Datei, Belegtyp, Postfach: höchstens (px),
#                                                voller Text im Tooltip – Absender lesbar ohne Querscrollen
AUFGEHOBEN = "von der Ausnahmeliste genommen – wird ab dem nächsten Abruf wieder geprüft"
AUFHEBEN_TIPP = "Für Zeilen „Ausnahme“: den Eintrag auf der Ausnahmeliste löschen."
ERKLAERUNG_LEER = "Zeile markieren: hier steht dann die Erklärung zum Status."
NICHT_GESENDET = "im Probelauf nicht gesendet"
ART_TIPP = "Solche Dokumente künftig nie senden oder nur vorschlagen; eine Beigabe doch senden."
NUR_BEIGABE = "Nur für Zeilen „Beigabe“."
FIRMA_NUR_WENN = "Nur nötig, wenn eine Mail keiner Firma eindeutig zugeordnet werden kann."
FIRMA_TIPP = "Firma für die markierte Zeile wählen; die Antwort wird gemerkt."
SENDEN, OHNE_SENDEN, FERTIG = "Ausgewählte &senden", "Ohne Senden &bestätigen", "&Fertig"
LEER = "Noch keine Rechnungen gefunden – das ist bei einer neuen Einrichtung normal."
HINWEIS_ABSENDER = ("BelegBot prüft Mails von bekannten Anbietern und von Absendern, die Sie angelernt haben. Rechnungen "
                    "von neuen Absendern erscheinen, sobald Sie den Absender anlernen (Einstellungen › Absender).")
LERNEN_TIPP = "Immer senden: legt den Absender der markierten Zeile an (gilt ab dem nächsten Abruf)."
NICHT_TIPP = "Setzt nur dieses Dokument auf die Ausnahmeliste."
NIE_TIPP = "Setzt den Absender der markierten Zeile auf die Ausnahmeliste."
NUR_ABSENDER = "Zu dieser Zeile liegt kein Dokument vor. Bitte „Nie senden“ unter „Dieser Absender“ nutzen."
NICHTS_MARKIERT = "Bitte zuerst eine Zeile markieren."
LEER_GESENDET = "Keine neuen Rechnungen. Alles Gefundene ist schon gesendet, ausgenommen oder nur ein Vorschlag."
LEER_SONST = "Keine neuen Rechnungen zum Senden. Den Grund je Zeile zeigt die Spalte „Status“."
LEER_NICHTS = "Keine neuen Rechnungen gefunden."
STANDARD = (1140, 720)               # Fenstergröße beim Öffnen; auf kleinen Bildschirmen weniger (fenstergroesse)
NUR_DOKUMENT = "Nur für Vorschläge ohne Dokument. Hier bitte „Nicht senden“ unter „Dieses Dokument“ nutzen."


def _gilt_dem_absender(beleg: m.Beleg) -> bool:
    """Vorschlag ohne Dokument: die Ausnahmeliste sperrt hier den Absender, sonst nur das Dokument."""
    return beleg.kind == "vorschlag" and bool(sender_address(beleg.sender))


def _dateiname(beleg: m.Beleg) -> str:
    """Name wie in der Mail; der erzeugte Name (``filename``) steht nur im Tooltip (2t)."""
    return beleg.source_name or ("Mailtext" if beleg.kind == "mailtext" else beleg.filename)


def nicht_gesendet(belege: Sequence[m.Beleg], gesendet: Sequence[m.Beleg], conf: m.Config) -> List[m.ExclusionEntry]:
    """Einträge für die Ausnahmeliste: angezeigte, sendefähige Belege, die in diesem Probelauf nicht gesendet wurden.

    Einzelner Beleg (derselbe Schlüssel wie „Nie senden“), nie Absender oder Domain. Was ohnehin nicht gesendet
    würde (Vorschlag, Beigabe, Dublette, XML in PDF, früherer Versand ohne Ergebnis …), wird nicht eingetragen,
    ebenso nichts, was schon auf der Liste steht.
    """
    sent_ids = {b.id for b in gesendet}
    known = conf.excluded_keys()
    entries: List[m.ExclusionEntry] = []
    for beleg in belege:
        if beleg.id in sent_ids or beleg.status != m.NEU or not beleg.sendable or not beleg.key:
            continue
        if beleg.key in known:
            continue
        known.add(beleg.key)
        label = f"{NICHT_GESENDET} – {beleg.date} {beleg.sender} – {beleg.subject} – {beleg.filename}"
        entries.append(m.ExclusionEntry(key=beleg.key, label=label[:150], added=date.today().isoformat()))
    return entries


def hinweis_nicht_gesendet(parent, count: int):
    """Hinweis vor dem Abschluss mit Anzahl; Knöpfe „Fortfahren“ und „Zurück zur Vorschau“."""
    from PySide6.QtWidgets import QMessageBox
    satz, es = (("1 Beleg aus dem Probelauf wird nicht gesendet.", "ihn") if count == 1 else
                (f"{count} Belege aus dem Probelauf werden nicht gesendet.", "sie"))
    text = (f"{satz} BelegBot schickt {es} auch später nicht nach. Sie können {es} unter Einrichtung → "
            "Ausnahmen wieder freigeben.")
    box = QMessageBox(QMessageBox.Icon.Information, "BelegBot – Hinweis", text, parent=parent)
    describe(box, "Hinweis: Belege werden nicht gesendet", text, object_name="nicht_gesendet_hinweis")
    box.btn_weiter = describe(box.addButton("&Fortfahren", QMessageBox.ButtonRole.AcceptRole), "Fortfahren",
                              object_name="nicht_gesendet_fortfahren_button")
    box.btn_zurueck = describe(box.addButton("&Zurück zur Vorschau", QMessageBox.ButtonRole.RejectRole),
                               "Zurück zur Vorschau", object_name="nicht_gesendet_zurueck_button")
    box.setDefaultButton(box.btn_weiter)
    box.setEscapeButton(box.btn_zurueck)
    return box_gestalten(box)


def frage_nicht_gesendet(parent, count: int) -> bool:
    """True = „Fortfahren“, False = „Zurück zur Vorschau“ (oder Esc)."""
    box = hinweis_nicht_gesendet(parent, count)
    box.exec()
    return box.clickedButton() is box.btn_weiter


PDF_HINWEIS = "Diese PDF stammt aus einer E-Mail. Öffnen Sie sie nur, wenn Sie dem Absender vertrauen."
_pdf_hinweis_bestaetigt = False        # in diesem Programmlauf schon mit „Öffnen“ bestätigt


def hinweis_fremde_pdf(parent):
    """Hinweis vor dem ersten Öffnen einer unverändert übernommenen PDF aus einer Mail (2d-1)."""
    from PySide6.QtWidgets import QCheckBox
    box = QMessageBox(QMessageBox.Icon.Warning, "BelegBot – PDF aus einer E-Mail", PDF_HINWEIS, parent=parent)
    describe(box, "Hinweis: PDF aus einer E-Mail", PDF_HINWEIS, object_name="pdf_hinweis")
    # Mit Elternteil anlegen: setCheckBox übergibt den Besitz nicht, sonst löschen Qt und Python doppelt (Absturz)
    box.ck_nie_mehr = describe(QCheckBox("&Nicht mehr anzeigen", box), "Nicht mehr anzeigen",
                               "Diesen Hinweis künftig weglassen.", object_name="pdf_hinweis_aus_checkbox")
    box.setCheckBox(box.ck_nie_mehr)
    box.btn_oeffnen = describe(box.addButton("Ö&ffnen", QMessageBox.ButtonRole.AcceptRole), "PDF öffnen",
                               object_name="pdf_hinweis_oeffnen_button")
    box.btn_abbrechen = describe(box.addButton("&Abbrechen", QMessageBox.ButtonRole.RejectRole), "Abbrechen",
                                 object_name="pdf_hinweis_abbrechen_button")
    box.setDefaultButton(box.btn_abbrechen)
    box.setEscapeButton(box.btn_abbrechen)
    return box_gestalten(box)


def frage_fremde_pdf(parent) -> Tuple[bool, bool]:
    """(öffnen, nicht mehr anzeigen)."""
    box = hinweis_fremde_pdf(parent)
    box.exec()
    return box.clickedButton() is box.btn_oeffnen, box.ck_nie_mehr.isChecked()


UNBESTAETIGT = "Dieser Absender ist nicht bestätigt. Trotzdem an DATEV senden?"


INHALT_UNKLAR = "Dieses Dokument ist nicht eindeutig eine Rechnung. Trotzdem an DATEV senden?"


def _rueckfrage(parent, beleg: m.Beleg, titel: str, frage: str, name: str) -> QMessageBox:
    box = QMessageBox(QMessageBox.Icon.Warning, f"BelegBot – {titel}", frage, parent=parent)
    box.setTextFormat(Qt.TextFormat.PlainText)                  # enthält Text aus fremden Mails
    angaben = f"{beleg.sender}\n{beleg.subject}\n{beleg.filename}" + (f"\n\n{beleg.detail}" if beleg.detail else "")
    box.setInformativeText(angaben)
    describe(box, f"Rückfrage: {titel}", f"{frage} {angaben}", object_name=f"{name}_frage")
    box.btn_ja = describe(box.addButton("&Ja", QMessageBox.ButtonRole.YesRole), "Ja, trotzdem senden",
                          object_name=f"{name}_ja_button")
    box.btn_nein = describe(box.addButton("&Nein", QMessageBox.ButtonRole.NoRole), "Nein, nicht senden",
                            object_name=f"{name}_nein_button")
    box.setDefaultButton(box.btn_nein)
    box.setEscapeButton(box.btn_nein)
    return box_gestalten(box)


def rueckfrage_unbestaetigt(parent, beleg: m.Beleg) -> QMessageBox:
    """Rückfrage vor dem Senden eines Belegs, dessen Absender die Echtheitsprüfung nicht bestanden hat (2d-1)."""
    return _rueckfrage(parent, beleg, "Absender nicht bestätigt", UNBESTAETIGT, "unbestaetigt")


def rueckfrage_inhalt(parent, beleg: m.Beleg) -> QMessageBox:
    """Rückfrage vor dem Senden eines Dokuments, das nicht eindeutig eine Rechnung ist (2l)."""
    return _rueckfrage(parent, beleg, "Keine eindeutige Rechnung", INHALT_UNKLAR, "inhalt")


def frage_unbestaetigt(parent, beleg: m.Beleg) -> bool:
    box = rueckfrage_unbestaetigt(parent, beleg)
    box.exec()
    return box.clickedButton() is box.btn_ja


def frage_inhalt(parent, beleg: m.Beleg) -> bool:
    box = rueckfrage_inhalt(parent, beleg)
    box.exec()
    return box.clickedButton() is box.btn_ja


def _firma_fehlt(beleg: m.Beleg) -> bool:
    return beleg.status == m.FIRMA_OFFEN or (beleg.status == m.VORSCHLAG and bool(beleg.path) and not beleg.firma_id)


def _choose_firma(parent, firmen, beleg) -> Optional[Tuple[str, bool]]:
    """Auswahl einer Firma für eine nicht eindeutige Mail; (Firma-ID, für den Absender merken) oder None."""
    from PySide6.QtWidgets import QCheckBox, QComboBox, QDialogButtonBox
    dialog = QDialog(parent)
    dialog.setWindowTitle("Firma zuordnen")
    layout, fuss = dialog_aufbau(dialog)
    fenstergroesse(dialog, 520, 280)
    label = QLabel(f"Zu welcher Firma gehört diese Rechnung?\n{beleg.sender} – {beleg.subject}")
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    layout.addWidget(label)
    combo = describe(QComboBox(), "Firma", "Firma, an deren DATEV-Bestand der Beleg geht.",
                     object_name="firma_choice_combo")
    for firma in firmen:
        combo.addItem(firma.name, firma.id)
    label.setBuddy(combo)
    layout.addWidget(combo)
    remember = describe(QCheckBox("Für alle Mails dieses &Absenders merken"), "Für den Absender merken",
                        "Ohne Häkchen gilt die Antwort nur für diese Mail.", object_name="firma_choice_remember")
    layout.addWidget(remember)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    describe(buttons.button(QDialogButtonBox.StandardButton.Ok), "Firma übernehmen", object_name="firma_choice_ok")
    describe(buttons.button(QDialogButtonBox.StandardButton.Cancel), "Abbrechen",
             object_name="firma_choice_cancel").setText("Abbrechen")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addStretch()
    fuss.addWidget(buttons)
    knopf_arten(dialog, buttons.button(QDialogButtonBox.StandardButton.Ok))
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return combo.currentData(), remember.isChecked()


def _open_file(path: str) -> bool:
    return QDesktopServices.openUrl(QUrl.fromLocalFile(path))


class _KnopfGruppen(QWidget):
    """Knopfgruppen nebeneinander (2u): alle Knöpfe in einer Reihe, wenn die Breite reicht, sonst je Gruppe umbrechend.
    ``gruppen``: (Titel, Spalten beim Umbruch, Knöpfe)."""

    def __init__(self, gruppen):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        reihe = QHBoxLayout(self)
        reihe.setContentsMargins(0, 0, 0, 0)
        reihe.setSpacing(8)
        self.gruppen, self._stand, self._schmal = [], None, 0
        for titel, spalten, knoepfe in gruppen:
            kasten = rolle(describe(QGroupBox(titel), titel), "knopfgruppe")
            raster = QGridLayout(kasten)
            raster.setContentsMargins(0, 0, 0, 0)
            raster.setSpacing(6)
            self.gruppen.append((raster, spalten, knoepfe))
            reihe.addWidget(kasten)
        reihe.addStretch()
        self._legen(True)

    def _legen(self, umbruch: bool) -> int:
        """Knöpfe setzen; Rückgabe: so breit muss die Reihe mindestens sein."""
        for raster, spalten, knoepfe in self.gruppen:
            for i, knopf in enumerate(knoepfe):
                raster.removeWidget(knopf)
                raster.addWidget(knopf, *(divmod(i, spalten) if umbruch else (0, i)))
            raster.invalidate()
            raster.parentWidget().updateGeometry()         # sonst rechnet die Reihe mit der alten, gemerkten Breite
        self.layout().invalidate()
        return self.layout().minimumSize().width()

    def _anpassen(self) -> None:
        stand = (self.width(), [(k.isHidden(), k.minimumWidth()) for _r, _s, knoepfe in self.gruppen for k in knoepfe])
        if stand == self._stand:
            return
        self._stand = stand
        self._schmal = self._legen(True)
        if self._legen(False) > self.width():
            self._legen(True)
        self.updateGeometry()

    def minimumSizeHint(self) -> QSize:  # noqa: N802 – Qt-Name; das Fenster darf bis zur umbrochenen Breite schrumpfen
        return QSize(self._schmal, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:  # noqa: N802 – Qt-Name
        super().resizeEvent(event)
        self._anpassen()

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.LayoutRequest:      # Knopf ein- oder ausgeblendet, Beschriftung geändert
            self._anpassen()
        return super().event(event)


class DryRunDialog(QDialog):
    def __init__(self, belege: List[m.Beleg], conf: m.Config, first_run: bool = False, parent=None,
                 opener: Callable[[str], bool] = _open_file,
                 profile_editor: Optional[Callable[[m.InvoiceProfile], Optional[m.InvoiceProfile]]] = None,
                 words: Sequence[str] = (), firma_chooser: Optional[Callable] = None,
                 meldung: Optional[Callable[[str], None]] = None, stichwort_frage: Callable = frage_stichwort,
                 schon_gesendet: bool = False):
        super().__init__(parent)
        self.schon_gesendet = schon_gesendet              # laut Versandprotokoll: bestimmt den Satz ohne neue Belege
        self.meldung = meldung or (lambda text: hinweis_zeigen(self, "BelegBot – nie senden", text))
        self.stichwort_frage = stichwort_frage
        self.removed_exclusions: List[str] = []           # „Von der Ausnahmeliste nehmen“: Schlüssel zum Löschen
        self.belege = belege
        self.conf = conf
        self.mehrere_firmen = len(conf.firmen) > 1
        self.opener = opener
        self.einstellungen_geaendert = False              # „Nicht mehr anzeigen“ gewählt: Aufrufer speichert
        self.profile_editor = profile_editor or self._default_profile_editor
        self.firma_chooser = firma_chooser or (lambda beleg: _choose_firma(self, self.conf.firmen, beleg))
        self.words = list(words)
        self.new_exclusions: List[m.ExclusionEntry] = []
        self.new_profiles: List[m.InvoiceProfile] = []
        self.new_zuordnungen: List[Tuple[m.Beleg, str, bool]] = []   # (Beleg, Firma-ID, für Absender merken)
        self.setWindowTitle("Probelauf – bitte prüfen")
        describe(self, "Probelauf", "Liste der gefundenen Belege. Gesendet wird nur, was angehakt ist.",
                 object_name="dry_run_dialog")
        fenstergroesse(self, *STANDARD)
        layout, unten = dialog_aufbau(self)
        layout.setContentsMargins(theme.RAND_DIALOG, 8, theme.RAND_DIALOG, 8)      # knapp: der Platz gehört der Liste
        layout.setSpacing(6)

        oben = QHBoxLayout()
        layout.addLayout(oben)
        intro = QLabel(
            "<b>Erster Lauf:</b> Bitte prüfen Sie jede Zeile. Gesendet wird nur, was angehakt ist."
            if first_run else "Gesendet wird nur, was angehakt ist. Mit der Vorschau sehen Sie das PDF.")
        intro.setObjectName("dry_run_intro_label")
        intro.setWordWrap(True)
        oben.addWidget(intro, 1)
        from belegbot.stichtag import hinweis_probelauf
        self.lbl_stichtag = describe(QLabel(hinweis_probelauf(conf, [b.firma_id for b in belege])),
                                     "Hinweis zum Stichtag", object_name="dry_run_stichtag_label")
        self.lbl_stichtag.setWordWrap(True)
        self.lbl_stichtag.setProperty("rolle", "hinweis")
        layout.addWidget(self.lbl_stichtag)
        manual = [b for b in belege if b.status == m.MANUELL]
        self.btn_hinweise = describe(QPushButton(), "Hinweise", object_name="dry_run_hinweise_button")
        self.btn_hinweise.setCheckable(True)
        self.btn_hinweise.toggled.connect(lambda an: self._zeige_hinweise(an, len(manual)))
        oben.addWidget(self.btn_hinweise)
        innen = QWidget()                                  # aufklappbar und rollbar: nimmt der Liste sonst den Platz (2u)
        hinweise = QVBoxLayout(innen)
        hinweise.setContentsMargins(0, 0, 0, 0)
        self.hinweise = describe(QScrollArea(), "Hinweise", object_name="dry_run_hinweise")
        self.hinweise.setWidgetResizable(True)
        self.hinweise.setFrameShape(QFrame.Shape.NoFrame)
        self.hinweise.setWidget(innen)
        layout.addWidget(self.hinweise)
        self.lbl_absender = describe(QLabel(HINWEIS_ABSENDER), "Hinweis zu neuen Absendern",
                                     object_name="dry_run_absender_hinweis_label")
        self.lbl_absender.setWordWrap(True)
        self.lbl_absender.setProperty("rolle", "hinweis")
        hinweise.addWidget(self.lbl_absender)
        self.lbl_leer = describe(QLabel(LEER), "Keine neuen Rechnungen", object_name="dry_run_leer_label")
        self.lbl_leer.setWordWrap(True)
        self.lbl_leer.hide()
        layout.addWidget(self.lbl_leer)

        self.table = AccessibleTable(len(belege), len(COLUMNS), self, on_activate=self.preview_row)
        describe(self.table, "Gefundene Belege",
                 "Leertaste: Häkchen setzen oder entfernen. Eingabetaste: PDF-Vorschau.",
                 object_name="dry_run_table")
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setWordWrap(False)      # einzeilig, am Ende gekürzt („Shop <rechnung@…“), nie nur „Shop …“
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.lbl_erklaerung = describe(QLabel(ERKLAERUNG_LEER), "Erklärung zur markierten Zeile",
                                       object_name="dry_run_detail_label")
        self.lbl_erklaerung.setWordWrap(True)
        self.lbl_erklaerung.setTextFormat(Qt.TextFormat.PlainText)      # enthält Text aus fremden Mails
        self._fill()
        self.table.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self.table, 1)
        zeile = QHBoxLayout()
        zeile.addWidget(self.lbl_erklaerung, 1)
        layout.addLayout(zeile)

        self.btn_preview = describe(QPushButton("&Vorschau"), "PDF-Vorschau", "Öffnet das PDF der markierten Zeile.",
                                    object_name="dry_run_preview_button")
        self.btn_preview.clicked.connect(lambda: self.preview_row(self.table.currentRow()))
        self.btn_never = describe(QPushButton("Ni&cht senden"), "Dieses Dokument nicht senden", NICHT_TIPP,
                                  object_name="dry_run_never_button")
        self.btn_never_sender = describe(QPushButton("&Nie senden"), "Diesen Absender nie senden", NIE_TIPP,
                                         object_name="dry_run_never_sender_button")
        for button in (self.btn_never, self.btn_never_sender):
            button.clicked.connect(lambda: self.exclude_row(self.table.currentRow()))
        self.btn_learn = describe(QPushButton("Als Rechnungsabsender an&lernen"), "Als Rechnungsabsender anlernen",
                                  LERNEN_TIPP, object_name="dry_run_learn_button")
        self.btn_learn.clicked.connect(lambda: self.learn_row(self.table.currentRow()))
        self.btn_firma = describe(QPushButton("&Firma zuordnen …"), "Firma zuordnen",
                                  "Für Zeilen „Firma nicht eindeutig“: Firma wählen; die Antwort wird gemerkt.",
                                  object_name="dry_run_firma_button")
        self.btn_firma.clicked.connect(lambda: self.assign_firma_row(self.table.currentRow()))
        self.btn_firma.setHidden(not self.mehrere_firmen)
        self.btn_unexclude = describe(QPushButton("Von der Ausnahmeliste n&ehmen"), "Von der Ausnahmeliste nehmen",
                                      AUFHEBEN_TIPP, object_name="dry_run_unexclude_button")
        self.btn_unexclude.clicked.connect(lambda: self.unexclude_row(self.table.currentRow()))
        self.btn_art = describe(QPushButton("&Dokumentart"), "Dokumentart", ART_TIPP, object_name="dry_run_art_button")
        self.menu_art = QMenu(self.btn_art)
        self.menu_art.setToolTipsVisible(True)
        self.menu_art.aboutToShow.connect(lambda: self._fill_art_menu(self.menu_art, self.table.currentRow()))
        self.btn_art.setMenu(self.menu_art)
        self.table.currentCellChanged.connect(lambda *_: self._update_actions())
        self.btn_all = describe(QPushButton("&Alle auswählen"), "Alle auswählen",
                                "Hakt alle Belege an, außer Vorschlägen. Vorschläge bitte einzeln prüfen und anhaken.",
                                object_name="dry_run_all_button")
        self.btn_all.clicked.connect(lambda: self._set_all(True))
        self.btn_none = describe(QPushButton("&Keine auswählen"), "Keine auswählen",
                                 object_name="dry_run_none_button")
        self.btn_none.clicked.connect(lambda: self._set_all(False))
        self.btn_send = describe(QPushButton(SENDEN), "Ausgewählte Belege senden",
                                 "Sendet die angehakten Belege an die Zieladressen.", object_name="dry_run_send_button")
        self.btn_send.clicked.connect(self.accept)
        self.btn_cancel = describe(QPushButton("Abbrechen"), "Abbrechen", "Nichts senden.",
                                   object_name="dry_run_cancel_button")
        self.btn_cancel.clicked.connect(self.reject)
        zeile.addWidget(self.btn_firma)    # neben der Erklärung: alle sechs in einer Reihe sind bei 125 % zu breit
        # Aktionen der Zeile, nach Dokument und Absender getrennt (2t)
        layout.addWidget(_KnopfGruppen((
            ("Dieses Dokument", 2, (self.btn_preview, self.btn_never, self.btn_art, self.btn_unexclude)),
            ("Dieser Absender", 1, (self.btn_learn, self.btn_never_sender)))))
        for button in (self.btn_all, self.btn_none):     # Fuß: passt auch bei 125/150 % Skalierung in die Breite
            unten.addWidget(button)
        self.lbl_summary = rolle(QLabel(""), "hinweis")
        self.lbl_summary.setObjectName("dry_run_summary_label")
        self.lbl_summary.setWordWrap(True)
        unten.addWidget(self.lbl_summary, 1)
        unten.addWidget(self.btn_send)
        unten.addWidget(self.btn_cancel)
        knopf_arten(self, self.btn_send)

        if manual:
            label = QLabel("&Bitte manuell in DATEV hochladen (XML-Rechnungen, alte Office-Formate):")
            self.manual_list = QListWidget()
            describe(self.manual_list, "Bitte manuell hochladen", object_name="dry_run_manual_list")
            label.setBuddy(self.manual_list)
            for b in manual:
                self.manual_list.addItem(f"{b.date}  {b.sender}  –  {b.source_name}")
            self.manual_list.setMaximumHeight(90)
            hinweise.insertWidget(0, label)
            hinweise.insertWidget(1, self.manual_list)
        if any(b.kind == "mailtext" for b in belege):
            from belegbot.ui.dialogs import portal_hinweis
            hint = QLabel("Hinweis zu umgewandelten Mailtexten: " + portal_hinweis())
            hint.setWordWrap(True)
            hint.setObjectName("dry_run_portal_hint_label")
            describe(rolle(hint, "hinweis"), "Hinweis zu Anbieter-Portalen")
            hinweise.addWidget(hint)
        hinweise.addStretch()
        self.btn_hinweise.setChecked(not belege)           # leere Liste: Platz ist da, und hier steht, warum
        self._zeige_hinweise(not belege, len(manual))
        self._update_summary()
        if belege:                                         # Grund unter der Liste immer zu einer markierten Zeile (2u)
            self.table.selectRow(0)
            self.table.setFocus()

    def _zeige_hinweise(self, an: bool, manuell: int) -> None:
        self.table.setMinimumHeight(60 if an else 92)      # vor dem Einblenden, sonst wächst das Fenster (150 %, 1366×768)
        self.hinweise.setVisible(an)
        self.hinweise.setMinimumHeight(30)                 # kleines Fenster: schrumpft und rollt, statt es zu vergrößern
        self.hinweise.setMaximumHeight(190 if manuell else 90 if any(b.kind == "mailtext" for b in self.belege) else 44)
        zusatz = f" ({anzahl(manuell, 'Beleg', 'Belege')} manuell hochladen)" if manuell else ""
        self.btn_hinweise.setText("Hinweise ausblenden" if an else f"Hinweise anzeigen{zusatz}")
        knopf_anpassen(self.btn_hinweise)
        self.btn_hinweise.setAccessibleName(self.btn_hinweise.text())

    def _leer_satz(self) -> str:
        """Satz ohne sendbare Belege: neue Einrichtung, alles erledigt oder noch etwas zu tun (2u)."""
        stati = {b.status for b in self.belege}
        if not self.schon_gesendet and not stati & {m.DUBLETTE, m.GESENDET}:
            return LEER
        if not stati:
            return LEER_NICHTS
        return LEER_GESENDET if stati <= {m.DUBLETTE, m.GESENDET, m.AUSGESCHLOSSEN, m.VORSCHLAG} else LEER_SONST

    def _account_name(self, account_id: str) -> str:
        account = self.conf.account(account_id)
        return account.name if account else ""

    def _firma_name(self, firma_id: str) -> str:
        firma = self.conf.firma(firma_id)
        return firma.name if firma else "– offen –"

    def assign_firma_row(self, row: int) -> None:
        """Firma für eine nicht eindeutige Zeile wählen; alle Belege derselben Mail folgen der Antwort."""
        if not (0 <= row < len(self.belege)) or not _firma_fehlt(self.belege[row]):
            return
        beleg = self.belege[row]
        choice = self.firma_chooser(beleg)
        if not choice:
            return
        firma_id, for_sender = choice
        self.new_zuordnungen.append((beleg, firma_id, for_sender))
        for other in self.belege:
            if _firma_fehlt(other) and (other is beleg or (beleg.message_id_hash and
                                                           other.message_id_hash == beleg.message_id_hash)):
                other.firma_id = firma_id
                if other.status == m.VORSCHLAG:          # bleibt Vorschlag, lässt sich jetzt aber anhaken
                    continue
                other.status, other.selected = m.NEU, True
                other.detail = f"Firma gewählt: {self._firma_name(firma_id)}"
        self._fill()
        self._update_summary()

    def _belegtyp_name(self, belegtyp_id: str) -> str:
        belegtyp = self.conf.belegtyp(belegtyp_id)
        return belegtyp.name if belegtyp else belegtyp_id

    def _fill(self) -> None:
        self.table.blockSignals(True)
        for row, beleg in enumerate(self.belege):
            check = QTableWidgetItem()
            if beleg.sendable:
                check.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
                check.setCheckState(Qt.CheckState.Checked if beleg.selected else Qt.CheckState.Unchecked)
            else:
                check.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                check.setText("–")
            check.setData(Qt.ItemDataRole.AccessibleTextRole, "angehakt" if beleg.selected and beleg.sendable
                          else "nicht senden")
            self.table.setItem(row, 0, check)
            values = [m.STATUS_KURZ.get(beleg.status, beleg.status),
                      beleg.date, beleg.sender, beleg.subject,
                      _dateiname(beleg),
                      self._belegtyp_name(beleg.belegtyp_id), self._account_name(beleg.account_id),
                      self._firma_name(beleg.firma_id)]
            grau = QBrush(QColor(theme.farben()["leise"]))           # aktives Farbschema, lesbarer Kontrast
            for col, value in enumerate(values, start=1):
                item = QTableWidgetItem(value)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                tipp = self.erklaerung(row) if col == 1 else value
                if col == 5 and beleg.filename and beleg.filename != value:
                    tipp = f"{value}\nName beim Senden: {beleg.filename}"
                item.setToolTip(klartext_tipp(tipp))
                if beleg.status in (m.DATEV, m.BEIGABE):    # wird nicht gesendet: grau
                    item.setForeground(grau)
                self.table.setItem(row, col, item)
        self.table.blockSignals(False)
        self.table.resizeColumnsToContents()
        for col, breite in SPALTE_MAX.items():
            self.table.setColumnWidth(col, min(self.table.columnWidth(col), breite))
        self._zeige_erklaerung()

    def erklaerung(self, row: int) -> str:
        """Lange Erklärung zum Status einer Zeile (Tooltip der Statusspalte und Zeile unter der Tabelle)."""
        beleg = self.belege[row]
        lang = m.STATUS_TEXT.get(beleg.status, beleg.status)
        return lang + (f" ({beleg.detail})" if beleg.detail and beleg.detail != lang else "")

    def _zeige_erklaerung(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self.belege) and self.belege[row].status == m.DATEV:
            text = m.STATUS_TEXT[m.DATEV] + "."                      # ohne Doppelung (2k)
        elif 0 <= row < len(self.belege) and self.belege[row].status in (m.BEIGABE, m.VORSCHLAG):
            text = self.erklaerung(row)
        elif 0 <= row < len(self.belege):
            text = f"{m.STATUS_KURZ.get(self.belege[row].status, self.belege[row].status)}: {self.erklaerung(row)}"
        else:
            text = ERKLAERUNG_LEER
        self.lbl_erklaerung.setText(text)
        self.lbl_erklaerung.setAccessibleDescription(text)

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() == 0 and 0 <= item.row() < len(self.belege):
            self.belege[item.row()].selected = item.checkState() == Qt.CheckState.Checked
            self._update_summary()

    def accept(self) -> None:
        """„Senden“: je angehaktem, nicht bestätigtem Beleg einmal nachfragen; bei „Nein“ zurück zur Liste."""
        abgelehnt = False
        for row, beleg in enumerate(self.belege):
            if not (beleg.selected and beleg.sendable and beleg.nur_von_hand) or beleg.von_hand:
                continue
            # Eine Frage je Beleg; die zum Absender nennt den Zweifel am Inhalt mit (``detail``)
            frage = frage_unbestaetigt if beleg.unbestaetigt else frage_inhalt if beleg.inhalt_unklar else None
            if frage and not frage(self, beleg):
                self.table.item(row, 0).setCheckState(Qt.CheckState.Unchecked)
                abgelehnt = True
            else:
                beleg.von_hand = True
        if not abgelehnt:
            super().accept()

    def _set_all(self, checked: bool) -> None:
        for row, beleg in enumerate(self.belege):
            if beleg.sendable and not (checked and beleg.nur_von_hand):      # Vorschläge nur einzeln anhaken
                self.table.item(row, 0).setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)

    def _update_summary(self) -> None:
        count = len(self.selected_belege())
        self.lbl_summary.setText(f"{anzahl(count, 'Beleg', 'Belege')} zum Senden ausgewählt, {anzahl(len(self.belege), 'Zeile', 'Zeilen')} "
                                  "insgesamt.")
        # Hauptknopf immer aktiv (2k): ohne Haken „Ohne Senden bestätigen“, ohne Sendbares „Fertig“
        sendbar = any(b.sendable for b in self.belege)
        text, name = ((SENDEN, "Ausgewählte Belege senden") if count else
                      (OHNE_SENDEN, "Probelauf ohne Senden bestätigen") if sendbar else (FERTIG, "Fertig"))
        self.btn_send.setEnabled(True)
        self.btn_send.setText(text)
        knopf_anpassen(self.btn_send)          # Breite zum neuen Text, auch vor dem ersten Anzeigen
        self.btn_send.setAccessibleName(name)
        self.lbl_leer.setText(self._leer_satz())
        self.lbl_leer.setAccessibleDescription(self.lbl_leer.text())
        self.lbl_leer.setHidden(sendbar)
        self._update_actions()

    def row_hints(self, row: int) -> Dict[str, Optional[str]]:
        """Je Zeilenaktion: None = bewirkt etwas, sonst der Hinweis, warum sie hier gesperrt ist."""
        if not (0 <= row < len(self.belege)):
            return dict.fromkeys(("vorschau", "anlernen", "firma", "nie", "aufheben"),
                                 NICHTS_MARKIERT)
        beleg = self.belege[row]
        aufheben = None if beleg.status == m.AUSGESCHLOSSEN else "Diese Zeile steht nicht auf der Ausnahmeliste."
        if beleg.status == m.DATEV:              # alles gesperrt, auch wenn sie auf der Ausnahmeliste steht (2k)
            return {"vorschau": "Für diese Zeile gibt es keine PDF-Datei.", "anlernen": datev_sperre.MELDUNG,
                    "firma": FIRMA_NUR_WENN, "nie": "DATEV-Mitteilungen sendet BelegBot ohnehin nie.",
                    "aufheben": "DATEV-Mitteilungen sendet BelegBot nie, auch ohne Ausnahmeliste."}
        if beleg.key and beleg.status != m.AUSGESCHLOSSEN:
            nie = None
        elif beleg.status == m.AUSGESCHLOSSEN:
            nie = "Dieser Beleg steht schon auf der Ausnahmeliste."
        else:
            nie = "Für diese Zeile ist kein Eintrag auf der Ausnahmeliste möglich."
        return {"vorschau": None if beleg.path and Path(beleg.path).is_file() else
                "Für diese Zeile gibt es keine PDF-Datei.",
                "anlernen": datev_sperre.anlernen_verboten([anlern_absender(sender_address(beleg.sender))])
                or (None if domain_of(sender_address(beleg.sender)) else
                    "Der Absender hat keine erkennbare Mail-Adresse."),
                "firma": None if _firma_fehlt(beleg) else FIRMA_NUR_WENN,
                "nie": nie, "aufheben": aufheben}

    def _update_actions(self) -> None:
        row = self.table.currentRow()
        hints = self.row_hints(row)
        markiert = 0 <= row < len(self.belege)
        datev = markiert and self.belege[row].status == m.DATEV
        absender = markiert and _gilt_dem_absender(self.belege[row])
        for button, key, tipp, gesperrt in (
                (self.btn_preview, "vorschau", "Öffnet das PDF der markierten Zeile.", ""),
                (self.btn_learn, "anlernen", LERNEN_TIPP, ""),
                (self.btn_never, "nie", NICHT_TIPP, NUR_ABSENDER if absender else ""),
                (self.btn_never_sender, "nie", NIE_TIPP, NUR_DOKUMENT if markiert and not absender else "")):
            # DATEV-Zeile und der jeweils andere „senden“-Knopf: sichtbar gesperrt, Grund im Tooltip (2k, 2t)
            grund = hints[key] if datev or not markiert else gesperrt
            self._sperren(button, grund, tipp)
        art = list(self.art_hints(row).values())           # gesperrt, wenn kein Eintrag des Menüs etwas bewirkt
        self._sperren(self.btn_art, None if None in art else art[0], ART_TIPP)
        self._sperren(self.btn_firma, hints["firma"], FIRMA_TIPP)
        auf_liste = datev and self.belege[row].key in self.conf.excluded_keys()
        self.btn_unexclude.setHidden(not (auf_liste or any(b.status == m.AUSGESCHLOSSEN for b in self.belege)))
        self._sperren(self.btn_unexclude, hints["aufheben"], AUFHEBEN_TIPP)
        self._zeige_erklaerung()

    @staticmethod
    def _sperren(button: QPushButton, grund: Optional[str], tipp: str) -> None:
        """Mit ``grund`` gesperrt; er steht im Tooltip und für Screenreader in der Beschreibung (2u)."""
        button.setEnabled(not grund)
        button.setToolTip(grund or tipp)
        button.setAccessibleDescription(grund or tipp)

    def preview_row(self, row: int) -> None:
        if 0 <= row < len(self.belege) and self.belege[row].path and Path(self.belege[row].path).is_file():
            # Nur „anhang“ ist eine fremde PDF; alle anderen hat BelegBot selbst erzeugt
            if self.belege[row].kind == "anhang" and not self._fremde_pdf_erlaubt():
                return
            self.opener(self.belege[row].path)

    def _fremde_pdf_erlaubt(self) -> bool:
        global _pdf_hinweis_bestaetigt
        if self.conf.settings.pdf_hinweis_aus or _pdf_hinweis_bestaetigt:
            return True
        oeffnen, nie_mehr = frage_fremde_pdf(self)
        if oeffnen:
            _pdf_hinweis_bestaetigt = True
            if nie_mehr:
                self.conf.settings.pdf_hinweis_aus = self.einstellungen_geaendert = True
        return oeffnen

    def exclude_row(self, row: int) -> None:
        """„Nicht senden“: Beleg auf die Ausnahmeliste; „Nie senden“ (Vorschlag ohne Dokument): der ganze Absender."""
        if not (0 <= row < len(self.belege)):
            return
        beleg = self.belege[row]
        if not beleg.key or beleg.status in (m.AUSGESCHLOSSEN, m.DATEV):
            return
        key, label = beleg.key, f"{beleg.date} {beleg.sender} – {beleg.subject}"
        if _gilt_dem_absender(beleg):
            key, label = f"absender:{sender_address(beleg.sender)}", f"Absender {sender_address(beleg.sender)}"
        self.new_exclusions.append(m.ExclusionEntry(key=key, label=label[:150], added=date.today().isoformat()))
        beleg.status, beleg.selected = m.AUSGESCHLOSSEN, False
        self._fill()
        self._update_summary()

    def unexclude_row(self, row: int) -> None:
        """„Von der Ausnahmeliste nehmen“: alle Einträge, die diese Zeile sperren (Beleg, Mail, Absender)."""
        if not (0 <= row < len(self.belege)) or self.belege[row].status != m.AUSGESCHLOSSEN:
            return
        beleg = self.belege[row]
        keys = {k for k in [beleg.key, f"mail:{beleg.message_id_hash}" if beleg.message_id_hash else ""]
                + sender_exclusion_keys(beleg.sender) if k}
        self.removed_exclusions.extend(k for k in keys if k not in self.removed_exclusions)
        self.new_exclusions = [e for e in self.new_exclusions if e.key not in keys]
        beleg.status, beleg.selected, beleg.detail = m.VORSCHLAG, False, AUFGEHOBEN
        self._fill()
        self._update_summary()

    def learn_row(self, row: int) -> None:
        """„Immer senden“ / „Als Rechnungsabsender anlernen“: Profil für die Domain (Mail-Anbieter: Adresse) vorschlagen."""
        if not (0 <= row < len(self.belege)):
            return
        beleg = self.belege[row]
        adresse = sender_address(beleg.sender)
        absender = anlern_absender(adresse)
        if beleg.status == m.DATEV or datev_sperre.anlernen_verboten([absender]):
            self.meldung(datev_sperre.MELDUNG)      # fest: nie ein Profil für DATEV (Schleife)
            return
        if not absender:
            return
        words = invoice_words_in(beleg.subject, self.words) or self.words[:3]
        profile = self.profile_editor(suggest_profile(absender, beleg.account_id, words, adresse=adresse))
        if profile:
            self.new_profiles.append(profile)
            beleg.detail = f"Profil „{profile.name}“ angelegt – gilt ab dem nächsten Abruf"
            self._fill()

    def _default_profile_editor(self, profile: m.InvoiceProfile) -> Optional[m.InvoiceProfile]:
        from belegbot.ui.dialogs import edit_profile
        return edit_profile(profile, self.conf.accounts, self.conf.belegtypen, self, firmen=self.conf.firmen)

    def build_menu(self, row: int) -> QMenu:
        """Kontextmenü; was in dieser Zeile nichts bewirken würde, ist gesperrt (mit Hinweis), nie wirkungslos."""
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        hints = self.row_hints(row)
        nie = ("Diesen Absender &nie senden" if 0 <= row < len(self.belege) and _gilt_dem_absender(self.belege[row])
               else "Dieses Dokument ni&cht senden")
        for key, text, handler in (("vorschau", "&Vorschau", self.preview_row),
                                   ("anlernen", "Als Rechnungsabsender an&lernen", self.learn_row),
                                   ("firma", "&Firma zuordnen …", self.assign_firma_row),
                                   ("nie", nie, self.exclude_row),
                                   ("aufheben", "Von der Ausnahmeliste n&ehmen", self.unexclude_row)):
            if (key == "firma" and not self.mehrere_firmen) or (key == "aufheben" and hints[key]):
                continue
            action = QAction(text, menu)
            action.setData(key)
            action.setEnabled(hints[key] is None)
            if hints[key]:
                action.setToolTip(hints[key])
                action.setStatusTip(hints[key])
            action.triggered.connect(lambda _checked=False, h=handler: h(row))
            menu.addAction(action)
        menu.addSeparator()
        self._fill_art_menu(menu, row, leeren=False)
        return menu

    # ---------- Dokumentart: eigene Stichwörter und „Doch senden“ (2l) ----------
    def art_hints(self, row: int) -> Dict[str, Optional[str]]:
        """Wie ``row_hints``: None = bewirkt etwas, sonst der Hinweis."""
        tasten = ("lernen_nie", "lernen_vorschlag", "doch_senden", "stichwort_frei")
        if not (0 <= row < len(self.belege)):
            return dict.fromkeys(tasten, NICHTS_MARKIERT)
        beleg = self.belege[row]
        if beleg.status == m.DATEV:
            return dict.fromkeys(tasten, "DATEV-Mitteilungen sendet BelegBot ohnehin nie.")
        dokument = None if beleg.kind != "vorschlag" else "Für diese Zeile liegt kein Dokument vor."
        if beleg.status != m.BEIGABE:
            return {"lernen_nie": dokument, "lernen_vorschlag": dokument, "doch_senden": NUR_BEIGABE,
                    "stichwort_frei": NUR_BEIGABE}
        gesperrt = is_excluded(beleg.key, beleg.message_id_hash, self.conf.excluded_keys(), sender=beleg.sender)
        return {"lernen_nie": f"„{beleg.stichwort_eigen}“ steht schon auf Ihrer Liste." if beleg.stichwort_eigen else None,
                "lernen_vorschlag": None,
                "doch_senden": "Dieser Beleg steht auf der Ausnahmeliste." if gesperrt else
                None if beleg.path and Path(beleg.path).is_file() else "Für diese Zeile gibt es keine PDF-Datei.",
                "stichwort_frei": None if beleg.stichwort_eigen or beleg.stichwort_fest else
                "Diese Beigabe beruht nicht auf einem Stichwort."}

    def _fill_art_menu(self, menu: QMenu, row: int, leeren: bool = True) -> None:
        if leeren:
            menu.clear()
        hints = self.art_hints(row)
        for key, text, handler in (
                ("lernen_nie", "Solche Dokumente künftig nie senden …", lambda: self.learn_word_row(row, m.LISTE_NIE)),
                ("lernen_vorschlag", "Solche Dokumente künftig nur vorschlagen …",
                 lambda: self.learn_word_row(row, m.LISTE_VORSCHLAG)),
                ("doch_senden", "Doch senden (einmalig)", lambda: self.send_anyway_row(row)),
                ("stichwort_frei", "Dieses Stichwort nicht mehr ausschließen", lambda: self.release_word_row(row))):
            action = QAction(text, menu)
            action.setData(key)
            action.setEnabled(hints[key] is None)
            action.setToolTip(hints[key] or text)
            action.triggered.connect(lambda _checked=False, h=handler: h())
            menu.addAction(action)

    def _listen_geaendert(self, listen: List[m.ListenEintrag]) -> None:
        self.conf.listen = listen
        self.einstellungen_geaendert = True              # Aufrufer speichert, auch wenn danach abgebrochen wird

    def _treffer(self, eintrag: m.ListenEintrag, beleg: m.Beleg) -> bool:
        return beleg.status in (m.NEU, m.VORSCHLAG, m.BEIGABE) and beleg.kind != "vorschlag" and bool(
            belegart.listen_treffer([eintrag], beleg.firma_id, beleg.source_name or beleg.subject,
                                    belegart.Einordnung(belegart.RECHNUNG, titel=beleg.titel)))

    def learn_word_row(self, row: int, liste: str) -> None:
        """„Solche Dokumente künftig …“: erkannten Titel oder Dateinamen vorschlagen, Nutzer bestätigt oder ändert."""
        if self.art_hints(row)["lernen_nie" if liste == m.LISTE_NIE else "lernen_vorschlag"] is not None:
            return
        beleg = self.belege[row]
        vorschlag = beleg.titel or belegart.stichwort_aus_name(beleg.source_name or beleg.subject)
        eintrag = self.stichwort_frage(liste, self.conf.firmen, vorschlag, "", self, True)
        if not eintrag:
            return
        self._listen_geaendert(belegart.eintragen(self.conf.listen, eintrag))
        if not self._treffer(eintrag, beleg):
            self.meldung(f"„{eintrag.begriff}“ ist gespeichert, kommt in diesem Dokument aber weder im Dateinamen noch "
                         "im Titel vor. Diese Zeile bleibt daher unverändert.")
        for other in self.belege:
            if not self._treffer(eintrag, other):
                continue
            if liste == m.LISTE_NIE:
                other.status, other.selected, other.von_hand = m.BEIGABE, False, False
                other.stichwort_eigen = eintrag.begriff
                other.detail = f"„{eintrag.begriff}“ steht auf Ihrer Liste „Nie senden“"
            elif not any(e.liste == m.LISTE_NIE and self._treffer(e, other) for e in self.conf.listen):
                other.status, other.selected, other.inhalt_unklar = m.VORSCHLAG, False, True
                other.detail = f"„{eintrag.begriff}“ steht auf Ihrer Liste „Nur vorschlagen“"
        self._fill()
        self._update_summary()

    def send_anyway_row(self, row: int) -> None:
        """„Doch senden“: nur dieser Beleg, nur jetzt; vor dem Senden folgt die Rückfrage."""
        if self.art_hints(row)["doch_senden"] is not None:
            return
        beleg = self.belege[row]
        beleg.status, beleg.selected, beleg.inhalt_unklar = m.VORSCHLAG, True, True
        beleg.detail = f"Beigabe, einmalig zum Senden ausgewählt: {beleg.detail}"
        self._fill()
        self._update_summary()

    def release_word_row(self, row: int) -> None:
        """„Dieses Stichwort nicht mehr ausschließen“: eigenen Eintrag löschen; eine feste Regel weicht dem Eintrag
        auf „Nur vorschlagen“. Automatisch gesendet wird dadurch nichts."""
        if self.art_hints(row)["stichwort_frei"] is not None:
            return
        quelle = self.belege[row]
        eigen, fest = quelle.stichwort_eigen, quelle.stichwort_fest
        listen = [e for e in self.conf.listen if not (
            e.liste == m.LISTE_NIE and (e.begriff == eigen or self._treffer(e, quelle)))]
        if fest:
            listen = belegart.eintragen(listen, m.ListenEintrag(fest, m.LISTE_VORSCHLAG))
        self._listen_geaendert(listen)
        for beleg in self.belege:
            if beleg.status == m.BEIGABE and (beleg.stichwort_eigen, beleg.stichwort_fest) == (eigen, fest):
                beleg.status, beleg.selected, beleg.inhalt_unklar = m.VORSCHLAG, False, True
                beleg.stichwort_eigen = ""
                beleg.detail = (f"„{fest}“ steht jetzt auf Ihrer Liste „Nur vorschlagen“" if fest else
                                f"„{eigen}“ ist von Ihrer Liste „Nie senden“ gelöscht")
        self._fill()
        self._update_summary()

    def _context_menu(self, pos) -> None:
        row = self.table.rowAt(pos.y())
        if row >= 0:
            self.table.selectRow(row)
            self.build_menu(row).exec(self.table.viewport().mapToGlobal(pos))

    def selected_belege(self) -> List[m.Beleg]:
        return [b for b in self.belege if b.selected and b.sendable]

    def status_counts(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for b in self.belege:
            counts[b.status] = counts.get(b.status, 0) + 1
        return counts
