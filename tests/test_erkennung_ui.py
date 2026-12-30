"""Oberfläche Stufe 2a: Absender-Übersicht, Profil testen, Anlernen aus dem Probelauf, Vorlagen und
E-Rechnungspostfach im Postfach-Dialog. Nur Attrappen-Loader, kein Netz."""

from __future__ import annotations

from email.message import Message

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel

from belegbot import models as m
from belegbot.erkennung import HeaderInfo, load_library
from belegbot.secret_store import MemorySecretStore
from belegbot.ui.dialogs import AccountDialog, FirmaDialog, ProfileDialog
from belegbot.ui.dry_run import DryRunDialog
from belegbot.ui.erkennung_dialogs import ProfileTestDialog, SenderOverviewDialog
from belegbot.ui.setup_window import SetupWindow
from tests.conftest import make_account
from tests.test_ui_accessibility import _beleg, _unnamed

WORDS = load_library().rechnungswoerter


def _headers():
    signiert = Message()
    signiert["DKIM-Signature"] = "v=1; d=abo.example.org"
    return [HeaderInfo("Abo <r@abo.example.org>", "Ihre Rechnung Dezember", "2026-12-01", "1", kopf=signiert),
            HeaderInfo("Abo <r@abo.example.org>", "Receipt for your payment", "2026-11-01", "2", kopf=signiert),
            HeaderInfo("News <n@news.example.org>", "Neuigkeiten", "2026-12-02", "3", kopf=Message())]


def _overview(qapp, loaded_days=None, editor=lambda p: p):
    def loader(days):
        if loaded_days is not None:
            loaded_days.append(days)
        return _headers()
    return SenderOverviewDialog(make_account(), WORDS, loader, editor, run_async=False)


def test_sender_overview_groups_highlights_and_defaults_to_90_days(qapp):
    days = []
    dialog = _overview(qapp, days)
    assert dialog.spin_days.value() == 90
    dialog.load()
    assert days == [90]
    table = dialog.table
    assert table.rowCount() == 2
    assert table.item(0, 0).text() == "abo.example.org" and table.item(0, 1).text() == "2"
    assert table.item(0, 2).text().startswith("ja") and table.item(0, 0).font().bold()
    assert table.item(1, 2).text() == "" and not table.item(1, 0).font().bold()
    assert "Ihre Rechnung Dezember" in table.item(0, 3).text()
    assert "1 davon rechnungsähnlich" in dialog.lbl_status.text()
    assert _unnamed(dialog) == []


def test_sender_overview_learn_and_never_by_button_and_context_menu(qapp):
    seen = []
    dialog = _overview(qapp, editor=lambda p: seen.append(p) or p)
    dialog.load()
    dialog.table.selectRow(0)
    dialog.btn_learn.click()
    assert seen[0].sender_filter == "abo.example.org" and "Rechnung" in seen[0].subject_filter
    assert dialog.new_profiles == seen
    menu = dialog.build_menu(1)
    assert [a.text() for a in menu.actions()] == ["Als Rechnungsabsender &anlernen", "&Nie senden"]
    menu.actions()[1].trigger()
    assert dialog.new_exclusions[0].key == "absender:news.example.org"


def test_sender_overview_cancelled_editor_learns_nothing(qapp):
    dialog = _overview(qapp, editor=lambda p: None)
    dialog.load()
    dialog.learn_row(0)
    assert dialog.new_profiles == []


def test_sender_overview_shows_error_in_plain_text(qapp):
    def broken(days):
        raise TimeoutError("timed out")
    dialog = SenderOverviewDialog(make_account(), WORDS, broken, lambda p: p, run_async=False)
    dialog.load()
    assert "Keine Verbindung zum Postfach-Server" in dialog.lbl_status.text()      # kein Testknopf (2i)


def test_profile_test_dialog_shows_hits_and_dkim(qapp):
    profile = m.InvoiceProfile(id="p", name="Abo", account_id="acc-1", sender_filter="abo.example.org")
    days = []
    dialog = ProfileTestDialog(profile, lambda d: days.append(d) or _headers(), run_async=False)
    dialog.spin_days.setValue(30)
    dialog.load()
    assert days == [30] and dialog.table.rowCount() == 3
    assert dialog.table.item(0, 3).text() == "signiert, Prüfung beim Abruf"      # nie „bestätigt“ ohne Prüfung
    assert dialog.table.item(2, 3).text() == "keine Signatur, nur Vorschlag"
    assert "3 Treffer in den letzten 30 Tagen" in dialog.lbl_status.text()
    assert _unnamed(dialog) == []


