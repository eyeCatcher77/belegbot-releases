"""Stufe 2o: Update-Hinweis. Nur 127.0.0.1, nie ins Internet; der Installer wird nie wirklich gestartet."""

from __future__ import annotations

import hashlib
import io
import json
import logging
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMessageBox, QPushButton

from belegbot import betrieb, cli, update
from belegbot import config as cfg
from belegbot.store import load_config, save_config
from belegbot.ui import tray
from belegbot.ui import update as uu
from belegbot.ui.setup_window import SetupWindow
from belegbot.ui.widgets import AboutDialog
from belegbot.ui.worker import PipelineWorker
from tests.test_mandant_ui import _window, eingerichtet
from tests.update_hilfe import HAUPT, b64, oeffentlich, umschlag

PAKET = b"Muster-Installer, kein Programm\n" * 9000
FREMD = "http://fremd.example.invalid/version.json"
ECHT = update.VERSION_URL.partition("latest/")[0] + "download/v99.0.0/BelegBot-Setup-99.0.0.exe"


class Release:
    """Muster-Release auf 127.0.0.1: ``antworten`` je Pfad als Bytes, Weiterleitung („→Adresse“) oder Funktion."""

    def __init__(self):
        self.abrufe, self.antworten = [], {}
        aussen = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                aussen.abrufe.append((self.path, dict(self.headers)))
                antwort = aussen.antworten.get(self.path, 404)
                if callable(antwort):
                    antwort = antwort(self)
                if antwort is None:
                    return
                if isinstance(antwort, str):
                    self.send_response(302)
                    self.send_header("Location", antwort[1:])
                    self.end_headers()
                    return
                self.send_response(200 if isinstance(antwort, bytes) else antwort)
                self.end_headers()
                if isinstance(antwort, bytes):
                    try:
                        self.wfile.write(antwort)
                    except OSError:
                        pass

            def log_message(self, *_args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.basis = f"http://127.0.0.1:{self.server.server_port}"
        self.daten = {"version": "99.0.0", "datum": "2027-01-15", "installer_url": f"{self.basis}/r/BelegBot-Setup.exe",
                      "sha256": hashlib.sha256(PAKET).hexdigest(), "groesse": len(PAKET), "hinweis": "Muster-Hinweis."}
        self.antworten["/r/BelegBot-Setup.exe"] = PAKET
        self.setzen()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def setzen(self, **aendern):
        self.daten.update(aendern)
        self.antworten["/version.json"] = umschlag(self.daten)                            # unterschrieben (2v)


@pytest.fixture
def release(monkeypatch):
    r = Release()
    monkeypatch.setattr(update, "QUELLE", update.Quelle(f"{r.basis}/version.json", f"{r.basis}/r/",
                                                        frozenset({"127.0.0.1"}), "http", 2.0, 5.0,
                                                        oeffentlich(HAUPT)))
    yield r
    r.server.shutdown()
    r.server.server_close()


@pytest.fixture
def temp(tmp_path, monkeypatch):
    ordner = tmp_path / "temp"
    ordner.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(ordner))
    return ordner


@pytest.fixture
def gestartet(monkeypatch):
    """Installer-Start nur als Attrappe."""
    aufrufe = []
    monkeypatch.setattr(update.subprocess, "Popen", lambda args, **kw: aufrufe.append((args, kw)))
    return aufrufe


@pytest.fixture
def paths(tmp_path):
    return eingerichtet(tmp_path)


def _warten(bedingung, sekunden=10.0):
    ende = time.monotonic() + sekunden
    while not bedingung():
        assert time.monotonic() < ende, "Zeitüberschreitung im Test"
        QTest.qWait(10)


def _anbieten(release, **aendern):
    release.setzen(**aendern)
    return update.suchen()


