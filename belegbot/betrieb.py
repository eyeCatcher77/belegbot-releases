"""Betrieb: Aufgabenplanung je Benutzer (ohne Adminrechte), Laufsperre, Windows-Benachrichtigung bei Fehler."""

from __future__ import annotations

import json
import logging
import os
import subprocess  # nur schtasks mit vollem Pfad, ohne Shell  # nosec B404
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator, List, Optional, Tuple

from belegbot import config as cfg
from belegbot import paket

logger = logging.getLogger(__name__)
TASK_NAME = "BelegBot Abruf"
Runner = Callable[[List[str]], Tuple[int, str]]
# Store-Paket (3a): Der Programmpfad einer Aufgabe wechselt dort mit jeder Version, und die Aufgabe der
# Installer-Fassung gehört nicht zu diesem Programm. Deshalb wird die Aufgabenplanung dort nie angesprochen.
OHNE_AUFGABE = "In der Fassung aus dem Microsoft Store gibt es keinen Hintergrundlauf."


def _text(data) -> str:
    """Ausgabe von Windows-Konsolenprogrammen (schtasks) kommt in der OEM-Codepage (deutsch: cp850); None = leer."""
    if not data:
        return ""
    if isinstance(data, str):
        return data
    return data.decode("oem" if sys.platform == "win32" else "utf-8", errors="replace")


def _datei_aufgabe(args: List[str]) -> Tuple[int, str]:
    """Testbetrieb mit BELEGBOT_HOME: schtasks-Aufrufe gehen in eine Datei statt in die echte Aufgabenplanung."""
    path = cfg.app_data_dir() / "aufgabe.json"
    befehl = args[1] if len(args) > 1 else ""
    if befehl == "/Create":
        werte = dict(zip(args[2::2], args[3::2]))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"name": werte.get("/TN", TASK_NAME), "befehl": werte.get("/TR", ""),
                                    "stunden": int(werte.get("/MO", "1"))}), encoding="utf-8")
        return 0, "Testbetrieb: Aufgabe als Datei angelegt"
    if befehl == "/Delete":
        if not path.exists():
            return 1, "Testbetrieb: keine Aufgabe"
        path.unlink()
        return 0, "Testbetrieb: Aufgabe entfernt"
    return (0, "") if path.exists() else (1, "")


def _run(args: List[str]) -> Tuple[int, str]:
    """schtasks im Testbetrieb (BELEGBOT_HOME) als Datei, sonst als eigener Prozess."""
    if args[:1] == ["schtasks"] and cfg._home_override() is not None:
        return _datei_aufgabe(args)
    return _prozess(args)


def _systempfad(name: str) -> str:
    """Windows-Werkzeug mit vollem Pfad (2d). Ohne Pfad sucht Windows zuerst im Programm- und im aktuellen Ordner,
    dort könnte (z. B. unter Downloads) ein fremdes schtasks.exe liegen."""
    if sys.platform != "win32":  # pragma: no cover – BelegBot läuft nur unter Windows
        return name
    import ctypes
    puffer = ctypes.create_unicode_buffer(260)
    ctypes.windll.kernel32.GetSystemDirectoryW(puffer, len(puffer))
    return str(Path(puffer.value) / f"{name}.exe")


def _prozess(args: List[str]) -> Tuple[int, str]:
    """Ohne Konsole (Fenster-Build) robust: kein Eingabekanal, None-Ausgaben, Startfehler als Rückgabe statt Ausnahme."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if args[:1] == ["schtasks"]:
        args = [_systempfad("schtasks"), *args[1:]]
    try:
        proc = subprocess.run(args, capture_output=True, stdin=subprocess.DEVNULL, creationflags=flags, timeout=60)  # feste Argumente, voller Pfad, ohne Shell  # nosec B603
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return 1, str(exc)
    return proc.returncode, (_text(proc.stdout) + _text(proc.stderr)).strip()


def run_command() -> str:
    """Befehl für die Aufgabenplanung: im Paket die EXE, sonst pythonw -m belegbot."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --run --hintergrund'
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    return f'"{pythonw if pythonw.exists() else exe}" -m belegbot --run --hintergrund'


