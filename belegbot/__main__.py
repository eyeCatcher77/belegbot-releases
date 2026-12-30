"""Einstieg: Kommandozeile, wenn eine CLI-Aktion übergeben wird, sonst die Oberfläche."""

from __future__ import annotations

import logging
import sys
from typing import Optional, Sequence


def _ensure_console() -> None:
    """Im Fenster-Build (ohne Konsole) die Ausgabe an die aufrufende Konsole hängen."""
    if sys.stdout is not None or sys.platform != "win32":
        return
    try:
        import ctypes
        if ctypes.windll.kernel32.AttachConsole(-1):  # ATTACH_PARENT_PROCESS
            sys.stdout = open("CONOUT$", "w", encoding="utf-8")
            sys.stderr = sys.stdout
    except (OSError, AttributeError):
        pass


def _setup_logging() -> None:
    from belegbot import config as cfg
    cfg.app_data_dir().mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.FileHandler(cfg.log_file(), encoding="utf-8")])


def _cli_abbruch(argv: Sequence[str]) -> int:
    """Auffang wie 2e-4 für den Kommandozeilenweg: Protokoll, beim Hintergrundlauf Benachrichtigung, Exit 1."""
    from belegbot import config as cfg
    from belegbot import programmdateien
    from belegbot import zustand as zs
    programmdateien.protokolliere(*sys.exc_info())
    if "--hintergrund" in argv:
        try:
            from belegbot import betrieb
            betrieb.notify(f"{cfg.APP_NAME}: Fehler", f"{zs.ABRUF_ABGEBROCHEN} Einzelheiten stehen im Protokoll.")
        except Exception:  # noqa: BLE001 – die Benachrichtigung darf nie selbst einen Fehler auslösen
            logging.getLogger("belegbot").exception("Benachrichtigung nicht möglich")
    return 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) == 3 and argv[0] == "--pdf-analyse":       # Kindprozess von pdfpruefung: ohne Protokoll, ohne Fenster
        from belegbot.pdfpruefung import kind
        try:
            return kind(argv[1], argv[2])
        except Exception:  # noqa: BLE001 – nie ein Absturzfenster; der Aufrufer wertet den Exit-Code
            return 1
    if len(argv) == 3 and argv[0] == "--dkim-pruefung":     # Kindprozess von dkimpruefung, ebenso
        try:
            from belegbot.dkimpruefung import kind as dkim_kind
            return dkim_kind(argv[1], argv[2])
        except Exception:  # noqa: BLE001 – siehe oben
            return 1
    from belegbot.cli import has_cli_action, run_cli
    from belegbot.paket import durch_startaufgabe
    from belegbot.render import edge
    if not argv and durch_startaufgabe():                   # „Mit Windows starten“ im Store-Paket (3a)
        from belegbot.autostart import soll_an
        from belegbot.store import load_config
        if not soll_an(load_config().settings):
            return 0
        argv = ["--tray"]
    if has_cli_action(argv):
        _ensure_console()
        _setup_logging()
        try:
            edge.reste_aufraeumen()                          # Mailinhalt nach einem Absturz nicht liegen lassen (2o)
            result = run_cli(argv)
        except Exception:  # noqa: BLE001 – nie ein Absturzfenster im Kommandozeilen-/Hintergrundweg
            return _cli_abbruch(argv)
        if result != -1:
            return result
    _setup_logging()
    edge.reste_aufraeumen()
    from belegbot.ui.mandant import run_gui
    return run_gui(argv)


if __name__ == "__main__":
    sys.exit(main())
