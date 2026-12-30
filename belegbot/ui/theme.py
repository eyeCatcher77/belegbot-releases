"""Gestaltung aller Fenster (Stufe 2n): Farben, Maße und Stilregeln stehen nur hier; Bausteine in ui/widgets.py.

Kein anderes Modul unter belegbot/ui nennt Farbwerte, Schriftgrößen oder Stilregeln (Test in tests/test_stufe2n.py).

Werte aus den Designvorlagen (Main/Fehler/Assistent bzw. *-dunkel). Wo eine Vorlage einen Mindestkontrast verfehlt,
ist der Farbton minimal angepasst (Kommentar „angepasst“). Jede Palette ist vollständig: Fusion übernimmt nie die
halbe Windows-Palette (Lehre aus 2e-3). „Wie Windows“ folgt dem Windows-Farbmodus, auch beim Wechsel zur Laufzeit.
"""

from __future__ import annotations

import sys
from typing import Dict

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QPalette

SYSTEM, HELL, DUNKEL = "system", "hell", "dunkel"
WAHL = [(SYSTEM, "Wie Windows"), (HELL, "Hell"), (DUNKEL, "Dunkel")]

THEMES: Dict[str, Dict[str, str]] = {
    HELL: {
        "grund": "#F6F5F2", "flaeche": "#FFFFFF", "text": "#1C1F24", "text2": "#3D434C", "leise": "#5B616B",
        "linie": "#8A8780",           # angepasst: Feld- und Kästchenrand (Vorlage #C9C6BF = 1,71:1)
        "rahmen": "#E4E2DC",          # Karten, Trennlinien (Zierde)
        "strich": "#8A8780",          # angepasst: gestrichelte Kachel (Vorlage #B7B3AA = 1,92:1)
        "akzent": "#1D4E89", "auf_akzent": "#FFFFFF", "link": "#1D4E89", "zahl": "#1D4E89",
        "zahl_leer": "#7D838C",       # angepasst: „0“ bei offenem Probelauf (Vorlage #9AA0A8 = 2,64:1)
        "akzent_flaeche": "#E9EFF7", "akzent_text": "#123660",
        "gruen": "#165C34", "gruen_punkt": "#1F7A45", "gruen_flaeche": "#E8F3EC", "gruen_rand": "#B9DCC6",
        "gruen_text2": "#2C4A37",
        "orange": "#8A4B00", "orange_punkt": "#C26A00", "orange_flaeche": "#FDF0DC", "orange_rand": "#EBC995",
        "orange_text2": "#4D3510",
        "rot": "#B3261E", "rot_text": "#8C1D18", "rot_punkt": "#B3261E", "rot_flaeche": "#FBECEB",
        "rot_rand": "#E8B4B0", "rot_text2": "#4A2421", "rot_trenn": "#ECC7C4",
        "grau": "#5B616B", "grau_punkt": "#5B616B", "grau_flaeche": "#EBE9E4", "grau_rand": "#D5D2CB",
        "neutral": "#1D4E89",
        "gesperrt_text": "#646464",   # angepasst: 4,6:1 auf gesperrter Knopffläche (vorher #6B6B6B = 4,15:1)
        "gesperrt_grund": "#E4E3DE", "gesperrt_linie": "#9A9A9A",
        "kommend_punkt": "#EBE9E4",
        "hervor_flaeche": "#FFF4C2", "hervor_text": "#1C1F24",     # Hervorhebung (Absender-Übersicht, 2k)
    },
    DUNKEL: {
        "grund": "#15181D", "flaeche": "#1F232A", "text": "#E8EAED", "text2": "#C3C8CF", "leise": "#A3A9B2",
        "linie": "#6E7581",           # angepasst: Feld- und Kästchenrand (Vorlage #454B55 = 1,79:1)
        "rahmen": "#2F343C",
        "strich": "#6E7581",          # angepasst: gestrichelte Kachel (Vorlage #4F5560 = 2,37:1)
        "akzent": "#3372BC",          # angepasst: 3,21:1, markierte Zeile hebt sich ab (Vorlage #2F6DB5 = 2,98:1)
        "auf_akzent": "#FFFFFF", "link": "#8AB8F0",
        "zahl": "#4A86CC",            # angepasst: große Zahl (Vorlage #2F6DB5 = 2,98:1)
        "zahl_leer": "#7D838C",
        "akzent_flaeche": "#22334A", "akzent_text": "#A9CBF2",
        "gruen": "#7FD3A0", "gruen_punkt": "#2E9A5A", "gruen_flaeche": "#16301F", "gruen_rand": "#2B5A3B",
        "gruen_text2": "#B8DCC4",
        "orange": "#F2BD6E", "orange_punkt": "#E0952F", "orange_flaeche": "#3A2A12", "orange_rand": "#6B4D1F",
        "orange_text2": "#EAD2AD",
        "rot": "#F2A19B", "rot_text": "#F2A19B", "rot_punkt": "#D0453C", "rot_flaeche": "#3A1A19",
        "rot_rand": "#6B2B27", "rot_text2": "#F0CFCC", "rot_trenn": "#5A2724",
        "grau": "#A3A9B2", "grau_punkt": "#6E7581", "grau_flaeche": "#2A2E35", "grau_rand": "#3A3F48",
        "neutral": "#8AB8F0",
        "gesperrt_text": "#9AA0A8", "gesperrt_grund": "#2A2E35", "gesperrt_linie": "#5A606A",
        "kommend_punkt": "#2F343C",
        "hervor_flaeche": "#3D3410", "hervor_text": "#F5E7B0",     # dunkel: nie hellgelb mit hellgrauer Schrift (2k)
    },
}

