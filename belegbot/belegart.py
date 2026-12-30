"""Ist das eine Rechnung? Einordnung nach Inhalt, der Dateiname ist nur Zusatzsignal (2l).

Nach DATEV Unternehmen online gehen nur Rechnungen und rechnungsgleiche Belege (Gutschrift, Rechnungskorrektur,
Quittung). Drei Ergebnisse: ``RECHNUNG`` geht den bisherigen Weg, ``KEINE`` wird zur Beigabe, ``UNKLAR`` zum Vorschlag.
Der Titel wiegt am schwersten: Eine Auftragsbestätigung bleibt eine, auch mit Beträgen und Umsatzsteuer.

Der Text stammt aus fremden Mails: Länge begrenzt, alle Muster mit festen Obergrenzen.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace
from html import unescape
from itertools import islice
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from belegbot import models as m
from belegbot import sprachen

RECHNUNG, KEINE, UNKLAR = "rechnung", "keine", "unklar"
MAX_ZEICHEN = 20_000
MAX_HTML = 2_000_000
KOPFZEILEN = 40                 # so viele nichtleere Zeilen von Seite 1 können den Titel tragen

OHNE_TEXT = "kein lesbarer Text (z. B. Scan)"
NICHT_EINDEUTIG = "nicht eindeutig als Rechnung erkannt"
BEIGELEGT = "liegt einer Rechnung bei und enthält selbst keine Rechnungsangaben"
MAHNUNG = "Mahnung"                     # Titel aller Mahnungen, auch fremdsprachiger: ein Stichwort für die eigenen Listen
MAHN_HINWEISE = "Rechnungstitel, aber Hinweise auf eine Mahnung"
MAHN_KOPIE = "Rechnungskopie zu einer Mahnung – evtl. schon in DATEV"


@dataclass(frozen=True)
class Einordnung:
    art: str
    grund: str = ""
    titel: str = ""                  # erkannter Dokumenttitel bzw. Stichwort, auch Vorschlag beim Anlernen
    merkmale: bool = False           # trägt Rechnungstitel, Rechnungsnummer oder einen Gesamtbetrag
    lesbar: bool = True
    kopf: Tuple[str, ...] = ()       # normalisierte Zeilen oben auf Seite 1, für die eigenen Listen


def normal(text: str) -> str:
    """Kleinschreibung, ä→ae, ß→ss, einheitliche Zeichen."""
    text = unicodedata.normalize("NFKC", text or "").casefold()
    return text.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")


# ---------- Titel ----------
_VOR = r"(?:(?:ihre?|deine?|unsere?|your|our|muster|allgemeiner?|original|kopie|copy|elektronische|korrigierte|tax|vat|" \
       r"sales|commercial|payment|final)[ -]){0,2}"
_REST = r"(?=$|\s?[:#/|(\d–-]|\s(?:nr|no|num|number|nummer|vom|fue[r]|zu|zur|zum|von|from|for|date|datum|und|and|" \
        r"rechnung|invoice|original|kopie|copy|duplikat|[a-z]{1,4}[-/]?\d)\b)"
_RECHNUNGSWORT = (r"(?:(?![a-z-]{0,20}(?:abrechnung|berechnung|anrechnung|verrechnung|hochrechnung|pro-?forma))"
                  r"[a-z]{0,20}-?rechnung(?:skorrektur)?|rechnungsgutschrift|gutschrift|(?:bar|zahlungs)?quittung|"
                  r"(?:zahlungs|kassen|kauf|storno|bewirtungs)?beleg|kassenbon|invoice|receipt|credit (?:note|memo))")
_TITEL_RECHNUNG = re.compile(rf"{_VOR}({_RECHNUNGSWORT}){_REST}")

# (Muster, Anzeige); Anzeige "" = das Wort aus dem Dokument, z. B. „Mietvertrag“
_VORGANG = [(re.compile(rf"{_VOR}(?:{muster})(?![a-z])"), anzeige) for muster, anzeige in (
    (r"auftragsbestaetigung|bestaetigung (?:ihres|des|deines) auftrag(?:e?s)?", "Auftragsbestätigung"),
    (r"bestellbestaetigung|bestelleingangsbestaetigung|bestaetigung (?:ihrer|der|deiner) bestellung", "Bestellbestätigung"),
    (r"(?:buchungs|reservierungs)bestaetigung|booking confirmation|reservation confirmation", "Buchungsbestätigung"),
    (r"order (?:confirmation|acknowledge?ment)|confirmation of (?:your )?order", "Order Confirmation"),
    (r"angebot", "Angebot"),
    (r"kostenvoranschlag", "Kostenvoranschlag"),
    (r"quotation|quote|estimate", "Quote"),
    (r"lieferschein", "Lieferschein"),
    (r"delivery note|packing (?:slip|list)", "Delivery Note"),
    (r"pro-?\s?forma[ -]?(?:rechnung|invoice)", "Proforma-Rechnung"),
    (r"leistungs(?:beschreibung|verzeichnis)", "Leistungsbeschreibung"),
    (r"preisliste|price list", "Preisliste"),
    (r"(?:produkt|sicherheits|technisches )?datenblatt|(?:product |technical |safety )?data ?sheet", "Datenblatt"),
    (r"[a-z-]{0,30}vertrag", ""),
    (r"(?:[a-z]{1,20} ){0,2}(?:contract|agreement)", "Contract"),
)]
_BEILAGE = [(re.compile(rf"{_VOR}(?:{muster})(?![a-z])"), anzeige) for muster, anzeige in (
    (r"agb|allgemeine [a-z-]{0,30}bedingungen|(?:geschaefts|nutzungs|vertrags|verkaufs|teilnahme)bedingungen", "AGB"),
    (r"(?:general )?terms (?:and|&) conditions|terms of (?:service|use|sale)|general terms", "Terms and Conditions"),
    (r"widerrufs(?:belehrung|recht|formular)|muster-?\s?widerrufsformular|cancellation policy|right of withdrawal",
     "Widerrufsbelehrung"),
    (r"datenschutz(?:erklaerung|hinweise?|information(?:en)?|bestimmungen)?|privacy (?:policy|notice)", "Datenschutz"),
    (r"newsletter", "Newsletter"),
)]
# Nachweise und Versandpapiere (2s): nie eine Rechnung. Rechnungen nennen sie oft („laut Aufmaß vom …“), deshalb zählen
# sie nur über dem Rechnungstitel und der Rechnungsnummer als Titel.
_NACHWEISE = (
    (r"leistungs-?nachweise?", "Leistungsnachweis"),
    (r"stunden-?nachweise?", "Stundennachweis"),
    (r"stunden-?zettel", "Stundenzettel"),
    (r"stunden-?aufstellung(?:en)?", "Stundenaufstellung"),
    (r"stunden-?berichte?", "Stundenbericht"),
    (r"arbeits-?nachweise?", "Arbeitsnachweis"),
    (r"arbeitszeit-?nachweise?", "Arbeitszeitnachweis"),
    (r"taetigkeits-?nachweise?", "Tätigkeitsnachweis"),
    (r"taetigkeits-?berichte?", "Tätigkeitsbericht"),
    (r"regie-?berichte?", "Regiebericht"),
    (r"aufmass(?:e|blatt)?", "Aufmaß"),
    (r"abnahme-?protokolle?", "Abnahmeprotokoll"),
    (r"bautages-?berichte?", "Bautagesbericht"),
    (r"montage-?berichte?", "Montagebericht"),
    (r"service-?berichte?", "Servicebericht"),
    (r"pack-?listen?", "Packliste"),
    (r"pack-?zettel", "Packzettel"),
    (r"versand-?bestaetigung(?:en)?", "Versandbestätigung"),
    (r"versand-?mitteilung(?:en)?", "Versandmitteilung"),
    (r"ruecksende-?scheine?", "Rücksendeschein"),
    (r"retouren-?scheine?", "Retourenschein"),
    (r"time ?sheets?", "Timesheet"),
    (r"shipping confirmation", "Shipping Confirmation"),
)
_NACHWEISWORT = "|".join(muster for muster, _ in _NACHWEISE)
_RAPPORT = rf"rapport{_REST}"                                               # nur als Titel, nie aus dem Fließtext
_NACHWEIS = [(re.compile(rf"{_VOR}(?:{muster})(?![a-z])"), anzeige) for muster, anzeige in _NACHWEISE]
_NACHWEIS.append((re.compile(_VOR + _RAPPORT), "Rapport"))
# Eigene Zeile „Stundennachweis“ oder „Aufmaß Nr. 3 vom 01.12.2026“, auch unter einer Rechnungsnummer
_NACHWEIS_ZEILE = re.compile(rf"{_VOR}(?:{_NACHWEISWORT}|rapport)"
                             r"(?::? (?:(?:nr\.?|no\.?|vom)(?= )|(?=[^\s:]{0,20}\d)[^\s:]{1,40})){0,4}")
_NACHWEIS_BETREFF = re.compile(rf"(?<![a-z])(?:{_NACHWEISWORT})(?![a-z])|^{_RAPPORT}")
_VORWORT = re.compile(rf"^{_VOR}")
_AVIS =[(re.compile(rf"(?<![a-z])(?:{muster})(?![a-z])"), anzeige) for muster, anzeige in (
    (r"zahlungsavise?|remittance advice|payment advice", "Zahlungsavis"),
    (r"kontoausz(?:ug|uege)|(?:bank|account) statement|statement of account", "Kontoauszug"),
)]

# ---------- Mahnung (2q): nie eine Rechnung. Wörter der weiteren Sprachen in ``sprachen`` ----------
_STUFE = (r"(?:(?:betreff|subject)\W{1,3}|\d\. ?|(?:erste|zweite|dritte|letzte|freundliche|first|second|third|final|last|"
          r"friendly) ){0,3}")
_MAHNWORT = (r"(?:mahnung|mahnschreiben|mahnbescheid|zahlungs-?erinnerung|letzte (?:zahlungs)?aufforderung|"
             r"ueberfaellige rechnung|(?:payment|invoice) reminder|overdue (?:notice|invoice|payment)|"
             r"past due (?:notice|invoice)|final (?:notice|demand|reminder)|dunning (?:letter|notice)|"
             r"reminder(?:$| of (?:outstanding|overdue)))(?![a-z])")
_MAHNTITEL = re.compile(rf"{_VOR}{_STUFE}{_MAHNWORT}")
# Unter dem Rechnungstitel und im Mailtext nur als eigene Zeile, nicht als Satzanfang oder Gebührenzeile
_MAHNZEILE = re.compile(rf"{_VOR}{_STUFE}{_MAHNWORT}(?:[\s:.!]*$|\s(?:nr|no|vom|zu|zur|for)\b)")
_MAHNZUSATZ = re.compile(rf"[–—:/(|-]\s?{_STUFE}{_MAHNWORT}")                # „Rechnung 4711 – Zahlungserinnerung“
_MAHN_BETREFF = re.compile(
    rf"(?<![a-z])(?<!keine )(?<!ohne )(?:{_MAHNWORT}|ueberfaellig|overdue\b|past due\b)|"
    r"\berinnerung\b.{0,40}\b(?:rechnung|zahlung)|\brechnung\b.{0,40}\berinnerung\b|"
    r"\breminder\b.{0,40}\b(?:invoice|payment|rechnung)\b|\b(?:invoice|payment|rechnung)\b.{0,40}\breminder\b")
_WORTE = r"(?:\s(?!not\b|nicht\b|keine)[^\s.!?]{1,30})"
_MAHNSATZ = [re.compile(muster) for muster in (                              # Aussage, dass die Zahlung aussteht
    r"\bueberfaellig seit\b", r"\bfaellig seit\b", r"\bseit\b[^!?\n]{0,40}\bueberfaellig\b",
    r"\bseit (?:dem )?[\d.]{6,10} (?:zur zahlung )?faellig\b", r"\btagen? ueberfaellig\b",
    rf"\b(?:ist|sind|war|bleibt)\b{_WORTE}{{0,6}}\sueberfaellig\b",
    r"\bzahlungs(?:frist|ziel|termin)\b[^.!?]{0,40}\b(?:abgelaufen|ueberschritten|verstrichen)\b",
    r"\bkein(?:en)?\s(?:\w{1,20}\s)?zahlungseingang\b", r"\bsie befinden sich\b[^.!?]{0,60}\bin verzug\b",
    r"\bnoch nicht\s(?:\w{1,20}\s)?(?:bezahlt|beglichen|ausgeglichen|eingegangen)\b", r"\bmahnstufe\W{0,4}[1-9]",
    r"\berinner(?:n|ung)\b[^.!?]{0,60}\b(?:rechnung|zahlung|betrag)\b",
    r"\b(?:rechnung|zahlung|betrag)\b[^.!?]{0,60}\berinner(?:n|ung)\b",
    r"\b(?:unsere[rn]?|diese[rs]?|trotz|anbei)\s(?:(?!keine|ohne|je)[\w.]{1,15}\s){0,2}(?:mahnung|zahlungserinnerung)\b",
    rf"\b(?:is|are|was|remains?)\b{_WORTE}{{0,4}}\s(?:overdue|past due)\b", r"\bdays? (?:overdue|past due)\b",
    r"\b(?:overdue|past due) since\b", r"\bnot (?:yet )?received (?:your |the |any |a )?payment\b",
    r"\bremind you\b[^.!?]{0,60}\b(?:invoice|payment)\b", r"\bremains? (?:unpaid|outstanding)\b",
    r"(?:^|\n)(?:status\W{1,3})?(?:ueberfaellig|overdue|past due)[ :!.]{0,3}(?=\n|$)")]
_MAHNHINWEIS = [re.compile(muster) for muster in (
    r"\bueberfaellig\w{0,2}\b", r"\b(?:overdue|past due)\b", r"\bmahn(?:gebuehr(?:en)?|kosten|spesen)\b",
    r"\b(?:zahlungs)?rueckstand\b")]
_RUECKSTAND = re.compile(r"\boffene[rnms]? (?:betrag|posten|forderung|saldo)|\bbegleichen sie\b|\boutstanding (?:balance|amount)")
# Zahlungsbedingungen auf normalen Rechnungen: „Wenn die Zahlung überfällig ist …“, „Je Mahnung berechnen wir …“
_BEDINGT = re.compile(
    r"\b(?:wenn|falls|sofern|sobald|solange|sollten?|bei (?:zahlungsverzug|verzug|verspaet|nicht|ueberschreitung)\w*|"
    r"if|unless|when|once|until|should|in case|in the event|any (?:invoice|amount|overdue|unpaid)|considered|deemed|"
    r"nichts|nothing|die nicht|tage vor|days before|(?:which|that) are|not (?:paid|received) (?:within|by)|en cas|toute|in caso|en caso|em caso|si (?:la|le|el|une)|"
    r"w przypadku|w razie|jezeli|jesli|v pripade|pokud|halinde)\b")
_VERBZUERST = re.compile(r"(?:^|\n)(?:ist|sind|wird|werden|wurde)\b")          # „Ist die Frist abgelaufen, fallen … an“
_GEBUEHR = re.compile(r"\b(?:je|pro|jede[rnms]?|per|berechnen|erheben|fallen|faellt|incur|accrue|charged?|subject|may)\b")
_SATZENDE = re.compile(r"(?<!\d)[.!?]\s")
_NULL = re.compile(r"[^\d\n]{0,25}\b0[.,]00\b")

_KEINE_RECHNUNG = re.compile(r"(?:ist|stellt|gilt)(?: [a-z]{1,15}){0,2} (?:keine|nicht als) rechnung|"
                             r"not (?:an? )?(?:tax )?invoice")

# ---------- Merkmale ----------
_WERT = r"[ .:#]{0,4}\n? ?(?=[a-z0-9/._-]{0,30}\d)[a-z0-9]"
_NUMMER_STARK = re.compile(
    r"\b(?:(?:rechnungs|gutschrifts?|rechnungskorrektur|quittungs)[ -]{0,2}(?:nummer|nr)|r[eg]\.?[ -]{0,2}nr|"
    r"(?:rechnung|gutschrift|rechnungskorrektur|quittung|invoice|credit note|receipt) ?(?:nummer|nr|number|no|num|id|#))"
    rf"(?![a-z]){_WERT}")
_NUMMER_SCHWACH = re.compile(
    r"\b(?:rechnungs|gutschrifts?)[ -]{0,2}(?:nummer|nr)(?:\s[a-z.:/-]{1,25}){1,7}\s[a-z0-9/._-]{0,30}\d|"
    r"\b(?:beleg|bon|kassenbon|dokument|document|quittungs|transaktions|transaction) ?-?(?:nummer|nr|number|no|id)"
    rf"(?![a-z]){_WERT}|\b(?:rechnung|invoice|gutschrift|receipt) (?!vom)[a-z]{{0,4}}[-/#]?\d{{3}}")
_DATUM = re.compile(r"\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\b|\b\d{4}-\d\d-\d\d\b|\b\d{1,2}\.? [a-z]{3,9}\.? \d{4}\b|"
                    r"\b[a-z]{3,9} \d{1,2}, \d{4}\b")
_UST = re.compile(r"\b(?:mwst|m\.w\.st|ust(?!-?\s?id)|umsatzsteuer(?!-?\s?id)|mehrwertsteuer|vat(?! ?(?:id|no|reg|number))|"
                  r"sales tax|gst)\b|ustg")
_STEUERSCHULD = re.compile(r"steuerschuldnerschaft|reverse charge")          # Rechnung ohne ausgewiesene Umsatzsteuer
_UST_ID = re.compile(r"\bust-?\s?id|steuernummer|\bvat (?:id|no|reg|number)")
_BETRAG = re.compile(r"(?:gesamt|summe|total|betrag|endpreis|zu zahlen|amount due|amount paid|brutto|bezahlt|paid)"
                     r"[^\d\n]{0,40}\n?[^\d\n]{0,20}\d{1,9}(?:[., ]\d{3}){0,3}[.,]\d\d(?!\d)")
_ZAHLUNG = re.compile(r"zahlbar|zahlungsziel|faellig|ueberweis|\biban\b|bezahlt|\bdue\b|payment terms|\bpaid\b|abgebucht")

# ---------- Mailtext ----------
_BETREFF_RECHNUNG = re.compile(rf"(?<![a-z-])({_RECHNUNGSWORT})(?:en|s)?(?![a-z])")
_BETREFF_VORGANG = re.compile(
    r"(?:auftrags|bestell|bestelleingangs|buchungs|reservierungs|versand)bestaetigung|(?:ihre[rn]?|deine[rn]?) bestellung|"
    r"bestellung (?:ist )?(?:eingegangen|erhalten|bestaetigt|versandt)|(?:order|booking|reservation) confirmation|"
    r"\byour order\b|\border (?:received|confirmed|#)|\bangebot\b|kostenvoranschlag|lieferschein|\bquot(?:e|ation)\b")
_VERWEIS = re.compile(r"\banbei\b|im anhang|als anhang|angehaengt|beigefuegt|\battached\b|\battachment\b|enclosed")
_PORTAL = re.compile(r"kundenportal|kundenkonto|online abruf|herunterladen|zum download|download your|bereitgestellt")

# ---------- Dateiname ----------
_NAME = [re.compile(muster) for muster in (
    r"\bagb\w*", r"\w*bedingungen", r"widerruf\w*", r"datenschutz\w*", r"(?:auftrags|bestell|buchungs)bestaetigung",
    r"angebot\w{0,3}\b", r"kostenvoranschlag", r"lieferschein\w*", r"leistungs(?:beschreibung|verzeichnis)", r"preisliste",
    r"\w*datenblatt", r"\b\w{0,30}vertrag(?!s)\w{0,2}\b", r"newsletter", r"\bflyer\b", r"\bprospekt\b",
    r"\bterms\b", r"\bconditions\b", r"privacy", r"withdrawal", r"order ?confirmation", r"\bquot(?:e|ation)\b",
    r"delivery ?note", r"packing ?(?:slip|list)", r"\bcontract\b", r"\bagreement\b", r"price ?list", r"data ?sheet",
    r"pro ?forma", r"kontoausz(?:ug|uege)", r"zahlungsavis", r"remittance ?advice", r"(?:bank|account) ?statement",
    rf"(?<![a-z])(?:{_NACHWEISWORT})(?![a-z])")]
_NAME_MAHNUNG = re.compile(r"(?<![a-z])(?:mahnung|mahnschreiben|zahlungserinnerung|payment ?reminder|overdue)(?![a-z])")
_NAME_RECHNUNG = re.compile(r"(?<!ab)(?<!be)(?<!forma)(?<!forma )rechnung|(?<!forma)(?<!forma )invoice|gutschrift|"
                            r"quittung|receipt|credit ?(?:note|memo)")


@dataclass(frozen=True)
class _Merkmale:
    stark: bool                      # Rechnungsnummer mit Wert direkt dahinter
    nummer: bool
    betrag: bool
    ust: bool
    anzahl: int
    reicht_ohne_titel: bool          # nur deutsche und englische Angaben: eine fremde Mahnung wäre sonst eine Rechnung

    @property
    def reicht_mit_titel(self) -> bool:
        return (self.nummer or self.betrag) and self.anzahl >= 2


def _merkmale(text: str, gefaltet: str, mail: bool = False) -> _Merkmale:
    """``gefaltet``: derselbe Text für die weiteren Sprachen (``sprachen.falten``)."""
    stark, betrag = bool(_NUMMER_STARK.search(text)), bool(_BETRAG.search(text))
    nummer = stark or bool(_NUMMER_SCHWACH.search(text))
    ust = bool(_UST.search(text)) or (not mail and bool(_UST_ID.search(text)))     # im Mailtext steht sie oft im Fuß
    datum, zahlung = bool(_DATUM.search(text)), bool(_ZAHLUNG.search(text))
    ohne_titel = stark and betrag and sum((nummer, betrag, ust, datum, zahlung)) >= 3
    fremd = sprachen.merkmale(gefaltet, mail)
    nummer, betrag, ust = nummer or fremd.nummer, betrag or fremd.betrag, ust or fremd.steuer
    return _Merkmale(stark or fremd.stark, nummer, betrag, ust,
                     sum((nummer, betrag, ust, datum or fremd.datum, zahlung)), ohne_titel)


def _zeilen(text: str) -> List[str]:
    """Nichtleere Zeilen im Original; gesperrte Schrift („R E C H N U N G“) zusammengezogen."""
    result = []
    for zeile in text[:MAX_ZEICHEN].splitlines():
        zeile = " ".join(zeile.split()).lstrip("*#|•>:–—- ")
        if re.fullmatch(r"(?:\w ){4,40}\w", zeile):
            zeile = zeile.replace(" ", "")
        if zeile:
            result.append(zeile)
    return result


def _ausschluss(original: List[str], zeilen: List[str], stelle: int, muster: list) -> str:
    """Anzeige des Ausschlusstitels in dieser Zeile oder ""; ein einzelnes Wort zieht die nächste Zeile hinzu."""
    kandidaten = [zeilen[stelle]]
    if " " not in zeilen[stelle] and stelle + 1 < len(zeilen):
        kandidaten.append(f"{zeilen[stelle]} {zeilen[stelle + 1]}")
    for kandidat in kandidaten:
        for regel, anzeige in muster:
            if regel.match(kandidat):
                return anzeige or next((w.strip(".,:;()„“\"")[:40] for w in original[stelle].split()
                                        if "vertrag" in normal(w)), "Vertrag")
    return ""


def _saetze(text: str, muster: Iterable[re.Pattern], gebuehr: bool = False) -> List[Tuple[int, int, int]]:
    """(Muster, Satzanfang, Fundstelle) je Treffer; Bedingungen („Wenn … überfällig“) und Beträge von 0,00 zählen nicht."""
    funde = []
    for nr, regel in enumerate(muster):
        for treffer in islice(regel.finditer(text), 200):
            fenster = max(0, treffer.start() - 160)
            enden = [e.end() for e in _SATZENDE.finditer(text, fenster, treffer.start())]
            anfang = enden[-1] if enden else fenster
            ende = _SATZENDE.search(text, treffer.end(), treffer.end() + 80)
            rest = text[treffer.end():ende.start() if ende else treffer.end() + 80]
            satz = text[anfang:treffer.end()] + rest
            if (_BEDINGT.search(satz) or (gebuehr and _GEBUEHR.search(satz)) or _NULL.match(rest)
                    or (_VERBZUERST.search(text, anfang, treffer.end()) and re.match(r"[a-z ]{0,20},", rest))):
                continue
            funde.append((nr, anfang, treffer.start()))
    return funde


def _mahnpunkte(text: str, gefaltet: str) -> int:
    """Wie sehr liest sich der Text wie eine Mahnung? Aussage „ist überfällig“ 3 je Satz, „Mahngebühr“ oder bloßes
    „überfällig“ 2, offener Betrag und Zahlungsbitte zusammen 1: Die stehen auch auf normalen Rechnungen."""
    aussagen = _saetze(text, _MAHNSATZ)
    saetze = {anfang for _, anfang, _ in aussagen}
    hinweise = {nr for nr, anfang, _ in _saetze(text, _MAHNHINWEIS, True) if anfang not in saetze}
    fremd = {anfang for _, anfang, _ in _saetze(gefaltet, [sprachen.UEBERFAELLIG])}
    return 3 * (len(saetze) + len(fremd)) + 2 * len(hinweise) + bool(_RUECKSTAND.search(text))


def einordnen(text: str, dateiname: str = "") -> Einordnung:
    """Anhang einordnen. ``text``: höchstens die ersten Seiten, getrennt durch Seitenvorschub."""
    ergebnis = _nach_inhalt(text)
    if mahnwort := _name_mahnung(dateiname):
        if ergebnis.art == RECHNUNG:
            return replace(ergebnis, art=UNKLAR, titel=MAHNUNG,
                           grund=f"Inhalt sieht nach Rechnung aus, der Dateiname enthält „{mahnwort}“")
        if ergebnis.art == UNKLAR and not ergebnis.merkmale:
            return replace(ergebnis, art=KEINE, titel=MAHNUNG, grund=f"Dateiname enthält „{mahnwort}“ – keine Rechnung")
        return ergebnis if ergebnis.art == KEINE else replace(ergebnis, titel=MAHNUNG)
    treffer = name_treffer(dateiname)
    if not treffer or _NAME_RECHNUNG.search(_name(dateiname)) or sprachen.name_rechnung(_stamm(dateiname)):
        return ergebnis                                             # „Rechnung“ im Namen allein macht nichts zur Rechnung
    if ergebnis.art == RECHNUNG:
        return replace(ergebnis, art=UNKLAR, grund=f"Inhalt sieht nach Rechnung aus, der Dateiname enthält „{treffer}“")
    if ergebnis.art == UNKLAR and not ergebnis.merkmale:
        return replace(ergebnis, art=KEINE, titel=treffer, grund=f"Dateiname enthält „{treffer}“ – keine Rechnung")
    return ergebnis


def _nach_inhalt(text: str) -> Einordnung:
    original = _zeilen((text or "").split("\f")[0])[:KOPFZEILEN]
    zeilen = [normal(z) for z in original]
    alle = "\n".join(_zeilen((text or "").replace("\f", "\n")))
    voll, gefaltet = "\n".join(normal(z) for z in alle.split("\n")), sprachen.falten(alle)
    if len(voll) < 10:
        return Einordnung(UNKLAR, OHNE_TEXT, lesbar=False)
    werte, fremdwort = _merkmale(voll, gefaltet), sprachen.nennt_rechnung(gefaltet)
    rechnung = vorgang = beilage = nachweis = None                  # je (Zeile, Titel, Anzeige) des ersten Treffers
    mahnung = deutsch = nummer = False                              # deutsch: Rechnungstitel auf Deutsch oder Englisch
    avis = nachweis_zeile = ""
    for stelle, zeile in enumerate(zeilen):
        nummer = nummer or bool(_NUMMER_STARK.match(zeile))
        titel = _ausschluss(original, zeilen, stelle, _NACHWEIS)
        if titel and nachweis is None and rechnung is None and not nummer:
            nachweis = (stelle, titel, titel)
        if titel and _NACHWEIS_ZEILE.fullmatch(zeile):
            nachweis_zeile = nachweis_zeile or titel
        fremd =None if deutsch else sprachen.ausschluss(original[stelle], "".join(original[stelle + 1:stelle + 2]), fremdwort)
        if vorgang is None and (titel := _ausschluss(original, zeilen, stelle, _VORGANG)):
            vorgang = (stelle, titel, titel)
        elif vorgang is None and fremd:
            vorgang = (stelle, fremd.titel, fremd.anzeige)
        elif rechnung is None and (treffer := _TITEL_RECHNUNG.match(zeile)):
            rechnung, deutsch = (stelle, treffer.group(1)), True
        elif rechnung is None and sprachen.rechnungstitel(sprachen.falten(original[stelle]), gefaltet):
            rechnung = (stelle, zeile)
        if beilage is None and rechnung is None and (titel := _ausschluss(original, zeilen, stelle, _BEILAGE)):
            beilage = (stelle, titel, titel)
        if rechnung is None:
            mahnung = mahnung or bool(_MAHNTITEL.match(zeile)) or sprachen.mahnung(sprachen.falten(original[stelle]))
            ohne_vorwort = _VORWORT.sub("", zeile, count=1)
            avis = avis or next((anzeige for regel, anzeige in _AVIS if regel.match(zeile) or regel.match(ohne_vorwort)), "")
        else:
            mahnung = mahnung or _mahnzeile(zeile, original[stelle]) or bool(
                stelle == rechnung[0] and _MAHNZUSATZ.search(zeile))
    vorab = sprachen.vorab_titel(original) if fremdwort else ""
    # Verträge und AGB reden über Zahlungsverzug, ohne eine Mahnung zu sein: dort zählt nur der Titel
    punkte = 0 if mahnung or avis or vorgang or beilage else _mahnpunkte(voll, gefaltet)
    blosser_titel = rechnung is not None and not any(c.isdigit() for c in zeilen[rechnung[0]])
    mahnung = mahnung or punkte >= (4 if blosser_titel else 3)

    def ergebnis(art: str, grund: str = "", titel: str = "") -> Einordnung:
        return Einordnung(art, grund, titel, bool(rechnung) or werte.stark or werte.betrag, kopf=tuple(zeilen))

    if mahnung or avis:
        return ergebnis(KEINE, f"{MAHNUNG if mahnung else avis} – keine Rechnung", MAHNUNG if mahnung else avis)
    # Stundenzettel nennen keine Umsatzsteuer, Rechnungen schon; die USt-IdNr. im Briefkopf sagt nichts
    steuer = bool(_UST.search(voll) or _STEUERSCHULD.search(voll))
    if nachweis and rechnung and steuer and any(c.isdigit() for c in zeilen[nachweis[0]]):
        nachweis = None                                             # „Aufmaß vom 01.12.2026“ über dem Titel: nur ein Verweis
    vor_rechnung = [t for t in (vorgang, beilage, nachweis) if t and (rechnung is None or t[0] < rechnung[0])]
    verneint =bool(_KEINE_RECHNUNG.search(voll)) or sprachen.verneint(gefaltet)
    if vorab and rechnung:                                          # Pro forma neben einem Rechnungstitel: nie senden
        return ergebnis(UNKLAR, f"enthält die Titel „Rechnung“ und „{vorab}“", vorab)
    if vor_rechnung:
        stelle, titel, anzeige = min(vor_rechnung)
        if not werte.stark or (verneint and rechnung is None) or titel == vorab:
            return ergebnis(KEINE, f"{anzeige} – keine Rechnung", titel)
        verweis = rechnung is not None and any(c.isdigit() for c in zeilen[stelle])    # „Lieferschein 123“ über dem Titel
        if not verweis:
            return ergebnis(UNKLAR, f"heißt „{titel}“, enthält aber eine Rechnungsnummer", titel)
    if verneint:
        return ergebnis(UNKLAR, "bezeichnet sich selbst als „keine Rechnung“")
    if punkte >= (3 if rechnung else 2):
        return ergebnis(UNKLAR, MAHN_HINWEISE if rechnung else NICHT_EINDEUTIG)
    if nachweis_zeile and not steuer and (werte.reicht_ohne_titel or (rechnung and werte.reicht_mit_titel)):
        return ergebnis(UNKLAR, f"heißt „{nachweis_zeile}“ und nennt eine Rechnung, aber keine Umsatzsteuer", nachweis_zeile)
    if rechnung and werte.reicht_mit_titel:
        if vorgang and not werte.stark:
            return ergebnis(UNKLAR, f"enthält die Titel „Rechnung“ und „{vorgang[1]}“", vorgang[1])
        return ergebnis(RECHNUNG)
    if werte.reicht_ohne_titel:
        return ergebnis(RECHNUNG)
    return ergebnis(UNKLAR, "Rechnungstitel, aber zu wenige Rechnungsangaben" if rechnung else NICHT_EINDEUTIG)


def _mahnzeile(zeile: str, original: str) -> bool:
    """Eigene Zeile „2. Mahnung“ oder „Mahnung zu Rechnung 4711“, kein Satz und keine Gebührenzeile."""
    return bool(_MAHNZEILE.match(zeile)) or sprachen.mahnung(sprachen.falten(original), nur_titel=True)


def _mail_mahnt(original: List[str], voll: str, gefaltet: str, betreff: str) -> bool:
    betreff = " ".join((betreff or "").split())[:300]
    return (bool(_MAHN_BETREFF.search(normal(betreff))) or sprachen.mahnt_im_betreff(betreff)
            or any(_mahnzeile(normal(z), z) for z in original[:KOPFZEILEN]) or _mahnpunkte(voll, gefaltet) >= 3)


def mahnungsmail(html: str, betreff: str) -> bool:
    """Ist die Mail nach Betreff oder Text eine Mahnung? Dann sind Rechnungen im Anhang nur Kopien (2q)."""
    original = _zeilen(text_aus_html(html))
    return _mail_mahnt(original, "\n".join(normal(z) for z in original), sprachen.falten("\n".join(original)), betreff)


def einordnen_mail(html: str, betreff: str, mit_anhang: bool = False) -> Einordnung:
    """Mailtext einordnen: Store-Rechnungen sind Rechnungen, Bestell- und Auftragsbestätigungen nicht."""
    original = _zeilen(text_aus_html(html))
    zeilen = [normal(z) for z in original]
    voll, kopf, gefaltet = "\n".join(zeilen), zeilen[:KOPFZEILEN], sprachen.falten("\n".join(original))
    betreff = " ".join((betreff or "").split())
    betreff_n = normal(betreff)
    werte = _merkmale(voll, gefaltet, mail=True)
    deutsch = _BETREFF_RECHNUNG.search(betreff_n)
    im_betreff = bool(deutsch) or sprachen.rechnung_im_betreff(betreff)
    deutscher_titel = any(_TITEL_RECHNUNG.match(z) for z in kopf)
    im_text = next((i for i, z in enumerate(kopf) if _TITEL_RECHNUNG.match(z)
                    or sprachen.rechnungstitel(sprachen.falten(original[i]), gefaltet)), None)
    # „Rechnung 4711 mit Stundennachweis“ bleibt eine Rechnung: Nachweise zählen nur ohne Rechnungswort im Betreff
    vorgang = _BETREFF_VORGANG.search(betreff_n) or (None if im_betreff else _NACHWEIS_BETREFF.search(betreff_n))
    titel =vorgang.group(0).strip() if vorgang else ""
    if titel:                                                       # Anzeige wie im Betreff geschrieben
        titel = next((w.strip(".,:;!") for w in betreff.split() if normal(w).strip(".,:;!") == titel), titel)
    fremd = None if titel else sprachen.ausschluss_im_betreff(betreff)
    for stelle in range(len(kopf) if im_text is None else im_text):
        if titel or fremd:
            break
        titel = _ausschluss(original, kopf, stelle, _VORGANG[:-2])             # ohne Vertrag: im Fließtext zu häufig
        if not titel and not im_betreff and _NACHWEIS_ZEILE.fullmatch(kopf[stelle]):
            titel = _ausschluss(original, kopf, stelle, _NACHWEIS)
        fremd = None if titel else sprachen.ausschluss(original[stelle])
    titel, anzeige = (fremd.titel, fremd.anzeige) if fremd else (titel, titel)
    fremdwort = sprachen.nennt_rechnung(sprachen.falten(betreff) + "\n" + gefaltet)
    vorab = sprachen.vorab_titel([betreff, *original[:KOPFZEILEN]]) if fremdwort else ""

    def ergebnis(art: str, grund: str = "", name: str = "") -> Einordnung:
        return Einordnung(art, grund, name, im_betreff or im_text is not None or werte.stark or werte.betrag,
                          kopf=(betreff_n, *kopf))

    if _mail_mahnt(original, voll, gefaltet, betreff):
        return ergebnis(KEINE, f"{MAHNUNG} – keine Rechnung", MAHNUNG)
    avis = next(((t.start(), anzeige) for regel, anzeige in _AVIS if (t := regel.search(betreff_n))), None)
    if avis and (not im_betreff or (deutsch and avis[0] < deutsch.start())):     # „Rechnung und Kontoauszug“ bleibt unklar
        return ergebnis(KEINE, f"{avis[1]} – keine Rechnung", avis[1])
    if titel and not im_betreff:
        if not werte.stark or (fremd and fremd.vorab):
            return ergebnis(KEINE, f"{anzeige} – keine Rechnung", titel)
        return ergebnis(UNKLAR, f"heißt „{titel}“, enthält aber eine Rechnungsnummer", titel)
    if vorab:
        return ergebnis(UNKLAR, f"nennt „Rechnung“ und „{vorab}“", vorab)
    beilage = next((anzeige for regel, anzeige in _BEILAGE if regel.search(betreff_n)), "")
    if beilage and not im_betreff and not werte.stark:
        return ergebnis(KEINE, f"{beilage} – keine Rechnung", beilage)
    if avis or _KEINE_RECHNUNG.search(voll) or sprachen.verneint(gefaltet):
        return ergebnis(UNKLAR, NICHT_EINDEUTIG)
    if ((im_betreff or im_text is not None) and werte.reicht_mit_titel) or werte.reicht_ohne_titel:
        if titel and not werte.stark:
            return ergebnis(UNKLAR, f"nennt „Rechnung“ und „{titel}“", titel)
        # Verweise auf Anhang und Kundenkonto kennt BelegBot nur auf Deutsch und Englisch: sonst strenger
        if not (deutsch or deutscher_titel or werte.reicht_ohne_titel):
            if mit_anhang:
                return ergebnis(UNKLAR, "fremdsprachige Rechnungsmail mit Anhang, bitte prüfen")
            if not werte.ust:
                return ergebnis(UNKLAR, "fremdsprachige Rechnungsmail ohne Steuerangabe")
        if mit_anhang and _VERWEIS.search(voll):
            return ergebnis(UNKLAR, "der Mailtext verweist auf einen Anhang")
        if not werte.ust and _PORTAL.search(voll):
            return ergebnis(UNKLAR, "der Mailtext verweist auf ein Kundenkonto oder einen Download")
        if deutsch and deutsch.group(1) == "gutschrift" and not werte.stark:
            return ergebnis(UNKLAR, "Gutschrift ohne Belegnummer")
        return ergebnis(RECHNUNG)
    return ergebnis(UNKLAR, NICHT_EINDEUTIG)


_TAG = re.compile(r"<(/?)([a-z][a-z0-9]{0,15})\b[^<>]*>|<!--|-->", re.IGNORECASE)
_STUMM = {"style", "script", "title"}
_INLINE = {"a", "b", "i", "u", "s", "em", "strong", "span", "font", "small", "big", "sub", "sup", "wbr", "img"}


def text_aus_html(html: str) -> str:
    """Sichtbarer Text mit Zeilenumbrüchen an Absätzen und Tabellenzeilen; ein Durchgang, kein Nachladen."""
    html = html[:MAX_HTML]
    teile: List[str] = []
    pos, stumm = 0, ""
    for tag in _TAG.finditer(html):
        if not stumm:
            teile.append(html[pos:tag.start()])
        pos = tag.end()
        name = (tag.group(2) or tag.group(0)).lower()
        if stumm:
            if (name == stumm and tag.group(1)) or (stumm == "<!--" and name == "-->"):
                stumm = ""
        elif name in _STUMM or name == "<!--":
            stumm = "" if tag.group(1) else name
        elif name not in _INLINE:
            teile.append(" " if name in ("td", "th") else "\n")
    if not stumm:
        teile.append(html[pos:])
    return unescape("".join(teile))


# ---------- Dateiname und eigene Listen ----------
def _stamm(dateiname: str) -> str:
    return Path((dateiname or "")[:300]).stem


def _name(dateiname: str) -> str:
    """„ShopAGB_2026.pdf“ → „shop agb 2026“."""
    stamm = unicodedata.normalize("NFKC", _stamm(dateiname))
    return woerter(re.sub(r"(?<=[a-zäöüß])(?=[A-ZÄÖÜ])", " ", stamm))


def woerter(text: str) -> str:
    return " ".join(re.sub(r"[\W_]+", " ", normal(text)).split())


def name_treffer(dateiname: str) -> str:
    """Stichwort der festen Liste im Dateinamen oder ""."""
    namen = (_name(dateiname), woerter(_stamm(dateiname)))                      # „AuftragsBestaetigung“ auch ungetrennt
    return (next((t.group(0).strip() for regel in _NAME for name in namen if (t := regel.search(name))), "")
            or sprachen.name_treffer(_stamm(dateiname)))


def _name_mahnung(dateiname: str) -> str:
    """Mahnwort im Dateinamen oder ""; gilt auch neben „Rechnung“: „2. Mahnung Rechnung 4711.pdf“."""
    treffer = _NAME_MAHNUNG.search(_name(dateiname))
    return treffer.group(0) if treffer else sprachen.name_mahnung(_stamm(dateiname))


def stichwort_aus_name(dateiname: str) -> str:
    """Vorschlag beim Anlernen ohne erkannten Titel: das längste Wort des Dateinamens bzw. Betreffs."""
    return max(re.findall(r"[^\W\d_]{4,40}", Path((dateiname or "")[:300]).stem), key=len, default="")


def eintragen(listen: Iterable[m.ListenEintrag], neu: m.ListenEintrag) -> List[m.ListenEintrag]:
    """Liste mit ``neu``; derselbe Begriff mit derselben Geltung steht danach nur noch einmal darin."""
    return [e for e in listen if (woerter(e.begriff), e.firma_id) != (woerter(neu.begriff), neu.firma_id)] + [neu]


def _enthaelt(text: str, begriff: str) -> bool:
    eng = begriff.replace(" ", "")
    return begriff in text or (len(eng) >= 5 and eng in text.replace(" ", ""))


def listen_treffer(listen: Iterable[m.ListenEintrag], firma_id: Optional[str], name: str,
                   ergebnis: Einordnung) -> Optional[m.ListenEintrag]:
    """Eintrag der eigenen Listen, der auf dieses Dokument passt; „Nie senden“ geht vor „Nur vorschlagen“.

    Gesucht wird im Dateinamen (beim Mailtext im Betreff), im erkannten Titel und, wenn es nicht eindeutig eine Rechnung
    ist, am Anfang der oberen Zeilen. Ohne eindeutige Firma wird aus einem Eintrag einer einzelnen Firma ein Vorschlag."""
    orte = [_name(name), woerter(name), woerter(ergebnis.titel)]
    zeilen = [] if ergebnis.art == RECHNUNG else [woerter(z) for z in ergebnis.kopf]
    vorschlag = None
    for eintrag in listen:
        if eintrag.firma_id and firma_id and eintrag.firma_id != firma_id:
            continue
        begriff = woerter(eintrag.begriff)
        if not begriff or not (any(_enthaelt(o, begriff) for o in orte) or any(z.startswith(begriff) for z in zeilen)):
            continue
        if eintrag.liste == m.LISTE_NIE and (firma_id or not eintrag.firma_id):
            return eintrag
        vorschlag = vorschlag or replace(eintrag, liste=m.LISTE_VORSCHLAG)
    return vorschlag