def test_dry_run_learn_and_never_for_suggestion(qapp):
    suggestion = _beleg(1, status=m.VORSCHLAG, path="")
    suggestion.kind, suggestion.sender, suggestion.subject = "vorschlag", "Abo <r@abo.example.org>", "Ihre Rechnung"
    learned = []
    dialog = DryRunDialog([suggestion, _beleg(2)], m.Config(), profile_editor=lambda p: learned.append(p) or p,
                          words=WORDS, opener=lambda p: True)
    assert not dialog.table.item(0, 0).flags() & Qt.ItemFlag.ItemIsUserCheckable   # nicht anhakbar
    assert [b.id for b in dialog.selected_belege()] == ["b2"]
    dialog.table.selectRow(0)
    dialog.btn_learn.click()
    assert learned[0].sender_filter == "abo.example.org" and learned[0].subject_filter == "Rechnung"
    assert dialog.new_profiles == learned and "angelegt" in dialog.belege[0].detail
    actions = [a.text() for a in dialog.build_menu(0).actions()][:3]                  # danach: Dokumentart (2l)
    assert actions == ["&Vorschau", "Als Rechnungsabsender an&lernen",
                       "Diesen Absender &nie senden"]                                  # eine Firma: kein Zuordnen
    dialog.exclude_row(0)
    assert dialog.new_exclusions[0].key == "absender:r@abo.example.org"
    assert _unnamed(dialog) == []


def test_account_dialog_templates_default_on_and_firma_preselected(qapp):
    firmen = [m.Firma("firma-1", "Firma 1"), m.Firma("firma-2", "Firma 2")]
    dialog = AccountDialog(firmen=firmen)
    lst = dialog.list_vorlagen
    assert lst.count() == len(load_library().vorlagen)
    assert all(lst.item(i).checkState() == Qt.CheckState.Checked for i in range(lst.count()))
    assert any("(ungeprüft)" in lst.item(i).text() for i in range(lst.count()))
    assert not hasattr(dialog, "ck_erechnung")          # E-Rechnungspostfach gehört jetzt zur Firma
    lst.item(0).setCheckState(Qt.CheckState.Unchecked)
    dialog.alias_inputs["firma-2"].setText("B@Firma-b.example, info@firma-b.example")
    account, _ = dialog.get_account()
    assert account.vorlagen_aus == [lst.item(0).data(Qt.ItemDataRole.UserRole)] and account.firma_id == "firma-1"
    assert account.empfaenger_firmen == {"b@firma-b.example": "firma-2", "info@firma-b.example": "firma-2"}
    assert _unnamed(dialog) == []


def test_firma_dialog_epostfach_placeholder_and_plausibility(qapp):
    target = "ziel-test@uploadmail.datev.de"  # erfundene Zieladresse. leak-gate: ok
    dialog = FirmaDialog(m.Firma("firma-1", "Firma 1", erechnung_aktiv=True), list(m.DEFAULT_BELEGTYPEN), [], {},
                         masked_erechnung="er…2@postfach.example.invalid", other_targets=["ziel@ziel.example.invalid"],
                         stored_erechnung="erechnung-a1b2@postfach.example.invalid")
    gespeichert = dialog.findChild(QLabel, "firma_erechnung_input_gespeichert")      # 2j: Zeile statt Platzhalter
    assert gespeichert.text() == "✓ Gespeichert: er…2@postfach.example.invalid"
    assert dialog.inp_erechnung.text() == ""                       # nie vorbelegt
    for value, expected in (("keine-adresse", "keine gültige"), (target, "Upload-Mail-Adresse"),
                            ("ZIEL@ziel.example.invalid", "schon als Zieladresse")):
        dialog.inp_erechnung.setText(value)
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted and expected in dialog.lbl_error.text(), value
    assert "reportaproblem.apple.com" in dialog.findChild(object, "firma_portal_hint_label").text()
    assert _unnamed(dialog) == []