# Maße in logischen Pixeln (Qt skaliert sie mit): Schriftgrößen s_…, Eckenradien r_…
MASSE = {"schrift": "Segoe UI", "s_titel": 20, "s_gross": 18, "s_kachel": 17, "s_knopf": 16, "s_abschnitt": 15,
         "s_text": 14, "s_klein": 13, "s_winzig": 12, "r_kachel": 12, "r_hauptknopf": 10, "r_feld": 8, "r_klein": 6}
RAND = 28                 # seitlicher Innenabstand der Fenster (Kopf, Inhalt, Fuß)
RAND_DIALOG = 16          # dasselbe in Dialogen; mehr passt im Probelauf bei 125 % nicht in die Breite
LUECKE = 14               # Abstand zwischen Kacheln
SVG_FARBEN = ("#1C1C1C", "#FFFFFF")       # Platzhalter in assets/*.svg, beim Zeichnen durch die Farbe ersetzt

# Allgemein (alle Fenster und Dialoge): Farben, Radien und Abstände wie die Vorlagen aus 2f.
STIL = """
QWidget {{ font-family: "{schrift}"; font-size: {s_text}px; font-weight: 400; color: {text}; }}
QMainWindow, QDialog, QMessageBox {{ background: {grund}; }}
/* Kachel mit Überschrift darüber, wie „IHRE FIRMEN“ in der Übersicht */
QGroupBox {{ border: 1px solid {rahmen}; border-radius: {r_kachel}px; margin-top: 30px; padding: 10px 8px;
    background: {flaeche}; font-size: {s_abschnitt}px; font-weight: 600; color: {leise}; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 0; top: 4px; padding: 0; color: {leise}; }}
/* Knopfgruppen im Probelauf (2u): flacher, damit die Liste den Platz bekommt */
QGroupBox[rolle="knopfgruppe"] {{ margin-top: 20px; padding: 6px; border-radius: {r_feld}px; font-size: {s_klein}px; }}
QGroupBox[rolle="knopfgruppe"]::title {{ top: 0; }}
QLineEdit, QComboBox, QPlainTextEdit, QListWidget, QTableWidget, QSpinBox, QDateEdit, QTextEdit {{
    background: {flaeche}; color: {text}; border: 1px solid {linie}; border-radius: {r_feld}px; padding: 4px 8px; }}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus, QListWidget:focus, QTableWidget:focus, QSpinBox:focus,
QDateEdit:focus {{
    border: 2px solid {link}; }}             /* Fokus in der Linkfarbe: dunkel 7,7:1 statt 2,98:1, hell gleich (2n) */
QLineEdit {{ placeholder-text-color: {gesperrt_text}; }}      /* sonst halb durchsichtig, unter 4,5:1 */
QListWidget, QTableWidget {{ outline: 0; gridline-color: {rahmen}; }}
QListWidget::item {{ min-height: 24px; }}
QTableWidget[rolle="liste_lesen"], QTableWidget[rolle="liste_lesen"]:focus {{ border: none; border-radius: 0;
    border-top: 1px solid {rahmen}; padding: 0; }}
QListWidget[rolle="kacheln"], QListWidget[rolle="kacheln"]:focus {{ border: none; background: transparent;
    padding: 0; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDateEdit:disabled {{ background: {grund}; color: {gesperrt_text};
    border: 1px dashed {gesperrt_linie}; }}
/* Knöpfe: Rand in jedem Zustand 2 px, damit der Fokus keinen Platz kostet (2i, sonst angeschnittene Buchstaben);
   der Innenabstand ist dafür 1 px kleiner als bis 0.7. Arten (2n): „haupt“ blau, höchstens einer je Seite; „ruhig“
   bleibt Umriss, auch als Standardknopf; „gefahr“ (Löschen) zurückhaltend mit roter Schrift. */
QPushButton, QPushButton[art="ruhig"]:default {{ background: {flaeche}; color: {text}; border: 2px solid {linie};
    border-radius: {r_feld}px; padding: 6px 13px; font-weight: 400; }}
QPushButton:default, QPushButton[art="haupt"] {{ background: {akzent}; color: {auf_akzent};
    border: 2px solid {akzent}; font-weight: 600; }}
QPushButton[art="gefahr"], QPushButton[art="gefahr"]:default {{ background: {flaeche}; color: {rot_text};
    border: 2px solid {linie}; font-weight: 400; }}
QPushButton:hover, QPushButton[art="ruhig"]:hover {{ border-color: {akzent}; }}
QPushButton[art="gefahr"]:hover {{ border-color: {rot_text}; }}
QPushButton:focus, QPushButton[art="ruhig"]:focus {{ border: 2px solid {link}; }}
QPushButton:default:focus, QPushButton[art="haupt"]:focus {{ border: 2px solid {text}; }}
QPushButton[art="ruhig"]:default:focus {{ border: 2px solid {link}; }}
QPushButton[art="gefahr"]:focus, QPushButton[art="gefahr"]:default:focus {{ border: 2px solid {rot_text}; }}
QPushButton:disabled, QPushButton[art="haupt"]:disabled, QPushButton[art="ruhig"]:disabled,
QPushButton[art="gefahr"]:disabled {{ color: {gesperrt_text}; background: {gesperrt_grund};
    border: 2px dashed {gesperrt_linie}; font-weight: 400; }}
QGroupBox[rolle="knopfgruppe"] QPushButton {{ padding: 6px 7px; }}      /* so passen beide Gruppen bei 125 % in eine Reihe */
QPushButton[rolle="kopf_knopf"] {{ min-height: 24px; }}
QPushButton[rolle="kopf_symbol"] {{ min-height: 24px; min-width: 24px; padding: 6px 8px; }}
QPushButton[rolle="kopf_symbol"]::menu-indicator {{ image: none; width: 0; }}
QPushButton[rolle="neu_kachel"] {{ min-height: 40px; border: 2px dashed {strich}; border-radius: {r_kachel}px;
    background: transparent; font-size: {s_abschnitt}px; color: {text2}; }}
QPushButton[rolle="neu_kachel"]:focus {{ border: 2px solid {link}; }}
/* Reiter (2n): flach, aktive Seite mit blauer Markierung */
QTabWidget::pane {{ border: none; border-top: 1px solid {rahmen}; background: transparent; }}
QTabWidget::tab-bar {{ left: 14px; }}
QTabBar {{ qproperty-drawBase: 0; }}
QTabBar::tab {{ background: transparent; color: {text2}; border: none; border-bottom: 3px solid transparent;
    padding: 11px 14px 8px 14px; }}
QTabBar::tab:hover {{ color: {link}; }}
QTabBar::tab:selected {{ color: {link}; border-bottom: 3px solid {link}; font-weight: 600; }}
QTabBar::tab:selected:focus {{ background: {akzent_flaeche}; color: {akzent_text}; }}
QTabBar QToolButton {{ background: {flaeche}; border: 1px solid {linie}; }}
QHeaderView::section {{ background: {grund}; color: {text2}; border: none; border-bottom: 1px solid {rahmen};
    padding: 5px; font-weight: 600; }}
QHeaderView {{ background: {grund}; }}
QTableCornerButton::section {{ background: {grund}; border: none; }}
QAbstractItemView {{ background: {flaeche}; color: {text}; selection-background-color: {akzent};
    selection-color: {auf_akzent}; alternate-background-color: {grund}; }}
QComboBox QAbstractItemView {{ background: {flaeche}; color: {text}; border: 1px solid {linie}; }}
QMenu::item:selected {{ background: {akzent}; color: {auf_akzent}; }}
QMenu {{ background: {flaeche}; color: {text}; border: 1px solid {linie}; border-radius: {r_klein}px; padding: 4px 0; }}
QMenu::item {{ padding: 6px 24px 6px 20px; background: transparent; }}
QMenu::item:disabled {{ color: {gesperrt_text}; }}
QMenu::item:disabled:selected {{ background: {gesperrt_grund}; color: {gesperrt_text}; }}
QMenu::separator {{ height: 1px; background: {rahmen}; margin: 4px 8px; }}
QToolTip {{ color: {text}; background: {flaeche}; border: 1px solid {linie}; padding: 4px; }}
QScrollBar:vertical {{ background: {grund}; width: 12px; margin: 0; }}
QScrollBar:horizontal {{ background: {grund}; height: 12px; margin: 0; }}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ background: {linie}; border-radius: 5px;
    min-height: 24px; min-width: 24px; margin: 2px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QLabel {{ background: transparent; }}
QLabel[rolle="hinweis"] {{ color: {leise}; font-size: {s_klein}px; }}
QLabel[rolle="tipp"] {{ background: {grund}; color: {text}; border: 1px solid {linie}; border-radius: {r_klein}px;
    padding: 10px 12px; }}
QLabel[rolle="warnung"] {{ background: {orange_flaeche}; color: {orange_text2}; border: 1px solid {orange_punkt};
    border-radius: {r_klein}px; padding: 10px 12px; }}
QScrollArea,QScrollArea > QWidget > QWidget {{ background: transparent; }}
/* Bausteine aus ui/widgets.py: Kopf, Fuß, Abschnitt, Kachel */
QWidget[rolle="kopf"] {{ background: {flaeche}; border-bottom: 1px solid {rahmen}; }}
QLabel[rolle="logo"] {{ background: {akzent}; border-radius: {r_hauptknopf}px; }}
QLabel[rolle="kopf_titel"] {{ font-size: {s_titel}px; font-weight: 700; }}
QLabel[rolle="kopf_titel"][klein="true"] {{ font-size: {s_gross}px; }}
QLabel[rolle="kopf_text"] {{ font-size: {s_klein}px; color: {leise}; }}
QWidget[rolle="fuss"] {{ background: {grund}; border-top: 1px solid {rahmen}; }}
QWidget[rolle="fuss"] QLabel {{ font-size: {s_klein}px; color: {leise}; }}
QWidget[rolle="fuss"] QLabel[rolle="meldung"] {{ color: {text}; }}
QWidget[rolle="dialog_fuss"] {{ background: {flaeche}; border-top: 1px solid {rahmen}; }}
QLabel[rolle="dialog_meldung"] {{ background: {flaeche}; border-top: 1px solid {rahmen}; padding: 8px 14px; }}
QLabel[rolle="abschnitt"] {{ font-size: {s_abschnitt}px; font-weight: 600; color: {leise}; }}
QFrame[rolle="firma"], QFrame[rolle="kachel"] {{ background: {flaeche}; border: 1px solid {rahmen};
    border-radius: {r_kachel}px; }}
QFrame[rolle="kachel"][wahl="ja"] {{ border: 2px solid {linie}; }}
QFrame[rolle="kachel"][wahl="fokus"] {{ border: 2px solid {link}; }}
QLabel[rolle="firma_name"] {{ font-size: {s_kachel}px; font-weight: 700; }}
QLabel[rolle="detail"] {{ font-size: {s_klein}px; color: {leise}; }}
QLabel[rolle="kachel_link"] {{ font-size: {s_text}px; font-weight: 600; }}
QProgressBar {{ background: {grund}; border: 1px solid {linie}; border-radius: {r_klein}px; min-height: 14px;
    max-height: 14px; }}
QProgressBar::chunk {{ background: {akzent}; border-radius: 5px; }}
QFrame[rolle="trennlinie"] {{ border: none; background: {rahmen}; min-height: 1px; max-height: 1px; }}
"""

