"""Dialoge des Einrichtungsbereichs: Postfach (mit Autoerkennung und Testknopf), Profil, Belegtyp."""

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QRadioButton, QScrollArea, QSpinBox, QWidget,
)

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QGroupBox, QListWidget, QListWidgetItem, QMessageBox, QVBoxLayout

from belegbot import datev_sperre, mailanbieter
from belegbot.belegtyp import WARNUNG_ZIEL, ist_upload_adresse, is_valid_target
from belegbot.config import POSTFACH_WARNUNG_TITEL
from belegbot.erechnung import check_erechnung_address, muster_xrechnung
from belegbot.erkennung import Library, absender_eingabe, load_library
from belegbot.mail import autodetect
from belegbot.models import DEFAULT_BELEGTYP_ID, Belegtyp, Firma, InvoiceProfile, ListenEintrag, MailAccount
from belegbot import stichtag as st
from belegbot.ui.stichtag_wahl import StichtagWahl
from belegbot.ui.widgets import (
    DialogMeldung, box_gestalten, describe, dialog_aufbau, erechnung_hinweis, fenstergroesse, knopf_arten,
    postfach_warnung, rolle, tipp_kasten, zeige_tipp,
)

OTHER = "Andere …"
SECURITY = [("SSL/TLS", "ssl"), ("STARTTLS", "starttls")]
SHARED_FIRMA = "– mehrere Firmen (gemeinsames Postfach) –"
PROFILE_FIRMA_DEFAULT = "– wie Postfach –"
DKIM_AUS = "Ohne Echtheitsprüfung sendet dieses Profil nie automatisch. Treffer erscheinen nur als Vorschlag."


EIGENE_ADRESSE_FEHLT = ("Bitte bei „Nur diese Adresse“ die volle Mailadresse eintragen oder ausdrücklich „Gilt für alle "
                        "Adressen“ wählen.")


def portal_hinweis() -> str:
    return ("Für die Buchhaltung brauchen Sie einen vollständigen Beleg mit allen Pflichtangaben. "
            "Viele Anbieter bieten im Kundenkonto oder über einen Link in der Mail ein eigenes PDF an. "
            "Bei Apple erhalten Sie ihn über reportaproblem.apple.com.")


def _row(form: QFormLayout, label_text: str, widget, name: str, description: str, object_name: str):
    label = QLabel(label_text)
    describe(widget, name, description, description, object_name)
    label.setBuddy(widget)
    form.addRow(label, widget)
    return widget


def _ok_cancel(dialog: QDialog, layout, ok_name: str, prefix: str) -> QDialogButtonBox:
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
    describe(ok, ok_name, "Speichert die Eingaben.", object_name=f"{prefix}_ok_button")
    cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
    cancel.setText("Abbrechen")
    describe(cancel, "Abbrechen", "Schließt den Dialog ohne zu speichern.", "Ohne Speichern schließen (Esc)",
             f"{prefix}_cancel_button")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    knopf_arten(dialog, ok)
    return buttons


