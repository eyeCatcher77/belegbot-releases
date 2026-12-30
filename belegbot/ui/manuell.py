"""Liste „Bitte manuell in DATEV hochladen“ (seit 2g als Tabelle im Reiter Protokoll und lesend aus der Übersicht)."""

from __future__ import annotations

from typing import List

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFrame, QHeaderView, QLabel, QPushButton, QTableWidget, QTableWidgetItem,
)

from belegbot import config as cfg
from belegbot import models as m
from belegbot.ui.widgets import describe, dialog_aufbau, fenstergroesse, klartext_tipp, knopf_arten
from belegbot.util import anzahl

TITEL = "Bitte manuell in DATEV hochladen"
ERKLAERUNG = ("Diese Rechnungen kann BelegBot nicht selbst senden (z. B. reine E-Rechnungen als XML-Datei). "
              "Diese Belege bitte selbst in DATEV Unternehmen online hochladen.")
SPALTEN = ["Datum", "Absender", "Betreff", "Grund"]


def hinweis_text(n: int) -> str:
    """Zeile in der Übersicht (nur bei mindestens einem Eintrag)."""
    return f"{anzahl(n, 'E-Rechnung', 'E-Rechnungen')} bitte selbst in DATEV hochladen"


class ManuellTabelle(QTableWidget):
    """Nur lesen, ohne Eingaberahmen. Der Schlüssel jedes Eintrags steht in der ersten Spalte (UserRole)."""

    def __init__(self, object_name: str = "manual_list", parent=None):
        super().__init__(0, len(SPALTEN), parent)
        describe(self, TITEL, ERKLAERUNG, object_name=object_name)
        self.setHorizontalHeaderLabels(SPALTEN)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setProperty("rolle", "liste_lesen")    # Stylesheet: ohne Eingaberahmen, auch mit Fokus
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.verticalHeader().setVisible(False)
        self.setWordWrap(False)
        header = self.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)

    def fuellen(self, eintraege: List[dict], conf: m.Config) -> None:
        mehrere = len(conf.firmen) > 1
        self.setRowCount(0)
        for e in eintraege:
            row = self.rowCount()
            self.insertRow(row)
            firma = conf.firma(e.get("firma_id", ""))
            betreff = e.get("betreff") or e.get("datei", "")
            if e.get("datei") and e.get("betreff"):
                betreff = f"{e['betreff']} ({e['datei']})"
            grund = e.get("grund") or m.STATUS_TEXT[m.MANUELL]
            if mehrere and firma is not None:
                grund = f"{grund} – {firma.name}"
            for col, text in enumerate((e.get("datum", ""), e.get("absender", ""), betreff, grund)):
                item = QTableWidgetItem(text)
                item.setToolTip(klartext_tipp(text))
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, e.get("schluessel", ""))
                self.setItem(row, col, item)

    def schluessel(self, row: int) -> str:
        item = self.item(row, 0)
        return str(item.data(Qt.ItemDataRole.UserRole) or "") if item is not None else ""

    def markierte_schluessel(self) -> List[str]:
        rows = sorted({index.row() for index in self.selectedIndexes()})
        return [k for k in (self.schluessel(r) for r in rows) if k]


class ManuellDialog(QDialog):
    """Knopf „Anzeigen“ in der Übersicht: zeigt die Liste lesend, ohne Kennwort."""

    def __init__(self, eintraege: List[dict], conf: m.Config, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{cfg.APP_NAME} – {TITEL}")
        describe(self, TITEL, object_name="manuell_dialog")
        fenstergroesse(self, 820, 420)
        layout, row = dialog_aufbau(self, TITEL)
        text = describe(QLabel(ERKLAERUNG), "Erklärung", ERKLAERUNG, object_name="manuell_erklaerung")
        text.setWordWrap(True)
        layout.addWidget(text)
        self.tabelle = ManuellTabelle("manuell_dialog_tabelle")
        self.tabelle.fuellen(eintraege, conf)
        layout.addWidget(self.tabelle, 1)
        row.addStretch()
        knopf = describe(QPushButton("Schließen"), "Schließen", object_name="manuell_close_button")
        knopf.setDefault(True)
        knopf.setMinimumWidth(knopf.sizeHint().width() + 24)    # fette Schrift des Standardknopfs braucht Platz
        knopf.clicked.connect(self.accept)
        row.addWidget(knopf)
        knopf_arten(self, knopf)
