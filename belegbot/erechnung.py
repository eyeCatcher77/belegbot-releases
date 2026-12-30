"""E-Rechnungen im Anhang: ZUGFeRD erkennen, XML lesen, gleiche Rechnung feststellen.

Nur lesen: PDFs und XMLs werden nie verändert, nie neu geschrieben, und aus einer XML wird nie eine PDF.
ZUGFeRD ab 2.0.1 gilt als E-Rechnung, nicht die Profile MINIMUM und BASIC WL und nicht ZUGFeRD 1.x.
"""

from __future__ import annotations

import io
import logging
import re
import xml.etree.ElementTree as ET  # liest nichts Fremdes selbst, das tut nur xmlsicher  # nosec B405
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Optional, Tuple

from belegbot import xmlsicher

logger = logging.getLogger(__name__)

EMBEDDED_NAMES = {"factur-x.xml", "zugferd-invoice.xml", "xrechnung.xml"}
NOT_EINVOICE = {"MINIMUM", "BASIC WL"}
TEXT_ZEICHEN = 20_000

InvoiceKey = Tuple[str, str, str]   # (Rechnungsnummer, Datum JJJJ-MM-TT, Bruttobetrag 0.00)


@dataclass
class PdfInfo:
    embedded: Optional[bytes] = None   # eingebettete Rechnungs-XML
    embedded_name: str = ""
    profile: str = ""                  # MINIMUM | BASIC WL | BASIC | EN 16931 | EXTENDED | XRECHNUNG | ""
    zugferd1: bool = False
    text: str = ""                     # Text der ersten Seiten, getrennt durch Seitenvorschub (für ``belegart``)

    @property
    def is_einvoice(self) -> bool:
        return self.embedded is not None and not self.zugferd1 and self.profile not in NOT_EINVOICE


def normalize_profile(value: str) -> str:
    v = re.sub(r"[^a-z0-9]", "", (value or "").lower())
    if "minimum" in v:
        return "MINIMUM"
    if "basicwl" in v:
        return "BASIC WL"
    if "extended" in v:
        return "EXTENDED"
    if "xrechnung" in v:
        return "XRECHNUNG"
    if "basic" in v:
        return "BASIC"
    if "en16931" in v or "comfort" in v:
        return "EN 16931"
    return (value or "").strip().upper()


_XMP_LEVEL_RE = re.compile(rb"ConformanceLevel(?:>\s*|\s*=\s*[\"'])([^<\"']+)", re.IGNORECASE)


def _xmp_bytes(reader) -> bytes:
    try:
        meta = reader.trailer["/Root"].get("/Metadata")
        return meta.get_object().get_data() if meta is not None else b""
    except _grenzfehler():
        raise
    except Exception:  # noqa: BLE001 – defekte Metadaten heißen: kein Profil
        return b""


def _grenzfehler() -> tuple:
    """„Zu aufwendig“ statt „unlesbar“ (2d-1): Diese Fehler gehen an den Aufrufer (``pdfpruefung``)."""
    from pypdf.errors import LimitReachedError
    return LimitReachedError, RecursionError, MemoryError


def _text(reader) -> str:
    """Text der ersten drei Seiten, höchstens ``TEXT_ZEICHEN``; ein Scan oder eine unlesbare Seite ergibt ""."""
    seiten = []
    try:
        for nummer in range(min(3, len(reader.pages))):
            seiten.append(reader.pages[nummer].extract_text()[:TEXT_ZEICHEN])
    except _grenzfehler():
        raise
    except Exception as exc:  # noqa: BLE001 – ohne Text entscheidet der Nutzer (Vorschlag)
        if isinstance(exc.__cause__, _grenzfehler()):
            raise exc.__cause__
        logger.info("PDF-Text nicht lesbar: %s", type(exc).__name__)
    return "\f".join(seiten)[:TEXT_ZEICHEN].encode("utf-8", "replace").decode("utf-8")    # keine halben Zeichen


def pdf_info(data: bytes) -> PdfInfo:
    """Eingebettete XML (factur-x.xml, zugferd-invoice.xml, xrechnung.xml) und Profil aus XMP bzw. XML.

    PDFs aus Mails nur über ``pdfpruefung.pdf_pruefen`` auswerten (eigener Prozess, Zeitlimit, engere Grenzen)."""
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        info = PdfInfo()
        for name, contents in reader.attachments.items():      # pypdf liest die Inhalte erst hier
            if name.lower() in EMBEDDED_NAMES and contents:
                info.embedded, info.embedded_name = bytes(contents[0]), name
                break
    except _grenzfehler():
        raise
    except Exception as exc:  # noqa: BLE001 – unlesbare PDF: wie PDF ohne XML behandeln
        if isinstance(exc.__cause__, _grenzfehler()):         # pypdf verpackt RecursionError und MemoryError
            raise exc.__cause__
        logger.info("PDF nicht auswertbar: %s", type(exc).__name__)
        return PdfInfo()
    info.text = _text(reader)
    if info.embedded is None:
        return info
    level = _XMP_LEVEL_RE.search(_xmp_bytes(reader))
    if level:
        info.profile = normalize_profile(level.group(1).decode("utf-8", "replace"))
    root = _parse(info.embedded)
    if root is not None:
        info.zugferd1 = _local(root.tag) == "CrossIndustryDocument"
        if not info.profile:
            guideline = _find_text(root, ("GuidelineSpecifiedDocumentContextParameter", "ID"))
            info.profile = normalize_profile(guideline or "")
    return info


