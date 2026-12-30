"""Feste helle Farben auch bei dunklem Windows-Farbschema; Kästchen sichtbar; Kleinigkeiten aus 2e-2 (Stufe 2e-3).

Die dunkle Ausgangspalette stellt Windows im dunklen Modus nach (offscreen, ohne Windows-Einstellungen zu ändern).
Nur erfundene Daten.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QLabel, QLineEdit, QRadioButton, QStyle, QStyleOptionButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

from belegbot import models as m
from belegbot.ui import dry_run
from belegbot.ui.assistent import WEITERE_FIRMEN
from belegbot.ui.dry_run import FIRMA_NUR_WENN, OHNE_SENDEN, DryRunDialog
from belegbot.ui.widgets import FARBEN, apply_style, helle_palette, kontrast
from tests.test_assistent import _wizard
from tests.test_ui_accessibility import _beleg

ROOT = Path(__file__).resolve().parents[1]
DUNKEL = {"Window": "#202020", "WindowText": "#FFFFFF", "Base": "#191919", "AlternateBase": "#262626",
          "Text": "#FFFFFF", "Button": "#2D2D2D", "ButtonText": "#FFFFFF", "Highlight": "#8E44AD",
          "HighlightedText": "#FFFFFF", "ToolTipBase": "#2B2B2B", "ToolTipText": "#FFFFFF",
          "PlaceholderText": "#9E9E9E"}
AKZENT, FLAECHE = QColor(FARBEN["akzent"]), QColor(FARBEN["flaeche"])
FIRMEN = [m.Firma("fa", "Alpha GmbH"), m.Firma("fb", "Beta GmbH")]


def dunkle_palette() -> QPalette:
    palette = QPalette()
    for role, farbe in DUNKEL.items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(farbe))
    return palette


@pytest.fixture
def dunkel(qapp):
    """Wie Windows im dunklen Modus: dunkle Palette und dunkles Farbschema, danach apply_style."""
    qapp.setStyleSheet("")
    qapp.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    qapp.setPalette(dunkle_palette())
    apply_style(qapp)
    return qapp


def hell(farbe: QColor) -> bool:
    return farbe.lightnessF() > 0.85


def _shown(qapp, widget):
    widget.show()
    qapp.processEvents()
    return widget


def _indikator(button):
    """Bild des Kästchens bzw. Optionsfelds und das Rechteck des Indikators darin."""
    option = QStyleOptionButton()
    button.initStyleOption(option)
    element = (QStyle.SubElement.SE_CheckBoxIndicator if isinstance(button, QCheckBox)
               else QStyle.SubElement.SE_RadioButtonIndicator)
    return button.grab().toImage(), button.style().subElementRect(element, option, button)


def _anteile(image, rect):
    """Anteil Akzent-, Weiß- und sehr dunkler Pixel im Indikator."""
    akzent = weiss = dunkle = 0
    total = rect.width() * rect.height()
    for x in range(rect.left(), rect.right() + 1):
        for y in range(rect.top(), rect.bottom() + 1):
            c = QColor(image.pixel(x, y))
            akzent += c == AKZENT
            weiss += c == FLAECHE
            dunkle += c.lightnessF() < 0.15
    return akzent / total, weiss / total, dunkle / total


def _dialog(qapp, *widgets, name="assistent"):
    dialog = QDialog()
    dialog.setObjectName(name)
    layout = QVBoxLayout(dialog)
    for widget in widgets:
        layout.addWidget(widget)
    return _shown(qapp, dialog)


# ---------- Palette ----------

def test_palette_is_light_after_dark_start_palette(dunkel):
    palette = dunkel.palette()
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive, QPalette.ColorGroup.Disabled):
        for role in ("Window", "Base", "AlternateBase", "Button", "ToolTipBase"):
            assert hell(palette.color(group, getattr(QPalette.ColorRole, role))), (group, role)
        for role in ("WindowText", "Text", "ButtonText", "ToolTipText", "PlaceholderText"):
            vorne = palette.color(group, getattr(QPalette.ColorRole, role)).name()
            hinten = palette.color(group, QPalette.ColorRole.Base).name()
            assert kontrast(vorne, hinten) >= 4.5, (group, role)
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):    # Auswahl nie lila, auch ohne Fokus
        assert palette.color(group, QPalette.ColorRole.Highlight) == AKZENT
        assert palette.color(group, QPalette.ColorRole.HighlightedText) == QColor("#FFFFFF")


def test_apply_style_requests_light_colour_scheme():
    """Offscreen meldet das Farbschema immer als Unknown; darum wird der Aufruf selbst geprüft."""
    gesetzt = []

    class Hints:
        def setColorScheme(self, scheme):
            gesetzt.append(scheme)

    class App:
        def styleHints(self):
            return Hints()

        def setStyle(self, name):
            gesetzt.append(name)

        def setPalette(self, palette):
            gesetzt.append(palette.color(QPalette.ColorRole.Base).name())

        def setStyleSheet(self, sheet):
            gesetzt.append("haekchen.svg" in sheet)
    apply_style(App())
    assert gesetzt == [Qt.ColorScheme.Light, "Fusion", FARBEN["flaeche"].lower(), True]


def test_helle_palette_covers_every_listed_role():
    palette = helle_palette()
    for role in ("Base", "AlternateBase", "Text", "WindowText", "Button", "ButtonText", "Highlight",
                 "HighlightedText", "PlaceholderText", "ToolTipBase", "ToolTipText", "Window"):
        for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive, QPalette.ColorGroup.Disabled):
            assert palette.isBrushSet(group, getattr(QPalette.ColorRole, role)), (group, role)


# ---------- Kästchen und Optionsfelder ----------

@pytest.mark.parametrize("cls", [QCheckBox, QRadioButton])
@pytest.mark.parametrize("name", ["assistent", "einrichtung"])
def test_indicator_light_with_border_and_checked_clearly_different(dunkel, cls, name):
    aus, an = cls("nicht angehakt"), cls("angehakt")
    dialog = _dialog(dunkel, aus, an, name=name)
    an.setChecked(True)
    dunkel.processEvents()
    bild_aus, rect = _indikator(aus)
    mitte = QColor(bild_aus.pixel(rect.center()))
    rand = QColor(bild_aus.pixel(rect.left(), rect.center().y()))
    assert mitte == FLAECHE                                                   # hell, nicht Palette-Base (dunkel)
    assert kontrast(rand.name(), mitte.name()) >= 3, rand.name()              # Rand erkennbar
    akzent_aus, weiss_aus, _ = _anteile(bild_aus, rect)
    bild_an, rect_an = _indikator(an)
    akzent_an, weiss_an, dunkle_an = _anteile(bild_an, rect_an)
    assert akzent_aus == 0 and weiss_aus > 0.4
    assert akzent_an > 0.3 and weiss_an > 0.03 and dunkle_an == 0            # dunkelblau mit weißem Zeichen
    assert akzent_an - akzent_aus > 0.3                                       # Pixelvergleich: deutlich anders
    dialog.close()


def test_disabled_indicator_is_recognisable(dunkel):
    frei, gesperrt = QCheckBox("frei"), QCheckBox("gesperrt")
    gesperrt.setEnabled(False)
    dialog = _dialog(dunkel, frei, gesperrt, name="einrichtung")
    bild_frei, rect = _indikator(frei)
    bild_gesperrt, rect_g = _indikator(gesperrt)
    assert QColor(bild_gesperrt.pixel(rect_g.center())) == QColor(FARBEN["gesperrt_grund"])
    assert QColor(bild_gesperrt.pixel(rect_g.center())) != QColor(bild_frei.pixel(rect.center()))
    dialog.close()


def test_focused_indicator_has_dark_border(dunkel):
    a, b = QCheckBox("a"), QCheckBox("b")
    dialog = _dialog(dunkel, a, b, name="einrichtung")
    dialog.activateWindow()
    b.setFocus(Qt.FocusReason.TabFocusReason)
    dunkel.processEvents()
    assert b.hasFocus()
    bild_b, rect_b = _indikator(b)
    bild_a, rect_a = _indikator(a)
    rand_b = QColor(bild_b.pixel(rect_b.left(), rect_b.center().y()))
    rand_a = QColor(bild_a.pixel(rect_a.left(), rect_a.center().y()))
    assert rand_b == QColor(FARBEN["text"]) and rand_a != rand_b
    dialog.close()


def test_contrast_values_of_indicator_at_least_3():
    assert kontrast(FARBEN["linie"], FARBEN["flaeche"]) >= 3                 # Rand / Hintergrund
    assert kontrast("#FFFFFF", FARBEN["akzent"]) >= 3                        # Häkchen / Füllung
    assert kontrast("#FFFFFF", FARBEN["gesperrt_text"]) >= 3                 # gesperrt angehakt


def test_check_images_are_bundled_and_local():
    for name in ("haekchen.svg", "punkt.svg"):
        svg = (ROOT / "assets" / name).read_text(encoding="utf-8")
        assert svg.startswith("<svg") and "http" not in svg.replace("http://www.w3.org/2000/svg", "")
    from belegbot.ui import widgets
    assert 'url("{haekchen}")' in widgets.STIL_KAESTCHEN and "http" not in widgets.STIL_KAESTCHEN
    assert '(str(project_root / "assets"), "assets")' in (ROOT / "belegbot.spec").read_text(encoding="utf-8")


# ---------- weitere Steuerelemente ----------

def test_line_edit_and_combo_light_under_dark_start_palette(dunkel):
    edit, combo = QLineEdit(), QComboBox()
    combo.addItems(["Alpha GmbH", "Beta GmbH"])
    dialog = _dialog(dunkel, edit, combo, name="einrichtung")
    bild = edit.grab().toImage()
    assert QColor(bild.pixel(bild.width() // 2, bild.height() // 2)) == FLAECHE
    bild = combo.grab().toImage()
    assert hell(QColor(bild.pixel(bild.width() * 3 // 5, bild.height() // 2)))     # rechts vom Text
    combo.showPopup()
    dunkel.processEvents()
    liste = combo.view()
    assert hell(liste.palette().color(QPalette.ColorRole.Base))
    bild = liste.viewport().grab().toImage()
    assert hell(QColor(bild.pixel(bild.width() - 3, bild.height() - 3)))
    combo.hidePopup()
    dialog.close()


def test_selected_table_row_uses_fixed_colour(dunkel):
    table = QTableWidget(2, 2)
    for row in range(2):
        for col in range(2):
            table.setItem(row, col, QTableWidgetItem(""))
    table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    dialog = _dialog(dunkel, table, name="einrichtung")
    table.selectRow(0)
    table.clearFocus()                                                        # auch ohne Fokus nicht lila
    dunkel.processEvents()
    bild = table.viewport().grab().toImage()
    assert QColor(bild.pixel(table.visualItemRect(table.item(0, 1)).center())) == AKZENT
    assert QColor(bild.pixel(table.visualItemRect(table.item(1, 1)).center())) == FLAECHE
    assert kontrast("#FFFFFF", FARBEN["akzent"]) >= 4.5                      # Schrift auf der Auswahl
    dialog.close()


def test_context_menu_light_with_readable_text(dunkel):
    dialog = DryRunDialog([_beleg(1), _beleg(2)], m.Config(firmen=list(FIRMEN)), opener=lambda p: True)
    menu = dialog.build_menu(0)
    menu.popup(QPoint(0, 0))
    dunkel.processEvents()
    bild = menu.grab().toImage()
    assert QColor(bild.pixel(bild.width() - 4, bild.height() // 2)) == FLAECHE
    dunkle = sum(QColor(bild.pixel(x, y)).lightnessF() < 0.3
                 for x in range(bild.width()) for y in range(bild.height()))
    assert dunkle > 50                                                         # dunkle Schrift auf Hell
    assert kontrast(FARBEN["text"], FARBEN["flaeche"]) >= 4.5
    assert kontrast(FARBEN["gesperrt_text"], FARBEN["flaeche"]) >= 4.5       # gesperrte Einträge lesbar
    menu.close()


# ---------- Hinweis Einzahl / Mehrzahl ----------

@pytest.mark.parametrize("count, pronomen", [(1, "ihn"), (2, "sie"), (5, "sie")])
def test_hint_singular_and_plural(qapp, count, pronomen):
    text = dry_run.hinweis_nicht_gesendet(None, count).text()
    assert f"BelegBot schickt {pronomen} auch später nicht nach. Sie können {pronomen} unter" in text
    assert text.startswith("1 Beleg aus dem Probelauf wird" if count == 1
                           else f"{count} Belege aus dem Probelauf werden")


# ---------- Mehrere Firmen auffindbar ----------

def test_summary_mentions_further_firms(qapp, tmp_path):
    wiz = _wizard(tmp_path)
    label = wiz.findChild(QLabel, "assistent_weitere_firmen_label")
    assert label.text() == WEITERE_FIRMEN == ("Weitere Firmen mit eigenen Postfächern und Zieladressen können Sie "
                                              "später mit dem Knopf „Weitere Firma hinzufügen“ in der Übersicht "
                                              "oder unter Einstellungen → Firmen anlegen.")
    wiz.close()


@pytest.fixture
def window(qapp, tmp_path):
    from belegbot.secret_store import MemorySecretStore
    from belegbot.ui.setup_window import SetupWindow
    win = SetupWindow(config_path=tmp_path / "config.json", secrets=MemorySecretStore({}, {}),
                      ledger_path=tmp_path / "ledger.json", task_runner=lambda a: (1, ""))
    yield win
    win.close()


def test_firmen_tab_has_intro(window):
    label = window.findChild(QLabel, "firma_intro_label")
    assert label is not None and "weitere" in label.text() and "Zieladressen" in label.text()


# ---------- Firma zuordnen ohne stille Wirkungslosigkeit ----------

def _firma_dialog(belege, firmen):
    return DryRunDialog(belege, m.Config(firmen=firmen), opener=lambda p: True,
                        firma_chooser=lambda b: ("fb", False))


def _menu_state(dialog, row):
    return {a.data(): (a.isEnabled(), a.toolTip()) for a in dialog.build_menu(row).actions()}


def test_firma_zuordnen_disabled_for_unique_row(qapp):
    dialog = _firma_dialog([_beleg(1)], list(FIRMEN))
    dialog.table.setCurrentCell(0, 1)
    assert not dialog.btn_firma.isHidden() and not dialog.btn_firma.isEnabled()
    assert dialog.btn_firma.toolTip() == FIRMA_NUR_WENN
    assert _menu_state(dialog, 0)["firma"] == (False, FIRMA_NUR_WENN)
    assert FIRMA_NUR_WENN == "Nur nötig, wenn eine Mail keiner Firma eindeutig zugeordnet werden kann."


def test_firma_zuordnen_hidden_with_only_one_firm(qapp):
    offen = _beleg(1, status=m.FIRMA_OFFEN, firma_id="")
    dialog = _firma_dialog([offen], [m.Firma("fa", "Alpha GmbH")])
    assert dialog.btn_firma.isHidden()
    assert "firma" not in _menu_state(dialog, 0)


def test_firma_zuordnen_usable_for_firma_offen(qapp):
    offen = _beleg(1, status=m.FIRMA_OFFEN, firma_id="")
    dialog = _firma_dialog([_beleg(2), offen], list(FIRMEN))
    dialog.table.setCurrentCell(1, 1)
    assert dialog.btn_firma.isEnabled() and _menu_state(dialog, 1)["firma"][0]
    dialog.table.setCurrentCell(0, 1)
    assert not dialog.btn_firma.isEnabled()                                   # folgt der markierten Zeile
    dialog.table.setCurrentCell(1, 1)
    dialog.btn_firma.click()
    assert offen.firma_id == "fb" and offen.status == m.NEU
    assert not dialog.btn_firma.isEnabled()                                   # jetzt eindeutig


def test_other_menu_entries_disabled_where_they_would_do_nothing(qapp, tmp_path):
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    ausgeschlossen = _beleg(2, status=m.AUSGESCHLOSSEN, path=str(pdf))
    ohne = _beleg(3, path=str(tmp_path / "fehlt.pdf"))
    ohne.sender = "Unbekannt"
    dialog = _firma_dialog([_beleg(1, path=str(pdf)), ausgeschlossen, ohne], list(FIRMEN))
    voll = _menu_state(dialog, 0)
    nur_beigabe = ("doch_senden", "stichwort_frei")                                  # 2l
    assert all(enabled for key, (enabled, _tip) in voll.items() if key not in ("firma", *nur_beigabe))
    assert [voll[key] for key in nur_beigabe] == [(False, "Nur für Zeilen „Beigabe“.")] * 2
    assert _menu_state(dialog, 1)["nie"] == (False, "Dieser Beleg steht schon auf der Ausnahmeliste.")
    leer = _menu_state(dialog, 2)
    assert leer["vorschau"] == (False, "Für diese Zeile gibt es keine PDF-Datei.")
    assert leer["anlernen"] == (False, "Der Absender hat keine erkennbare Mail-Adresse.")


# ---------- Einrichtungsbereich: Probelauf ohne Auswahl bestätigen ----------

def test_setup_confirmed_preview_without_selection_enters(window, monkeypatch):
    sent, asked, texte = [], [], []
    monkeypatch.setattr(window, "start_send", sent.append)

    def bestaetigen(self):
        self._set_all(False)
        texte.append(self.btn_send.text())
        assert self.btn_send.isEnabled()                                      # ohne Auswahl bedienbar
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(DryRunDialog, "exec", bestaetigen)
    monkeypatch.setattr(dry_run, "frage_nicht_gesendet", lambda parent, count: asked.append(count) or True)
    window._pending_dry_run = True
    window.on_collected([_beleg(1), _beleg(2)])
    assert sent == [] and asked == [2] and texte == [OHNE_SENDEN]
    assert [e.key for e in window.conf.exclusions] == ["pdf:c1", "pdf:c2"]
    assert window.list_exclusions.count() == 2
    assert "nichts gesendet" in window.statusBar().currentMessage()


def test_setup_closed_preview_enters_nothing(window, monkeypatch):
    monkeypatch.setattr(window, "start_send", lambda b: pytest.fail("darf nicht senden"))
    monkeypatch.setattr(DryRunDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    window._pending_dry_run = True
    window.on_collected([_beleg(1), _beleg(2)])                               # Hinweis-Attrappe schlägt sonst fehl
    assert window.conf.exclusions == []


def test_setup_back_to_preview_without_selection_reopens(window, monkeypatch):
    shown, answers = [], iter([False, True])
    monkeypatch.setattr(window, "start_send", lambda b: pytest.fail("darf nicht senden"))
    monkeypatch.setattr(DryRunDialog, "exec", lambda self: shown.append(1) or self._set_all(False)
                        or QDialog.DialogCode.Accepted)
    monkeypatch.setattr(dry_run, "frage_nicht_gesendet", lambda parent, count: next(answers))
    window._pending_dry_run = True
    window.on_collected([_beleg(1)])
    assert len(shown) == 2 and [e.key for e in window.conf.exclusions] == ["pdf:c1"]


def test_assistant_preview_without_selection_confirms_without_sending(qapp):
    dialog = DryRunDialog([_beleg(1)], m.Config(), first_run=True)          # 2k: keine Sackgasse mehr
    dialog._set_all(False)
    assert dialog.btn_send.isEnabled() and dialog.btn_send.text().replace("&", "") == "Ohne Senden bestätigen"
