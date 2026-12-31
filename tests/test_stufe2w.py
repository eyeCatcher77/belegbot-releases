"""Stufe 2w: „Was ist neu?“ für Nutzer, einmaliger Hinweis nach einem Update, Eintrag ist Pflicht für ein Release.

Nur erfundene Daten, kein Netz, kein Installer. ``belegbot.neuerungen`` wird erst im Test geladen."""

from __future__ import annotations

import json
import re
import shutil
from datetime import date
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QPushButton, QTextBrowser

from belegbot import config as cfg
from belegbot import update
from belegbot import zustand as zs
from belegbot.store import load_config, save_config
from belegbot.ui import widgets
from belegbot.ui.setup_window import SetupWindow
from belegbot.ui.theme import STIL_MANDANT
from belegbot.ui.widgets import AboutDialog, apply_style
from tests.test_assistent import _wizard
from tests.test_mandant_ui import _window, eingerichtet
from tests.test_stufe2v import _release
from tests.test_ui_accessibility import _beleg, _unnamed
from tests.test_update import _anbieten, release  # noqa: F401 – Fixture
from tests.update_hilfe import HAUPT, oeffentlich

ROOT = Path(__file__).resolve().parents[1]
DATEI = ROOT / "belegbot" / "data" / "neuerungen.json"
SAETZE = ["Erster Satz.", "Zweiter Satz."]


def _eintrag(version="0.19.0", datum="2026-12-29", saetze=None):
    return {"version": version, "datum": datum, "saetze": SAETZE if saetze is None else saetze}


def _text(*eintraege):
    return json.dumps({"versionen": list(eintraege)}, ensure_ascii=False)


@pytest.fixture
def datei(tmp_path, monkeypatch):
    """Eigene Datei statt der mitgelieferten; ``datei(None)`` = fehlt."""
    from belegbot import neuerungen
    pfad = tmp_path / "neuerungen.json"
    monkeypatch.setattr(neuerungen, "datei", lambda: pfad)

    def schreiben(inhalt):
        pfad.unlink(missing_ok=True)
        if inhalt is not None:
            pfad.write_bytes(inhalt if isinstance(inhalt, bytes) else inhalt.encode("utf-8"))
    return schreiben


@pytest.fixture
def gezeigt(monkeypatch):
    dialoge = []
    monkeypatch.setattr(widgets.NeuerungenDialog, "exec", lambda self: dialoge.append(self) or 0)
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: pytest.fail(f"nach außen geöffnet: {url}"))
    return dialoge


# ---------- Datei ----------
def test_shipped_file_is_valid_and_names_the_running_version():
    from belegbot import neuerungen
    liste = neuerungen.laden()
    assert liste[0].version == cfg.VERSION and liste[-1].version == "0.19.3"      # 0.19.0 bis 0.19.2: nie veröffentlicht
    zahlen = [update.version_zahlen(n.version) for n in liste]
    assert zahlen == sorted(set(zahlen), reverse=True)
    for n in liste:
        date.fromisoformat(n.datum)
        assert 2 <= len(n.saetze) <= 5
        for satz in n.saetze:
            assert satz.endswith(".") and len(satz) <= 180, satz             # vorgegebener Satz in 0.20.0 (3a)


def test_shipped_texts_are_for_laymen():
    text = DATEI.read_text(encoding="utf-8")
    assert not re.search(r"stufe|https?:|\.py|\.json|\.md|<|IMAP|SMTP|Ed25519|Signatur|Kanzlei|Mandant", text, re.I)


@pytest.mark.parametrize("inhalt", [
    b"", b"{", b"[]", b"\xff\xfe", b"[" * 5000, _text(), '{"versionen": 5}', '{"versionen": [5]}',
    _text(_eintrag(version="0.19")), _text(_eintrag(version=19)), _text(_eintrag(datum="29.12.2026")),
    _text(_eintrag(datum=None)), _text(_eintrag(datum="2026-02-30")), _text(_eintrag(saetze=["Nur einer."])),
    _text(_eintrag(saetze=["Satz."] * 6)), _text(_eintrag(saetze="Text")), _text(_eintrag(saetze=["Gut.", ""])),
    _text(_eintrag(saetze=["Gut.", "x" * 181])), _text(_eintrag(saetze=["Gut.", "Zeile\nZeile."])),
    _text(_eintrag(saetze=["Gut.", 7])), _text(_eintrag("0.19.0"), _eintrag("0.20.0")),
    _text(_eintrag("0.19.0"), _eintrag("0.19.0"))], ids=range(22))
