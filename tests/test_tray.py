"""Stufe 2g: Infobereich (Tray), Mit Windows starten, Takt-Abruf, gemeinsame Sperre, Einzelinstanz, Kleinigkeiten.

Nur erfundene Daten. Nie echte Registrierung (Ablage als Datei, conftest sichert ab), nie echter Autostart-Ordner,
keine echte Aufgabenplanung, kein Netz. Der Infobereich ist offscreen nicht vorhanden und wird hier vorgegeben.
"""

from __future__ import annotations

import ast
import io
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QPushButton

from belegbot import autostart, betrieb, cli
from belegbot import models as m
from belegbot import zustand as zs
from belegbot.pipeline import collect
from belegbot.store import load_config, save_config
from belegbot.ui import mandant, theme, tray
from belegbot.ui.manuell import ManuellDialog
from belegbot.ui.setup_window import SetupWindow
from belegbot.ui.widgets import apply_style
from tests.conftest import fetch_from, make_account, make_context, make_profile
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung_pdf
from tests.test_mandant_ui import _window, eingerichtet
from tests.test_ui_accessibility import _beleg

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def paths(tmp_path):
    return eingerichtet(tmp_path)


def _tray(win, verfuegbar=True):
    return tray.TrayController(win, verfuegbar=lambda: verfuegbar)


@pytest.fixture
def ruhig(monkeypatch):
    """Benachrichtigungen und Beenden abfangen (nie die Test-Anwendung beenden)."""
    meldungen, beendet = [], []
    monkeypatch.setattr(tray.TrayController, "melden",
                        lambda self, titel, text, warnung=False: meldungen.append((titel, text, warnung)))
    monkeypatch.setattr(QApplication, "quit", lambda *a: beendet.append(1))
    yield meldungen, beendet
    QApplication.instance().setQuitOnLastWindowClosed(True)