class AccountDialog(QDialog):
    """Postfach mit Lese- und Sendezugang. Server werden aus der Mailadresse erkannt."""

    def __init__(self, account: Optional[MailAccount] = None, parent=None,
                 tester: Callable[[MailAccount, str], Tuple[bool, str]] = autodetect.check_account,
                 online_lookup: Callable = autodetect.autoconfig_lookup,
                 library: Optional[Library] = None, firmen: Sequence[Firma] = ()):
        super().__init__(parent)
        self.account = account
        self.library = library or load_library()
        self.tester = tester
        self.online_lookup = online_lookup
        self.setWindowTitle("Postfach bearbeiten" if account else "Postfach hinzufügen")
        fenstergroesse(self, 700, 820)
        layout, fuss = dialog_aufbau(self, rollbar=True)
        layout.addWidget(postfach_warnung("account_postfach_warnung"))
        form = QFormLayout()

        self.inp_name = _row(form, "&Anzeigename:", QLineEdit(), "Anzeigename",
                             "Name des Postfachs in BelegBot.", "account_name_input")
        self.inp_email = _row(form, "&E-Mail-Adresse:", QLineEdit(), "E-Mail-Adresse",
                              "Adresse des Postfachs; muss in DATEV als Absender bestätigt sein.",
                              "account_email_input")
        self.inp_email.setAccessibleDescription(f"{POSTFACH_WARNUNG_TITEL} {self.inp_email.accessibleDescription()}")
        self.inp_email.setPlaceholderText("name@example.com")
        self.inp_email.editingFinished.connect(self.detect_servers)
        self.cb_provider = _row(form, "A&nbieter:", QComboBox(), "E-Mail-Anbieter",
                                "Füllt die Servereinstellungen vor.", "account_provider_combo")
        self.cb_provider.addItems(list(autodetect.PRESETS) + [OTHER])
        self.cb_provider.setCurrentText(OTHER)
        self.cb_provider.currentTextChanged.connect(self.apply_provider)
        self.inp_user = _row(form, "&Benutzername:", QLineEdit(), "Benutzername",
                             "Nur ausfüllen, wenn er von der E-Mail-Adresse abweicht.", "account_user_input")
        self.inp_pass = _row(form, "&Passwort:", QLineEdit(), "Passwort",
                             "Passwort oder App-Passwort; wird im Windows-Anmeldeinformationsspeicher abgelegt.",
                             "account_pass_input")
        self.inp_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.inp_pass.setPlaceholderText("Leer lassen = unverändert" if account else "Passwort / App-Passwort")
        self.inp_kas = _row(form, "&KAS-Login:", QLineEdit(), "KAS-Login (ALL-INKL)",
                            "Steht im KAS-Kundenbereich; daraus wird der Server <KAS-Login>.kasserver.com.",
                            "account_kas_input")
        self.inp_kas.setPlaceholderText("steht im KAS-Kundenbereich")
        self.inp_kas.textChanged.connect(self._kas_geaendert)
        self._form = form
        form.setRowVisible(self.inp_kas, False)              # nur bei ALL-INKL (2k)
        self.lbl_hint = QLabel("")
        self.lbl_hint.setObjectName("account_hint_label")
        self.lbl_hint.setWordWrap(True)
        form.addRow(self.lbl_hint)

        form.addRow(rolle(QFrame(), "trennlinie"))
        self.inp_imap_host = _row(form, "&IMAP-Server (Lesen):", QLineEdit(), "IMAP-Server",
                                  "Server zum Lesen der Mails.", "account_host_input")
        self.inp_imap_port = _row(form, "IMAP-P&ort:", QSpinBox(), "IMAP-Port",
                                  "993 für SSL/TLS.", "account_port_input")
        self.inp_imap_port.setRange(1, 65535)
        self.inp_imap_port.setValue(993)
        self.inp_smtp_host = _row(form, "&SMTP-Server (Senden):", QLineEdit(), "SMTP-Server",
                                  "Server zum Senden der Belege.", "account_smtp_host_input")
        self.inp_smtp_port = _row(form, "SMTP-Po&rt:", QSpinBox(), "SMTP-Port",
                                  "465 für SSL/TLS, 587 für STARTTLS.", "account_smtp_port_input")
        self.inp_smtp_port.setRange(1, 65535)
        self.inp_smtp_port.setValue(465)
        self.cb_security = _row(form, "&Verschlüsselung:", QComboBox(), "SMTP-Verschlüsselung",
                                "Art der Verschlüsselung beim Senden.", "account_smtp_security_combo")
        for text, value in SECURITY:
            self.cb_security.addItem(text, value)
        layout.addLayout(form)

        group = QGroupBox("Vorlagen für dieses Postfach (Vorgabe: alle an)")
        group_layout = QVBoxLayout(group)
        self.list_vorlagen = QListWidget()
        describe(self.list_vorlagen, "Vorlagen für dieses Postfach",
                 "Leertaste: Vorlage an- oder abwählen. „ungeprüft“: Absender oder Betreff nicht aus einer Quelle "
                 "belegt.", object_name="account_vorlagen_list")
        off = set(account.vorlagen_aus) if account else set()
        for vorlage in self.library.vorlagen:
            item = QListWidgetItem(vorlage.label)
            item.setData(Qt.ItemDataRole.UserRole, vorlage.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked if vorlage.id in off else Qt.CheckState.Checked)
            self.list_vorlagen.addItem(item)
        self.list_vorlagen.setFixedHeight(106)         # genau vier Zeilen
        group_layout.addWidget(self.list_vorlagen)
        layout.addWidget(group)

        f_group = QGroupBox("Firma")
        f_form = QFormLayout(f_group)
        self.cb_firma = _row(f_form, "&Gehört zu:", QComboBox(), "Firma des Postfachs",
                             "Normalfall: das Postfach gehört fest zu einer Firma. „Mehrere Firmen“: Zuordnung über "
                             "Empfängeradressen, Regeln im Profil oder die Auswahl im Probelauf.",
                             "account_firma_combo")
        self.cb_firma.addItem(SHARED_FIRMA, "")
        for firma in firmen:
            self.cb_firma.addItem(firma.name, firma.id)
        self.cb_firma.setCurrentIndex(max(self.cb_firma.findData(account.firma_id if account
                                                                 else (firmen[0].id if firmen else "")), 0))
        self.alias_inputs = {}
        aliases = account.empfaenger_firmen if account else {}
        for firma in firmen:
            edit = _row(f_form, f"Empfängeradressen „{firma.name}“:", QLineEdit(),
                        f"Empfängeradressen für {firma.name}",
                        "Nur bei mehreren Adressen oder Aliasen in einem Postfach: kommagetrennt; Mails an diese "
                        "Adressen gehören zu dieser Firma.", f"account_alias_input_{firma.id}")
            edit.setText(", ".join(a for a, f in aliases.items() if f == firma.id))
            edit.setPlaceholderText("leer lassen = nicht nach Empfänger zuordnen")
            self.alias_inputs[firma.id] = edit
        layout.addWidget(f_group)

        actions = QHBoxLayout()
        self.btn_lookup = describe(QPushButton("Eigene &Domain online suchen"), "Servereinstellungen online suchen",
                                   "Fragt die Thunderbird-Datenbank nach den Servern der Domain (übermittelt nur die "
                                   "Domain).", object_name="account_lookup_button")
        self.btn_lookup.clicked.connect(self.lookup_online)
        self.btn_test = describe(QPushButton("Verbindung &testen"), "Verbindung testen",
                                 "Prüft Lesen und Senden, ohne eine Mail zu verschicken.",
                                 object_name="account_test_button")
        self.btn_test.clicked.connect(self.run_test)
        actions.addWidget(self.btn_lookup)
        actions.addWidget(self.btn_test)
        actions.addStretch()
        layout.addLayout(actions)
        self.lbl_result = DialogMeldung(self, "Testergebnis", "account_test_result_label")
        self.lbl_tipp = tipp_kasten("account_tipp")
        layout.addWidget(self.lbl_tipp)
        layout.addStretch()
        _ok_cancel(self, fuss, "Postfach speichern", "account_dialog")

        if account:
            self.inp_name.setText(account.name)
            self.inp_email.setText(account.email)
            self.inp_user.setText(account.username)
            if account.provider in autodetect.PRESETS:
                self.cb_provider.blockSignals(True)
                self.cb_provider.setCurrentText(account.provider)
                self.cb_provider.blockSignals(False)
            self._fill(account.imap_host, account.imap_port, account.smtp_host, account.smtp_port,
                       account.smtp_security)
            if account.provider == autodetect.ALL_INKL:
                self._zeige_kas(True)
                self.inp_kas.setText(account.imap_host.removesuffix(".kasserver.com"))
            if autodetect.ist_outlook(account):              # alte Einstellung lädt, zeigt den Hinweis (2k)
                self.lbl_hint.setText(autodetect.OUTLOOK_HINWEIS)

    def _fill(self, imap_host, imap_port, smtp_host, smtp_port, security) -> None:
        self.inp_imap_host.setText(imap_host)
        self.inp_imap_port.setValue(int(imap_port))
        self.inp_smtp_host.setText(smtp_host)
        self.inp_smtp_port.setValue(int(smtp_port))
        index = self.cb_security.findData(security)
        self.cb_security.setCurrentIndex(max(index, 0))

    def apply_settings(self, settings: autodetect.ServerSettings) -> None:
        self._fill(settings.imap_host, settings.imap_port, settings.smtp_host, settings.smtp_port,
                   settings.smtp_security)
        self.lbl_hint.setText(settings.hint)

    def apply_provider(self, provider: str) -> None:
        preset = autodetect.PRESETS.get(provider)
        self._zeige_kas(provider == autodetect.ALL_INKL)
        if preset:
            self.apply_settings(preset)
            if provider == autodetect.ALL_INKL:
                self._kas_geaendert(self.inp_kas.text())
                self.inp_kas.setFocus()
        else:
            self.lbl_hint.setText("")

    def _zeige_kas(self, sichtbar: bool) -> None:
        self._form.setRowVisible(self.inp_kas, sichtbar)

    def _kas_geaendert(self, login: str) -> None:
        """ALL-INKL: nur der KAS-Login wird eingegeben, der Server folgt daraus (lesen und senden)."""
        if self.cb_provider.currentText() != autodetect.ALL_INKL:
            return
        host = autodetect.kas_host(login)
        self.inp_imap_host.setText(host)
        self.inp_smtp_host.setText(host)

    def detect_servers(self) -> None:
        found = autodetect.detect(self.inp_email.text())
        if found:
            self.cb_provider.setCurrentText(found.provider)
            self.apply_settings(found)
            if not self.inp_name.text().strip():
                self.inp_name.setText(found.provider)

    def lookup_online(self) -> None:
        found = self.online_lookup(self.inp_email.text())
        if found:
            self.apply_settings(found)
            self.lbl_result.setText("Servereinstellungen gefunden. Bitte mit „Verbindung testen“ prüfen.")
        else:
            self.lbl_result.setText("Keine Einstellungen gefunden. Bitte die Server vom Anbieter eintragen.")

    def run_test(self) -> None:
        account, password = self.get_account()
        if not password and self.account:
            from belegbot.secret_store import get_password
            password = get_password(self.account.id) or ""
        zeige_tipp(self.lbl_tipp, None)
        if autodetect.ist_outlook(account):                  # kein Anmeldeversuch (2k)
            self.lbl_result.setText("✖ " + autodetect.OUTLOOK_HINWEIS)
            return
        ok, message = self.tester(account, password)
        self.lbl_result.setText(("✔ " if ok else "✖ ") + message)
        if not ok and autodetect.ist_zugriffsfehler(message):
            zeige_tipp(self.lbl_tipp, account.provider)

    def get_account(self) -> Tuple[MailAccount, str]:
        provider = self.cb_provider.currentText()
        account = MailAccount(
            id=self.account.id if self.account else uuid.uuid4().hex,
            name=self.inp_name.text().strip() or self.inp_email.text().strip() or "Postfach",
            email=self.inp_email.text().strip(),
            username=self.inp_user.text().strip(),
            imap_host=self.inp_imap_host.text().strip(),
            imap_port=self.inp_imap_port.value(),
            smtp_host=self.inp_smtp_host.text().strip(),
            smtp_port=self.inp_smtp_port.value(),
            smtp_security=self.cb_security.currentData() or "ssl",
            provider="" if provider == OTHER else provider,
            vorlagen_aus=[self.list_vorlagen.item(i).data(Qt.ItemDataRole.UserRole)
                          for i in range(self.list_vorlagen.count())
                          if self.list_vorlagen.item(i).checkState() != Qt.CheckState.Checked],
            firma_id=self.cb_firma.currentData() or "",
            empfaenger_firmen={addr.strip().lower(): firma_id for firma_id, edit in self.alias_inputs.items()
                               for addr in edit.text().split(",") if addr.strip()},
        )
        return account, self.inp_pass.text()

    def accept(self) -> None:
        bad = [a for a in self.get_account()[0].empfaenger_firmen if not is_valid_target(a)]
        if bad:
            self.lbl_result.setText(f"✖ Keine gültige Empfängeradresse: {bad[0]}")
            return
        super().accept()


