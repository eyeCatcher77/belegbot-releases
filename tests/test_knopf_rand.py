"""Knöpfe schneiden keine Buchstaben ab (2i), in jedem Zustand und bei 100/125/150 % Skalierung.

Annahme: Die Breite eines Knopfs legt das Layout im Normalzustand fest (sizeHint). Bekommt er den Fokus oder wird er
gesperrt, ändert sich die Breite nicht, nur das Stylesheet (Rand, Innenabstand). Deshalb wird für jeden Zustand der
Inhaltsbereich (SE_PushButtonContents, vom Stylesheet-Stil berechnet) bei unveränderter Breite gegen die Textbreite
(QFontMetricsF.horizontalAdvance mit der Schrift des Knopfs) geprüft. Jede Skalierung läuft in einem eigenen Prozess,
weil QT_SCALE_FACTOR nur beim Start der Anwendung gilt.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

SKRIPT = r"""
import json
from PySide6.QtCore import QRect
from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import QApplication, QDialog, QPushButton, QStyle, QStyleOptionButton, QVBoxLayout, QWidget
app = QApplication([])
from belegbot.ui.widgets import apply_style
apply_style(app, "hell")

# Knopfarten: (Name, Text, Objektname, im Assistenten, Standardknopf)
ARTEN = [
    ("allgemein", "Vorschau", "", False, False),
    ("allgemein_standard", "Übernehmen", "", False, True),
    ("details", "Details anzeigen", "mandant_details_button", False, False),
    ("einstellungen", "Einstellungen", "mandant_settings_button", False, False),
    ("abrufen", "Erneut versuchen", "mandant_run_button", False, True),
    ("weitere_firma", "+  Weitere Firma hinzufügen", "mandant_add_firma_button", False, False),
    ("assistent", "Probelauf starten", "", True, False),
    ("assistent_weiter", "Weiter", "assistent_next_button", True, True),
    ("probelauf_hauptknopf", "Ohne Senden &bestätigen", "dry_run_send_button", False, False),
]
ZUSTAENDE = {
    "normal": (QStyle.StateFlag.State_Enabled, False),
    "fokus": (QStyle.StateFlag.State_Enabled | QStyle.StateFlag.State_HasFocus, False),
    "standard": (QStyle.StateFlag.State_Enabled, True),
    "standard_fokus": (QStyle.StateFlag.State_Enabled | QStyle.StateFlag.State_HasFocus, True),
    "gesperrt": (QStyle.StateFlag.State_None, False),
}
ergebnis = []
for name, text, objekt, im_assistenten, standard in ARTEN:
    eltern = QDialog() if im_assistenten else QWidget()
    if im_assistenten:
        eltern.setObjectName("assistent")
    QVBoxLayout(eltern)
    knopf = QPushButton(text, eltern)
    if objekt:
        knopf.setObjectName(objekt)
    knopf.setDefault(standard)
    eltern.layout().addWidget(knopf)
    eltern.ensurePolished()
    knopf.ensurePolished()
    groesse = knopf.sizeHint().expandedTo(knopf.minimumSize())   # Breite aus dem Normalzustand, wie im Layout
    for zustand, (flags, als_standard) in ZUSTAENDE.items():
        opt = QStyleOptionButton()
        knopf.initStyleOption(opt)
        opt.rect = QRect(0, 0, groesse.width(), groesse.height())
        opt.state = flags
        if als_standard:
            opt.features |= QStyleOptionButton.ButtonFeature.DefaultButton
        else:
            opt.features &= ~QStyleOptionButton.ButtonFeature.DefaultButton
        inhalt = knopf.style().subElementRect(QStyle.SubElement.SE_PushButtonContents, opt, knopf)
        schrift = knopf.font()
        if als_standard:
            schrift.setWeight(schrift.Weight.DemiBold)         # Standardknopf ist fett (font-weight 600)
        breite = QFontMetricsF(schrift).horizontalAdvance(text.replace("&", ""))
        ergebnis.append([name, zustand, round(breite, 2), inhalt.width()])
from PySide6.QtGui import QFontInfo
print(json.dumps({"dpr": app.devicePixelRatio(), "ergebnis": ergebnis, "schrift": QFontInfo(knopf.font()).family()}))
"""
RESERVE = 24                 # px Luft neben dem (fetten) Text (2k); Qt skaliert logische Pixel mit
WINDOWS_SCHRIFTEN = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"


@pytest.mark.parametrize("faktor", ["1", "1.25", "1.5"])
def test_button_text_fits_in_every_state(faktor):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR=faktor,
               QT_SCALE_FACTOR_ROUNDING_POLICY="PassThrough", PYTHONPATH=str(ROOT))
    segoe = (WINDOWS_SCHRIFTEN / "segoeui.ttf").is_file()
    if segoe:                # offscreen mit den echten Windows-Schriften (sonst Ersatzschrift)
        env["QT_QPA_FONTDIR"] = str(WINDOWS_SCHRIFTEN)
    lauf = subprocess.run([sys.executable, "-c", SKRIPT], env=env, cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", timeout=120)
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    daten = json.loads(lauf.stdout.strip().splitlines()[-1])
    assert daten["dpr"] == pytest.approx(float(faktor))
    if segoe:
        assert daten["schrift"] == "Segoe UI"
    zu_eng = [(name, zustand, breite, platz) for name, zustand, breite, platz in daten["ergebnis"]
              if breite + RESERVE > platz]
    assert zu_eng == [], f"Text + {RESERVE} px breiter als Inhaltsbereich bei {faktor}: {zu_eng}"
    assert len(daten["ergebnis"]) == 9 * 5
