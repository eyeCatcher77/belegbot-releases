"""Bausteine aller Fenster (Kopf, Fuß, Kachel, Dialogaufbau, Rückfrage), barrierefreie Steuerelemente (Tastatur,
Screenreader-Namen) und Hilfedialoge. Farben und Maße kommen aus ui/theme.py."""

from __future__ import annotations

import logging
from typing import Callable, List, Optional, Tuple

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QDesktopServices, QFont, QIcon, QPalette, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextListFormat,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QAbstractSpinBox, QComboBox, QDialog, QDialogButtonBox, QFrame, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QStyledItemDelegate,
    QTableWidget, QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget,
)

from belegbot import neuerungen
from belegbot.config import (
    APP_NAME, ERECHNUNG_KONTO, ERECHNUNG_LINK, ERECHNUNG_OHNE, ERECHNUNG_REGISTRIERUNG_URL, ERECHNUNG_WARNUNG,
    ERECHNUNG_WOZU, HAFTUNGSHINWEIS, HERKUNFTSHINWEIS, MARKENHINWEIS, POSTFACH_WARNUNG_TEXT, POSTFACH_WARNUNG_TITEL,
    SPENDEN_KNOPF, SPENDEN_URL, VERSION, WARUM_TEXT, WARUM_TITEL, ZIEL,
)
from belegbot.ui import theme

from belegbot.ui.theme import LUECKE, RAND, RAND_DIALOG, STIL, STIL_KAESTCHEN, STIL_MANDANT, stylesheet  # noqa: F401

logger = logging.getLogger(__name__)
# Farben, Maße und Stilregeln stehen nur in belegbot/ui/theme.py. FARBEN = helles Schema, für Kontrastprüfungen.
FARBEN = theme.THEMES[theme.HELL]
DATENSCHUTZ_TITEL = "Datenschutzerklärung"


def helle_palette() -> QPalette:
    """Vollständige helle Palette passend zum Stylesheet, unabhängig vom Windows-Farbschema (alle Gruppen)."""
    return theme.palette(theme.HELL)


def apply_style(app, farbschema: str = theme.HELL) -> str:
    """Gestaltung für alle Fenster (Fusion, vollständige Palette, Stylesheet) im gewählten Farbschema.

    „hell“/„dunkel“ gelten fest, „system“ folgt Windows (auch beim Wechsel zur Laufzeit). Gibt das aktive Schema zurück.
    """
    if getattr(app, "_belegbot_knopfbreite", None) is None and hasattr(app, "installEventFilter"):
        app._belegbot_knopfbreite = _KnopfBreite()
        app.installEventFilter(app._belegbot_knopfbreite)
        app._belegbot_mausrad = _Mausrad()
        app.installEventFilter(app._belegbot_mausrad)
    return theme.anwenden(app, farbschema, stylesheet)


KNOPF_RESERVE = 24       # px Luft neben dem Text bei 100 %; logische Pixel, Qt skaliert sie mit (2k)


def knopf_mindestbreite(knopf) -> int:
    """Breite, bei der der Text auch fett (Standardknopf, „:default“ im Stylesheet) mit KNOPF_RESERVE Luft in den
    Inhaltsbereich passt. Ursache des Abschneidens im echten Windows: die Breite kam aus der normalen Schrift."""
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QFont, QFontMetricsF
    from PySide6.QtWidgets import QStyle, QStyleOptionButton
    text = knopf.text().replace("&&", "\0").replace("&", "").replace("\0", "&")
    if not text.strip():
        return 0
    schrift = QFont(knopf.font())
    schrift.setWeight(QFont.Weight.DemiBold)
    textbreite = int(QFontMetricsF(schrift).horizontalAdvance(text) + 0.999)
    opt = QStyleOptionButton()
    knopf.initStyleOption(opt)
    opt.rect = QRect(0, 0, 1000, max(knopf.sizeHint().height(), 30))
    inhalt = knopf.style().subElementRect(QStyle.SubElement.SE_PushButtonContents, opt, knopf)
    symbol = knopf.iconSize().width() + 4 if not knopf.icon().isNull() else 0
    return textbreite + KNOPF_RESERVE + (opt.rect.width() - inhalt.width()) + symbol


class _KnopfBreite(QObject):
    """App-weit: jeder QPushButton bekommt seine Mindestbreite, auch nach Text-, Schrift- oder Stilwechsel.

    Nicht bei „Polish“: das kommt hier an, bevor das Stylesheet die Schrift setzt (danach folgt „FontChange“)."""

    _ARTEN = (QEvent.Type.Show, QEvent.Type.FontChange, QEvent.Type.StyleChange, QEvent.Type.Paint)

    def eventFilter(self, obj, event) -> bool:
        if event.type() in self._ARTEN and isinstance(obj, QPushButton):
            if event.type() != QEvent.Type.Paint or obj.property("bb_text") != obj.text():
                knopf_anpassen(obj)
        return False