class _Hinweis(QLabel):
    """Umbrechender Text, der im offenen Dialog erscheint: Das Formular rechnet dann mit der Höhe zur falschen Breite,
    bei 125 und 150 % fehlte die letzte Zeile."""

    def resizeEvent(self, event) -> None:  # noqa: N802 – Qt-Name
        super().resizeEvent(event)
        self.setMinimumHeight(self.heightForWidth(self.width()))


class ProfileDialog(QDialog):
    """Suchprofil: Absender, Betreff, Ausschlüsse und Belegtyp (Vorgabe Rechnungseingang)."""

    def __init__(self, accounts: List[MailAccount], belegtypen: List[Belegtyp],
                 profile: Optional[InvoiceProfile] = None, parent=None, library: Optional[Library] = None,
                 title: str = "", firmen: Sequence[Firma] = (), ziele: Sequence[str] = (), bestand: bool = False):
        """``bestand``: gespeicherter Eintrag; eine darin schon freigegebene eigene Domain bleibt gewählt (2z)."""
        super().__init__(parent)
        self.eigene = mailanbieter.eigene_domains(a.email for a in accounts)
        self._bestand = mailanbieter.eigene_in(profile.sender_filter, self.eigene) if bestand and profile else []
        self._eigene_zuletzt: List[str] = []         # eigene Domains, für die gerade die Auswahl steht
        self.profile = profile
        self.ziele = ziele                           # eigene Zieladressen: als Absender gesperrt
        self.library = library or load_library()
        self.setWindowTitle(title or ("Suchprofil bearbeiten" if profile else "Suchprofil hinzufügen"))
        fenstergroesse(self, 660, 680)
        layout, fuss = dialog_aufbau(self, rollbar=True)
        form = QFormLayout()
        self.inp_name = _row(form, "&Name:", QLineEdit(), "Profilname", "Bezeichnung des Suchprofils.",
                             "profile_name_input")
        self.cb_account = _row(form, "&Postfach:", QComboBox(), "Zugeordnetes Postfach",
                               "Postfach, in dem gesucht wird.", "profile_account_combo")
        for acc in accounts:
            self.cb_account.addItem(acc.name, acc.id)
        self.cb_template = _row(form, "&Vorlage:", QComboBox(), "Profilvorlage",
                                "Vorbelegte Filter für bekannte Anbieter.", "profile_template_combo")
        self.cb_template.addItem("– eigene Einstellungen –", "")
        for vorlage in self.library.vorlagen:
            self.cb_template.addItem(vorlage.label, vorlage.id)
        self.cb_template.currentIndexChanged.connect(lambda _i: self.apply_template(self.cb_template.currentData()))
        self.inp_sender = _row(form, "A&bsender enthält:", QLineEdit(), "Absender-Filter",
                               "Kommagetrennt, ODER-Verknüpfung.", "profile_sender_input")
        self.wahl: Dict[str, QRadioButton] = {}      # Absender-Filter → Auswahlknopf, nur beim Anlernen einer Domain
        self.rb_domain = describe(QRadioButton(), "Alle Adressen der Domain", object_name="profile_domain_radio")
        self.rb_adresse = describe(QRadioButton(), "Nur diese Adresse", object_name="profile_adresse_radio")
        self.lbl_reichweite = rolle(describe(QLabel(), "Reichweite", object_name="profile_reichweite_label"), "hinweis")
        self.lbl_reichweite.setWordWrap(True)
        self.lbl_reichweite.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_eigene = rolle(describe(_Hinweis(mailanbieter.EIGENE_DOMAIN_HINWEIS), "Eigene Firmen-Domain",
                                         mailanbieter.EIGENE_DOMAIN_HINWEIS,
                                         object_name="profile_eigene_domain_hinweis"), "warnung")
        self.lbl_eigene.setWordWrap(True)
        self.inp_eigene = describe(QLineEdit(), "Nur diese Adresse", "Volle Mailadresse, mehrere mit Komma getrennt. "
                                   "Nur sie wird statt der ganzen Firmen-Domain freigegeben.",
                                   object_name="profile_eigene_adresse_input")
        self.inp_eigene.setPlaceholderText("volle Mailadresse, z. B. name@firma.example")
        for teil in (self.lbl_eigene, self.rb_domain, self.rb_adresse, self.inp_eigene, self.lbl_reichweite):
            form.addRow("", teil)
        self._form = form
        self.inp_sender.textChanged.connect(self._zeige_reichweite)
        self.inp_eigene.textChanged.connect(self._zeige_reichweite)
        self.rb_domain.toggled.connect(self._zeige_reichweite)
        self.inp_subject = _row(form, "B&etreff enthält:", QLineEdit(), "Betreff-Filter",
                                "Kommagetrennt, ODER-Verknüpfung.", "profile_subject_input")
        self.inp_blacklist = _row(form, "&Darf nicht enthalten:", QLineEdit(), "Ausschlussfilter",
                                  "Mail wird übersprungen, wenn Betreff oder Text einen dieser Begriffe enthält.",
                                  "profile_blacklist_input")
        self.inp_body_must = _row(form, "Text &muss enthalten:", QLineEdit(), "Erforderlicher Nachrichtentext",
                                  "Mindestens einer dieser Begriffe muss im Text stehen.", "profile_body_must_input")
        self.inp_body_must_not = _row(form, "Text darf &nicht enthalten:", QLineEdit(),
                                      "Ausgeschlossener Nachrichtentext", "Keiner dieser Begriffe darf im Text stehen.",
                                      "profile_body_must_not_input")
        self.cb_belegtyp = _row(form, "Beleg&typ:", QComboBox(), "Belegtyp",
                                "Belegtyp in DATEV, an dessen Zieladresse gesendet wird.", "profile_belegtyp_combo")
        for belegtyp in belegtypen:
            self.cb_belegtyp.addItem(belegtyp.name + ("" if belegtyp.active else " (inaktiv)"), belegtyp.id)
        self.cb_belegtyp.setCurrentIndex(max(self.cb_belegtyp.findData(DEFAULT_BELEGTYP_ID), 0))
        self.cb_firma = _row(form, "&Firma:", QComboBox(), "Firma des Profils",
                             "Vorgabe: die Firma des Postfachs. Mit Regel: nur Mails, die den Text enthalten.",
                             "profile_firma_combo")
        self.cb_firma.addItem(PROFILE_FIRMA_DEFAULT, "")
        for firma in firmen:
            self.cb_firma.addItem(firma.name, firma.id)
        self.inp_firma_regel = _row(form, "Firmen&regel – Betreff oder Text enthält:", QLineEdit(), "Firmenregel",
                                    "Für eine Adresse mit Rechnungen mehrerer Firmen, z. B. „Beispiel B GmbH“; "
                                    "kommagetrennt. Leer = immer diese Firma.", "profile_firma_regel_input")
        self.ck_enabled = describe(QCheckBox("Profil &aktiv"), "Suchprofil aktiv",
                                   "Profil beim Abruf einbeziehen.", object_name="profile_enabled_checkbox")
        self.ck_enabled.setChecked(True)
        form.addRow("", self.ck_enabled)
        self.ck_dkim = describe(QCheckBox("Echt&heit prüfen (DKIM)"), "Echtheit prüfen",
                                "Automatisch gesendet wird nur bei bestandener Echtheitsprüfung; sonst ist der Treffer "
                                "nur ein Vorschlag.", object_name="profile_dkim_checkbox")
        self.ck_dkim.setChecked(True)
        form.addRow("", self.ck_dkim)
        self.lbl_dkim = describe(QLabel(DKIM_AUS), "Hinweis zur Echtheitsprüfung", object_name="profile_dkim_label")
        self.lbl_dkim.setWordWrap(True)
        self.lbl_dkim.hide()
        self.ck_dkim.toggled.connect(self.lbl_dkim.setHidden)
        form.addRow("", self.lbl_dkim)
        layout.addLayout(form)
        self.lbl_error = DialogMeldung(self, "Meldung", "profile_error_label")
        layout.addStretch()
        _ok_cancel(self, fuss, "Profil speichern", "profile_dialog")

        if profile:
            self.inp_name.setText(profile.name)
            self.inp_sender.setText(profile.sender_filter)
            self.inp_subject.setText(profile.subject_filter)
            self.inp_blacklist.setText(profile.blacklist)
            self.inp_body_must.setText(profile.body_must_contain)
            self.inp_body_must_not.setText(profile.body_must_not_contain)
            self.ck_enabled.setChecked(profile.enabled)
            self.ck_dkim.setChecked(profile.dkim_pflicht)
            self.cb_account.setCurrentIndex(max(self.cb_account.findData(profile.account_id), 0))
            self.cb_belegtyp.setCurrentIndex(max(self.cb_belegtyp.findData(profile.belegtyp_id), 0))
            self.cb_firma.setCurrentIndex(max(self.cb_firma.findData(profile.firma_id), 0))
            self.inp_firma_regel.setText(profile.firma_regel)
        self._reichweite_wahl(profile)
        self._zeige_reichweite()
        altbestand = mailanbieter.meldung(self.inp_sender.text().split(","))
        if altbestand:                               # Eintrag aus einer älteren Version: gleich sagen, was fehlt (2u)
            self.lbl_error.setText(altbestand)
            self.inp_sender.setFocus()
            self.inp_sender.selectAll()

    def _reichweite_wahl(self, profile: Optional[InvoiceProfile]) -> None:
        """Beim Anlernen einer Domain: „alle Adressen“ (Vorgabe) oder „nur diese Adresse“ (2u)."""
        domain, adresse = (profile.sender_filter, profile.lern_adresse) if profile else ("", "")
        if self._eigene():                           # eigene Firmen-Domain: eigene Auswahl mit Adressfeld (2z)
            self.inp_eigene.setText(adresse)
            return
        self.wahl = {domain: self.rb_domain, adresse: self.rb_adresse} if adresse else {}
        self._knopftexte(domain, f"Nur diese Adresse{'n' if ',' in adresse else ''}: {adresse}")
        self.rb_domain.setChecked(True)
        for wert, knopf in self.wahl.items():
            knopf.toggled.connect(lambda an, w=wert: self._reichweite_gewaehlt(w) if an else None)

    def _knopftexte(self, domain: str, adresse: str) -> None:
        for knopf, text in ((self.rb_domain, f"Gilt für alle Adressen von {domain}"), (self.rb_adresse, adresse)):
            knopf.setText(text)
            knopf.setAccessibleName(text)

    def _reichweite_gewaehlt(self, wert: str) -> None:
        if self._eigene_zuletzt:                     # die Knöpfe gehören gerade zur eigenen Firmen-Domain
            return
        if self.inp_name.text() in self.wahl:        # Name war nur der Vorschlag
            self.inp_name.setText(wert)
        self.inp_sender.setText(wert)

    # Eigene Firmen-Domain (2z): Das Feld behält die Domain, gespeichert wird je nach Wahl die Adresse darunter.
    def _eigene(self) -> List[str]:
        return mailanbieter.eigene_in(self.inp_sender.text(), self.eigene)

    def _eigene_wahl(self) -> None:
        """Eine neu eingetragene eigene Domain beginnt immer mit „Nur diese Adresse“; eine schon gespeicherte bleibt."""
        eigene = self._eigene()
        if eigene == self._eigene_zuletzt:
            return
        self._eigene_zuletzt = eigene
        if eigene:
            self._knopftexte(", ".join(e.lstrip("@") for e in eigene), "Nur diese Adresse:")
            (self.rb_domain if set(eigene) <= set(self._bestand) else self.rb_adresse).setChecked(True)
        elif self.wahl:                              # zurück zur Auswahl vom Anlernen
            domain, adresse = self.wahl
            self._knopftexte(domain, f"Nur diese Adresse{'n' if ',' in adresse else ''}: {adresse}")
            if self.inp_sender.text() in self.wahl:
                self.wahl[self.inp_sender.text()].setChecked(True)

    def _eigene_adressen(self) -> List[str]:
        """Eingetragene Adressen; „“ für alles, was keine volle Mailadresse ist."""
        werte = [absender_eingabe(t) for t in self.inp_eigene.text().split(",") if t.strip()]
        return [w if "@" in w else "" for w in werte]

    def _nur_adresse(self) -> bool:
        return bool(self._eigene()) and not self.rb_domain.isChecked()

    def absender_filter(self) -> str:
        """Was gespeichert wird: das Feld, bei „Nur diese Adresse“ mit den Adressen statt der eigenen Domain."""
        text = self.inp_sender.text().strip()
        if not self._nur_adresse():
            return text
        eigene, neu, teile = self._eigene(), [a for a in self._eigene_adressen() if a], []
        for teil in filter(None, (t.strip() for t in text.split(","))):
            teile += [teil] if teil.lower() not in eigene else neu
        return ", ".join(dict.fromkeys(teile))

    def _zeige_reichweite(self, *_args) -> None:
        """Für welche Adressen der Eintrag gilt; die Auswahlknöpfe nur, solange einer davon zum Feld passt."""
        self._eigene_wahl()
        eigene, text = bool(self._eigene_zuletzt), self.absender_filter()
        in_wahl = not eigene and self.inp_sender.text() in self.wahl
        for knopf in (self.rb_domain, self.rb_adresse):
            knopf.setHidden(not in_wahl and not eigene)
        for teil in (self.lbl_eigene, self.inp_eigene):
            self._form.setRowVisible(teil, eigene)
        self.inp_eigene.setEnabled(self.rb_adresse.isChecked())
        teile = [t.lstrip("@") for t in mailanbieter.begriffe(text)]
        adressen = [t for t in teile if "@" in t]
        domains = [t for t in teile if "@" not in t and "." in t and not mailanbieter.ist_anbieter(t)]
        saetze = [f"Gilt für alle Adressen von {', '.join(domains)}."] if domains else []
        if adressen:
            saetze.append(f"Gilt nur für {', '.join(adressen)}.")
            anbieter = dict.fromkeys(a.rpartition("@")[2] for a in adressen if mailanbieter.ist_anbieter(
                a.rpartition("@")[2]))
            if anbieter:
                saetze.append(f"{', '.join(anbieter)}: Mail-Anbieter, dort geht nur die volle Mailadresse.")
        self.lbl_reichweite.setText(" ".join(saetze))
        self.lbl_reichweite.setHidden(not saetze or in_wahl)

    def apply_template(self, vorlage_id: str) -> None:
        vorlage = self.library.get(vorlage_id or "")
        if vorlage:
            self.inp_name.setText(vorlage.name)
            self.inp_sender.setText(",".join(d for d, _ in vorlage.domains))
            self.inp_subject.setText(",".join(t for t, _ in vorlage.betreff))

    def accept(self) -> None:
        if self._nur_adresse() and not all(self._eigene_adressen() or [""]):
            self.lbl_error.setText("✖ " + EIGENE_ADRESSE_FEHLT)
            self.inp_eigene.setFocus()               # erst scrollen, wenn die Meldung ihren Platz hat
            QTimer.singleShot(0, self, lambda: self.findChild(QScrollArea, "dialog_scroll").ensureWidgetVisible(
                self.inp_eigene))
            return
        verboten = datev_sperre.anlernen_verboten(self.absender_filter().split(","), self.ziele)
        if verboten:                                 # fest: DATEV (Schleife) und ganze Mail-Anbieter (2u)
            self.lbl_error.setText("✖ " + verboten)
            return
        super().accept()

    def get_profile(self) -> InvoiceProfile:
        name = self.inp_name.text().strip()
        if self._nur_adresse() and name.lower() in self._eigene():       # Name war nur der Vorschlag
            name = ", ".join(self._eigene_adressen())
        return InvoiceProfile(
            id=self.profile.id if self.profile else uuid.uuid4().hex,
            name=name or "Profil",
            account_id=self.cb_account.currentData() or "",
            sender_filter=self.absender_filter(),
            subject_filter=self.inp_subject.text().strip(),
            blacklist=self.inp_blacklist.text().strip(),
            body_must_contain=self.inp_body_must.text().strip(),
            body_must_not_contain=self.inp_body_must_not.text().strip(),
            enabled=self.ck_enabled.isChecked(),
            belegtyp_id=self.cb_belegtyp.currentData() or DEFAULT_BELEGTYP_ID,
            dkim_pflicht=self.ck_dkim.isChecked(),
            firma_id=self.cb_firma.currentData() or "",
            firma_regel=self.inp_firma_regel.text().strip(),
        )


