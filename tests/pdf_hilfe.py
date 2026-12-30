"""Erfundene PDFs mit lesbarem Text, zur Laufzeit erzeugt. Keine echten Dokumente, nichts davon liegt im Repo."""

from __future__ import annotations

from typing import Sequence


def text_pdf(*seiten: Sequence[str]) -> bytes:
    """Kleine, gültige PDF: je Seite eine Folge von Zeilen (Umlaute und § erlaubt)."""
    objekte = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % (4 + 2 * i) for i in range(len(seiten)))
               + b"] /Count %d >>" % len(seiten),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    for i, zeilen in enumerate(seiten):
        text = b"".join(b"(" + _maskiert(zeile) + b") Tj T*\n" for zeile in zeilen)
        inhalt = b"BT /F1 11 Tf 14 TL 60 780 Td\n" + text + b"ET"
        objekte.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> >> >>" % (5 + 2 * i))
        objekte.append(b"<< /Length %d >>\nstream\n" % len(inhalt) + inhalt + b"\nendstream")
    return _datei(objekte)


def _maskiert(zeile: str) -> bytes:
    return zeile.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def sprach_pdf(zeilen: Sequence[str]) -> bytes:
    """Eine Seite mit beliebigen Schriftzeichen (ł, ő, ş, č): eigene Codes, Bedeutung über ``/ToUnicode``."""
    codes = {z: i for i, z in enumerate(dict.fromkeys("".join(zeilen)), start=1)}
    assert len(codes) < 100                                           # so viele Einträge darf ein bfchar-Block haben
    paare = b"".join(b"<%02X> <%s>\n" % (code, zeichen.encode("utf-16-be").hex().encode()) for zeichen, code in codes.items())
    cmap = (b"/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CMapName /Muster def\n/CMapType 2 def\n"
            b"1 begincodespacerange\n<00> <FF>\nendcodespacerange\n%d beginbfchar\n" % len(codes) + paare
            + b"endbfchar\nendcmap\nend\nend")
    inhalt = b"BT /F1 11 Tf 14 TL 60 780 Td\n" + b"".join(
        b"<" + "".join(f"{codes[z]:02X}" for z in zeile).encode() + b"> Tj T*\n" for zeile in zeilen) + b"ET"
    objekte = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [4 0 R] /Count 1 >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /ToUnicode 6 0 R >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 5 0 R "
               b"/Resources << /Font << /F1 3 0 R >> >> >>"]
    objekte += [b"<< /Length %d >>\nstream\n" % len(strom) + strom + b"\nendstream" for strom in (inhalt, cmap)]
    return _datei(objekte)


def _datei(objekte: Sequence[bytes]) -> bytes:
    pdf, stellen = b"%PDF-1.4\n", []
    for nr, objekt in enumerate(objekte, start=1):
        stellen.append(len(pdf))
        pdf += b"%d 0 obj\n" % nr + objekt + b"\nendobj\n"
    tabelle = b"".join(b"%010d 00000 n \n" % stelle for stelle in stellen)
    return (pdf + b"xref\n0 %d\n0000000000 65535 f \n" % (len(objekte) + 1) + tabelle
            + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objekte) + 1, len(pdf)))


def rechnung(nr: str = "TEST-1", titel: str = "Rechnung") -> list:
    return ["Muster Lieferant GmbH", "Beispielweg 1, 12345 Musterstadt", "Firma Beispiel", titel,
            f"Rechnungsnummer: {nr}", "Rechnungsdatum: 01.12.2026", "Musterware 100,00 EUR",
            "zzgl. 19 % MwSt. 19,00 EUR", "Rechnungsbetrag: 119,00 EUR", "Zahlbar innerhalb von 14 Tagen ohne Abzug"]


def rechnung_pdf(nr: str = "TEST-1") -> bytes:
    """Erfundene Rechnung; verschiedene Nummern ergeben verschiedene Dateien."""
    return text_pdf(rechnung(nr))