class _Mausrad(QObject):
    """App-weit (3e): Das Mausrad verstellt nie den Wert eines Auswahl-, Zahlen- oder Datumsfelds, auch nicht mit Fokus.

    „Nicht angenommen“ heißt für Qt: weiter zum Elternfenster, also rollt die Seite darunter. Die aufgeklappte Liste ist
    ein eigenes Fenster und lässt sich weiter mit dem Rad blättern."""

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Type.Wheel and isinstance(obj, (QComboBox, QAbstractSpinBox)):
            event.ignore()
            return True
        return False


def knopf_anpassen(knopf) -> None:
    """Mindestbreite jetzt setzen (z. B. direkt nach setText, wenn das Fenster noch nicht sichtbar ist)."""
    knopf.setProperty("bb_text", knopf.text())
    if knopf.property("bb_min0") is None:
        knopf.setProperty("bb_min0", knopf.minimumWidth())
    knopf.setMinimumWidth(max(int(knopf.property("bb_min0")), knopf_mindestbreite(knopf)))


def klartext_tipp(text: str) -> str:
    """Fremdtext (Betreff, Absender, Dateiname) für setToolTip (2d): Qt deutet Text mit HTML-Elementen sonst als HTML
    und lädt darin genannte Bilder, auch von \\\\server\\freigabe (Windows schickt dabei die Anmeldung mit).
    Beschriftungen mit Fremdtext bekommen stattdessen ``setTextFormat(PlainText)``."""
    import html
    from PySide6.QtGui import Qt as QtText
    return f"<span>{html.escape(text)}</span>" if QtText.mightBeRichText(text) else text      # so entscheidet auch Qt


def link_html(href: str, text: str) -> str:
    """Link mit fester, kontrastreicher Farbe und Unterstreichung (nicht nur Farbe)."""
    return f'<a href="{href}" style="color:{theme.farben()["link"]}; text-decoration: underline;">{text}</a>'


