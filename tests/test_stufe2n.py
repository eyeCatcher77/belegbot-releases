"""Ein Design für alle Fenster (Stufe 2n): Gestaltung nur in theme.py, Kontraste, frühere Menüeinträge, Bausteine.

Nur erfundene Daten; kein Netz, kein Anmeldeinformationsspeicher.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QLineEdit, QMessageBox, QPushButton

from belegbot import config as cfg
from belegbot import models as m
from belegbot.secret_store import MemorySecretStore
from belegbot.store import load_config, save_config
from belegbot.ui import theme
from belegbot.ui.dialogs import AccountDialog, BelegtypDialog, FirmaDialog, ProfileDialog
from belegbot.ui.dry_run import DryRunDialog
from belegbot.ui.mandant import KennwortDialog
from belegbot.ui.setup_window import SHORTCUTS, SetupWindow
from belegbot.ui.widgets import (
    AboutDialog, KachelListe, ShortcutsDialog, apply_style, kontrast, rueckfrage_box, stylesheet,
)

ROOT = Path(__file__).resolve().parents[1]
FEST = re.compile(r"""#[0-9A-Fa-f]{6}\b|#[0-9A-Fa-f]{3}\b|\brgba?\(|QColor\(\s*["'\d]|GlobalColor\.(?!transparent)\w+"""
                  r"""|setStyleSheet|font-size|font-weight|font-family|border-radius|setPixelSize|setPointSize""")
# Einträge der Menüleiste bis 0.12.1: Text, Kürzel, ausgelöste Methode
FRUEHERES_MENUE = [("&Probelauf", "Ctrl+P", "start_run"), ("&Jetzt senden", "F5", "start_run"),
                   ("&Neues Postfach …", "Ctrl+N", "add_account"), ("&Beenden", "Ctrl+Q", "close"),
                   ("&Tastaturkürzel …", "F1", "show_shortcuts"), ("Ü&ber BelegBot …", "", "show_about")]
TASTEN = {"Ctrl+P": (Qt.Key.Key_P, Qt.KeyboardModifier.ControlModifier),
          "F5": (Qt.Key.Key_F5, Qt.KeyboardModifier.NoModifier),
          "Ctrl+N": (Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier),
          "Ctrl+Q": (Qt.Key.Key_Q, Qt.KeyboardModifier.ControlModifier),
          "F1": (Qt.Key.Key_F1, Qt.KeyboardModifier.NoModifier)}


def _window(tmp_path, conf=None) -> SetupWindow:
    path = tmp_path / "config.json"
    if conf is not None:
        save_config(conf, path)
    return SetupWindow(config_path=path, secrets=MemorySecretStore({}, {}), ledger_path=tmp_path / "ledger.json",
                       zustand_path=tmp_path / "zustand.json", task_runner=lambda *_a, **_k: (1, ""))


@pytest.fixture
def aufrufe(monkeypatch):
    """Alle Ziele der früheren Menüeinträge aufzeichnen statt ausführen."""
    liste = []
    for name in ("start_run", "add_account", "show_shortcuts", "show_about", "close"):
        monkeypatch.setattr(SetupWindow, name, lambda _self, *_a, _n=name, **kw: liste.append((_n, kw)))
    return liste


@pytest.fixture
def stil(qapp):
    """Echtes Stylesheet setzen und danach den alten Stand wiederherstellen."""
    sheet, palette = qapp.styleSheet(), qapp.palette()
    yield qapp
    theme.anwenden(qapp, theme.HELL, stylesheet)
    qapp.setStyleSheet(sheet)
    qapp.setPalette(palette)


# ---------- Eine Stelle für die Gestaltung ----------

def test_no_fixed_colours_or_styles_outside_theme():
    for probe in ('"#1D4E89"', "QColor('red')", "QColor(0, 0, 0)", "Qt.GlobalColor.white", "w.setStyleSheet(x)"):
        assert FEST.search(probe), probe                                   # Gegenprobe: das Muster greift
    dateien = [p for p in sorted(ROOT.joinpath("belegbot", "ui").glob("*.py")) if p.name != "theme.py"]
    assert len(dateien) >= 12
    treffer = [f"{p.name}:{nr}: {zeile.strip()}" for p in dateien
               for nr, zeile in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if FEST.search(zeile)]
    assert treffer == []


def test_style_rules_take_colours_from_the_tables():
    regeln = theme.STIL + theme.STIL_MANDANT + theme.STIL_KAESTCHEN
    assert not re.search(r"(?:color|background|border)[^;{}]*#[0-9A-Fa-f]{3,6}\b", regeln)
    for name in theme.THEMES:
        assert theme.THEMES[name]["akzent"] in stylesheet(name)


