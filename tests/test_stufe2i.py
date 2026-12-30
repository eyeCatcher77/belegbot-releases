"""Stufe 2i: Fehlerfeld mit Schritt je Fehlerart und einmaligem neuen Versuch, Statuszeile, Takt bei offenen
Einstellungen, Minimieren in den Infobereich. Nur erfundene Daten, kein Netz, keine echte Aufgabenplanung."""

from __future__ import annotations

import errno
import logging
import socket
import ssl
import time
from datetime import datetime

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QLabel

from belegbot.mail import autodetect
from belegbot.mail.autodetect import KEIN_INTERNET, NETZ_GESPERRT, explain_error
from belegbot.ui import mandant
from belegbot.ui.mandant import NEUER_VERSUCH_MINUTEN, PAUSIERT, was_tun_satz
from belegbot.ui.setup_window import LEERLAUF_MINUTEN, SetupWindow
from tests.conftest import MemorySecretStore, make_account, make_context
from belegbot.ui import tray
from tests.test_mandant_ui import _window, eingerichtet
from tests.test_tray import _tray


@pytest.fixture
def paths(tmp_path):
    return eingerichtet(tmp_path)


@pytest.fixture
def ruhig(monkeypatch):
    """Benachrichtigungen und Beenden abfangen (wie in test_tray)."""
    meldungen, beendet = [], []
    monkeypatch.setattr(tray.TrayController, "melden",
                        lambda self, titel, text, warnung=False: meldungen.append((titel, text, warnung)))
    monkeypatch.setattr(QApplication, "quit", lambda *a: beendet.append(1))
    yield meldungen, beendet
    QApplication.instance().setQuitOnLastWindowClosed(True)


# ---------- Befund 2: Texte je Fehlerart ----------
@pytest.mark.parametrize("exc, erwartet", [
    (ConnectionRefusedError(10061, "Verbindung verweigert"), NETZ_GESPERRT),
    (TimeoutError("timed out"), NETZ_GESPERRT),
    (socket.timeout("timed out"), NETZ_GESPERRT),
    (OSError(errno.EHOSTUNREACH, "Host nicht erreichbar"), NETZ_GESPERRT),
    (OSError(None, "Netz nicht erreichbar", None, 10051), NETZ_GESPERRT),
    (socket.gaierror(11001, "getaddrinfo failed"), KEIN_INTERNET),
])
def test_network_errors_in_operation_have_new_texts(exc, erwartet):
    text = explain_error(exc)
    assert text == erwartet and "Port" not in text


@pytest.mark.parametrize("exc, alt", [
    (ConnectionRefusedError(), "Bitte Port und Verschlüsselung prüfen."),
    (TimeoutError(), "Port und Verschlüsselungsart prüfen."),
    (socket.gaierror(11001, "getaddrinfo failed"), "Bitte die Serveradresse prüfen."),
])
def test_port_hint_only_in_setup_test_button(exc, alt):
    assert alt in explain_error(exc, test=True)
    assert alt not in explain_error(exc)


def test_test_button_uses_test_texts(monkeypatch):
    from belegbot.mail import imap_fetch
    monkeypatch.setattr(imap_fetch, "connect_imap", lambda *a, **k: (_ for _ in ()).throw(ConnectionRefusedError()))
    ok, text = autodetect.check_account(make_account(), "erfunden")
    assert not ok and text == "Lesen (IMAP): Der Server lehnt die Verbindung ab. Bitte Port und Verschlüsselung prüfen."


@pytest.mark.parametrize("grund, schritt", [
    (f"Postfach „Test“: {NETZ_GESPERRT}", "Später oder in einem anderen Netz „Erneut versuchen“ wählen."),
    (f"Postfach „Test“: {KEIN_INTERNET}", "Internetverbindung prüfen"),
    ("Postfach „Test“: Anmeldung abgelehnt. Bitte Benutzername und Passwort prüfen.", "App-Passwort"),
    ("Postfach „Test“: kein Kennwort gespeichert", "das Passwort"),
    ("Der IMAP-Zugriff ist für dieses Postfach nicht freigeschaltet.", "IMAP-Zugriff einschalten"),
    ("Das Zertifikat des Servers ist nicht vertrauenswürdig.", "„Verbindung testen“ wählen; dort steht"),
    ("Die Einrichtung ist unvollständig: Für einen Belegtyp fehlt die Zieladresse.", "fehlende Zieladresse"),
    ("2 Rechnungen konnten keiner Firma eindeutig zugeordnet werden.", "Firma zuordnen"),
    ("DATEV hat einen Beleg abgewiesen (r.pdf).", "selbst in DATEV Unternehmen online hochladen"),
    ("Ein erfundener Grund ohne Muster.", "„Erneut versuchen“ wählen. Bleibt der Fehler"),
])
def test_was_tun_names_a_step_per_error_kind_without_help_link(grund, schritt):
    text = was_tun_satz([grund])
    assert schritt in text and "Anleitung" not in text
    assert "wenden Sie sich" not in text and "Kontakt" not in text


