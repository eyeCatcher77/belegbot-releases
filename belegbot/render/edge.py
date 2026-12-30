"""EdgeRenderer: ``msedge --headless --print-to-pdf`` als Unterprozess (ohne Selenium).

Je Aufruf ein eigenes, danach gelöschtes ``--user-data-dir`` unter %LOCALAPPDATA%\\BelegBot\\edge.
Fremdabrufe verhindert die CSP im Dokument (siehe ``render.base.build_document``).
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess  # nur Edge mit vollem Pfad, ohne Shell  # nosec B404
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Optional

from belegbot import config as cfg
from belegbot.render.base import RenderResult

logger = logging.getLogger(__name__)

_APP_PATHS_KEY = r"Software\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe"
_PROGRAMME = (Path(r"C:\Program Files (x86)"), Path(r"C:\Program Files"))      # Rückfall, falls HKLM nichts nennt


def _programmordner() -> tuple:
    """„Program Files“ aus HKLM (nur mit Administratorrechten änderbar), nicht aus der Umgebung."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion") as key:
            return tuple(Path(winreg.QueryValueEx(key, name)[0]) for name in ("ProgramFilesDir (x86)", "ProgramFilesDir"))
    except (ImportError, OSError):
        return _PROGRAMME


def _installiert(wert: str) -> Optional[Path]:
    """Aufgelöster Pfad, wenn die Datei wirklich unter „Program Files“ liegt; sonst None (2d-1)."""
    pfad = Path(os.path.realpath(wert.strip().strip('"')))
    if any(pfad.is_relative_to(ordner) for ordner in _programmordner()) and pfad.is_file():
        return pfad
    logger.warning("Edge-Eintrag außerhalb von „Program Files“ oder ohne Datei wird ignoriert")
    return None


def _override(wert: str) -> Optional[Path]:
    """``BELEGBOT_EDGE`` nur im Testbetrieb und nur mit absolutem, lokalem Pfad; sonst ignorieren (2d-1)."""
    if getattr(sys, "frozen", False) and not os.environ.get("BELEGBOT_HOME", "").strip():
        grund = "gilt nur im Testbetrieb (mit BELEGBOT_HOME)"
    elif not re.match(r"[A-Za-z]:[\\/]", wert) or _netzlaufwerk(wert[:2]):
        grund = "kein absoluter lokaler Pfad"
    else:
        return Path(wert)
    logger.warning("BELEGBOT_EDGE wird ignoriert: %s", grund)
    return None


def _netzlaufwerk(laufwerk: str) -> bool:
    try:
        import ctypes
        return ctypes.windll.kernel32.GetDriveTypeW(laufwerk + "\\") == 4          # DRIVE_REMOTE
    except (ImportError, AttributeError):
        return False


def _registry_edge() -> Optional[Path]:
    try:
        import winreg
    except ImportError:
        return None
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, _APP_PATHS_KEY) as key:
                value, _ = winreg.QueryValueEx(key, "")
        except OSError:
            continue
        pfad = _installiert(str(value)) if value else None
        if pfad:
            return pfad
    return None


