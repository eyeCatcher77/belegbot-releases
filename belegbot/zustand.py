"""Zustand für die Übersicht: letzter Abruf, Ampel je Firma, „bitte manuell hochladen“, Rückläufer.

Enthält nie Zieladressen oder Kennwörter, nur Klartext-Gründe und gekürzte Angaben.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from belegbot import config as cfg
from belegbot import models as m
from belegbot.atomic_io import atomic_write_json

logger = logging.getLogger(__name__)
ALLGEMEIN = ""   # Schlüssel für Meldungen ohne Firma


@dataclass
class Zustand:
    letzter_abruf: str = ""
    firmen: Dict[str, Dict[str, List[str]]] = field(default_factory=dict)
    allgemein: List[str] = field(default_factory=list)
    ruecklaeufer: List[dict] = field(default_factory=list)
    manuell_erledigt: List[str] = field(default_factory=list)   # Schlüssel der als „Erledigt“ markierten Einträge

    def fehler(self, firma_id: str) -> List[str]:
        """Gründe für die rote Ampel der Firma (leer = grün)."""
        reasons = list(self.firmen.get(firma_id, {}).get("fehler", []))
        reasons += [r["grund"] for r in self.ruecklaeufer if r.get("firma_id") == firma_id and not r.get("erledigt")]
        return _unique(reasons)

    def allgemeine_fehler(self) -> List[str]:
        known = set(self.firmen)
        reasons = list(self.allgemein)
        reasons += [r["grund"] for r in self.ruecklaeufer
                    if not r.get("erledigt") and r.get("firma_id", "") not in known - {ALLGEMEIN}]
        return _unique(reasons)

    def manuell_eintraege(self) -> List[dict]:
        """Liste „bitte manuell hochladen“ ohne erledigte Einträge: datum, absender, betreff, grund, schluessel, firma_id.

        Ältere Zustandsdateien (Zeile als Text) bleiben lesbar.
        """
        erledigt = set(self.manuell_erledigt)
        result = []
        for fid, data in self.firmen.items():
            for entry in data.get("manuell", []):
                entry = _manuell_eintrag(entry)
                if entry["schluessel"] not in erledigt:
                    result.append(dict(entry, firma_id=fid))
        return result

    def manuell(self) -> List[Tuple[str, str]]:
        """(Firma-ID, Zeile) für die Liste „bitte manuell hochladen“."""
        return [(e["firma_id"], f"{e['datum']}  {e['absender']}  –  {e['datei'] or e['betreff']}")
                for e in self.manuell_eintraege()]

    def alle_fehler(self) -> set:
        return set(self.allgemeine_fehler()) | {r for fid in self.firmen for r in self.fehler(fid)}


def _unique(items: Iterable[str]) -> List[str]:
    return list(dict.fromkeys(items))


MANUELL_GRUND = {"xml": "E-Rechnung als XML-Datei", "altformat": "Altes Office-Format (.doc oder .xls)"}


def _manuell_eintrag(entry) -> dict:
    if isinstance(entry, dict):
        return {k: str(entry.get(k, "")) for k in ("datum", "absender", "betreff", "datei", "grund", "schluessel")}
    text = str(entry)                                  # bis 0.5.0: „Datum  Absender  –  Datei“
    datum, _, rest = text.partition("  ")
    absender, _, datei = rest.partition("  –  ")
    return {"datum": datum, "absender": absender, "betreff": "", "datei": datei, "grund": "", "schluessel": text}


def _manuell_aus_beleg(beleg: m.Beleg) -> dict:
    return {"datum": beleg.date, "absender": beleg.sender, "betreff": beleg.subject, "datei": beleg.source_name,
            "grund": MANUELL_GRUND.get(beleg.kind, beleg.detail),
            "schluessel": f"{beleg.message_id_hash}:{beleg.content_hash or beleg.source_name}"}


def manuell_erledigen(zustand: Zustand, schluessel: str) -> None:
    """Eintrag aus der Liste nehmen („Erledigt“). Er kommt auch bei späteren Abrufen nicht wieder."""
    if schluessel and schluessel not in zustand.manuell_erledigt:
        zustand.manuell_erledigt.append(schluessel)


def _liste(data: dict, name: str, typ) -> list:
    """Liste aus der Zustandsdatei, nur Einträge vom erwarteten Typ (beschädigte Datei)."""
    wert = data.get(name)
    return [e for e in wert if isinstance(e, typ)] if isinstance(wert, list) else []


def load(path: Optional[Path] = None) -> Zustand:
    path = Path(path) if path else cfg.zustand_file()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        firmen = {fid: {"fehler": _liste(f, "fehler", str), "manuell": _liste(f, "manuell", (str, dict))}
                  for fid, f in (data.get("firmen") or {}).items() if isinstance(f, dict)}
        return Zustand(letzter_abruf=str(data.get("letzter_abruf", "")), firmen=firmen,
                       allgemein=_liste(data, "allgemein", str),
                       ruecklaeufer=[r for r in _liste(data, "ruecklaeufer", dict) if isinstance(r.get("grund"), str)],
                       manuell_erledigt=_liste(data, "manuell_erledigt", str))
    except FileNotFoundError:
        return Zustand()
    except (OSError, ValueError, TypeError, AttributeError, RecursionError) as exc:
        logger.warning("Zustand nicht lesbar (%s), beginne neu", type(exc).__name__)
        return Zustand()


def save(zustand: Zustand, path: Optional[Path] = None) -> None:
    path = Path(path) if path else cfg.zustand_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, asdict(zustand))


def _beleg_fehler(beleg: m.Beleg) -> Optional[str]:
    if beleg.status == m.ABGEWIESEN:
        return f"DATEV hat einen Beleg abgewiesen ({beleg.filename or beleg.subject[:60]})."
    if beleg.status == m.FEHLER:
        return f"Ein Beleg konnte nicht aufbereitet werden ({beleg.source_name or beleg.subject[:60]})."
    if beleg.status == m.OHNE_ZIEL:
        return "Die Einrichtung ist unvollständig: Für einen Belegtyp fehlt die Zieladresse."
    return None


def update_from_run(zustand: Zustand, conf: m.Config, belege: List[m.Beleg], errors: List[Tuple[str, str]],
                    ruecklaeufer: Iterable = (), now: Optional[datetime] = None) -> List[str]:
    """Ergebnis eines Laufs übernehmen. Gibt die Fehler zurück, die vorher noch nicht da waren."""
    before = zustand.alle_fehler()
    known = {f.id for f in conf.firmen}
    zustand.letzter_abruf = (now or datetime.now()).isoformat(timespec="seconds")
    zustand.firmen = {fid: {"fehler": [], "manuell": []} for fid in known}
    zustand.allgemein = []
    for firma_id, text in errors:
        target = zustand.firmen[firma_id]["fehler"] if firma_id in known else zustand.allgemein
        target.append(text)
    offen = 0
    for beleg in belege:
        bucket = zustand.firmen.get(beleg.firma_id)
        if beleg.status == m.FIRMA_OFFEN:
            offen += 1
        elif beleg.status == m.MANUELL:
            eintrag = _manuell_aus_beleg(beleg)
            liste = zustand.firmen.setdefault(beleg.firma_id if bucket is not None else ALLGEMEIN,
                                              {"fehler": [], "manuell": []})["manuell"]
            if eintrag not in liste:
                liste.append(eintrag)
        elif (reason := _beleg_fehler(beleg)) is not None:
            (bucket["fehler"] if bucket is not None else zustand.allgemein).append(reason)
    if offen:
        zustand.allgemein.append("1 Rechnung konnte keiner Firma eindeutig zugeordnet werden." if offen == 1 else
                                 f"{offen} Rechnungen konnten keiner Firma eindeutig zugeordnet werden.")
    seen = {r.get("mid_hash") for r in zustand.ruecklaeufer}
    for r in ruecklaeufer:
        if r.mid_hash not in seen:
            entry = asdict(r)
            entry.pop("ziel_adressen", None)
            zustand.ruecklaeufer.append(dict(entry, erledigt=False))
            seen.add(r.mid_hash)
    for data in zustand.firmen.values():
        data["fehler"] = _unique(data["fehler"])
    zustand.allgemein = _unique(zustand.allgemein)
    return sorted(zustand.alle_fehler() - before)


ABRUF_ABGEBROCHEN = ("Der letzte Abruf ist mit einem Fehler abgebrochen. Neue Rechnungen wurden dabei nicht oder "
                     "nicht vollständig gesendet.")


def update_abbruch(zustand: Zustand) -> List[str]:
    """Abruf mit Ausnahme abgebrochen: Klartext als allgemeiner Fehler (rote Ampel), Einzelheiten nur im Protokoll.

    Der letzte erfolgreiche Abruf bleibt stehen; der nächste vollständige Lauf löscht die Meldung wieder.
    """
    before = zustand.alle_fehler()
    zustand.allgemein = _unique(zustand.allgemein + [ABRUF_ABGEBROCHEN])
    return sorted(zustand.alle_fehler() - before)


def ruecklaeufer_erledigt(zustand: Zustand, firma_id: Optional[str] = None) -> int:
    """Einrichtung: Rückläufer als erledigt markieren (Ursache behoben). Gibt die Anzahl zurück."""
    count = 0
    for r in zustand.ruecklaeufer:
        if not r.get("erledigt") and (firma_id is None or r.get("firma_id") == firma_id):
            r["erledigt"] = True
            count += 1
    return count