def test_damaged_file_is_refused_and_the_window_says_so(qapp, datei, inhalt):
    from belegbot import neuerungen
    datei(inhalt)
    with pytest.raises(ValueError):
        neuerungen.laden()
    assert widgets.NeuerungenDialog().text.toPlainText() == neuerungen.NICHT_LESBAR


def test_missing_file_is_a_sentence_and_not_a_crash(qapp, datei):
    from belegbot import neuerungen
    datei(None)
    text = widgets.NeuerungenDialog().text.toPlainText()
    assert text == neuerungen.NICHT_LESBAR and "installieren Sie BelegBot neu" in text


def test_file_goes_into_the_build_and_a_defect_does_not_stop_the_start(datei, monkeypatch):
    from belegbot import neuerungen, programmdateien
    datei("{")
    assert programmdateien.fehlende() == []
    monkeypatch.undo()
    assert neuerungen.datei() == DATEI
    spec = (ROOT / "belegbot.spec").read_text(encoding="utf-8")
    assert '(str(project_root / "belegbot" / "data"), "belegbot/data")' in spec


# ---------- Fenster ----------
def test_window_shows_all_versions_newest_first(qapp, datei):
    datei(_text(_eintrag("0.20.0", "2027-01-15", ["Neu A.", "Neu B."]), _eintrag()))
    dialog = widgets.NeuerungenDialog()
    assert dialog.windowTitle() == "Was ist neu?"
    assert dialog.text.toPlainText().splitlines() == [
        "Version 0.20.0 vom 15.01.2027", "Neu A.", "Neu B.", "Version 0.19.0 vom 29.12.2026", *SAETZE]


def test_markup_is_shown_as_text(qapp, datei):
    boese = ["<b>Fett</b> &amp; <img src='http://fremd.example.invalid/a.png'>.",
             "[Klick](https://fremd.example.invalid) **x** <a href='https://fremd.example.invalid'>y</a>."]
    datei(_text(_eintrag(saetze=boese)))
    dialog = widgets.NeuerungenDialog()
    feld = dialog.text
    assert feld.toPlainText().splitlines()[1:] == boese
    assert "<a " not in feld.toHtml() and "<img" not in feld.toHtml()
    assert not feld.openLinks() and not feld.openExternalLinks()


@pytest.mark.parametrize("schema", ["hell", "dunkel"])
def test_window_is_usable_by_keyboard_and_screen_reader(qapp, schema):
    apply_style(qapp, schema)
    dialog = widgets.NeuerungenDialog()
    dialog.show()
    qapp.processEvents()
    assert _unnamed(dialog) == [] and dialog.accessibleName() == "Was ist neu?"
    assert isinstance(dialog.text, QTextBrowser) and dialog.text.accessibleName() == "Was ist neu?"
    assert dialog.text.focusPolicy() & Qt.FocusPolicy.TabFocus and dialog.close_btn.text() == "Schließen"
    assert dialog.text.horizontalScrollBar().maximum() == 0
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert not dialog.isVisible()


def test_about_window_opens_it(qapp, gezeigt):
    dialog = AboutDialog()
    knopf = dialog.findChild(QPushButton, "about_neuerungen_button")
    assert knopf.text() == knopf.accessibleName() == "Was ist neu?" and not knopf.autoDefault()
    QTest.mouseClick(knopf, Qt.MouseButton.LeftButton)
    QTest.keyClick(knopf, Qt.Key.Key_Space)
    assert len(gezeigt) == 2 and _unnamed(dialog) == []


# ---------- Hinweis nach einem Update ----------
@pytest.fixture
def gut(tmp_path):
    """Fertig eingerichtet, letzter Abruf ohne Fehler; die gemerkte Version setzt ``_gesehen``."""
    paths = eingerichtet(tmp_path)
    zustand = zs.Zustand()
    zs.update_from_run(zustand, load_config(paths["config_path"]), [], [])
    zs.save(zustand, paths["zustand_path"])
    return paths