def edit_profile(profile: InvoiceProfile, accounts: List[MailAccount], belegtypen: List[Belegtyp],
                 parent=None, firmen: Sequence[Firma] = (), ziele: Sequence[str] = ()) -> Optional[InvoiceProfile]:
    """„Als Rechnungsabsender anlernen“: vorgeschlagenes Profil prüfen, Belegtyp wählen, speichern."""
    dialog = ProfileDialog(accounts, belegtypen, profile, parent, title="Rechnungsabsender anlernen", firmen=firmen,
                           ziele=ziele)
    return dialog.get_profile() if dialog.exec() == QDialog.DialogCode.Accepted else None


class AbsenderDialog(QDialog):
    """„Absender hinzufügen …“ (2t): nur Adresse oder Domain und Postfach. Danach folgt derselbe Dialog wie beim
    Anlernen im Probelauf (``edit_profile``), mit denselben Prüfungen."""

    def __init__(self, accounts: Sequence[MailAccount], ziele: Sequence[str] = (), parent=None):
        super().__init__(parent)
        self.ziele = ziele
        self.setWindowTitle("Absender hinzufügen")
        fenstergroesse(self, 600, 320)
        layout, fuss = dialog_aufbau(self)
        text = ("Tragen Sie die Mailadresse oder die Domain ein, von der die Rechnungen kommen. Danach prüfen Sie "
                "Betreff, Belegtyp und Firma wie beim Anlernen im Probelauf.")
        intro = describe(QLabel(text), "Erklärung", text, object_name="absender_intro_label")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        self.inp_absender = _row(form, "A&bsender:", QLineEdit(), "Mailadresse oder Domain",
                                 "Eine Mailadresse gilt nur für diese Adresse, eine Domain für alle Adressen dahinter. Bei "
                                 "Mail-Anbietern wie GMX oder Gmail geht nur die volle Mailadresse.",
                                 "absender_input")
        self.inp_absender.setPlaceholderText("rechnung@lieferant.example oder lieferant.example")
        self.cb_account = _row(form, "&Postfach:", QComboBox(), "Postfach", "Postfach, in dem gesucht wird.",
                               "absender_account_combo")
        for account in accounts:
            self.cb_account.addItem(account.name, account.id)
        form.setRowVisible(self.cb_account, len(accounts) > 1)
        layout.addLayout(form)
        self.lbl_error = DialogMeldung(self, "Meldung", "absender_error_label")
        layout.addStretch()
        _ok_cancel(self, fuss, "Weiter zur Prüfung", "absender").button(
            QDialogButtonBox.StandardButton.Ok).setText("&Weiter …")

    def accept(self) -> None:
        wert = self.absender()
        fehler = ("Bitte genau eine Mailadresse oder Domain eintragen, z. B. „rechnung@lieferant.example“ oder "
                  "„lieferant.example“." if not wert else datev_sperre.anlernen_verboten([wert], self.ziele))
        if fehler:
            self.lbl_error.setText("✖ " + fehler)
            self.inp_absender.setFocus()
            return
        super().accept()

    def absender(self) -> str:
        return absender_eingabe(self.inp_absender.text())

    def account_id(self) -> str:
        return self.cb_account.currentData() or ""


