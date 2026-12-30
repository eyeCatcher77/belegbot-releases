"""Auswahl „Ab wann sollen Rechnungen gesendet werden?“ (Stufe 2h): Assistent, „Weitere Firma“ und
Einrichtungsbereich. Vorgabe „Ab heute“; ein eigenes Datum nie in der Zukunft und höchstens 12 Monate zurück."""

from __future__ import annotations

from datetime import date
from typing import Callable, Dict, Optional

from PySide6.QtCore import QDate, Signal
from PySide6.QtWidgets import QButtonGroup, QDateEdit, QGroupBox, QHBoxLayout, QLabel, QRadioButton, QVBoxLayout

from belegbot import stichtag as st
from belegbot.ui.widgets import describe


def _qdate(tag: date) -> QDate:
    return QDate(tag.year, tag.month, tag.day)


class StichtagWahl(QGroupBox):
    geaendert = Signal()

    def __init__(self, parent=None, heute: Optional[Callable[[], date]] = None):
        super().__init__(st.FRAGE, parent)
        self.heute = heute or date.today
        describe(self, st.FRAGE, st.ERKLAERUNG, object_name="stichtag_gruppe")
        layout = QVBoxLayout(self)
        self.gruppe = QButtonGroup(self)
        self.knoepfe: Dict[str, QRadioButton] = {}
        for option, text in st.OPTIONEN:
            knopf = describe(QRadioButton(text), text.replace("&", ""), object_name=f"stichtag_{option}")
            self.gruppe.addButton(knopf)
            self.knoepfe[option] = knopf
            if option != st.AB_DATUM:
                layout.addWidget(knopf)
        zeile = QHBoxLayout()
        zeile.addWidget(self.knoepfe[st.AB_DATUM])
        self.datum = describe(QDateEdit(), "Datum", "Nicht in der Zukunft, höchstens 12 Monate zurück.",
                              object_name="stichtag_datum")
        self.datum.setDisplayFormat("dd.MM.yyyy")
        zeile.addWidget(self.datum)
        zeile.addStretch()
        layout.addLayout(zeile)
        self.erklaerung = QLabel(st.ERKLAERUNG)
        self.erklaerung.setObjectName("stichtag_erklaerung")
        self.erklaerung.setWordWrap(True)
        self.erklaerung.setProperty("rolle", "hinweis")
        layout.addWidget(self.erklaerung)
        self.setzen(None)
        self.gruppe.buttonToggled.connect(lambda _b, _on: self._aenderung())
        self.datum.dateChanged.connect(lambda _d: self._aenderung())

    def _aenderung(self) -> None:
        self.datum.setEnabled(self.knoepfe[st.AB_DATUM].isChecked())
        self.geaendert.emit()

    def setzen(self, tag: Optional[date]) -> None:
        """Gespeicherten Stichtag anzeigen (None = Vorgabe „Ab heute“). Ein schon älterer Stichtag bleibt wählbar."""
        heute = self.heute()
        untergrenze = min(tag, st.frueheste(heute)) if tag else st.frueheste(heute)
        self.datum.setMinimumDate(_qdate(untergrenze))
        self.datum.setMaximumDate(_qdate(heute))
        option = st.option_fuer(tag, heute)
        self.datum.setDate(_qdate(tag if tag else heute))
        self.knoepfe[option].setChecked(True)
        self.datum.setEnabled(option == st.AB_DATUM)

    def option(self) -> str:
        return next(o for o, k in self.knoepfe.items() if k.isChecked())

    def stichtag(self) -> date:
        """Gewählter Stichtag; die Grenzen (nicht in der Zukunft, 12 Monate) setzt das Datumsfeld durch."""
        heute = self.heute()
        if self.option() == st.AB_DATUM:
            return min(self.datum.date().toPython(), heute)
        return st.aus_option(self.option(), heute)
