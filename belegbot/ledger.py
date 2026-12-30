"""Versandprotokoll mit Dublettenschutz über alle Postfächer.

Schlüssel: ``pdf:<Inhalts-Hash>`` für Anhänge, ``mid:<Message-ID-Hash>`` für umgewandelte
Mailtexte (ohne Message-ID: ``body:<Text-Hash>``). Ablauf je Beleg: Eintrag „in_arbeit“
schreiben, senden, dann „gesendet“ oder „abgewiesen“. Ein Eintrag „in_arbeit“ ohne Ergebnis
wird nie automatisch neu gesendet (lieber eine Lücke als eine Dublette).
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from belegbot.atomic_io import atomic_write_json

IN_ARBEIT = "in_arbeit"
GESENDET = "gesendet"
ABGEWIESEN = "abgewiesen"
FEHLER = "fehler"
BLOCKING = {IN_ARBEIT, GESENDET}


class LedgerError(RuntimeError):
    """Protokoll nicht lesbar: dann wird nichts gesendet."""


@dataclass
class LedgerEntry:
    id: str
    key: str
    status: str
    message_id_hash: str = ""
    content_hash: str = ""
    account_id: str = ""
    belegtyp_id: str = ""
    target: str = ""          # gekürzt, nie im Klartext
    sender: str = ""
    subject: str = ""
    date: str = ""
    filename: str = ""
    started: str = ""
    finished: str = ""
    smtp_code: Optional[int] = None
    detail: str = ""
    firma_id: str = ""        # leer bei Einträgen aus 0.2.0

    @classmethod
    def from_dict(cls, d: dict) -> "LedgerEntry":
        known = {f.name for f in fields(cls)}
        entry = cls(**{k: v for k, v in d.items() if k in known})
        if not all(isinstance(getattr(entry, f.name), str) for f in fields(cls) if f.type == "str"):
            raise ValueError("Eintrag mit falschem Feldtyp")       # beschädigt: lieber nichts senden (LedgerError)
        return entry


def ledger_key(kind: str, message_id_hash: str, content_hash: str) -> str:
    if kind == "mailtext":
        return f"mid:{message_id_hash}" if message_id_hash else f"body:{content_hash}"
    if kind == "xml":
        return f"xml:{content_hash}"
    if kind == "vorschlag":
        return f"mail:{message_id_hash}"
    return f"pdf:{content_hash}"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def schon_gesendet(path: Path) -> bool:
    """Wurde je ein Beleg gesendet? Nur für den Hinweistext im Probelauf, daher ohne Fehler bei defektem Protokoll."""
    try:
        return any(e.status == GESENDET for e in Ledger(path).entries)
    except LedgerError:
        return False


class Ledger:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.entries: List[LedgerEntry] = []
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.entries = [LedgerEntry.from_dict(e) for e in data.get("entries", [])]
        except (OSError, ValueError, TypeError, AttributeError, RecursionError) as exc:
            raise LedgerError(f"Versandprotokoll nicht lesbar: {self.path.name} ({type(exc).__name__})") from exc

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(self.path, {"schema": 1, "entries": [asdict(e) for e in self.entries]})

    def find(self, key: str) -> Optional[LedgerEntry]:
        """Maßgeblicher Eintrag zu einem Schlüssel: gesendet vor in Arbeit vor abgewiesen."""
        matches = [e for e in self.entries if e.key == key]
        for status in (GESENDET, IN_ARBEIT, ABGEWIESEN, FEHLER):
            for entry in reversed(matches):
                if entry.status == status:
                    return entry
        return None

    def zur_mail(self, message_id_hash: str) -> Optional[LedgerEntry]:
        """Gesendeter, sonst angefangener Eintrag zu einer Mail, von der nur die Kopfzeilen vorliegen (2u)."""
        treffer = [e for e in reversed(self.entries) if message_id_hash and e.message_id_hash == message_id_hash]
        return next((e for status in (GESENDET, IN_ARBEIT) for e in treffer if e.status == status), None)

    def begin(self, key: str, **info) -> LedgerEntry:
        entry = LedgerEntry(id=uuid.uuid4().hex, key=key, status=IN_ARBEIT, started=_now(),
                            **{k: v for k, v in info.items() if k in {f.name for f in fields(LedgerEntry)}})
        self.entries.append(entry)
        self._save()
        return entry

    def finish(self, entry: LedgerEntry, status: str, smtp_code: Optional[int] = None, detail: str = "") -> None:
        entry.status = status
        entry.smtp_code = smtp_code
        entry.detail = detail[:300]
        entry.finished = _now()
        self._save()

    def resolve_unclear(self, key: str, status: str) -> None:
        """Probelauf: Nutzer bestätigt, dass ein „in Arbeit“-Eintrag nicht angekommen ist."""
        for entry in self.entries:
            if entry.key == key and entry.status == IN_ARBEIT:
                entry.status = status
                entry.finished = _now()
                entry.detail = "vom Nutzer im Probelauf aufgelöst"
        self._save()

    def count_sent(self, month_prefix: str, firma_id: Optional[str] = None, default_firma: str = "") -> int:
        """Anzahl gesendeter Belege, z. B. ``count_sent("2026-12")``; mit ``firma_id`` nur dieser Firma.

        Einträge ohne Firma (aus 0.2.0) zählen zur ``default_firma``.
        """
        return sum(1 for e in self.entries if e.status == GESENDET and e.finished.startswith(month_prefix)
                   and (firma_id is None or (e.firma_id or default_firma) == firma_id))