class BelegtypDialog(QDialog):
    """Belegtyp (Name, aktiv). Die Zieladressen je Firma stehen im Firmendialog."""

    def __init__(self, belegtyp: Belegtyp, parent=None):
        super().__init__(parent)
        self.belegtyp = belegtyp
        self.setWindowTitle(f"Belegtyp „{belegtyp.name}“")
        fenstergroesse(self, 520, 260)
        layout, fuss = dialog_aufbau(self)
        form = QFormLayout()
        self.inp_name = _row(form, "&Name:", QLineEdit(belegtyp.name), "Name des Belegtyps",
                             "Wie in DATEV Unternehmen online.", "belegtyp_name_input")
        self.ck_active = describe(QCheckBox("Belegtyp &aktiv"), "Belegtyp aktiv",
                                  "Nur aktive Belegtypen erhalten Belege.", object_name="belegtyp_active_checkbox")
        self.ck_active.setChecked(belegtyp.active)
        form.addRow("", self.ck_active)
        hint = QLabel("Die Zieladressen aus DATEV tragen Sie je Firma im Reiter „Firmen“ ein.")
        hint.setWordWrap(True)
        form.addRow(hint)
        layout.addLayout(form)
        layout.addStretch()
        _ok_cancel(self, fuss, "Belegtyp speichern", "belegtyp_dialog")

    def get_result(self) -> Belegtyp:
        return Belegtyp(self.belegtyp.id, self.inp_name.text().strip() or self.belegtyp.name,
                        self.ck_active.isChecked())


