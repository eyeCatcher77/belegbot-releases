"""Absender-Übersicht und „Profil testen“. Nur lesen, nichts senden.

Beide Dialoge zeigen nur Kopfzeilen (Absender, Betreff, Datum) aus dem Postfach; nichts verlässt den PC.
"""

from __future__ import annotations

from datetime import date
from typing import Callable, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QBrush, QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QMenu, QPushButton, QSpinBox, QTableWidget,
    QTableWidgetItem,
)

from belegbot import datev_sperre
from belegbot import models as m
from belegbot.erkennung import HeaderInfo, SenderGroup, group_by_domain, suggest_profile
from belegbot.ui import theme
from belegbot.ui.widgets import describe, dialog_aufbau, fenstergroesse, hinweis_zeigen, knopf_arten

DEFAULT_DAYS = 90
MAX_ADRESSEN = 3          # bis so viele Adressen einer Domain bietet der Dialog „nur diese Adressen“ an

Loader = Callable[[int], List[HeaderInfo]]
ProfileEditor = Callable[[m.InvoiceProfile], Optional[m.InvoiceProfile]]


def _days_spin(prefix: str) -> QSpinBox:
    spin = QSpinBox()
    spin.setRange(1, 730)
    spin.setValue(DEFAULT_DAYS)
    spin.setSuffix(" Tage")
    return describe(spin, "Zeitraum in Tagen", "Wie weit zurück die Kopfzeilen gelesen werden. Vorgabe: 90 Tage.",
                    object_name=f"{prefix}_days_spin")


def _item(text: str) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
    return item


class _LoadingDialog(QDialog):
    """Gemeinsam: Zeitraum, Laden im Hintergrund (oder sofort in Tests), Statuszeile."""

    def __init__(self, loader: Loader, run_async: bool, parent=None):
        super().__init__(parent)
        self.loader = loader
        self.run_async = run_async
        self.worker = None
        self.headers: List[HeaderInfo] = []

    def load(self) -> None:
        days = self.spin_days.value()
        self.lbl_status.setText("Kopfzeilen werden gelesen …")
        if not self.run_async:
            try:
                self.on_loaded(self.loader(days))
            except Exception as exc:  # noqa: BLE001
                from belegbot.mail.autodetect import explain_error
                self.on_failed(explain_error(exc))
            return
        from belegbot.ui.worker import FuncWorker
        self.btn_load.setEnabled(False)
        self.worker = FuncWorker(lambda: self.loader(days))
        self.worker.done.connect(self.on_loaded)
        self.worker.failed.connect(self.on_failed)
        self.worker.start()

    def on_failed(self, message: str) -> None:
        self.btn_load.setEnabled(True)
        self.lbl_status.setText("Fehler: " + message)

    def on_loaded(self, headers: List[HeaderInfo]) -> None:
        self.btn_load.setEnabled(True)
        self.headers = list(headers)
        self.fill()

    def fill(self) -> None:  # pragma: no cover – überschrieben
        raise NotImplementedError

    def done(self, result: int) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.worker.wait(10000)
        super().done(result)


