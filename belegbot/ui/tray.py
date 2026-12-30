"""Infobereich (Tray, Stufe 2g): Symbol mit Statuspunkt, Rechtsklick-Menü, Takt-Abruf und Einzelinstanz.

Solange BelegBot im Infobereich läuft, ruft es im Takt „Abruf tagsüber alle … Minuten“ ab, wie „Jetzt senden“
ohne Fenster. Probelauf-Sperre je Firma, Ausnahmeliste, Dublettenschutz und DKIM-Prüfung gelten unverändert, weil
derselbe Lauf benutzt wird. Die Windows-Aufgabenplanung bleibt als Rückfall bestehen.
"""

from __future__ import annotations

import hashlib
import logging
import os
import sys
import time
from datetime import date, datetime
from typing import Callable, Optional

from PySide6.QtCore import QCoreApplication, QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from belegbot import betrieb
from belegbot import config as cfg
from belegbot.store import save_config
from belegbot.ui import theme
from belegbot.ui.manuell import hinweis_text
from belegbot.ui.update import verfuegbar_text
from belegbot.util import anzahl

logger = logging.getLogger(__name__)

ERSTMALS_VERSTECKT = "BelegBot läuft im Infobereich weiter. Rechtsklick auf das Symbol für weitere Möglichkeiten."
MENUE = ("Übersicht öffnen", "Jetzt senden", "Einstellungen …", "Beenden")
PUNKT = {"gruen": "gruen_punkt", "orange": "orange_punkt", "rot": "rot_punkt", "grau": "grau_punkt"}
WARTEN_AUF_INFOBEREICH = 60          # Sekunden: beim Windows-Start ist der Infobereich manchmal noch nicht da


def symbol_pixmap(zustand: str, groesse: int = 32) -> QPixmap:
    """Beleg-Symbol aus 2f (weiß auf Akzentblau) mit Statuspunkt unten rechts; der Punkt hat einen hellen Ring."""
    from belegbot.ui.widgets import svg_pixmap
    farben = theme.THEMES[theme.HELL]
    pixmap = QPixmap(groesse, groesse)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(farben["akzent"]))
    rand = groesse * 0.04
    painter.drawRoundedRect(QRectF(rand, rand, groesse - 2 * rand, groesse - 2 * rand), groesse * 0.22, groesse * 0.22)
    beleg = svg_pixmap("beleg.svg", farben["auf_akzent"], int(groesse * 0.62), dpr=1.0)
    painter.drawPixmap(int(groesse * 0.10), int(groesse * 0.10), beleg)
    d = groesse * 0.50
    painter.setBrush(QColor(farben["auf_akzent"]))
    painter.drawEllipse(QRectF(groesse - d, groesse - d, d, d))
    ring = d * 0.16
    painter.setBrush(QColor(farben[PUNKT[zustand]]))
    painter.drawEllipse(QRectF(groesse - d + ring, groesse - d + ring, d - 2 * ring, d - 2 * ring))
    painter.end()
    return pixmap


def symbol(zustand: str) -> QIcon:
    icon = QIcon()
    for groesse in (16, 20, 24, 32, 48, 64):
        icon.addPixmap(symbol_pixmap(zustand, groesse))
    return icon


def uhrzeit(iso: str, today: Optional[date] = None) -> str:
    try:
        when = datetime.fromisoformat(iso)
    except ValueError:
        return "noch keiner"
    if when.date() == (today or date.today()):
        return f"{when:%H:%M} Uhr"
    return f"{when:%d.%m.} {when:%H:%M} Uhr"