# Kästchen und Optionsfelder überall (auch Häkchen in Tabellen): Fläche mit Rand, angehakt Akzent mit weißem
# Zeichen aus assets/ (nie aus dem Netz). Die Bildpfade setzt stylesheet() zur Laufzeit ein.
STIL_KAESTCHEN = """
QCheckBox::indicator, QRadioButton::indicator, QAbstractItemView::indicator {{
    width: 16px; height: 16px; background: {flaeche}; border: 2px solid {linie}; }}
QCheckBox::indicator, QAbstractItemView::indicator {{ border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 10px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {akzent}; }}
QCheckBox::indicator:checked, QAbstractItemView::indicator:checked {{
    background: {akzent}; border-color: {akzent}; image: url("{haekchen}"); }}
QRadioButton::indicator:checked {{ background: {akzent}; border-color: {akzent}; image: url("{punkt}"); }}
QCheckBox::indicator:focus, QRadioButton::indicator:focus {{ border-color: {text}; }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{
    background: {gesperrt_grund}; border: 2px dashed {gesperrt_linie}; }}
QCheckBox::indicator:checked:disabled, QRadioButton::indicator:checked:disabled {{
    background: {gesperrt_text}; border: 2px solid {gesperrt_text}; }}
QCheckBox:disabled, QRadioButton:disabled {{ color: {gesperrt_text}; }}
QDialog#assistent QRadioButton::indicator {{ border-radius: 13px; }}
QSpinBox, QDateEdit {{ padding-right: 26px; }}
QSpinBox::up-button, QSpinBox::down-button, QDateEdit::up-button, QDateEdit::down-button {{ width: 24px; border: none; background: transparent; }}
QSpinBox::up-arrow, QDateEdit::up-arrow {{ image: url("{pfeil_hoch}"); width: 10px; height: 6px; }}
QSpinBox::down-arrow, QDateEdit::down-arrow {{ image: url("{pfeil_runter}"); width: 10px; height: 6px; }}
QSpinBox::up-arrow:disabled, QSpinBox::down-arrow:disabled,
QDateEdit::up-arrow:disabled, QDateEdit::down-arrow:disabled {{ image: none; }}
QComboBox {{ padding-right: 26px; }}
QComboBox::drop-down {{ border: none; width: 26px; background: transparent; }}
QComboBox::down-arrow {{ image: url("{pfeil_runter}"); width: 10px; height: 6px; }}
"""