def schedule_args(hours: int, command: str) -> List[str]:
    """Ohne /RU: Die Aufgabe läuft als angemeldeter Benutzer, nur wenn er angemeldet ist; kein Admin nötig."""
    hours = max(1, min(int(hours), 23))
    return ["schtasks", "/Create", "/TN", TASK_NAME, "/TR", command, "/SC", "HOURLY", "/MO", str(hours), "/F"]


def enable(hours: int, runner: Runner = _run, command: Optional[str] = None) -> Tuple[bool, str]:
    if paket.aktiv():
        return False, OHNE_AUFGABE
    code, out = runner(schedule_args(hours, command or run_command()))
    return code == 0, out


def disable(runner: Runner = _run) -> Tuple[bool, str]:
    if paket.aktiv():
        return False, OHNE_AUFGABE
    code, out = runner(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"])
    return code == 0, out


def is_enabled(runner: Runner = _run) -> bool:
    """Ein Fehler beim Abfragen darf die Oberfläche nie stören: dann False und ein Protokolleintrag."""
    if paket.aktiv():
        return False
    try:
        code, _out = runner(["schtasks", "/Query", "/TN", TASK_NAME])
    except Exception as exc:  # noqa: BLE001
        logger.warning("Aufgabenplanung nicht abfragbar: %s", exc)
        return False
    return code == 0


def aufgabe_beim_start(settings, fertig: bool, speichern: Callable[[], None], runner: Runner = _run,
                       gebaut: bool = False) -> bool:
    """Start der EXE (2v): Die Deinstallation löscht die Aufgabe, nach einer Neuinstallation kommt sie hier zurück.
    True, wenn sie gerade wieder eingerichtet wurde.

    ``settings.hintergrund`` ist „an“, „aus“ oder leer (vor 0.18.0 eingerichtet). Leer: eine vorhandene Aufgabe wird
    gemerkt, nie eine neue angelegt. „aus“ gilt dauerhaft. Wie beim Autostart nur im gebauten Programm.
    """
    if paket.aktiv() or not (gebaut and fertig) or settings.hintergrund not in ("", "an"):
        return False
    if is_enabled(runner):
        if not settings.hintergrund:
            settings.hintergrund = "an"
            speichern()
            logger.info("Hintergrundlauf: vorhandene Aufgabe gemerkt")
    elif settings.hintergrund:
        ok, out = enable(settings.hintergrund_stunden, runner)
        if ok:
            logger.info("Hintergrundlauf: fehlende Aufgabe wieder eingerichtet")
            return True
        logger.warning("Hintergrundlauf: fehlende Aufgabe nicht wieder eingerichtet: %s", out)
    return False


SPERRE_VERWAIST_NACH = 30 * 60      # Sekunden ohne Lebenszeichen, danach gilt eine Sperre als verwaist
_LEBENSZEICHEN = 5 * 60             # so oft frischt der Inhaber den Zeitstempel auf


def prozess_laeuft(pid: int) -> bool:
    """True, wenn der Prozess noch existiert (Windows: OpenProcess/GetExitCodeProcess, nur lesend)."""
    if pid <= 0:
        return False
    if sys.platform != "win32":  # pragma: no cover – BelegBot läuft nur unter Windows
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() == 5                   # Zugriff verweigert: Prozess existiert
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True
        return code.value == 259                              # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


@contextmanager
def _waechter(path: Path) -> Iterator[None]:
    """Kurzer Ausschluss für Prüfen-und-Nehmen der Sperre (alle 20 ms nachfassen, höchstens 10 s)."""
    guard = path.with_name(path.name + ".waechter")
    with open(guard, "a+b") as handle:
        try:
            import msvcrt
        except ImportError:  # pragma: no cover – BelegBot läuft nur unter Windows
            yield
            return
        handle.seek(0)
        ende = time.monotonic() + 10
        while True:
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() > ende:
                    raise
                time.sleep(0.02)
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def sperre_lesen(path: Optional[Path] = None) -> Optional[dict]:
    path = Path(path) if path else cfg.lock_file()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError):
        return {}                                          # unlesbar (z. B. alte Sperrdatei): verwaist


