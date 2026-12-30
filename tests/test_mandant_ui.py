"""Übersicht, Kennwortschutz des Einrichtungsbereichs, Firma im Probelauf, Reiter „Betrieb“.

Nur erfundene Daten; Abruf und Versand über Attrappen, kein Netz, keine echte Aufgabenplanung.
"""

from __future__ import annotations

from datetime import date

import pytest
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import QDialog, QMainWindow, QPushButton

from belegbot import config as cfg
from belegbot import kennwort
from belegbot import models as m
from belegbot import zustand as zs
from belegbot.ledger import Ledger
from belegbot.mail.smtp_send import SendResult
from belegbot.secret_store import MemorySecretStore
from belegbot.store import load_config, save_config
from belegbot.ui.dry_run import DryRunDialog
from belegbot.ui.mandant import KennwortDialog, MandantWindow, last_run_sentence, month_sentence
from belegbot.ui.setup_window import SetupWindow
from tests.conftest import fetch_from, make_account, make_context
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung_pdf
from tests.test_ui_accessibility import _beleg, _unnamed

FIRMEN = [m.Firma("fa", "Alpha GmbH"), m.Firma("fb", "Beta GmbH")]


@pytest.fixture
def paths(tmp_path):
    return eingerichtet(tmp_path)


def eingerichtet(tmp_path):
    """Zwei Firmen, eingerichtet, ein Fehler bei Beta und eine E-Rechnung zum Selbsthochladen (auch für test_tray)."""
    conf = m.Config(accounts=[make_account()], firmen=[m.Firma(f.id, f.name) for f in FIRMEN])
    conf.settings.first_run_done = True
    conf.settings.haftung_bestaetigt = "2026-12-01T09:00:00"
    conf.settings.haftung_fassung = cfg.HAFTUNG_FASSUNG
    conf.settings.assistent_erledigt = ["firma", "absender", "betrieb"]
    conf.settings.einrichtung_hash = kennwort.hash_password("Richtig-123", 1000)
    conf.settings.support_contact = "Telefon 0000 000000"
    save_config(conf, tmp_path / "c.json")
    ledger = Ledger(tmp_path / "l.json")
    for key, firma in (("k1", "fa"), ("k2", "fa"), ("k3", "fb")):
        ledger.finish(ledger.begin(key, firma_id=firma), "gesendet")
    state = zs.Zustand()
    zs.update_from_run(state, conf, [_beleg(1, status=m.MANUELL, source_name="xrechnung.xml", firma_id="fb")],
                       [("fb", "Postfach „Beta“: Anmeldung abgelehnt")])
    state.letzter_abruf = "2026-12-11T14:05:00"
    zs.save(state, tmp_path / "z.json")
    return {"config_path": tmp_path / "c.json", "ledger_path": tmp_path / "l.json", "zustand_path": tmp_path / "z.json"}


def _window(paths, **kw):
    month = Ledger(paths["ledger_path"]).entries[0].finished[:7]
    return MandantWindow(secrets=MemorySecretStore({}, {}), today=date.fromisoformat(month + "-15"), **paths, **kw)


def test_mandant_view_shows_ampel_counter_last_run_and_manual_list(qapp, paths):
    win = _window(paths)
    assert isinstance(win, QMainWindow) and win.menuBar().actions() == []          # keine Menüs
    names = [f.accessibleName() for f in win.firma_frames]
    assert names[0].startswith("Alpha GmbH: Alles in Ordnung") and "wurden 2 Belege" in names[0]
    assert names[1].startswith("Beta GmbH: Abruf fehlgeschlagen") and "Anmeldung abgelehnt" in names[1]
    assert "wurde 1 Beleg" in names[1]
    assert win.findChild(object, "mandant_ampel_fb").property("rolle") == "ampel_rot"
    assert win.error_box.text().startswith("Beta GmbH: ") and "Anmeldung abgelehnt" in win.error_box.text()
    assert "Passwort" in win.lbl_was_tun.text() and "0000" not in win.lbl_was_tun.text()
    assert win.findChild(object, "mandant_status_titel").text() == "Abruf fehlgeschlagen"
    assert win.lbl_last.text() == "Letzter Abruf am 11.12.2026 um 14:05 Uhr · Kein automatischer Abruf eingestellt" and win.lbl_last.isHidden()
    assert win.lbl_manuell.text() == "1 E-Rechnung bitte selbst in DATEV hochladen"     # seit 2g: Hinweis statt Liste
    assert win.findChild(object, "mandant_intro").text() == \
        "Sendet Ihre Rechnungs-Mails automatisch an DATEV Unternehmen online."
    buttons = [b.text() for b in win.findChildren(QPushButton) if not b.isHidden()]
    assert buttons == ["", "Einstellungen", "Erneut versuchen", "Anzeigen",                   # seit 2g: Umschalter
                       "+  Weitere Firma hinzufügen"]
    assert win.btn_run.isEnabled() and win.btn_run.isDefault()
    assert _unnamed(win) == []
    win.close()