class TrayController(QObject):
    """Steuert Symbol, Menü und Takt für ein MandantWindow (Übersicht)."""

    def __init__(self, window, verfuegbar: Optional[Callable[[], bool]] = None, app=None):
        super().__init__(window)
        self.window = window
        self.app = app or QApplication.instance()
        self._verfuegbar = verfuegbar or QSystemTrayIcon.isSystemTrayAvailable
        self.zustand, self.status_text = "grau", ""
        self.icon = QSystemTrayIcon(self)
        self.icon.setObjectName("tray_icon")
        self.menu = QMenu()
        self.menu.setObjectName("tray_menu")
        self.menu.setAccessibleName("BelegBot")
        self.act_status = self.menu.addAction("")
        self.act_status.setEnabled(False)          # Status in Worten (Farbe nie das einzige Merkmal)
        self.menu.addSeparator()
        self.act_oeffnen = self.menu.addAction(MENUE[0], self.oeffnen)
        schrift = QFont(self.act_oeffnen.font())
        schrift.setBold(True)
        self.act_oeffnen.setFont(schrift)
        self.menu.setDefaultAction(self.act_oeffnen)
        self.act_abrufen = self.menu.addAction(MENUE[1], self.abrufen)
        self.act_einstellungen = self.menu.addAction(MENUE[2], self.einstellungen)
        self.menu.addSeparator()
        self.act_beenden = self.menu.addAction(MENUE[3], self.beenden)
        self.act_update = QAction(self.menu)       # nur im Menü, solange eine neue Version wartet (2o)
        self.act_update.triggered.connect(self.oeffnen)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._aktiviert)
        self.timer = QTimer(self)
        self.timer.setObjectName("tray_takt")
        self.timer.timeout.connect(self.takt)
        self._warten = QTimer(self)
        self._warten.setInterval(2000)
        self._warten.timeout.connect(self._infobereich_pruefen)
        self._gewartet = 0
        window.tray = self
        window.neu_geladen.connect(self.aktualisieren)
        window.abruf_beendet.connect(self.abruf_beendet)
        self.aktualisieren()

    # ---------- Zustand ----------
    def eingeschaltet(self) -> bool:
        return bool(self.window.conf.settings.tray)

    def aktiv(self) -> bool:
        """Tray-Modus an und Infobereich vorhanden: Schließen versteckt nur das Fenster."""
        return self.eingeschaltet() and bool(self._verfuegbar())

    def berechne_zustand(self):
        """(Farbe, Status in Worten): grün, orange (Probelauf offen/Hinweis), rot (Fehler), grau (nicht eingerichtet)."""
        zustand, titel = self.window.gesamtzustand()
        manuell = len(self.window.state.manuell_eintraege()) if self.window.fertig else 0
        if zustand == "grau":
            return "grau", "Noch nicht eingerichtet"
        if zustand == "gruen" and manuell:
            return "orange", hinweis_text(manuell)
        return zustand, titel

    def tooltip(self) -> str:
        text = f"{cfg.APP_NAME} – {self.status_text} · letzter Abruf {uhrzeit(self.window.state.letzter_abruf)}"
        naechster, _kein = self.window.naechster_abruf()
        if self.window.abruf_pausiert():
            text += " · Abruf pausiert (Einstellungen offen)"
        elif self.window.neuer_versuch.isActive() and self.window.neuer_versuch_um is not None:
            text += f" · nächster Versuch um {self.window.neuer_versuch_um:%H:%M} Uhr"
        elif naechster is not None:
            from belegbot.ui.mandant import naechster_text
            text += " · " + naechster_text(naechster, date.today())
        return text if len(text) <= 127 else text[:126] + "…"      # Windows kürzt Tooltips im Infobereich

    def aktualisieren(self) -> None:
        """Nach jedem Neuaufbau der Übersicht: Einstellungen, Symbol, Tooltip, Menü und Takt übernehmen."""
        self.zustand, self.status_text = self.berechne_zustand()
        self.icon.setIcon(symbol(self.zustand))
        self.icon.setToolTip(self.tooltip())
        self.act_status.setText(self.status_text)
        self.act_abrufen.setEnabled(bool(self.window.fertig))
        if self.window.update_version:
            self.act_update.setText(f"{verfuegbar_text(self.window.update_version)} …")
            self.menu.insertAction(self.act_abrufen, self.act_update)
        else:
            self.menu.removeAction(self.act_update)
        aktiv = self.aktiv()
        if self.app is not None:
            self.app.setQuitOnLastWindowClosed(not aktiv)
        if aktiv:
            self.icon.show()
            minuten = self.window.conf.settings.tray_minuten
            minuten = minuten if minuten in (15, 30, 60) else 30
            if self.timer.interval() != minuten * 60_000 or not self.timer.isActive():
                self.timer.start(minuten * 60_000)
        else:
            self.icon.hide()
            self.timer.stop()
        self.icon.setToolTip(self.tooltip())
        self.window.status_zeile_erneuern()

    # ---------- Takt ----------
    def takt_grund(self) -> str:
        """Warum der Takt gerade nicht abruft ("" = abrufen)."""
        w = self.window
        if not w.fertig:
            return "Einrichtung nicht abgeschlossen"
        if not w.conf.settings.first_run_done:
            return "erster Probelauf noch nicht bestätigt"
        if all(f.probelauf_offen for f in w.conf.firmen):
            return "Probelauf aller Firmen offen"
        if w.setup_window is not None or QApplication.activeModalWidget() is not None:
            return "Einrichtungsbereich oder Assistent offen"
        if w.worker is not None and w.worker.isRunning():
            return "Abruf läuft bereits"
        return ""

    def takt(self) -> bool:
        grund = self.takt_grund()
        if grund:
            logger.info("Takt-Abruf übersprungen: %s", grund)
            self.icon.setToolTip(self.tooltip())
            self.window.status_zeile_erneuern()
            return False
        return self.window.start_run(aus_tray=True)

    # ---------- Menü ----------
    def _aktiviert(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.oeffnen()

    def oeffnen(self) -> None:
        self._warten.stop()
        self.window.reload()
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()

    def abrufen(self) -> None:
        self.window.start_run()

    def einstellungen(self) -> None:
        self.oeffnen()
        self.window.open_setup()

    def beenden(self) -> None:
        """Beendet das Tray-Programm. Die Windows-Aufgabe (falls eingeschaltet) läuft weiter."""
        self.timer.stop()
        self.icon.hide()
        self.window.beenden()

    def nachricht(self, text: str) -> None:
        """Nachricht eines zweiten Starts: „zeigen“ öffnet die Übersicht, „beenden“ kommt vom Installer (2o)."""
        if text == "zeigen":
            self.oeffnen()
        elif text == "beenden":
            logger.info("BelegBot wird für eine Installation oder Deinstallation beendet")
            QTimer.singleShot(0, self.beenden)       # erst die Antwort an den Aufrufer zu Ende bringen

    # ---------- Benachrichtigungen ----------
    def melden(self, titel: str, text: str, warnung: bool = False) -> None:
        art = QSystemTrayIcon.MessageIcon.Warning if warnung else QSystemTrayIcon.MessageIcon.Information
        self.icon.showMessage(titel, text, art, 8000)

    def erstmals_versteckt(self) -> None:
        settings = self.window.conf.settings
        if settings.tray_hinweis_gezeigt:
            return
        self.melden(cfg.APP_NAME, ERSTMALS_VERSTECKT)
        settings.tray_hinweis_gezeigt = True
        save_config(self.window.conf, self.window.config_path)

    def abruf_beendet(self, neue_fehler: list, gesendet: int) -> None:
        """Neuer Fehler: immer melden (wie der Hintergrundlauf). Gesendete Belege nur, wenn eingeschaltet."""
        if not self.aktiv():
            return
        if neue_fehler:
            weitere = f" (und {len(neue_fehler) - 1} weitere)" if len(neue_fehler) > 1 else ""
            self.melden(f"{cfg.APP_NAME}: bitte prüfen", neue_fehler[0] + weitere, warnung=True)
        elif gesendet and self.window.conf.settings.tray_versand_melden:
            self.melden(cfg.APP_NAME, f"{anzahl(gesendet, 'Beleg', 'Belege')} an DATEV gesendet.")

    # ---------- Start mit Windows ----------
    def start_im_infobereich(self) -> None:
        """Aufruf mit --tray: kein Fenster. Ist der Infobereich noch nicht da, kurz warten, sonst das Fenster zeigen."""
        if not self.eingeschaltet():
            self.window.start()
            return
        if self.aktiv():
            self.aktualisieren()
            return
        self._gewartet = 0
        self._warten.start()

    def _infobereich_pruefen(self) -> None:
        self._gewartet += 2
        if self._verfuegbar():
            self._warten.stop()
            self.aktualisieren()
        elif self._gewartet >= WARTEN_AUF_INFOBEREICH:
            self._warten.stop()
            logger.warning("Infobereich nicht verfügbar, zeige das Fenster")
            self.window.start()


# ---------- Einzelinstanz ----------
def instanz_name() -> str:
    """Je Windows-Benutzer und Datenordner ein Name (Tests mit eigenem BELEGBOT_HOME stören sich nicht)."""
    schluessel = f"{os.environ.get('USERNAME', '')}|{cfg.app_data_dir()}".lower()
    return f"BelegBot-{hashlib.sha256(schluessel.encode('utf-8')).hexdigest()[:16]}"


def an_laufende_instanz(name: str, nachricht: str = "zeigen", warten_ms: int = 1000) -> bool:
    """Zweiter Start: Nachricht an das laufende Programm, das mit „ok“ antwortet. True, wenn eines geantwortet hat."""
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(warten_ms):
        return False
    socket.write(nachricht.encode("utf-8") + b"\n")
    socket.flush()
    antwort = b""
    while b"ok" not in antwort and socket.waitForReadyRead(warten_ms):
        antwort += bytes(socket.readAll())
    socket.disconnectFromServer()
    return b"ok" in antwort


class Einzelinstanz(QObject):
    """Nur ein BelegBot je Benutzer und Datenordner: benannter Mutex (Windows) plus lokaler Server für Nachrichten
    eines zweiten Starts („zeigen“ öffnet die Übersicht). Unter Windows darf derselbe Servername mehrfach lauschen,
    deshalb entscheidet der Mutex."""
    nachricht = Signal(str)

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.name = name
        self._mutex = None
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._verbindung)

    def erste(self) -> bool:
        """True, wenn diese Instanz die erste ist (Mutex neu angelegt)."""
        if sys.platform != "win32":  # pragma: no cover – BelegBot läuft nur unter Windows
            return True
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        handle = kernel32.CreateMutexW(None, False, f"Local\\{self.name}")
        if not handle:
            return True                                # Mutex nicht anlegbar: lieber starten als gar nicht
        if ctypes.get_last_error() == 183:             # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            return False
        self._mutex = handle
        return True

    def lauschen(self) -> bool:
        return self.server.listen(self.name)

    def _verbindung(self) -> None:
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            socket.readyRead.connect(lambda s=socket: self._lesen(s))
            if socket.bytesAvailable():
                self._lesen(socket)

    def _lesen(self, socket) -> None:
        text = bytes(socket.readAll()).decode("utf-8", "replace").strip()
        if text:
            socket.write(b"ok")
            socket.flush()
            self.nachricht.emit(text)

    def beenden(self) -> None:
        for socket in self.server.findChildren(QLocalSocket):
            socket.abort()
        self.server.close()
        if self._mutex:
            import ctypes
            ctypes.WinDLL("kernel32").CloseHandle(self._mutex)
            self._mutex = None


