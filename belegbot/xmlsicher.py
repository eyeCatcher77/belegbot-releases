"""Fremdes XML gefahrlos lesen (Stufe 2d): ohne DTD und Entitäten, mit Grenzen für Größe und Verschachtelung.

Rechnungs-XML und Office-Dateien brauchen nie eine DTD. Die Prüfung macht der Parser selbst; eine Suche im Text
ließe sich mit langen Kommentaren davor oder einer anderen Kodierung (UTF-16) umgehen.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET  # nur über lies(): DTD, Entitäten und Tiefe gesperrt  # nosec B405
from typing import BinaryIO, Optional
from xml.parsers import expat

MAX_BYTES = 20 * 1024 * 1024
MAX_TIEFE = 200


class Unsicher(ValueError):
    """XML mit DTD oder zu tiefer Verschachtelung."""


class _Baum(ET.TreeBuilder):
    tiefe = 0

    def doctype(self, name, pubid, system):
        raise Unsicher("DTD")

    def start(self, tag, attrs):
        self.tiefe += 1
        if self.tiefe > MAX_TIEFE:
            raise Unsicher("Verschachtelung")
        return super().start(tag, attrs)

    def end(self, tag):
        self.tiefe -= 1
        return super().end(tag)


def lies(data: bytes) -> Optional[ET.Element]:
    """Wurzelelement oder None (unlesbar, mit DTD, zu groß oder zu tief verschachtelt)."""
    if len(data) > MAX_BYTES:
        return None
    try:
        return ET.fromstring(data, parser=ET.XMLParser(target=_Baum()))  # _Baum bricht bei DTD ab  # nosec B314
    except (ET.ParseError, ValueError, LookupError):
        return None


class _Wurzel(Exception):
    pass


def hat_dtd(datei: BinaryIO) -> bool:
    """True, wenn vor dem ersten Element eine DTD steht oder die Datei kein lesbares XML ist (im Zweifel ablehnen)."""
    def dtd(*_args):
        raise Unsicher("DTD")

    def wurzel(*_args):
        raise _Wurzel

    parser = expat.ParserCreate()
    parser.StartDoctypeDeclHandler = dtd
    parser.StartElementHandler = wurzel
    try:
        while True:
            block = datei.read(65536)
            parser.Parse(block, not block)
            if not block:
                return True
    except _Wurzel:
        return False
    except (Unsicher, expat.ExpatError, ValueError, LookupError):
        return True