def test_was_tun_after_abort_and_each_step_once():
    text = was_tun_satz(["Ein erfundener Grund."], abbruch=True)
    assert text.startswith("„Erneut versuchen“ wählen. Bricht der Abruf wieder ab")
    um = datetime(2026, 12, 14, 13, 45)
    doppelt = was_tun_satz([f"A: {NETZ_GESPERRT}", f"B: {NETZ_GESPERRT}"], versuch_um=um)
    assert doppelt == ("Nichts tun – BelegBot versucht es um 13:45 Uhr von selbst noch einmal. Klappt es dann nicht: "
                       "später oder in einem anderen Netz „Erneut versuchen“ wählen.")


def test_network_reason_names_only_the_cause():
    assert NETZ_GESPERRT == ("Keine Verbindung zum Postfach-Server. Häufig sperrt das Netzwerk den Zugang (z. B. "
                             "Gäste-WLAN, Firmen-Firewall oder VPN). Ihre Einstellungen wurden nicht verändert.")


# ---------- Befund 2: Abruf mit Fehler, einmaliger neuer Versuch ----------
def _fetch_mit(exc):
    def fetch(account, password, profiles, settings, log=None, should_stop=None):
        raise exc
        yield  # pragma: no cover – Generator
    return fetch


def _abruf(qapp, win, aus_tray=False):
    assert win.start_run(aus_tray=aus_tray)
    win.worker.wait(10000)
    qapp.processEvents()


def test_network_error_shows_title_no_fertig_and_retries_exactly_once(qapp, paths, ruhig, tmp_path):
    meldungen = ruhig[0]
    laeufe = []

    def factory(log, should_stop):
        laeufe.append(1)
        return make_context(tmp_path, fetch=_fetch_mit(ConnectionRefusedError(10061, "verweigert")))
    win = _window(paths, context_factory=factory)
    _tray(win)
    _abruf(qapp, win)
    assert win.findChild(QLabel, "mandant_status_titel").text() == "Abruf fehlgeschlagen"
    assert NETZ_GESPERRT in win.error_box.text()
    assert f"um {win.neuer_versuch_um:%H:%M} Uhr von selbst noch einmal" in win.lbl_was_tun.text()
    assert "Anleitung" not in win.lbl_was_tun.text() and "Bitte später" not in win.error_box.text()
    assert "Fertig" not in win.lbl_status.text()
    assert win.neuer_versuch.isActive() and win.neuer_versuch.isSingleShot()
    assert NEUER_VERSUCH_MINUTEN * 60_000 - 5_000 < win.neuer_versuch.remainingTime() <= NEUER_VERSUCH_MINUTEN * 60_000
    assert win.lbl_status.text() == ""                             # keine eigene Zeile „Nächster Versuch um …“
    assert f"nächster Versuch um {win.neuer_versuch_um:%H:%M} Uhr" in win.tray.icon.toolTip()
    assert len(meldungen) == 1                                     # eine Benachrichtigung für den neuen Fehler
    win.neuer_versuch.start(1)                                     # Zeitgeber abgelaufen
    for _ in range(500):                                           # echte Wartezeit, sonst feuert der Zeitgeber nicht
        qapp.processEvents()
        if len(laeufe) == 2:
            break
        time.sleep(0.01)
    win.worker.wait(10000)
    qapp.processEvents()
    assert len(laeufe) == 2                                        # genau ein neuer Versuch …
    assert not win.neuer_versuch.isActive() and win.neuer_versuch_um is None     # … und kein weiterer geplant
    assert win.lbl_status.text() == "" and NETZ_GESPERRT in win.error_box.text()
    assert len(meldungen) == 1                                     # keine Benachrichtigung je Versuch
    for _ in range(20):
        qapp.processEvents()
    assert len(laeufe) == 2                                        # keine Endlosschleife
    _abruf(qapp, win, aus_tray=True)                               # nächster Takt: wieder genau ein Versuch geplant
    assert len(laeufe) == 3 and win.neuer_versuch.isActive()


def test_dns_error_retries_too_and_other_errors_do_not(qapp, paths, ruhig, tmp_path):
    fehler = {"exc": socket.gaierror(11001, "getaddrinfo failed")}
    win = _window(paths, context_factory=lambda log, stop: make_context(tmp_path, fetch=_fetch_mit(fehler["exc"])))
    _abruf(qapp, win)
    assert KEIN_INTERNET in win.error_box.text() and win.neuer_versuch.isActive()
    assert "Internetverbindung prüfen" in win.lbl_was_tun.text()
    fehler["exc"] = ssl.SSLError(1, "[SSL: WRONG_VERSION_NUMBER] wrong version number")
    _abruf(qapp, win)                                              # eigener Abruf ersetzt den geplanten Versuch
    assert not win.neuer_versuch.isActive() and win.lbl_status.text() == ""
    assert "Verbindung testen" in win.lbl_was_tun.text() and "Fertig" not in win.lbl_status.text()