# ---------- 1 Einstellungen ----------
def test_old_settings_get_tray_defaults_and_new_values_are_saved(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(json.dumps({"schema": 2, "settings": {"farbschema": "hell", "hintergrund_stunden": 3}}),
                    encoding="utf-8")
    s = load_config(path).settings
    assert (s.tray, s.autostart, s.tray_minuten, s.tray_versand_melden, s.tray_hinweis_gezeigt) == (
        True, True, 30, False, False)
    conf = load_config(path)
    conf.settings.tray, conf.settings.autostart, conf.settings.tray_minuten = False, False, 15
    conf.settings.tray_versand_melden = True
    save_config(conf, path)
    s = load_config(path).settings
    assert (s.tray, s.autostart, s.tray_minuten, s.tray_versand_melden, s.farbschema) == (False, False, 15, True, "hell")


def test_setup_betrieb_tab_saves_tray_settings_and_hides_dependent_ones(qapp, tmp_path):
    path = save_config(m.Config(), tmp_path / "c.json")
    ablage = autostart.DateiAblage(tmp_path / "autostart.json")
    win = SetupWindow(path, task_runner=lambda args: (1, ""), autostart_ablage=ablage)
    assert win.ck_tray.isChecked() and win.ck_autostart.isChecked() and win.cb_minuten.currentData() == 30
    assert [win.cb_minuten.itemText(i) for i in range(3)] == ["15 Minuten", "30 Minuten", "60 Minuten"]
    win.cb_minuten.setCurrentIndex(0)
    win.ck_versand_melden.setChecked(True)
    s = load_config(path).settings
    assert s.tray_minuten == 15 and s.tray_versand_melden and ablage.lesen().endswith("--tray")
    win.ck_tray.setChecked(False)                    # Tray aus: Autostart-Eintrag weg, abhängige Felder weg
    assert ablage.lesen() is None and win.ck_autostart.isHidden() and not win.ck_autostart.isEnabled()
    assert win.cb_minuten.isHidden() and not load_config(path).settings.tray
    win.ck_tray.setChecked(True)
    assert ablage.lesen() is not None and not win.ck_autostart.isHidden()
    win.ck_autostart.setChecked(False)               # nur Autostart aus
    assert ablage.lesen() is None and load_config(path).settings.tray
    win.close()


def test_assistant_step_8_has_tray_checkbox_with_explanation(qapp, tmp_path):
    from belegbot.ui.assistent import TRAY_KURZ, EinrichtungsAssistent
    path = save_config(m.Config(), tmp_path / "c.json")
    ablage = autostart.DateiAblage(tmp_path / "autostart.json")
    dlg = EinrichtungsAssistent(path, task_runner=lambda args: (1, ""), autostart_ablage=ablage)
    box = dlg.findChild(QCheckBox, "assistent_tray_checkbox")
    assert box.text().replace("&", "") == "Im Infobereich weiterlaufen, mit Windows starten" and box.isChecked()
    assert dlg.findChild(object, "assistent_tray_hinweis").text() == TRAY_KURZ
    box.setChecked(False)
    assert dlg._leave_betrieb() and not load_config(path).settings.tray and ablage.lesen() is None
    box.setChecked(True)
    assert dlg._leave_betrieb() and load_config(path).settings.tray and ablage.lesen().endswith("--tray")
    dlg.close()


# ---------- 2 Autostart über austauschbare Schnittstelle ----------
def test_autostart_entry_is_written_and_removed_only_via_interface(tmp_path):
    ablage = autostart.DateiAblage(tmp_path / "a.json")
    s = m.AppSettings()
    assert autostart.abgleichen(s, ablage, aufruf='"C:\\Programme\\BelegBot\\BelegBot.exe" --tray')
    assert ablage.lesen() == '"C:\\Programme\\BelegBot\\BelegBot.exe" --tray'
    s.autostart = False
    assert not autostart.abgleichen(s, ablage) and ablage.lesen() is None
    s.autostart, s.tray = True, False                # ohne Tray-Modus kein Autostart
    assert not autostart.abgleichen(s, ablage) and ablage.lesen() is None
    assert "--tray" in autostart.befehl()
    # BELEGBOT_HOME gesetzt (Tests, portabel): die Standard-Ablage ist eine Datei, nie die Registrierung
    assert isinstance(autostart.standard(), autostart.DateiAblage)
    assert autostart.RUN_KEY == r"Software\Microsoft\Windows\CurrentVersion\Run"   # nur HKCU, keine Adminrechte


# ---------- 1 Schließen, Menü, Symbol ----------
def test_close_with_tray_hides_window_and_keeps_running(qapp, paths, ruhig):
    meldungen, beendet = ruhig
    win = _window(paths)
    controller = _tray(win)
    win.show()
    assert not qapp.quitOnLastWindowClosed()
    win.close()
    assert not win.isVisible() and controller.icon.isVisible() and controller.timer.isActive()
    assert meldungen == [("BelegBot", tray.ERSTMALS_VERSTECKT, False)] and beendet == []
    assert load_config(paths["config_path"]).settings.tray_hinweis_gezeigt
    win.show()
    win.close()                                      # zweites Mal: keine Benachrichtigung mehr
    assert len(meldungen) == 1 and not win.isVisible()
    controller.oeffnen()                             # Doppelklick/Linksklick bzw. „Übersicht öffnen“
    assert win.isVisible()


def test_close_with_tray_off_ends_like_before(qapp, paths, ruhig):
    conf = load_config(paths["config_path"])
    conf.settings.tray = False
    save_config(conf, paths["config_path"])
    win = _window(paths)
    controller = _tray(win)
    win.show()
    assert qapp.quitOnLastWindowClosed() and not controller.icon.isVisible() and not controller.timer.isActive()
    win.close()
    assert not win.isVisible() and ruhig[0] == []


def test_close_without_system_tray_ends_like_before(qapp, paths, ruhig):
    win = _window(paths)
    _tray(win, verfuegbar=False)                     # Infobereich fehlt: nie ein unsichtbares Programm
    win.show()
    win.close()
    assert qapp.quitOnLastWindowClosed() and ruhig[0] == []


def test_menu_entries_and_their_effect(qapp, paths, ruhig, monkeypatch):
    _meldungen, beendet = ruhig
    win = _window(paths)
    controller = _tray(win)
    texte = [("---" if a.isSeparator() else a.text()) for a in controller.menu.actions()]
    assert texte[1:] == ["---", "Übersicht öffnen", "Jetzt senden", "Einstellungen …", "---", "Beenden"]
    assert texte[0] == "Abruf fehlgeschlagen" and not controller.act_status.isEnabled()   # Status in Worten
    assert controller.menu.defaultAction() is controller.act_oeffnen and controller.act_oeffnen.font().bold()
    calls = []
    monkeypatch.setattr(win, "start_run", lambda aus_tray=False: calls.append(("abrufen", aus_tray)) or True)
    monkeypatch.setattr(win, "open_setup", lambda: calls.append("einstellungen"))
    controller.act_abrufen.trigger()
    controller.act_einstellungen.trigger()
    assert calls == [("abrufen", False), "einstellungen"] and win.isVisible()
    win.hide()
    controller._aktiviert(tray.QSystemTrayIcon.ActivationReason.DoubleClick)
    assert win.isVisible()
    controller.act_beenden.trigger()
    assert beendet == [1] and not win.isVisible() and not controller.icon.isVisible() and win._beendet


@pytest.mark.parametrize("fall, farbe, wort", [
    ("grau", "grau", "Noch nicht eingerichtet"),
    ("gruen", "gruen", "Alles in Ordnung"),
    ("probelauf", "orange", "Eine Firma wartet auf den Probelauf"),
    ("manuell", "orange", "1 E-Rechnung bitte selbst in DATEV hochladen"),
    ("rot", "rot", "Abruf fehlgeschlagen"),
])
def test_status_dot_and_tooltip_per_state(qapp, paths, fall, farbe, wort):
    conf = load_config(paths["config_path"])
    state = zs.Zustand()
    zs.update_from_run(state, conf, [], [])
    if fall == "grau":
        conf.accounts = []                           # Einrichtung offen: kein Postfach
    if fall == "probelauf":
        conf.firmen[1].probelauf_offen = True
    if fall == "manuell":
        state.firmen["fb"]["manuell"].append({"datum": "2026-12-03", "absender": "Lieferant <r@lieferant.example>",
                                              "betreff": "Rechnung", "datei": "x.xml", "grund": "XML",
                                              "schluessel": "k1"})
    if fall == "rot":
        state.allgemein = ["Postfach „Beta“: Anmeldung abgelehnt"]
    state.letzter_abruf = "2026-12-11T14:05:00"
    save_config(conf, paths["config_path"])
    zs.save(state, paths["zustand_path"])
    win = _window(paths)
    controller = _tray(win)
    assert (controller.zustand, controller.status_text) == (farbe, wort)
    assert controller.icon.toolTip().startswith(f"BelegBot – {wort} · letzter Abruf 11.12. 14:05 Uhr")  # + nächster (2h)
    assert controller.act_status.text() == wort                                     # Menü nennt den Status
    bild = tray.symbol_pixmap(farbe, 64).toImage()
    punkt = QColor(bild.pixel(64 - 16, 64 - 16)).name().upper()
    assert punkt == theme.THEMES[theme.HELL][tray.PUNKT[farbe]].upper()
    assert QColor(bild.pixel(20, 6)).name().upper() == theme.THEMES[theme.HELL]["akzent"].upper()


def test_tray_icons_differ_per_state(qapp):
    bilder = {z: tray.symbol_pixmap(z, 32).toImage() for z in tray.PUNKT}
    assert len({b.pixel(32 - 8, 32 - 8) for b in bilder.values()}) == 4


# ---------- Benachrichtigungen ----------
def test_notification_on_new_error_and_optionally_on_sent(qapp, paths, ruhig):
    meldungen = ruhig[0]
    win = _window(paths)
    controller = _tray(win)
    controller.abruf_beendet(["Postfach „Beta“: Anmeldung abgelehnt", "zweiter Grund"], 0)
    assert meldungen == [("BelegBot: bitte prüfen", "Postfach „Beta“: Anmeldung abgelehnt (und 1 weitere)", True)]
    controller.abruf_beendet([], 3)                  # Vorgabe: bei gesendeten Belegen keine Benachrichtigung
    assert len(meldungen) == 1
    win.conf.settings.tray_versand_melden = True
    controller.abruf_beendet([], 3)
    controller.abruf_beendet([], 1)
    assert meldungen[1:] == [("BelegBot", "3 Belege an DATEV gesendet.", False),
                             ("BelegBot", "1 Beleg an DATEV gesendet.", False)]


# ---------- 2 Start mit Windows: kein Fenster ----------
def test_tray_start_opens_no_window(qapp, paths, ruhig):
    win = _window(paths)
    controller = _tray(win)
    controller.start_im_infobereich()
    assert not win.isVisible() and controller.icon.isVisible() and controller.timer.isActive()


def test_tray_start_waits_for_notification_area_then_shows_window(qapp, paths, ruhig):
    win = _window(paths)
    da = {"jetzt": False}
    controller = tray.TrayController(win, verfuegbar=lambda: da["jetzt"])
    controller.start_im_infobereich()
    assert controller._warten.isActive() and not win.isVisible()
    da["jetzt"] = True                               # Infobereich kommt nach dem Anmelden
    controller._infobereich_pruefen()
    assert not controller._warten.isActive() and not win.isVisible() and controller.icon.isVisible()
    da["jetzt"] = False
    controller.start_im_infobereich()
    for _ in range(tray.WARTEN_AUF_INFOBEREICH // 2):
        controller._infobereich_pruefen()
    assert win.isVisible()                           # nie unsichtbar ohne Symbol


# ---------- Einzelinstanz ----------
def test_second_start_opens_overview_of_running_program(qapp, paths, ruhig):
    name = f"BelegBot-test-{os.getpid()}-{time.time_ns()}"
    einzel = tray.Einzelinstanz(name)
    assert einzel.erste() and einzel.lauschen()
    win = _window(paths)
    controller = _tray(win)
    einzel.nachricht.connect(lambda text: controller.oeffnen() if text == "zeigen" else None)
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from PySide6.QtCore import QCoreApplication; "
            "a = QCoreApplication([]); from belegbot.ui import tray; e = tray.Einzelinstanz(sys.argv[2]); "
            "print('erste' if e.erste() else 'zweite', tray.zweiter_start(e, 'zeigen'))")
    proc = subprocess.Popen([sys.executable, "-c", code, str(ROOT), name], stdout=subprocess.PIPE, text=True)
    ende = time.time() + 20
    while proc.poll() is None and time.time() < ende:
        qapp.processEvents()
        time.sleep(0.01)
    qapp.processEvents()
    assert proc.stdout.read().strip() == "zweite True" and win.isVisible()
    einzel.beenden()
    zweite = tray.Einzelinstanz(name)                 # nach dem Beenden darf wieder einer starten
    assert zweite.erste()
    zweite.beenden()


def test_run_gui_second_start_exits_without_window(qapp, monkeypatch):
    from belegbot import programmdateien
    monkeypatch.setattr(programmdateien, "fehlende", lambda: [])
    monkeypatch.setattr(tray, "zweiter_start", lambda einzel, nachricht: True)
    monkeypatch.setattr(mandant, "MandantWindow", lambda *a, **k: pytest.fail("zweites Fenster"))
    assert mandant.run_gui(["--tray"]) == 0


# ---------- 3 Takt ----------
def test_takt_starts_run_but_not_with_setup_or_modal_dialog_open(qapp, paths, ruhig, monkeypatch):
    win = _window(paths)
    controller = _tray(win)
    assert controller.timer.interval() == 30 * 60_000
    calls = []
    monkeypatch.setattr(win, "start_run", lambda aus_tray=False: calls.append(aus_tray) or True)
    assert controller.takt() and calls == [True]
    win.setup_window = object()                      # Einrichtungsbereich offen
    assert not controller.takt() and controller.takt_grund() == "Einrichtungsbereich oder Assistent offen"
    win.setup_window = None
    dialog = QDialog()
    monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: dialog))   # Assistent offen
    assert not controller.takt() and calls == [True]


