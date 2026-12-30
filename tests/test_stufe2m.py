"""Stufe 2m: „Warum es BelegBot gibt“ und Spendenknopf, nur in „Über BelegBot“ und in docs/TECHNIK.md.

Nie ein echter Browser-Aufruf: QDesktopServices.openUrl ist in jedem Test ersetzt.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QGroupBox, QLabel, QPushButton, QScrollArea

from belegbot import config as cfg
from belegbot.secret_store import SecretStore
from belegbot.ui import tray
from belegbot.ui.firma_assistent import FirmaAssistent
from belegbot.ui.setup_window import SetupWindow
from belegbot.ui.widgets import AboutDialog, apply_style
from tests.test_assistent import _wizard
from tests.test_farbschema import _sichtbare_texte, ausgang  # noqa: F401 – Fixture
from tests.test_mandant_ui import _window, eingerichtet

ROOT = Path(__file__).resolve().parents[1]
# Fester Wortlaut; bewusst hier noch einmal ausgeschrieben.
TITEL = "Warum es BelegBot gibt"
ABSAETZE = [
    "Ich erlebe immer wieder, dass Unternehmerinnen und Unternehmer mit ihren Belegen allein gelassen werden: "
    "Rechnungen kommen per Mail, manche ohne PDF, und am Monatsende fehlt die Hälfte. BelegBot soll diese Arbeit "
    "abnehmen – kostenlos und ohne Abo.",
    "Wenn BelegBot Ihnen hilft, freue ich mich über einen Kaffee. Die Spende ist freiwillig und schaltet nichts frei.",
    "– Stefan",
]
URL = "https://www.paypal.com/paypalme/StefanDiller"
KNOPF = "Kaffee spendieren (PayPal)"
WOERTER = ("kaffee", "paypal", "spende", TITEL.lower())


@pytest.fixture(autouse=True)
def geoeffnet(monkeypatch):
    """Fängt jeden Browser-Aufruf ab und merkt sich die Adresse."""
    adressen = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: adressen.append(url.toString()) or True)
    return adressen


def test_constants_are_the_approved_wording():
    assert (cfg.WARUM_TITEL, cfg.WARUM_TEXT.split("\n\n")) == (TITEL, ABSAETZE)
    assert (cfg.SPENDEN_URL, cfg.SPENDEN_KNOPF) == (URL, KNOPF)


def test_liability_notice_is_unchanged():
    assert cfg.HAFTUNG_FASSUNG == "2ec443847319f2d0"          # Fassung vor 2m: keine neue Bestätigung nötig
    assert not [wort for wort in WOERTER if wort in cfg.HAFTUNGSHINWEIS.lower()]


def test_readme_section_equals_constants():
    text = ROOT.joinpath("docs", "TECHNIK.md").read_text(encoding="utf-8")
    abschnitt = text.split(f"\n## {cfg.WARUM_TITEL}\n", 1)[1].split("\n## ", 1)[0]
    assert abschnitt.strip() == f"{cfg.WARUM_TEXT}\n\n[{cfg.SPENDEN_KNOPF}]({cfg.SPENDEN_URL})"
    assert text.count(cfg.SPENDEN_URL) == 1


def test_about_dialog_shows_text_and_button_opens_only_the_fixed_url(qapp, geoeffnet):
    dialog = AboutDialog()
    dialog.show()
    qapp.processEvents()
    label = dialog.findChild(QLabel, "about_warum_label")
    assert label.text() == cfg.WARUM_TEXT and label.textFormat() == Qt.TextFormat.PlainText
    assert dialog.findChild(QGroupBox, "about_dialog_warum_group").title() == cfg.WARUM_TITEL
    assert not [lbl.objectName() for lbl in dialog.findChildren(QLabel) if lbl.openExternalLinks()
                or "href" in lbl.text()]
    knopf = dialog.findChild(QPushButton, "about_spende_button")
    assert knopf.text() == knopf.accessibleName() == KNOPF
    assert geoeffnet == []                                     # Öffnen des Dialogs ruft nichts auf
    QTest.mouseClick(knopf, Qt.MouseButton.LeftButton)
    QTest.keyClick(knopf, Qt.Key.Key_Space)                    # auch mit der Tastatur
    assert geoeffnet == [URL, URL]


@pytest.mark.parametrize("schema", ["hell", "dunkel"])
def test_about_dialog_shows_every_text_in_full(ausgang, schema):  # noqa: F811 – Fixture
    """Vor 2m schnitt Qt die Texte ab (Fenster höchstens zwei Drittel des Bildschirms)."""
    apply_style(ausgang, schema)
    dialog = AboutDialog()
    dialog.show()
    ausgang.processEvents()
    for label in dialog.findChildren(QLabel):
        if label.wordWrap():
            assert label.height() >= label.heightForWidth(label.width()), label.objectName()
    scroll = dialog.findChild(QScrollArea, "about_dialog_scroll")
    assert scroll.horizontalScrollBar().maximum() == 0
    # ganz sichtbar; Bildlauf nur, wenn der Bildschirm nicht reicht (die Ersatzschrift ohne Segoe UI ist höher)
    grenze = dialog.screen().availableGeometry().height() - 60
    assert scroll.verticalScrollBar().maximum() == 0 or dialog.height() == grenze
    dialog.resize(dialog.width(), 400)                         # kleiner Bildschirm: scrollt statt abzuschneiden
    ausgang.processEvents()
    assert scroll.verticalScrollBar().maximum() > 0
    assert dialog.lbl_warum.height() >= dialog.lbl_warum.heightForWidth(dialog.lbl_warum.width())


def test_enter_and_escape_in_about_dialog_never_open_the_browser(qapp, geoeffnet):
    for taste in (Qt.Key.Key_Return, Qt.Key.Key_Escape):
        dialog = AboutDialog()
        dialog.show()
        assert not dialog.btn_spende.isDefault() and not dialog.btn_spende.autoDefault()
        QTest.keyClick(dialog, taste)
        assert not dialog.isVisible()
    assert geoeffnet == []


def test_no_hint_at_start_in_assistants_setup_or_tray(qapp, tmp_path, monkeypatch, geoeffnet):
    meldungen, dialoge = [], []
    monkeypatch.setattr(tray.TrayController, "melden", lambda self, *a, **k: meldungen.append(a))
    monkeypatch.setattr(AboutDialog, "exec", lambda self: dialoge.append(self) or 0)
    paths = eingerichtet(tmp_path)
    (tmp_path / "w").mkdir()
    start = _window(paths)
    beenden_mit_fenster = qapp.quitOnLastWindowClosed()
    controller = tray.TrayController(start, verfuegbar=lambda: True)
    try:
        fenster = [start, _wizard(tmp_path / "w"),
                   FirmaAssistent(paths["config_path"], SecretStore(), ledger_path=paths["ledger_path"],
                                  zustand_path=paths["zustand_path"]),
                   SetupWindow(config_path=paths["config_path"], secrets=SecretStore(),
                               ledger_path=paths["ledger_path"], zustand_path=paths["zustand_path"])]
        texte = [controller.icon.toolTip()] + [a.text() for a in controller.menu.actions()]
        for widget in fenster:
            widget.show()
            qapp.processEvents()
            eigene = _sichtbare_texte(widget)
            assert len(eigene) > 20, type(widget).__name__
            texte += eigene
        texte += [str(teil) for meldung in meldungen for teil in meldung]
        assert [t for t in texte if any(wort in t.lower() for wort in WOERTER)] == []
        assert dialoge == [] and geoeffnet == []
        # Gegenprobe: dieselbe Suche findet den Hinweis in „Über BelegBot“
        assert [t for t in _sichtbare_texte(AboutDialog()) if any(wort in t.lower() for wort in WOERTER)]
    finally:
        qapp.setQuitOnLastWindowClosed(beenden_mit_fenster)


def test_text_and_url_are_used_only_in_the_about_dialog():
    """Im Quelltext: Konstanten nur in config.py und in AboutDialog; openUrl nur an zwei bekannten Stellen."""
    namen = {"WARUM_TITEL", "WARUM_TEXT", "SPENDEN_KNOPF", "SPENDEN_URL"}
    nutzer, oeffner = set(), []
    for datei in ROOT.joinpath("belegbot").rglob("*.py"):
        quelle = datei.read_text(encoding="utf-8")
        assert "paypal.com" not in quelle.lower() or datei.name == "config.py"
        for knoten in ast.parse(quelle).body:
            for n in ast.walk(knoten):
                if (isinstance(n, ast.Name) and n.id in namen) or (isinstance(n, ast.Attribute) and n.attr in namen):
                    nutzer.add((datei.name, getattr(knoten, "name", "")))
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "openUrl":
                    oeffner.append((datei.name, ast.unparse(n.args[0])))
    assert nutzer == {("config.py", ""), ("widgets.py", "AboutDialog")}
    assert sorted(oeffner) == [("dry_run.py", "QUrl.fromLocalFile(path)"), ("widgets.py", "QUrl(SPENDEN_URL)")]
