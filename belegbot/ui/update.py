"""Update-Hinweis in der Oberfläche (Stufe 2o): tägliche Suche im Hintergrund, Banner, Download, Rückfrage, Start.

Netz, Prüfungen und der gemerkte Stand stehen in ``belegbot.update``. Hier wird nichts installiert, ohne dass der
Nutzer den Download angeklickt **und** danach die Rückfrage bejaht hat.
"""

from __future__ import annotations

import logging
import threading
from typing import Callable, Optional

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFrame, QGroupBox, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout,
)

from belegbot import betrieb, paket, update
from belegbot import config as cfg
from belegbot.store import load_config
from belegbot.ui.widgets import art, describe, dialog_aufbau, hinweis_zeigen, rueckfrage_box

logger = logging.getLogger(__name__)

ERSTE_SUCHE = 60_000              # ms nach dem Start: erst die Oberfläche, dann das Netz
NACHSEHEN = 10 * 60_000           # ms: so oft wird geprüft, ob die 24 Stunden um sind (ohne Netzzugriff)
TITEL = f"{cfg.APP_NAME} – Update"
ABRUF_LAEUFT = "Gerade läuft ein Abruf. Bitte versuchen Sie es in ein paar Minuten noch einmal."
FRAGE = "BelegBot wird beendet und die neue Version installiert. Fortfahren?"
FRAGE_ZUSATZ = "Ihre Einstellungen und Kennwörter bleiben erhalten. Danach startet BelegBot wieder."
KNOPF_LADEN, KNOPF_SPAETER = "Herunterladen und installieren", "Später"
SCHALTER, KNOPF_SUCHEN = "Einmal am Tag nach &Updates suchen", "&Jetzt nach Updates suchen"
SCHALTER_ERKLAERUNG = ("BelegBot ruft dafür nur eine kleine Datei mit der neuesten Versionsnummer bei GitHub ab. "
                       "Installiert wird nie ohne Ihre Zustimmung.")
NICHT_EINGERICHTET = ("BelegBot sucht in dieser Version noch nicht selbst nach Updates: Der Prüfschlüssel fehlt noch, an dem "
                      "BelegBot echte Updates erkennt. Neue Versionen installieren Sie bis dahin bitte von Hand.")
SUCHE_NEUESTE = "Die neueste Version wird gesucht …"
SUCHE_FEHLER = "Die Suche hat gerade nicht geklappt. Bitte versuchen Sie es später noch einmal."
DOWNLOAD_FEHLER = "Der Download hat gerade nicht geklappt. Bitte versuchen Sie es später noch einmal."


def verfuegbar_text(version: str) -> str:
    return f"Version {version} ist verfügbar"


def abruf_laeuft(fenster=None) -> bool:
    """Abruf oder Versand im Hauptfenster, in den Einstellungen oder in einem anderen BelegBot-Prozess."""
    arbeiter = [getattr(f, "worker", None) for f in (fenster, getattr(fenster, "setup_window", None))]
    return any(w is not None and w.isRunning() for w in arbeiter) or betrieb.lauf_aktiv()


_laufend: set = set()


class Hintergrund(QObject):
    """Eine Funktion im Daemon-Thread: hält das Programmende nicht auf, wenn das Netz hängt. Ergebnis und Fehler
    kommen im Hauptthread an; schließt sich das Fenster vorher, verfallen sie."""
    fertig = Signal(object, object)         # Ergebnis, Fehler (None = keiner)
    fortschritt = Signal(int)
    gefunden = Signal(object)               # Angebot, das jetzt geladen wird
    _da = Signal(object, object)

    def __init__(self, func: Callable[["Hintergrund"], object]):
        super().__init__()
        self.func = func
        self._da.connect(self._ausliefern)

    def starten(self) -> None:
        _laufend.add(self)                  # lebt bis zum Ergebnis, auch wenn der Auslöser schon weg ist
        threading.Thread(target=self._lauf, name="belegbot-update", daemon=True).start()

    def _lauf(self) -> None:
        ergebnis = fehler = None
        try:
            ergebnis = self.func(self)
        except update.UpdateFehler as exc:
            fehler = exc                    # steht schon im Protokoll
        except Exception as exc:  # noqa: BLE001 – eine Update-Suche darf BelegBot nie stören
            logger.exception("Update-Suche oder Download unerwartet abgebrochen")
            fehler = exc
        try:
            self._da.emit(ergebnis, fehler)
        except RuntimeError:                # Programm endet gerade
            pass

    def _ausliefern(self, ergebnis, fehler) -> None:
        _laufend.discard(self)
        self.fertig.emit(ergebnis, fehler)