def test_mandant_view_not_ready_without_setup(qapp, tmp_path):
    win = MandantWindow(config_path=tmp_path / "leer.json", ledger_path=tmp_path / "l.json",
                        zustand_path=tmp_path / "z.json", secrets=MemorySecretStore({}, {}))
    assert not win.btn_run.isEnabled() and "erst, wenn die Einrichtung abgeschlossen" in win.lbl_status.text()
    assert win.findChild(object, "mandant_ampel_setup").property("rolle") == "ampel_grau"
    assert win.lbl_last.text() == "Es wurde noch nicht abgerufen."
    win.close()


def test_sentences():
    assert month_sentence(0) == "Diesen Monat wurden 0 Belege an DATEV übermittelt."
    assert month_sentence(1) == "Diesen Monat wurde 1 Beleg an DATEV übermittelt."
    assert last_run_sentence("") == "Es wurde noch nicht abgerufen."


def _shortcut(win):
    return {sc.key().toString(): sc for sc in win.findChildren(QShortcut)}["Ctrl+Shift+E"]


def _enter_password(value):
    def run(self):
        assert not self.set_new                              # festlegen nur noch im Assistenten
        self.inp_password.setText(value)
        self.accept()
        return self.result()
    return run


def test_setup_checks_password_when_set(qapp, paths, monkeypatch):
    opened = []

    class FakeSetup(QMainWindow):
        pass

    win = _window(paths, setup_factory=lambda: opened.append(1) or FakeSetup(),
                  assistent_factory=lambda: pytest.fail("Einrichtung ist abgeschlossen: kein Assistent"))
    monkeypatch.setattr(KennwortDialog, "exec", _enter_password("falsch"))
    _shortcut(win).activated.emit()
    assert opened == []                                      # falsches Kennwort: Einrichtung bleibt zu
    monkeypatch.setattr(KennwortDialog, "exec", _enter_password("Richtig-123"))
    _shortcut(win).activated.emit()
    assert opened == [1]
    win.setup_window.close()
    qapp.processEvents()
    win.close()


def test_password_dialog_wrong_password_pauses_and_has_names(qapp):
    dialog = KennwortDialog(stored_hash=kennwort.hash_password("Richtig-123", 1000))
    assert _unnamed(dialog) == []
    dialog.inp_password.setText("falsch")
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted and "stimmt nicht" in dialog.lbl_error.text()
    assert not dialog.btn_ok.isEnabled() and dialog.inp_password.text() == ""
    setter = KennwortDialog(set_new=True)
    setter.inp_password.setText("kurz")
    setter.inp_repeat.setText("kurz")
    setter.accept()
    assert "mindestens" in setter.lbl_error.text() and setter.new_hash == ""


def test_run_now_sends_and_updates_view(qapp, paths, tmp_path):
    pdf = rechnung_pdf("M-1")
    sent = []

    def factory(log, should_stop):
        ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": [build_mail(attachments=[("r.pdf", pdf,
                                                                                           "application/pdf")])]}),
                           ledger_path=paths["ledger_path"], firmen=[m.Firma(f.id, f.name) for f in FIRMEN],
                           targets={"fa:rechnungseingang": "ziel-a@ziel.example.invalid"})
        ctx.conf.accounts[0].firma_id = "fa"
        ctx.send = lambda *a: sent.append(a) or SendResult("gesendet", 250, "")
        return ctx
    win = _window(paths, context_factory=factory)
    win.btn_run.click()
    win.worker.wait(10000)
    qapp.processEvents()
    assert len(sent) == 1 and "1 Beleg wurde an" in win.lbl_status.text()
    assert "wurden 3 Belege" in win.firma_frames[0].accessibleName()
    assert zs.load(paths["zustand_path"]).fehler("fb") == []                 # Fehler aus dem alten Lauf ist weg
    win.close()