# ---------- Adresse und Hosts ----------
def test_fixed_address_and_hosts():
    assert update.VERSION_URL == ("https://github.com/eyeCatcher77/belegbot-releases/releases/latest/download/"
                                  "version.json")
    assert update.ERLAUBTE_HOSTS == {"github.com", "release-assets.githubusercontent.com",
                                     "objects.githubusercontent.com"}
    q = update.Quelle()
    assert (q.url, q.hosts, q.schema) == (update.VERSION_URL, update.ERLAUBTE_HOSTS, "https")
    assert q.installer_anfang == "https://github.com/eyeCatcher77/belegbot-releases/releases/download/"
    assert (update.MAX_VERSIONSDATEI, update.MAX_INSTALLER) == (16 * 1024, 300 * 1024 * 1024)


@pytest.mark.parametrize("url, erlaubt", [
    (update.VERSION_URL, True),
    ("https://release-assets.githubusercontent.com/x?sp=r&sig=a", True),
    ("https://objects.githubusercontent.com/x", True),
    ("https://github.com:443/x", True),
    ("http://github.com/x", False),
    ("https://github.com:8443/x", False),
    ("https://github.com.example.invalid/x", False),
    ("https://raw.githubusercontent.com/x", False),
    ("https://gist.github.com/x", False),
    ("https://name:wort@github.com/x", False),                                             # leak-gate: ok (erfunden)
    ("https://github.com@fremd.example.invalid/x", False),
    ("ftp://github.com/x", False),
    ("file:///C:/Windows/notepad.exe", False),
    ("https://github.com:abc/x", False),
    ("", False),
])
def test_only_https_on_named_hosts(url, erlaubt):
    q = update.Quelle()
    assert update.adresse_erlaubt(url, q) is erlaubt
    weiter = update._Weiterleitung(q)
    req = urllib.request.Request(update.VERSION_URL)
    if erlaubt:
        assert weiter.redirect_request(req, None, 302, "", {}, url).full_url == url
    else:
        with pytest.raises(update.UpdateFehler, match="nicht erlaubte Adresse"):
            weiter.redirect_request(req, None, 302, "", {}, url)


def test_https_uses_the_verifying_context(monkeypatch):
    """Produktivweg ohne Netz: Opener abfangen und den TLS-Kontext prüfen; es gibt nur https- und Proxy-Wege."""
    import ssl
    gesehen = []
    monkeypatch.setattr(urllib.request.OpenerDirector, "open",
                        lambda self, url, data=None, timeout=None: gesehen.append((self, url, timeout)))
    update._oeffnen(update.VERSION_URL, update.Quelle())
    (opener, url, zeitlimit), = gesehen
    assert url == update.VERSION_URL and zeitlimit == 15.0
    https = next(h for h in opener.handlers if isinstance(h, urllib.request.HTTPSHandler))
    assert https._context.verify_mode == ssl.CERT_REQUIRED and https._context.check_hostname
    assert not set(opener.handle_open) & {"http", "file", "ftp", "data"}
    quelltext = Path(update.__file__).read_text(encoding="utf-8")
    assert "CERT_NONE" not in quelltext and "_create_unverified" not in quelltext


def test_tests_can_never_reach_the_real_address(keine_echte_update_adresse):
    with pytest.raises(pytest.fail.Exception, match="echte Update-Adresse"):
        update._oeffnen(update.VERSION_URL, update.QUELLE)
    assert keine_echte_update_adresse == [update.VERSION_URL]
    keine_echte_update_adresse.clear()                                                    # war Absicht (2x)


# ---------- Versionsdatei ----------
def test_new_same_and_older_version(release):
    angebot = _anbieten(release)
    unterschrieben = release.antworten["/version.json"].decode("utf-8")                   # gemerkt wird die Datei selbst (2v)
    assert asdict(angebot) == {**release.daten, "umschlag": unterschrieben}
    assert update.stand_laden().angebot == unterschrieben
    assert _anbieten(release, version=cfg.VERSION) is None and update.stand_laden().angebot is None
    assert _anbieten(release, version="0.1.0") is None
    (pfad, kopf), *_ = release.abrufe
    assert pfad == "/version.json" and kopf["User-Agent"] == "BelegBot"                 # keine Version, keine Kennung
    assert set(kopf) <= {"Host", "User-Agent", "Connection", "Accept-Encoding"}