# ---------- XML lesen (CII, UBL, ZUGFeRD 1) ----------
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _parse(data: bytes) -> Optional[ET.Element]:
    return xmlsicher.lies(data)                       # keine DTD/Entitäten aus fremden Mails


def _children(elem: ET.Element, name: str):
    return [c for c in elem if _local(c.tag) == name]


def _find_text(root: ET.Element, path: Tuple[str, ...]) -> Optional[str]:
    """Erster Treffer eines Pfads aus lokalen Namen, beliebig tief beginnend."""
    for start in root.iter():
        if _local(start.tag) != path[0]:
            continue
        nodes = [start]
        for name in path[1:]:
            nodes = [c for n in nodes for c in _children(n, name)]
        for node in nodes:
            if node.text and node.text.strip():
                return node.text.strip()
    return None


def _norm_date(value: Optional[str]) -> Optional[str]:
    digits = re.sub(r"\D", "", value or "")
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}" if len(digits) >= 8 else None


def _norm_amount(value: Optional[str]) -> Optional[str]:
    try:
        return str(Decimal((value or "").strip()).quantize(Decimal("0.01")))
    except (InvalidOperation, ValueError):
        return None


def invoice_key(data: bytes) -> Optional[InvoiceKey]:
    """(Nummer, Datum, Brutto) aus CII, UBL oder ZUGFeRD 1; None, wenn es keine lesbare Rechnungs-XML ist."""
    root = _parse(data)
    if root is None:
        return None
    kind = _local(root.tag)
    if kind == "CrossIndustryInvoice":
        number = _find_text(root, ("ExchangedDocument", "ID"))
        date = _find_text(root, ("ExchangedDocument", "IssueDateTime", "DateTimeString"))
        gross = _find_text(root, ("SpecifiedTradeSettlementHeaderMonetarySummation", "GrandTotalAmount"))
    elif kind == "CrossIndustryDocument":
        number = _find_text(root, ("HeaderExchangedDocument", "ID"))
        date = _find_text(root, ("HeaderExchangedDocument", "IssueDateTime", "DateTimeString"))
        gross = _find_text(root, ("SpecifiedTradeSettlementMonetarySummation", "GrandTotalAmount"))
    elif kind in ("Invoice", "CreditNote"):
        number = next((c.text.strip() for c in _children(root, "ID") if c.text), None)
        date = next((c.text.strip() for c in _children(root, "IssueDate") if c.text), None)
        gross = _find_text(root, ("LegalMonetaryTotal", "TaxInclusiveAmount"))
    else:
        return None
    key = (number, _norm_date(date), _norm_amount(gross))
    return key if all(key) else None


# ---------- E-Rechnungspostfach: Plausibilität und Test-XRechnung ----------
UPLOAD_MAIL_DOMAIN = "uploadmail.datev.de"
_ADDRESS_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def check_erechnung_address(address: str, upload_targets=()) -> str:
    """Leerer Text = plausibel, sonst der Grund in Klartext."""
    address = (address or "").strip()
    if not _ADDRESS_RE.match(address):
        return "Das ist keine gültige Mailadresse."
    if address.lower().endswith("@" + UPLOAD_MAIL_DOMAIN) or address.lower().endswith("." + UPLOAD_MAIL_DOMAIN):
        return ("Das ist eine Upload-Mail-Adresse von DATEV. Upload Mail nimmt keine XML-Rechnungen an; "
                "bitte die Adresse des E-Rechnungspostfachs eintragen.")
    if address.lower() in {(t or "").strip().lower() for t in upload_targets}:
        return "Diese Adresse ist schon als Zieladresse für einen Belegtyp eingetragen."
    return ""