BEENDEN_WARTEN = 30.0                # Sekunden: so lange auf Abruf und Programmende warten
LAEUFT_NOCH = 10                     # Exit-Code von --beenden (2v), auch in installer\belegbot.iss; 1 = Absturz


def laufendes_beenden() -> bool:
    """``--beenden`` (Installer, 2o): laufendes BelegBot bitten, sich zu beenden, und warten, bis es weg ist. Ein Abruf
    oder Versand wird nie unterbrochen. False, wenn es nach ``BEENDEN_WARTEN`` Sekunden noch läuft."""
    app = QCoreApplication.instance() or QCoreApplication([])        # noqa: F841 – QLocalSocket braucht eine Anwendung
    ende, gehoert = time.monotonic() + BEENDEN_WARTEN, False
    while True:
        if not betrieb.lauf_aktiv():
            einzel = Einzelinstanz(instanz_name())
            frei = einzel.erste()                  # der Mutex verschwindet erst mit dem Prozess
            einzel.beenden()
            if frei:
                return True
            gehoert = gehoert or an_laufende_instanz(einzel.name, "beenden", 500)
        if time.monotonic() >= ende:
            return False
        time.sleep(0.1)


def zweiter_start(einzel: Einzelinstanz, nachricht: str, versuche: int = 6) -> bool:
    """True, wenn schon ein BelegBot läuft (dann hat er die Nachricht bekommen oder startet gerade)."""
    if einzel.erste():
        return False
    for _ in range(versuche):                          # das erste Programm startet evtl. gerade erst
        if an_laufende_instanz(einzel.name, nachricht, 500):
            return True
    return True
