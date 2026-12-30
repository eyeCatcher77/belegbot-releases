"""Unterschriebene Muster-Versionsdateien. Alle Schlüssel entstehen erst im Testlauf, keiner steht im Repo."""

from __future__ import annotations

import base64
import json

from nacl.signing import SigningKey

HAUPT, ERSATZ, FREMD = SigningKey.generate(), SigningKey.generate(), SigningKey.generate()
KONTEXT = b"BelegBot-Update-v1\n"


def oeffentlich(*schluessel) -> tuple:
    return tuple(bytes(s.verify_key).hex() for s in schluessel)


def b64(daten: bytes) -> str:
    return base64.b64encode(daten).decode("ascii")


def umschlag(inhalt, schluessel=HAUPT, kontext: bytes = KONTEXT, **aendern) -> bytes:
    """``inhalt`` als dict oder rohe Bytes; ``aendern`` ersetzt Felder des Umschlags nach dem Unterschreiben."""
    roh = inhalt if isinstance(inhalt, bytes) else json.dumps(inhalt).encode("utf-8")
    daten = {"angaben": b64(roh), "unterschrift": b64(schluessel.sign(kontext + roh).signature), **aendern}
    return json.dumps(daten).encode("utf-8")