# Nur Übersicht und Assistent: was die Vorlagen Main, Fehler und Assistent über die Bausteine hinaus zeigen.
STIL_MANDANT = """
QWidget#mandant_central {{ background: {grund}; }}
QFrame#mandant_manuell_hinweis {{ border-radius: {r_kachel}px; background: {orange_flaeche}; border: 1px solid {orange_rand}; }}
QLabel#mandant_manuell_text {{ font-size: {s_text}px; font-weight: 600; color: {orange}; }}
QFrame#mandant_update {{ border-radius: {r_kachel}px; background: {akzent_flaeche}; border: 1px solid {link}; }}
QLabel#mandant_update_titel {{ font-size: {s_knopf}px; font-weight: 700; color: {akzent_text}; }}
QLabel#mandant_update_text {{ font-size: {s_text}px; }}
QFrame#mandant_neu {{ border-radius: {r_kachel}px; background: {akzent_flaeche}; border: 1px solid {link}; }}
QLabel#mandant_neu_text {{ font-size: {s_text}px; font-weight: 600; color: {akzent_text}; }}
QFrame#mandant_status {{ border-radius: {r_kachel}px; }}
QFrame#mandant_status[zustand="gruen"] {{ background: {gruen_flaeche}; border: 1px solid {gruen_rand}; }}
QFrame#mandant_status[zustand="orange"] {{ background: {orange_flaeche}; border: 1px solid {orange_rand}; }}
QFrame#mandant_status[zustand="rot"] {{ background: {rot_flaeche}; border: 1px solid {rot_rand}; }}
QFrame#mandant_status[zustand="grau"] {{ background: {grau_flaeche}; border: 1px solid {grau_rand}; }}
QLabel#mandant_status_symbol {{ border-radius: 22px; color: {auf_akzent}; font-size: 22px; font-weight: 700; }}
QLabel#mandant_status_symbol[zustand="gruen"] {{ background: {gruen_punkt}; }}
QLabel#mandant_status_symbol[zustand="orange"] {{ background: {orange_punkt}; }}
QLabel#mandant_status_symbol[zustand="rot"] {{ background: {rot_punkt}; }}
QLabel#mandant_status_symbol[zustand="grau"] {{ background: {grau_punkt}; }}
QLabel#mandant_status_titel {{ font-size: {s_gross}px; font-weight: 700; }}
QLabel#mandant_status_titel[zustand="gruen"] {{ color: {gruen}; }}
QLabel#mandant_status_titel[zustand="orange"] {{ color: {orange}; }}
QLabel#mandant_status_titel[zustand="rot"] {{ color: {rot_text}; }}
QLabel#mandant_status_titel[zustand="grau"] {{ color: {text}; }}
QLabel[rolle="status_zeile"] {{ font-size: {s_text}px; }}
QLabel[rolle="status_zeile"][zustand="gruen"] {{ color: {gruen_text2}; }}
QLabel[rolle="status_zeile"][zustand="orange"] {{ color: {orange_text2}; }}
QLabel[rolle="status_zeile"][zustand="rot"] {{ color: {rot_text2}; }}
QLabel[rolle="status_zeile"][zustand="grau"] {{ color: {text2}; }}
QFrame#mandant_was_tun {{ border: none; border-top: 1px solid {rot_trenn}; background: transparent; }}
QPushButton#mandant_run_button {{ font-size: {s_knopf}px; font-weight: 600; min-height: 32px; padding: 8px 24px;
    color: {auf_akzent}; background: {akzent}; border: 2px solid {akzent}; border-radius: {r_hauptknopf}px; }}
QPushButton#mandant_run_button:focus {{ border: 2px solid {text}; }}
QPushButton#mandant_run_button:disabled {{ color: {gesperrt_text}; background: {gesperrt_grund};
    border: 2px dashed {gesperrt_linie}; font-weight: 400; }}
QPushButton#mandant_details_button {{ font-size: {s_klein}px; padding: 5px 11px; }}
QLabel#mandant_details_label {{ font-size: {s_winzig}px; color: {text2}; background: {flaeche}; border: 1px solid {rahmen};
    border-radius: {r_feld}px; padding: 8px; }}
QLabel#mandant_monat, QLabel#mandant_status_text {{ font-size: {s_klein}px; color: {leise}; }}
QLabel[etikett] {{ font-size: {s_klein}px; font-weight: 600; border-radius: 11px; padding: 3px 10px; }}
QLabel[etikett="gruen"] {{ color: {gruen}; background: {gruen_flaeche}; }}
QLabel[etikett="orange"] {{ color: {orange}; background: {orange_flaeche}; }}
QLabel[etikett="rot"] {{ color: {rot_text}; background: {rot_flaeche}; }}
QLabel[etikett="grau"] {{ color: {text2}; background: {grau_flaeche}; }}
QLabel[rolle="zahl"] {{ font-size: 34px; font-weight: 700; color: {zahl}; }}
QLabel[rolle="zahl"][leer="true"] {{ color: {zahl_leer}; }}
QLabel[rolle="zahl_text"] {{ font-size: {s_text}px; color: {text2}; }}
QDialog#assistent {{ background: {grund}; }}
QDialog#assistent QWidget {{ font-size: {s_abschnitt}px; }}
QFrame#assistent_nav {{ background: {flaeche}; border: none; border-right: 1px solid {rahmen}; }}
QDialog#assistent QLabel#assistent_nav_titel {{ font-size: {s_klein}px; font-weight: 600; color: {leise}; }}
QPushButton[rolle="schritt"], QPushButton[rolle="schritt"]:disabled {{ background: transparent;
    border: 2px solid transparent;
    border-radius: {r_feld}px; padding: 0; text-align: left; }}
QPushButton[rolle="schritt"][zustand="jetzt"], QPushButton[rolle="schritt"][zustand="jetzt"]:disabled {{
    background: {akzent_flaeche}; }}
QPushButton[rolle="schritt"]:focus {{ border: 2px solid {link}; }}
QDialog#assistent QLabel[rolle="schritt_text"] {{ font-size: {s_text}px; color: {leise}; }}
QDialog#assistent QLabel[rolle="schritt_text"][zustand="erledigt"] {{ color: {text2}; }}
QDialog#assistent QLabel[rolle="schritt_text"][zustand="jetzt"] {{ color: {akzent_text}; font-weight: 700; }}
QDialog#assistent QLabel[rolle="schritt_punkt"] {{ font-size: {s_winzig}px; font-weight: 700; border-radius: 12px;
    color: {leise}; background: {kommend_punkt}; }}
QDialog#assistent QLabel[rolle="schritt_punkt"][zustand="erledigt"] {{ color: {auf_akzent}; background: {gruen_punkt}; }}
QDialog#assistent QLabel[rolle="schritt_punkt"][zustand="jetzt"] {{ color: {auf_akzent}; background: {akzent}; }}
QDialog#assistent QLabel#assistent_titel {{ font-size: 26px; font-weight: 700; }}
QDialog#assistent QLabel#assistent_schritt {{ font-size: {s_klein}px; color: {leise}; }}
QDialog#assistent QLabel[rolle="hinweis"] {{ font-size: {s_klein}px; color: {leise}; }}
QDialog#assistent QLabel[rolle="feld"] {{ font-size: {s_text}px; font-weight: 600; }}
QDialog#assistent QLineEdit, QDialog#assistent QComboBox, QDialog#assistent QSpinBox {{ min-height: 30px;
    padding: 2px 12px; }}
QDialog#assistent QLineEdit:disabled {{ background: {grund}; }}
QFrame#assistent_fuss {{ background: {flaeche}; border: none; border-top: 1px solid {rahmen}; }}
QDialog#assistent QPushButton {{ min-height: 28px; padding: 6px 17px; }}
QDialog#assistent QPushButton#assistent_next_button {{ padding: 6px 23px; }}
QDialog#assistent QCheckBox::indicator, QDialog#assistent QRadioButton::indicator {{ width: 22px; height: 22px; }}
QDialog#assistent QCheckBox::indicator {{ border-radius: 5px; }}
"""