class SenderOverviewDialog(_LoadingDialog):
    """Absender anlernen ohne Eintippen: Kopfzeilen nach Domain gruppiert, Rechnungsähnliches hervorgehoben."""

    COLUMNS = ["Absender", "Anzahl", "Rechnungsähnlich", "Beispiel-Betreffs"]

    def __init__(self, account: m.MailAccount, words: List[str], loader: Loader, profile_editor: ProfileEditor,
                 parent=None, run_async: bool = True, meldung: Optional[Callable[[str], None]] = None):
        super().__init__(loader, run_async, parent)
        self.meldung = meldung or (lambda text: hinweis_zeigen(self, "BelegBot – nie senden", text))
        self.account = account
        self.words = list(words)
        self.profile_editor = profile_editor
        self.groups: List[SenderGroup] = []
        self.new_profiles: List[m.InvoiceProfile] = []
        self.new_exclusions: List[m.ExclusionEntry] = []
        self.setWindowTitle(f"Absender-Übersicht – {account.name}")
        describe(self, "Absender-Übersicht", "Absender des Postfachs nach Domain. Nur Anzeige, es wird nichts gesendet.",
                 object_name="sender_overview_dialog")
        fenstergroesse(self, 980, 600)
        layout, fuss = dialog_aufbau(self)
        intro = QLabel("Nur Kopfzeilen (Absender, Betreff, Datum) werden gelesen. Es wird nichts gesendet und nichts "
                       "verlässt diesen PC. Rechnungsähnliche Absender sind hervorgehoben.")
        intro.setWordWrap(True)
        intro.setObjectName("sender_overview_intro_label")
        layout.addWidget(intro)

        top = QHBoxLayout()
        label = QLabel("&Zeitraum:")
        self.spin_days = _days_spin("sender_overview")
        label.setBuddy(self.spin_days)
        self.btn_load = describe(QPushButton("&Laden"), "Kopfzeilen laden", "Liest die Kopfzeilen im Zeitraum.",
                                 object_name="sender_overview_load_button")
        self.btn_load.clicked.connect(self.load)
        top.addWidget(label)
        top.addWidget(self.spin_days)
        top.addWidget(self.btn_load)
        top.addStretch()
        layout.addLayout(top)

        self.table = QTableWidget(0, len(self.COLUMNS))
        describe(self.table, "Absender nach Domain",
                 "Rechtsklick oder Knöpfe darunter: als Rechnungsabsender anlernen oder nie senden.",
                 object_name="sender_overview_table")
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for col in range(3):                   # Spaltenköpfe immer ganz lesbar (2k)
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        layout.addWidget(self.table, 1)

        self.btn_learn = describe(QPushButton("Als Rechnungsabsender &anlernen"), "Als Rechnungsabsender anlernen",
                                  "Legt ein Profil für den markierten Absender an; Belegtyp wählbar.",
                                  object_name="sender_overview_learn_button")
        self.btn_learn.clicked.connect(lambda: self.learn_row(self.table.currentRow()))
        self.btn_never = describe(QPushButton("&Nie senden"), "Nie senden",
                                  "Setzt den markierten Absender (Domain, bei Mail-Anbietern nur die Adresse) auf die "
                                  "Ausnahmeliste.",
                                  object_name="sender_overview_never_button")
        self.btn_never.clicked.connect(lambda: self.never_row(self.table.currentRow()))
        self.btn_close = describe(QPushButton("&Schließen"), "Schließen", object_name="sender_overview_close_button")
        self.btn_close.clicked.connect(self.accept)
        fuss.addWidget(self.btn_learn)
        fuss.addWidget(self.btn_never)
        fuss.addStretch()
        fuss.addWidget(self.btn_close)
        knopf_arten(self, self.btn_load)
        self.lbl_status = QLabel("Zeitraum wählen und „Laden“ drücken.")
        self.lbl_status.setObjectName("sender_overview_status_label")
        self.lbl_status.setTextFormat(Qt.TextFormat.PlainText)      # enthält Text aus fremden Mails
        layout.addWidget(self.lbl_status)

    def fill(self) -> None:
        self.groups = group_by_domain(self.headers, self.words)
        self.table.setRowCount(len(self.groups))
        bold = QFont()
        bold.setBold(True)
        f = theme.farben()                     # Hervorhebung je Farbschema, Kontrast ≥ 4,5:1 (2k)
        for row, group in enumerate(self.groups):
            datev = datev_sperre.ist_datev_domain(group.domain)
            hervor = group.invoice_like and not datev          # DATEV nie als rechnungsähnlich hervorheben
            values = [group.domain, str(group.count),
                      datev_sperre.GRUND if datev else "ja: " + ", ".join(group.words) if hervor else "",
                      " | ".join(group.subjects)]
            for col, value in enumerate(values):
                item = _item(value)
                if datev:
                    item.setForeground(QBrush(QColor(f["leise"])))
                elif hervor:
                    item.setBackground(QBrush(QColor(f["hervor_flaeche"])))
                    item.setForeground(QBrush(QColor(f["hervor_text"])))
                    item.setFont(bold)
                self.table.setItem(row, col, item)
        invoice = sum(1 for g in self.groups if g.invoice_like and not datev_sperre.ist_datev_domain(g.domain))
        self.lbl_status.setText(f"{len(self.headers)} Mails von {len(self.groups)} Absendern (nach Domain, bei "
                                "Mail-Anbietern nach Adresse), "
                                f"{invoice} davon rechnungsähnlich (hervorgehoben).")
        if self.groups:
            self.table.selectRow(0)

    def _context_menu(self, pos) -> None:
        row = self.table.rowAt(pos.y())
        if row < 0:
            return
        self.table.selectRow(row)
        menu = self.build_menu(row)
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def build_menu(self, row: int) -> QMenu:
        menu = QMenu(self)
        learn = QAction("Als Rechnungsabsender &anlernen", menu)
        learn.triggered.connect(lambda: self.learn_row(row))
        never = QAction("&Nie senden", menu)
        never.triggered.connect(lambda: self.never_row(row))
        menu.addAction(learn)
        menu.addAction(never)
        return menu

    def learn_row(self, row: int) -> None:
        if not (0 <= row < len(self.groups)):
            return
        group = self.groups[row]
        verboten = datev_sperre.anlernen_verboten([group.domain])
        if verboten:                                 # fest: nie ein Profil für DATEV (Schleife)
            self.lbl_status.setText(verboten)
            self.meldung(verboten)
            return
        profile = self.profile_editor(suggest_profile(
            group.domain, self.account.id, group.words or self.words[:3],
            adresse=", ".join(group.adressen) if len(group.adressen) <= MAX_ADRESSEN else ""))
        if profile:
            self.new_profiles.append(profile)
            self.lbl_status.setText(f"Profil „{profile.name}“ angelegt – gilt ab dem nächsten Abruf.")

    def never_row(self, row: int) -> None:
        if not (0 <= row < len(self.groups)):
            return
        domain = self.groups[row].domain
        self.new_exclusions.append(m.ExclusionEntry(key=f"absender:{domain}", label=f"Absender {domain}",
                                                    added=date.today().isoformat()))
        self.lbl_status.setText(f"{domain} steht jetzt auf der Ausnahmeliste.")