def send_test_xrechnung(account: MailAccount, password: str, address: str):
    """Erfundene Muster-XRechnung über das Postfach an das E-Rechnungspostfach senden (nur auf Knopfdruck)."""
    from belegbot.mail.smtp_send import send_beleg
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "BelegBot_Test-XRechnung.xml"
        path.write_bytes(muster_xrechnung())
        return send_beleg(account, password, address, path, path.name,
                          "BelegBot: Test-XRechnung (erfundene Daten, bitte nicht buchen)")


class FirmaDialog(QDialog):
    """Firma: Name, Zieladressen je Belegtyp, Vorlagen, optionales E-Rechnungspostfach.

    Adressen werden nie vorbelegt: Gespeichertes steht gekürzt im grauen Platzhaltertext.
    """

    def __init__(self, firma: Optional[Firma], belegtypen: Sequence[Belegtyp], accounts: Sequence[MailAccount],
                 masked_targets: Dict[str, str], masked_erechnung: str = "", parent=None,
                 library: Optional[Library] = None, other_targets: Sequence[str] = (),
                 password_for: Callable[[str], Optional[str]] = lambda _id: None,
                 test_sender: Callable = send_test_xrechnung, stored_erechnung: Optional[str] = None,
                 bestaetigen: Optional[Callable[[str], bool]] = None,
                 bestaetigen_ziel: Optional[Callable[[], bool]] = None,
                 listen: Sequence[ListenEintrag] = (), firmen: Sequence[Firma] = ()):
        super().__init__(parent)
        self.firma = firma
        self.listen, self.firmen = list(listen), list(firmen)
        self.listen_geaendert = False               # eigene Stichwörter (2l), gespeichert erst mit „OK“
        self.bestaetigen = bestaetigen or self._frage_vorverlegen
        self.bestaetigen_ziel = bestaetigen_ziel or (lambda: bestaetige_fremde_zieladresse(self))
        self.vorverlegt = False                     # früherer Stichtag bestätigt: Probelauf wieder offen
        self.library = library or load_library()
        self.accounts = list(accounts)
        self.other_targets = list(other_targets)
        self.password_for = password_for
        self.test_sender = test_sender
        self.stored_erechnung = stored_erechnung
        self.setWindowTitle(f"Firma „{firma.name}“" if firma else "Firma hinzufügen")
        fenstergroesse(self, 680, 820)
        layout, fuss = dialog_aufbau(self, rollbar=True)
        form = QFormLayout()
        self.inp_name = _row(form, "&Name der Firma:", QLineEdit(firma.name if firma else ""), "Name der Firma",
                             "Wie der Bestand in DATEV Unternehmen online.", "firma_name_input")
        layout.addLayout(form)
        self.wahl_stichtag = StichtagWahl(self)
        self.wahl_stichtag.setzen(st.lesen(firma.stichtag) if firma and firma.stichtag else None)
        layout.addWidget(self.wahl_stichtag)

        t_group = QGroupBox("Zieladressen aus DATEV (Upload Mail, je Belegtyp)")
        t_form = QFormLayout(t_group)
        self.target_inputs: Dict[str, QLineEdit] = {}
        self.target_warnungen: Dict[str, QLabel] = {}
        for belegtyp in belegtypen:
            edit = self._adress_zeile(t_form, f"{belegtyp.name}:", f"Zieladresse {belegtyp.name}",
                                      "Adresse aus DATEV (Upload Mail, Zieladressen für Belegtypen) dieses Bestands.",
                                      f"firma_target_input_{belegtyp.id}", masked_targets.get(belegtyp.id, ""))
            edit.setPlaceholderText("Zieladresse aus DATEV einfügen")
            warnung = describe(QLabel("⚠ " + WARNUNG_ZIEL), "Warnung zur Zieladresse",
                               object_name=f"firma_target_warnung_{belegtyp.id}")
            warnung.setWordWrap(True)
            warnung.setProperty("rolle", "warnung")
            warnung.setVisible(False)
            t_form.addRow("", warnung)
            edit.textChanged.connect(lambda text, w=warnung: w.setVisible(
                is_valid_target(text) and not ist_upload_adresse(text)))
            self.target_inputs[belegtyp.id] = edit
            self.target_warnungen[belegtyp.id] = warnung
        layout.addWidget(t_group)

        group = QGroupBox("Vorlagen für diese Firma (Vorgabe: alle an)")
        group_layout = QVBoxLayout(group)
        self.list_vorlagen = QListWidget()
        describe(self.list_vorlagen, "Vorlagen für diese Firma",
                 "Leertaste: Vorlage an- oder abwählen. Gilt zusätzlich zur Auswahl je Postfach.",
                 object_name="firma_vorlagen_list")
        off = set(firma.vorlagen_aus) if firma else set()
        for vorlage in self.library.vorlagen:
            item = QListWidgetItem(vorlage.label)
            item.setData(Qt.ItemDataRole.UserRole, vorlage.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked if vorlage.id in off else Qt.CheckState.Checked)
            self.list_vorlagen.addItem(item)
        self.list_vorlagen.setFixedHeight(106)         # genau vier Zeilen
        group_layout.addWidget(self.list_vorlagen)
        layout.addWidget(group)

        self.btn_stichwoerter = describe(
            QPushButton("Eigene Stich&wörter …"), "Eigene Stichwörter",
            "Listen „Nie senden“ und „Nur vorschlagen“ für Dokumente, die keine Rechnungen sind.",
            object_name="firma_stichwoerter_button")
        self.btn_stichwoerter.clicked.connect(self.stichwoerter_bearbeiten)
        layout.addWidget(self.btn_stichwoerter, 0, Qt.AlignmentFlag.AlignLeft)

        e_group = QGroupBox("E-Rechnungspostfach (optional)")
        e_form = QFormLayout(e_group)
        self.ck_erechnung = describe(QCheckBox("&XML-Rechnungen an das E-Rechnungspostfach senden"),
                                     "E-Rechnungspostfach verwenden",
                                     "Reine XML-Rechnungen gehen einzeln an diese Adresse. Vorgabe: aus.",
                                     object_name="firma_erechnung_checkbox")
        self.ck_erechnung.setChecked(bool(firma and firma.erechnung_aktiv))
        e_form.addRow(self.ck_erechnung)
        e_form.addRow(erechnung_hinweis("firma_erechnung_hinweis"))
        self.inp_erechnung = self._adress_zeile(
            e_form, "Adresse (E-Rechnun&g):", "Adresse des E-Rechnungspostfachs",
            "Nicht die Upload-Mail-Adresse. Wird im Windows-Anmeldeinformationsspeicher abgelegt und nur gekürzt "
            "angezeigt.", "firma_erechnung_input", masked_erechnung)
        self.inp_erechnung.setPlaceholderText("z. B. rechnungseingang@…  (Adresse des E-Rechnungspostfachs)")
        self.cb_test_account = _row(e_form, "Test senden &über:", QComboBox(), "Postfach für den Testversand",
                                    "Postfach, über das die Test-XRechnung gesendet wird.", "firma_test_account_combo")
        for account in self.accounts:
            self.cb_test_account.addItem(account.name, account.id)
        self.btn_test = describe(QPushButton("Test-XRechnung &senden"), "Test-XRechnung senden",
                                 "Sendet eine selbst erzeugte, erfundene Muster-XRechnung an das E-Rechnungspostfach.",
                                 object_name="firma_test_xrechnung_button")
        self.btn_test.clicked.connect(self.send_test)
        test_zeile = QHBoxLayout()
        test_zeile.addWidget(self.btn_test)
        test_zeile.addStretch()
        e_form.addRow(test_zeile)
        layout.addWidget(e_group)

        hint = QLabel(portal_hinweis())
        hint.setWordWrap(True)
        hint.setObjectName("firma_portal_hint_label")
        describe(hint, "Hinweis zu Anbieter-Portalen", hint.text())
        layout.addWidget(hint)
        self.lbl_error = DialogMeldung(self, "Meldung", "firma_error_label")
        layout.addStretch()
        _ok_cancel(self, fuss, "Firma speichern", "firma_dialog")

    def _adress_zeile(self, form: QFormLayout, label_text: str, name: str, description: str, object_name: str,
                      masked: str) -> QLineEdit:
        """Adressfeld; ist schon eine Adresse gespeichert: „✓ Gespeichert: …“ (gekürzt) mit „Ändern“, erst
        „Ändern“ zeigt das leere Eingabefeld (leer lassen = unverändert)."""
        edit = describe(QLineEdit(), name, description, description, object_name)
        label = QLabel(label_text)
        label.setBuddy(edit)
        if not masked:
            form.addRow(label, edit)
            return edit
        zeile = QWidget()
        box = QHBoxLayout(zeile)
        box.setContentsMargins(0, 0, 0, 0)
        gespeichert = describe(QLabel(f"✓ Gespeichert: {masked}"), f"{name}: gespeichert",
                               f"Gespeichert: {masked}", object_name=f"{object_name}_gespeichert")
        aendern = describe(QPushButton("Ändern"), f"{name} ändern", "Zeigt ein leeres Feld für eine neue Adresse.",
                           object_name=f"{object_name}_aendern")
        label.setBuddy(aendern)
        edit.setVisible(False)

        def oeffnen() -> None:
            gespeichert.setVisible(False)
            aendern.setVisible(False)
            edit.setVisible(True)
            label.setBuddy(edit)
            edit.setFocus()
        aendern.clicked.connect(oeffnen)
        box.addWidget(gespeichert, 1)
        box.addWidget(aendern)
        box.addWidget(edit, 1)
        form.addRow(label, zeile)
        return edit

    def _check(self) -> str:
        for belegtyp_id, edit in self.target_inputs.items():
            address = edit.text().strip()
            if address and not is_valid_target(address):
                return f"Zieladresse „{belegtyp_id}“: Das ist keine gültige Mailadresse."
        address = self.erechnung_address()
        if address:
            targets = self.other_targets + [e.text().strip() for e in self.target_inputs.values() if e.text().strip()]
            return check_erechnung_address(address, targets)
        if self.ck_erechnung.isChecked() and not self.stored_erechnung:
            return "Bitte die Adresse des E-Rechnungspostfachs eintragen oder das Häkchen entfernen."
        return ""

    def accept(self) -> None:
        problem = self._check()
        if problem:
            self.lbl_error.setText("✖ " + problem)
            return
        if any(not ist_upload_adresse(a) for a in self.targets().values()) and not self.bestaetigen_ziel():
            self.lbl_error.setText("⚠ " + WARNUNG_ZIEL)
            return
        alt = st.lesen(self.firma.stichtag) if self.firma else None
        neu = self.wahl_stichtag.stichtag()
        self.vorverlegt = bool(alt and neu < alt)
        if self.vorverlegt and not self.bestaetigen(st.rueckfrage_vorverlegen(neu)):
            return
        super().accept()

    def _frage_vorverlegen(self, text: str) -> bool:
        box = rueckfrage_vorverlegen_box(text, self)
        box.exec()
        return box.clickedButton() is box.btn_ja

    def stichwoerter_bearbeiten(self) -> None:
        from belegbot.ui.stichwort_listen import bearbeite_listen
        neu = bearbeite_listen(self.listen, self.firmen, self)
        if neu is not None:
            self.listen, self.listen_geaendert = neu, True

    def send_test(self) -> None:
        address = self.erechnung_address() or (self.stored_erechnung or "")
        problem = check_erechnung_address(address, self.other_targets) if address else \
            "Bitte zuerst die Adresse des E-Rechnungspostfachs eintragen."
        account = next((a for a in self.accounts if a.id == self.cb_test_account.currentData()), None)
        if not problem and account is None:
            problem = "Bitte zuerst ein Postfach anlegen."
        if problem:
            self.lbl_error.setText("✖ " + problem)
            return
        result = self.test_sender(account, self.password_for(account.id) or "", address)
        self.lbl_error.setText("✔ Test-XRechnung gesendet. Bitte im E-Rechnungspostfach nachsehen."
                               if result.status == "gesendet" else f"✖ Nicht gesendet: {result.detail}")

    def erechnung_address(self) -> str:
        return self.inp_erechnung.text().strip()

    def targets(self) -> Dict[str, str]:
        return {bid: e.text().strip() for bid, e in self.target_inputs.items() if e.text().strip()}

    def get_firma(self) -> Firma:
        return Firma(
            id=self.firma.id if self.firma else uuid.uuid4().hex[:12],
            name=self.inp_name.text().strip() or (self.firma.name if self.firma else "Firma"),
            stichtag=self.wahl_stichtag.stichtag().strftime(st.FORMAT),
            erechnung_aktiv=self.ck_erechnung.isChecked(),
            vorlagen_aus=[self.list_vorlagen.item(i).data(Qt.ItemDataRole.UserRole)
                          for i in range(self.list_vorlagen.count())
                          if self.list_vorlagen.item(i).checkState() != Qt.CheckState.Checked])