def test_versions_compare_as_numbers():
    assert update.ist_neuer("0.14.10", "0.14.9") and update.ist_neuer("1.0.0", "0.99.99")
    assert not update.ist_neuer("0.14.0", "0.14.0") and not update.ist_neuer("0.9.0", "0.14.0")


GUT = {"version": "99.0.0", "datum": "2027-01-15", "installer_url": ECHT, "sha256": "a" * 64, "groesse": 5, "hinweis": ""}


@pytest.mark.parametrize("feld, wert", [
    ("version", "1.0"), ("version", "1.0.0-beta"), ("version", "1.0.0\n"), ("version", 1), ("version", "٣.0.0"),
    ("datum", "15.01.2027"), ("datum", "2027-02-30"), ("datum", None), ("datum", "2027-01-15T00:00"),
    ("installer_url", "http://github.com/eyeCatcher77/belegbot-releases/releases/download/v1/a.exe"),
    ("installer_url", "https://github.com/fremd/repo/releases/download/v1/a.exe"),
    ("installer_url", ECHT.replace("/download/", "/download/../../../../fremd/")),
    ("installer_url", ECHT + "?x=1"), ("installer_url", ECHT[:-4] + ".bat"), ("installer_url", ["x"]),
    ("installer_url", "file:///C:/x.exe"),
    ("sha256", "a" * 63), ("sha256", "g" * 64), ("sha256", None),
    ("groesse", 0), ("groesse", -1), ("groesse", True), ("groesse", "5"), ("groesse", 1.5),
    ("groesse", 300 * 1024 * 1024 + 1), ("hinweis", None), ("hinweis", {"a": 1}),
])
def test_every_field_is_checked(feld, wert):
    q = update.Quelle()
    assert update.angebot_aus(GUT, q).version == "99.0.0"
    with pytest.raises(update.UpdateFehler, match="Versionsdatei"):
        update.angebot_aus({**GUT, feld: wert}, q)
    with pytest.raises(update.UpdateFehler, match="Versionsdatei"):
        update.angebot_aus({k: v for k, v in GUT.items() if k != feld}, q)


def test_hint_is_one_line_of_plain_text():
    hinweis = update.angebot_aus({**GUT, "hinweis": "Zeile\n\x00\u202eeins " + "x" * 900}, update.Quelle()).hinweis
    assert hinweis.startswith("Zeile eins x") and len(hinweis) == 500 and hinweis.isprintable()


@pytest.mark.parametrize("roh", [b"", b"kein JSON", b"[]", b"5", b"null", b"\xff\xfe", b"[" * 10_000, b'{"version": "99.0.0"}'],
                         ids=range(8))
def test_damaged_file_is_rejected_and_old_offer_stays(release, roh):
    assert _anbieten(release)
    release.antworten["/version.json"] = roh
    with pytest.raises(update.UpdateFehler):
        update.suchen()
    assert update.sichtbares_angebot().version == "99.0.0"