@pytest.mark.parametrize("name", list(theme.THEMES))
def test_contrast_of_building_blocks(name):
    f = theme.THEMES[name]
    for vorne, hinten in (("text", "flaeche"), ("text", "grund"), ("leise", "flaeche"), ("leise", "grund"),
                          ("text2", "grund"), ("text2", "flaeche"), ("link", "grund"), ("link", "flaeche"),
                          ("rot_text", "flaeche"), ("auf_akzent", "akzent"), ("akzent_text", "akzent_flaeche"),
                          ("gesperrt_text", "gesperrt_grund"), ("gesperrt_text", "flaeche")):
        assert kontrast(f[vorne], f[hinten]) >= 4.5, (name, vorne, hinten)
    # Ränder der Knöpfe und Felder, Markierung des Reiters, Fokusrahmen (um den blauen Knopf: gegen die Umgebung)
    for vorne, hinten in (("linie", "flaeche"), ("linie", "grund"), ("strich", "grund"), ("link", "grund"),
                          ("link", "flaeche"), ("akzent", "grund"), ("text", "flaeche"), ("rot_text", "flaeche")):
        assert kontrast(f[vorne], f[hinten]) >= 3.0, (name, vorne, hinten)
    assert not re.search(r":focus[^{}]*\{\{[^}]*\{akzent\}", theme.STIL + theme.STIL_MANDANT)   # dunkel nur 2,98:1


@pytest.mark.parametrize("name", list(theme.THEMES))
def test_placeholder_text_is_readable(stil, name):
    apply_style(stil, name)
    feld = QLineEdit()
    feld.setPlaceholderText("Erfundener Platzhalter")
    feld.ensurePolished()
    farbe = feld.palette().color(QPalette.ColorRole.PlaceholderText)
    assert farbe.alpha() == 255 and kontrast(farbe.name(), theme.THEMES[name]["flaeche"]) >= 4.5


# ---------- Frühere Menüleiste ----------

def test_every_former_menu_entry_is_reachable_behind_the_header_button(qapp, tmp_path, aufrufe):
    win = _window(tmp_path)
    assert win.menuBar().actions() == []
    win.show()
    qapp.processEvents()
    assert win.btn_mehr.isVisible() and win.btn_mehr.accessibleName() == "Weitere Aktionen"
    assert win.btn_mehr.menu() is win.menu_mehr and win.btn_mehr.focusPolicy() & Qt.FocusPolicy.TabFocus
    eintraege = {a.text(): a for a in win.menu_mehr.actions() if not a.isSeparator()}
    assert set(eintraege) == {text for text, _k, _z in FRUEHERES_MENUE}
    for text, kuerzel, ziel in FRUEHERES_MENUE:
        assert eintraege[text].shortcut().toString() == kuerzel, text
        aufrufe.clear()
        eintraege[text].trigger()
        assert [a[0] for a in aufrufe] == [ziel], text
    win.hide()


def test_shortcuts_of_the_former_menu_work_from_the_keyboard(qapp, tmp_path, aufrufe):
    win = _window(tmp_path)
    win.show()
    win.activateWindow()
    win.tabs.setFocus()
    qapp.processEvents()
    for text, kuerzel, ziel in FRUEHERES_MENUE:
        if not kuerzel:
            continue
        aufrufe.clear()
        QTest.keyClick(win.tabs, *TASTEN[kuerzel])
        assert [a[0] for a in aufrufe] == [ziel], text
        if ziel == "start_run":
            assert aufrufe[0][1] == {"force_dry_run": kuerzel == "Ctrl+P"}
    win.hide()


def test_visible_places_of_former_entries(qapp, tmp_path, aufrufe):
    """Probelauf und Jetzt senden als Knöpfe im Kopf, Neues Postfach im Reiter, Über BelegBot im Fuß."""
    win = _window(tmp_path)
    win.btn_dry_run.click()
    win.btn_run.click()
    win.findChild(QPushButton, "account_add_button").click()
    win.findChild(QLabel, "main_about_link").linkActivated.emit("about")
    assert [a[0] for a in aufrufe] == ["start_run", "start_run", "add_account", "show_about"]
    assert [a[1].get("force_dry_run") for a in aufrufe[:2]] == [True, False]
    hilfe = {taste for taste, _aktion, _wo in SHORTCUTS}
    assert {"Strg+P", "F5", "Strg+N", "F1", "Strg+Q"} <= hilfe


# ---------- Kopf, Fuß, Knöpfe ----------