# ---------- Probelauf: Firma zuordnen ----------
def test_dry_run_assigns_firma_and_remembers(qapp, tmp_path):
    conf = m.Config(firmen=[m.Firma(f.id, f.name) for f in FIRMEN])
    offen = _beleg(1, status=m.FIRMA_OFFEN, firma_id="")
    offen.selected = False
    dialog = DryRunDialog([offen, _beleg(2)], conf, firma_chooser=lambda b: ("fb", True))
    assert [b.id for b in dialog.selected_belege()] == ["b2"]
    assert dialog.table.item(0, 8).text() == "– offen –"
    dialog.assign_firma_row(1)                                   # nur Zeilen „nicht eindeutig“
    assert dialog.new_zuordnungen == []
    dialog.assign_firma_row(0)
    assert offen.firma_id == "fb" and offen.status == m.NEU and dialog.table.item(0, 8).text() == "Beta GmbH"
    assert [b.id for b in dialog.selected_belege()] == ["b1", "b2"]
    win = SetupWindow(config_path=tmp_path / "c.json", secrets=MemorySecretStore({}, {}),
                      ledger_path=tmp_path / "l.json", task_runner=lambda a: (1, ""))
    win.conf.firmen = conf.firmen
    win.apply_zuordnungen(dialog.new_zuordnungen)
    saved = load_config(tmp_path / "c.json").zuordnungen
    assert saved == {"mail:h1": "fb", "absender:rechnung@shop.example.com": "fb"}
    win.close()


# ---------- Einrichtungsbereich: Reiter „Betrieb“ ----------
def test_betrieb_tab_task_and_bounces(qapp, tmp_path):
    calls = []
    enabled = {"on": False}

    def runner(args):
        calls.append(args[1])
        if args[1] == "/Create":
            enabled["on"] = True
        if args[1] == "/Delete":
            enabled["on"] = False
        return (0 if args[1] != "/Query" or enabled["on"] else 1), ""
    state = zs.Zustand(ruecklaeufer=[{"mid_hash": "x", "datum": "2026-12-03", "grund": "DATEV hat …",
                                      "ungeprueft": True, "firma_id": "firma-1", "erledigt": False}])
    zs.save(state, tmp_path / "z.json")
    win = SetupWindow(config_path=tmp_path / "c.json", secrets=MemorySecretStore({}, {}),
                      ledger_path=tmp_path / "l.json", zustand_path=tmp_path / "z.json", task_runner=runner)
    assert not win.ck_task.isChecked() and "ungeprüft" in win.list_ruecklaeufer.item(0).text()
    win.ck_task.setChecked(True)
    win.spin_hours.setValue(4)
    win.apply_task()
    assert win.ck_task.isChecked() and "alle 4 Stunde" in win.lbl_task.text() and "/Create" in calls
    assert load_config(tmp_path / "c.json").settings.hintergrund_stunden == 4
    win.ck_task.setChecked(False)
    win.apply_task()
    assert not win.ck_task.isChecked() and "ausgeschaltet" in win.lbl_task.text()
    assert not hasattr(win, "inp_contact") and not hasattr(win, "save_contact")      # seit 2i kein Kontaktfeld
    win.ruecklaeufer_done()
    assert win.list_ruecklaeufer.count() == 0 and zs.load(tmp_path / "z.json").fehler("firma-1") == []
    assert _unnamed(win) == []
    win.close()


def test_style_is_applied(qapp):
    from belegbot.ui.widgets import FARBEN, apply_style
    before = qapp.styleSheet()
    apply_style(qapp)
    assert FARBEN["akzent"] in qapp.styleSheet() and "mandant_run_button" in qapp.styleSheet()
    qapp.setStyleSheet(before)