def test_size_limit_error_status_and_timeouts(release, monkeypatch):
    release.antworten["/version.json"] = b" " * (16 * 1024 + 1)
    with pytest.raises(update.UpdateFehler, match="größer als erlaubt"):
        update.suchen()
    release.antworten["/version.json"] = 404
    with pytest.raises(update.UpdateFehler, match="404"):
        update.suchen()
    monkeypatch.setattr(update, "QUELLE", update.Quelle(f"{release.basis}/version.json", release.basis,
                                                        frozenset({"127.0.0.1"}), "http", 0.3, 0.8, oeffentlich(HAUPT)))
    release.antworten["/version.json"] = lambda h: time.sleep(1)                          # schweigt
    start = time.monotonic()
    with pytest.raises(update.UpdateFehler, match="Keine Verbindung"):
        update.suchen()
    assert time.monotonic() - start < 1

    def troepfeln(h):
        h.send_response(200)
        h.end_headers()
        try:
            for _ in range(40):
                h.wfile.write(b" ")
                time.sleep(0.1)
        except OSError:
            pass
    release.antworten["/version.json"] = troepfeln                                        # hält die Verbindung offen
    with pytest.raises(update.UpdateFehler, match="Zeitüberschreitung"):
        update.suchen()


def test_redirects_stay_on_allowed_hosts(release):
    release.antworten["/ziel"] = release.antworten["/version.json"]
    release.antworten["/version.json"] = "→/ziel"
    assert update.suchen().version == "99.0.0"
    for ziel, grund in ((FREMD, "nicht erlaubte Adresse"), ("https://127.0.0.1/x", "nicht erlaubte Adresse"),
                        ("http://localhost/x", "nicht erlaubte Adresse"),
                        ("file:///C:/Windows/win.ini", "Fehler 302")):                    # lehnt schon urllib ab
        release.antworten["/version.json"] = "→" + ziel
        with pytest.raises(update.UpdateFehler, match=grund):
            update.suchen()
    release.antworten["/version.json"] = "→/version.json"                                  # Endlosschleife
    with pytest.raises(update.UpdateFehler):
        update.suchen()


# ---------- Takt, Schalter, „Später“ ----------
def test_at_most_once_in_24_hours_even_after_a_failure(release):
    assert update.faellig(1_000_000)
    release.antworten["/version.json"] = 500
    with pytest.raises(update.UpdateFehler):
        update.suchen(jetzt=1_000_000)
    assert not update.faellig(1_000_000 + 24 * 3600 - 1) and update.faellig(1_000_000 + 24 * 3600)
    assert update.faellig(999_000)                                                        # Uhr zurückgestellt
    update.stand_datei().write_text('{"letzte_pruefung": "x", "spaeter": 5, "angebot": []}', encoding="utf-8")
    assert update.faellig() and update.sichtbares_angebot() is None
    for kaputt in ("[]", "{", "[" * 5000):
        update.stand_datei().write_text(kaputt, encoding="utf-8")
        assert update.stand_laden() == update.Stand()


def test_later_hides_until_the_next_new_version(release):
    _anbieten(release)
    assert update.sichtbares_angebot().version == "99.0.0"
    update.spaeter("99.0.0")
    assert update.sichtbares_angebot() is None
    update.suchen()                                                                       # dieselbe Version: bleibt weg
    assert update.sichtbares_angebot() is None
    _anbieten(release, version="99.0.1")
    assert update.sichtbares_angebot().version == "99.0.1"
    update.spaeter("99.0.1")
    update.suchen(von_hand=True)                                                          # ausdrücklich gesucht
    assert update.sichtbares_angebot().version == "99.0.1"


def test_offer_disappears_once_installed(release, monkeypatch):
    _anbieten(release)
    monkeypatch.setattr(cfg, "VERSION", "99.0.0")
    assert update.sichtbares_angebot() is None


def test_manipulated_state_file_cannot_change_the_address(release):
    _anbieten(release)
    stand = update.stand_laden()
    fremd = json.dumps({**release.daten, "installer_url": "http://fremd.example.invalid/a.exe"}).encode("utf-8")
    stand.angebot = json.dumps({**json.loads(stand.angebot), "angaben": b64(fremd)})
    update.stand_speichern(stand)
    assert update.sichtbares_angebot() is None