class UpdateSteuerung(QObject):
    """Sucht höchstens einmal je 24 Stunden, nie während eines Abrufs; Fehler stehen nur im Protokoll."""

    def __init__(self, fenster):
        super().__init__(fenster)
        self.fenster = fenster
        self.suche: Optional[Hintergrund] = None
        self.timer = QTimer(self)
        self.timer.setObjectName("update_takt")
        self.timer.timeout.connect(self.takt)

    def starten(self) -> None:
        QTimer.singleShot(ERSTE_SUCHE, self.takt)
        self.timer.start(NACHSEHEN)

    def takt(self) -> bool:
        """True, wenn jetzt gesucht wird."""
        if (self.suche is not None or not update.eingerichtet() or not load_config(self.fenster.config_path).settings.update_suchen
                or abruf_laeuft(self.fenster) or not update.faellig()):
            return False
        self.suche = Hintergrund(lambda _h: update.suchen())
        self.suche.fertig.connect(self._fertig)
        self.suche.starten()
        return True

    def _fertig(self, _angebot, _fehler) -> None:
        self.suche = None
        self.fenster.update_banner_erneuern()


# ---------- Banner auf der Übersicht ----------
def banner_bauen(fenster, angebot: update.Angebot) -> QFrame:
    frame = describe(QFrame(), f"{verfuegbar_text(angebot.version)}. {angebot.hinweis}", object_name="mandant_update")
    texte = QVBoxLayout(frame)                  # Knöpfe unter dem Text: passt auch ins schmalste Fenster
    texte.setContentsMargins(20, 14, 20, 14)
    texte.setSpacing(2)
    for text, name in ((verfuegbar_text(angebot.version), "mandant_update_titel"),
                       (angebot.hinweis, "mandant_update_text")):
        if text:
            label = describe(QLabel(text), text, object_name=name)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            texte.addWidget(label)
    texte.addSpacing(8)
    reihe = QHBoxLayout()
    reihe.setSpacing(12)
    texte.addLayout(reihe)
    fenster.btn_update_laden = describe(QPushButton(KNOPF_LADEN), KNOPF_LADEN,
                                        "Lädt die neue Version und prüft sie. Installiert wird erst nach einer Rückfrage.",
                                        object_name="mandant_update_laden")
    fenster.btn_update_spaeter = describe(QPushButton(KNOPF_SPAETER), KNOPF_SPAETER,
                                          "Blendet den Hinweis bis zur nächsten neuen Version aus.",
                                          object_name="mandant_update_spaeter")
    for knopf in (fenster.btn_update_laden, fenster.btn_update_spaeter):
        art(knopf, "ruhig").setAutoDefault(False)          # blau bleibt nur „Jetzt senden“
        reihe.addWidget(knopf)
    reihe.addStretch()
    fenster.btn_update_laden.clicked.connect(lambda: laden_und_installieren(fenster, angebot))
    fenster.btn_update_spaeter.clicked.connect(lambda: _spaeter(fenster, angebot))
    return frame


def _spaeter(fenster, angebot: update.Angebot) -> None:
    update.spaeter(angebot.version)
    fenster.update_banner_erneuern()


# ---------- Herunterladen, Rückfrage, Start ----------
def _mb(menge: int) -> str:
    return f"{menge / 1_000_000:.1f}".replace(".", ",")