def muster_xrechnung(issue_date: str = "20261211", number: str = "BELEGBOT-TEST-0001") -> bytes:
    """Erfundene Muster-XRechnung (UN/CEFACT CII, XRechnung 3.0) nur zum Test des E-Rechnungspostfachs.

    Alle Angaben sind erfunden; die Rechnung ist ausdrücklich als Test gekennzeichnet und nicht zu buchen.
    """
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
    xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
    xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
  <rsm:ExchangedDocumentContext>
    <ram:BusinessProcessSpecifiedDocumentContextParameter><ram:ID>urn:fdc:peppol.eu:2017:poacc:billing:01:1.0</ram:ID></ram:BusinessProcessSpecifiedDocumentContextParameter>
    <ram:GuidelineSpecifiedDocumentContextParameter><ram:ID>urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0</ram:ID></ram:GuidelineSpecifiedDocumentContextParameter>
  </rsm:ExchangedDocumentContext>
  <rsm:ExchangedDocument>
    <ram:ID>{number}</ram:ID>
    <ram:TypeCode>380</ram:TypeCode>
    <ram:IssueDateTime><udt:DateTimeString format="102">{issue_date}</udt:DateTimeString></ram:IssueDateTime>
    <ram:IncludedNote><ram:Content>TESTRECHNUNG von BelegBot - erfundene Daten, bitte nicht buchen.</ram:Content></ram:IncludedNote>
  </rsm:ExchangedDocument>
  <rsm:SupplyChainTradeTransaction>
    <ram:IncludedSupplyChainTradeLineItem>
      <ram:AssociatedDocumentLineDocument><ram:LineID>1</ram:LineID></ram:AssociatedDocumentLineDocument>
      <ram:SpecifiedTradeProduct><ram:Name>Testposition (erfunden)</ram:Name></ram:SpecifiedTradeProduct>
      <ram:SpecifiedLineTradeAgreement><ram:NetPriceProductTradePrice><ram:ChargeAmount>10.00</ram:ChargeAmount></ram:NetPriceProductTradePrice></ram:SpecifiedLineTradeAgreement>
      <ram:SpecifiedLineTradeDelivery><ram:BilledQuantity unitCode="C62">1</ram:BilledQuantity></ram:SpecifiedLineTradeDelivery>
      <ram:SpecifiedLineTradeSettlement>
        <ram:ApplicableTradeTax><ram:TypeCode>VAT</ram:TypeCode><ram:CategoryCode>S</ram:CategoryCode><ram:RateApplicablePercent>19</ram:RateApplicablePercent></ram:ApplicableTradeTax>
        <ram:SpecifiedTradeSettlementLineMonetarySummation><ram:LineTotalAmount>10.00</ram:LineTotalAmount></ram:SpecifiedTradeSettlementLineMonetarySummation>
      </ram:SpecifiedLineTradeSettlement>
    </ram:IncludedSupplyChainTradeLineItem>
    <ram:ApplicableHeaderTradeAgreement>
      <ram:BuyerReference>TEST</ram:BuyerReference>
      <ram:SellerTradeParty>
        <ram:Name>Muster Lieferant GmbH (erfunden)</ram:Name>
        <ram:DefinedTradeContact><ram:PersonName>Testkontakt</ram:PersonName><ram:EmailURIUniversalCommunication><ram:URIID>rechnung@lieferant.example</ram:URIID></ram:EmailURIUniversalCommunication></ram:DefinedTradeContact>
        <ram:PostalTradeAddress><ram:PostcodeCode>12345</ram:PostcodeCode><ram:LineOne>Beispielweg 1</ram:LineOne><ram:CityName>Musterstadt</ram:CityName><ram:CountryID>DE</ram:CountryID></ram:PostalTradeAddress>
        <ram:URIUniversalCommunication><ram:URIID schemeID="EM">rechnung@lieferant.example</ram:URIID></ram:URIUniversalCommunication>
      </ram:SellerTradeParty>
      <ram:BuyerTradeParty>
        <ram:Name>Muster Empfaenger GmbH (erfunden)</ram:Name>
        <ram:PostalTradeAddress><ram:PostcodeCode>12345</ram:PostcodeCode><ram:LineOne>Beispielweg 2</ram:LineOne><ram:CityName>Musterstadt</ram:CityName><ram:CountryID>DE</ram:CountryID></ram:PostalTradeAddress>
        <ram:URIUniversalCommunication><ram:URIID schemeID="EM">empfang@empfaenger.example</ram:URIID></ram:URIUniversalCommunication>
      </ram:BuyerTradeParty>
    </ram:ApplicableHeaderTradeAgreement>
    <ram:ApplicableHeaderTradeDelivery/>
    <ram:ApplicableHeaderTradeSettlement>
      <ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>
      <ram:SpecifiedTradeSettlementPaymentMeans><ram:TypeCode>1</ram:TypeCode></ram:SpecifiedTradeSettlementPaymentMeans>
      <ram:ApplicableTradeTax><ram:CalculatedAmount>1.90</ram:CalculatedAmount><ram:TypeCode>VAT</ram:TypeCode><ram:BasisAmount>10.00</ram:BasisAmount><ram:CategoryCode>S</ram:CategoryCode><ram:RateApplicablePercent>19</ram:RateApplicablePercent></ram:ApplicableTradeTax>
      <ram:SpecifiedTradePaymentTerms><ram:Description>Testrechnung, keine Zahlung</ram:Description></ram:SpecifiedTradePaymentTerms>
      <ram:SpecifiedTradeSettlementHeaderMonetarySummation>
        <ram:LineTotalAmount>10.00</ram:LineTotalAmount>
        <ram:TaxBasisTotalAmount>10.00</ram:TaxBasisTotalAmount>
        <ram:TaxTotalAmount currencyID="EUR">1.90</ram:TaxTotalAmount>
        <ram:GrandTotalAmount>11.90</ram:GrandTotalAmount>
        <ram:DuePayableAmount>11.90</ram:DuePayableAmount>
      </ram:SpecifiedTradeSettlementHeaderMonetarySummation>
    </ram:ApplicableHeaderTradeSettlement>
  </rsm:SupplyChainTradeTransaction>
</rsm:CrossIndustryInvoice>
""".encode("utf-8")
