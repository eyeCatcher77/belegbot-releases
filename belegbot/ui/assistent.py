"""Einrichtungs-Assistent: der erste Durchgang Schritt für Schritt, große Schrift, ganz per Tastatur.

Jeder Schritt speichert beim „Weiter“. Abbrechen ist jederzeit möglich; beim nächsten Start geht es an der ersten
offenen Stelle weiter (belegbot.einrichtung). Später bleibt jeder Schritt einzeln im Einrichtungsbereich änderbar.
"""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QDialog, QFormLayout, QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QRadioButton, QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from belegbot import autostart, betrieb, einrichtung, kennwort, paket, secret_store
from belegbot import stichtag as st
from belegbot import config as cfg
from belegbot import models as m
from belegbot import zustand as zs
from belegbot.belegtyp import WARNUNG_ZIEL, ist_upload_adresse, is_valid_target
from belegbot.erechnung import check_erechnung_address
from belegbot.erkennung import load_library, sender_address
from belegbot.firma import remember
from belegbot.ledger import Ledger, schon_gesendet
from belegbot.mail import autodetect
from belegbot.pipeline import RunContext, zieladressen
from belegbot.store import load_config, save_config
from belegbot.ui.widgets import (
    DATENSCHUTZ_TITEL, DatenschutzDialog, describe, erechnung_hinweis, fenstergroesse, intro_satz, link_html,
    link_label, postfach_warnung, rolle, tipp_kasten, zeige_tipp,
)
from belegbot.ui.stichtag_wahl import StichtagWahl
from belegbot.ui.worker import PipelineWorker
from belegbot.util import anzahl, mask_address

TRAY_KURZ = ("Beim Schließen des Fensters läuft BelegBot unten rechts neben der Uhr weiter, startet mit Windows und "
             "ruft tagsüber alle 30 Minuten ab. Rechtsklick auf das Symbol zeigt das Menü.")
HINTERGRUND_SATZ = "Nur nötig, wenn BelegBot nicht dauerhaft im Infobereich laufen soll."
KEINE_ADRESSE = "– keine Adresse –"


def ziel_zeilen(conf: m.Config, secrets, firma_id: str) -> List[str]:
    """Schritt „Fertig“: je Belegtyp eine Zeile mit maskierter Zieladresse; fremde Adressen mit Warnung (2k)."""
    zeilen = []
    for typ in conf.belegtypen:
        adresse = secrets.target_address(firma_id, typ.id)
        if not adresse:
            zeilen.append(f"{typ.name} → {KEINE_ADRESSE}")
            continue
        zeilen.append(f"{typ.name} → ✓ {mask_address(adresse)}")
        if not ist_upload_adresse(adresse):
            zeilen.append(f"    ⚠ {WARNUNG_ZIEL}")
    return zeilen
SCHRITTE = einrichtung.SCHRITTE
APP_PASSWORT_HINWEIS = ("Verwenden Sie wenn möglich ein App-Passwort Ihres Mailanbieters statt Ihres normalen "
                        "Kennworts. Es lässt sich jederzeit einzeln widerrufen.")
KEINE_TREFFER = ("Noch keine Rechnungen gefunden – das ist bei einer neuen Einrichtung normal. Ab jetzt prüft "
                 "BelegBot Ihr Postfach regelmäßig und sendet neue Rechnungen automatisch an DATEV.")
AUSNAHMEN_SATZ = ("Die abgewählten Belege sendet BelegBot nicht. Freigeben können Sie sie später unter "
                  "Einstellungen → Ausnahmen.")
WEITERE_FIRMEN = ("Weitere Firmen mit eigenen Postfächern und Zieladressen können Sie später mit dem Knopf "
                  "„Weitere Firma hinzufügen“ in der Übersicht oder unter Einstellungen → Firmen anlegen.")


