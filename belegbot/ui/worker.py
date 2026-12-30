"""Hintergrund-Threads für Abruf und Versand, damit die Oberfläche bedienbar bleibt."""

from __future__ import annotations

import logging
from collections import Counter
from typing import Callable, List

from PySide6.QtCore import QThread, Signal

from belegbot import models as m
from belegbot.pipeline import RunContext, cleanup_outbox, collect, run, send_selected

protokoll = logging.getLogger("belegbot.run")       # derselbe Name wie beim Kommandozeilenlauf


class FuncWorker(QThread):
    """Führt eine Lesefunktion im Hintergrund aus (Absender-Übersicht, Profil testen)."""
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, func: Callable[[], object]):
        super().__init__()
        self.func = func

    def run(self) -> None:
        try:
            self.done.emit(self.func())
        except Exception as exc:  # noqa: BLE001 – Fehler gehen als Klartext an die Oberfläche
            from belegbot.mail.autodetect import explain_error
            self.failed.emit(explain_error(exc))


class PipelineWorker(QThread):
    log = Signal(str)
    done = Signal(object)      # List[Beleg]
    failed = Signal(str)

    def __init__(self, make_context: Callable[[Callable[[str], None], Callable[[], bool]], RunContext],
                 mode: str, belege: List[m.Beleg] | None = None, wer: str = "Oberfläche"):
        super().__init__()
        self.make_context = make_context
        self.mode = mode           # "collect" | "send"
        self.belege = belege or []
        self.wer = wer                           # für den Protokolleintrag, wenn die Sperre besetzt ist
        self._stop = False
        self.besetzt = False                     # ein anderer Abruf läuft: kein Fehler, nur später erneut versuchen
        self.context: RunContext | None = None   # nach dem Lauf: Fehler und Rückläufer für den Zustand

    def stop(self) -> None:
        self._stop = True

    def _zeile(self, line: str) -> None:
        """Zeile des Laufs: an die Oberfläche und ins Protokoll (wie beim Kommandozeilenlauf; bis 0.8.1 nur
        an die Oberfläche, daher fehlten Abrufe aus dem Fenster in belegbot.log)."""
        from belegbot.util import mask_addresses_in_text
        protokoll.info(mask_addresses_in_text(line))      # Adressen nur gekürzt ins Protokoll
        self.log.emit(line)

    def run(self) -> None:
        from belegbot import update
        from belegbot.betrieb import lauf_sperre
        update.suche_abbrechen()                 # nie beides zugleich (2o)
        try:
            with lauf_sperre(wer=self.wer) as free:
                if not free:
                    self.besetzt = True
                    self.failed.emit("Ein anderer Abruf läuft gerade (z. B. im Hintergrund). "
                                     "Bitte in ein paar Minuten erneut versuchen.")
                    return
                protokoll.info("Abruf gestartet (%s)", self.wer)
                self.context = self.make_context(self._zeile, lambda: self._stop)
                if self.mode != "send":    # wie beim Kommandozeilenlauf, sonst wächst der Ausgang im Fensterbetrieb (2d)
                    cleanup_outbox(self.context.outbox, self.context.conf.settings.keep_outbox_days)
                if self.mode == "collect":
                    result = collect(self.context)
                elif self.mode == "run":   # Übersicht: abrufen und senden, was eindeutig ist
                    result = run(self.context, dry_run=False).belege
                else:
                    result = send_selected(self.context, self.belege)
            protokoll.info("Abruf beendet (%s): %s", self.wer, ", ".join(
                f"{n} {m.STATUS_KURZ.get(s, s)}" for s, n in Counter(b.status for b in result).items()) or "nichts")
            self.done.emit(result)
        except Exception as exc:  # noqa: BLE001 – Fehler gehen als Klartext an die Oberfläche
            import traceback
            from belegbot.util import mask_addresses_in_text
            logging.getLogger(__name__).error("Abruf abgebrochen:\n%s", mask_addresses_in_text(traceback.format_exc()))
            self.failed.emit(mask_addresses_in_text(str(exc)))