class DownloadDialog(QDialog):
    """Sucht beim Öffnen die neueste Version (3e), lädt sie und schließt sich mit geprüftem ``paket`` von selbst; Fehler
    bleiben im Fenster stehen. ``angebot`` ist erst das gemerkte, dann das wirklich geladene."""

    def __init__(self, angebot: update.Angebot, parent=None):
        super().__init__(parent)
        self.angebot = angebot
        self.paket: Optional[update.Paket] = None
        self.abbruch = threading.Event()
        self.lader: Optional[Hintergrund] = None
        self.setWindowTitle(TITEL)
        self.setMinimumWidth(480)
        inhalt, fuss = dialog_aufbau(self)
        self.lbl_text = describe(QLabel(SUCHE_NEUESTE), "Meldung", object_name="update_text")
        self.lbl_text.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_text.setWordWrap(True)
        self.balken = describe(QProgressBar(), "Fortschritt", object_name="update_balken")
        self.balken.setRange(0, 0)                             # Suche: läuft, ohne Stand
        self.balken.setTextVisible(False)
        self.lbl_stand = describe(QLabel(), "Stand", object_name="update_stand")
        for widget in (self.lbl_text, self.balken, self.lbl_stand):
            inhalt.addWidget(widget)
        inhalt.addStretch()
        fuss.addStretch()
        self.btn_abbrechen = art(describe(QPushButton("Abbrechen"), "Abbrechen", object_name="update_abbrechen"), "ruhig")
        self.btn_abbrechen.clicked.connect(self.reject)
        fuss.addWidget(self.btn_abbrechen)

    def showEvent(self, event) -> None:  # noqa: N802 – Qt-Name
        super().showEvent(event)
        if self.lader is None:
            angebot, abbruch = self.angebot, self.abbruch      # der Thread hält das Fenster nicht fest

            def laden(lader: Hintergrund) -> update.Paket:
                neuestes = update.neuestes(angebot, abbruch)
                lader.gefunden.emit(neuestes)
                paket = update.herunterladen(neuestes, abbruch, lader.fortschritt.emit)
                if abbruch.is_set():                           # im letzten Augenblick abgebrochen
                    paket.entfernen()
                    raise update.Abgebrochen("Abgebrochen")
                return paket
            self.lader = Hintergrund(laden)
            self.lader.gefunden.connect(self._gefunden)
            self.lader.fortschritt.connect(self._stand)
            self.lader.fertig.connect(self._fertig)
            self.lader.starten()

    def _gefunden(self, angebot: update.Angebot) -> None:
        self.angebot = angebot
        self.lbl_text.setText(f"Version {angebot.version} wird heruntergeladen …")
        self.balken.setRange(0, angebot.groesse)
        self._stand(0)

    def _stand(self, menge: int) -> None:
        self.balken.setValue(menge)
        self.lbl_stand.setText(f"{_mb(menge)} von {_mb(self.angebot.groesse)} MB")

    def _fertig(self, paket, fehler) -> None:
        if self.abbruch.is_set():
            if paket is not None:
                paket.entfernen()
            return
        if fehler is None:
            self.paket = paket
            self.accept()
            return
        klartext = str(fehler) in (update.PRUEFSUMME_FALSCH, update.SPEICHER_FEHLER, update.UNTERSCHRIFT_UNGUELTIG,
                                   update.NICHT_NEUER)                                    # Netzfehler: Protokoll
        self.lbl_text.setText(str(fehler) if klartext else DOWNLOAD_FEHLER)
        self.balken.hide()
        self.lbl_stand.hide()
        self.btn_abbrechen.setText("Schließen")
        self.btn_abbrechen.setAccessibleName("Schließen")
        art(self.btn_abbrechen, "haupt")

    def reject(self) -> None:
        self.abbruch.set()
        super().reject()


def installieren_box(parent):
    box = rueckfrage_box(parent, TITEL, FRAGE, gefahr=False)
    box.setInformativeText(FRAGE_ZUSATZ)
    return box


