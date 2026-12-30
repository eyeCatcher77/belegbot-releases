"""Wortlisten für Rechnungen in weiteren Sprachen (2p). Deutsch und Englisch stehen in ``belegart``.

Eine Sprache ergänzen: einen Eintrag in ``SPRACHEN`` anlegen. Die Wörter sind reguläre Ausdrücke in normaler Schreibweise;
verglichen wird ohne Groß-/Kleinschreibung und ohne Akzente (``falten``), immer als ganzes Wort. Jeder Begriff braucht eine
öffentliche Quelle. Mehrdeutige Wörter gehören nach ``schwach`` oder bleiben weg, z. B. polnisch „rachunek“ (auch Bankkonto).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

ANGEBOT, AUFTRAG, BESTELLUNG, LIEFERSCHEIN = "Angebot", "Auftragsbestätigung", "Bestellung", "Lieferschein"
PROFORMA = "Proforma-Rechnung"
_PF = "pro[ -]?forma"


@dataclass(frozen=True)
class Sprache:
    kuerzel: str
    name: str
    rechnung: Tuple[str, ...]           # Titel; Anzahlungsrechnungen, die steuerlich Rechnungen sind, gehören dazu
    gutschrift: Tuple[str, ...]
    vorab: Tuple[str, ...]              # Pro forma und Vorauszahlung: keine Rechnung, geht immer vor
    keine: Dict[str, str]               # Titel → deutsche Bezeichnung
    betreff: Tuple[str, ...]            # im Betreff, auch gebeugt; die Gutschriften kommen dazu
    suche: Tuple[str, ...]              # Wortanfänge für die Betreffsuche am Mailserver
    nummer: Tuple[str, ...]             # „Rechnungsnummer“; „Titel + Nr.“ gilt ohnehin
    betrag: Tuple[str, ...]             # „Summe“; „total…“ gilt ohnehin
    steuer: Tuple[str, ...]
    steuer_id: Tuple[str, ...] = ()
    schwach: Tuple[str, ...] = ()       # Titel nur zusammen mit einem Merkmalwort derselben Sprache
    mahnung: Tuple[str, ...] = ()       # Titel einer Mahnung: nie eine Rechnung (2q)
    ueberfaellig: Tuple[str, ...] = ()  # Aussage „Rechnung ist überfällig“, nur Einzahl: die Mehrzahl steht in Bedingungen
    verneint: Tuple[str, ...] = ()


SPRACHEN = (
    Sprache("fr", "Französisch",
            rechnung=("facture(?: d'acompte)?",), gutschrift=("facture d'avoir", "facture rectificative"),
            vorab=(f"facture[ -]{_PF}",),
            keine={"devis": ANGEBOT, "confirmation de (?:la |votre )?commande": AUFTRAG, "bon de commande": BESTELLUNG,
                   "bon de livraison": LIEFERSCHEIN},
            betreff=("factures?",), suche=("Factur",), nummer=("numéro de (?:la )?facture",), betrag=("montant",),
            steuer=("tva(?! intra)",), steuer_id=("tva intra",), schwach=("avoir", "reçu", "quittance"),
            mahnung=("(?:lettre de )?relance", "(?:lettre de )?mise en demeure", "rappel de facture"),
            ueberfaellig=("facture impayée",), verneint=("sans valeur comptable",)),
    Sprache("it", "Italienisch",
            rechnung=("fattura(?: elettronica)?",), gutschrift=("nota di credito",),
            vorab=(f"fattura {_PF}", "avviso di parcella"),
            keine={"preventivo": ANGEBOT, "offerta": ANGEBOT, "conferma (?:d'|dell')ordine": AUFTRAG,
                   "documento di trasporto": LIEFERSCHEIN, "bolla di consegna": LIEFERSCHEIN},
            betreff=("fattur[ae]",), suche=("Fattur", "Nota di credito"), nummer=("numero (?:di |della )?fattura",),
            betrag=("importo", "totale"), steuer=("(?<!partita )(?<!p\\.)(?<!p\\. )iva",),
            steuer_id=("partita iva", "p\\. ?iva"), schwach=("ricevuta fiscale", "parcella"),
            mahnung=("sollecito di pagamento",), ueberfaellig=("fattura (?:risulta )?scaduta",), verneint=("non costituisce fattura",)),
    Sprache("es", "Spanisch",
            rechnung=("factura(?: simplificada)?",),
            gutschrift=("factura rectificativa", "factura (?:de|por) abono", "nota de crédito"),
            vorab=(f"factura {_PF}",),
            keine={"presupuesto": ANGEBOT, "confirmación del? pedido": AUFTRAG, "albarán": LIEFERSCHEIN},
            betreff=("facturas?", "recibo"), suche=("Recibo", "Nota de cr"), nummer=("número de (?:la )?factura",),
            betrag=("importe",), steuer=("iva",), steuer_id=("nif",), schwach=("recibo",),
            mahnung=("recordatorio(?: de pago)?",), ueberfaellig=("factura (?:vencida|impagada)",), verneint=("no tiene validez fiscal",)),
    Sprache("nl", "Niederländisch",
            rechnung=("factuur",), gutschrift=("creditnota", "creditfactuur"),
            vorab=(f"{_PF}[ -]?factuur", f"factuur {_PF}"),
            keine={"offerte": ANGEBOT, "orderbevestiging": AUFTRAG, "pakbon": LIEFERSCHEIN, "leveringsbon": LIEFERSCHEIN},
            betreff=("factuur", "facturen", "kwitantie"), suche=("Factuur", "Kwitantie", "Creditnota"),
            nummer=("factuurnummer",), betrag=("totaal",),
            steuer=("btw(?![ -]?(?:identificatie)?-?nummer)",), steuer_id=("btw[ -]?(?:identificatie)?-?nummer",),
            schwach=("kwitantie",),
            mahnung=("(?:(?:eerste|tweede|laatste) )?(?:aanmaning|betalingsherinnering)", "sommatiebrief"),
            verneint=("geen (?:officiële )?factuur",)),
    Sprache("pl", "Polnisch",
            rechnung=("faktura(?: (?:vat|zaliczkowa))?",), gutschrift=("faktura (?:vat )?korygująca",),
            vorab=(f"faktura (?:vat )?{_PF}", f"{_PF} faktura"),
            keine={"oferta": ANGEBOT, "potwierdzenie (?:przyjęcia )?zamówienia": AUFTRAG, "nota dostawy": LIEFERSCHEIN},
            betreff=("faktur[ayęą]",), suche=("Faktur",), nummer=("numer faktury",), betrag=("kwota",),
            steuer=("vat",), steuer_id=("nip",), schwach=("paragon",),
            mahnung=("wezwanie do zapłaty", "przypomnienie o płatności", "ponaglenie do zapłaty"),
            ueberfaellig=("zaległ(?:a|ej) płatnoś(?:ć|ci)",),
            verneint=("nie (?:jest|stanowi) faktur[ąy]",)),
    Sprache("pt", "Portugiesisch",
            rechnung=("fac?tura(?:[ -]recibo| simplificada)?",), gutschrift=("nota de crédito",),
            vorab=(f"fac?tura {_PF}",),
            keine={"orçamento": ANGEBOT, "confirmação d[ea] encomenda": AUFTRAG, "nota de encomenda": BESTELLUNG,
                   "guia de remessa": LIEFERSCHEIN, "nota de entrega": LIEFERSCHEIN},
            betreff=("fac?turas?", "recibo"), suche=("Fatura",), nummer=("número da fac?tura",),
            betrag=("valor",), steuer=("iva",), steuer_id=("nif",), schwach=("recibo",),
            mahnung=("carta de cobrança", "lembrete de pagamento"), ueberfaellig=("fac?tura (?:vencida|em atraso)",),
            verneint=("não serve de fac?tura",)),
    Sprache("da", "Dänisch",
            rechnung=("faktura",), gutschrift=("kreditnota",), vorab=(f"{_PF}[ -]?faktura", f"faktura {_PF}"),
            keine={"tilbud": ANGEBOT, "ordrebekræftelse": AUFTRAG, "følgeseddel": LIEFERSCHEIN},
            betreff=("faktura(?:en|er|erne)?",), suche=("Kreditnota",), nummer=("fakturanummer",),
            betrag=("beløb", "i alt"), steuer=("moms",), steuer_id=("cvr-?(?:nr|nummer)",),
            schwach=("kvittering",),
            mahnung=("(?:\\d\\. )?rykker(?:brev|skrivelse)?", "betalingspåmindelse", "inkassovarsel")),
    Sprache("sv", "Schwedisch",
            rechnung=("faktura",), gutschrift=("kreditfaktura", "kreditnota"),
            vorab=(f"{_PF}[ -]?faktura", f"faktura {_PF}"),
            keine={"offert": ANGEBOT, "orderbekräftelse": AUFTRAG, "följesedel": LIEFERSCHEIN},
            betreff=("faktur(?:a|an|or|orna)", "kvitto"), suche=("Kvitto",),
            nummer=("fakturanummer",), betrag=("belopp",), steuer=("moms",),
            steuer_id=("momsregistreringsnummer",), schwach=("kvitto",),
            mahnung=("betalningspåminnelse", "påminnelsefaktura", "inkassokrav"),
            verneint=("inte en faktura",)),
    Sprache("no", "Norwegisch",
            rechnung=("faktura",), gutschrift=("kreditnota",), vorab=(f"{_PF}[ -]?faktura", f"faktura {_PF}"),
            keine={"tilbud": ANGEBOT, "ordrebekreftelse": AUFTRAG, "pakkseddel": LIEFERSCHEIN},
            betreff=("faktura(?:en|er|ene)?",), suche=(), nummer=("fakturanummer",), betrag=("beløp",),
            steuer=("mva", "merverdiavgift"), steuer_id=("organisasjonsnummer",), schwach=("kvittering",),
            mahnung=("purring", "inkassovarsel", "varsel om inkasso")),
    Sprache("cs", "Tschechisch",
            rechnung=("faktura", "(?:zjednodušený )?daňový doklad"), gutschrift=("dobropis", "opravný daňový doklad"),
            vorab=("zálohová faktura", f"{_PF} faktura", f"faktura {_PF}"),
            keine={"nabídka": ANGEBOT, "potvrzení objednávky": AUFTRAG, "objednávka": BESTELLUNG, "dodací list": LIEFERSCHEIN},
            betreff=("faktur(?:a|y|u|ou)", "daňový doklad", "účtenka"), suche=("Daňový doklad", "Účtenka", "Dobropis"),
            nummer=("číslo faktury", "evidenční číslo"), betrag=("celkem", "částka"), steuer=("dph",), steuer_id=("dič",),
            schwach=("účtenka", "paragon"), mahnung=("(?:(?:první|druhá|třetí|poslední) )?upomínka",),
            ueberfaellig=("faktura (?:je )?po splatnosti",), verneint=("není daňov(?:ý|ým) doklad(?:em)?",)),
    Sprache("tr", "Türkisch",
            rechnung=("(?:e-?)?fatura", "e-?arşiv fatura"), gutschrift=("iade faturası",),
            vorab=(f"{_PF} fatura", f"fatura {_PF}"),
            keine={"teklif": ANGEBOT, "sipariş onayı": AUFTRAG, "(?:sevk )?irsaliye(?:si)?": LIEFERSCHEIN},
            betreff=("(?:e-?)?fatura(?:nız|sı|lar|larınız|nızı)?", "makbuz"), suche=("Makbuz",),
            nummer=("fatura numarası",), betrag=("toplam", "tutarı?"), steuer=("kdv", "katma değer vergisi"),
            steuer_id=("vergi (?:kimlik )?numarası",),
            schwach=("makbuz", "serbest meslek makbuzu", "perakende satış fişi"),
            mahnung=("ödeme hatırlatma(?:sı)?",), ueberfaellig=("vadesi geçmiş fatura",), verneint=("fatura yerine geçmez",)),
    Sprache("hu", "Ungarisch",
            rechnung=("számla", "előlegszámla"),
            gutschrift=("(?:helyesbítő|jóváíró|módosító|érvénytelenítő|sztornó) számla",),
            vorab=("díjbekérő", "előleg ?bekérő", f"{_PF} számla", f"számla {_PF}"),
            keine={"(?:ár)?ajánlat": ANGEBOT, "(?:meg)?rendelés[ -]?visszaigazolása?": AUFTRAG, "szállítólevél": LIEFERSCHEIN},
            betreff=("számla", "számlá(?:ja|ját|d|dat|t|k)", "előlegszámla", "nyugta"), suche=("Száml", "Szaml", "Nyugta"),
            nummer=("számla (?:sorszáma|száma)",), betrag=("összesen", "fizetendő"), steuer=("áfa",),
            steuer_id=("adószám",), schwach=("nyugta",), mahnung=("fizetési felszólítás",)),
)
SUCHWOERTER = tuple(dict.fromkeys(w for s in SPRACHEN for w in s.suche))

_SONDER = str.maketrans({"ø": "o", "æ": "ae", "ł": "l", "ı": "i", "’": "'", "‘": "'", "´": "'"})


def falten(text: str) -> str:
    """Kleinschreibung ohne Akzente: „REÇU“ → „recu“, „Číslo“ → „cislo“, „N.º“ → „n.o“, „İade“ → „iade“."""
    text = unicodedata.normalize("NFKD", (text or "").casefold().translate(_SONDER))
    return "".join(z for z in text if not unicodedata.combining(z))


def _eines(muster: Sequence[str]) -> str:
    # Apostroph auch als Leerzeichen: so steht er in zerlegten Dateinamen
    return "(?:" + "|".join(falten(w).replace("'", "[' ]") for w in muster) + ")"


_VORN, _ENDE = r"(?<![a-z])", r"(?![a-z])"
_NR = r"(?:n(?:[o°]|\.o)?|nr|num(?:ero|mer|er)?|cislo|c)(?![a-z])"
_VON = r"(?:du|del|de|da|van|z|af|av|fra)"
# Danach ist es ein Titel und kein Satz: Zeilenende, Nummer, Datum, zweite Sprache; „Faktura-service“ ist keiner
_REST = rf"(?=$|\s?[:#/|(\d–]|\s-|-(?![a-z])|\s{_NR}|\s{_VON}\s\d|\s[a-z]{{1,4}}[-/]?\d)"
_WERT = r"[ .:#]{0,4}\n? ?(?=(?:[a-z]{1,4} )?[a-z0-9/._-]{0,30}\d)[a-z0-9]"
_SUMME = r"\d{1,9}(?:[., ]\d{3}){0,3}(?:[.,]\d\d(?!\d)| ?(?:ft|huf|kc|czk|kr|zl|pln|tl|€|eur)(?![a-z])|,-)"

_KLAR = [w for s in SPRACHEN for w in s.rechnung + s.gutschrift]
_TITEL = re.compile(_eines(_KLAR) + _REST)
_VORAB = re.compile(_VORN + _eines([w for s in SPRACHEN for w in s.vorab]) + _ENDE)
_PF_ALLEIN = re.compile(_VORN + _PF + _ENDE)
_KEINE = [(re.compile(_VORN + _eines([muster]) + _ENDE), name) for s in SPRACHEN for muster, name in s.keine.items()]
_MAHNUNG = re.compile(_VORN + _eines([w for s in SPRACHEN for w in s.mahnung]) + _ENDE)
UEBERFAELLIG = re.compile(_VORN + _eines([w for s in SPRACHEN for w in s.ueberfaellig]) + _ENDE)
_VERNEINT = re.compile(_VORN + _eines([w for s in SPRACHEN for w in s.verneint]) + _ENDE)
_BETREFF = re.compile(r"(?<![a-z-])" + _eines([w for s in SPRACHEN for w in s.gutschrift + s.betreff]) + _ENDE)
_NAME_RECHNUNG = re.compile(_VORN + _eines(_KLAR) + _ENDE)
_DATUM = re.compile(r"\b\d{1,2}\. \d{1,2}\. \d{4}\b|\b\d{4}\. ?\d{1,2}\. ?\d{1,2}\b|\b\d{1,2}-\d{1,2}-\d{4}\b|"
                    r"\b\d{1,2} (?:de )?[a-z]{3,10}\.? (?:de )?\d{4}\b")


class _Regeln(NamedTuple):
    """Muster einer Sprache für die Rechnungsangaben."""
    wort: re.Pattern                    # nennt das Dokument eine Rechnung in dieser Sprache?
    eigen: re.Pattern                   # Merkmalwort, das die Sprache belegt
    schwach: Optional[re.Pattern]
    stark: re.Pattern
    nummer: re.Pattern
    betrag: re.Pattern
    steuer: re.Pattern
    steuer_id: re.Pattern


def _regeln(s: Sprache) -> _Regeln:
    klar = s.rechnung + s.gutschrift
    # „VAT“ steht auch in englischen Dokumenten und belegt die Sprache nicht
    eigen = [w for w in s.steuer + s.steuer_id + s.nummer if w != "vat"]
    return _Regeln(
        wort=re.compile(_VORN + _eines(klar + s.schwach + s.nummer + s.vorab) + _ENDE),
        eigen=re.compile(rf"{_VORN}(?:{_eines(eigen)}{_ENDE}|{_eines(s.betrag)})"),
        schwach=re.compile(_eines(s.schwach) + _REST) if s.schwach else None,
        stark=re.compile(rf"{_VORN}(?:{_eines(s.nummer)}{_ENDE}|{_eines(klar + s.schwach)} {_NR}){_WERT}"),
        nummer=re.compile(rf"{_VORN}{_eines(klar)} (?!{_VON} )(?:[a-z]{{1,6}}[ /-]?)?\d{{3}}"),
        betrag=re.compile(rf"{_VORN}{_eines(s.betrag + ('total',))}[^\d\n]{{0,40}}\n?[^\d\n]{{0,20}}{_SUMME}"),
        steuer=re.compile(_VORN + _eines(s.steuer) + _ENDE),
        steuer_id=re.compile(_VORN + _eines(s.steuer_id)))


_REGELN = [_regeln(s) for s in SPRACHEN]


class Merkmale(NamedTuple):
    stark: bool = False                 # Rechnungsnummer mit Wert
    nummer: bool = False
    betrag: bool = False
    steuer: bool = False
    datum: bool = False


class Ausschluss(NamedTuple):
    titel: str                          # wie im Dokument geschrieben
    name: str                           # deutsche Bezeichnung
    vorab: bool = False                 # Pro forma oder Vorauszahlung

    @property
    def anzeige(self) -> str:
        return f"{self.name} („{self.titel}“)"


def _wie_geschrieben(original: str, gefaltet: str, treffer: re.Match) -> str:
    """Fundstelle im Original; ändert das Falten die Länge (æ, ß), zählt die Zahl der Wörter."""
    if len(original) == len(gefaltet):
        return original[treffer.start():treffer.end()][:60]
    davor = len(gefaltet[:treffer.start()].split())
    worte = original.split()[davor:davor + len(treffer.group(0).split())]
    return " ".join(worte).strip(".,:;()„“\"")[:60]


def rechnungstitel(zeile: str, text: str) -> bool:
    """Beginnt die gefaltete Zeile mit einem Rechnungstitel? ``text``: das ganze gefaltete Dokument."""
    return bool(_TITEL.match(zeile)) or any(
        r.schwach and r.schwach.match(zeile) and r.eigen.search(text) for r in _REGELN)


def ausschluss(original: str, folgezeile: str = "", mit_rechnungswort: bool = False) -> Optional[Ausschluss]:
    """Ausschlusstitel am Anfang der Zeile; Pro forma zuerst und auch hinter dem Rechnungstitel.

    Eine kurze Zeile zieht die nächste hinzu („FAKTURA“ / „PRO FORMA“). ``mit_rechnungswort``: Das Dokument nennt ein
    Rechnungswort dieser Sprachen; nur dann zählt „Pro forma“ auch allein."""
    for kandidat in [original] + ([f"{original} {folgezeile}"] if folgezeile and len(original.split()) <= 2 else []):
        zeile = falten(kandidat)
        treffer = (_VORAB.match(zeile) or (_PF_ALLEIN.match(zeile) if mit_rechnungswort else None)
                   or (_PF_ALLEIN.search(zeile) if _TITEL.match(zeile) else None))
        if treffer:
            return Ausschluss(_wie_geschrieben(kandidat, zeile, treffer), PROFORMA, True)
        for regel, name in _KEINE:
            if treffer := regel.match(zeile):
                return Ausschluss(_wie_geschrieben(kandidat, zeile, treffer), name)
    return None


def ausschluss_im_betreff(betreff: str) -> Optional[Ausschluss]:
    zeile = falten(betreff)
    if treffer := _VORAB.search(zeile):
        return Ausschluss(_wie_geschrieben(betreff, zeile, treffer), PROFORMA, True)
    return next((Ausschluss(_wie_geschrieben(betreff, zeile, t), name) for regel, name in _KEINE
                 if (t := regel.search(zeile))), None)


def vorab_titel(zeilen: Sequence[str]) -> str:
    """Pro forma oder Vorauszahlung irgendwo in diesen Zeilen, wie geschrieben, sonst ""."""
    for zeile, folge in zip(zeilen, [*zeilen[1:], ""]):
        gefaltet = falten(zeile)
        if treffer := _VORAB.search(gefaltet):
            return _wie_geschrieben(zeile, gefaltet, treffer)
        if (fund := ausschluss(zeile, folge, True)) and fund.vorab:
            return fund.titel
    return ""


def betreff_woerter(betreff: str) -> List[str]:
    """Rechnungswörter im Betreff, wie geschrieben; „Faktura pro forma“ zählt hier mit (Vorschlag, nie Versand)."""
    zeile = falten(betreff)
    return list(dict.fromkeys(_wie_geschrieben(betreff, zeile, t) for t in _BETREFF.finditer(zeile)))


def rechnung_im_betreff(betreff: str) -> bool:
    return bool(_BETREFF.search(_VORAB.sub(" ", falten(betreff))))


def nur_teilwort(betreff: str) -> bool:
    """Der Mailserver sucht nur Teiltext: „Fatturazione“ enthält „Fattur“, ist aber keine Rechnungsmail."""
    zeile = falten(betreff)
    return any(falten(w) in zeile for w in SUCHWOERTER) and not _BETREFF.search(zeile)


def nennt_rechnung(text: str) -> bool:
    return any(r.wort.search(text) for r in _REGELN)


def merkmale(text: str, mail: bool = False) -> Merkmale:
    """Rechnungsangaben im gefalteten Text, nur nach den Sprachen, deren Rechnungswörter vorkommen: So ändern „AfA“
    oder „btw“ nichts an deutschen und englischen Dokumenten. Die Nummer einer Pro-forma-Rechnung zählt nicht."""
    regeln = [r for r in _REGELN if r.wort.search(text)]
    if not regeln:
        return Merkmale()
    ohne_vorab = _VORAB.sub(" ", text)
    stark = any(r.stark.search(ohne_vorab) for r in regeln)
    return Merkmale(
        stark, stark or any(r.nummer.search(ohne_vorab) for r in regeln), any(r.betrag.search(text) for r in regeln),
        any(r.steuer.search(text) or (not mail and r.steuer_id.search(text)) for r in regeln), bool(_DATUM.search(text)))


def mahnung(zeile: str, nur_titel: bool = False) -> bool:
    """Beginnt die gefaltete Zeile mit einem Mahntitel? ``nur_titel``: dahinter höchstens noch vier Wörter, kein Satz."""
    treffer = _MAHNUNG.match(zeile)
    return bool(treffer) and not (nur_titel and len(zeile[treffer.end():].split()) > 4)


def mahnt_im_betreff(betreff: str) -> bool:
    zeile = falten(betreff)
    return bool(_MAHNUNG.search(zeile) or UEBERFAELLIG.search(zeile))


def verneint(text: str) -> bool:
    """„Dieses Dokument ist keine Rechnung“ in einer dieser Sprachen."""
    return bool(_VERNEINT.search(text))


# ---------- Dateiname ----------
def _namen(stamm: str) -> List[str]:
    """„OfertaNr12“ → „oferta nr12“ und „ofertanr12“."""
    stamm = unicodedata.normalize("NFC", stamm)
    getrennt = re.sub(r"(?<=[a-zà-ÿ])(?=[A-ZÀ-Þ])", " ", stamm)
    return [" ".join(re.sub(r"[\W_]+", " ", falten(n)).split()) for n in (getrennt, stamm)]


def name_treffer(stamm: str) -> str:
    """Ausschlusswort im Dateinamen oder ""."""
    namen = _namen(stamm)
    return next((t.group(0) for regel in [_VORAB] + [regel for regel, _ in _KEINE] for name in namen
                 if (t := regel.search(name))), "")


def name_mahnung(stamm: str) -> str:
    return next((t.group(0) for name in _namen(stamm) if (t := _MAHNUNG.search(name))), "")


def name_rechnung(stamm: str) -> bool:
    return any(_NAME_RECHNUNG.search(_VORAB.sub(" ", name)) and not _PF_ALLEIN.search(name) for name in _namen(stamm))