def zieladresse_box(parent=None) -> QMessageBox:
    """Rückfrage bei einer Zieladresse ohne ``UPLOAD_DOMAIN``: bewusst bestätigen, kein Verbot."""
    text = WARNUNG_ZIEL + "\n\nNur für Testumgebungen: trotzdem speichern?"
    box = QMessageBox(QMessageBox.Icon.Warning, "BelegBot – Zieladresse prüfen", text, parent=parent)
    describe(box, "Zieladresse prüfen", text, object_name="zieladresse_rueckfrage")
    box.btn_ja = describe(box.addButton("&Trotzdem speichern", QMessageBox.ButtonRole.AcceptRole),
                          "Trotzdem speichern", object_name="zieladresse_trotzdem_button")
    nein = describe(box.addButton("&Zurück", QMessageBox.ButtonRole.RejectRole), "Zurück",
                    object_name="zieladresse_zurueck_button")
    box.setDefaultButton(nein)
    box.setEscapeButton(nein)
    return box_gestalten(box)


def bestaetige_fremde_zieladresse(parent=None) -> bool:
    box = zieladresse_box(parent)
    box.exec()
    return box.clickedButton() is box.btn_ja


def firma_dialog_fuer(conf, secrets, firma: Optional[Firma], parent=None, library: Optional[Library] = None,
                      **kw) -> "FirmaDialog":
    """Firmendialog mit gekürzten gespeicherten Adressen (Einrichtungsbereich und „Bearbeiten“ in der Übersicht)."""
    from belegbot.util import mask_address
    fid = firma.id if firma else ""
    masked = {b.id: mask_address(t) for b in conf.belegtypen if fid and (t := secrets.target_address(fid, b.id))}
    stored = secrets.erechnung_address(fid) if fid else None
    accounts = [a for a in conf.accounts if a.firma_id in ("", fid)] or conf.accounts
    andere = [t for f in conf.firmen for b in conf.belegtypen if (t := secrets.target_address(f.id, b.id))]
    return FirmaDialog(firma, conf.belegtypen, accounts, masked, mask_address(stored) if stored else "", parent,
                       library=library, other_targets=andere, password_for=secrets.password,
                       stored_erechnung=stored, listen=conf.listen, firmen=conf.firmen, **kw)