def _gesehen(paths, version):
    conf = load_config(paths["config_path"])
    conf.settings.gesehene_version = version
    save_config(conf, paths["config_path"])


def _gemerkt(paths):
    return load_config(paths["config_path"]).settings.gesehene_version


@pytest.mark.parametrize("vorher", ["0.18.0", "0.9.0", "", "kaputt"], ids=["aelter", "zahlen", "ohne", "ungueltig"])
@pytest.mark.parametrize("knopf", ["btn_neu_zeigen", "btn_neu_schliessen"])
def test_hint_after_an_update_until_one_click(qapp, gut, gezeigt, vorher, knopf):
    _gesehen(gut, vorher)
    win = _window(gut)
    satz = f"BelegBot wurde auf Version {cfg.VERSION} aktualisiert."
    assert win.findChild(QLabel, "mandant_neu_text").text() == satz
    assert win.neu_hinweis.accessibleName() == satz and _unnamed(win) == []
    assert [b.text() for b in win.neu_hinweis.findChildren(QPushButton)] == ["Was ist neu?", "Schließen"]
    assert _gemerkt(gut) == vorher and _window(gut).neu_hinweis is not None        # ohne Klick bleibt er
    getattr(win, knopf).click()
    assert win.neu_hinweis is None and len(gezeigt) == (knopf == "btn_neu_zeigen")
    assert _gemerkt(gut) == cfg.VERSION
    win.reload()
    assert win.neu_hinweis is None and _window(gut).neu_hinweis is None            # auch nach einem Neustart


@pytest.mark.parametrize("vorher", [cfg.VERSION, "99.0.0"], ids=["reparatur", "aeltere-version"])
def test_no_hint_after_repair_or_downgrade(qapp, gut, vorher):
    _gesehen(gut, vorher)
    assert _window(gut).neu_hinweis is None and _gemerkt(gut) == vorher


def test_settings_from_before_have_no_remembered_version(qapp, gut):
    daten = json.loads(gut["config_path"].read_text(encoding="utf-8"))
    del daten["settings"]["gesehene_version"]
    gut["config_path"].write_text(json.dumps(daten), encoding="utf-8")
    assert _window(gut).neu_hinweis is not None


def test_no_hint_in_a_new_setup(qapp, tmp_path):
    """Beim Abschluss des Probelaufs merkt sich BelegBot die laufende Version; vorher ist nichts fertig."""
    wiz = _wizard(tmp_path)
    paths = {"config_path": tmp_path / "c.json"}
    assert _gemerkt(paths) == ""
    assert wiz._abschliessen()
    conf = load_config(paths["config_path"])
    assert conf.settings.first_run_done and conf.settings.gesehene_version == cfg.VERSION
    wiz.close()


def test_no_hint_while_the_setup_is_unfinished(qapp, gut):
    conf = load_config(gut["config_path"])
    conf.settings.first_run_done = False
    save_config(conf, gut["config_path"])
    win = _window(gut)
    assert not win.fertig and win.neu_hinweis is None and _gemerkt(gut) == ""


def test_first_send_in_the_settings_also_counts_as_new_setup(qapp, gut):
    conf = load_config(gut["config_path"])
    conf.settings.first_run_done = False
    save_config(conf, gut["config_path"])
    setup = SetupWindow(gut["config_path"], ledger_path=gut["ledger_path"], zustand_path=gut["zustand_path"])
    setup.on_sent([_beleg(1, status="gesendet", firma_id="fa")])
    assert _gemerkt(gut) == cfg.VERSION
    setup.close()


def test_confirming_again_does_not_swallow_the_hint(gut):
    settings = load_config(gut["config_path"]).settings                            # Probelauf war schon bestätigt
    settings.probelauf_bestaetigen()
    assert settings.first_run_done and settings.gesehene_version == ""


def test_error_comes_first_and_the_hint_returns(qapp, gut):
    zustand = zs.load(gut["zustand_path"])
    zs.update_abbruch(zustand)
    zs.save(zustand, gut["zustand_path"])
    win = _window(gut)
    assert win.gesamtzustand()[0] == "rot" and win.neu_hinweis is None and _gemerkt(gut) == ""
    zustand.allgemein = []
    zs.save(zustand, gut["zustand_path"])
    win.reload()
    assert win.neu_hinweis is not None