def stylesheet(name: str = HELL) -> str:
    """Ganzes Stylesheet für ein Schema (hell oder dunkel), mit den Bildpfaden für Häkchen, Punkt und Pfeile."""
    from belegbot.app_icon import resource_root
    bilder = {b: (resource_root() / "assets" / f"{b}.svg").as_posix()
              for b in ("haekchen", "punkt", "pfeil_hoch", "pfeil_runter")}
    return "".join(teil.format(**THEMES[name], **MASSE, **bilder) for teil in (STIL, STIL_MANDANT, STIL_KAESTCHEN))


class _Signale(QObject):
    geaendert = Signal(str)          # aktives Schema („hell“ oder „dunkel“) nach jedem Anwenden


_signale = None
_wahl = HELL
_aktiv = HELL
_beim_anwenden = False


def signale() -> _Signale:
    global _signale
    if _signale is None:
        _signale = _Signale()
    return _signale


def aktiv() -> str:
    """Zuletzt angewandtes Schema: „hell“ oder „dunkel“."""
    return _aktiv


def farben(name: str = "") -> Dict[str, str]:
    return THEMES[name or _aktiv]


def system_dunkel(app=None) -> bool:
    """Windows-Farbmodus: zuerst Qt (styleHints), sonst die Windows-Einstellung „Apps: dunkel“ (nur lesen)."""
    hints = app.styleHints() if app is not None else None
    scheme = hints.colorScheme() if hints is not None and hasattr(hints, "colorScheme") else None
    if scheme == Qt.ColorScheme.Dark:
        return True
    if scheme == Qt.ColorScheme.Light:
        return False
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
        except OSError:
            return False
    return False