def test_takt_waits_for_first_probelauf_and_skips_when_all_firms_open(qapp, paths, ruhig):
    conf = load_config(paths["config_path"])
    conf.settings.first_run_done = False
    save_config(conf, paths["config_path"])
    controller = _tray(_window(paths))
    assert controller.takt_grund() in ("Einrichtung nicht abgeschlossen", "erster Probelauf noch nicht bestätigt")
    assert not controller.takt()
    conf.settings.first_run_done = True
    for firma in conf.firmen:
        firma.probelauf_offen = True
    save_config(conf, paths["config_path"])
    controller = _tray(_window(paths))
    assert controller.takt_grund() == "Probelauf aller Firmen offen" and not controller.takt()


def test_takt_interval_follows_setting(qapp, paths, ruhig):
    conf = load_config(paths["config_path"])
    conf.settings.tray_minuten = 15
    save_config(conf, paths["config_path"])
    win = _window(paths)
    controller = _tray(win)
    assert controller.timer.interval() == 15 * 60_000
    conf.settings.tray_minuten = 60
    save_config(conf, paths["config_path"])
    win.reload()                                     # z. B. nach dem Schließen der Einrichtung
    assert controller.timer.interval() == 60 * 60_000


def test_takt_run_does_not_fetch_mailboxes_of_firm_with_open_probelauf(tmp_path):
    pdf = rechnung_pdf("T-1")
    raw = build_mail(attachments=[("r.pdf", pdf, "application/pdf")])
    fetched = []
    accounts = [make_account(account_id="acc-a"), make_account(account_id="acc-b")]
    accounts[0].firma_id, accounts[1].firma_id = "fa", "fb"

    def fetch(account, *a, **k):
        fetched.append(account.id)
        return fetch_from({"acc-a": [raw], "acc-b": [raw]})(account, *a, **k)
    ctx = make_context(tmp_path, accounts=accounts, profiles=[make_profile("acc-a"), make_profile("acc-b")],
                       fetch=fetch, firmen=[m.Firma("fa", "Alpha"), m.Firma("fb", "Beta", probelauf_offen=True)])
    ctx.ohne_offene_probelaeufe = True
    collect(ctx)
    assert fetched == ["acc-a"]
    fetched.clear()
    ctx.ohne_offene_probelaeufe = False              # Gegenprobe: Probelauf/Einrichtung ruft alle ab
    collect(ctx)
    assert fetched == ["acc-a", "acc-b"]