def test_update_offer_comes_first_and_the_hint_returns(qapp, gut, release):  # noqa: F811
    win = _window(gut)
    assert win.neu_hinweis is not None
    _anbieten(release)
    win.update_banner_erneuern()                                                   # Angebot kommt im laufenden Betrieb
    assert win.update_banner is not None and win.neu_hinweis is None
    win.btn_update_spaeter.click()
    assert win.update_banner is None and win.neu_hinweis is not None


def test_open_settings_do_not_bring_the_hint_back(qapp, gut):
    """Die Einstellungen speichern ihren eigenen Stand; der Klick in der Übersicht darf darin nicht verloren gehen."""
    win = _window(gut)
    win.setup_window = SetupWindow(gut["config_path"], ledger_path=gut["ledger_path"], zustand_path=gut["zustand_path"])
    win.btn_neu_schliessen.click()
    win.setup_window.save()
    assert _gemerkt(gut) == cfg.VERSION
    win.setup_window.close()
    win.setup_window = None


def test_click_never_overwrites_settings_it_cannot_read(qapp, gut):
    win = _window(gut)
    gut["config_path"].write_bytes(b"\xff gerade nicht lesbar")
    win.btn_neu_schliessen.click()
    assert win.neu_hinweis is None and gut["config_path"].read_bytes() == b"\xff gerade nicht lesbar"


def test_hint_uses_the_theme_only():
    assert "QFrame#mandant_neu " in STIL_MANDANT and "QLabel#mandant_neu_text" in STIL_MANDANT


# ---------- Release-Skript ----------
ALT = _text(_eintrag("0.0.1"))


def test_release_stops_without_an_entry_for_the_version(tmp_path):
    lauf, aus = _release(tmp_path, schluessel=oeffentlich(HAUPT), neuerungen=ALT)
    assert lauf.returncode != 0 and "neuerungen.json" in lauf.stdout + lauf.stderr and not aus.exists()


def test_release_stops_with_a_damaged_file_even_as_test_package(tmp_path):
    lauf, aus = _release(tmp_path, "-Testpaket", neuerungen="{")
    assert lauf.returncode != 0 and "neuerungen.json" in lauf.stdout + lauf.stderr and not aus.exists()


@pytest.mark.parametrize("im_bau", [None, ALT], ids=["fehlt", "anders"])
def test_release_stops_when_the_build_has_other_texts(tmp_path, im_bau):
    lauf, aus = _release(tmp_path, schluessel=oeffentlich(HAUPT), im_bau=im_bau)
    assert lauf.returncode != 0 and "Bitte neu bauen" in lauf.stdout + lauf.stderr and not aus.exists()


@pytest.mark.parametrize("shell", ["pwsh", "powershell"])
def test_first_sentence_becomes_the_short_hint(tmp_path, shell):
    satz = "Schöner, größer und „schneller“ – 100 % neu."
    text = _text(_eintrag(cfg.VERSION, saetze=[satz, "Zweiter Satz."]))
    lauf, aus = _release(tmp_path, schluessel=oeffentlich(HAUPT), neuerungen=text,
                         shell=shutil.which(shell) or "powershell")
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr
    assert update.angaben_lesen((aus / "angaben.json").read_bytes()).hinweis == satz


def test_own_hint_wins(tmp_path):
    lauf, aus = _release(tmp_path, "-Hinweis", "Eigener Text.", schluessel=oeffentlich(HAUPT))
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr
    assert update.angaben_lesen((aus / "angaben.json").read_bytes()).hinweis == "Eigener Text."


def test_test_package_needs_no_entry(tmp_path):
    lauf, aus = _release(tmp_path, "-Testpaket", neuerungen=ALT)
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr
    assert update.angaben_lesen((aus / "angaben.json").read_bytes()).hinweis == ""


# ---------- Version und Texte ----------
def test_version():
    assert cfg.VERSION == "0.20.2"
    assert 'version = "0.20.2"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "## 0.19.0" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "Stand 0.20.2" in (ROOT / "docs" / "TECHNIK.md").read_text(encoding="utf-8")


def test_release_guide_names_the_file():
    schritte = (ROOT / "docs" / "RELEASE.md").read_text(encoding="utf-8").split("## Je Version", 1)[1]
    assert "neuerungen.json" in schritte.split("\n2. ", 1)[0]
