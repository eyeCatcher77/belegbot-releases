"""Stand der ersten Einrichtung: welche Schritte des Assistenten erledigt sind und wo es weitergeht.

Erledigt ist ein Schritt, wenn sein Ergebnis in den Einstellungen steht. Einstellungen von 0.3.x tragen kein
eigenes Merkmal für Firma, Absender und Betrieb; dort zählen vorhandene Postfächer, Profile oder ein erster
Probelauf. Abgeschlossen ist die Einrichtung nach dem bestätigten Probelauf (Schritt 7), auch ohne Treffer.
"""

from __future__ import annotations

from typing import Dict, Optional

from belegbot import models as m
from belegbot.config import HAFTUNG_FASSUNG

SCHRITTE = ["willkommen", "kennwort", "firma", "postfach", "ziel", "absender", "probelauf", "betrieb", "fertig"]
TITEL = {
    "willkommen": "Willkommen", "kennwort": "Kennwort", "firma": "Firma", "postfach": "Postfach",
    "ziel": "Zieladressen", "absender": "Absender", "probelauf": "Probelauf", "betrieb": "Betrieb",
    "fertig": "Fertig",
}
PROBELAUF = SCHRITTE.index("probelauf")


def haftung_aktuell(conf: m.Config) -> bool:
    """Haftungshinweis in der aktuellen Fassung bestätigt (Kennung statt Text, siehe config.HAFTUNG_FASSUNG)."""
    s = conf.settings
    return bool(s.haftung_bestaetigt) and s.haftung_fassung == HAFTUNG_FASSUNG


def erledigt(conf: m.Config, secrets, fassung: bool = True) -> Dict[str, bool]:
    """``fassung=False``: eine ältere bestätigte Fassung zählt noch (Start, Ampel, „Jetzt senden“)."""
    s = conf.settings
    alt = s.first_run_done                      # Probelauf war schon: Schritte davor sind erledigt
    firma = conf.firmen[0] if conf.firmen else None
    return {
        "willkommen": haftung_aktuell(conf) if fassung else bool(s.haftung_bestaetigt),
        "kennwort": bool(s.einrichtung_hash) or s.schutz_aus,
        "firma": "firma" in s.assistent_erledigt or bool(conf.accounts) or alt,
        "postfach": bool(conf.accounts),
        "ziel": alt or bool(firma and secrets.target_address(firma.id, m.DEFAULT_BELEGTYP_ID)),
        "absender": "absender" in s.assistent_erledigt or bool(conf.profiles) or alt,
        "probelauf": s.first_run_done,
        "betrieb": "betrieb" in s.assistent_erledigt,
    }


def erster_offener(conf: m.Config, secrets, fassung: bool = True) -> Optional[int]:
    """Index (0 = Schritt 1) der ersten offenen Stelle, None = Assistent nicht mehr nötig."""
    done = erledigt(conf, secrets, fassung)
    return next((i for i, name in enumerate(SCHRITTE[:-1]) if not done[name]), None)


def abgeschlossen(conf: m.Config, secrets) -> bool:
    done = erledigt(conf, secrets, fassung=False)
    return all(done[name] for name in SCHRITTE[:PROBELAUF + 1])