class EinrichtungsAssistent(QDialog):
    schritte = SCHRITTE                    # Unterklassen (weitere Firma) nutzen eine Auswahl derselben Seiten
    nav_titel = "EINRICHTUNG"
    firma_hinweis = ("Am besten so, wie der Bestand in DATEV Unternehmen online heißt. Weitere Firmen legen Sie "
                     "später mit „Weitere Firma hinzufügen“ an.")

    def __init__(self, config_path: Optional[Path] = None, secrets: Optional[secret_store.SecretStore] = None,
                 ledger_path: Optional[Path] = None, zustand_path: Optional[Path] = None,
                 context_factory: Optional[Callable] = None,
                 tester: Callable[[m.MailAccount, str], tuple] = autodetect.check_account,
                 task_runner: Optional[betrieb.Runner] = None, header_loader: Optional[Callable] = None,
                 parent: Optional[QWidget] = None, autostart_ablage: Optional[autostart.Ablage] = None):
        super().__init__(parent)
        from belegbot.ui import dialogs
        self.ziel_bestaetigen = lambda: dialogs.bestaetige_fremde_zieladresse(self)   # Zieladresse ohne Upload Mail
        self.autostart_ablage = autostart_ablage
        self.config_path = Path(config_path) if config_path else cfg.config_file()
        self.ledger_path = ledger_path or cfg.ledger_file()
        self.zustand_path = zustand_path or cfg.zustand_file()
        self.secrets = secrets or secret_store.SecretStore()
        self.context_factory = context_factory or self._default_context
        self.tester = tester
        self.task_runner = task_runner or betrieb._run
        self.header_loader = header_loader or self._default_header_loader
        self.conf = load_config(self.config_path)
        self.library = load_library()
        self._vorbereiten()
        self.worker: Optional[PipelineWorker] = None
        self._run_errors: list = []
        self._run_ruecklaeufer: list = []
        self._last_belege: List[m.Beleg] = []
        self._betrieb_text = ""
        self.setObjectName("assistent")
        describe(self, "Einrichtung von BelegBot", "Schritt für Schritt. Abbrechen speichert den Stand.")
        self.setMinimumSize(760, 540)
        fenstergroesse(self, 980, 700)

        aussen = QHBoxLayout(self)             # Vorlage Assistent: Schrittliste links, Inhalt rechts
        aussen.setContentsMargins(0, 0, 0, 0)
        aussen.setSpacing(0)
        aussen.addWidget(self._schrittliste())
        rechts = QVBoxLayout()
        rechts.setContentsMargins(0, 0, 0, 0)
        rechts.setSpacing(0)
        aussen.addLayout(rechts, 1)
        inhalt = QWidget()
        inhalt.setObjectName("assistent_inhalt")
        layout = QVBoxLayout(inhalt)
        layout.setContentsMargins(32, 28, 32, 20)
        layout.setSpacing(6)
        self.lbl_schritt = describe(QLabel(""), "Schritt", object_name="assistent_schritt")
        self.lbl_titel = describe(QLabel(""), "Titel des Schritts", object_name="assistent_titel")
        self.lbl_titel.setWordWrap(True)
        layout.addWidget(self.lbl_schritt)
        layout.addWidget(self.lbl_titel)
        layout.addSpacing(8)
        self.stack = QStackedWidget()
        self.focus_widgets = {}
        for name in self.schritte:
            page = QWidget()
            page.setObjectName(f"assistent_seite_{name}")
            box = QVBoxLayout(page)
            box.setSpacing(12)
            box.setContentsMargins(0, 0, 0, 0)
            getattr(self, f"_page_{name}")(box)
            box.addStretch()
            self.stack.addWidget(page)
        layout.addWidget(self.stack, 1)
        self._felder_ueber_eingaben(inhalt)
        scroll = QScrollArea()                 # bei 125/150 % Skalierung scrollt der Inhalt statt abzuschneiden
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(inhalt)
        rechts.addWidget(scroll, 1)

        fuss = QFrame()
        fuss.setObjectName("assistent_fuss")
        nav = QHBoxLayout(fuss)
        nav.setContentsMargins(32, 14, 32, 14)
        self.btn_cancel = describe(QPushButton("Abbrechen"), "Abbrechen",
                                   "Der Stand bleibt gespeichert; beim nächsten Start geht es hier weiter (Esc).",
                                   object_name="assistent_cancel_button")
        self.btn_cancel.setAutoDefault(False)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_back = describe(QPushButton("&Zurück"), "Zurück", object_name="assistent_back_button")
        self.btn_back.setAutoDefault(False)
        self.btn_back.clicked.connect(self.back)
        self.btn_next = describe(QPushButton("&Weiter"), "Weiter", object_name="assistent_next_button")
        self.btn_next.setAutoDefault(False)    # sonst nimmt Qt ihm beim Fokuswechsel den Standardknopf (3e)
        self.btn_next.clicked.connect(self.next)
        self.lbl_sperrgrund = rolle(describe(QLabel(""), "Was für „Weiter“ noch fehlt",
                                             object_name="assistent_sperrgrund"), "hinweis")
        self.lbl_sperrgrund.setWordWrap(True)
        self.lbl_sperrgrund.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        nav.addWidget(self.btn_cancel)
        nav.addWidget(self.lbl_sperrgrund, 1)
        nav.addWidget(self.btn_back)
        nav.addWidget(self.btn_next)
        rechts.addWidget(fuss)
        self.btn_next.setDefault(True)         # erst im Fenster: vorher merkt sich der Dialog den Standardknopf nicht (3e)

        self.index = self.start_index = self._start_index()
        self.show_step(self.start_index)

    # ---------- Navigation ----------
    def _vorbereiten(self) -> None:
        """Haken für Unterklassen: nach dem Laden der Einstellungen, vor dem Aufbau der Seiten."""

    def _schrittliste(self) -> QFrame:
        """Linke Schrittliste: erledigt (Häkchen, grün), aktuell (hervorgehoben), kommend (grau).

        Ein Klick springt nur zu Schritten zurück, die heute schon über „Zurück“ erreichbar sind.
        """
        frame = QFrame()
        frame.setObjectName("assistent_nav")
        frame.setFixedWidth(230)
        box = QVBoxLayout(frame)
        box.setContentsMargins(18, 24, 18, 24)
        box.setSpacing(2)
        titel = describe(QLabel(self.nav_titel), self.nav_titel.capitalize(), object_name="assistent_nav_titel")
        box.addWidget(titel)
        box.addSpacing(10)
        self.schritt_knoepfe: List[QPushButton] = []
        for i, name in enumerate(self.schritte):
            knopf = QPushButton()
            knopf.setObjectName(f"assistent_nav_{name}")
            knopf.setProperty("rolle", "schritt")
            knopf.setAutoDefault(False)
            knopf.setMinimumHeight(38)
            zeile = QHBoxLayout(knopf)
            zeile.setContentsMargins(8, 6, 8, 6)
            zeile.setSpacing(10)
            punkt = QLabel(str(i + 1))
            punkt.setProperty("rolle", "schritt_punkt")
            punkt.setFixedSize(24, 24)
            punkt.setAlignment(Qt.AlignmentFlag.AlignCenter)
            text = QLabel(einrichtung.TITEL[name])
            text.setProperty("rolle", "schritt_text")
            zeile.addWidget(punkt)
            zeile.addWidget(text, 1)
            knopf.clicked.connect(lambda _c=False, ziel=i: self.springe(ziel))
            box.addWidget(knopf)
            self.schritt_knoepfe.append(knopf)
        box.addStretch()
        return frame

    def _update_schrittliste(self) -> None:
        done = self._erledigt()
        for i, knopf in enumerate(self.schritt_knoepfe):
            zustand = "erledigt" if i < self.index else "jetzt" if i == self.index else "kommend"
            punkt, text = knopf.findChildren(QLabel)
            punkt.setText("✓" if zustand == "erledigt" else str(i + 1))
            for widget in (knopf, punkt, text):
                widget.setProperty("zustand", zustand)
                widget.style().unpolish(widget)
                widget.style().polish(widget)
            knopf.setEnabled(not self.busy() and self._erreichbar(i, done))
            knopf.setFocusPolicy(Qt.FocusPolicy.StrongFocus if knopf.isEnabled() else Qt.FocusPolicy.NoFocus)
            beschreibung = {"erledigt": "erledigt", "jetzt": "aktueller Schritt", "kommend": "noch offen"}[zustand]
            describe(knopf, f"Schritt {i + 1}: {einrichtung.TITEL[self.schritte[i]]}, {beschreibung}",
                     "Springt zu diesem Schritt zurück." if knopf.isEnabled() else "")

    def _erledigt(self) -> dict:
        """Erledigte Schritte laut Einstellungen (Unterklasse für weitere Firmen: keine)."""
        return einrichtung.erledigt(self.conf, self.secrets)

    def _erreichbar(self, ziel: int, done: Optional[dict] = None) -> bool:
        """Schrittliste (2k): jeder frühere Schritt, sonst nur, wenn alle Schritte davor erledigt sind."""
        if ziel == self.index:
            return False
        done = self._erledigt() if done is None else done
        return ziel < self.index or all(done.get(name, False) for name in self.schritte[:ziel])

    def springe(self, ziel: int) -> None:
        """Klick in der Schrittliste: zu jedem erledigten Schritt und zum ersten offenen."""
        if self.busy() or not self._erreichbar(ziel):
            return
        self.show_step(ziel)

    @staticmethod
    def _felder_ueber_eingaben(inhalt: QWidget) -> None:
        """Vorlage: Beschriftung über dem Feld (auch bei großer Skalierung kein Abschneiden)."""
        for form in inhalt.findChildren(QFormLayout):
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
            form.setVerticalSpacing(6)
            for row in range(form.rowCount()):
                item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
                if item is not None and isinstance(item.widget(), QLabel):
                    item.widget().setProperty("rolle", "feld")

    def _start_index(self) -> int:
        start = einrichtung.erster_offener(self.conf, self.secrets)
        return len(self.schritte) - 1 if start is None else start

    def _next_index(self) -> int:
        # immer genau der nächste Schritt (2k); übersprungen wird nur beim Wiedereinstieg bis zum Start-Schritt
        return self.index + 1

    def _fenstertitel(self, index: int, titel: str) -> str:
        return f"{cfg.APP_NAME} – Einrichtung, Schritt {index + 1} von {len(self.schritte)}: {titel}"

    @property
    def name(self) -> str:
        return self.schritte[self.index]

    def show_step(self, index: int) -> None:
        self.index = index
        self.stack.setCurrentIndex(index)
        titel = einrichtung.TITEL[self.name]
        self.lbl_schritt.setText(f"Schritt {index + 1} von {len(self.schritte)}")
        self.lbl_titel.setText(titel)
        self.setWindowTitle(self._fenstertitel(index, titel))
        enter = getattr(self, f"_enter_{self.name}", None)
        if enter:
            enter()
        last = index == len(self.schritte) - 1
        self.btn_next.setText("&Fertig" if last else "&Weiter")
        describe(self.btn_next, "Fertig" if last else "Weiter")
        self.update_buttons()
        widget = self.focus_widgets.get(self.name)
        (widget if widget is not None and widget.isEnabled() and not widget.isHidden() else self.btn_next).setFocus()

    def busy(self) -> bool:
        return self.worker is not None and self.worker.isRunning()

    def can_continue(self) -> bool:
        check = getattr(self, f"_can_{self.name}", None)
        return check() if check else True

    def update_buttons(self) -> None:
        # „Zurück“ = genau ein Schritt zurück (2k); nie in Schritt 1 und nie während eines Abrufs (Probelauf läuft),
        # damit nichts verloren geht oder doppelt gesendet wird.
        if not hasattr(self, "index"):
            return
        self.btn_back.setEnabled(not self.busy() and self.index > 0)
        self.btn_next.setEnabled(not self.busy() and self.can_continue())
        grund = getattr(self, f"_grund_{self.name}", None)      # sichtbar neben „Weiter“, dort auch als Tooltip (2y)
        text = grund() if grund and not self.busy() and not self.btn_next.isEnabled() else ""
        self.lbl_sperrgrund.setText(text)
        self.btn_next.setToolTip(text)
        self.btn_next.setAccessibleDescription(text)
        self.btn_cancel.setEnabled(not self.busy())
        self._update_schrittliste()

    def next(self) -> None:
        if not self.btn_next.isEnabled():
            return
        leave = getattr(self, f"_leave_{self.name}", None)
        if leave and not leave():
            return
        if self.index == len(self.schritte) - 1:
            self.accept()
            return
        self.show_step(self._next_index())

    def back(self) -> None:
        if self.btn_back.isEnabled():
            self.show_step(self.index - 1)

    def save(self) -> None:
        save_config(self.conf, self.config_path)

    # Geheimnisse; die Unterklasse für weitere Firmen merkt sie bis zum bestätigten Probelauf nur vor
    def _store_password(self, account_id: str, password: str) -> bool:
        return secret_store.set_password(account_id, password)

    def _store_target(self, firma_id: str, belegtyp_id: str, address: str) -> bool:
        return secret_store.set_target_address(firma_id, belegtyp_id, address)

    def _store_erechnung(self, firma_id: str, address: str) -> bool:
        return secret_store.set_erechnung_address(firma_id, address)

    def _mark(self, step: str) -> None:
        if step not in self.conf.settings.assistent_erledigt:
            self.conf.settings.assistent_erledigt.append(step)

    @staticmethod
    def _text(box, text: str, object_name: str = "", hint: bool = False) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        if object_name:
            label.setObjectName(object_name)
        if hint:
            label.setProperty("rolle", "hinweis")
        box.addWidget(label)
        return label

    @staticmethod
    def _field(form: QFormLayout, label_text: str, widget, name: str, object_name: str, description: str = ""):
        label = QLabel(label_text)
        describe(widget, name, description, object_name=object_name)
        label.setBuddy(widget)
        form.addRow(label, widget)
        return widget

    @property
    def firma(self) -> m.Firma:
        return self.conf.firmen[0]

    # ---------- 1 Willkommen ----------
    def _page_willkommen(self, box) -> None:
        self.lbl_willkommen = self._text(box, intro_satz(),
                                         "assistent_willkommen_label")
        rolle(self._text(box, cfg.HERKUNFTSHINWEIS, "assistent_herkunft_label"), "tipp")
        self._text(box, "Dieser Assistent führt Sie in wenigen Schritten durch die Einrichtung. Sie können "
                        "jederzeit abbrechen; beim nächsten Start geht es an derselben Stelle weiter.", hint=True)
        group = QGroupBox("Haftungshinweis")
        inner = QVBoxLayout(group)
        text = describe(QLabel(cfg.HAFTUNGSHINWEIS), "Haftungshinweis", cfg.HAFTUNGSHINWEIS,
                        object_name="assistent_haftung_text")
        text.setTextFormat(Qt.TextFormat.PlainText)
        text.setWordWrap(True)
        inner.addWidget(text)
        self.ck_haftung = describe(QCheckBox("Ich habe den &Hinweis gelesen"), "Ich habe den Hinweis gelesen",
                                   object_name="assistent_haftung_checkbox")
        self.ck_haftung.setChecked(einrichtung.haftung_aktuell(self.conf))   # neue Fassung: einmal neu bestätigen
        self.ck_haftung.toggled.connect(lambda _on: self.update_buttons())
        inner.addWidget(self.ck_haftung)
        box.addWidget(group)
        box.addWidget(link_label(link_html("datenschutz", DATENSCHUTZ_TITEL), DATENSCHUTZ_TITEL,
                                 "Zeigt die mitgelieferte Datei an.", "assistent_datenschutz_link",
                                 lambda: DatenschutzDialog(self).exec()))
        self.focus_widgets["willkommen"] = self.ck_haftung

    def _can_willkommen(self) -> bool:
        return self.ck_haftung.isChecked()

    def _grund_willkommen(self) -> str:
        return "Bitte zuerst den Haftungshinweis lesen und das Häkchen setzen."

    def _leave_willkommen(self) -> bool:
        if not einrichtung.haftung_aktuell(self.conf):
            self.conf.settings.haftung_bestaetigt = datetime.now().isoformat(timespec="seconds")
            self.conf.settings.haftung_fassung = cfg.HAFTUNG_FASSUNG
            self.save()
        return True

    # ---------- 2 Kennwort ----------
    def _page_kennwort(self, box) -> None:
        self._text(box, "Einrichtung mit Kennwort schützen?")
        self._text(box, "Mit Kennwort fragt BelegBot vor der Einrichtung danach. Ohne Kennwort öffnen "
                        "der Knopf „Einstellungen“ und Strg+Umschalt+E die Einrichtung direkt. Beides lässt sich später im Einrichtungsbereich "
                        "ändern.", hint=True)
        self.rb_mit = describe(QRadioButton("&Ja, mit Kennwort schützen"), "Ja, mit Kennwort schützen",
                               object_name="assistent_kennwort_ja")
        self.rb_ohne = describe(QRadioButton("&Nein, ohne Kennwort"), "Nein, ohne Kennwort",
                                object_name="assistent_kennwort_nein")
        self.kennwort_gruppe = QButtonGroup(self)
        for button in (self.rb_mit, self.rb_ohne):
            self.kennwort_gruppe.addButton(button)
            box.addWidget(button)
            button.toggled.connect(lambda _on: self._kennwort_changed())
        form = QFormLayout()
        self.inp_pw1 = self._field(form, f"&Kennwort (mindestens {kennwort.MIN_LENGTH} Zeichen):", QLineEdit(),
                                   "Kennwort", "assistent_kennwort_input")
        self.inp_pw2 = self._field(form, "Kennwort wi&ederholen:", QLineEdit(), "Kennwort wiederholen",
                                   "assistent_kennwort_repeat_input")
        for edit in (self.inp_pw1, self.inp_pw2):
            edit.setEchoMode(QLineEdit.EchoMode.Password)
            edit.textChanged.connect(lambda _t: self._kennwort_changed())
        box.addLayout(form)
        self.lbl_kennwort = describe(QLabel(""), "Meldung", object_name="assistent_kennwort_meldung")
        self.lbl_kennwort.setWordWrap(True)
        box.addWidget(self.lbl_kennwort)
        if self.conf.settings.einrichtung_hash:
            self.rb_mit.setChecked(True)
        elif self.conf.settings.schutz_aus:
            self.rb_ohne.setChecked(True)
        self._kennwort_changed()
        self.focus_widgets["kennwort"] = self.rb_mit

    def _kennwort_problem(self) -> str:
        if self.rb_ohne.isChecked():
            return ""
        if not self.rb_mit.isChecked():
            return "Bitte wählen Sie Ja oder Nein."
        if self.conf.settings.einrichtung_hash and not self.inp_pw1.text():
            return ""                                    # bereits festgelegt, unverändert lassen
        return kennwort.check_new_password(self.inp_pw1.text(), self.inp_pw2.text())

    def _kennwort_changed(self) -> None:
        for edit in (self.inp_pw1, self.inp_pw2):
            edit.setEnabled(self.rb_mit.isChecked())
        problem = self._kennwort_problem()
        self.lbl_kennwort.setText(problem if self.inp_pw1.text() else "")
        if hasattr(self, "btn_next"):
            self.update_buttons()

    def _can_kennwort(self) -> bool:
        return not self._kennwort_problem()

    def _leave_kennwort(self) -> bool:
        if self.rb_ohne.isChecked():
            self.conf.settings.einrichtung_hash, self.conf.settings.schutz_aus = "", True
        elif self.inp_pw1.text():
            self.conf.settings.einrichtung_hash = kennwort.hash_password(self.inp_pw1.text())
            self.conf.settings.schutz_aus = False
        self.inp_pw1.clear()
        self.inp_pw2.clear()
        self.save()
        return True

    # ---------- 3 Firma ----------
    def _page_firma(self, box) -> None:
        self._text(box, "Wie heißt die Firma, deren Rechnungs-Mails BelegBot senden soll?")
        self._text(box, self.firma_hinweis, hint=True)
        form = QFormLayout()
        known = self._erledigt().get("firma", False)        # vorhandener Name wird mit „Weiter“ bestätigt (2k)
        self.inp_firma = self._field(form, "&Name der Firma:", QLineEdit(self.firma.name if known else ""),
                                     "Name der Firma", "assistent_firma_input", "Pflichtfeld.")
        self.inp_firma.setPlaceholderText("z. B. Muster GmbH")
        self.inp_firma.textChanged.connect(lambda _t: self.update_buttons())
        box.addLayout(form)
        self.focus_widgets["firma"] = self.inp_firma

    def _can_firma(self) -> bool:
        return bool(self.inp_firma.text().strip())

    def _leave_firma(self) -> bool:
        self.firma.name = self.inp_firma.text().strip()
        self._mark("firma")
        self.save()
        return True

    # ---------- 4 Postfach ----------
    def _page_postfach(self, box) -> None:
        self._text(box, "Aus welchem Postfach kommen die Rechnungs-Mails?")
        self._text(box, "BelegBot erkennt die Server meist an der Mailadresse. Viele Anbieter verlangen ein "
                        "App-Passwort statt des normalen Passworts. „Weiter“ geht erst nach einem erfolgreichen "
                        "Verbindungstest.", hint=True)
        self.box_postfach_gespeichert = QWidget()          # vorhandenes Postfach: „✓ Gespeichert … [Ändern]“ (2k)
        zeile = QHBoxLayout(self.box_postfach_gespeichert)
        zeile.setContentsMargins(0, 0, 0, 0)
        self.lbl_postfach_gespeichert = describe(QLabel(""), "Postfach: gespeichert",
                                                 object_name="assistent_postfach_gespeichert")
        self.lbl_postfach_gespeichert.setWordWrap(True)
        self.btn_postfach_aendern = describe(QPushButton("Ä&ndern"), "Postfach ändern",
                                             "Zeigt die Felder für ein anderes Postfach oder ein neues Passwort.",
                                             object_name="assistent_postfach_aendern")
        self.btn_postfach_aendern.setAutoDefault(False)
        self.btn_postfach_aendern.clicked.connect(self._postfach_oeffnen)
        zeile.addWidget(self.lbl_postfach_gespeichert, 1)
        zeile.addWidget(self.btn_postfach_aendern)
        box.addWidget(self.box_postfach_gespeichert)
        self._postfach_neu = False
        self.box_postfach_neu = QWidget()
        outer, box = box, QVBoxLayout(self.box_postfach_neu)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        outer.addWidget(self.box_postfach_neu)
        box.addWidget(postfach_warnung("assistent_postfach_warnung"))
        # QCheckBox bricht nicht um: fester Umbruch, sonst ist die Seite im schmalen Fenster zu breit
        self.ck_betrieblich = describe(
            QCheckBox(cfg.POSTFACH_BEWUSST.replace("bewusst", "&bewusst").replace("genutzte ", "genutzte\n")),
            cfg.POSTFACH_BEWUSST, f"{cfg.POSTFACH_WARNUNG_TITEL} {cfg.POSTFACH_WARNUNG_TEXT}",
            object_name="assistent_betrieblich_checkbox")
        self.ck_betrieblich.setChecked(self.conf.settings.postfach_betrieblich)
        self.ck_betrieblich.toggled.connect(self._betrieblich_changed)
        box.addWidget(self.ck_betrieblich)
        form = QFormLayout()
        self.inp_email = self._field(form, "&E-Mail-Adresse:", QLineEdit(), "E-Mail-Adresse",
                                     "assistent_email_input", cfg.POSTFACH_WARNUNG_TITEL)
        self.inp_email.setPlaceholderText("name@example.com")
        self.inp_pass = self._field(form, "&App-Passwort oder Passwort:", QLineEdit(), "App-Passwort oder Passwort",
                                    "assistent_passwort_input",
                                    "Wird im Windows-Anmeldeinformationsspeicher abgelegt.")
        self.inp_pass.setEchoMode(QLineEdit.EchoMode.Password)
        box.addLayout(form)
        self._text(box, APP_PASSWORT_HINWEIS, "assistent_app_passwort_hinweis", hint=True)
        self.lbl_server = self._text(box, "", "assistent_server_label", hint=True)
        row = QHBoxLayout()
        self.btn_test = describe(QPushButton("Verbindung &testen"), "Verbindung testen",
                                 "Prüft Lesen und Senden, ohne eine Mail zu verschicken.",
                                 object_name="assistent_test_button")
        self.btn_test.setAutoDefault(False)
        self.btn_test.clicked.connect(self.test_postfach)
        self.btn_manual = describe(QPushButton("Server von &Hand eintragen …"), "Server von Hand eintragen",
                                   "Für Anbieter, die BelegBot nicht erkennt.", object_name="assistent_manual_button")
        self.btn_manual.setAutoDefault(False)
        self.btn_manual.clicked.connect(self.manual_servers)
        row.addWidget(self.btn_test)
        row.addWidget(self.btn_manual)
        row.addStretch()
        box.addLayout(row)
        self.lbl_test = describe(QLabel(""), "Testergebnis", object_name="assistent_test_result")
        self.lbl_test.setWordWrap(True)
        self.lbl_test.setTextFormat(Qt.TextFormat.PlainText)        # enthält Antworttext des Servers
        box.addWidget(self.lbl_test)
        self.lbl_tipp = tipp_kasten("assistent_tipp")
        box.addWidget(self.lbl_tipp)
        self._account_id = uuid.uuid4().hex
        self._manual: Optional[m.MailAccount] = None
        self._tested: Optional[m.MailAccount] = None
        self.inp_email.textChanged.connect(lambda _t: self._postfach_changed())
        self.inp_pass.textChanged.connect(lambda _t: self._postfach_changed())
        self.inp_email.editingFinished.connect(self._show_server)

    def _betrieblich_changed(self, an: bool) -> None:
        """Gilt für jede Adresse und bleibt gemerkt, auch wenn der Assistent hier abgebrochen wird."""
        self.conf.settings.postfach_betrieblich = an
        self.save()
        self.update_buttons()

    def _postfach_changed(self) -> None:
        self._tested = None
        self.lbl_test.setText("")
        zeige_tipp(self.lbl_tipp, None)
        if hasattr(self, "btn_next"):
            self.update_buttons()

    def _postfach_account(self) -> Optional[m.MailAccount]:
        email = self.inp_email.text().strip()
        if self._manual is not None and self._manual.email.lower() == email.lower():
            return replace(self._manual, id=self._account_id, email=email)
        found = autodetect.detect(email)
        if not found:
            return None
        return m.MailAccount(id=self._account_id, name=found.provider or email, email=email,
                             imap_host=found.imap_host, imap_port=found.imap_port, smtp_host=found.smtp_host,
                             smtp_port=found.smtp_port, smtp_security=found.smtp_security, provider=found.provider)

    def _show_server(self) -> None:
        account = self._postfach_account()
        if autodetect.ist_outlook_adresse(self.inp_email.text()) or (account and autodetect.ist_outlook(account)):
            self.lbl_server.setText(autodetect.OUTLOOK_HINWEIS)          # nicht unterstützt (2k)
            return
        if account is None:
            self.lbl_server.setText("Server nicht erkannt. Bitte „Server von Hand eintragen …“ wählen."
                                    if self.inp_email.text().strip() else "")
            return
        self.lbl_server.setText(f"Erkannt: {account.provider or account.imap_host}.")

    def test_postfach(self) -> None:
        account = self._postfach_account()
        self._show_server()
        zeige_tipp(self.lbl_tipp, None)
        if autodetect.ist_outlook_adresse(self.inp_email.text()) or (account and autodetect.ist_outlook(account)):
            self._tested = None
            self.lbl_test.setText("✗ " + autodetect.OUTLOOK_HINWEIS)   # kein Anmeldeversuch
            self.update_buttons()
            return
        if account is None:
            self.lbl_test.setText("✗ Server für diese Adresse nicht erkannt. Bitte „Server von Hand eintragen …“.")
            return
        ok, message = self.tester(account, self.inp_pass.text())
        self._tested = account if ok else None
        self.lbl_test.setText(("✓ " if ok else "✗ ") + message)
        if not ok and autodetect.ist_zugriffsfehler(message):
            zeige_tipp(self.lbl_tipp, account.provider)
        self.update_buttons()
        if ok:
            (self.btn_next if self.btn_next.isEnabled() else self.ck_betrieblich).setFocus()

    def manual_servers(self) -> None:
        from belegbot.ui.dialogs import AccountDialog
        email = self.inp_email.text().strip()
        start = self._postfach_account() or m.MailAccount(id=self._account_id, name=email or "Postfach", email=email)
        dialog = AccountDialog(start, self, tester=self.tester, library=self.library)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        account, password = dialog.get_account()
        self._manual = account
        self.inp_email.setText(account.email)
        if password:
            self.inp_pass.setText(password)
        self._postfach_changed()
        self._show_server()

    def _gespeichertes_postfach(self) -> Optional[m.MailAccount]:
        return next((a for a in self.conf.accounts if a.firma_id in (self.firma.id, "")), None)

    def _postfach_gespeichert(self) -> bool:
        return not self._postfach_neu and self._gespeichertes_postfach() is not None

    def _enter_postfach(self) -> None:
        account = self._gespeichertes_postfach()
        gespeichert = self._postfach_gespeichert()
        if account is not None:
            text = f"✓ Gespeichert: {account.email} ({account.provider or account.imap_host})"
            if autodetect.ist_outlook(account):          # alte Einstellung lädt, zeigt aber den Hinweis (2k)
                text += "\n" + autodetect.OUTLOOK_HINWEIS
            self.lbl_postfach_gespeichert.setText(text)
        self.box_postfach_gespeichert.setVisible(gespeichert)
        self.box_postfach_neu.setVisible(not gespeichert)
        self.focus_widgets["postfach"] = self.inp_email if self.ck_betrieblich.isChecked() else self.ck_betrieblich

    def _postfach_oeffnen(self) -> None:
        """„Ändern“: Felder zeigen, vorbelegt mit der Adresse; das neue Postfach ersetzt das gespeicherte."""
        account = self._gespeichertes_postfach()
        self._postfach_neu = True
        if account is not None:
            self._account_id = account.id
            self.inp_email.setText(account.email)
        self._enter_postfach()
        self.update_buttons()
        self.inp_pass.setFocus()

    def _can_postfach(self) -> bool:
        return self._postfach_gespeichert() or (self.ck_betrieblich.isChecked() and self._tested is not None)

    def _grund_postfach(self) -> str:
        if not self.ck_betrieblich.isChecked():
            return "Bitte zuerst das Häkchen „nur betrieblich genutzte E-Mail-Konten“ setzen."
        return "Bitte zuerst die Adresse eintragen und „Verbindung testen“ wählen."

    def _leave_postfach(self) -> bool:
        if self._postfach_gespeichert():
            return True                      # bestätigt: unverändert lassen
        account = replace(self._tested, firma_id=self.firma.id)
        if not self._store_password(account.id, self.inp_pass.text()):
            self.lbl_test.setText("✗ Das Passwort konnte nicht im Anmeldeinformationsspeicher abgelegt werden.")
            return False
        self.conf.accounts = [a for a in self.conf.accounts if a.id != account.id] + [account]
        self.save()
        self._postfach_neu = False           # beim Zurückblättern: „✓ Gespeichert … [Ändern]“
        return True

    # ---------- 5 Zieladressen ----------
    def _page_ziel(self, box) -> None:
        self._text(box, "Wohin sollen die Belege gehen?")
        self._text(box, "Die Adressen stehen in DATEV Unternehmen online unter Upload Mail (Zieladressen für "
                        "Belegtypen). Pflicht ist die Adresse für Rechnungseingang.", hint=True)
        form = QFormLayout()
        self.target_inputs, self.ziel_gespeichert, self.ziel_aendern, self.ziel_labels = {}, {}, {}, {}
        self._ziel_offen: set = set()
        for belegtyp in self.conf.belegtypen:
            pflicht = belegtyp.id == m.DEFAULT_BELEGTYP_ID
            objekt = f"assistent_ziel_{belegtyp.id}"
            edit = describe(QLineEdit(), f"Zieladresse {belegtyp.name}", "Pflichtfeld." if pflicht else "Optional.",
                            object_name=objekt)
            edit.textChanged.connect(lambda _t: self._ziel_changed())
            gespeichert = describe(QLabel(""), f"Zieladresse {belegtyp.name}: gespeichert",
                                   object_name=f"{objekt}_gespeichert")
            aendern = describe(QPushButton("Ändern"), f"Zieladresse {belegtyp.name} ändern",
                               "Zeigt ein leeres Feld für eine neue Adresse (leer lassen = unverändert).",
                               object_name=f"{objekt}_aendern")
            aendern.setAutoDefault(False)
            aendern.clicked.connect(lambda _c=False, b=belegtyp.id: self._ziel_oeffnen(b))
            zeile = QWidget()
            reihe = QHBoxLayout(zeile)
            reihe.setContentsMargins(0, 0, 0, 0)
            reihe.addWidget(gespeichert, 1)
            reihe.addWidget(aendern)
            reihe.addWidget(edit, 1)
            label = QLabel(f"&{belegtyp.name} (Pflicht):" if pflicht else f"{belegtyp.name} (&optional):")
            label.setBuddy(edit)
            form.addRow(label, zeile)
            self.target_inputs[belegtyp.id], self.ziel_gespeichert[belegtyp.id] = edit, gespeichert
            self.ziel_aendern[belegtyp.id], self.ziel_labels[belegtyp.id] = aendern, label
        box.addLayout(form)
        self.ck_erechnung = describe(QCheckBox("&XML-Rechnungen zusätzlich an das E-Rechnungspostfach senden"),
                                     "E-Rechnungspostfach verwenden", "Optional, Vorgabe: aus.",
                                     object_name="assistent_erechnung_checkbox")
        self.ck_erechnung.toggled.connect(lambda _on: self._ziel_changed())
        box.addWidget(self.ck_erechnung)
        box.addWidget(erechnung_hinweis("assistent_erechnung_hinweis"))
        form = QFormLayout()
        self.inp_erechnung = self._field(form, "Adresse des E-Rechnungs&postfachs:", QLineEdit(),
                                         "Adresse des E-Rechnungspostfachs", "assistent_erechnung_input",
                                         "Nicht die Upload-Mail-Adresse.")
        self.inp_erechnung.textChanged.connect(lambda _t: self._ziel_changed())
        box.addLayout(form)
        self.lbl_ziel = describe(QLabel(""), "Meldung", object_name="assistent_ziel_meldung")
        self.lbl_ziel.setWordWrap(True)
        box.addWidget(self.lbl_ziel)
        self.focus_widgets["ziel"] = self.target_inputs.get(m.DEFAULT_BELEGTYP_ID)

    def _enter_ziel(self) -> None:
        """Gespeicherte Adresse: „✓ Gespeichert: …“ (gekürzt) mit „Ändern“; „Weiter“ bestätigt sie (2k)."""
        for belegtyp_id, edit in self.target_inputs.items():
            stored = self.secrets.target_address(self.firma.id, belegtyp_id)
            zu = bool(stored) and not edit.text().strip() and belegtyp_id not in self._ziel_offen
            self.ziel_gespeichert[belegtyp_id].setText(f"✓ Gespeichert: {mask_address(stored)}" if stored else "")
            self.ziel_gespeichert[belegtyp_id].setVisible(zu)
            self.ziel_aendern[belegtyp_id].setVisible(zu)
            edit.setVisible(not zu)
            edit.setPlaceholderText("leer lassen = unverändert" if stored else "Zieladresse aus DATEV einfügen")
            self.ziel_labels[belegtyp_id].setBuddy(self.ziel_aendern[belegtyp_id] if zu else edit)
        self.ck_erechnung.setChecked(self.firma.erechnung_aktiv)
        self._ziel_changed()

    def _ziel_oeffnen(self, belegtyp_id: str) -> None:
        self._ziel_offen.add(belegtyp_id)
        self._enter_ziel()
        self.target_inputs[belegtyp_id].setFocus()

    def _ziel_problem(self) -> str:
        names = {b.id: b.name for b in self.conf.belegtypen}
        for belegtyp_id, edit in self.target_inputs.items():
            address = edit.text().strip()
            if address and not is_valid_target(address):
                return f"„{names[belegtyp_id]}“: Das ist keine gültige Mailadresse."
        main = self.target_inputs.get(m.DEFAULT_BELEGTYP_ID)
        if main is not None and not main.text().strip() and \
                not self.secrets.target_address(self.firma.id, m.DEFAULT_BELEGTYP_ID):
            return "Bitte die Zieladresse für Rechnungseingang eintragen."
        if self.ck_erechnung.isChecked():
            address = self.inp_erechnung.text().strip()
            if address:
                return check_erechnung_address(address, [e.text().strip() for e in self.target_inputs.values()
                                                         if e.text().strip()])
            if not self.secrets.erechnung_address(self.firma.id):
                return "Bitte die Adresse des E-Rechnungspostfachs eintragen oder das Häkchen entfernen."
        return ""

    def _ziel_changed(self) -> None:
        if not hasattr(self, "inp_erechnung"):
            return
        self.inp_erechnung.setEnabled(self.ck_erechnung.isChecked())
        problem = self._ziel_problem()
        fremd = any(is_valid_target(e.text()) and not ist_upload_adresse(e.text()) for e in self.target_inputs.values())
        self.lbl_ziel.setText(("✗ " + problem) if problem else ("⚠ " + WARNUNG_ZIEL) if fremd else "")
        if hasattr(self, "btn_next"):
            self.update_buttons()

    def _can_ziel(self) -> bool:
        return not self._ziel_problem()

    def _leave_ziel(self) -> bool:
        if any(e.text().strip() and not ist_upload_adresse(e.text()) for e in self.target_inputs.values()) \
                and not self.ziel_bestaetigen():
            return False                     # keine DATEV-Upload-Adresse: nur nach bewusster Bestätigung
        for belegtyp_id, edit in self.target_inputs.items():
            if edit.text().strip() and not self._store_target(self.firma.id, belegtyp_id, edit.text().strip()):
                self.lbl_ziel.setText("✗ Die Zieladresse konnte nicht gespeichert werden.")
                return False
        address = self.inp_erechnung.text().strip()
        if self.ck_erechnung.isChecked() and address and \
                not self._store_erechnung(self.firma.id, address):
            self.lbl_ziel.setText("✗ Die Adresse des E-Rechnungspostfachs konnte nicht gespeichert werden.")
            return False
        self.firma.erechnung_aktiv = self.ck_erechnung.isChecked()
        self.save()
        for edit in self.target_inputs.values():         # gespeichert: beim Zurückblättern „✓ Gespeichert“ (2k)
            edit.clear()
        self._ziel_offen.clear()
        return True

    # ---------- 6 Absender ----------
    def _page_absender(self, box) -> None:
        self._text(box, "Welche Absender schicken Rechnungen?")
        self._text(box, "BelegBot erkennt Rechnungen bekannter Anbieter über Vorlagen. Zusätzlich können Sie "
                        "Absender aus Ihrem Postfach anlernen. Die Übersicht liest nur Absender und Betreff; es wird "
                        "nichts gesendet.", hint=True)
        self.ck_vorlagen = describe(QCheckBox("&Vorlagen für bekannte Anbieter verwenden (empfohlen)"),
                                    "Vorlagen für bekannte Anbieter verwenden",
                                    object_name="assistent_vorlagen_checkbox")
        self.ck_vorlagen.setChecked(True)
        box.addWidget(self.ck_vorlagen)
        row = QHBoxLayout()
        self.btn_overview = describe(QPushButton("&Absender-Übersicht öffnen …"), "Absender-Übersicht öffnen",
                                     "Absender des Postfachs nach Domain; anlernen per Knopf oder Rechtsklick.",
                                     object_name="assistent_overview_button")
        self.btn_overview.setAutoDefault(False)
        self.btn_overview.clicked.connect(self.open_overview)
        row.addWidget(self.btn_overview)
        row.addStretch()
        box.addLayout(row)
        self.lbl_absender = describe(QLabel(""), "Angelernte Absender", object_name="assistent_absender_label")
        self.lbl_absender.setWordWrap(True)
        box.addWidget(self.lbl_absender)
        self.focus_widgets["absender"] = self.ck_vorlagen

    def _enter_absender(self) -> None:
        self.btn_overview.setEnabled(bool(self.conf.accounts))
        if self.conf.accounts:
            self.ck_vorlagen.setChecked(not self.conf.accounts[0].vorlagen_aus)
        self.lbl_absender.setText(f"Bisher angelernt: {len(self.conf.profiles)} Absender.")

    def _profile_editor(self, profile: m.InvoiceProfile) -> Optional[m.InvoiceProfile]:
        from belegbot.ui.dialogs import edit_profile
        return edit_profile(profile, self.conf.accounts, self.conf.belegtypen, self, firmen=self.conf.firmen,
                            ziele=zieladressen(self.conf, self.secrets))

    def _default_header_loader(self, account: m.MailAccount):
        from belegbot.mail.imap_fetch import fetch_headers, settings_for_days
        password = self.secrets.password(account.id) or ""
        return lambda days: fetch_headers(account, password, settings_for_days(days))

    def _apply_learned(self, profiles, exclusions, removed=()) -> None:
        self.conf.profiles.extend(profiles)
        self.conf.exclusions = [e for e in self.conf.exclusions if e.key not in set(removed)]
        known = self.conf.excluded_keys()
        self.conf.exclusions.extend(e for e in exclusions if e.key not in known)
        if profiles or exclusions or removed:
            self.save()

    def open_overview(self) -> None:
        from belegbot.ui.erkennung_dialogs import SenderOverviewDialog
        if not self.conf.accounts:
            return
        account = self.conf.accounts[0]
        dialog = SenderOverviewDialog(account, self.library.rechnungswoerter, self.header_loader(account),
                                      self._profile_editor, self)
        dialog.exec()
        self._apply_learned(dialog.new_profiles, dialog.new_exclusions)
        self.lbl_absender.setText(f"{len(dialog.new_profiles)} Absender angelernt, {len(dialog.new_exclusions)} "
                                  f"auf „Nie senden“ gesetzt. Bisher angelernt: {len(self.conf.profiles)} Absender.")

    def _leave_absender(self) -> bool:
        off = [] if self.ck_vorlagen.isChecked() else [v.id for v in self.library.vorlagen]
        for account in self.conf.accounts:
            account.vorlagen_aus = list(off)
        self._mark("absender")
        self.save()
        return True

    # ---------- 7 Probelauf ----------
    def _page_probelauf(self, box) -> None:
        self.wahl_stichtag = StichtagWahl(self)          # Stichtag vor dem Probelauf (2h), gilt für diese Firma
        box.addWidget(self.wahl_stichtag)
        self._text(box, "Jetzt sucht BelegBot die passenden Mails und zeigt sie Ihnen zur Prüfung, mit Vorschau.")
        self._text(box, "Gesendet wird erst, wenn Sie bestätigen. Danach ist die Einrichtung abgeschlossen, auch "
                        "wenn noch keine Rechnungs-Mails gefunden wurden.", hint=True)
        row = QHBoxLayout()
        self.btn_probelauf = describe(QPushButton("&Probelauf starten"), "Probelauf starten",
                                      "Ruft Mails ab und zeigt die Belege zur Prüfung. Gesendet wird erst nach "
                                      "Bestätigung.", object_name="assistent_probelauf_button")
        self.btn_probelauf.setAutoDefault(False)
        self.btn_probelauf.clicked.connect(self.start_probelauf)
        row.addWidget(self.btn_probelauf)
        row.addStretch()
        box.addLayout(row)
        self.lbl_probelauf = describe(QLabel(""), "Stand des Probelaufs", object_name="assistent_probelauf_label")
        self.lbl_probelauf.setWordWrap(True)
        self.lbl_probelauf.setTextFormat(Qt.TextFormat.PlainText)
        box.addWidget(self.lbl_probelauf)
        self._probelauf_gelaufen = False       # gelaufen, aber nicht bestätigt: „Weiter“ schließt ohne Versand ab
        self._abgewaehlt = 0                   # im Probelauf abgewählte Belege (stehen dann auf der Ausnahmeliste)
        self.focus_widgets["probelauf"] = self.btn_probelauf

    def _enter_probelauf(self) -> None:
        # nach „Zurück“ und „Weiter“ bleibt der Stand des Probelaufs stehen (2i)
        self._stichtag_anzeigen()
        if self._bestaetigt() and not self.lbl_probelauf.text():
            self.lbl_probelauf.setText(f"✓ Der Probelauf ist bestätigt. {self.ABSCHLUSS}")

    def _stichtag_anzeigen(self) -> None:
        """Gespeicherten Stichtag zeigen (sonst Vorgabe „Ab heute“); nach dem bestätigten Probelauf nur lesen."""
        self.wahl_stichtag.setzen(st.lesen(self.firma.stichtag) if self.firma.stichtag else None)
        self.wahl_stichtag.setEnabled(not self._bestaetigt())

    def _stichtag_uebernehmen(self) -> None:
        if self.wahl_stichtag.isEnabled():
            self.firma.stichtag = self.wahl_stichtag.stichtag().strftime(st.FORMAT)
            self.save()

    def _offen_lassen(self, text: str) -> None:
        """Probelauf gelaufen, nichts bestätigt: „Weiter“ ist frei und schließt ohne Versand ab (keine Sackgasse)."""
        self._probelauf_gelaufen = True
        self.lbl_probelauf.setText(text)
        self.update_buttons()
        self.btn_next.setFocus()

    def _abschluss_text(self, gesendet: int) -> str:
        if gesendet:
            text = f"✓ {anzahl(gesendet, 'Beleg', 'Belege')} gesendet. {self.ABSCHLUSS}"
        elif not any(b.sendable for b in self._last_belege):
            text = KEINE_TREFFER
        else:
            text = f"✓ Der Probelauf ist bestätigt, es wurde nichts gesendet. {self.ABSCHLUSS}"
        return text + ("\n" + AUSNAHMEN_SATZ if self._abgewaehlt else "")

    # Abschluss des Probelaufs; die Unterklasse für weitere Firmen legt erst hier die Firma an
    ABSCHLUSS = "Die Einrichtung ist abgeschlossen."

    def _bestaetigt(self) -> bool:
        return self.conf.settings.first_run_done

    def _abschliessen(self) -> bool:
        self.conf.settings.probelauf_bestaetigen()
        self.save()
        return True

    def finish_probelauf(self) -> bool:
        """Ohne Versand abschließen („Weiter“ nach dem Probelauf): Nicht Gesendetes nach Hinweis auf die Ausnahmeliste."""
        if self.busy():
            return False
        abgewaehlt = self._exclude_unsent([])
        if abgewaehlt is None:                        # „Zurück zur Vorschau“
            self._show_preview()
            return False
        self._stichtag_uebernehmen()
        if not self._abschliessen():
            return False
        self._abgewaehlt, self._probelauf_gelaufen = abgewaehlt, False
        self.lbl_probelauf.setText(self._abschluss_text(0))
        return True

    def _can_probelauf(self) -> bool:
        return self._bestaetigt() or self._probelauf_gelaufen

    def _leave_probelauf(self) -> bool:
        return self._bestaetigt() or self.finish_probelauf()

    def _default_context(self, log, should_stop) -> RunContext:
        from belegbot.render.edge import EdgeRenderer
        return RunContext(conf=self.conf, secrets=self.secrets, renderer=EdgeRenderer(),
                          ledger=Ledger(self.ledger_path), outbox=cfg.outbox_dir(), log=log, should_stop=should_stop)

    def _start_worker(self, mode: str, done, belege=None) -> None:
        self.worker = (PipelineWorker(self.context_factory, mode, belege) if belege is not None
                       else PipelineWorker(self.context_factory, mode))
        self.worker.done.connect(done)
        self.worker.failed.connect(self.on_failed)
        self.btn_probelauf.setEnabled(False)
        self.worker.start()
        self.update_buttons()

    def start_probelauf(self) -> None:
        if self.busy():
            return
        self._stichtag_uebernehmen()
        self.lbl_probelauf.setText("Mails werden abgerufen … Das kann einige Minuten dauern.")
        self._start_worker("collect", self.on_collected)

    def _record(self, belege: List[m.Beleg]) -> None:
        ctx = self.worker.context if self.worker is not None else None
        if ctx is not None and self.worker.mode == "collect":
            self._run_errors, self._run_ruecklaeufer = list(ctx.errors), list(ctx.ruecklaeufer)
        state = zs.load(self.zustand_path)
        zs.update_from_run(state, self.conf, belege, self._run_errors, self._run_ruecklaeufer)
        zs.save(state, self.zustand_path)

    def on_collected(self, belege: List[m.Beleg]) -> None:
        self.worker.wait(5000)
        self.btn_probelauf.setEnabled(True)
        self._last_belege = belege
        self._record(belege)
        if not belege:
            self._offen_lassen(KEINE_TREFFER)
            return
        self._show_preview()

    def _show_preview(self) -> None:
        """Vorschau zeigen; „Zurück zur Vorschau“ im Hinweis öffnet sie erneut."""
        from belegbot.ui.dry_run import DryRunDialog
        while True:
            dialog = DryRunDialog(self._last_belege, self.conf, first_run=True, parent=self,
                                  profile_editor=self._profile_editor, words=self.library.rechnungswoerter,
                                  schon_gesendet=schon_gesendet(self.ledger_path))
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
            self._apply_learned(dialog.new_profiles, dialog.new_exclusions, dialog.removed_exclusions)
            for beleg, firma_id, for_sender in dialog.new_zuordnungen:
                remember(self.conf, beleg, firma_id, for_sender, sender_address(beleg.sender))
            if dialog.new_zuordnungen or dialog.einstellungen_geaendert:
                self.save()
            if not accepted:          # nur geschlossen: noch nichts auf die Ausnahmeliste
                self._offen_lassen("Es wurde nichts gesendet. Sie können den Probelauf wiederholen oder mit "
                                   "„Weiter“ ohne Versand fortfahren.")
                return
            selected = dialog.selected_belege()
            abgewaehlt = self._exclude_unsent(selected)
            if abgewaehlt is not None:                    # None = „Zurück zur Vorschau“
                break
        self._abgewaehlt = abgewaehlt
        if not selected:              # „Ohne Senden bestätigen“ bzw. „Fertig“ (nichts Sendbares, 2k)
            self._stichtag_uebernehmen()
            if self._abschliessen():
                self._probelauf_gelaufen = False
                self.lbl_probelauf.setText(self._abschluss_text(0))
            self.update_buttons()
            self.btn_next.setFocus()
            return
        self.lbl_probelauf.setText(f"{anzahl(len(selected), 'Beleg wird', 'Belege werden')} gesendet …")
        self._start_worker("send", self.on_sent, selected)

    def _exclude_unsent(self, gesendet: List[m.Beleg]) -> Optional[int]:
        """Nicht gesendete Belege der Vorschau einzeln auf die Ausnahmeliste, nach Hinweis mit Anzahl.

        Gibt die Anzahl der Einträge zurück; None = „Zurück zur Vorschau“: nichts eingetragen.
        """
        from belegbot.ui import dry_run
        entries = dry_run.nicht_gesendet(self._last_belege, gesendet, self.conf)
        if not entries:
            return 0
        if not dry_run.frage_nicht_gesendet(self, len(entries)):
            return None
        self.conf.exclusions.extend(entries)
        self.save()
        return len(entries)

    def on_sent(self, belege: List[m.Beleg]) -> None:
        self.worker.wait(5000)
        self.btn_probelauf.setEnabled(True)
        sent = sum(1 for b in belege if b.status == m.GESENDET)
        if sent and not self._bestaetigt() and not self._abschliessen():
            return
        sent_ids = {b.id for b in belege}
        self._record([b for b in self._last_belege if b.id not in sent_ids] + list(belege))
        if not sent:
            self._offen_lassen("✗ Es konnte nichts gesendet werden. Bitte die Meldungen im Probelauf prüfen; "
                               "Sie können ihn wiederholen oder mit „Weiter“ ohne Versand fortfahren.")
            return
        self._probelauf_gelaufen = False
        self.lbl_probelauf.setText(self._abschluss_text(sent))
        self.update_buttons()
        self.btn_next.setFocus()

    def on_failed(self, message: str) -> None:
        self.worker.wait(5000)
        self.btn_probelauf.setEnabled(True)
        self.lbl_probelauf.setText("✗ " + message)
        self.update_buttons()

    # ---------- 8 Betrieb ----------
    def _page_betrieb(self, box) -> None:
        self._text(box, "Wie soll BelegBot im Alltag laufen?")
        # Ein Abrufweg als Standard (2k): Infobereich mit Windows-Start; die Aufgabenplanung ist eine Zusatzoption.
        self.ck_tray = describe(QCheckBox("Im &Infobereich weiterlaufen, mit Windows starten"),
                                "Im Infobereich weiterlaufen, mit Windows starten", TRAY_KURZ,
                                object_name="assistent_tray_checkbox")
        self.ck_tray.setChecked(self.conf.settings.tray)
        box.addWidget(self.ck_tray)
        self._text(box, TRAY_KURZ, object_name="assistent_tray_hinweis", hint=True)
        self.ck_hintergrund = describe(QCheckBox("Zusätzlich &Hintergrundlauf alle N Stunden (Windows-Aufgabenplanung)"),
                                       "Hintergrundlauf alle N Stunden", HINTERGRUND_SATZ + " Windows-Aufgabenplanung, "
                                       "nur dieser Benutzer, keine Adminrechte.",
                                       object_name="assistent_hintergrund_checkbox")
        box.addWidget(self.ck_hintergrund)
        hinweis = self._text(box, HINTERGRUND_SATZ, object_name="assistent_hintergrund_hinweis", hint=True)
        form = QFormLayout()
        self.spin_stunden = self._field(form, "Alle &Stunden:", QSpinBox(), "Abstand in Stunden",
                                        "assistent_stunden_spin")
        self.spin_stunden.setRange(1, 23)
        self.spin_stunden.setValue(self.conf.settings.hintergrund_stunden)
        self.spin_stunden.setMaximumWidth(140)
        self.spin_stunden.setEnabled(False)
        self.ck_hintergrund.toggled.connect(self.spin_stunden.setEnabled)
        box.addLayout(form)
        if paket.aktiv():                         # im Store-Paket gibt es keine Windows-Aufgabe (3a)
            for widget in (self.ck_hintergrund, hinweis, self.spin_stunden, form.labelForField(self.spin_stunden)):
                widget.hide()
        self.focus_widgets["betrieb"] = self.ck_tray

    def _enter_betrieb(self) -> None:
        self.ck_hintergrund.setChecked(betrieb.is_enabled(self.task_runner))   # neu: aus; bestehend: unverändert

    def _leave_betrieb(self) -> bool:
        s = self.conf.settings
        s.hintergrund_stunden = self.spin_stunden.value()
        s.tray = self.ck_tray.isChecked()
        s.autostart_frage = False                 # Schritt 8 entscheidet (2h)
        autostart.abgleichen(s, self.autostart_ablage)
        if self.ck_hintergrund.isChecked():
            ok, out = betrieb.enable(s.hintergrund_stunden, self.task_runner)
            takt = "jede Stunde" if s.hintergrund_stunden == 1 else f"alle {s.hintergrund_stunden} Stunden"
            self._betrieb_text = (f"eingeschaltet, {takt}" if ok
                                  else f"konnte nicht eingerichtet werden ({out})")
            s.hintergrund = "an" if ok else s.hintergrund      # gemerkt für die Neuinstallation (2v)
        else:
            s.hintergrund = "aus"
            if betrieb.is_enabled(self.task_runner):
                betrieb.disable(self.task_runner)
            self._betrieb_text = "aus"
        self._mark("betrieb")
        self.save()
        return True

    # ---------- 9 Fertig ----------
    def _page_fertig(self, box) -> None:
        self._text(box, "Die Einrichtung ist abgeschlossen.")
        self.lbl_summary = describe(QLabel(""), "Zusammenfassung", object_name="assistent_summary_label")
        self.lbl_summary.setWordWrap(True)
        self.lbl_summary.setTextFormat(Qt.TextFormat.PlainText)
        box.addWidget(self.lbl_summary)
        self._text(box, WEITERE_FIRMEN, object_name="assistent_weitere_firmen_label")
        self._text(box, "Mit „Fertig“ öffnet sich die Übersicht. Alles lässt sich später im "
                        "Einrichtungsbereich (Knopf „Einstellungen“ oder Strg+Umschalt+E) ändern.", hint=True)

    def _enter_fertig(self) -> None:
        s = self.conf.settings
        betrieb_text = self._betrieb_text or ("ein" if betrieb.is_enabled(self.task_runner) else "aus")
        lines = [f"Firma: {self.firma.name}",
                 f"Postfach: {self.conf.accounts[0].email if self.conf.accounts else '–'}",
                 *ziel_zeilen(self.conf, self.secrets, self.firma.id),
                 *(["E-Rechnungspostfach: an"] if self.firma.erechnung_aktiv else []),
                 f"Kennwort für Postfach-Einstellungen: {'ja' if s.einrichtung_hash else 'nein'}",
                 f"Probelauf: {'erledigt' if s.first_run_done else 'offen'}",
                 f"Im Infobereich weiterlaufen: {'ja, mit Windows starten' if autostart.soll_an(s) else ('ja' if s.tray else 'nein')}",
                 *([] if paket.aktiv() else [f"Hintergrundlauf: {betrieb_text}"])]
        self.lbl_summary.setText("\n".join(lines))
        self.lbl_summary.setAccessibleDescription(". ".join(lines))

    # ---------- Schließen ----------
    def reject(self) -> None:
        if self.busy():                     # erst den laufenden Abruf abwarten
            return
        super().reject()

    def closeEvent(self, event) -> None:
        if self.busy():
            self.worker.stop()
            self.worker.wait(5000)
        super().closeEvent(event)