def aufloesen(wahl: str, app=None) -> str:
    if wahl == DUNKEL:
        return DUNKEL
    if wahl == SYSTEM:
        return DUNKEL if system_dunkel(app) else HELL
    return HELL


def palette(name: str) -> QPalette:
    """Vollständige Palette passend zum Stylesheet (aktive, inaktive und gesperrte Gruppe)."""
    r, f = QPalette.ColorRole, THEMES[name]
    pal = QPalette()
    for role, farbe in ((r.Window, f["grund"]), (r.WindowText, f["text"]), (r.Base, f["flaeche"]),
                        (r.AlternateBase, f["grund"]), (r.Text, f["text"]), (r.PlaceholderText, f["gesperrt_text"]),
                        (r.Button, f["flaeche"]), (r.ButtonText, f["text"]), (r.BrightText, f["auf_akzent"]),
                        (r.Light, f["flaeche"]), (r.Midlight, f["gesperrt_grund"]), (r.Mid, f["linie"]),
                        (r.Dark, f["gesperrt_text"]), (r.Shadow, f["leise"]),
                        (r.Highlight, f["akzent"]), (r.HighlightedText, f["auf_akzent"]),
                        (r.ToolTipBase, f["flaeche"]), (r.ToolTipText, f["text"]),
                        (r.Link, f["link"]), (r.LinkVisited, f["link"]), (r.Accent, f["akzent"])):
        pal.setColor(role, QColor(farbe))
    gesperrt = QPalette.ColorGroup.Disabled
    for role, farbe in ((r.WindowText, f["gesperrt_text"]), (r.Text, f["gesperrt_text"]),
                        (r.ButtonText, f["gesperrt_text"]), (r.Base, f["grund"]), (r.Button, f["gesperrt_grund"]),
                        (r.Highlight, f["gesperrt_text"])):
        pal.setColor(gesperrt, role, QColor(farbe))
    return pal


