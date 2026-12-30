"""Einrichtungs-Assistent, Anzeigetext „Bezeichnung Ihrer Beratung“, Ampel-Zustände, Kontrast (Stufe 2e).

Nur erfundene Daten; Postfach-Test, Abruf, Versand und Aufgabenplanung über Attrappen, kein Netz.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import pytest
from PySide6.QtGui import QPalette, QShortcut
from PySide6.QtWidgets import QDialog, QLabel, QLineEdit, QMainWindow

from belegbot import config as cfg
from belegbot import einrichtung, kennwort, secret_store
from belegbot import models as m
from belegbot import zustand as zs
from belegbot.ledger import Ledger
from belegbot.mail import autodetect
from belegbot.mail.smtp_send import SendResult
from belegbot.secret_store import SecretStore
from belegbot.store import load_config, save_config
from belegbot.ui.assistent import KEINE_TREFFER, EinrichtungsAssistent
from belegbot.ui.dry_run import DryRunDialog
from belegbot.ui.mandant import KennwortDialog, MandantWindow, month_sentence
from belegbot.ui.setup_window import SetupWindow
from belegbot.ui.widgets import FARBEN, AboutDialog, apply_style, kontrast
from tests.conftest import TARGET, fetch_from, make_account, make_context, make_profile
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung_pdf
from tests.test_ui_accessibility import _unnamed

ROOT = Path(__file__).resolve().parents[1]
ALT_WORT = "Steuer" + "kanzlei"          # so steht das alte Wort nicht selbst in diesem Test


class FakeTasks:
    """Attrappe für schtasks: merkt sich, ob die Aufgabe angelegt ist."""

    def __init__(self):
        self.on = False

    def __call__(self, args):
        if args[1] == "/Create":
            self.on = True
        elif args[1] == "/Delete":
            self.on = False
        elif args[1] == "/Query":
            return (0 if self.on else 1), ""
        return 0, ""


def _detect(monkeypatch):
    found = autodetect.ServerSettings("Testanbieter", "127.0.0.1", 1143, "127.0.0.1", 1025, "ssl",
                                      hint="Bitte ein App-Passwort verwenden.")
    monkeypatch.setattr(autodetect, "detect", lambda address: found if address.endswith("@example.com") else None)


def _wizard(tmp_path, **kw) -> EinrichtungsAssistent:
    kw.setdefault("tester", lambda account, password: (True, "Lesen und Senden in Ordnung."))
    kw.setdefault("task_runner", FakeTasks())
    return EinrichtungsAssistent(tmp_path / "c.json", SecretStore(), ledger_path=tmp_path / "l.json",
                                 zustand_path=tmp_path / "z.json", **kw)


def _factory(tmp_path, sent):
    pdf = rechnung_pdf()

    def factory(log, should_stop):
        ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": [build_mail(attachments=[("r.pdf", pdf,
                                                                                          "application/pdf")])]}),
                           ledger_path=tmp_path / "l.json", first_run_done=False)
        ctx.send = lambda *a: sent.append(a) or SendResult("gesendet", 250, "")
        return ctx
    return factory


def _drain(qapp, wiz) -> None:
    """Abruf und Versand im Hintergrund abwarten (beide Läufe)."""
    for _ in range(4):
        if wiz.worker is not None:
            wiz.worker.wait(10000)
        qapp.processEvents()


def _complete_config(tmp_path, **settings) -> Path:
    conf = m.Config(accounts=[make_account()], profiles=[make_profile()])
    s = conf.settings
    s.first_run_done, s.haftung_bestaetigt, s.schutz_aus = True, "2026-12-01T09:00:00", True
    s.haftung_fassung = cfg.HAFTUNG_FASSUNG
    s.assistent_erledigt = ["firma", "absender", "betrieb"]
    for key, value in settings.items():
        setattr(s, key, value)
    path = tmp_path / "c.json"
    save_config(conf, path)
    return path


def _legacy_030(tmp_path, **settings) -> Path:
    """Einstellungen wie von 0.3.x geschrieben: ohne die Felder von 0.4.0."""
    conf = m.Config(accounts=[make_account()], profiles=[make_profile()])
    for key, value in settings.items():
        setattr(conf.settings, key, value)
    path = tmp_path / "c.json"
    save_config(conf, path)
    data = json.loads(path.read_text(encoding="utf-8"))
    for key in ("schutz_aus", "beratung", "assistent_erledigt", "haftung_fassung"):
        del data["settings"][key]
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _mandant(path, **kw) -> MandantWindow:
    return MandantWindow(config_path=path, ledger_path=path.with_name("l.json"), zustand_path=path.with_name("z.json"),
                         secrets=SecretStore(), **kw)


class _FakeAssistent:
    def __init__(self, shown):
        self.shown = shown

    def exec(self):
        self.shown.append(1)
        return 0


# ---------- Assistent erscheint nur bei offener Einrichtung ----------

def test_start_shows_assistent_while_setup_is_open(qapp, tmp_path):
    shown = []
    win = _mandant(tmp_path / "frisch.json", assistent_factory=lambda: _FakeAssistent(shown))
    win.start()
    assert shown == [1] and win.isVisible()               # erst Assistent, danach die Übersicht
    win.close()


def test_start_skips_assistent_when_setup_is_complete(qapp, tmp_path):
    shown = []
    win = _mandant(_complete_config(tmp_path), assistent_factory=lambda: _FakeAssistent(shown))
    win.start()
    assert shown == [] and win.isVisible()
    win.close()


def test_shortcut_opens_assistent_instead_of_setup_while_open(qapp, tmp_path):
    shown, opened = [], []
    win = _mandant(tmp_path / "frisch.json", assistent_factory=lambda: _FakeAssistent(shown),
                   setup_factory=lambda: opened.append(1) or QMainWindow())
    {sc.key().toString(): sc for sc in win.findChildren(QShortcut)}["Ctrl+Shift+E"].activated.emit()
    assert shown == [1] and opened == []
    win.close()


# ---------- Wiedereinstieg an der ersten offenen Stelle ----------

def test_resume_fresh_install_starts_at_step_1(qapp, tmp_path):
    wiz = _wizard(tmp_path)
    assert wiz.name == "willkommen" and wiz.lbl_schritt.text() == "Schritt 1 von 9"
    assert not wiz.btn_back.isEnabled()
    wiz.close()


def test_resume_030_install_with_only_probelauf_missing_starts_at_step_7(qapp, tmp_path, isolated_home):
    path = _legacy_030(tmp_path, haftung_bestaetigt="2026-12-12T10:00:00",
                       einrichtung_hash=kennwort.hash_password("Altes-Kennwort-1", 1000))
    secret_store.set_target_address(m.DEFAULT_FIRMA_ID, m.DEFAULT_BELEGTYP_ID, TARGET)
    assert einrichtung.erster_offener(load_config(path), SecretStore(), fassung=False) == 6
    wiz = _wizard(tmp_path)
    assert wiz.name == "willkommen"                      # 0.3.x kennt keine Fassung: Hinweis einmal neu bestätigen
    wiz.ck_haftung.setChecked(True)
    assert _weiter_bis(wiz, "probelauf") == einrichtung.SCHRITTE[1:7]     # 2k: jeder Schritt, vorhandene bestätigt
    assert wiz.lbl_schritt.text() == "Schritt 7 von 9" and not wiz.btn_next.isEnabled()
    wiz.close()


def _weiter_bis(wiz, ziel: str) -> list:
    """„Weiter“ bis zum Schritt ``ziel``; gibt die besuchten Schritte zurück (bricht ab, wenn „Weiter“ hängt)."""
    besucht = []
    while wiz.name != ziel:
        vorher = wiz.name
        wiz.next()
        assert wiz.name != vorher, f"„Weiter“ hängt in {vorher}"
        besucht.append(wiz.name)
    return besucht


def test_resume_030_install_with_only_haftung_missing_starts_at_step_1_and_then_finishes(qapp, tmp_path):
    path = _legacy_030(tmp_path, first_run_done=True, einrichtung_hash=kennwort.hash_password("Alt-12345", 1000))
    secret_store.set_target_address(m.DEFAULT_FIRMA_ID, m.DEFAULT_BELEGTYP_ID, TARGET)
    conf = load_config(path)
    assert conf.settings.assistent_erledigt == ["betrieb"]          # 0.3.x: Betrieb gilt als erledigt
    assert einrichtung.erster_offener(conf, SecretStore()) == 0
    assert not einrichtung.abgeschlossen(conf, SecretStore())
    wiz = _wizard(tmp_path)
    assert wiz.name == "willkommen" and not wiz.btn_next.isEnabled()
    wiz.ck_haftung.setChecked(True)
    wiz.next()
    stamp = load_config(path).settings.haftung_bestaetigt
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", stamp)
    assert wiz.schritt_knoepfe[-1].isEnabled()                       # 2k: „Fertig“ per Schrittliste erreichbar
    assert _weiter_bis(wiz, "fertig") == einrichtung.SCHRITTE[2:]   # oder jeden Schritt bestätigen
    wiz.back()
    assert wiz.name == "betrieb"
    wiz.close()


def test_cancel_keeps_state_and_next_start_continues_there(qapp, tmp_path, monkeypatch):
    _detect(monkeypatch)
    wiz = _wizard(tmp_path)
    wiz.ck_haftung.setChecked(True)
    wiz.next()
    wiz.rb_ohne.setChecked(True)
    wiz.next()
    wiz.inp_firma.setText("Muster GmbH")
    wiz.next()
    assert wiz.name == "postfach"
    wiz.reject()
    assert wiz.result() == QDialog.DialogCode.Rejected
    again = _wizard(tmp_path)
    assert again.name == "postfach" and again.lbl_schritt.text() == "Schritt 4 von 9"
    assert load_config(tmp_path / "c.json").firmen[0].name == "Muster GmbH"
    again.close()


# ---------- „Weiter“ gesperrt ohne Pflichtangaben bzw. Verbindungstest ----------

def test_next_blocked_without_required_input_and_connection_test(qapp, tmp_path, monkeypatch):
    _detect(monkeypatch)
    results = iter([(False, "Anmeldung abgelehnt. Dieses Postfach braucht ein App-Passwort."),
                    (True, "Lesen und Senden in Ordnung.")])
    wiz = _wizard(tmp_path, tester=lambda account, password: next(results))
    wiz.next()                                                     # ohne Häkchen: bleibt stehen
    assert wiz.name == "willkommen" and not wiz.btn_next.isEnabled()
    wiz.ck_haftung.setChecked(True)
    wiz.next()
    assert wiz.name == "kennwort" and not wiz.btn_next.isEnabled()  # weder Ja noch Nein
    wiz.rb_mit.setChecked(True)
    wiz.inp_pw1.setText("kurz")
    wiz.inp_pw2.setText("kurz")
    assert not wiz.btn_next.isEnabled() and "mindestens" in wiz.lbl_kennwort.text()
    wiz.rb_ohne.setChecked(True)
    wiz.next()
    assert wiz.name == "firma" and not wiz.btn_next.isEnabled()
    wiz.inp_firma.setText("   ")
    assert not wiz.btn_next.isEnabled()
    wiz.inp_firma.setText("Muster GmbH")
    wiz.next()
    assert wiz.name == "postfach" and not wiz.btn_next.isEnabled()
    wiz.ck_betrieblich.setChecked(True)                            # 2y; ohne Häkchen: tests/test_stufe2y.py
    wiz.inp_email.setText("postfach@example.com")
    wiz.inp_pass.setText("erfundenes-app-passwort")
    assert not wiz.btn_next.isEnabled()                            # noch kein Test
    wiz.test_postfach()
    assert not wiz.btn_next.isEnabled() and wiz.lbl_test.text().startswith("✗ Anmeldung abgelehnt")
    wiz.test_postfach()
    assert wiz.btn_next.isEnabled() and wiz.lbl_test.text().startswith("✓")
    wiz.inp_pass.setText("anderes-passwort")                       # Änderung: Test gilt nicht mehr
    assert not wiz.btn_next.isEnabled()
    wiz.close()


def test_unknown_mail_domain_needs_manual_servers(qapp, tmp_path, monkeypatch):
    _detect(monkeypatch)
    wiz = _wizard(tmp_path)
    wiz.inp_email.setText("postfach@unbekannt.example.org")
    wiz.test_postfach()
    assert wiz._tested is None and "von Hand" in wiz.lbl_test.text()
    wiz.close()


def test_target_step_requires_valid_upload_address(qapp, tmp_path, monkeypatch):
    path = _legacy_030(tmp_path, haftung_bestaetigt="2026-12-12T10:00:00")
    data = json.loads(path.read_text(encoding="utf-8"))
    data["settings"]["schutz_aus"] = True
    data["settings"]["haftung_fassung"] = cfg.HAFTUNG_FASSUNG
    path.write_text(json.dumps(data), encoding="utf-8")
    wiz = _wizard(tmp_path)
    assert wiz.name == "ziel" and not wiz.btn_next.isEnabled()
    assert "Rechnungseingang" in wiz.lbl_ziel.text()
    wiz.target_inputs[m.DEFAULT_BELEGTYP_ID].setText("keine-adresse")
    assert not wiz.btn_next.isEnabled() and "keine gültige" in wiz.lbl_ziel.text()
    wiz.target_inputs[m.DEFAULT_BELEGTYP_ID].setText(TARGET)
    assert wiz.btn_next.isEnabled()
    wiz.ck_erechnung.setChecked(True)                              # E-Rechnung an, aber ohne Adresse
    assert not wiz.btn_next.isEnabled()
    wiz.ck_erechnung.setChecked(False)
    wiz.next()
    assert SecretStore().target_address(m.DEFAULT_FIRMA_ID, m.DEFAULT_BELEGTYP_ID) == TARGET
    wiz.close()


# ---------- Ganzer Durchgang ----------

def test_full_walkthrough_from_fresh_install(qapp, tmp_path, monkeypatch):
    _detect(monkeypatch)
    monkeypatch.setattr(DryRunDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    sent, tasks = [], FakeTasks()
    wiz = _wizard(tmp_path, context_factory=_factory(tmp_path, sent), task_runner=tasks)
    assert wiz.btn_next.isDefault() and _unnamed(wiz) == []
    wiz.ck_haftung.setChecked(True)
    wiz.next()
    wiz.rb_mit.setChecked(True)
    wiz.inp_pw1.setText("Neues-Kennwort-1")
    wiz.inp_pw2.setText("Neues-Kennwort-1")
    wiz.next()
    wiz.inp_firma.setText("Muster GmbH")
    wiz.next()
    wiz.ck_betrieblich.setChecked(True)
    wiz.inp_email.setText("postfach@example.com")
    wiz.inp_pass.setText("erfundenes-app-passwort")
    wiz.test_postfach()
    wiz.next()
    wiz.target_inputs[m.DEFAULT_BELEGTYP_ID].setText(TARGET)
    wiz.next()
    assert wiz.name == "absender" and wiz.btn_next.isEnabled() and wiz.ck_vorlagen.isChecked()
    wiz.next()
    assert wiz.name == "probelauf" and not wiz.btn_next.isEnabled()
    assert not einrichtung.abgeschlossen(load_config(tmp_path / "c.json"), SecretStore())
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    assert len(sent) == 1 and wiz.btn_next.isEnabled() and "abgeschlossen" in wiz.lbl_probelauf.text()
    wiz.next()
    assert wiz.name == "betrieb"
    page = wiz.stack.currentWidget()
    assert page.findChild(QLineEdit, "beratung_input") is None and page.findChild(QLineEdit,
                                                                                    "assistent_kontakt_input") is None
    assert not any(w in lbl.text() for lbl in page.findChildren(QLabel) for w in ("Beratung", "Kontakt"))
    wiz.ck_hintergrund.setChecked(True)
    wiz.spin_stunden.setValue(4)
    wiz.next()
    assert wiz.name == "fertig" and wiz.btn_next.text() == "&Fertig"
    summary = wiz.lbl_summary.text()
    assert "Firma: Muster GmbH" in summary and "Kennwort für Postfach-Einstellungen: ja" in summary
    assert "alle 4 Stunde" in summary and "Anzeige:" not in summary
    wiz.next()
    assert wiz.result() == QDialog.DialogCode.Accepted and tasks.on
    conf = load_config(tmp_path / "c.json")
    assert einrichtung.erster_offener(conf, SecretStore()) is None and einrichtung.abgeschlossen(conf, SecretStore())
    assert conf.accounts[0].email == "postfach@example.com" and conf.accounts[0].firma_id == conf.firmen[0].id
    assert kennwort.verify_password("Neues-Kennwort-1", conf.settings.einrichtung_hash)
    assert conf.settings.beratung == "" and conf.settings.support_contact == ""
    text = (tmp_path / "c.json").read_text(encoding="utf-8")
    assert "Neues-Kennwort-1" not in text and "erfundenes-app-passwort" not in text and TARGET not in text
    assert zs.load(tmp_path / "z.json").letzter_abruf
    wiz.close()


def test_every_page_has_accessible_names_and_mnemonics(qapp, tmp_path):
    wiz = _wizard(tmp_path)
    for index in range(len(einrichtung.SCHRITTE)):
        wiz.show_step(index)
        assert _unnamed(wiz.stack.currentWidget()) == [], einrichtung.SCHRITTE[index]
    assert wiz.btn_back.text() == "&Zurück" and wiz.btn_cancel.accessibleName() == "Abbrechen"
    for label in wiz.findChildren(QLabel):
        if label.buddy() is not None:
            assert "&" in label.text(), label.text()                 # Tastenkürzel Alt+Buchstabe
    wiz.close()


# ---------- Kennwort optional ----------

def test_without_password_shortcut_opens_setup_directly(qapp, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(KennwortDialog, "exec", lambda self: pytest.fail("kein Kennwort festgelegt"))
    win = _mandant(_complete_config(tmp_path), setup_factory=lambda: opened.append(1) or QMainWindow())
    {sc.key().toString(): sc for sc in win.findChildren(QShortcut)}["Ctrl+Shift+E"].activated.emit()
    assert opened == [1]
    win.setup_window.close()
    qapp.processEvents()
    win.close()


def test_password_can_be_set_and_removed_later(qapp, tmp_path, monkeypatch):
    path = _complete_config(tmp_path)
    setup = SetupWindow(config_path=path, secrets=SecretStore(), ledger_path=tmp_path / "l.json",
                        zustand_path=tmp_path / "z.json", task_runner=FakeTasks())
    assert not setup.btn_remove_password.isEnabled()

    def set_new(self):
        self.inp_password.setText("Spaeter-123")
        self.inp_repeat.setText("Spaeter-123")
        self.accept()
        return self.result()
    monkeypatch.setattr(KennwortDialog, "exec", set_new)
    setup.change_password()
    s = load_config(path).settings
    assert kennwort.verify_password("Spaeter-123", s.einrichtung_hash) and not s.schutz_aus
    assert setup.btn_remove_password.isEnabled()
    monkeypatch.setattr(SetupWindow, "_confirm", lambda self, text: True)
    setup.remove_password()
    s = load_config(path).settings
    assert s.einrichtung_hash == "" and s.schutz_aus and not setup.btn_remove_password.isEnabled()
    assert einrichtung.erster_offener(load_config(path), SecretStore()) is None   # bleibt eingerichtet
    setup.close()


# ---------- Anzeigetext ----------

INTRO = "Sendet Ihre Rechnungs-Mails automatisch an DATEV Unternehmen online."


def test_display_text_is_fixed_and_old_fields_are_ignored(qapp, tmp_path):
    """2i: fester Satz zum Ziel; alte Felder „beratung“ und „support_contact“ werden nirgends angezeigt."""
    assert month_sentence(2) == "Diesen Monat wurden 2 Belege an DATEV übermittelt."
    path = _complete_config(tmp_path, beratung="Erfundene Bezeichnung", support_contact="Telefon 0000 000000")
    ledger = Ledger(tmp_path / "l.json")
    ledger.finish(ledger.begin("k1", firma_id=m.DEFAULT_FIRMA_ID), "gesendet")
    state = zs.Zustand(letzter_abruf="2026-12-12T10:00:00", allgemein=["Ein erfundener Fehler."])
    zs.save(state, tmp_path / "z.json")
    month = ledger.entries[0].finished[:7]
    win = _mandant(path, today=date.fromisoformat(month + "-15"))
    assert win.findChild(QLabel, "mandant_intro").text() == INTRO
    assert win.findChild(QLabel, f"mandant_count_{m.DEFAULT_FIRMA_ID}").text() == "1"
    assert "Diesen Monat wurde 1 Beleg an DATEV übermittelt." in win.firma_frames[0].accessibleName()
    assert win.error_box.text() == "Ein erfundener Fehler."
    texte = [lbl.text() for lbl in win.findChildren(QLabel)] + [win.lbl_was_tun.accessibleDescription()]
    assert not any(alt in t for t in texte for alt in ("Erfundene Bezeichnung", "0000 000000", "wenden Sie sich"))
    assert win.btn_run.accessibleDescription() == \
        "Holt neue Rechnungs-Mails und sendet sie an DATEV Unternehmen online."
    win.close()
    assert AboutDialog().findChild(QLabel, "about_intro_label").text() == INTRO[:-1] + " (Upload Mail)."
    setup = SetupWindow(config_path=path, secrets=SecretStore(), ledger_path=tmp_path / "l.json",
                        zustand_path=tmp_path / "z.json", task_runner=FakeTasks())
    assert setup.lbl_intro.text() == INTRO
    assert setup.findChild(QLineEdit, "beratung_input") is None and setup.findChild(QLineEdit, "contact_input") is None
    hint = setup.make_firma_dialog(setup.conf.firmen[0]).findChild(QLabel, "firma_portal_hint_label").text()
    assert hint.startswith("Für die Buchhaltung brauchen Sie")
    setup.set_farbschema()                                      # irgendein Speichern im Einrichtungsbereich
    setup.close()
    gespeichert = json.loads(path.read_text(encoding="utf-8"))["settings"]
    assert gespeichert["beratung"] == "Erfundene Bezeichnung"   # alte Werte bleiben still in der Datei
    assert gespeichert["support_contact"] == "Telefon 0000 000000"


def test_old_config_with_both_fields_loads_and_keeps_values(tmp_path):
    """Einstellungsdatei aus 0.7 mit „beratung“ und „support_contact“: lädt ohne Fehler, Speichern behält beides."""
    path = tmp_path / "alt.json"
    path.write_text(json.dumps({"schema": 2, "settings": {"beratung": "Erfundenes Büro",
                                                          "support_contact": "Telefon 0000 000000",
                                                          "first_run_done": True}}), encoding="utf-8")
    conf = load_config(path)
    conf.settings.tray_minuten = 15
    save_config(conf, path)
    settings = json.loads(path.read_text(encoding="utf-8"))["settings"]
    assert settings["beratung"] == "Erfundenes Büro" and settings["support_contact"] == "Telefon 0000 000000"
    assert settings["tray_minuten"] == 15 and not hasattr(conf.settings, "beratung_text")


def test_old_word_is_gone_from_code_ui_and_readme():
    files = list(ROOT.joinpath("belegbot").rglob("*.py")) + [ROOT / "README.md", ROOT / "docs" / "TECHNIK.md"]
    files += [p for p in ROOT.joinpath("belegbot").rglob("*.json")]
    # 2y: genau dieser eine Satz des Warnkastens „kein privates Postfach“ ist erlaubt, sonst weiterhin nichts
    satz = f"Sonst können auch private Rechnungen bei Ihrer {ALT_WORT} landen."
    assert cfg.POSTFACH_WARNUNG_TEXT.startswith(satz)
    texte = {p.name: p.read_text(encoding="utf-8") for p in files}
    assert sorted(name for name, text in texte.items() if satz in text) == ["README.md", "TECHNIK.md", "config.py"]
    assert [name for name, text in texte.items() if ALT_WORT.lower() in text.replace(satz, "", 1).lower()] == []


# ---------- Ampel und „Jetzt senden“ ----------

def test_no_green_light_before_first_successful_run(qapp, tmp_path):
    path = _complete_config(tmp_path)
    win = _mandant(path)
    ampel = win.findChild(QLabel, f"mandant_ampel_{m.DEFAULT_FIRMA_ID}")
    assert ampel.property("rolle") == "ampel_neutral" and ampel.accessibleName() == "Noch kein Abruf"
    assert win.btn_run.isEnabled()
    win.close()
    zs.save(zs.Zustand(letzter_abruf="2026-12-12T10:00:00"), tmp_path / "z.json")
    win = _mandant(path)
    ampel = win.findChild(QLabel, f"mandant_ampel_{m.DEFAULT_FIRMA_ID}")
    assert ampel.property("rolle") == "ampel_gruen" and ampel.accessibleName() == "Aktiv"
    assert win.findChild(QLabel, "mandant_status_titel").text() == "Alles in Ordnung"
    win.close()
    zs.save(zs.Zustand(letzter_abruf="2026-12-12T10:00:00", allgemein=["Erfundener Fehler"]), tmp_path / "z.json")
    win = _mandant(path)
    assert win.findChild(QLabel, f"mandant_ampel_{m.DEFAULT_FIRMA_ID}").property("rolle") == "ampel_rot"
    win.close()


def test_grey_state_and_run_button_locked_before_setup_is_complete(qapp, tmp_path):
    path = _complete_config(tmp_path, first_run_done=False)        # nur der Probelauf fehlt
    zs.save(zs.Zustand(letzter_abruf="2026-12-12T10:00:00"), tmp_path / "z.json")
    win = _mandant(path)
    ampel = win.findChild(QLabel, "mandant_ampel_setup")
    assert ampel.property("rolle") == "ampel_grau"
    assert ampel.text() == "Noch nicht eingerichtet – bitte über „Einstellungen“ (Zahnrad oben rechts) einrichten."
    assert win.findChild(QLabel, f"mandant_ampel_{m.DEFAULT_FIRMA_ID}") is None
    assert not win.btn_run.isEnabled()
    assert win.lbl_status.text() == "„Jetzt senden“ geht erst, wenn die Einrichtung abgeschlossen ist."
    win.start_run()
    assert win.worker is None                                      # gesperrt, auch beim direkten Aufruf
    assert _unnamed(win) == []
    win.close()


def test_every_light_has_symbol_and_text_not_only_colour():
    from belegbot.ui.mandant import AMPEL
    symbols = [symbol for symbol, _text in AMPEL.values()]
    assert len(set(symbols)) == 4 and all(text for _s, text in AMPEL.values())


# ---------- Kontrast (WCAG AA) ----------

@pytest.mark.parametrize("farbe", ["link", "grau", "neutral", "gruen", "rot", "text", "leise"])
@pytest.mark.parametrize("hintergrund", ["grund", "flaeche"])
def test_contrast_of_link_and_light_colours_is_at_least_4_5(farbe, hintergrund):
    assert kontrast(FARBEN[farbe], FARBEN[hintergrund]) >= 4.5


def test_contrast_formula_matches_known_values():
    assert round(kontrast("#000000", "#FFFFFF"), 1) == 21.0
    assert round(kontrast("#FFFFFF", "#FFFFFF"), 1) == 1.0
    assert round(kontrast("#777777", "#FFFFFF"), 2) == 4.48       # bekannter Grenzfall knapp unter AA


def test_links_use_fixed_colour_also_when_visited(qapp, tmp_path):
    before_sheet, before_palette = qapp.styleSheet(), qapp.palette()
    apply_style(qapp)
    palette = qapp.palette()
    assert palette.color(QPalette.ColorRole.Link).name().upper() == FARBEN["link"]
    assert palette.color(QPalette.ColorRole.LinkVisited).name().upper() == FARBEN["link"]
    qapp.setStyleSheet(before_sheet)
    qapp.setPalette(before_palette)
    win = _mandant(tmp_path / "frisch.json")
    link = win.findChild(QLabel, "mandant_about_link").text()
    assert f"color:{FARBEN['link']}" in link and "underline" in link
    win.close()


# ---------- Stufe 2e-1: Abschluss ohne Versand, gesperrte Knöpfe, Fassung des Haftungshinweises ----------

def _at_probelauf(tmp_path, mails, sent):
    """Einstellung, die an Schritt 7 hängt (alles erledigt außer Probelauf und Betrieb)."""
    _complete_config(tmp_path, first_run_done=False, assistent_erledigt=["firma", "absender"])
    secret_store.set_target_address(m.DEFAULT_FIRMA_ID, m.DEFAULT_BELEGTYP_ID, TARGET)

    def factory(log, should_stop):
        ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": mails}), ledger_path=tmp_path / "l.json",
                           first_run_done=False)
        ctx.send = lambda *a: sent.append(a) or SendResult("gesendet", 250, "")
        return ctx
    return _wizard(tmp_path, context_factory=factory)


def test_step_7_with_zero_hits_finishes_via_weiter(qapp, tmp_path, isolated_home):
    sent = []
    wiz = _at_probelauf(tmp_path, [], sent)
    assert wiz.name == "probelauf" and wiz.lbl_schritt.text() == "Schritt 7 von 9"     # Wiedereinstieg an Schritt 7
    assert not wiz.btn_next.isEnabled() and not hasattr(wiz, "btn_abschliessen")       # 2k: kein Sonderknopf
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    assert wiz.lbl_probelauf.text() == ("Noch keine Rechnungen gefunden – das ist bei einer neuen Einrichtung "
                                        "normal. Ab jetzt prüft BelegBot Ihr Postfach regelmäßig und sendet neue "
                                        "Rechnungen automatisch an DATEV.")
    assert wiz.btn_next.isEnabled() and "Ausnahmen" not in wiz.lbl_probelauf.text()
    wiz.next()
    conf = load_config(tmp_path / "c.json")
    assert conf.settings.first_run_done and einrichtung.abgeschlossen(conf, SecretStore())
    assert wiz.name == "betrieb" and sent == []                                      # weiter mit Schritt 8
    wiz.close()


@pytest.mark.parametrize("accept", [True, False])
def test_step_7_with_hits_can_finish_without_sending(qapp, tmp_path, isolated_home, monkeypatch, accept):
    pdf = rechnung_pdf()
    sent = []
    monkeypatch.setattr(DryRunDialog, "exec", lambda self: QDialog.DialogCode.Accepted if accept else 0)
    monkeypatch.setattr(DryRunDialog, "selected_belege", lambda self: [])            # alle Treffer abgewählt
    from belegbot.ui import dry_run
    asked = []
    monkeypatch.setattr(dry_run, "frage_nicht_gesendet", lambda parent, count: asked.append(count) or count == 1)
    wiz = _at_probelauf(tmp_path, [build_mail(attachments=[("r.pdf", pdf, "application/pdf")])], sent)
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    from belegbot.ui import dry_run                      # Stufe 2e-2: Hinweis, dann Treffer auf die Ausnahmeliste
    if accept:                                           # „Ohne Senden bestätigen“ (2k): sofort abgeschlossen
        assert sent == [] and asked == [1] and wiz.btn_next.isEnabled()
        assert wiz.lbl_probelauf.text().endswith("Freigeben können Sie sie später unter Einstellungen → Ausnahmen.")
    else:                                                # nur geschlossen: „Weiter“ frei, Hinweis beim Verlassen
        assert sent == [] and asked == [] and "nichts gesendet" in wiz.lbl_probelauf.text()
        assert wiz.btn_next.isEnabled()
    wiz.next()
    conf = load_config(tmp_path / "c.json")
    assert conf.settings.first_run_done and wiz.name == "betrieb" and asked == [1]
    assert [e.label.split(" – ")[0] for e in conf.exclusions] == [dry_run.NICHT_GESENDET]
    wiz.close()


def test_back_is_not_usable_on_step_1(qapp, tmp_path):
    wiz = _wizard(tmp_path)
    assert wiz.name == "willkommen" and not wiz.btn_back.isEnabled()
    assert not wiz.btn_back.isEnabled()
    wiz.back()
    assert wiz.name == "willkommen"
    wiz.close()


def test_back_works_after_resume_at_probelauf_and_keeps_state(qapp, tmp_path, isolated_home):
    """2i: Wiedereinstieg an Schritt 7 (leerer Verlauf): „Zurück“ geht einen Schritt zurück, der Stand des
    Probelaufs bleibt; während eines Abrufs bleibt „Zurück“ gesperrt."""
    sent = []
    wiz = _at_probelauf(tmp_path, [], sent)
    assert wiz.name == "probelauf" and wiz.btn_back.isEnabled()
    wiz.btn_probelauf.click()
    assert wiz.busy() and not wiz.btn_back.isEnabled()                 # Abruf läuft: nicht zurück
    _drain(qapp, wiz)
    assert wiz.lbl_probelauf.text() == KEINE_TREFFER and wiz.btn_next.isEnabled()
    wiz.back()
    assert wiz.name == "absender"
    wiz.next()
    assert wiz.name == "probelauf" and wiz.lbl_probelauf.text() == KEINE_TREFFER
    assert wiz.btn_next.isEnabled()                                    # Stand bleibt, „Weiter“ frei
    wiz.next()
    assert load_config(tmp_path / "c.json").settings.first_run_done and sent == []
    wiz.close()


def _bg(button) -> str:
    image = button.grab().toImage()
    return image.pixelColor(image.width() // 2, 4).name().upper()


def test_disabled_buttons_look_different_and_stay_readable(qapp, tmp_path):
    before = qapp.styleSheet()
    apply_style(qapp)
    try:
        wiz = _wizard(tmp_path)
        wiz.resize(860, 720)
        wiz.show()
        qapp.processEvents()
        gesperrt = _bg(wiz.btn_next)
        wiz.ck_haftung.setChecked(True)
        qapp.processEvents()
        aktiv = _bg(wiz.btn_next)
        assert gesperrt == FARBEN["gesperrt_grund"] and aktiv == FARBEN["akzent"]     # „Weiter“ wie die Vorlage
        wiz.close()
        path = _complete_config(tmp_path)
        win = _mandant(path)
        win.show()
        qapp.processEvents()
        assert win.btn_run.isEnabled() and _bg(win.btn_run) == FARBEN["akzent"]
        win.btn_run.setEnabled(False)
        qapp.processEvents()
        assert _bg(win.btn_run) == FARBEN["gesperrt_grund"]
        win.close()
    finally:
        qapp.setStyleSheet(before)
    sheet = apply_style.__globals__["STIL"] + apply_style.__globals__["STIL_MANDANT"]
    assert "QPushButton:disabled" in sheet and "mandant_run_button:disabled" in sheet
    assert kontrast(FARBEN["text"], FARBEN["flaeche"]) >= 4.5              # Assistent, aktiv
    assert kontrast("#FFFFFF", FARBEN["akzent"]) >= 4.5                     # „Jetzt senden“, aktiv
    assert kontrast(FARBEN["gesperrt_text"], FARBEN["gesperrt_grund"]) >= 3.0   # gesperrt
    assert kontrast(FARBEN["gesperrt_grund"], FARBEN["akzent"]) > 3.0       # deutlich anders als der aktive Block


def test_step_1_shows_current_wording(qapp, tmp_path):
    wiz = _wizard(tmp_path)
    assert wiz.findChild(QLabel, "assistent_haftung_text").text() == cfg.HAFTUNGSHINWEIS
    wiz.close()


def test_new_wording_asks_once_again_in_setup_but_not_in_mandant_view(qapp, tmp_path, isolated_home):
    path = _complete_config(tmp_path, haftung_fassung="0000000000000000")       # ältere Fassung bestätigt
    secret_store.set_target_address(m.DEFAULT_FIRMA_ID, m.DEFAULT_BELEGTYP_ID, TARGET)
    conf = load_config(path)
    assert einrichtung.abgeschlossen(conf, SecretStore()) and einrichtung.erster_offener(conf, SecretStore()) == 0
    shown, opened = [], []

    class Accepting(_FakeAssistent):
        def exec(self):
            self.shown.append(1)
            return QDialog.DialogCode.Accepted

    win = _mandant(path, assistent_factory=lambda: Accepting(shown),
                   setup_factory=lambda: opened.append(1) or QMainWindow())
    win.start()
    assert shown == [] and win.fertig and win.btn_run.isEnabled()        # Übersicht ohne Zusatzfenster
    {sc.key().toString(): sc for sc in win.findChildren(QShortcut)}["Ctrl+Shift+E"].activated.emit()
    assert shown == [1] and opened == [1]                     # erst Hinweis bestätigen, dann Einrichtungsbereich
    win.close()


def test_wizard_reconfirms_old_wording_and_keeps_the_rest(qapp, tmp_path, isolated_home):
    path = _complete_config(tmp_path, haftung_fassung="0000000000000000")
    secret_store.set_target_address(m.DEFAULT_FIRMA_ID, m.DEFAULT_BELEGTYP_ID, TARGET)
    before = load_config(path)
    wiz = _wizard(tmp_path)
    assert wiz.name == "willkommen" and not wiz.ck_haftung.isChecked() and not wiz.btn_next.isEnabled()
    wiz.ck_haftung.setChecked(True)
    wiz.next()
    after = load_config(path)
    assert after.settings.haftung_fassung == cfg.HAFTUNG_FASSUNG
    assert after.settings.haftung_bestaetigt != "2026-12-01T09:00:00"
    assert after.accounts == before.accounts and after.profiles == before.profiles and after.settings.first_run_done
    assert wiz.name == "kennwort"                                    # 2k: genau ein Schritt weiter
    wiz.springe(len(einrichtung.SCHRITTE) - 1)                       # Rest erledigt: „Fertig“ in der Schrittliste
    assert wiz.name == "fertig"
    wiz.close()


def test_same_wording_is_not_asked_again(qapp, tmp_path, isolated_home):
    path = _complete_config(tmp_path)
    secret_store.set_target_address(m.DEFAULT_FIRMA_ID, m.DEFAULT_BELEGTYP_ID, TARGET)
    assert einrichtung.erster_offener(load_config(path), SecretStore()) is None
    shown, opened = [], []
    win = _mandant(path, assistent_factory=lambda: _FakeAssistent(shown),
                   setup_factory=lambda: opened.append(1) or QMainWindow())
    win.start()
    {sc.key().toString(): sc for sc in win.findChildren(QShortcut)}["Ctrl+Shift+E"].activated.emit()
    assert shown == [] and opened == [1]
    win.close()