def frage_installieren(parent, _angebot: update.Angebot) -> bool:
    box = installieren_box(parent)
    box.exec()
    return box.clickedButton() is box.btn_ja


def laden_und_installieren(fenster, angebot: update.Angebot) -> None:
    """Klick auf „Herunterladen und installieren“: neueste Version suchen, laden, prüfen, fragen, erst dann Installer
    starten und beenden."""
    if abruf_laeuft(fenster):
        hinweis_zeigen(fenster, TITEL, ABRUF_LAEUFT)
        return
    dialog = DownloadDialog(angebot, fenster)
    geladen = dialog.exec() == QDialog.DialogCode.Accepted and dialog.paket is not None
    if dialog.angebot != angebot:           # inzwischen gibt es eine neuere Version: Hinweis in der Übersicht nachziehen
        fenster.update_banner_erneuern()
    if not geladen:
        return
    paket = dialog.paket
    if not frage_installieren(fenster, dialog.angebot):
        paket.entfernen()
        return
    if abruf_laeuft(fenster):               # während der Rückfrage hat ein Abruf begonnen: nie mittendrin beenden
        paket.entfernen()
        hinweis_zeigen(fenster, TITEL, ABRUF_LAEUFT)
        return
    im_infobereich = fenster.tray is not None and fenster.tray.aktiv()
    try:
        update.installer_starten(paket, "tray" if im_infobereich else "fenster")
    except update.UpdateFehler as exc:
        hinweis_zeigen(fenster, TITEL, str(exc))
        return
    fenster.beenden()


# ---------- Einstellungen, Reiter „Betrieb“ ----------
def einstellungen_gruppe(setup) -> QGroupBox:
    """Schalter, Knopf und Ergebniszeile; ``setup`` ist das Einstellungsfenster. Im Store-Paket nur ein Satz (3a)."""
    group = QGroupBox("Updates")
    box = QVBoxLayout(group)
    if paket.aktiv():
        text = describe(QLabel(paket.UPDATES), "Updates", paket.UPDATES, object_name="store_updates_label")
        text.setWordWrap(True)
        box.addWidget(text)
        return group
    setup.ck_update = describe(QCheckBox(SCHALTER), SCHALTER.replace("&", ""), SCHALTER_ERKLAERUNG,
                               object_name="update_checkbox")
    an = update.eingerichtet()                  # ohne eingebauten Schlüssel (2v): alles aus, die Einstellung bleibt stehen
    setup.ck_update.setChecked(an and setup.conf.settings.update_suchen)
    setup.ck_update.toggled.connect(setup.set_update_suchen)
    erklaerung = QLabel(SCHALTER_ERKLAERUNG)
    erklaerung.setProperty("rolle", "hinweis")
    erklaerung.setWordWrap(True)
    setup.btn_update = describe(QPushButton(KNOPF_SUCHEN), KNOPF_SUCHEN.replace("&", ""),
                                "Sucht sofort, auch wenn die tägliche Suche aus ist.", object_name="update_button")
    setup.btn_update.clicked.connect(setup.jetzt_nach_updates_suchen)
    setup.lbl_update = describe(QLabel("" if an else NICHT_EINGERICHTET), "Ergebnis der Update-Suche",
                                object_name="update_status_label")
    setup.lbl_update.setWordWrap(True)
    setup.ck_update.setEnabled(an)
    setup.btn_update.setEnabled(an)
    box.addWidget(setup.ck_update)
    box.addWidget(erklaerung)
    box.addLayout(setup._links(setup.btn_update))
    box.addWidget(setup.lbl_update)
    return group


def ergebnis_text(angebot: Optional[update.Angebot], fehler) -> str:
    if isinstance(fehler, update.UnterschriftFehler):
        return str(fehler)
    if fehler is not None:
        return SUCHE_FEHLER
    if angebot is None:
        return f"BelegBot {cfg.VERSION} ist aktuell."
    return f"{verfuegbar_text(angebot.version)}. Sie finden sie in der Übersicht."