def anwenden(app, wahl: str, stylesheet) -> str:
    """Schema auflösen, Farbschema-Hinweis, Fusion, Palette und Stylesheet setzen; gibt „hell“/„dunkel“ zurück."""
    global _wahl, _aktiv, _beim_anwenden
    _wahl = wahl if wahl in (SYSTEM, HELL, DUNKEL) else SYSTEM
    hints = app.styleHints()
    _beim_anwenden = True
    try:
        if _wahl == SYSTEM:
            if hasattr(hints, "unsetColorScheme"):       # ab Qt 6.8: wieder dem System folgen
                hints.unsetColorScheme()
            name = aufloesen(SYSTEM, app)
        else:
            name = aufloesen(_wahl, app)
            if hasattr(hints, "setColorScheme"):
                hints.setColorScheme(Qt.ColorScheme.Dark if name == DUNKEL else Qt.ColorScheme.Light)
    finally:
        _beim_anwenden = False
    if hasattr(hints, "colorSchemeChanged") and not getattr(app, "_belegbot_schema_verbunden", False):
        try:
            hints.colorSchemeChanged.connect(lambda _s: _system_gewechselt(app, stylesheet))
            app._belegbot_schema_verbunden = True
        except (AttributeError, TypeError):
            pass
    _aktiv = name
    app.setStyle("Fusion")
    app.setPalette(palette(name))
    app.setStyleSheet(stylesheet(name))
    signale().geaendert.emit(name)
    return name


def _system_gewechselt(app, stylesheet) -> None:
    """Windows wechselt zwischen hell und dunkel: nur bei „Wie Windows“ nachziehen."""
    if not _beim_anwenden and _wahl == SYSTEM and aufloesen(SYSTEM, app) != _aktiv:
        anwenden(app, SYSTEM, stylesheet)