def firma_dialog_uebernehmen(conf, dialog: "FirmaDialog") -> List[str]:
    """Ergebnis des Firmendialogs in ``conf`` und den Anmeldeinformationsspeicher; Rückgabe: Fehlermeldungen."""
    from belegbot import secret_store
    fehler = []
    new_firma = dialog.get_firma()
    for belegtyp_id, address in dialog.targets().items():
        if not secret_store.set_target_address(new_firma.id, belegtyp_id, address):
            fehler.append("Zieladresse konnte nicht gespeichert werden")
    if dialog.erechnung_address() and not secret_store.set_erechnung_address(new_firma.id, dialog.erechnung_address()):
        fehler.append("Adresse des E-Rechnungspostfachs konnte nicht gespeichert werden")
    if getattr(dialog, "listen_geaendert", False):
        conf.listen = dialog.listen
    old = conf.firma(new_firma.id)
    if old is not None:
        # früherer Stichtag (bestätigt): für die neu erfassten Tage gilt wieder der Probelauf
        new_firma.probelauf_offen = old.probelauf_offen or getattr(dialog, "vorverlegt", False)
        conf.firmen = [new_firma if f.id == new_firma.id else f for f in conf.firmen]
    else:
        new_firma.probelauf_offen = True      # Probelauf vor dem ersten Senden je Firma
        conf.firmen.append(new_firma)
    return fehler


def rueckfrage_vorverlegen_box(text: str, parent=None) -> QMessageBox:
    """Rückfrage beim Vorverlegen des Stichtags; Vorgabe „Abbrechen“ (nichts rückwirkend ohne Bestätigung)."""
    box = QMessageBox(QMessageBox.Icon.Question, "BelegBot – Stichtag vorverlegen", text, parent=parent)
    describe(box, "Stichtag vorverlegen", text, object_name="stichtag_rueckfrage")
    box.btn_ja = describe(box.addButton("&Fortfahren", QMessageBox.ButtonRole.AcceptRole), "Fortfahren")
    nein = describe(box.addButton("&Abbrechen", QMessageBox.ButtonRole.RejectRole), "Abbrechen")
    box.setDefaultButton(nein)
    box.setEscapeButton(nein)
    for knopf in (box.btn_ja, nein):                # Stylesheet-Rand und Fett: Text nie abschneiden
        knopf.setMinimumWidth(knopf.sizeHint().width() + 24)
    return box_gestalten(box)