def _steuerung(paths, monkeypatch, **einstellungen):
    if einstellungen:
        conf = load_config(paths["config_path"])
        for name, wert in einstellungen.items():
            setattr(conf.settings, name, wert)
        save_config(conf, paths["config_path"])
    win = _window(paths)
    return win, uu.UpdateSteuerung(win)


def test_background_check_shows_banner_and_keeps_the_24_hours(qapp, paths, release, monkeypatch):
    win, steuerung = _steuerung(paths, monkeypatch)
    assert win.update_banner is None
    assert steuerung.takt()
    _warten(lambda: win.update_banner is not None)
    assert len(release.abrufe) == 1 and not steuerung.takt() and len(release.abrufe) == 1
    assert win.findChild(QLabel, "mandant_update_titel").text() == "Version 99.0.0 ist verfügbar"
    assert win.findChild(QLabel, "mandant_update_text").text() == "Muster-Hinweis."
    assert [b.text() for b in win.update_banner.findChildren(QPushButton)] == ["Herunterladen und installieren", "Später"]
    win.btn_update_spaeter.click()
    assert win.update_banner is None and update.stand_laden().spaeter == "99.0.0"


def test_switch_off_means_no_request(qapp, paths, release, monkeypatch):
    win, steuerung = _steuerung(paths, monkeypatch, update_suchen=False)
    assert not steuerung.takt() and release.abrufe == []
    assert load_config(Path("gibt-es-nicht.json")).settings.update_suchen                  # Vorgabe an


def test_failures_go_to_the_log_only(qapp, paths, release, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: pytest.fail("Fehlermeldung gezeigt"))
    release.antworten["/version.json"] = 503
    win, steuerung = _steuerung(paths, monkeypatch)
    assert steuerung.takt()
    _warten(lambda: steuerung.suche is None)
    assert "Suche nach Updates nicht möglich: Der Server meldet Fehler 503" in caplog.text
    assert win.update_banner is None


def test_never_during_a_run(qapp, paths, release, monkeypatch):
    win, steuerung = _steuerung(paths, monkeypatch)

    class Laeuft:
        def isRunning(self):
            return True
    win.worker = Laeuft()
    assert not steuerung.takt()
    win.worker = None

    class Einstellungen:
        worker = Laeuft()
    win.setup_window = Einstellungen()
    assert not steuerung.takt()
    win.setup_window = None
    with betrieb.lauf_sperre(wer="geplanter Lauf") as frei:                                # anderer Prozess/Auslöser
        assert frei and betrieb.lauf_aktiv() and not steuerung.takt()
    assert not betrieb.lauf_aktiv() and release.abrufe == []
    assert steuerung.takt()
    _warten(lambda: steuerung.suche is None)


def test_starting_run_ends_a_check_in_progress(release):
    offen, weiter = threading.Event(), threading.Event()

    def langsam(h):
        h.send_response(200)
        h.end_headers()
        h.wfile.write(b" ")
        h.wfile.flush()
        offen.set()
        weiter.wait(5)
        return None
    release.antworten["/version.json"] = langsam
    ergebnis = []

    def suche():
        try:
            ergebnis.append(update.suchen())
        except update.UpdateFehler as exc:
            ergebnis.append(exc)
    t = threading.Thread(target=suche)
    t.start()
    assert offen.wait(5)

    def abruf(_log, _stop):
        weiter.set()
        raise RuntimeError("Muster: weiter geht es hier nicht")
    PipelineWorker(abruf, "run").run()                                                    # direkt, ohne Thread
    t.join(5)
    assert isinstance(ergebnis[0], update.Abgebrochen)


# ---------- Herunterladen ----------
def test_download_checks_size_and_checksum(release, temp):
    stand = []
    paket = update.herunterladen(_anbieten(release), fortschritt=stand.append)
    assert paket.pfad.read_bytes() == PAKET and paket.pfad.name == "BelegBot-Setup-99.0.0.exe"
    assert stand[-1] == len(PAKET) and stand == sorted(stand) and paket.pfad.parent.parent == temp
    paket.entfernen()
    assert list(temp.iterdir()) == []