def test_firma_dialog_sends_invented_test_xrechnung(qapp):
    from belegbot.erechnung import invoice_key, muster_xrechnung
    from belegbot.mail.smtp_send import SendResult
    sent = []
    account = make_account()
    dialog = FirmaDialog(m.Firma("firma-1", "Firma 1"), list(m.DEFAULT_BELEGTYPEN), [account], {},
                         password_for=lambda _id: "pw",
                         test_sender=lambda acc, pw, adr: sent.append((acc.id, pw, adr)) or SendResult("gesendet"))
    dialog.btn_test.click()
    assert sent == [] and "zuerst die Adresse" in dialog.lbl_error.text()
    dialog.inp_erechnung.setText("erechnung-a1b2@postfach.example.invalid")
    dialog.btn_test.click()
    assert sent == [("acc-1", "pw", "erechnung-a1b2@postfach.example.invalid")] and "✔" in dialog.lbl_error.text()
    assert invoice_key(muster_xrechnung()) == ("BELEGBOT-TEST-0001", "2026-12-11", "11.90")


def test_send_test_xrechnung_to_local_smtp(smtp_server):
    import email
    from belegbot.erechnung import muster_xrechnung
    from belegbot.ui.dialogs import send_test_xrechnung
    result = send_test_xrechnung(make_account(smtp_port=smtp_server.port), "pw",
                                 "erechnung-a1b2@postfach.example.invalid")
    assert result.status == "gesendet"
    envelope = smtp_server.sink.envelopes[0]
    assert envelope.rcpt_tos == ["erechnung-a1b2@postfach.example.invalid"]
    parts = [p for p in email.message_from_bytes(envelope.content).walk() if p.get_filename()]
    assert len(parts) == 1 and parts[0].get_content_type() == "application/xml"
    assert parts[0].get_payload(decode=True) == muster_xrechnung()          # genau ein Anhang, byte-gleich
    assert b"erfundene Daten" in parts[0].get_payload(decode=True)


def test_profile_dialog_uses_library_and_dkim_checkbox(qapp):
    dialog = ProfileDialog([make_account()], list(m.DEFAULT_BELEGTYPEN))
    dialog.cb_template.setCurrentIndex(dialog.cb_template.findData("paddle"))
    assert dialog.inp_sender.text() == "paddle.com" and "Payment confirmed" in dialog.inp_subject.text()
    assert dialog.ck_dkim.isChecked()
    dialog.ck_dkim.setChecked(False)
    assert dialog.get_profile().dkim_pflicht is False


def test_setup_window_saves_epostfach_only_in_keyring(qapp, tmp_path, monkeypatch, isolated_home):
    win = SetupWindow(config_path=tmp_path / "c.json", secrets=MemorySecretStore({}, {}),
                      ledger_path=tmp_path / "l.json")
    address = "erechnung-a1b2@postfach.example.invalid"
    target = "a1b2c3d4-0000-4000-8000-00000000000b@ziel.example.invalid"

    def fake_exec(self):
        self.inp_name.setText("Firma B")
        self.target_inputs["rechnungseingang"].setText(target)
        self.ck_erechnung.setChecked(True)
        self.inp_erechnung.setText(address)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(FirmaDialog, "exec", fake_exec)
    win._edit_firma_dialog(None)                        # „Neu“ gibt es seit 2t nicht mehr, der Dialog bleibt gleich
    firma = win.conf.firmen[-1]
    assert firma.name == "Firma B" and firma.erechnung_aktiv and len(win.conf.firmen) == 2
    assert isolated_home[f"erechnung:firma:{firma.id}"] == address
    assert isolated_home[f"zieladresse:{firma.id}:rechnungseingang"] == target
    text = (tmp_path / "c.json").read_text(encoding="utf-8")
    assert address not in text and target not in text
    assert win.findChild(object, "account_overview_button") and win.findChild(object, "profile_test_button")
    win.close()


def test_setup_window_applies_learned_profiles_from_overview(qapp, tmp_path, monkeypatch):
    win = SetupWindow(config_path=tmp_path / "c.json", secrets=MemorySecretStore({"acc-1": "x"}, {}),
                      ledger_path=tmp_path / "l.json")
    win.conf.accounts.append(make_account())
    win.refresh_all()
    win.list_accounts.setCurrentRow(0)
    monkeypatch.setattr(win, "_header_loader", lambda account, profile=None: lambda days: _headers())

    def fake_exec(self):
        self.run_async = False
        self.load()
        self.learn_row(0)
        self.never_row(1)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(SenderOverviewDialog, "exec", fake_exec)
    monkeypatch.setattr(win, "_profile_editor", lambda p: p)
    win.show_sender_overview()
    assert [p.sender_filter for p in win.conf.profiles] == ["abo.example.org"]
    assert [e.key for e in win.conf.exclusions] == ["absender:news.example.org"]
    assert "abo.example.org" in (tmp_path / "c.json").read_text(encoding="utf-8")
    win.close()
