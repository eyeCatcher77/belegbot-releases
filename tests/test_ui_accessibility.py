"""Oberfläche: Barrierefreiheit, Tastatur, Probelauf-Dialog, Einrichtungsdialoge (übernommen und angepasst)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QShortcut
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton, QCheckBox, QComboBox, QDialog, QLabel, QLineEdit, QListWidget, QSpinBox, QTableWidget,
)

from belegbot import models as m
from belegbot.mail.autodetect import ServerSettings
from belegbot.secret_store import MemorySecretStore
from belegbot.ui.dialogs import AccountDialog, BelegtypDialog, FirmaDialog, ProfileDialog
from belegbot.ui import dry_run
from belegbot.ui.dry_run import DryRunDialog
from belegbot.ui.setup_window import SHORTCUTS, SetupWindow
from belegbot.ui.widgets import AboutDialog, AccessibleListWidget, ShortcutsDialog

ROOT = Path(__file__).resolve().parents[1]
INTERACTIVE = (QAbstractButton, QLineEdit, QComboBox, QSpinBox, QCheckBox, QListWidget, QTableWidget)


def _unnamed(widget):
    found = {id(w): w for cls in INTERACTIVE for w in widget.findChildren(cls)}.values()
    return [f"{type(w).__name__}:{w.objectName()}" for w in found
            if not w.accessibleName() and not w.objectName().startswith("qt_")
            and type(w).__name__ not in ("QTabBar", "QToolButton")]


@pytest.fixture
def window(qapp, tmp_path):
    win = SetupWindow(config_path=tmp_path / "config.json", secrets=MemorySecretStore({}, {}),
                      ledger_path=tmp_path / "ledger.json")
    yield win
    win.close()


def _beleg(i, status=m.NEU, path="ausgang.pdf", **kw):
    return m.Beleg(id=f"b{i}", account_id="a", profile_id="p", profile_name="Shop", belegtyp_id="rechnungseingang",
                   sender="Shop <rechnung@shop.example.com>", subject=f"Rechnung {i}", date="2026-12-03",
                   message_id_hash=f"h{i}", content_hash=f"c{i}", kind="anhang", filename=f"Shop_{i}.pdf",
                   path=path, status=status, key=f"pdf:c{i}", selected=status == m.NEU,
                   **{"firma_id": m.DEFAULT_FIRMA_ID, **kw})


# ---------- Hauptfenster ----------

def test_main_window_controls_have_accessible_names(window):
    assert _unnamed(window) == []


def test_main_window_menu_bar_structure_and_mnemonics(window):
    """Stufe 2n: keine Menüleiste mehr; alle früheren Einträge samt Kürzeln stehen unter „…“ im Kopf."""
    assert window.menuBar().actions() == []
    shortcuts = {a.text(): a.shortcut().toString() for a in window.menu_mehr.actions() if not a.isSeparator()}
    assert shortcuts["&Probelauf"] == "Ctrl+P" and shortcuts["&Jetzt senden"] == "F5"
    assert shortcuts["&Beenden"] == "Ctrl+Q"


def test_main_window_tab_navigation_and_status_bar(window):
    tabs = window.tabs
    assert [tabs.tabText(i) for i in range(tabs.count())] == ["&Firmen", "&Postfächer", "Absende&r", "&Belegtypen",
                                                             "&Ausnahmen", "Betri&eb", "Pr&otokoll"]
    shortcuts = {sc.key().toString(): sc for sc in window.findChildren(QShortcut)}
    shortcuts["Ctrl+PgDown"].activated.emit()
    assert tabs.currentIndex() == 1
    shortcuts["Ctrl+PgUp"].activated.emit()
    shortcuts["Ctrl+PgUp"].activated.emit()
    assert tabs.currentIndex() == tabs.count() - 1
    assert window.statusBar().objectName() == "main_status_bar"


def test_primary_actions_expose_context(window):
    for name in ("dry_run_button", "run_button", "account_add_button", "account_test_button", "manual_list",
                 "protocol_table", "log_view"):
        widget = window.findChild(object, name)
        assert widget is not None, name
        assert widget.accessibleName(), name


def test_firma_list_and_dialog_show_masked_target_only(qapp, tmp_path):
    secrets = MemorySecretStore({}, {"rechnungseingang":          # neue Einrichtung: Kennung je Anlage (2k)
                                     "a1b2c3d4-1111-2222-3333-444444444001@ziel.example.invalid"})
    win = SetupWindow(config_path=tmp_path / "c.json", secrets=secrets, ledger_path=tmp_path / "l.json")
    assert "1 Zieladresse" in win.list_firmen.item(0).text() and "@" not in win.list_firmen.item(0).text()
    assert "(inaktiv)" in win.list_belegtypen.item(1).text() and "@" not in win.list_belegtypen.item(0).text()
    dialog = win.make_firma_dialog(win.conf.firmen[0])
    edit = dialog.target_inputs["rechnungseingang"]
    gespeichert = dialog.findChild(QLabel, "firma_target_input_rechnungseingang_gespeichert")   # 2j
    assert edit.text() == "" and gespeichert.text() == "✓ Gespeichert: a1b2c3d4-…001@ziel.example.invalid"
    assert "1111-2222" not in edit.placeholderText() + gespeichert.text()
    win.close()


def test_forced_dry_run_dialog_cancel_sends_nothing(window, monkeypatch):
    sent = []
    monkeypatch.setattr(window, "start_send", sent.append)
    monkeypatch.setattr(DryRunDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    window._pending_dry_run = True
    window.on_collected([_beleg(1)])
    assert sent == [] and "nichts gesendet" in window.statusBar().currentMessage()


def test_dry_run_dialog_accept_sends_only_selected(window, monkeypatch):
    sent = []
    monkeypatch.setattr(window, "start_send", sent.append)
    monkeypatch.setattr(DryRunDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    asked = []
    monkeypatch.setattr(dry_run, "frage_nicht_gesendet", lambda parent, count: asked.append(count) or True)
    belege = [_beleg(1), _beleg(2)]
    belege[1].selected = False
    window._pending_dry_run = True
    window.on_collected(belege)
    assert [b.id for b in sent[0]] == ["b1"]
    # Probelauf im Einrichtungsbereich: abgewählter Beleg einzeln auf die Ausnahmeliste (Stufe 2e-2)
    assert asked == [1]
    assert [(e.key, e.label.split(" – ")[0]) for e in window.conf.exclusions] == [("pdf:c2", dry_run.NICHT_GESENDET)]
    assert window.list_exclusions.count() == 1


def test_first_sent_beleg_ends_forced_dry_run(window):
    assert not window.conf.settings.first_run_done
    window.on_sent([_beleg(1, status=m.GESENDET)])
    assert window.conf.settings.first_run_done
    assert (Path(window.config_path)).is_file()


def test_rejection_does_not_end_forced_dry_run(window):
    window.on_sent([_beleg(1, status=m.ABGEWIESEN)])
    assert not window.conf.settings.first_run_done


def test_manual_list_shows_xml_invoices(window):
    window.show_manual([_beleg(1, status=m.MANUELL, source_name="xrechnung.xml"), _beleg(2)])
    assert window.list_manual.rowCount() == 1 and "xrechnung.xml" in window.list_manual.item(0, 2).text()


# ---------- Probelauf ----------

def test_dry_run_dialog_accessibility(qapp):
    dialog = DryRunDialog([_beleg(1), _beleg(2, status=m.MANUELL, source_name="x.xml")], m.Config(), first_run=True)
    assert _unnamed(dialog) == []
    assert "Erster Lauf" in dialog.findChild(QLabel, "dry_run_intro_label").text()
    assert dialog.findChild(QListWidget, "dry_run_manual_list").count() == 1


def test_dry_run_space_toggles_and_enter_previews(qapp, tmp_path):
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    opened = []
    dialog = DryRunDialog([_beleg(1, path=str(pdf))], m.Config(), opener=opened.append)
    dialog.show()
    dialog.table.setCurrentCell(0, 1)
    QTest.keyClick(dialog.table, Qt.Key.Key_Space)
    assert dialog.selected_belege() == [] and dialog.btn_send.text().replace("&", "") == "Ohne Senden bestätigen"
    QTest.keyClick(dialog.table, Qt.Key.Key_Space)
    assert len(dialog.selected_belege()) == 1 and dialog.btn_send.isEnabled()
    QTest.keyClick(dialog.table, Qt.Key.Key_Return)
    assert opened == [str(pdf)]
    dialog.close()


def test_dry_run_rows_not_sendable_have_no_checkbox(qapp):
    dialog = DryRunDialog([_beleg(1, status=m.DUBLETTE), _beleg(2, status=m.BEIGABE)], m.Config())
    for row in range(2):
        assert not dialog.table.item(row, 0).flags() & Qt.ItemFlag.ItemIsUserCheckable
    dialog.btn_all.click()
    assert dialog.selected_belege() == []


def test_dry_run_never_send_adds_exclusion(qapp):
    dialog = DryRunDialog([_beleg(1)], m.Config())
    dialog.table.setCurrentCell(0, 1)
    dialog.btn_never.click()
    assert [e.key for e in dialog.new_exclusions] == ["pdf:c1"]
    assert dialog.belege[0].status == m.AUSGESCHLOSSEN and dialog.selected_belege() == []


def test_dry_run_shows_each_attachment_separately(qapp):
    belege = [_beleg(1), _beleg(2, status=m.BEIGABE, source_name="AGB.pdf")]
    dialog = DryRunDialog(belege, m.Config())
    assert dialog.table.rowCount() == 2
    assert "AGB.pdf" in dialog.table.item(1, 5).text()


# ---------- Dialoge ----------

def test_account_dialog_accessibility_and_buddies(qapp):
    dialog = AccountDialog()
    assert _unnamed(dialog) == []
    buddies = [lbl.buddy() for lbl in dialog.findChildren(QLabel) if lbl.buddy() is not None]
    assert len(buddies) >= 8


def test_account_dialog_detects_provider_from_address(qapp):
    dialog = AccountDialog()
    dialog.inp_email.setText("jemand@gmx.de")  # erfundene Adresse. leak-gate: ok
    dialog.detect_servers()
    account, _ = dialog.get_account()
    assert account.imap_host == "imap.gmx.net" and account.smtp_host == "mail.gmx.net"
    assert dialog.lbl_hint.text() == ""          # keine graue Dauerzeile mehr; Hilfe nur als Tipp nach dem Test (2k)


def test_account_dialog_online_lookup_only_on_button(qapp):
    calls = []

    def lookup(address):
        calls.append(address)
        return ServerSettings("eigene-domain.example", "imap.eigene-domain.example", 993,
                              "smtp.eigene-domain.example", 587, "starttls")

    dialog = AccountDialog(online_lookup=lookup)
    dialog.inp_email.setText("info@eigene-domain.example")
    dialog.detect_servers()
    assert calls == []
    dialog.btn_lookup.click()
    assert calls == ["info@eigene-domain.example"]
    assert dialog.get_account()[0].smtp_security == "starttls"


def test_account_dialog_test_button_shows_plain_message(qapp):
    dialog = AccountDialog(tester=lambda account, pw: (False, "Anmeldung abgelehnt. Bitte Benutzername prüfen."))
    dialog.btn_test.click()
    assert dialog.lbl_result.text().startswith("✖ Anmeldung abgelehnt")


def test_profile_dialog_accessibility_and_belegtyp(qapp):
    conf = m.Config(accounts=[m.MailAccount(id="a", name="A")])
    dialog = ProfileDialog(conf.accounts, conf.belegtypen)
    assert _unnamed(dialog) == []
    dialog.findChild(QLineEdit, "profile_name_input").setText("Shop")
    assert dialog.get_profile().belegtyp_id == "rechnungseingang"


def test_belegtyp_dialog_has_no_target_field(qapp):
    dialog = BelegtypDialog(m.Belegtyp("rechnungseingang", "Rechnungseingang"))
    assert _unnamed(dialog) == [] and not hasattr(dialog, "inp_target")
    dialog.inp_name.setText("Eingang")
    assert dialog.get_result() == m.Belegtyp("rechnungseingang", "Eingang", True)


def test_firma_dialog_rejects_invalid_target(qapp):
    dialog = FirmaDialog(m.Firma("firma-1", "Firma 1"), list(m.DEFAULT_BELEGTYPEN), [], {})
    assert _unnamed(dialog) == []
    dialog.target_inputs["rechnungseingang"].setText("keine-adresse")
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted and "keine gültige" in dialog.lbl_error.text()


def test_shortcuts_dialog_content_and_escape(qapp):
    dialog = ShortcutsDialog(SHORTCUTS)
    assert dialog.objectName() == "shortcuts_help_dialog"
    assert dialog.table.rowCount() == len(SHORTCUTS)
    dialog.show()
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert not dialog.isVisible()


def test_about_dialog_accessibility_attributes_and_escape(qapp):
    dialog = AboutDialog()
    for name in ("about_license_label", "about_egress_label", "about_warranty_label"):
        assert dialog.findChild(QLabel, name) is not None
    assert "Stefan Diller" in dialog.findChild(QLabel, "about_license_label").text()
    dialog.show()
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert not dialog.isVisible()


def test_accessible_list_widget_keyboard_navigation(qapp):
    edited, deleted = [], []
    lst = AccessibleListWidget(on_edit_callback=edited.append, on_delete_callback=lambda: deleted.append(1))
    lst.addItem("Eintrag")
    lst.setCurrentRow(0)
    QTest.keyClick(lst, Qt.Key.Key_Return)
    QTest.keyClick(lst, Qt.Key.Key_Delete)
    assert len(edited) == 1 and deleted == [1]


def test_german_ui_texts_use_real_umlauts():
    pattern = re.compile(r"\b(fuer|Schliessen|schliessen|Loeschen|loeschen|Pruefen|pruefen|Oeffnen|Postfaecher|"
                         r"Gebuehr|waehlen|ueber|Ueber|Kuerzel|moeglich|zurueck)\b")
    hits = []
    for path in (ROOT / "belegbot").rglob("*.py"):
        for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            line = re.sub(r"\"[a-z0-9:./_-]*-fuer-[a-z0-9:./_-]*\"", "", line)   # Pfade in Hilfe-Adressen (2k)
            if pattern.search(line):
                hits.append(f"{path.name}:{no}")
    assert hits == []