@pytest.mark.parametrize("fall", ["pruefsumme", "zu-gross", "zu-klein", "fremder-host"])
def test_wrong_download_is_deleted_and_never_offered(release, temp, fall):
    angebot = _anbieten(release, **({"sha256": "0" * 64} if fall == "pruefsumme" else {}))
    pfad = "/r/BelegBot-Setup.exe"
    if fall == "zu-gross":
        release.antworten[pfad] = PAKET + b"mehr"
    if fall == "zu-klein":
        release.antworten[pfad] = PAKET[:-1]
    if fall == "fremder-host":
        release.antworten[pfad] = "→http://fremd.example.invalid/a.exe"
    with pytest.raises(update.UpdateFehler) as info:
        update.herunterladen(angebot)
    assert fall == "fremder-host" or str(info.value) == update.PRUEFSUMME_FALSCH
    assert list(temp.iterdir()) == []


def test_download_can_be_cancelled(release, temp):
    abbruch = threading.Event()
    with pytest.raises(update.Abgebrochen):
        update.herunterladen(_anbieten(release), abbruch, lambda _menge: abbruch.set())
    assert list(temp.iterdir()) == []


def test_installer_starts_without_shell_and_only_with_matching_checksum(release, temp, gestartet, monkeypatch):
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "alt")
    paket = update.herunterladen(_anbieten(release))
    update.installer_starten(paket, "tray")
    (args, kw), = gestartet
    assert args == [str(paket.pfad), "/SP-", "/SILENT", "/NORESTART", "/NEUSTART=tray"]
    assert "shell" not in kw and "_PYI_ARCHIVE_FILE" not in kw["env"] and kw["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    paket.pfad.write_bytes(PAKET[:-1] + b"X")                                             # nach dem Download vertauscht
    with pytest.raises(update.UpdateFehler, match="Prüfsumme"):
        update.installer_starten(paket, "tray")
    assert len(gestartet) == 1 and list(temp.iterdir()) == []


# ---------- Oberfläche: Download, Rückfrage, Start ----------
def _fenster_mit_angebot(paths, release, monkeypatch, mit_tray=True):
    _anbieten(release)
    win = _window(paths)
    tray.TrayController(win, verfuegbar=lambda: mit_tray)
    beendet = []
    monkeypatch.setattr(win, "beenden", lambda: beendet.append(1))
    return win, beendet


@pytest.mark.parametrize("mit_tray, neustart", [(True, "tray"), (False, "fenster")])
def test_install_only_after_download_check_and_question(qapp, paths, release, temp, gestartet, monkeypatch, mit_tray,
                                                        neustart):
    win, beendet = _fenster_mit_angebot(paths, release, monkeypatch, mit_tray)
    fragen = []

    def antwort(box):
        fragen.append(box.text())
        assert gestartet == [] and beendet == []                                          # vor der Antwort passiert nichts
        box.btn_ja.click()
    monkeypatch.setattr(QMessageBox, "exec", antwort)
    win.btn_update_laden.click()
    assert fragen == ["BelegBot wird beendet und die neue Version installiert. Fortfahren?"]
    assert gestartet[0][0][-1] == f"/NEUSTART={neustart}" and beendet == [1]


def test_no_means_nothing_is_started_and_file_is_gone(qapp, paths, release, temp, gestartet, monkeypatch):
    win, beendet = _fenster_mit_angebot(paths, release, monkeypatch)
    monkeypatch.setattr(QMessageBox, "exec", lambda box: box.escapeButton().click())
    win.btn_update_laden.click()
    assert gestartet == [] and beendet == [] and list(temp.iterdir()) == [] and win.update_banner is not None


def test_no_installation_while_a_run_is_active(qapp, paths, release, temp, gestartet, monkeypatch):
    win, beendet = _fenster_mit_angebot(paths, release, monkeypatch)
    texte = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: texte.append(box.text()))
    with betrieb.lauf_sperre(wer="geplanter Lauf"):
        win.btn_update_laden.click()
    assert texte == [uu.ABRUF_LAEUFT] and gestartet == [] and beendet == []
    assert not [a for a in release.abrufe if a[0].endswith(".exe")]


