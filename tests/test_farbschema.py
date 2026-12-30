"""Farbschema hell/dunkel/Wie Windows und neues Aussehen der Übersicht (Stufe 2f). Nur erfundene Daten.

Die Ausgangspalette stellt Windows im hellen bzw. dunklen Modus nach (offscreen, ohne Windows-Einstellungen zu
ändern); den Windows-Farbmodus liefert hier ein Ersatz für theme.system_dunkel.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import (
    QAbstractButton, QCheckBox, QComboBox, QGroupBox, QLabel, QLineEdit, QMenu, QScrollArea, QTableWidget,
    QTableWidgetItem, QTabWidget, QWidget,
)

from belegbot import models as m
from belegbot import zustand as zs
from belegbot.secret_store import SecretStore
from belegbot.store import load_config, save_config
from belegbot.ui import mandant, theme
from belegbot.ui.assistent import APP_PASSWORT_HINWEIS
from belegbot.ui.firma_assistent import FirmaAssistent
from belegbot.ui.mandant import KennwortDialog
from belegbot.ui.setup_window import SetupWindow
from belegbot.ui.widgets import AboutDialog, ShortcutsDialog, apply_style, kontrast, stylesheet
from tests.test_assistent import _wizard
from tests.test_einstellungen_firma import RICHTIG, _config, _green_state, _mandant, _run_failing
from tests.test_helle_farben import _dialog, _indikator, dunkle_palette

ROOT = Path(__file__).resolve().parents[1]
ALT = "Mandanten" + "ansicht"          # früherer Name der Übersicht


def _hex(c: QColor) -> str:
    return c.name().upper()


def _nah(a: QColor, b: str, tol: int = 6) -> bool:
    b = QColor(b)
    return abs(a.red() - b.red()) <= tol and abs(a.green() - b.green()) <= tol and abs(a.blue() - b.blue()) <= tol


def _max_kontrast(image, hintergrund: str, rect=None) -> float:
    """Höchster Kontrast eines Pixels gegen den Hintergrund: Schrift muss sich klar abheben."""
    rect = rect or image.rect()
    besten = 1.0
    for x in range(rect.left(), rect.right() + 1):
        for y in range(rect.top(), rect.bottom() + 1):
            besten = max(besten, kontrast(_hex(QColor(image.pixel(x, y))), hintergrund))
    return besten


@pytest.fixture
def ausgang(qapp):
    """Merkt Stylesheet und Palette und stellt sie nach dem Test wieder her (feste helle Gestaltung)."""
    sheet, palette = qapp.styleSheet(), qapp.palette()
    yield qapp
    theme.anwenden(qapp, theme.HELL, stylesheet)
    qapp.setStyleSheet(sheet)
    qapp.setPalette(palette)


def _start(qapp, monkeypatch, windows: str) -> None:
    """Windows im hellen oder dunklen Modus nachstellen."""
    qapp.setStyleSheet("")
    if windows == "dunkel":
        qapp.styleHints().setColorScheme(Qt.ColorScheme.Dark)
        qapp.setPalette(dunkle_palette())
    else:
        qapp.styleHints().setColorScheme(Qt.ColorScheme.Light)
        qapp.setPalette(QPalette())
    monkeypatch.setattr(theme, "system_dunkel", lambda app=None: windows == "dunkel")


FAELLE = [("dunkel", "hell", "dunkel"), ("dunkel", "dunkel", "dunkel"),
          ("system", "hell", "hell"), ("system", "dunkel", "dunkel"), ("hell", "hell", "hell")]


@pytest.fixture(params=FAELLE, ids=[f"{w}-auf-{s}" for w, s, _e in FAELLE])
def schema(request, ausgang, monkeypatch):
    wahl, windows, erwartet = request.param
    _start(ausgang, monkeypatch, windows)
    assert apply_style(ausgang, wahl) == erwartet
    return erwartet


# ---------- Paletten ----------

def test_palette_complete_for_scheme(schema, qapp):
    f = theme.THEMES[schema]
    palette = qapp.palette()
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive, QPalette.ColorGroup.Disabled):
        hinten = _hex(palette.color(group, QPalette.ColorRole.Base))
        for role in ("WindowText", "Text", "ButtonText", "ToolTipText", "PlaceholderText"):
            vorne = _hex(palette.color(group, getattr(QPalette.ColorRole, role)))
            assert kontrast(vorne, hinten) >= 4.5, (group, role)
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        for role, key in (("Window", "grund"), ("Base", "flaeche"), ("Text", "text"), ("Button", "flaeche"),
                          ("ToolTipBase", "flaeche"), ("Highlight", "akzent"), ("Link", "link")):
            assert _hex(palette.color(group, getattr(QPalette.ColorRole, role))) == f[key], (group, role)
    assert theme.aktiv() == schema


def test_rendered_fields_menu_and_table_match_scheme(schema, qapp):
    """Kästchen, Eingabefeld, Auswahlliste, Kontextmenü, Tabellenzeile: Pixel gegen die Palette des Schemas."""
    f = theme.THEMES[schema]
    leer, an = QCheckBox("Erfundene Option"), QCheckBox("Erfundene Option")
    an.setChecked(True)
    feld = QLineEdit("Erfundener Text 123")
    liste = QComboBox()
    liste.addItems(["Erfundener Eintrag", "Zweiter Eintrag"])
    tabelle = QTableWidget(2, 2)
    for row in range(2):
        for col in range(2):
            tabelle.setItem(row, col, QTableWidgetItem(f"Zelle {row}{col}"))
    dialog = _dialog(qapp, leer, an, feld, liste, tabelle, name="")
    tabelle.selectRow(1)
    qapp.processEvents()

    bild, rect = _indikator(leer)
    mitte = QColor(bild.pixel(rect.center()))
    assert _nah(mitte, f["flaeche"]), _hex(mitte)                         # leeres Kästchen: Fläche
    rand = [QColor(bild.pixel(x, rect.center().y())) for x in range(rect.left(), rect.left() + 3)]
    assert any(kontrast(_hex(c), f["flaeche"]) >= 3.0 for c in rand)       # Rand sichtbar
    bild, rect = _indikator(an)
    akzent = QColor(bild.pixel(rect.left() + 3, rect.top() + 3))
    assert _nah(akzent, f["akzent"]), _hex(akzent)                         # angehakt: Akzent mit hellem Zeichen
    assert _max_kontrast(bild, f["akzent"], rect.adjusted(3, 3, -3, -3)) >= 4.5

    for widget in (feld, liste):
        bild = widget.grab().toImage()
        hinten = QColor(bild.pixel(bild.width() // 2, 4))
        assert _nah(hinten, f["flaeche"]), (type(widget).__name__, _hex(hinten))
        assert _max_kontrast(bild, f["flaeche"], bild.rect().adjusted(4, 4, -30, -4)) >= 4.5

    bild = tabelle.viewport().grab().toImage()
    zeile0 = tabelle.visualItemRect(tabelle.item(0, 0))
    zeile1 = tabelle.visualItemRect(tabelle.item(1, 0))
    assert _nah(QColor(bild.pixel(zeile0.right() - 2, zeile0.center().y())), f["flaeche"])
    assert _nah(QColor(bild.pixel(zeile1.right() - 2, zeile1.center().y())), f["akzent"])
    assert _max_kontrast(bild, f["flaeche"], zeile0) >= 4.5
    assert _max_kontrast(bild, f["akzent"], zeile1) >= 4.5

    menu = QMenu()
    menu.addAction("Vorschau")
    menu.addAction("Nie senden")
    gesperrt = menu.addAction("Firma zuordnen …")
    gesperrt.setEnabled(False)
    menu.popup(QPoint(0, 0))
    qapp.processEvents()
    bild = menu.grab().toImage()
    hinten = QColor(bild.pixel(bild.width() - 6, bild.height() // 2))
    assert _nah(hinten, f["flaeche"]), _hex(hinten)
    assert _max_kontrast(bild, f["flaeche"], bild.rect().adjusted(2, 2, -2, -2)) >= 4.5
    menu.close()
    dialog.close()


def test_scheme_colours_meet_contrast_minimums():
    """Kontraste: Text 4,5:1, große Zahlen/Titel 3:1, Ränder 3:1, Knopftext 4,5:1."""
    for name, f in theme.THEMES.items():
        for vorne, hinten in (("text", "grund"), ("text", "flaeche"), ("text2", "flaeche"), ("leise", "grund"),
                              ("leise", "flaeche"), ("link", "flaeche"), ("link", "grund"),
                              ("gruen", "gruen_flaeche"), ("gruen_text2", "gruen_flaeche"),
                              ("orange", "orange_flaeche"), ("orange_text2", "orange_flaeche"),
                              ("rot_text", "rot_flaeche"), ("rot_text2", "rot_flaeche"),
                              ("akzent_text", "akzent_flaeche"), ("auf_akzent", "akzent"),
                              ("gesperrt_text", "gesperrt_grund"), ("text2", "grau_flaeche"),
                              ("leise", "kommend_punkt"), ("gesperrt_text", "flaeche")):
            assert kontrast(f[vorne], f[hinten]) >= 4.5, (name, vorne, hinten)
        for vorne, hinten in (("zahl", "flaeche"), ("zahl_leer", "flaeche"), ("linie", "flaeche"),
                              ("linie", "grund"), ("strich", "grund"), ("gruen_punkt", "gruen_flaeche"),
                              ("orange_punkt", "orange_flaeche"), ("rot_punkt", "rot_flaeche")):
            assert kontrast(f[vorne], f[hinten]) >= 3.0, (name, vorne, hinten)
        assert set(f) == set(theme.THEMES[theme.HELL])                      # keine halben Paletten


# ---------- Einstellung ----------

def test_old_settings_without_field_mean_like_windows(tmp_path):
    assert m.AppSettings.from_dict({}).farbschema == "system"
    path = tmp_path / "c.json"
    save_config(m.Config(), path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["settings"].pop("farbschema")                                       # Datei aus 0.4.4
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_config(path).settings.farbschema == "system"


def test_setting_is_saved_and_applied_without_restart(ausgang, monkeypatch, tmp_path):
    _start(ausgang, monkeypatch, "hell")
    path = _config(tmp_path)
    setup = SetupWindow(config_path=path, secrets=SecretStore(), ledger_path=tmp_path / "l.json",
                        zustand_path=tmp_path / "z.json")
    combo = setup.findChild(QComboBox, "farbschema_combo")
    assert [combo.itemText(i) for i in range(combo.count())] == ["Wie Windows", "Hell", "Dunkel"]
    assert combo.currentData() == "system"
    win = _mandant(path)
    win.show()
    alt = win.centralWidget()
    combo.setCurrentIndex(combo.findData("dunkel"))
    assert load_config(path).settings.farbschema == "dunkel"
    assert theme.aktiv() == "dunkel" and _hex(ausgang.palette().color(QPalette.ColorRole.Window)) == "#15181D"
    assert theme.THEMES["dunkel"]["flaeche"] in ausgang.styleSheet()
    assert win.centralWidget() is not alt                                    # Übersicht neu gezeichnet
    combo.setCurrentIndex(combo.findData("hell"))
    assert load_config(path).settings.farbschema == "hell" and theme.aktiv() == "hell"
    win.close()
    setup.close()


def test_run_gui_uses_stored_scheme(monkeypatch, tmp_path):
    from belegbot import config as cfg
    from belegbot import programmdateien
    from belegbot.ui import widgets
    path = tmp_path / "c.json"
    conf = m.Config()
    conf.settings.farbschema = "dunkel"
    save_config(conf, path)
    seen = []
    monkeypatch.setattr(cfg, "config_file", lambda: path)
    monkeypatch.setattr(widgets, "apply_style", lambda app, wahl="hell": seen.append(wahl))
    monkeypatch.setattr(programmdateien, "fehlende", lambda: ["assets/erfunden.svg"])
    monkeypatch.setattr(mandant, "zeige_meldung", lambda text, parent=None: None)
    assert mandant.run_gui() == 1 and seen == ["dunkel"]


def test_like_windows_follows_runtime_change(ausgang, monkeypatch):
    _start(ausgang, monkeypatch, "hell")
    assert apply_style(ausgang, "system") == "hell"
    assert getattr(ausgang, "_belegbot_schema_verbunden", False)            # colorSchemeChanged verbunden
    monkeypatch.setattr(theme, "system_dunkel", lambda app=None: True)       # Windows wechselt auf dunkel
    theme._system_gewechselt(ausgang, stylesheet)
    assert theme.aktiv() == "dunkel" and _hex(ausgang.palette().color(QPalette.ColorRole.Base)) == "#1F232A"
    apply_style(ausgang, "hell")                                             # Gegenprobe: feste Wahl bleibt
    theme._system_gewechselt(ausgang, stylesheet)
    assert theme.aktiv() == "hell"


# ---------- Texte ----------

def _sichtbare_texte(widget) -> list:
    texte = [widget.windowTitle(), widget.accessibleName(), widget.accessibleDescription(), widget.toolTip()]
    for child in widget.findChildren(QWidget):
        texte += [child.accessibleName(), child.accessibleDescription(), child.toolTip(), child.windowTitle()]
        if isinstance(child, (QLabel, QAbstractButton)):
            texte.append(child.text())
        if isinstance(child, QLineEdit):
            texte.append(child.placeholderText())
        if isinstance(child, QGroupBox):
            texte.append(child.title())
        if isinstance(child, QTabWidget):
            texte += [child.tabText(i) for i in range(child.count())]
    return texte


def test_word_mandantenansicht_never_visible(qapp, tmp_path):
    path = _config(tmp_path)
    (tmp_path / "w").mkdir()
    fenster = [_mandant(path), SetupWindow(config_path=path, secrets=SecretStore(), ledger_path=tmp_path / "l.json",
                                           zustand_path=tmp_path / "z.json"),
               _wizard(tmp_path / "w"), AboutDialog(), ShortcutsDialog([]),
               FirmaAssistent(path, SecretStore(), ledger_path=tmp_path / "l.json", zustand_path=tmp_path / "z.json")]
    for widget in fenster:
        texte = _sichtbare_texte(widget)
        assert len(texte) > 20 and [t for t in texte if ALT.lower() in t.lower()] == [], type(widget).__name__
        widget.close()
    # alle Zeichenketten im Programm außer Docstrings (Kommentare sind keine Zeichenketten)
    funde = []
    for datei in ROOT.joinpath("belegbot").rglob("*.py"):
        baum = ast.parse(datei.read_text(encoding="utf-8"))
        docs = {id(n.body[0].value) for n in ast.walk(baum)
                if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body
                and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        funde += [datei.name for n in ast.walk(baum) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                  and id(n) not in docs and ALT.lower() in n.value.lower()]
    assert funde == []


def test_app_password_hint_below_password_field_in_both_wizards(qapp, tmp_path):
    path = _config(tmp_path)
    for wiz in (_wizard(tmp_path), FirmaAssistent(path, SecretStore(), ledger_path=tmp_path / "l.json",
                                                    zustand_path=tmp_path / "z.json")):
        hint = wiz.findChild(QLabel, "assistent_app_passwort_hinweis")
        assert hint is not None and hint.text() == APP_PASSWORT_HINWEIS == (
            "Verwenden Sie wenn möglich ein App-Passwort Ihres Mailanbieters statt Ihres normalen Kennworts. "
            "Es lässt sich jederzeit einzeln widerrufen.")
        seite = wiz.findChild(QWidget, "assistent_seite_postfach")
        wiz.resize(980, 700)
        wiz.show()
        wiz.stack.setCurrentWidget(seite)
        qapp.processEvents()
        assert hint.mapTo(seite, QPoint(0, 0)).y() > wiz.inp_pass.mapTo(seite, QPoint(0, 0)).y()
        wiz.close()


def test_step_list_marks_done_current_and_jumps_back_only_to_visited(qapp, tmp_path):
    path = _config(tmp_path)
    wiz = FirmaAssistent(path, SecretStore(), ledger_path=tmp_path / "l.json", zustand_path=tmp_path / "z.json")
    wiz.inp_firma.setText("Erfundene Handel GmbH")
    wiz.next()
    knoepfe = wiz.schritt_knoepfe
    assert [k.property("zustand") for k in knoepfe[:3]] == ["erledigt", "jetzt", "kommend"]
    assert knoepfe[0].isEnabled() and not knoepfe[2].isEnabled()           # kommend: nur Anzeige
    assert knoepfe[0].findChildren(QLabel)[0].text() == "✓"
    knoepfe[2].click()
    assert wiz.index == 1                                                    # Gegenprobe: kein Sprung nach vorn
    knoepfe[0].click()
    assert wiz.index == 0                                                    # wie „Zurück“
    wiz.close()


# ---------- Übersicht ----------

def _sichtbare_labels(win) -> list:
    return [lbl.text() for lbl in win.findChildren(QLabel) if lbl.isVisibleTo(win) and lbl.text()]


def test_error_state_shows_reason_exactly_once_and_retry(qapp, tmp_path):
    path = _config(tmp_path)
    _green_state(path)
    grund = "Das Postfach hat die Anmeldung abgelehnt (Kennwort falsch)."
    state = zs.load(path.with_name("z.json"))
    state.firmen[m.DEFAULT_FIRMA_ID] = {"fehler": [grund]}
    zs.save(state, path.with_name("z.json"))
    win = _mandant(path)
    win.show()
    qapp.processEvents()
    assert sum(text.count(grund) for text in _sichtbare_labels(win)) == 1
    assert win.btn_run.text() == "Erneut versuchen"
    titel = win.findChild(QLabel, "mandant_status_titel")
    assert titel.mapTo(win, QPoint(0, 0)).y() < win.error_box.mapTo(win, QPoint(0, 0)).y() \
        < win.lbl_was_tun.mapTo(win, QPoint(0, 0)).y()                       # Grund zuerst, dann „Was tun?“
    assert win.lbl_was_tun.text().startswith("<b>Was tun?</b>") and "App-Passwort" in win.lbl_was_tun.text()
    assert not any("wenden Sie sich" in t for t in _sichtbare_labels(win))
    win.close()
    win = _run_failing(qapp, path, OSError("Erfundener Abbruch"))           # Abbruch: Titel und Grund einmal
    win.show()
    qapp.processEvents()
    texte = _sichtbare_labels(win)
    assert sum(t.count("Der letzte Abruf ist abgebrochen") for t in texte) == 1
    assert sum(t.count(mandant.ABBRUCH_GRUND) for t in texte) == 1 and win.lbl_status.text() == ""
    assert win.btn_details.isVisibleTo(win) and not win.lbl_details.isVisibleTo(win)
    win.close()
    zs.save(zs.Zustand(letzter_abruf="2026-12-11T14:05:00"), path.with_name("z.json"))
    win = _mandant(path)                                                     # Gegenprobe: ohne Fehler
    assert win.btn_run.text() == "Jetzt senden" and not win.lbl_was_tun.isVisibleTo(win)
    win.close()


class _FakeSetup(QWidget):
    def __init__(self, calls):
        super().__init__()
        self.calls = calls

    def start_run(self, force_dry_run, only_firma=""):
        self.calls.append((force_dry_run, only_firma))


def test_probelauf_link_opens_probelauf_of_right_firm(qapp, tmp_path, monkeypatch):
    path = _config(tmp_path, schutz=RICHTIG)
    conf = load_config(path)
    conf.firmen.append(m.Firma("neu", "Beta GmbH", probelauf_offen=True))
    conf.firmen.append(m.Firma("dritte", "Gamma GmbH", probelauf_offen=True))
    save_config(conf, path)
    _green_state(path)
    calls = []
    win = _mandant(path, setup_factory=lambda: _FakeSetup(calls))
    assert win.findChild(QLabel, f"mandant_probelauf_{m.DEFAULT_FIRMA_ID}") is None   # aktive Firma: kein Link
    link = win.findChild(QLabel, "mandant_probelauf_neu")
    assert link is not None and "Probelauf jetzt starten" in link.text()
    monkeypatch.setattr(KennwortDialog, "exec", lambda self: 0)                       # Kennwort abgelehnt
    link.linkActivated.emit("probelauf:neu")
    assert calls == []
    monkeypatch.setattr(KennwortDialog, "exec", lambda self: 1)
    link.linkActivated.emit("probelauf:neu")
    assert calls == [(True, "neu")]
    win.setup_window.close()
    win.close()


def test_one_firm_spans_full_width_and_many_firms_scroll(qapp, tmp_path):
    path = _config(tmp_path)
    _green_state(path)
    win = _mandant(path)
    win.resize(900, 760)
    win.show()
    qapp.processEvents()
    assert win.firma_frames[0].width() > win.btn_add_firma.width() * 0.9    # eine Firma: volle Breite
    win.close()
    conf = load_config(path)
    conf.firmen += [m.Firma(f"f{i}", f"Firma {i} GmbH") for i in range(9)]
    save_config(conf, path)
    win = _mandant(path)
    win.resize(900, 760)
    win.show()
    qapp.processEvents()
    assert max(f.width() for f in win.firma_frames) < win.btn_add_firma.width() * 0.6   # Zweierraster
    assert win.findChild(QScrollArea).verticalScrollBar().maximum() > 0      # mehr als vier Firmen: scrollt
    win.close()


def test_windows_fit_small_screen_at_125_percent(ausgang, tmp_path):
    """1366×768 bei 125 % = 1093×614 logische Pixel (abzüglich Taskleiste): Mindestgrößen passen, Inhalt scrollt."""
    from belegbot.secret_store import MemorySecretStore
    from belegbot.ui.dry_run import DryRunDialog
    qapp = ausgang
    apply_style(qapp, "hell")                                              # mit dem echten Stylesheet
    path = _config(tmp_path)
    _green_state(path)
    fenster = [_mandant(path), _wizard(tmp_path),
               FirmaAssistent(path, SecretStore(), ledger_path=tmp_path / "l.json", zustand_path=tmp_path / "z.json"),
               SetupWindow(config_path=path, secrets=MemorySecretStore({}, {}), ledger_path=tmp_path / "l.json",
                           zustand_path=tmp_path / "z.json"),
               DryRunDialog([], m.Config(), opener=lambda p: True)]
    for widget in fenster:
        widget.show()
        qapp.processEvents()
        mindest = widget.minimumSize().expandedTo(widget.minimumSizeHint())
        breit = [(c.objectName(), c.minimumSizeHint().width()) for c in widget.findChildren(QWidget)
                 if c.minimumSizeHint().width() > 1000]
        assert mindest.width() <= 1093 and mindest.height() <= 570, (type(widget).__name__, mindest, breit[-5:])
        frei = widget.screen().availableGeometry()
        assert widget.width() <= max(frei.width(), mindest.width()), type(widget).__name__   # Startgröße passt
        assert widget.height() <= max(frei.height(), mindest.height()), type(widget).__name__
        widget.close()