def _verwaist(data: dict, now: float) -> str:
    """Grund, warum eine vorhandene Sperre verwaist ist, sonst ""."""
    try:
        pid, zeit = int(data.get("pid", 0)), float(data.get("zeit", 0))
    except (TypeError, ValueError, OverflowError):
        return "unlesbar"
    if not prozess_laeuft(pid):
        return f"Prozess {pid} beendet"
    if now - zeit > SPERRE_VERWAIST_NACH:
        return f"seit {int((now - zeit) // 60)} Minuten ohne Lebenszeichen"
    return ""


def lauf_aktiv(path: Optional[Path] = None) -> bool:
    """True, solange irgendein BelegBot-Prozess abruft oder sendet (nur lesen, nichts aufräumen)."""
    data = sperre_lesen(path)
    return data is not None and not _verwaist(data, time.time())


@contextmanager
def lauf_sperre(path: Optional[Path] = None, wer: str = "", now: Callable[[], float] = time.time) -> Iterator[bool]:
    """Gemeinsame Sperre für Tray-Takt, „Jetzt senden“, Einrichtung und geplanten Lauf.

    Liefert True, wenn dieser Lauf die Sperre hat. Sonst False: der Aufrufer überspringt still (Protokolleintrag
    hier). Die Sperrdatei enthält Prozess-ID, Zeitstempel und Kennung; verwaiste Sperren (Prozess beendet oder
    länger als 30 Minuten ohne Lebenszeichen) werden aufgeräumt. Der Dublettenschutz bleibt die letzte Sicherung.

    Store-Paket (3a) neben der Installer-Fassung: nie abrufen. Sperre und Versandprotokoll liegen dann womöglich nicht
    am selben Ort, beide könnten dieselbe Rechnung senden.
    """
    if paket.andere_fassung():
        logger.warning("Abruf übersprungen (%s): Die Installer-Fassung ist ebenfalls installiert", wer or "Abruf")
        yield False
        return
    path = Path(path) if path else cfg.lock_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    besetzt = None
    with _waechter(path):
        data = sperre_lesen(path)
        if data is not None:
            grund = _verwaist(data, now())
            if grund:
                logger.warning("Verwaiste Sperre aufgeräumt (%s)", grund)
            else:
                besetzt = data
        if besetzt is None:
            _schreiben(path, token, wer, now())
    if besetzt is not None:
        logger.info("Abruf übersprungen (%s): ein anderer Abruf läuft (%s, Prozess %s)", wer or "Abruf",
                    besetzt.get("wer") or "unbekannt", besetzt.get("pid"))
        yield False
        return
    stop = threading.Event()
    herz = threading.Thread(target=_lebenszeichen, args=(path, token, wer, now, stop), daemon=True)
    herz.start()
    try:
        yield True
    finally:
        stop.set()
        herz.join(2)
        with _waechter(path):
            if (sperre_lesen(path) or {}).get("token") == token:
                path.unlink(missing_ok=True)


def _schreiben(path: Path, token: str, wer: str, zeit: float) -> None:
    path.write_text(json.dumps({"pid": os.getpid(), "zeit": zeit, "token": token, "wer": wer}), encoding="utf-8")


def _lebenszeichen(path: Path, token: str, wer: str, now: Callable[[], float], stop: threading.Event) -> None:
    while not stop.wait(_LEBENSZEICHEN):
        with _waechter(path):
            if (sperre_lesen(path) or {}).get("token") == token:
                _schreiben(path, token, wer, now())


def notify(title: str, text: str, seconds: int = 8) -> None:
    """Windows-Benachrichtigung (Infobereich). Nur für Fehler im Hintergrundlauf."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon

    from belegbot.app_icon import load_qicon
    app = QApplication.instance() or QApplication([])
    if not QSystemTrayIcon.isSystemTrayAvailable():
        logger.warning("Infobereich nicht verfügbar, keine Benachrichtigung")
        return
    tray = QSystemTrayIcon(load_qicon())
    tray.setToolTip(cfg.APP_NAME)
    tray.show()
    tray.showMessage(title, text, QSystemTrayIcon.MessageIcon.Warning, seconds * 1000)
    QTimer.singleShot(seconds * 1000, app.quit)
    app.exec()
    tray.hide()