def tipp_kasten(object_name: str, versteckt: bool = True) -> QLabel:
    """Kasten für „💡 Tipp für <Anbieter>: …“ mit Link zur Hilfe des Anbieters; versteckt, bis ein Test scheitert."""
    label = describe(QLabel(""), "Tipp", object_name=object_name)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setOpenExternalLinks(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
    label.setProperty("rolle", "tipp")
    if versteckt:
        label.hide()
    return label


def zeige_tipp(label: QLabel, provider: Optional[str]) -> None:
    """Tipp zum Anbieter zeigen (provider=None: ausblenden)."""
    if provider is None:
        label.clear()
        label.hide()
        return
    import html
    from belegbot.mail import autodetect
    text, url = autodetect.tipp(provider)
    name = autodetect.ANZEIGENAME.get(provider, provider)
    link = f"<br>{link_html(url, f'Hilfe von {name} öffnen')}" if url else ""
    label.setText(html.escape(text) + link)
    label.setAccessibleDescription(text + (f" Hilfe: {url}" if url else ""))
    label.show()


def erechnung_hinweis(object_name: str) -> QLabel:
    """Wozu das E-Rechnungspostfach dient, mit hervorgehobener Warnung und Link zur Registrierung (nur auf Klick)."""
    label = tipp_kasten(object_name, versteckt=False)
    label.setText(f'{ERECHNUNG_WOZU}<br><b style="color:{theme.farben()["orange"]};">⚠ {ERECHNUNG_WARNUNG}</b><br>'
                  f"{ERECHNUNG_OHNE}<br>{link_html(ERECHNUNG_REGISTRIERUNG_URL, ERECHNUNG_LINK)}<br>{ERECHNUNG_KONTO}")
    describe(label, "Hinweis zum E-Rechnungspostfach",
             f"{ERECHNUNG_WOZU} {ERECHNUNG_WARNUNG} {ERECHNUNG_OHNE} {ERECHNUNG_LINK}: {ERECHNUNG_REGISTRIERUNG_URL} "
             f"{ERECHNUNG_KONTO}", object_name=object_name)
    return label


def postfach_warnung(object_name: str) -> QLabel:
    """Warnkasten „kein privates Postfach“ (2y), überall über dem Feld für die Postfach-Adresse."""
    label = describe(QLabel(f"<b>⚠ {POSTFACH_WARNUNG_TITEL}</b><br>{POSTFACH_WARNUNG_TEXT}"), POSTFACH_WARNUNG_TITEL,
                     POSTFACH_WARNUNG_TEXT, object_name=object_name)
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setWordWrap(True)
    return rolle(label, "warnung")


def kontrast(vorne: str, hinten: str) -> float:
    """Kontrastverhältnis nach WCAG 2.x für zwei Farben in der Form #RRGGBB."""
    def leuchtdichte(farbe: str) -> float:
        kanaele = [int(farbe[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in kanaele]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    hell, dunkel = sorted((leuchtdichte(vorne), leuchtdichte(hinten)), reverse=True)
    return (hell + 0.05) / (dunkel + 0.05)


def intro_satz() -> str:
    return f"Sendet Ihre Rechnungs-Mails automatisch an {ZIEL}."


def describe(widget, name: str, description: str = "", tooltip: str = "", object_name: str = ""):
    """Screenreader-Name, Beschreibung, Tooltip und Objektname in einem Aufruf."""
    widget.setAccessibleName(name)
    if description:
        widget.setAccessibleDescription(description)
    if tooltip:
        widget.setToolTip(tooltip)
    if object_name:
        widget.setObjectName(object_name)
    return widget


# ---------- Bausteine (2n): Übersicht, Einstellungen und alle Dialoge benutzen dieselben ----------
def rolle(widget, name: str):
    """Rolle für das Stylesheet setzen (theme.STIL), z. B. „abschnitt“, „hinweis“, „detail“."""
    widget.setProperty("rolle", name)
    return widget


def art(knopf, name: str):
    """Knopfart: „haupt“ (blau, höchstens einer je Seite), „ruhig“ (Umriss), „gefahr“ (Löschen, zurückhaltend)."""
    knopf.setProperty("art", name)
    neu_zeichnen(knopf)
    return knopf


def neu_zeichnen(widget) -> None:
    """Stylesheet neu anwenden: Qt wertet geänderte Eigenschaften nach dem ersten Zeichnen nicht von selbst aus."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def knopf_arten(fenster, haupt=None) -> None:
    """Im ganzen Fenster bleibt genau ``haupt`` blau; alle Knöpfe ohne eigene Art sind Umrissknöpfe. Nur Aussehen: die
    Eingabetaste wirkt weiter wie von Qt vorgesehen."""
    for knopf in fenster.findChildren(QPushButton):
        if knopf is haupt:
            art(knopf, "haupt")
        elif not knopf.property("art") and not knopf.property("rolle"):
            art(knopf, "ruhig")


def abschnitt(text: str, name: str = "", object_name: str = "") -> QLabel:
    """Abschnittsüberschrift, z. B. „IHRE FIRMEN“."""
    label = rolle(describe(QLabel(text), name or text, object_name=object_name), "abschnitt")
    schrift = label.font()
    schrift.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 102)
    label.setFont(schrift)
    return label


def svg_icon(name: str, farbe: str = "text") -> QIcon:
    return QIcon(svg_pixmap(name, theme.farben()[farbe], 18))


def logo(groesse: int = 40, object_name: str = "kopf_logo") -> QLabel:
    """App-Symbol im Kopf: weißer Beleg auf Akzentblau."""
    label = rolle(QLabel(), "logo")
    label.setObjectName(object_name)
    label.setFixedSize(groesse, groesse)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setPixmap(svg_pixmap("beleg.svg", theme.farben()["auf_akzent"], int(groesse * 0.55)))
    label.setAccessibleName("")
    return label


def kopfzeile(titel: str, untertitel: str = "", prefix: str = "kopf", beschreibung: str = "", klein: bool = False):
    """Kopf wie im Hauptfenster: Symbol, Titel, Untertitel. Rückgabe: (Kopf, Reihe für die Knöpfe rechts)."""
    kopf = rolle(QWidget(), "kopf")
    kopf.setObjectName(f"{prefix}_kopf" if prefix != "kopf" else "kopf")
    kopf.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    reihe = QHBoxLayout(kopf)
    rand, hoch = (RAND_DIALOG, 12) if klein else (RAND, 20)
    reihe.setContentsMargins(rand, hoch, rand, hoch)
    reihe.setSpacing(12)
    reihe.addWidget(logo(32 if klein else 40, f"{prefix}_logo"), 0, Qt.AlignmentFlag.AlignVCenter)
    texte = QVBoxLayout()
    texte.setSpacing(0)
    oben = rolle(describe(QLabel(titel), titel, object_name=f"{prefix}_title"), "kopf_titel")
    oben.setTextFormat(Qt.TextFormat.PlainText)
    oben.setWordWrap(klein)
    oben.setProperty("klein", "true" if klein else "false")
    texte.addWidget(oben)
    if untertitel:
        unten = rolle(describe(QLabel(untertitel), beschreibung or untertitel, untertitel,
                               object_name=f"{prefix}_intro"), "kopf_text")
        unten.setWordWrap(True)
        unten.setTextFormat(Qt.TextFormat.PlainText)
        texte.addWidget(unten)
    reihe.addLayout(texte, 1)
    return kopf, reihe


def fusszeile(object_name: str, fuss=None):
    """Fuß wie im Hauptfenster (``fuss``: vorhandenes Widget dafür nehmen). Rückgabe: (Fuß, Reihe)."""
    fuss = rolle(fuss if fuss is not None else QWidget(), "fuss")
    fuss.setObjectName(object_name)
    fuss.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    reihe = QHBoxLayout(fuss)
    reihe.setContentsMargins(RAND, 12, RAND, 12)
    return fuss, reihe


def link_label(text_html: str, name: str, beschreibung: str, object_name: str, handler: Callable) -> QLabel:
    """Text mit Link, per Maus und Tastatur bedienbar."""
    label = describe(QLabel(text_html), name, beschreibung, object_name=object_name)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse
                                  | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
    label.linkActivated.connect(lambda _link: handler())
    return label


def version_label(object_name: str) -> QLabel:
    return describe(QLabel(f"Version {VERSION} · kostenlos und ohne Gewähr"), "Version", object_name=object_name)


class _InhaltScroll(QScrollArea):
    """Scrollt nur senkrecht und wird nie schmaler als sein Inhalt (sonst fehlte rechts der Rand)."""

    def minimumSizeHint(self) -> QSize:
        breite = self.widget().minimumSizeHint().width() if self.widget() is not None else 0
        return QSize(breite + 14, 160)                 # 14 = Rollbalken


def dialog_aufbau(dialog, titel: str = "", untertitel: str = "", rollbar: bool = False):
    """Jeder Dialog: Kopf mit Titel, Inhalt mit festem Rand, Fuß für die Knöpfe. ``rollbar``: der Inhalt scrollt, statt
    bei kleinem Bildschirm zusammengedrückt zu werden. Rückgabe: (Layout des Inhalts, Reihe im Fuß)."""
    aussen = QVBoxLayout(dialog)
    aussen.setContentsMargins(0, 0, 0, 0)
    aussen.setSpacing(0)
    aussen.addWidget(kopfzeile(titel or dialog.windowTitle(), untertitel, "dialog", klein=True)[0])
    mitte = QWidget()
    mitte.setObjectName("dialog_inhalt")
    inhalt = QVBoxLayout(mitte)
    inhalt.setContentsMargins(RAND_DIALOG, 16, RAND_DIALOG, 16)
    inhalt.setSpacing(10)
    if rollbar:
        scroll = describe(_InhaltScroll(), "Inhalt", object_name="dialog_scroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(mitte)
        aussen.addWidget(scroll, 1)
    else:
        aussen.addWidget(mitte, 1)
    fuss = rolle(QWidget(), "dialog_fuss")
    fuss.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    reihe = QHBoxLayout(fuss)
    reihe.setContentsMargins(RAND_DIALOG, 12, RAND_DIALOG, 12)
    reihe.setSpacing(8)
    aussen.addWidget(fuss)
    return inhalt, reihe


class DialogMeldung(QLabel):
    """Meldung direkt über dem Fuß eines Dialogs: auch bei gescrolltem Inhalt sichtbar, leer ohne Platzbedarf."""

    def __init__(self, dialog, name: str, object_name: str):
        super().__init__("")
        rolle(describe(self, name, object_name=object_name), "dialog_meldung")
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.PlainText)           # kann Antworttext eines Servers enthalten
        self.hide()
        dialog.layout().insertWidget(dialog.layout().count() - 1, self)

    def setText(self, text: str) -> None:  # noqa: N802 – Qt-Name
        super().setText(text)
        self.setVisible(bool(text))


def box_gestalten(box: QMessageBox, gefahr=None) -> QMessageBox:
    """Meldungen und Rückfragen: gleicher Rand, nur der Standardknopf blau; ``gefahr`` = zurückhaltender Löschknopf."""
    box.layout().setContentsMargins(RAND_DIALOG, 20, RAND_DIALOG, 16)
    for knopf in box.buttons():
        art(knopf, "gefahr" if knopf is gefahr else "haupt" if knopf is box.defaultButton() or len(box.buttons()) == 1
            else "ruhig")
    return box


def rueckfrage_box(parent, titel: str, text: str, gefahr: bool = True) -> QMessageBox:
    """Ja/Nein-Rückfrage mit deutschen Knöpfen; Eingabetaste = Ja, Esc = Nein (wie bisher)."""
    box = QMessageBox(QMessageBox.Icon.Question, titel, text, parent=parent)
    describe(box, "Rückfrage", text, object_name="rueckfrage")
    box.btn_ja = describe(box.addButton("&Ja", QMessageBox.ButtonRole.YesRole), "Ja", object_name="rueckfrage_ja_button")
    nein = describe(box.addButton("&Nein", QMessageBox.ButtonRole.NoRole), "Nein", object_name="rueckfrage_nein_button")
    box.setDefaultButton(box.btn_ja)
    box.setEscapeButton(nein)
    return box_gestalten(box, box.btn_ja if gefahr else None)


def hinweis_zeigen(parent, titel: str, text: str) -> None:
    box = QMessageBox(QMessageBox.Icon.Information, titel, text, parent=parent)
    describe(box, titel, text, object_name="hinweis_meldung")
    box.addButton("OK", QMessageBox.ButtonRole.AcceptRole)
    box_gestalten(box).exec()


class _NurKachel(QStyledItemDelegate):
    """Zeichnet nichts: den Eintrag zeigt die Kachel darüber, sein Text bleibt für Screenreader."""

    def paint(self, painter, option, index) -> None:
        pass


class AccessibleTable(QTableWidget):
    """Tabelle: Enter = Aktion (z. B. Vorschau), Leertaste = Häkchen in Spalte 0 umschalten."""

    def __init__(self, rows: int = 0, columns: int = 0, parent=None,
                 on_activate: Optional[Callable[[int], None]] = None):
        super().__init__(rows, columns, parent)
        self.on_activate = on_activate

    def keyPressEvent(self, event):
        row = self.currentRow()
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and row >= 0 and self.on_activate:
            self.on_activate(row)
            event.accept()
            return
        if event.key() == Qt.Key.Key_Space and row >= 0:
            item = self.item(row, 0)
            if item is not None and item.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                item.setCheckState(Qt.CheckState.Unchecked if item.checkState() == Qt.CheckState.Checked
                                   else Qt.CheckState.Checked)
                event.accept()
                return
        super().keyPressEvent(event)


class AccessibleListWidget(QListWidget):
    """Liste: Enter = Bearbeiten, Entf/Rücktaste = Löschen."""

    def __init__(self, on_edit_callback=None, on_delete_callback=None, parent=None):
        super().__init__(parent)
        self.on_edit_callback = on_edit_callback
        self.on_delete_callback = on_delete_callback

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            item = self.currentItem()
            if item and self.on_edit_callback:
                self.on_edit_callback(item)
                event.accept()
                return
        elif event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            if self.on_delete_callback:
                self.on_delete_callback()
                event.accept()
                return
        super().keyPressEvent(event)


class KachelListe(AccessibleListWidget):
    """Liste, deren Einträge als Kacheln erscheinen (2n). Auswahl, Tastatur und Eintragstext wie bei jeder Liste; die
    Höhe folgt dem Inhalt, damit keine leere Fläche stehen bleibt. ``leer`` ist der Text ohne Einträge."""

    def __init__(self, on_edit_callback=None, on_delete_callback=None, parent=None):
        super().__init__(on_edit_callback, on_delete_callback, parent)
        rolle(self, "kacheln")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setItemDelegate(_NurKachel(self))
        self.leer = rolle(QLabel("Noch keine Einträge"), "hinweis")
        self.currentItemChanged.connect(lambda *_: self._markieren())

    def eintrag(self, text: str, key: str, titel: str, detail: str = "", bearbeiten: str = "") -> None:
        """Kachel mit Titel, Einzelheiten und – mit ``bearbeiten`` = Name für Screenreader – einem Link rechts."""
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, key)
        self.addItem(item)
        huelle = QWidget()
        aussen = QVBoxLayout(huelle)
        aussen.setContentsMargins(0, 0, 0, 10)
        kachel = rolle(QFrame(), "kachel")
        kachel.setObjectName("kachel")
        zeile = QHBoxLayout(kachel)
        zeile.setContentsMargins(18, 12, 18, 12)
        zeile.setSpacing(12)
        texte = QVBoxLayout()
        texte.setSpacing(2)
        for inhalt, art_text in ((titel, "firma_name"), (detail, "detail")):
            if inhalt:
                label = rolle(QLabel(inhalt), art_text)
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setWordWrap(True)
                texte.addWidget(label)
        zeile.addLayout(texte, 1)
        if bearbeiten and self.on_edit_callback:
            def oeffnen(eintrag=item) -> None:
                self.setCurrentItem(eintrag)        # danach wird neu gefüllt: erst den Klick zu Ende bringen
                QTimer.singleShot(0, lambda: self.on_edit_callback(eintrag))
            link = link_label(link_html("bearbeiten", "Bearbeiten"), f"{bearbeiten} bearbeiten", "",
                              "kachel_bearbeiten", oeffnen)
            zeile.addWidget(rolle(link, "kachel_link"), 0, Qt.AlignmentFlag.AlignVCenter)
        aussen.addWidget(kachel)
        self.setItemWidget(item, huelle)

    def anpassen(self) -> None:
        """Höhen der Kacheln zur Breite (Text bricht um) und Höhe der Liste zum Inhalt."""
        breite, summe = self.viewport().width(), 0
        for i in range(self.count()):
            item = self.item(i)
            huelle = self.itemWidget(item)
            if huelle is None:
                continue
            for teil in huelle.findChildren(QWidget):
                teil.ensurePolished()
            hoehe = max(huelle.layout().totalHeightForWidth(breite), huelle.layout().totalMinimumSize().height())
            if item.sizeHint() != QSize(1, hoehe):
                item.setSizeHint(QSize(1, hoehe))       # Breite gibt die Liste vor
            summe += hoehe
        self.setMinimumHeight(min(summe, 70))
        self.setMaximumHeight(summe + 2)
        self.setVisible(self.count() > 0)
        self.leer.setVisible(self.count() == 0)
        self._markieren()

    def _markieren(self) -> None:
        for i in range(self.count()):
            huelle = self.itemWidget(self.item(i))
            kachel = huelle.findChild(QFrame, "kachel") if huelle is not None else None
            if kachel is None:
                continue
            wahl = "nein" if i != self.currentRow() else "fokus" if self.hasFocus() else "ja"
            if kachel.property("wahl") != wahl:
                kachel.setProperty("wahl", wahl)
                neu_zeichnen(kachel)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.anpassen()
            self.scheduleDelayedItemsLayout()       # sonst behalten Kacheln die alte Breite, „Bearbeiten“ fehlt

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self._markieren()

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self._markieren()


class _EscapeDialog(QDialog):
    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)

    def _close_box(self, layout, object_name: str) -> None:
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.rejected.connect(self.reject)
        self.close_btn = box.button(QDialogButtonBox.StandardButton.Close)
        self.close_btn.setText("Schließen")
        describe(self.close_btn, "Dialog schließen", object_name=object_name)
        self.close_btn.setFocus()
        layout.addWidget(box)


class ShortcutsDialog(_EscapeDialog):
    """Übersicht aller Tastaturkürzel."""

    def __init__(self, shortcuts: List[Tuple[str, str, str]], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Tastaturkürzel und Hilfe")
        describe(self, "Tastaturkürzel und Hilfe", "Übersicht aller Tastenkombinationen.",
                 object_name="shortcuts_help_dialog")
        self.setMinimumSize(600, 420)
        layout, fuss = dialog_aufbau(self)
        self.table = QTableWidget(len(shortcuts), 3, self)
        self.table.setObjectName("shortcuts_table")
        self.table.setHorizontalHeaderLabels(["Tastenkombination", "Aktion", "Bereich"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        describe(self.table, "Tabelle aller Tastaturkürzel", "Alle Funktionen sind per Tastatur bedienbar.")
        for row, values in enumerate(shortcuts):
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                self.table.setItem(row, col, item)
        self.table.resizeColumnToContents(0)
        self.table.resizeColumnToContents(2)
        layout.addWidget(self.table)
        self._close_box(fuss, "shortcuts_dialog_close_button")
        knopf_arten(self, self.close_btn)
        fenstergroesse(self, 760, 520)


class DatenschutzDialog(_EscapeDialog):
    """Zeigt die mitgelieferte DATENSCHUTZ.md, unverändert und nur von der Platte; Verweise darin sind nicht klickbar."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        from belegbot import app_icon
        self.setWindowTitle(DATENSCHUTZ_TITEL)
        describe(self, DATENSCHUTZ_TITEL, "Text der Datei DATENSCHUTZ.md.", object_name="datenschutz_dialog")
        layout, fuss = dialog_aufbau(self)
        self.text = describe(QTextBrowser(), DATENSCHUTZ_TITEL, object_name="datenschutz_text")
        self.text.setOpenLinks(False)
        try:
            self.text.setMarkdown((app_icon.resource_root() / "DATENSCHUTZ.md").read_text(encoding="utf-8"))
        except OSError:
            self.text.setPlainText("Die Datei DATENSCHUTZ.md fehlt. Bitte installieren Sie BelegBot neu.")
        layout.addWidget(self.text)
        self._close_box(fuss, "datenschutz_dialog_close_button")
        knopf_arten(self, self.close_btn)
        fenstergroesse(self, 760, 640)


class NeuerungenDialog(_EscapeDialog):
    """„Was ist neu?“ (2w): alle Versionen aus der mitgelieferten Datei. ``insertText`` zeigt Markup nur als Text."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle(neuerungen.TITEL)
        describe(self, neuerungen.TITEL, "Neuerungen je Version, die neueste zuerst.", object_name="neuerungen_dialog")
        layout, fuss = dialog_aufbau(self)
        self.text = describe(QTextBrowser(), neuerungen.TITEL, object_name="neuerungen_text")
        self.text.setOpenLinks(False)
        try:
            self._fuellen(neuerungen.laden())
        except (OSError, ValueError) as exc:
            logger.warning("Neuerungen nicht lesbar: %s", exc)
            self.text.setPlainText(neuerungen.NICHT_LESBAR)
        layout.addWidget(self.text)
        self._close_box(fuss, "neuerungen_dialog_close_button")
        knopf_arten(self, self.close_btn)
        fenstergroesse(self, 640, 480)

    def _fuellen(self, liste) -> None:
        titel, fett = QTextBlockFormat(), QTextCharFormat()
        titel.setHeadingLevel(2)
        titel.setTopMargin(LUECKE)
        titel.setBottomMargin(LUECKE / 2)
        fett.setFontWeight(QFont.Weight.Bold)
        zeiger = self.text.textCursor()
        for i, neuerung in enumerate(liste):
            if i:
                zeiger.insertBlock()
            zeiger.setBlockFormat(titel)                # beendet auch die Aufzählung der Version davor
            zeiger.insertText(neuerung.titel(), fett)
            zeiger.insertBlock(QTextBlockFormat(), QTextCharFormat())
            zeiger.createList(QTextListFormat.Style.ListDisc)
            zeiger.insertText("\n".join(neuerung.saetze))
        self.text.moveCursor(QTextCursor.MoveOperation.Start)


class AboutDialog(_EscapeDialog):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        title = f"Über {APP_NAME}"
        self.setWindowTitle(title)
        describe(self, title, "Version, Lizenz, Datenschutz und Haftungshinweis.", object_name="about_dialog")
        self.setMinimumWidth(520)
        layout, fuss = dialog_aufbau(self, f"{APP_NAME} {VERSION}", intro_satz()[:-1] + " (Upload Mail).")
        self.findChild(QLabel, "dialog_title").setObjectName("about_dialog_title_label")
        self.findChild(QLabel, "dialog_intro").setObjectName("about_intro_label")
        inhalt = QWidget()
        bereiche = QVBoxLayout(inhalt)
        bereiche.setContentsMargins(0, 0, 0, 0)
        scroll = describe(QScrollArea(), "Angaben zu BelegBot", object_name="about_dialog_scroll")
        scroll.setWidgetResizable(True)        # kleiner Bildschirm: der Inhalt scrollt, statt abgeschnitten zu werden
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(inhalt)
        layout.addWidget(scroll, 1)
        group = QGroupBox("Lizenz und Datenschutz")
        group.setObjectName("about_dialog_info_group")
        info = QVBoxLayout(group)
        for object_name, text in (
            ("about_license_label", "<b>Lizenz:</b> MIT. © 2026 Stefan Diller. Beruht auf UniversalInvoiceMail von Lukas Geiger. "
                                    "Enthält Qt 6 und PySide6 (LGPL 3) sowie weitere freie Pakete; Texte und "
                                    "Quellen: Ordner „_internal\\lizenzen“ und Datei NOTICE."),
            ("about_egress_label", "<b>Datenschutz:</b> Alles bleibt auf diesem Rechner. BelegBot sendet nur an "
                                   "die eingerichteten Zieladressen, ohne Telemetrie. Einmal am Tag fragt BelegBot bei "
                                   "GitHub nach der neuesten Versionsnummer; das lässt sich in den Einstellungen "
                                   "(Reiter „Betrieb“) abschalten."),
            ("about_a11y_label", "<b>Barrierefreiheit:</b> Alle Funktionen sind per Tastatur bedienbar."),
            ("about_herkunft_label", HERKUNFTSHINWEIS),
            ("about_marke_label", MARKENHINWEIS),
        ):
            label = QLabel(text)
            label.setObjectName(object_name)
            label.setWordWrap(True)
            info.addWidget(label)
        knopf = describe(QPushButton(DATENSCHUTZ_TITEL), DATENSCHUTZ_TITEL, "Zeigt die mitgelieferte Datei an.",
                         object_name="about_datenschutz_button")
        knopf.setAutoDefault(False)
        knopf.clicked.connect(lambda: DatenschutzDialog(self).exec())
        neu = describe(QPushButton(neuerungen.TITEL), neuerungen.TITEL, "Zeigt die Neuerungen je Version, ohne Internet.",
                       object_name="about_neuerungen_button")
        neu.setAutoDefault(False)
        neu.clicked.connect(lambda: NeuerungenDialog(self).exec())
        reihe = QHBoxLayout()
        reihe.addWidget(neu)
        reihe.addWidget(knopf)
        reihe.addStretch()
        info.addLayout(reihe)
        bereiche.addWidget(group)
        haftung = QGroupBox("Haftungshinweis")
        haftung.setObjectName("about_dialog_haftung_group")
        haftung_layout = QVBoxLayout(haftung)
        self.lbl_haftung = describe(QLabel(HAFTUNGSHINWEIS), "Haftungshinweis", HAFTUNGSHINWEIS,
                                    object_name="about_warranty_label")
        self.lbl_haftung.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_haftung.setWordWrap(True)
        haftung_layout.addWidget(self.lbl_haftung)
        bereiche.addWidget(haftung)
        warum = QGroupBox(WARUM_TITEL)
        warum.setObjectName("about_dialog_warum_group")
        warum_layout = QVBoxLayout(warum)
        self.lbl_warum = describe(QLabel(WARUM_TEXT), WARUM_TITEL, WARUM_TEXT, object_name="about_warum_label")
        self.lbl_warum.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_warum.setWordWrap(True)
        warum_layout.addWidget(self.lbl_warum)
        self.btn_spende = describe(QPushButton(SPENDEN_KNOPF), SPENDEN_KNOPF, "Öffnet PayPal im Browser.",
                                   object_name="about_spende_button")
        self.btn_spende.setAutoDefault(False)      # Eingabetaste im Dialog öffnet nie von selbst den Browser
        self.btn_spende.clicked.connect(self._spende_oeffnen)
        warum_layout.addWidget(self.btn_spende, 0, Qt.AlignmentFlag.AlignLeft)
        bereiche.addWidget(warum)
        self._close_box(fuss, "about_dialog_close_button")
        knopf_arten(self, self.close_btn)
        # So hoch wie der umbrochene Text: Qt selbst öffnet höchstens auf zwei Drittel der Bildschirmhöhe.
        for teil in self.findChildren(QWidget):
            teil.ensurePolished()              # Schriftgröße aus dem Stylesheet, vor dem Messen
        breite, rand = 740, layout.contentsMargins()
        hoehe = (self.layout().totalHeightForWidth(breite) - scroll.sizeHint().height()
                 + bereiche.totalHeightForWidth(breite - rand.left() - rand.right()))
        fenstergroesse(self, breite, hoehe)

    def _spende_oeffnen(self) -> None:
        """Nur auf Klick und nur diese feste Adresse, im Standardbrowser."""
        QDesktopServices.openUrl(QUrl(SPENDEN_URL))


def svg_pixmap(name: str, farbe: str, groesse: int, dpr: float = 2.0):
    """SVG aus assets/ in einer Theme-Farbe zeichnen (die Platzhalter theme.SVG_FARBEN im Bild werden ersetzt)."""
    from PySide6.QtCore import QByteArray, QRectF, Qt as _Qt
    from PySide6.QtGui import QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer
    from belegbot.app_icon import resource_root
    data = (resource_root() / "assets" / name).read_text(encoding="utf-8")
    for platzhalter in theme.SVG_FARBEN:
        data = data.replace(platzhalter, farbe)
    pixmap = QPixmap(int(groesse * dpr), int(groesse * dpr))
    pixmap.fill(_Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(data.encode("utf-8"))).render(painter, QRectF(0, 0, pixmap.width(), pixmap.height()))
    painter.end()
    pixmap.setDevicePixelRatio(dpr)
    return pixmap


def fenstergroesse(widget, breite: int, hoehe: int) -> None:
    """Startgröße höchstens so groß wie der freie Bildschirm (125/150 % Skalierung: weniger logische Pixel)."""
    from PySide6.QtWidgets import QApplication
    screen = widget.screen() or QApplication.primaryScreen()
    if screen is not None:
        frei = screen.availableGeometry()
        breite, hoehe = min(breite, max(frei.width() - 40, 320)), min(hoehe, max(frei.height() - 60, 320))
    widget.resize(breite, hoehe)
