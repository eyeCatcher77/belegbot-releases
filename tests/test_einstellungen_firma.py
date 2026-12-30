"""Stufe 2e-4: Knopf „Einstellungen“, „Weitere Firma hinzufügen“, Fehler sichtbar, Programmdateien, Auffang.

Nur erfundene Daten; Postfach-Test, Abruf und Versand über Attrappen, kein Netz, kein echter Schlüsselspeicher.
"""

from __future__ import annotations

import io
import logging
import sys
from datetime import date
from pathlib import Path

import pytest
from PySide6.QtWidgets import QDialog, QLabel, QMainWindow, QPushButton

from belegbot import cli, kennwort, programmdateien, secret_store
from belegbot import config as cfg
from belegbot import models as m
from belegbot import zustand as zs
from belegbot.mail.smtp_send import SendResult
from belegbot.pipeline import PROBELAUF_FIRMA_OFFEN, run
from belegbot.secret_store import SecretStore
from belegbot.store import load_config, save_config
from belegbot.ui import mandant
from belegbot.ui.dry_run import DryRunDialog
from belegbot.ui.firma_assistent import FirmaAssistent
from belegbot.ui.mandant import KennwortDialog, MandantWindow
from tests.conftest import TARGET, fetch_from, make_account, make_context, make_profile
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung_pdf
from tests.test_assistent import _detect, _drain
from tests.test_ui_accessibility import _unnamed

TARGET_B = "b2c3d4e5-0000-4000-8000-000000000002@ziel.example.invalid"
ALIAS = "rechnung@firma-b.example"
PDF = rechnung_pdf()
RICHTIG = "Richtig-123"                 # erfundenes Kennwort für die Einrichtung


def _config(tmp_path, schutz: str = "") -> object:
    account = make_account()
    account.firma_id = m.DEFAULT_FIRMA_ID
    conf = m.Config(accounts=[account], profiles=[make_profile()])
    conf.firmen[0].name = "Alpha GmbH"
    conf.firmen[0].stichtag = "2026-01-01"
    s = conf.settings
    s.first_run_done, s.haftung_bestaetigt, s.schutz_aus = True, "2026-12-01T09:00:00", not schutz
    s.haftung_fassung = cfg.HAFTUNG_FASSUNG
    s.assistent_erledigt = ["firma", "absender", "betrieb"]
    s.support_contact = "Telefon 0000 000000"
    if schutz:
        s.einrichtung_hash = kennwort.hash_password(schutz, 1000)
    path = tmp_path / "c.json"
    save_config(conf, path)
    secret_store.set_password("acc-1", "erfundenes-passwort")
    secret_store.set_target_address(m.DEFAULT_FIRMA_ID, m.DEFAULT_BELEGTYP_ID, TARGET)
    return path


def _mandant(path, **kw) -> MandantWindow:
    return MandantWindow(config_path=path, ledger_path=path.with_name("l.json"), zustand_path=path.with_name("z.json"),
                         secrets=SecretStore(), today=date(2026, 12, 15), **kw)


class _Fake:
    def __init__(self, shown):
        self.shown = shown

    def exec(self):
        self.shown.append(1)
        return 0


def _ampel(win, firma_id=m.DEFAULT_FIRMA_ID):
    return win.findChild(object, f"mandant_ampel_{firma_id}")


# ---------- 1 Knopf „Einstellungen“ ----------

def test_settings_button_visible_labeled_with_gear_top_right(qapp, tmp_path):
    win = _mandant(_config(tmp_path))
    win.show()
    qapp.processEvents()
    btn = win.findChild(QPushButton, "mandant_settings_button")
    assert btn is win.btn_settings and btn.text() == "Einstellungen" and btn.isVisible()
    assert btn.accessibleName() == "Einstellungen" and btn.toolTip() == "Einstellungen"
    assert not btn.icon().isNull() and not btn.icon().pixmap(22, 22).isNull()   # Zahnrad aus assets/, kein Emoji
    title = win.findChild(object, "mandant_title")
    assert btn.mapTo(win, btn.rect().topRight()).x() > win.width() * 0.8          # rechts
    assert btn.mapTo(win, btn.rect().topLeft()).y() <= title.mapTo(win, title.rect().bottomLeft()).y()   # oben
    assert _unnamed(win) == []
    win.close()