def test_setup_header_and_footer_like_main_window(qapp, tmp_path):
    win = _window(tmp_path)
    assert win.findChild(QLabel, "setup_title").text() == "Einstellungen"
    assert win.findChild(QLabel, "setup_logo") is not None and win.lbl_intro.text().startswith("Sendet Ihre Rechnungs")
    assert win.statusBar() is win.fuss and win.statusBar().currentMessage() == "Bereit"
    assert cfg.VERSION in win.findChild(QLabel, "main_version").text()
    assert win.tabs.count() == 7                                           # die Reiter bleiben, keine Seitenleiste
    win.close()


def _blaue(fenster):
    """Knöpfe, die das Stylesheet blau zeichnet."""
    return [k.objectName() or k.text() for k in fenster.findChildren(QPushButton)
            if k.property("art") == "haupt" or (k.isDefault() and not k.property("art") and not k.property("rolle"))]


def test_exactly_one_blue_button_per_window(stil, tmp_path):
    apply_style(stil, "hell")
    conf = load_config(tmp_path / "leer.json")
    setup = _window(tmp_path)
    assert _blaue(setup) == ["setup_close_button"]                         # „Jetzt senden“ ist hier ruhig (2t)
    setup.close()
    for widget in (AboutDialog(), ShortcutsDialog(SHORTCUTS), DryRunDialog([], conf, opener=lambda p: True),
                   KennwortDialog(set_new=True), AccountDialog(None, firmen=conf.firmen),
                   ProfileDialog([], conf.belegtypen, None, firmen=conf.firmen), BelegtypDialog(conf.belegtypen[0]),
                   FirmaDialog(conf.firmen[0], conf.belegtypen, conf.accounts, {})):
        widget.show()
        stil.processEvents()
        assert len(_blaue(widget)) == 1, (type(widget).__name__, _blaue(widget))
        ohne = [k.text() for k in widget.findChildren(QPushButton) if not k.property("art") and not k.property("rolle")]
        assert ohne == [], type(widget).__name__
        widget.close()


def test_delete_buttons_are_restrained_and_still_ask(qapp, tmp_path, monkeypatch):
    conf = load_config(tmp_path / "leer.json")
    conf.accounts = [m.MailAccount(id="a1", name="Testpostfach", email="beleg@example.invalid",
                                   firma_id=conf.firmen[0].id)]
    win = _window(tmp_path, conf)
    for name in ("firma_delete_button", "account_delete_button", "profile_delete_button", "exclusion_delete_button",
                 "password_remove_button"):
        assert win.findChild(QPushButton, name).property("art") == "gefahr", name
    win.list_accounts.setCurrentRow(0)
    gefragt = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: gefragt.append(self.text()))      # Esc/Nein
    win.findChild(QPushButton, "account_delete_button").click()
    assert gefragt == ["Postfach und seine Profile löschen?"]
    assert [a.id for a in win.conf.accounts] == ["a1"]
    win.close()


def test_question_box_is_german_and_keeps_the_keys(qapp):
    box = rueckfrage_box(None, "BelegBot", "Suchprofil löschen?")
    assert [b.text() for b in box.buttons()] == ["&Ja", "&Nein"]
    assert box.defaultButton() is box.btn_ja and box.escapeButton().text() == "&Nein"
    assert box.btn_ja.property("art") == "gefahr" and box.text() == "Suchprofil löschen?"


# ---------- Kacheln ----------

def test_tiles_keep_list_behaviour(stil):
    apply_style(stil, "hell")
    geoeffnet = []
    liste = KachelListe(on_edit_callback=lambda item: geoeffnet.append(item.data(Qt.ItemDataRole.UserRole)))
    liste.anpassen()
    assert liste.isHidden() and not liste.leer.isHidden()                  # leer: Text statt leerer Fläche
    for i in range(3):
        liste.eintrag(f"Muster {i} GmbH  –  2 Zieladressen", f"f{i}", f"Muster {i} GmbH", "2 Zieladressen", f"Muster {i}")
    liste.resize(600, 400)
    liste.show()
    liste.anpassen()
    stil.processEvents()
    assert not liste.isHidden() and liste.leer.isHidden()
    assert liste.item(1).text() == "Muster 1 GmbH  –  2 Zieladressen"      # Text für Screenreader bleibt
    liste.setCurrentRow(1)
    QTest.keyClick(liste, Qt.Key.Key_Return)
    assert geoeffnet == ["f1"]
    links = liste.findChildren(QLabel, "kachel_bearbeiten")
    assert [k.accessibleName() for k in links] == [f"Muster {i} bearbeiten" for i in range(3)]
    links[2].linkActivated.emit("bearbeiten")
    stil.processEvents()
    assert geoeffnet == ["f1", "f2"] and liste.currentRow() == 2
    liste.close()


def test_liability_text_unchanged():
    assert cfg.HAFTUNG_FASSUNG == "2ec443847319f2d0"
