"""Eigene Stichwortlisten „Nie senden“ und „Nur vorschlagen“ (2l): Pflege und Anlernen.

Firmenangaben im Sinn von Stufe 2j: ohne Kennwort über „Bearbeiten“ auf der Firmenkachel, außerdem in den Einstellungen
im Reiter „Ausnahmen“. Kein Eintrag führt je dazu, dass etwas automatisch gesendet wird.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidgetItem,
    QPushButton, QVBoxLayout, QWidget,
)

from belegbot import belegart
from belegbot import models as m
from belegbot.ui.widgets import AccessibleListWidget, art, describe, dialog_aufbau, fenstergroesse, knopf_arten

ALLE_FIRMEN = "Alle Firmen"
INTRO = ("An DATEV gehen nur Rechnungen und rechnungsgleiche Belege. Auftragsbestätigungen, Angebote, Lieferscheine, "
         "Verträge und AGB erkennt BelegBot selbst. Hier ergänzen Sie eigene Stichwörter. Gesucht wird im Dateinamen "
         "und im Titel des Dokuments.")
TITEL = {m.LISTE_NIE: "Nie senden", m.LISTE_VORSCHLAG: "Nur vorschlagen"}
ERKLAERUNG = {
    m.LISTE_NIE: "Dokumente mit diesen Stichwörtern werden nie gesendet. Diese Liste geht vor.",
    m.LISTE_VORSCHLAG: "Dokumente mit diesen Stichwörtern erscheinen im Probelauf als Vorschlag, auch wenn BelegBot sie "
                       "sonst ausschließt, z. B. „Mietvertrag“. Automatisch gesendet werden sie nie.",
}
ZU_KURZ = "Bitte mindestens drei Buchstaben oder Ziffern eingeben."
TRIFFT_RECHNUNGEN = "Dieses Stichwort würde auch gewöhnliche Rechnungen treffen. Bitte einen genaueren Begriff wählen."


def pruefe_begriff(begriff: str) -> str:
    """Leerer Text = in Ordnung, sonst der Grund in Klartext."""
    worte = belegart.woerter(begriff)
    if len(worte.replace(" ", "")) < 3:
        return ZU_KURZ
    if worte in "rechnung gutschrift quittung invoice receipt":
        return TRIFFT_RECHNUNGEN
    return ""


class StichwortDialog(QDialog):
    """Ein Stichwort mit Geltung; auch Anlern-Dialog im Probelauf (Stichwort dann vorgeschlagen)."""

    def __init__(self, liste: str, firmen: Sequence[m.Firma], begriff: str = "", firma_id: str = "", parent=None,
                 anlernen: bool = False):
        super().__init__(parent)
        self.liste = liste
        self.setWindowTitle(("Künftig nie senden" if liste == m.LISTE_NIE else "Künftig nur vorschlagen") if anlernen
                            else f"Stichwort für „{TITEL[liste]}“")
        fenstergroesse(self, 560, 320)
        layout, fuss = dialog_aufbau(self)
        text = ERKLAERUNG[liste]
        if anlernen:
            text = ("Solche Dokumente werden künftig nie gesendet." if liste == m.LISTE_NIE else
                    "Solche Dokumente erscheinen künftig nur als Vorschlag.") + \
                " BelegBot erkennt sie an diesem Stichwort im Dateinamen oder im Titel. Bitte prüfen und bei Bedarf ändern."
        hinweis = describe(QLabel(text), "Erklärung", text, object_name="stichwort_intro_label")
        hinweis.setWordWrap(True)
        layout.addWidget(hinweis)
        form = QFormLayout()
        self.inp_begriff = describe(QLineEdit(begriff), "Stichwort", "Zum Beispiel „Mietvertrag“.",
                                    object_name="stichwort_input")
        self.inp_begriff.setMaxLength(60)
        label = QLabel("&Stichwort:")
        label.setBuddy(self.inp_begriff)
        form.addRow(label, self.inp_begriff)
        self.cb_firma = describe(QComboBox(), "Gilt für", "Für alle Firmen oder nur für eine Firma.",
                                 object_name="stichwort_firma_combo")
        self.cb_firma.addItem(ALLE_FIRMEN, "")
        for firma in firmen:
            self.cb_firma.addItem(firma.name, firma.id)
        self.cb_firma.setCurrentIndex(max(self.cb_firma.findData(firma_id), 0))
        label = QLabel("&Gilt für:")
        label.setBuddy(self.cb_firma)
        form.addRow(label, self.cb_firma)
        layout.addLayout(form)
        self.lbl_fehler = describe(QLabel(""), "Meldung", object_name="stichwort_fehler_label")
        self.lbl_fehler.setWordWrap(True)
        layout.addWidget(self.lbl_fehler)
        knoepfe = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        ok = describe(knoepfe.button(QDialogButtonBox.StandardButton.Ok), "Stichwort übernehmen",
                      object_name="stichwort_ok_button")
        ok.setText("&Übernehmen")
        describe(knoepfe.button(QDialogButtonBox.StandardButton.Cancel), "Abbrechen",
                 object_name="stichwort_cancel_button").setText("Abbrechen")
        knoepfe.accepted.connect(self.accept)
        knoepfe.rejected.connect(self.reject)
        layout.addStretch()
        fuss.addWidget(knoepfe)
        knopf_arten(self, ok)

    def accept(self) -> None:
        fehler = pruefe_begriff(self.inp_begriff.text())
        if fehler:
            self.lbl_fehler.setText("✖ " + fehler)
            self.inp_begriff.setFocus()
            return
        super().accept()

    def eintrag(self) -> m.ListenEintrag:
        return m.ListenEintrag(self.inp_begriff.text(), self.liste, self.cb_firma.currentData() or "")


def frage_stichwort(liste: str, firmen: Sequence[m.Firma], begriff: str = "", firma_id: str = "", parent=None,
                    anlernen: bool = False) -> Optional[m.ListenEintrag]:
    dialog = StichwortDialog(liste, firmen, begriff, firma_id, parent, anlernen)
    return dialog.eintrag() if dialog.exec() == QDialog.DialogCode.Accepted else None


class StichwortListen(QWidget):
    """Beide Listen mit „Hinzufügen“, „Bearbeiten“ und „Löschen“; ``geaendert`` nach jeder Änderung."""

    geaendert = Signal()

    def __init__(self, listen: Sequence[m.ListenEintrag], firmen: Sequence[m.Firma], parent=None, frage=frage_stichwort):
        super().__init__(parent)
        self.listen: List[m.ListenEintrag] = list(listen)
        self.firmen = list(firmen)
        self.frage = frage
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        intro = describe(QLabel(INTRO), "Erklärung der eigenen Stichwörter", INTRO, object_name="stichwoerter_intro_label")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.ansichten: Dict[str, AccessibleListWidget] = {}
        for liste, taste in ((m.LISTE_NIE, "&Hinzufügen …"), (m.LISTE_VORSCHLAG, "Hin&zufügen …")):
            gruppe = QGroupBox(TITEL[liste])
            innen = QVBoxLayout(gruppe)
            text = describe(QLabel(ERKLAERUNG[liste]), f"Erklärung „{TITEL[liste]}“", object_name=f"stichwort_{liste}_label")
            text.setWordWrap(True)
            innen.addWidget(text)
            ansicht = AccessibleListWidget(on_edit_callback=lambda _item, art=liste: self.bearbeiten(art),
                                           on_delete_callback=lambda art=liste: self.entfernen(art))
            describe(ansicht, f"Stichwörter „{TITEL[liste]}“", "Eingabetaste: bearbeiten, Entf: löschen.",
                     object_name=f"stichwort_{liste}_list")
            ansicht.itemDoubleClicked.connect(lambda _item, art=liste: self.bearbeiten(art))
            ansicht.setMinimumHeight(60)
            ansicht.setMaximumHeight(130)
            innen.addWidget(ansicht)
            self.ansichten[liste] = ansicht
            zeile = QHBoxLayout()
            for aufschrift, aktion, name in ((taste, self.hinzufuegen, "hinzufügen"), ("Bearbeiten …", self.bearbeiten,
                                             "bearbeiten"), ("Löschen", self.entfernen, "löschen")):
                knopf = describe(QPushButton(aufschrift), f"„{TITEL[liste]}“: Stichwort {name}",
                                 object_name=f"stichwort_{liste}_{aktion.__name__}_button")
                knopf.clicked.connect(lambda _checked=False, a=aktion, ziel=liste: a(ziel))
                zeile.addWidget(art(knopf, "gefahr" if aktion == self.entfernen else "ruhig"))
            zeile.addStretch()
            innen.addLayout(zeile)
            layout.addWidget(gruppe)
        self._fuelle()

    def setzen(self, listen: Sequence[m.ListenEintrag], firmen: Sequence[m.Firma]) -> None:
        self.listen, self.firmen = list(listen), list(firmen)
        self._fuelle()

    def _fuelle(self) -> None:
        namen = {f.id: f.name for f in self.firmen}
        for liste, ansicht in self.ansichten.items():
            ansicht.clear()
            for eintrag in self.listen:
                if eintrag.liste == liste:
                    geltung = namen.get(eintrag.firma_id, "gelöschte Firma") if eintrag.firma_id else ALLE_FIRMEN
                    item = QListWidgetItem(f"{eintrag.begriff}  –  {geltung}")
                    item.setData(Qt.ItemDataRole.UserRole, eintrag)
                    ansicht.addItem(item)

    def _gewaehlt(self, liste: str) -> Optional[m.ListenEintrag]:
        item = self.ansichten[liste].currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _uebernehmen(self, listen: List[m.ListenEintrag]) -> None:
        self.listen = listen
        self._fuelle()
        self.geaendert.emit()

    def hinzufuegen(self, liste: str) -> None:
        neu = self.frage(liste, self.firmen, parent=self)
        if neu:
            self._uebernehmen(belegart.eintragen(self.listen, neu))

    def bearbeiten(self, liste: str) -> None:
        alt = self._gewaehlt(liste)
        neu = self.frage(liste, self.firmen, alt.begriff, alt.firma_id, self) if alt else None
        if neu:
            self._uebernehmen(belegart.eintragen([e for e in self.listen if e != alt], neu))

    def entfernen(self, liste: str) -> None:
        alt = self._gewaehlt(liste)
        if alt:
            self._uebernehmen([e for e in self.listen if e != alt])


class StichwortListenDialog(QDialog):
    """Beide Listen als eigenes Fenster (aus „Bearbeiten“ auf der Firmenkachel)."""

    def __init__(self, listen: Sequence[m.ListenEintrag], firmen: Sequence[m.Firma], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Eigene Stichwörter")
        describe(self, "Eigene Stichwörter", INTRO, object_name="stichwoerter_dialog")
        fenstergroesse(self, 680, 760)
        layout, fuss = dialog_aufbau(self, rollbar=True)
        self.inhalt = StichwortListen(listen, firmen, self)
        layout.addWidget(self.inhalt)
        layout.addStretch()
        knoepfe = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        ok = describe(knoepfe.button(QDialogButtonBox.StandardButton.Ok), "Stichwörter übernehmen",
                      object_name="stichwoerter_ok_button")
        ok.setText("&Übernehmen")
        describe(knoepfe.button(QDialogButtonBox.StandardButton.Cancel), "Abbrechen",
                 object_name="stichwoerter_cancel_button").setText("Abbrechen")
        knoepfe.accepted.connect(self.accept)
        knoepfe.rejected.connect(self.reject)
        fuss.addWidget(knoepfe)
        knopf_arten(self, ok)


def bearbeite_listen(listen: Sequence[m.ListenEintrag], firmen: Sequence[m.Firma],
                     parent=None) -> Optional[List[m.ListenEintrag]]:
    dialog = StichwortListenDialog(listen, firmen, parent)
    return dialog.inhalt.listen if dialog.exec() == QDialog.DialogCode.Accepted else None