def ist_gueltige_pdf(path: Path) -> bool:
    """Gültig heißt hier: beginnt mit ``%PDF-`` und enthält am Ende ``%%EOF`` (vollständig geschrieben)."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return False
    return data[:5] == b"%PDF-" and b"%%EOF" in data[-1024:]


def find_edge() -> Optional[Path]:
    wert = os.environ.get("BELEGBOT_EDGE", "").strip()
    override = _override(wert) if wert else None
    if override:
        return override if override.is_file() else None
    found = _registry_edge()
    if found:
        return found
    ueblich = (ordner / "Microsoft" / "Edge" / "Application" / "msedge.exe" for ordner in _programmordner())
    return next((p for p in ueblich if p.is_file()), None)


LOESCHEN_WARTEN = 5.0         # Sekunden: so lange auf das Ende der Edge-Kindprozesse warten
RESTE_NACH = 3600             # ab diesem Alter gehört ein Ordner keinem laufenden Abruf mehr
_TEMP_PREFIXE = ("belegbot-html-", "belegbot-pdf-", "belegbot-dkim-", "belegbot-update-")
_gesperrt: set = set()        # eigene Ordner, die beim letzten Versuch noch gesperrt waren


def ordner_loeschen(ordner: Path, warten: Optional[float] = None) -> bool:
    """Ordner sicher löschen (2o). Kindprozesse von Edge erben die Ausgabedateien und halten sie noch kurz nach dem
    Ende des Hauptprozesses offen (WinError 32): alles Löschbare sofort entfernen (zuerst der Mailinhalt), den Rest
    bis ``warten`` Sekunden wiederholen. Bleibt etwas gesperrt, folgt es beim nächsten Beleg oder Programmstart."""
    ende = time.monotonic() + (LOESCHEN_WARTEN if warten is None else warten)
    while True:
        shutil.rmtree(ordner, ignore_errors=True)
        if not ordner.exists():
            _gesperrt.discard(ordner)
            return True
        if time.monotonic() >= ende:
            _gesperrt.add(ordner)
            logger.warning("Temporärer Ordner noch gesperrt, wird später gelöscht: %s", ordner.name)
            return False
        time.sleep(0.05)


def reste_aufraeumen(profile_root: Optional[Path] = None) -> None:
    """Liegen gebliebene Arbeitsordner löschen: eigene sofort, sonst nur solche, die älter als eine Stunde sind."""
    for ordner in list(_gesperrt):
        ordner_loeschen(ordner, 0)
    grenze = time.time() - RESTE_NACH
    for wurzel, prefixe in ((Path(tempfile.gettempdir()), _TEMP_PREFIXE), (profile_root or cfg.edge_profile_root(), "")):
        try:
            alt = [p for p in wurzel.iterdir() if p.name.startswith(prefixe) and p.is_dir()
                   and p.stat().st_mtime < grenze]
        except OSError:
            continue
        for ordner in alt:
            ordner_loeschen(ordner, 0)


class EdgeRenderer:
    def __init__(self, edge_path: Optional[Path] = None, profile_root: Optional[Path] = None,
                 timeout: float = 60.0, stumm_wartezeit: float = 15.0):
        self.edge_path = edge_path or find_edge()
        self.profile_root = profile_root or cfg.edge_profile_root()
        self.timeout = timeout
        self.stumm_wartezeit = stumm_wartezeit      # Warten auf die PDF nach Exit 0 ohne jede Ausgabe, je Versuch

    @property
    def available(self) -> bool:
        return bool(self.edge_path and Path(self.edge_path).is_file())

    def command(self, html_path: Path, out_path: Path, profile_dir: Path) -> list:
        return [
            str(self.edge_path),
            "--headless",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            "--disable-sync",
            "--disable-background-networking",
            "--disable-component-update",
            "--no-pdf-header-footer",
            # Zweite Schicht (2d): kein Rechner ist erreichbar, auch wenn die Bereinigung irrt. Skripte sperrt die CSP;
            # „scriptEnabled=false“ geht nicht, Edge braucht Skripte selbst zum Drucken.
            "--host-resolver-rules=MAP * ~NOTFOUND",
            f"--user-data-dir={profile_dir}",
            f"--print-to-pdf={out_path}",
            html_path.resolve().as_uri(),
        ]

    def render(self, html: str, out_path: Path) -> RenderResult:
        """Wartet nach dem Ende von Edge auf die fertige, gültige PDF (bis zum Zeitlimit) und löscht die HTML erst
        danach. Bei „Exit 0 ohne PDF und ohne Ausgabe“ (Edge hat gar nicht gedruckt) genau ein neuer Versuch mit
        neuem Profilordner. Edge-Ausgaben jedes Fehlschlags gehen ins Protokoll."""
        if not self.available:
            return RenderResult(False, None, "Microsoft Edge wurde nicht gefunden")
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        self.profile_root.mkdir(parents=True, exist_ok=True)
        reste_aufraeumen(self.profile_root)
        tmp = Path(tempfile.mkdtemp(prefix="belegbot-html-"))
        try:
            html_path = tmp / "beleg.html"
            html_path.write_text(html, encoding="utf-8", errors="replace")
            for versuch in (1, 2):
                result, stumm = self._versuch(html_path, out_path, versuch)
                if result.ok or not stumm:
                    return result
            return RenderResult(False, None, "Edge hat sich zweimal ohne Ausgabe beendet und kein PDF erzeugt "
                                             "(Exit 0). Edge einmal öffnen und schließen, dann erneut versuchen.")
        finally:
            ordner_loeschen(tmp)

    def _versuch(self, html_path: Path, out_path: Path, versuch: int) -> tuple[RenderResult, bool]:
        """Ein Edge-Aufruf mit eigenem Profilordner. Zweiter Wert: Exit 0 ohne PDF und ohne jede Ausgabe."""
        profile_dir = self.profile_root / uuid.uuid4().hex
        frist = time.monotonic() + self.timeout
        out_path.unlink(missing_ok=True)
        try:
            try:
                # Ausgaben in Dateien statt Pipes (2d): Pipes halten Kindprozesse von Edge offen, dann wirkt unter
                # Windows das Zeitlimit nicht.
                dateien = [html_path.with_name(f"{name}{versuch}.txt") for name in ("stdout", "stderr")]
                with open(dateien[0], "wb") as aus, open(dateien[1], "wb") as fehler:
                    proc = subprocess.run(  # feste Argumente, nur eigene Dateipfade, ohne Shell  # nosec B603
                        self.command(html_path, out_path, profile_dir), stdout=aus, stderr=fehler,
                        stdin=subprocess.DEVNULL, timeout=self.timeout, check=False,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                proc.stdout, proc.stderr = (gefangen or datei.read_text(encoding="utf-8", errors="replace")
                                            for gefangen, datei in zip((proc.stdout, proc.stderr), dateien))
            except subprocess.TimeoutExpired:
                logger.warning("Edge (Versuch %d): nach %.0f s keine Antwort", versuch, self.timeout)
                return RenderResult(False, None, f"Edge hat nach {self.timeout:.0f} s nicht geantwortet"), False
            except OSError as exc:
                logger.warning("Edge (Versuch %d) nicht gestartet: %s", versuch, exc)
                return RenderResult(False, None, f"Edge konnte nicht gestartet werden: {exc}"), False
            if proc.returncode == 0 and not (proc.stdout or "").strip() and not (proc.stderr or "").strip():
                frist = min(frist, time.monotonic() + self.stumm_wartezeit)
            while proc.returncode == 0 and not ist_gueltige_pdf(out_path) and time.monotonic() < frist:
                time.sleep(0.2)
            if ist_gueltige_pdf(out_path):
                return RenderResult(True, out_path, ""), False
        finally:
            ordner_loeschen(profile_dir)
        out_path.unlink(missing_ok=True)
        stdout, stderr = (proc.stdout or "").strip(), (proc.stderr or "").strip()
        logger.warning("Edge (Versuch %d) lieferte kein PDF: Exit %s, stdout=%r, stderr=%r",
                       versuch, proc.returncode, stdout[-2000:], stderr[-2000:])
        tail = stderr.splitlines()[-1:] or [""]
        result = RenderResult(False, None, f"Edge lieferte kein PDF (Exit {proc.returncode}) {tail[0][:150]}".strip())
        return result, proc.returncode == 0 and not stdout and not stderr