def test_clean_run_still_says_fertig(qapp, paths, ruhig, tmp_path):
    win = _window(paths, context_factory=lambda log, stop: make_context(tmp_path, fetch=lambda *a, **k: iter(())))
    _abruf(qapp, win)
    assert win.lbl_status.text() == "Fertig. Es gab nichts Neues." and not win.neuer_versuch.isActive()


# ---------- Befund 4: Statuszeile ----------
def test_status_line_wraps_long_messages(qapp, tmp_path):
    from belegbot import models as m
    from belegbot.store import save_config
    path = save_config(m.Config(), tmp_path / "c.json")
    win = SetupWindow(path, secrets=MemorySecretStore({}, {}), task_runner=lambda args: (1, ""))
    win.resize(520, 600)
    win.show()
    text = "Fehler: " + NETZ_GESPERRT
    win.statusBar().showMessage(text)
    qapp.processEvents()
    lbl = win.statusBar().lbl
    assert win.statusBar().currentMessage() == text and lbl.wordWrap()
    assert lbl.fontMetrics().horizontalAdvance(text) > lbl.width()            # passt nicht in eine Zeile …
    assert lbl.height() >= lbl.heightForWidth(lbl.width()) > lbl.fontMetrics().height() * 1.5   # … und bricht um
    assert lbl.geometry().right() <= win.statusBar().width()
    win.close()


# ---------- Befund 6: Takt bei offenen Einstellungen ----------
def _setup(paths):
    return SetupWindow(paths["config_path"], secrets=MemorySecretStore({}, {}), ledger_path=paths["ledger_path"],
                       zustand_path=paths["zustand_path"], task_runner=lambda args: (1, ""))


def test_settings_close_after_15_minutes_idle_and_takt_resumes(qapp, paths, ruhig, monkeypatch, caplog):
    win = _window(paths, setup_factory=lambda: _setup(paths))
    controller = _tray(win)
    monkeypatch.setattr(mandant.MandantWindow, "_kennwort_ok", lambda self, conf: True)
    win.open_setup()
    setup = win.setup_window
    assert setup.leerlauf.isActive() and setup.leerlauf.interval() == LEERLAUF_MINUTEN * 60_000
    assert controller.takt_grund() == "Einrichtungsbereich oder Assistent offen"
    assert win.lbl_last.text().endswith(PAUSIERT) and "Abruf pausiert (Einstellungen offen)" in controller.icon.toolTip()
    setup.leerlauf.stop()                                           # Eingabe startet die 15 Minuten neu
    QApplication.sendEvent(setup.tabs, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right,
                                                 Qt.KeyboardModifier.NoModifier))
    assert setup.leerlauf.isActive()
    with caplog.at_level(logging.INFO):
        setup.leerlauf.timeout.emit()                               # 15 Minuten ohne Eingabe
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qapp.processEvents()
    assert win.setup_window is None
    assert any("ohne Eingabe geschlossen" in r.getMessage() for r in caplog.records)
    assert controller.takt_grund() == "" and PAUSIERT not in win.lbl_last.text()
    calls = []
    monkeypatch.setattr(win, "start_run", lambda aus_tray=False: calls.append(aus_tray) or True)
    assert controller.takt() and calls == [True]                    # Takt läuft wieder


def test_settings_stay_open_while_a_run_or_dialog_is_busy(qapp, paths):
    setup = _setup(paths)
    setup.show()

    class Laeuft:
        def isRunning(self):
            return True
    setup.worker = Laeuft()
    setup.leerlauf.stop()
    setup._leerlauf_ende()
    assert setup.isVisible() and setup.leerlauf.isActive()          # verschoben, nicht geschlossen
    setup.worker = None
    setup._leerlauf_ende()
    assert not setup.isVisible()


# ---------- Befund 7: Minimieren ----------
def test_minimize_with_tray_hides_to_notification_area(qapp, paths, ruhig):
    meldungen = ruhig[0]
    win = _window(paths)
    controller = _tray(win)
    win.show()
    win.showMinimized()
    qapp.processEvents()
    assert not win.isVisible() and controller.icon.isVisible()
    assert meldungen == [("BelegBot", "BelegBot läuft im Infobereich weiter. Rechtsklick auf das Symbol für weitere "
                                      "Möglichkeiten.", False)]
    controller.oeffnen()
    assert win.isVisible() and not win.isMinimized()


@pytest.mark.parametrize("tray_an, verfuegbar", [(False, True), (True, False)])
def test_minimize_without_tray_is_normal(qapp, paths, ruhig, tray_an, verfuegbar):
    win = _window(paths)
    win.conf.settings.tray = tray_an
    _tray(win, verfuegbar=verfuegbar)
    win.show()
    win.showMinimized()
    qapp.processEvents()
    assert win.isVisible() and win.isMinimized() and ruhig[0] == []
    win.close()