def test_run_that_starts_during_the_question_blocks_installation(qapp, paths, release, temp, gestartet, monkeypatch):
    win, beendet = _fenster_mit_angebot(paths, release, monkeypatch)
    monkeypatch.setattr(uu, "frage_installieren", lambda parent, angebot: monkeypatch.setattr(
        betrieb, "lauf_aktiv", lambda: True) or True)
    texte = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: texte.append(box.text()))
    win.btn_update_laden.click()
    assert texte == [uu.ABRUF_LAEUFT] and gestartet == [] and beendet == [] and list(temp.iterdir()) == []


def test_dialog_shows_checksum_error_and_closes(qapp, release, temp):
    dialog = uu.DownloadDialog(_anbieten(release, sha256="0" * 64))
    dialog.show()
    _warten(lambda: dialog.btn_abbrechen.text() == "Schließen")
    assert dialog.lbl_text.text() == update.PRUEFSUMME_FALSCH and dialog.balken.isHidden()
    dialog.btn_abbrechen.click()
    assert dialog.result() == QDialog.DialogCode.Rejected and dialog.paket is None and list(temp.iterdir()) == []


def test_dialog_cancel_stops_the_download(qapp, release, temp):
    def endlos(h):
        h.send_response(200)
        h.end_headers()
        try:
            while True:
                h.wfile.write(b"x" * 1024)
                time.sleep(0.02)
        except OSError:
            pass
    angebot = _anbieten(release)
    release.antworten["/r/BelegBot-Setup.exe"] = endlos
    dialog = uu.DownloadDialog(angebot)
    dialog.show()
    _warten(lambda: dialog.balken.value() > 0)
    assert " von 0,3 MB" in dialog.lbl_stand.text()
    dialog.btn_abbrechen.click()
    _warten(lambda: not dialog.isVisible())
    _warten(lambda: list(temp.iterdir()) == [])
    assert dialog.paket is None


def test_tray_menu_has_entry_only_while_an_update_waits(qapp, paths, release, monkeypatch):
    win = _window(paths)
    controller = tray.TrayController(win, verfuegbar=lambda: True)

    def texte():
        return [a.text() for a in controller.menu.actions() if not a.isSeparator()][1:]
    assert texte() == list(tray.MENUE)
    _anbieten(release)
    win.reload()
    assert texte() == [tray.MENUE[0], "Version 99.0.0 ist verfügbar …", *tray.MENUE[1:]]
    controller.act_update.trigger()
    assert win.isVisible() and win.update_banner is not None
    win.btn_update_spaeter.click()
    assert texte() == list(tray.MENUE)


# ---------- Einstellungen, „Über BelegBot“ ----------
def _setup(tmp_path):
    return SetupWindow(tmp_path / "c.json", task_runner=lambda args: (1, ""))


def test_setting_and_manual_search(qapp, tmp_path, release):
    win = _setup(tmp_path)
    assert win.ck_update.text().replace("&", "") == "Einmal am Tag nach Updates suchen" and win.ck_update.isChecked()
    assert win.btn_update.text().replace("&", "") == "Jetzt nach Updates suchen"
    win.ck_update.setChecked(False)
    assert not load_config(tmp_path / "c.json").settings.update_suchen
    for aendern, text in (({}, "Version 99.0.0 ist verfügbar. Sie finden sie in der Übersicht."),
                          ({"version": cfg.VERSION}, f"BelegBot {cfg.VERSION} ist aktuell.")):
        release.setzen(**aendern)
        win.btn_update.click()                                                            # auch bei Schalter aus
        assert not win.btn_update.isEnabled()
        _warten(win.btn_update.isEnabled)
        assert win.lbl_update.text() == text
    release.antworten["/version.json"] = 500
    win.btn_update.click()
    _warten(win.btn_update.isEnabled)
    assert win.lbl_update.text() == "Die Suche hat gerade nicht geklappt. Bitte versuchen Sie es später noch einmal."
    vorher = len(release.abrufe)
    with betrieb.lauf_sperre(wer="geplanter Lauf"):
        win.btn_update.click()
    assert win.lbl_update.text() == uu.ABRUF_LAEUFT and len(release.abrufe) == vorher
    win.close()