def _enter(value, asked):
    def run_dialog(self):
        asked.append(value)
        self.inp_password.setText(value)
        self.accept()
        return self.result()
    return run_dialog


def test_settings_button_asks_password_when_set(qapp, tmp_path, monkeypatch):
    opened, asked = [], []
    win = _mandant(_config(tmp_path, schutz=RICHTIG), setup_factory=lambda: opened.append(1) or QMainWindow(),
                   assistent_factory=lambda: pytest.fail("Einrichtung ist abgeschlossen: kein Assistent"))
    monkeypatch.setattr(KennwortDialog, "exec", _enter("falsch", asked))
    win.btn_settings.click()
    assert asked == ["falsch"] and opened == []          # Gegenprobe: falsches Kennwort öffnet nichts
    monkeypatch.setattr(KennwortDialog, "exec", _enter(RICHTIG, asked))
    win.btn_settings.click()
    assert opened == [1]
    win.setup_window.close()
    qapp.processEvents()
    win.close()


def test_settings_button_opens_directly_without_password(qapp, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(KennwortDialog, "exec", lambda self: pytest.fail("ohne Kennwort keine Abfrage"))
    win = _mandant(_config(tmp_path), setup_factory=lambda: opened.append(1) or QMainWindow(),
                   assistent_factory=lambda: pytest.fail("kein Assistent"))
    win.btn_settings.click()
    assert opened == [1]
    win.setup_window.close()
    qapp.processEvents()
    win.close()


def test_settings_button_leads_into_assistent_before_setup(qapp, tmp_path):
    shown = []
    win = _mandant(tmp_path / "frisch.json", assistent_factory=lambda: _Fake(shown),
                   setup_factory=lambda: pytest.fail("vor der Einrichtung kein Einrichtungsbereich"))
    win.btn_settings.click()
    assert shown == [1]
    assert win.findChild(QPushButton, "mandant_add_firma_button") is None   # erst nach der Einrichtung
    win.close()


# ---------- 2 Weitere Firma geführt anlegen ----------

def _factory(tmp_path, sent, mails_by_email):
    def fetch(account, password, profiles, settings, log=None, should_stop=None):
        for raw in mails_by_email.get(account.email, []):
            yield make_profile(account_id=account.id), raw

    def factory(log, should_stop):
        ctx = make_context(tmp_path, fetch=fetch, ledger_path=tmp_path / "l.json")
        ctx.send = lambda *a: sent.append(a) or SendResult("gesendet", 250, "")
        return ctx
    return factory


def _mail(to: str = "", tag: str = "1") -> bytes:
    return build_mail(attachments=[(f"r{tag}.pdf", PDF + tag.encode(), "application/pdf")],
                      subject=f"Ihre Rechnung {tag}", to=to or "kunde@example.com")


def _firma_wizard(tmp_path, monkeypatch, sent, mails):
    _detect(monkeypatch)
    monkeypatch.setattr(DryRunDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    return FirmaAssistent(tmp_path / "c.json", SecretStore(), ledger_path=tmp_path / "l.json",
                          zustand_path=tmp_path / "z.json", context_factory=_factory(tmp_path, sent, mails),
                          tester=lambda account, password: (True, "Lesen und Senden in Ordnung."))


def _bis_probelauf(wiz, neues_postfach=True):
    assert wiz.name == "firma" and not wiz.btn_next.isEnabled()
    assert "Weitere Firma, Schritt 1 von 6" in wiz.windowTitle()
    wiz.inp_firma.setText("Beta GmbH")
    wiz.next()
    assert wiz.name == "postfach"
    if neues_postfach:
        wiz.ck_betrieblich.setChecked(True)                           # 2y: noch nie gesetzt
        wiz.inp_email.setText("neu@example.com")
        wiz.inp_pass.setText("erfundenes-app-passwort-2")
        wiz.test_postfach()
    else:
        wiz.ck_mitbenutzen.setChecked(True)
        assert not wiz.btn_next.isEnabled() and "Empfängeradresse" in wiz.lbl_mitbenutzen.text()
        wiz.inp_alias.setText(ALIAS)
    wiz.next()
    assert wiz.name == "ziel" and not wiz.btn_next.isEnabled()        # Rechnungseingang Pflicht wie im Haupt-Assistenten
    wiz.target_inputs[m.DEFAULT_BELEGTYP_ID].setText("keine-adresse")
    assert not wiz.btn_next.isEnabled() and "keine gültige" in wiz.lbl_ziel.text()
    wiz.target_inputs[m.DEFAULT_BELEGTYP_ID].setText(TARGET_B)
    wiz.next()
    assert wiz.name == "absender" and wiz.btn_overview.isHidden()
    wiz.next()
    assert wiz.name == "probelauf" and not wiz.btn_next.isEnabled()


def test_weitere_firma_back_from_probelauf_sends_once(qapp, tmp_path, monkeypatch, isolated_home):
    """2i: „Zurück“ im Probelauf-Schritt ist bedienbar; danach „Weiter“ und Probelauf senden genau einmal."""
    _config(tmp_path)
    sent = []
    wiz = _firma_wizard(tmp_path, monkeypatch, sent, {"neu@example.com": [_mail(tag="n")]})
    _bis_probelauf(wiz)
    assert wiz.btn_back.isEnabled()
    wiz.back()
    assert wiz.name == "absender"
    wiz.next()
    assert wiz.name == "probelauf"
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    assert len(sent) == 1 and "Die Firma ist angelegt" in wiz.lbl_probelauf.text()
    assert len(load_config(tmp_path / "c.json").firmen) == 2
    wiz.close()


def test_weitere_firma_full_walkthrough_creates_exactly_one_firm(qapp, tmp_path, monkeypatch, isolated_home):
    path = _config(tmp_path)
    before = load_config(path)
    vault_before = dict(isolated_home)
    sent = []
    wiz = _firma_wizard(tmp_path, monkeypatch, sent, {"neu@example.com": [_mail(tag="n")],
                                                     "absender@example.com": [_mail(tag="a")]})
    assert _unnamed(wiz) == []
    _bis_probelauf(wiz)
    assert load_config(path).firmen == before.firmen and dict(isolated_home) == vault_before   # noch nichts angelegt
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    assert len(sent) == 1 and TARGET_B in sent[0]                     # nur die neue Firma, an ihre Zieladresse
    assert "Die Firma ist angelegt" in wiz.lbl_probelauf.text() and wiz.btn_next.isEnabled()
    wiz.next()
    assert wiz.name == "fertig"
    assert "Firma: Beta GmbH" in wiz.lbl_summary.text() and "Probelauf: bestätigt" in wiz.lbl_summary.text()
    wiz.next()
    assert wiz.result() == QDialog.DialogCode.Accepted
    after = load_config(path)
    assert len(after.firmen) == 2 and after.firmen[0] == before.firmen[0]           # bestehende Firma unverändert
    neu = after.firmen[1]
    assert neu.name == "Beta GmbH" and not neu.probelauf_offen
    assert [a for a in after.accounts if a.id == "acc-1"] == before.accounts           # bestehendes Postfach unverändert
    account = next(a for a in after.accounts if a.email == "neu@example.com")
    assert account.firma_id == neu.id
    assert SecretStore().target_address(neu.id, m.DEFAULT_BELEGTYP_ID) == TARGET_B
    assert SecretStore().password(account.id) == "erfundenes-app-passwort-2"
    assert SecretStore().target_address(m.DEFAULT_FIRMA_ID, m.DEFAULT_BELEGTYP_ID) == TARGET
    assert not (tmp_path / "z.json").exists()                          # Zustand der Übersicht unberührt
    text = path.read_text(encoding="utf-8")
    assert "erfundenes-app-passwort-2" not in text and TARGET_B not in text
    wiz.close()


def test_weitere_firma_shares_existing_postbox_by_recipient_address(qapp, tmp_path, monkeypatch):
    path = _config(tmp_path)
    sent = []
    wiz = _firma_wizard(tmp_path, monkeypatch, sent,
                        {"absender@example.com": [_mail(to=ALIAS, tag="b"), _mail(tag="a")]})
    _bis_probelauf(wiz, neues_postfach=False)
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    assert len(sent) == 1 and TARGET_B in sent[0]                     # Mail an die Alpha-Adresse bleibt außen vor
    wiz.next()
    assert f"Empfängeradresse {ALIAS}" in wiz.lbl_summary.text()
    wiz.next()
    conf = load_config(path)
    acc = conf.account("acc-1")
    assert acc.firma_id == m.DEFAULT_FIRMA_ID and acc.empfaenger_firmen == {ALIAS: conf.firmen[1].id}
    assert len(conf.accounts) == 1
    wiz.close()


def test_weitere_firma_refuses_second_copy_of_existing_postbox(qapp, tmp_path, monkeypatch):
    _config(tmp_path)
    wiz = _firma_wizard(tmp_path, monkeypatch, [], {})
    wiz.inp_firma.setText("Beta GmbH")
    wiz.next()
    wiz.ck_betrieblich.setChecked(True)
    wiz.inp_email.setText("absender@example.com")
    wiz.inp_pass.setText("x")
    wiz.test_postfach()
    wiz.next()
    assert wiz.name == "postfach" and "schon eingerichtet" in wiz.lbl_test.text()
    wiz.close()


def test_weitere_firma_cancel_creates_nothing(qapp, tmp_path, monkeypatch, isolated_home):
    path = _config(tmp_path)
    raw_before, vault_before = path.read_bytes(), dict(isolated_home)
    wiz = _firma_wizard(tmp_path, monkeypatch, [], {})
    _bis_probelauf(wiz)
    wiz.reject()
    assert wiz.result() == QDialog.DialogCode.Rejected
    assert path.read_bytes() == raw_before and dict(isolated_home) == vault_before
    wiz.close()


def test_weitere_firma_cancel_after_unconfirmed_probelauf_creates_nothing(qapp, tmp_path, monkeypatch,
                                                                         isolated_home):
    path = _config(tmp_path)
    raw_before, vault_before = path.read_bytes(), dict(isolated_home)
    sent = []
    wiz = _firma_wizard(tmp_path, monkeypatch, sent, {"neu@example.com": [_mail(tag="n")]})
    monkeypatch.setattr(DryRunDialog, "exec", lambda self: QDialog.DialogCode.Rejected)   # Vorschau geschlossen
    _bis_probelauf(wiz)
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    assert sent == [] and wiz.btn_next.isEnabled() and not wiz.angelegt    # 2k: „Weiter“ frei, angelegt erst danach
    wiz.reject()
    assert path.read_bytes() == raw_before and dict(isolated_home) == vault_before
    wiz.close()


def _two_firm_context(tmp_path, neu, sent):
    acc1, acc2 = make_account(), make_account(account_id="acc-2", email="neu@example.com")
    acc1.firma_id, acc2.firma_id = m.DEFAULT_FIRMA_ID, neu.id
    return make_context(tmp_path, accounts=[acc1, acc2], profiles=[make_profile(), make_profile("acc-2")],
                        firmen=[m.Firma(m.DEFAULT_FIRMA_ID, "Alpha GmbH"), neu],
                        fetch=fetch_from({"acc-1": [_mail(tag="a")], "acc-2": [_mail(tag="n")]}),
                        send=lambda *a: sent.append(a) or SendResult("gesendet", 250, ""))


def test_background_run_does_not_send_for_firm_without_confirmed_probelauf(tmp_path):
    neu, sent = m.Firma("neu", "Beta GmbH", probelauf_offen=True), []
    report = run(_two_firm_context(tmp_path, neu, sent))
    held = [b for b in report.belege if b.firma_id == "neu"]
    assert len(sent) == 1 and held and held[0].status == m.NEU and held[0].detail == PROBELAUF_FIRMA_OFFEN
    assert [b.status for b in report.belege if b.firma_id == m.DEFAULT_FIRMA_ID] == [m.GESENDET]
    # Gegenprobe: nach bestätigtem Probelauf sendet derselbe Lauf auch für die neue Firma
    neu.probelauf_offen, sent2 = False, []
    run(_two_firm_context(tmp_path / "b", neu, sent2))
    assert len(sent2) == 2


def test_settings_from_043_without_flag_stay_readable_and_send():
    assert m.Firma.from_dict({"id": "x", "name": "Alt"}).probelauf_offen is False


def test_mandant_add_firma_button_uses_password(qapp, tmp_path, monkeypatch):
    shown = []
    win = _mandant(_config(tmp_path, schutz=RICHTIG))
    win.firma_assistent_factory = lambda: _Fake(shown)
    btn = win.findChild(QPushButton, "mandant_add_firma_button")
    assert btn.text() == "+  Weitere Firma hinzufügen" and btn.accessibleName() == "Weitere Firma hinzufügen"
    monkeypatch.setattr(KennwortDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    btn.click()
    assert shown == []                                                  # Gegenprobe: ohne Kennwort kein Assistent
    monkeypatch.setattr(KennwortDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    win.btn_add_firma.click()
    assert shown == [1]
    win.close()


def test_mandant_shows_open_probelauf_firm_neutral_not_green(qapp, tmp_path):
    path = _config(tmp_path)
    conf = load_config(path)
    conf.firmen.append(m.Firma("neu", "Beta GmbH", probelauf_offen=True))
    save_config(conf, path)
    zs.save(zs.Zustand(letzter_abruf="2026-12-11T14:05:00"), path.with_name("z.json"))
    win = _mandant(path)
    assert _ampel(win, "neu").property("rolle") == "ampel_neutral"
    assert _ampel(win, "neu").accessibleName() == "Probelauf offen"
    assert "Probelauf für diese Firma steht noch aus" in win.firma_frames[1].accessibleName()
    assert _ampel(win).property("rolle") == "ampel_gruen"
    win.close()


def test_setup_window_new_firm_needs_probelauf_and_has_guided_button(qapp, tmp_path):
    from belegbot.ui.setup_window import FIRMEN_INTRO, SetupWindow
    path = _config(tmp_path)
    win = SetupWindow(path, SecretStore(), ledger_path=tmp_path / "l.json", zustand_path=tmp_path / "z.json")
    btn = win.findChild(QPushButton, "firma_assistent_button")
    assert btn is not None and btn.accessibleName() == "Firma hinzufügen"             # ein Knopf statt zwei (2t)
    assert "„Firma hinzufügen …“" in FIRMEN_INTRO and "Strg+Umschalt+E" not in FIRMEN_INTRO
    dialog = win.make_firma_dialog(None)
    dialog.inp_name.setText("Gamma GmbH")
    win.apply_firma_dialog(dialog)
    assert load_config(path).firmen[-1].probelauf_offen is True          # „Neu“: erst nach Probelauf senden
    edit = win.make_firma_dialog(win.conf.firmen[0])
    win.apply_firma_dialog(edit)
    assert load_config(path).firmen[0].probelauf_offen is False         # Bearbeiten ändert den Stand nicht
    win._only_firma = win.conf.firmen[-1].id
    win._probelauf_bestaetigt()
    assert load_config(path).firmen[-1].probelauf_offen is False
    win.close()


# ---------- 3 Fehler sichtbar statt grün ----------

def _green_state(path):
    zs.save(zs.Zustand(letzter_abruf="2026-12-11T14:05:00"), path.with_name("z.json"))


def _run_failing(qapp, path, exc):
    def broken(log, should_stop):
        raise exc
    win = _mandant(path, context_factory=broken)
    win.start_run()
    for _ in range(4):
        win.worker.wait(10000)
        qapp.processEvents()
    return win


def test_failed_run_turns_ampel_red_with_plain_text_and_details(qapp, tmp_path):
    path = _config(tmp_path)
    _green_state(path)
    assert _ampel(_mandant(path)).property("rolle") == "ampel_gruen"      # Ausgangslage grün
    win = _run_failing(qapp, path, FileNotFoundError(2, "No such file or directory",
                                                     r"C:\x\_internal\belegbot\data\vorlagen.json"))
    ampel = _ampel(win)
    assert ampel.property("rolle") == "ampel_rot" and ampel.accessibleName() == "Fehler"
    assert "Alles in Ordnung" not in ampel.text()
    assert win.findChild(QLabel, "mandant_status_titel").text() == "Der letzte Abruf ist abgebrochen"
    assert win.error_box.text() == "Neue Rechnungen wurden dabei nicht oder nicht vollständig gesendet."
    assert "BelegBot beenden und neu starten" in win.lbl_was_tun.text() and "0000" not in win.lbl_was_tun.text()
    for text in (win.error_box.text(), win.lbl_status.text(), ampel.text(), win.lbl_was_tun.text(),
                 *[f.accessibleName() for f in win.firma_frames]):
        assert "Errno" not in text and "vorlagen.json" not in text
    assert win.lbl_status.text() == ""                                     # Grund nur einmal, im roten Feld
    assert win.btn_run.text() == "Erneut versuchen"
    assert not win.btn_details.isHidden() and win.lbl_details.isHidden()   # Einzelheiten nur aufklappbar
    win.btn_details.click()
    assert not win.lbl_details.isHidden() and "vorlagen.json" in win.lbl_details.text()
    assert win.btn_run.isEnabled()
    win.close()


def test_failed_run_details_mask_addresses(qapp, tmp_path):
    win = _run_failing(qapp, _config(tmp_path), RuntimeError(f"Versand an {TARGET} fehlgeschlagen"))
    assert TARGET not in win.lbl_details.text() and "fehlgeschlagen" in win.lbl_details.text()
    win.close()


def test_busy_lock_is_no_error(qapp, tmp_path):
    """Gegenprobe: läuft schon ein anderer Abruf, bleibt die Ampel, wie sie ist."""
    path = _config(tmp_path)
    _green_state(path)
    win = _mandant(path)

    class Busy:
        besetzt = True

        def isRunning(self):
            return False
    win.worker = Busy()
    win.on_failed("Ein anderer Abruf läuft gerade. Bitte später noch einmal versuchen.")
    assert _ampel(win).property("rolle") == "ampel_gruen"
    assert zs.load(path.with_name("z.json")).allgemein == []
    win.close()


def test_next_complete_run_clears_abort_message(tmp_path):
    state = zs.Zustand(letzter_abruf="2026-12-11T14:05:00")
    assert zs.update_abbruch(state) == [zs.ABRUF_ABGEBROCHEN]
    zs.update_from_run(state, m.Config(), [], [])
    assert state.allgemein == []


def test_cli_run_with_unexpected_error_marks_state_red(tmp_path, caplog):
    path, notes = _config(tmp_path), []

    def broken(conf, log):
        raise FileNotFoundError(2, "No such file or directory", r"C:\x\vorlagen.json")

    out = io.StringIO()
    with caplog.at_level(logging.ERROR):
        code = cli.run_cli(["--run", "--hintergrund", "--config", str(path)], out=out, context_factory=broken,
                           notifier=lambda title, text: notes.append(text))
    assert code == 1 and zs.ABRUF_ABGEBROCHEN in out.getvalue() and "Errno" not in out.getvalue()
    assert notes == [zs.ABRUF_ABGEBROCHEN]
    assert zs.ABRUF_ABGEBROCHEN in zs.load().allgemein
    assert "vorlagen.json" in caplog.text


# ---------- 4 Programmdateien und Auffang ----------

def test_complete_package_has_all_program_files():
    assert programmdateien.fehlende() == []


def test_missing_or_broken_vorlagen_json_is_reported(tmp_path):
    assert programmdateien.fehlende(library_file=tmp_path / "fehlt.json") == ["belegbot/data/vorlagen.json"]
    kaputt = tmp_path / "kaputt.json"
    kaputt.write_text("{ nicht lesbar", encoding="utf-8")
    assert programmdateien.fehlende(library_file=kaputt) == ["belegbot/data/vorlagen.json"]
    assert "assets/zahnrad.svg" in programmdateien.fehlende(assets_dir=tmp_path)


def test_run_gui_with_missing_vorlagen_shows_message_and_keeps_settings(qapp, tmp_path, monkeypatch):
    from belegbot import erkennung
    conf = load_config(cfg.config_file())
    conf.settings.support_contact = "Telefon 0000 000000"
    save_config(conf, cfg.config_file())
    raw_before = cfg.config_file().read_bytes()
    files_before = sorted(p.name for p in cfg.app_data_dir().iterdir())
    monkeypatch.setattr(erkennung, "library_file", lambda: tmp_path / "fehlt" / "vorlagen.json")
    shown = []
    monkeypatch.setattr(mandant, "zeige_meldung", lambda text, parent=None: shown.append(text))
    monkeypatch.setattr(mandant, "MandantWindow", lambda *a, **k: pytest.fail("kein Fenster bei fehlenden Dateien"))
    assert mandant.run_gui() == 1
    assert shown == ["Die Programmdateien von BelegBot sind unvollständig. Bitte installieren Sie BelegBot neu."]
    assert cfg.config_file().read_bytes() == raw_before
    assert sorted(p.name for p in cfg.app_data_dir().iterdir()) == files_before


def test_program_messages_without_contact():
    assert programmdateien.meldung_unvollstaendig() == programmdateien.UNVOLLSTAENDIG
    assert "wenden Sie sich" not in programmdateien.meldung_unerwartet()
    assert "installieren Sie BelegBot bitte neu" in programmdateien.meldung_unerwartet()


def _raise_with_secret():
    kennwort_lokal = "Geheim-Kennwort-123"
    raise RuntimeError(f"Abbruch beim Senden an {TARGET} ({len(kennwort_lokal)})")


def test_unexpected_exception_shows_friendly_message_and_logs_without_secrets(qapp, monkeypatch, caplog):
    shown = []
    monkeypatch.setattr(mandant, "zeige_meldung", lambda text, parent=None: shown.append(text))
    try:
        _raise_with_secret()
    except RuntimeError:
        info = sys.exc_info()
    with caplog.at_level(logging.ERROR):
        mandant.auffangen(*info)
    assert shown and shown[0].startswith("In BelegBot ist ein unerwarteter Fehler aufgetreten.")
    assert "RuntimeError" not in shown[0] and "Traceback" not in shown[0]
    assert "RuntimeError" in caplog.text and "_raise_with_secret" in caplog.text
    assert TARGET not in caplog.text and "Geheim-Kennwort-123" not in caplog.text


def test_run_gui_installs_last_resort_handler(qapp, monkeypatch):
    shown = []
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)       # wird nach dem Test zurückgesetzt
    monkeypatch.setattr(mandant, "zeige_meldung", lambda text, parent=None: shown.append(text))

    class Kaputt:
        def __init__(self, *a, **k):
            raise KeyError("unerwartet")
    monkeypatch.setattr(mandant, "MandantWindow", Kaputt)
    assert mandant.run_gui() == 1
    assert sys.excepthook is mandant.auffangen and shown and "unerwarteter Fehler" in shown[0]


def test_gear_svg_is_local_and_packaged():
    from belegbot.app_icon import resource_root
    svg = (resource_root() / "assets" / "zahnrad.svg").read_text(encoding="utf-8")
    assert svg.startswith("<svg") and "href=" not in svg                 # nichts aus dem Netz
    assert "('assets', 'assets')" in (resource_root() / "belegbot.spec").read_text(encoding="utf-8") or \
        "assets" in (resource_root() / "belegbot.spec").read_text(encoding="utf-8")


# ---------- 5 Bauen ohne halbe Ordner ----------

def test_build_guard_stops_before_deleting_when_a_file_is_locked(tmp_path):
    from scripts.build_guard import gesperrte_dateien, pruefe_ziel
    ordner = tmp_path / "BelegBot"
    (ordner / "_internal").mkdir(parents=True)
    (ordner / "BelegBot.exe").write_bytes(b"MZ erfunden")
    (ordner / "_internal" / "x.dll").write_bytes(b"erfunden")

    def gesperrt(path, mode):
        if Path(path).name == "BelegBot.exe":
            raise PermissionError(13, "Der Prozess kann nicht auf die Datei zugreifen")
        return open(path, mode)

    assert gesperrte_dateien(ordner) == []                             # Gegenprobe: nichts läuft
    pruefe_ziel(ordner)
    pruefe_ziel(tmp_path / "gibt-es-nicht")
    with pytest.raises(SystemExit, match="Es wurde nichts gelöscht"):
        pruefe_ziel(ordner, gesperrt)
    assert sorted(p.name for p in ordner.rglob("*")) == ["BelegBot.exe", "_internal", "x.dll"]


def test_spec_runs_build_guard_before_analysis():
    spec = (Path(__file__).resolve().parents[1] / "belegbot.spec").read_text(encoding="utf-8")
    assert spec.index('pruefe_ziel(Path(DISTPATH) / "BelegBot")') < spec.index("a = Analysis(")