class ProfileTestDialog(_LoadingDialog):
    """„Profil testen“: welche Mails das Profil im Zeitraum trifft (nur Kopfzeilen)."""

    COLUMNS = ["Datum", "Absender", "Betreff", "Echtheit (DKIM)"]

    def __init__(self, profile: m.InvoiceProfile, loader: Loader, parent=None, run_async: bool = True):
        super().__init__(loader, run_async, parent)
        self.profile = profile
        self.setWindowTitle(f"Profil testen – {profile.name}")
        describe(self, "Profil testen", "Treffer des Profils im Zeitraum. Es wird nichts gesendet.",
                 object_name="profile_test_dialog")
        fenstergroesse(self, 900, 520)
        layout, row = dialog_aufbau(self)
        top = QHBoxLayout()
        label = QLabel("&Zeitraum:")
        self.spin_days = _days_spin("profile_test")
        label.setBuddy(self.spin_days)
        self.btn_load = describe(QPushButton("&Testen"), "Profil testen", "Sucht die Treffer im Zeitraum.",
                                 object_name="profile_test_load_button")
        self.btn_load.clicked.connect(self.load)
        top.addWidget(label)
        top.addWidget(self.spin_days)
        top.addWidget(self.btn_load)
        top.addStretch()
        layout.addLayout(top)
        self.table = QTableWidget(0, len(self.COLUMNS))
        describe(self.table, "Treffer des Profils", object_name="profile_test_table")
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setColumnWidth(1, 240)
        self.table.setWordWrap(False)                    # „Shop <rechnung@…“ statt nur „Shop …“, wie im Probelauf
        self.table.verticalHeader().setVisible(False)
        layout.addWidget(self.table, 1)
        self.lbl_status = QLabel("Zeitraum wählen und „Testen“ drücken.")
        self.lbl_status.setObjectName("profile_test_status_label")
        self.lbl_status.setTextFormat(Qt.TextFormat.PlainText)
        row.addWidget(self.lbl_status, 1)
        self.btn_close = describe(QPushButton("&Schließen"), "Schließen", object_name="profile_test_close_button")
        self.btn_close.clicked.connect(self.accept)
        row.addWidget(self.btn_close)
        knopf_arten(self, self.btn_load)

    def fill(self) -> None:
        self.table.setRowCount(len(self.headers))
        for r, h in enumerate(self.headers):
            check = ("abgeschaltet, nur Vorschlag" if not self.profile.dkim_pflicht else
                     "signiert, Prüfung beim Abruf" if h.signiert else "keine Signatur, nur Vorschlag")
            for c, value in enumerate([h.date, h.sender, h.subject, check]):
                self.table.setItem(r, c, _item(value))
        self.table.resizeColumnToContents(0)
        self.lbl_status.setText(f"{len(self.headers)} Treffer in den letzten {self.spin_days.value()} Tagen.")