def test_about_and_readme_name_the_daily_request(qapp):
    dialog = AboutDialog()
    text = dialog.findChild(QLabel, "about_egress_label").text()
    assert "Einmal am Tag" in text and "GitHub" in text and "abschalten" in text and "ohne Telemetrie" in text
    technik = (Path(__file__).resolve().parents[1] / "docs" / "TECHNIK.md").read_text(encoding="utf-8")
    datenschutz = technik.split("\n## Datenschutz\n", 1)[1].split("\n## ", 1)[0]
    assert "GitHub" in datenschutz and "Einmal am Tag nach Updates suchen" in datenschutz


# ---------- Kommandozeile ----------
def test_selftest_update_passes_and_restores_the_source(caplog):
    caplog.set_level(logging.INFO)
    vorher, out = update.QUELLE, io.StringIO()
    assert cli.run_cli(["--selbsttest-update"], out=out) == 0
    assert out.getvalue() == "Selbsttest Update bestanden\n" and "Selbsttest Update bestanden" in caplog.text
    assert update.QUELLE is vorher


def test_selftest_update_fails_when_the_checksum_is_not_checked(monkeypatch):
    monkeypatch.setattr(update.Paket, "stimmt", lambda self: True)
    out = io.StringIO()
    assert cli.run_cli(["--selbsttest-update"], out=out) == 1 and "falsche Prüfsumme angenommen" in out.getvalue()


def test_beenden_asks_the_running_program_and_waits(qapp):
    """Der Installer ruft ``BelegBot.exe --beenden`` auf: sauberes Ende statt Abschuss."""
    assert cli.run_cli(["--beenden"], out=io.StringIO()) == 0                              # nichts läuft
    einzel = tray.Einzelinstanz(tray.instanz_name())
    assert einzel.erste() and einzel.lauschen()
    gehoert = []
    einzel.nachricht.connect(lambda text: (gehoert.append(text), einzel.beenden()))
    proc = subprocess.Popen([sys.executable, "-m", "belegbot", "--beenden"], cwd=Path(__file__).resolve().parents[1])
    try:
        _warten(lambda: proc.poll() is not None, 30)
    finally:
        proc.kill()
        einzel.beenden()
    assert gehoert == ["beenden"] and proc.returncode == 0


def test_beenden_reports_a_program_that_stays(qapp, monkeypatch):
    monkeypatch.setattr(tray, "BEENDEN_WARTEN", 0.3)
    with betrieb.lauf_sperre(wer="geplanter Lauf"):                                        # Versand läuft: nicht stören
        assert cli.run_cli(["--beenden"], out=io.StringIO()) == tray.LAEUFT_NOCH           # seit 2v nicht mehr 1


def test_second_start_message_beenden_ends_the_program(qapp, paths, monkeypatch):
    beendet = []
    monkeypatch.setattr(QApplication, "quit", lambda *a: beendet.append(1))
    win = _window(paths)
    controller = tray.TrayController(win, verfuegbar=lambda: True)
    controller.nachricht("zeigen")
    assert win.isVisible() and beendet == []
    controller.nachricht("beenden")
    _warten(lambda: beendet == [1])
    assert not win.isVisible()
