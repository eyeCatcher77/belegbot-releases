"""PDFs aus Mails in einem eigenen Prozess auswerten (2d-1).

Eine präparierte PDF kann wenige Kilobyte groß sein und beim Lesen Minuten oder Gigabyte kosten. Deshalb liest ein
Kindprozess (``--pdf-analyse``) mit engeren Grenzen für entpackte Daten, und nach ``FRIST`` Sekunden wird er beendet.
Jede Überschreitung heißt ``ZuAufwendig``; der Beleg geht dann auf „bitte manuell hochladen“.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import subprocess  # nur das eigene Programm mit vollem Pfad, ohne Shell  # nosec B404
import sys
import tempfile
from pathlib import Path
from typing import Dict

from belegbot.erechnung import PdfInfo, _grenzfehler, pdf_info

FRIST = 20.0                    # Sekunden je PDF
GRENZE_BYTES = 20_000_000       # entpackt je Datenstrom; eine Rechnungs-XML ist üblicherweise unter 1 MB groß
EXIT_ZU_AUFWENDIG = 3


class ZuAufwendig(Exception):
    """Zeitlimit oder Datengrenze überschritten, oder der Kindprozess ist abgestürzt."""


def _befehl(ein: Path, aus: Path) -> list:
    programm = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "belegbot"]
    return programm + ["--pdf-analyse", str(ein), str(aus)]


def _starten(ein: Path, aus: Path) -> int:
    """Kindprozess mit Zeitlimit; Exit-Code."""
    return subprocess.run(  # feste Argumente, nur eigene Dateipfade, ohne Shell  # nosec B603
        _befehl(ein, aus), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        timeout=FRIST, check=False, cwd=Path(__file__).resolve().parents[1],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode


_bekannt: Dict[str, PdfInfo] = {}       # Inhalts-Hash → Ergebnis: jeder Takt findet dieselben Mails wieder (2l)
BEKANNT_MAX = 500


def pdf_pruefen(data: bytes) -> PdfInfo:
    """Wie ``erechnung.pdf_info``, aber im Kindprozess. Unlesbare PDF: leeres ``PdfInfo``."""
    kennung = hashlib.sha256(data).hexdigest()
    if kennung in _bekannt:
        return _bekannt[kennung]
    # Dateien statt Pipes: sonst wirkt das Zeitlimit unter Windows nicht sicher (wie bei Edge)
    with tempfile.TemporaryDirectory(prefix="belegbot-pdf-", ignore_cleanup_errors=True) as tmp:
        ein, aus = Path(tmp) / "ein.pdf", Path(tmp) / "aus.json"
        ein.write_bytes(data)
        try:
            code = _starten(ein, aus)
        except subprocess.TimeoutExpired:
            raise ZuAufwendig(f"nach {FRIST:.0f} s nicht fertig") from None
        except OSError as exc:
            raise ZuAufwendig(f"Prüfung nicht gestartet: {type(exc).__name__}") from exc
        if code == EXIT_ZU_AUFWENDIG:
            raise ZuAufwendig("zu viele entpackte Daten oder zu tief verschachtelt")
        try:
            if code != 0:
                raise ValueError("Exit-Code")
            roh = json.loads(aus.read_text(encoding="ascii"))
            embedded = roh["embedded"]
            info = PdfInfo(None if embedded is None else base64.b64decode(embedded), roh["embedded_name"],
                           roh["profile"], roh["zugferd1"], roh["text"])
        except (OSError, ValueError, KeyError, TypeError):
            raise ZuAufwendig(f"Prüfung ohne Ergebnis beendet (Exit {code})") from None
    if len(info.embedded or b"") < 1_000_000:                      # sonst hielte der Speicher große Anhänge fest
        while len(_bekannt) >= BEKANNT_MAX:
            _bekannt.pop(next(iter(_bekannt)))
        _bekannt[kennung] = info
    return info


class _Abgebrochen(logging.Handler):
    """pypdf fängt zu tiefe Verschachtelung selbst ab, meldet nur „Error reading PDF file.“ und liest dann weiter, als
    fehlte der Teil. Ohne ``strict`` kommt dieser Text ausschließlich von RecursionError und MemoryError."""
    gefunden = False

    def emit(self, record: logging.LogRecord) -> None:
        self.gefunden = self.gefunden or "Error reading PDF file." in record.getMessage()


def kind(ein: str, aus: str) -> int:
    """Im Kindprozess: auswerten und das Ergebnis als JSON ablegen."""
    from pypdf import apply_configuration
    g = GRENZE_BYTES
    abgebrochen = _Abgebrochen()
    logging.getLogger("pypdf").addHandler(abgebrochen)
    try:
        with apply_configuration(
                maximum_declared_stream_length=g, array_based_stream_maximum_output_length=g, zlib_maximum_output_length=g,
                lzw_maximum_output_length=g, run_length_maximum_output_length=g, brotli_maximum_output_length=g,
                jbig2_maximum_output_length=g, stream_decoding_work_maximum_length=4 * g,
                embedded_files_maximum_count=100, embedded_files_maximum_output_length=g):
            info = pdf_info(Path(ein).read_bytes())
    except _grenzfehler():
        return EXIT_ZU_AUFWENDIG
    finally:
        logging.getLogger("pypdf").removeHandler(abgebrochen)
    if abgebrochen.gefunden:
        return EXIT_ZU_AUFWENDIG
    embedded = None if info.embedded is None else base64.b64encode(info.embedded).decode("ascii")
    Path(aus).write_text(json.dumps({"embedded": embedded, "embedded_name": info.embedded_name,
                                     "profile": info.profile, "zugferd1": info.zugferd1,
                                     "text": info.text}), encoding="ascii")
    return 0