def test_tray_run_context_and_silent_skip_when_lock_busy(qapp, paths, ruhig, tmp_path):
    seen = []

    def factory(log, should_stop):
        seen.append(1)
        return make_context(tmp_path)
    win = _window(paths, context_factory=factory)
    _tray(win)
    with betrieb.lauf_sperre(wer="geplanter Lauf") as frei:
        assert frei
        assert win.start_run(aus_tray=True)
        win.worker.wait(10000)
        qapp.processEvents()
    assert seen == [] and win.worker.besetzt and win.lbl_status.text() == ""     # still übersprungen
    assert win.btn_run.isEnabled()
    assert win._default_context(lambda line: None, lambda: False).ohne_offene_probelaeufe


# ---------- 4 Sperre ----------
def test_two_simultaneous_runs_exactly_one_runs(tmp_path):
    path = tmp_path / "lauf.lock"
    start = threading.Barrier(2)
    ergebnisse, gelaufen = [], []

    def lauf(wer):
        start.wait()
        with betrieb.lauf_sperre(path, wer=wer) as frei:
            ergebnisse.append(frei)
            if frei:
                gelaufen.append(wer)
                time.sleep(0.5)
    threads = [threading.Thread(target=lauf, args=(w,)) for w in ("Takt im Infobereich", "geplanter Lauf")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert sorted(ergebnisse) == [False, True] and len(gelaufen) == 1
    assert not path.exists()                         # nach dem Lauf freigegeben
    with betrieb.lauf_sperre(path) as frei:
        assert frei


def test_lock_file_holds_pid_time_and_who(tmp_path):
    path = tmp_path / "lauf.lock"
    with betrieb.lauf_sperre(path, wer="Jetzt senden", now=lambda: 1000.0) as frei:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert frei and data["pid"] == os.getpid() and data["zeit"] == 1000.0 and data["wer"] == "Jetzt senden"


def test_orphaned_lock_is_cleaned_up(tmp_path, caplog):
    path = tmp_path / "lauf.lock"
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    path.write_text(json.dumps({"pid": proc.pid, "zeit": time.time(), "token": "alt", "wer": "x"}), encoding="utf-8")
    caplog.set_level(logging.INFO, logger="belegbot.betrieb")
    with betrieb.lauf_sperre(path) as frei:          # Prozess beendet
        assert frei
    assert "Verwaiste Sperre aufgeräumt" in caplog.text and "beendet" in caplog.text
    path.write_text(json.dumps({"pid": os.getpid(), "zeit": time.time() - 31 * 60, "token": "alt", "wer": "x"}),
                    encoding="utf-8")
    with betrieb.lauf_sperre(path) as frei:          # älter als 30 Minuten
        assert frei
    assert "ohne Lebenszeichen" in caplog.text
    path.write_text(json.dumps({"pid": os.getpid(), "zeit": time.time() - 29 * 60, "token": "alt", "wer": "x"}),
                    encoding="utf-8")
    with betrieb.lauf_sperre(path) as frei:          # Gegenprobe: lebt und jünger als 30 Minuten
        assert not frei
    path.write_text("unlesbar", encoding="utf-8")    # z. B. Sperrdatei einer älteren Version
    with betrieb.lauf_sperre(path) as frei:
        assert frei


def test_scheduled_run_respects_lock_and_logs_skip(tmp_path, caplog):
    sent = []
    args = ["--run", "--hintergrund", "--config", str(save_config(m.Config(), tmp_path / "c.json"))]
    caplog.set_level(logging.INFO, logger="belegbot.betrieb")
    notes = []
    with betrieb.lauf_sperre(wer="Takt im Infobereich") as frei:
        assert frei
        code = cli.run_cli(args, out=io.StringIO(), context_factory=lambda conf, log: sent.append(1),
                           notifier=lambda *a: notes.append(a))
    assert code == 3 and sent == [] and notes == []
    assert "Abruf übersprungen (geplanter Lauf): ein anderer Abruf läuft (Takt im Infobereich" in caplog.text


# ---------- 5a (a) Umschalter Hell/Dunkel ----------
@pytest.mark.parametrize("start, angezeigt, erwartet", [
    ("hell", "hell", "dunkel"), ("dunkel", "dunkel", "hell"), ("system", "hell", "dunkel"), ("system", "dunkel", "hell"),
])
def test_toggle_switches_and_saves_scheme(qapp, paths, monkeypatch, start, angezeigt, erwartet):
    monkeypatch.setattr(theme, "system_dunkel", lambda app=None: angezeigt == "dunkel")
    conf = load_config(paths["config_path"])
    conf.settings.farbschema = start
    save_config(conf, paths["config_path"])
    apply_style(qapp, start)
    assert theme.aktiv() == angezeigt
    win = _window(paths)
    knopf = win.findChild(QPushButton, "mandant_farbschema_button")
    assert knopf.accessibleName() == "Hell/Dunkel umschalten" and knopf.toolTip() == "Hell/Dunkel umschalten"
    assert knopf.text() == ""                        # nur Symbol (Sonne/Mond aus assets), kein Emoji
    knopf.click()
    assert theme.aktiv() == erwartet and load_config(paths["config_path"]).settings.farbschema == erwartet
    apply_style(qapp, "hell")


def test_toggle_sits_left_of_settings_button(qapp, paths):
    win = _window(paths)
    win.show()
    qapp.processEvents()
    knopf, einstellungen = win.btn_farbschema, win.btn_settings
    assert knopf.mapTo(win, knopf.rect().topRight()).x() < einstellungen.mapTo(win, einstellungen.rect().topLeft()).x()
    win.close()


# ---------- 5a (b) „manuell hochladen“ ----------
def test_manual_hint_only_with_entries_and_done_removes_entry(qapp, paths, monkeypatch):
    win = _window(paths)
    assert win.lbl_manuell.text() == "1 E-Rechnung bitte selbst in DATEV hochladen"
    shown = []
    monkeypatch.setattr(ManuellDialog, "exec", lambda self: shown.append(self) or 0)
    win.btn_manuell.click()                          # ohne Kennwort, nur lesen
    tabelle = shown[0].tabelle
    assert tabelle.rowCount() == 1 and "xrechnung.xml" in tabelle.item(0, 2).text()
    assert [tabelle.horizontalHeaderItem(i).text() for i in range(4)] == ["Datum", "Absender", "Betreff", "Grund"]
    assert tabelle.editTriggers() == tabelle.EditTrigger.NoEditTriggers
    assert not shown[0].findChildren(QPushButton, "manual_done_button")              # kein „Erledigt“ hier
    setup = SetupWindow(paths["config_path"], zustand_path=paths["zustand_path"], task_runner=lambda a: (1, ""))
    assert setup.list_manual.rowCount() == 1 and setup.list_manual.frameShape() == setup.list_manual.Shape.NoFrame
    assert setup.tabs.indexOf(setup.list_manual.parentWidget()) == setup.tabs.count() - 1   # Reiter Protokoll
    setup.list_manual.selectRow(0)
    setup.btn_manual_done.click()
    assert setup.list_manual.rowCount() == 0 and zs.load(paths["zustand_path"]).manuell_eintraege() == []
    setup.close()
    win.reload()
    assert win.manuell_hinweis is None and win.centralWidget().findChild(object, "mandant_manuell_hinweis") is None
    state = zs.load(paths["zustand_path"])           # der nächste Abruf bringt den erledigten Eintrag nicht zurück
    zs.update_from_run(state, load_config(paths["config_path"]),
                       [_beleg(1, status=m.MANUELL, source_name="xrechnung.xml", firma_id="fb")], [])
    assert state.manuell_eintraege() == []


def test_old_manual_lines_stay_readable(tmp_path):
    path = tmp_path / "z.json"
    path.write_text(json.dumps({"letzter_abruf": "", "firmen": {"fa": {"fehler": [], "manuell": [
        "2026-12-03  Lieferant <r@lieferant.example>  –  rechnung.xml"]}}}), encoding="utf-8")
    eintrag = zs.load(path).manuell_eintraege()[0]
    assert (eintrag["datum"], eintrag["absender"], eintrag["datei"]) == (
        "2026-12-03", "Lieferant <r@lieferant.example>", "rechnung.xml")


def test_no_manual_hint_without_entries(qapp, paths):
    zs.save(zs.Zustand(letzter_abruf="2026-12-11T14:05:00"), paths["zustand_path"])
    win = _window(paths)
    assert win.manuell_hinweis is None and "Anzeigen" not in [b.text() for b in win.findChildren(QPushButton)]


# ---------- 5a (c) ganze Wörter ----------
PLURAL_KLAMMER = re.compile(r"\w\((e|en|n)\)")


def test_no_parenthesised_plurals_in_visible_texts():
    hits = []
    for path in (ROOT / "belegbot").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                      if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body
                      and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
                if PLURAL_KLAMMER.search(node.value):
                    hits.append(f"{path.name}:{node.lineno}: {node.value[:60]}")
    for path in (ROOT / "belegbot" / "data").glob("*.json"):
        if PLURAL_KLAMMER.search(path.read_text(encoding="utf-8")):
            hits.append(path.name)
    assert hits == []


def test_anzahl_words():
    from belegbot.util import anzahl
    assert [anzahl(n, "Beleg", "Belege") for n in (0, 1, 3)] == ["keine Belege", "1 Beleg", "3 Belege"]
    assert anzahl(2, "E-Rechnung", "E-Rechnungen") == "2 E-Rechnungen" and anzahl(1, "Firma", "Firmen") == "1 Firma"
