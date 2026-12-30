"""Stufe 2p: Rechnungen in zwölf weiteren Sprachen. Alle Muster sind erfunden und entstehen im Test."""

from __future__ import annotations

import time

import pytest

from belegbot import belegart
from belegbot import erkennung as er
from belegbot import models as m
from belegbot.mail.imap_fetch import uid_search_profile
from belegbot.mail.smtp_send import SendResult
from belegbot.pipeline import collect, fetch_suggestion_headers, run
from tests.conftest import fetch_from, make_account, make_context, make_profile
from tests.mailservers import IMAP_LOGIN_SECRET, build_mail
from tests.pdf_hilfe import rechnung, rechnung_pdf, sprach_pdf, text_pdf
from tests.test_imap import FakeMail, _profile, _settings

PDF_T = "application/pdf"
FIRMA = ["Muster Company", "Example Street 1, 1234 Sampletown"]

# je Sprache: Rechnungsangaben (Nummer, Datum, Steuer, Betrag), Titel und Betreff
SPRACHEN = {
    "fr": dict(angaben=["Numéro de facture : F-2026-12", "Date : 01/12/2026", "TVA 20 % 20,00 €", "Montant total : 120,00 €"],
               rechnung=["Facture", "FACTURE N° F-12", "Facture d'acompte", "Quittance"],
               gutschrift=["Facture d'avoir", "Avoir n° A-3", "Facture rectificative"],
               proforma=["Facture pro forma", "FACTURE PROFORMA n° 12", "Facture pro-forma"],
               keine={"Devis n° 17": "Angebot", "Confirmation de commande": "Auftragsbestätigung",
                      "Bon de commande": "Bestellung", "Bon de livraison": "Lieferschein"},
               betreff="Votre facture de décembre", betreff_keine="Confirmation de commande 55"),
    "it": dict(angaben=["Numero fattura: IT-2026-12", "Data: 01/12/2026", "IVA 22 % 22,00 €", "Importo totale: 122,00 €"],
               rechnung=["Fattura", "FATTURA n. 12/2026", "Fattura elettronica", "Ricevuta fiscale"],
               gutschrift=["Nota di credito", "NOTA DI CREDITO n. 3"],
               proforma=["Fattura proforma", "Fattura pro-forma n. 12", "Avviso di parcella"],
               keine={"Preventivo": "Angebot", "Offerta n. 17": "Angebot", "Conferma d'ordine": "Auftragsbestätigung",
                      "Documento di trasporto": "Lieferschein"},
               betreff="La tua fattura di dicembre", betreff_keine="Conferma d’ordine 55"),
    "es": dict(angaben=["Número de factura: ES-2026-12", "Fecha: 01/12/2026", "IVA 21 % 21,00 €", "Importe total: 121,00 €"],
               rechnung=["Factura", "FACTURA Nº 12/2026", "Factura simplificada", "Recibo"],
               gutschrift=["Factura rectificativa", "Factura de abono", "Nota de crédito"],
               proforma=["Factura proforma", "FACTURA PRO FORMA 12"],
               keine={"Presupuesto": "Angebot", "Confirmación de pedido": "Auftragsbestätigung", "Albarán": "Lieferschein"},
               betreff="Su factura de diciembre", betreff_keine="Confirmación del pedido 55"),
    "nl": dict(angaben=["Factuurnummer: NL-2026-12", "Factuurdatum: 01-12-2026", "BTW 21 % € 21,00", "Totaalbedrag: € 121,00"],
               rechnung=["Factuur", "FACTUUR nr. 12", "Kwitantie"], gutschrift=["Creditnota", "Creditfactuur"],
               proforma=["Pro forma factuur", "Proformafactuur", "Factuur pro-forma"],
               keine={"Offerte": "Angebot", "Orderbevestiging": "Auftragsbestätigung", "Pakbon": "Lieferschein"},
               betreff="Uw factuur van december", betreff_keine="Orderbevestiging 55"),
    "pl": dict(angaben=["Numer faktury: FV/12/2026", "Data wystawienia: 2026-12-01", "VAT 23 % 23,00 zł", "Kwota do zapłaty: 123,00 zł"],
               rechnung=["Faktura", "FAKTURA VAT nr FV/12/2026", "Faktura zaliczkowa", "Paragon"],
               gutschrift=["Faktura korygująca"],
               proforma=["Faktura pro forma", "FAKTURA PROFORMA nr PF/1/2026", "Pro forma faktura"],
               keine={"Oferta": "Angebot", "Potwierdzenie zamówienia": "Auftragsbestätigung"},
               betreff="Twoja faktura za grudzień", betreff_keine="Potwierdzenie zamówienia 55"),
    "pt": dict(angaben=["Número da fatura: FT 2026/12", "Data: 01-12-2026", "IVA 23 % 23,00 €", "Valor total: 123,00 €"],
               rechnung=["Fatura", "FATURA N.º 12", "Factura", "Fatura-recibo", "Fatura simplificada", "Recibo"],
               gutschrift=["Nota de crédito"],
               proforma=["Fatura pró-forma", "Fatura proforma", "Factura pro forma 12"],
               keine={"Orçamento": "Angebot", "Confirmação de encomenda": "Auftragsbestätigung",
                      "Nota de encomenda": "Bestellung", "Guia de remessa": "Lieferschein"},
               betreff="A sua fatura de dezembro", betreff_keine="Confirmação de encomenda 55"),
    "da": dict(angaben=["Fakturanummer: DK-12", "Dato: 01.12.2026", "Moms 25 % 25,00 kr.", "Beløb i alt: 125,00 kr."],
               rechnung=["Faktura", "FAKTURA nr. 12", "Kvittering"], gutschrift=["Kreditnota"],
               proforma=["Proformafaktura", "Proforma-faktura", "Pro forma faktura"],
               keine={"Tilbud": "Angebot", "Ordrebekræftelse": "Auftragsbestätigung", "Følgeseddel": "Lieferschein"},
               betreff="Din faktura for december", betreff_keine="Ordrebekræftelse 55"),
    "sv": dict(angaben=["Fakturanummer: SE-12", "Fakturadatum: 2026-12-01", "Moms 25 % 25,00 kr", "Totalt belopp: 125,00 kr"],
               rechnung=["Faktura", "FAKTURA nr 12", "Kvitto"], gutschrift=["Kreditfaktura", "Kreditnota"],
               proforma=["Proformafaktura", "Pro forma-faktura"],
               keine={"Offert": "Angebot", "Orderbekräftelse": "Auftragsbestätigung", "Följesedel": "Lieferschein"},
               betreff="Din faktura för december", betreff_keine="Orderbekräftelse 55"),
    "no": dict(angaben=["Fakturanummer: NO-12", "Dato: 01.12.2026", "MVA 25 % kr 250,00", "Beløp: kr 1 250,-"],
               rechnung=["Faktura", "FAKTURA nr. 12", "Kvittering"], gutschrift=["Kreditnota"],
               proforma=["Proformafaktura", "Proforma faktura"],
               keine={"Tilbud": "Angebot", "Ordrebekreftelse": "Auftragsbestätigung", "Pakkseddel": "Lieferschein"},
               betreff="Din faktura for desember", betreff_keine="Ordrebekreftelse 55"),
    "cs": dict(angaben=["Číslo faktury: 20260012", "Datum vystavení: 1. 12. 2026", "DPH 21 % 210 Kč", "Celkem: 1 210 Kč"],
               rechnung=["Faktura", "FAKTURA č. 20260012", "Faktura – daňový doklad", "Daňový doklad", "Účtenka"],
               gutschrift=["Dobropis", "Opravný daňový doklad"],
               proforma=["Zálohová faktura", "ZÁLOHOVÁ FAKTURA č. 12", "Proforma faktura"],
               keine={"Nabídka": "Angebot", "Objednávka": "Bestellung", "Potvrzení objednávky": "Auftragsbestätigung",
                      "Dodací list": "Lieferschein"},
               betreff="Vaše faktura za prosinec", betreff_keine="Potvrzení objednávky 55"),
    "tr": dict(angaben=["Fatura Numarası: TR2026000012", "Tarih: 01.12.2026", "KDV % 20 20,00 TL", "Toplam tutar: 120,00 TL"],
               rechnung=["Fatura", "FATURA NO: TR12", "e-Fatura", "e-Arşiv Fatura", "Serbest Meslek Makbuzu"],
               gutschrift=["İade Faturası", "İADE FATURASI"],
               proforma=["Proforma Fatura", "PROFORMA FATURA No 12"],
               keine={"Teklif": "Angebot", "TEKLİF": "Angebot", "Sipariş Onayı": "Auftragsbestätigung",
                      "Sevk İrsaliyesi": "Lieferschein"},
               betreff="Aralık ayı faturanız", betreff_keine="Sipariş onayı 55"),
    "hu": dict(angaben=["Számla sorszáma: HU-2026/12", "Kelte: 2026. 12. 01.", "ÁFA 27 % 2 700 Ft", "Fizetendő összesen: 12 700 Ft"],
               rechnung=["Számla", "SZÁMLA", "Előlegszámla", "Nyugta"],
               gutschrift=["Helyesbítő számla", "Jóváíró számla", "Módosító számla", "Sztornó számla"],
               proforma=["Díjbekérő", "DÍJBEKÉRŐ", "Proforma számla"],
               keine={"Árajánlat": "Angebot", "Ajánlat": "Angebot", "Megrendelés visszaigazolása": "Auftragsbestätigung",
                      "Rendelés-visszaigazolás": "Auftragsbestätigung", "Szállítólevél": "Lieferschein"},
               betreff="Decemberi számlája elkészült", betreff_keine="Rendelés visszaigazolás 55"),
}
ALLE = list(SPRACHEN)


def _faelle(art):
    return [pytest.param(s, titel, id=f"{s}-{titel}") for s in ALLE for titel in SPRACHEN[s][art]]


KEINE = [pytest.param(s, titel, name, id=f"{s}-{titel}") for s in ALLE for titel, name in SPRACHEN[s]["keine"].items()]


def _ohne_nummer(sprache):
    """Wie auf echten Angeboten: Datum, Steuer und Summe, aber keine Rechnungsnummer."""
    return SPRACHEN[sprache]["angaben"][1:]


def _anhang(tmp_path, zeilen, name="Dokument1.pdf"):
    raw = build_mail(attachments=[(name, zeilen if isinstance(zeilen, bytes) else sprach_pdf(zeilen), PDF_T)])
    return next(b for b in collect(make_context(tmp_path, fetch=fetch_from({"acc-1": [raw]}))) if b.kind != "mailtext")


# ---------- Testmatrix je Sprache: ein Anhang, neutraler Dateiname ----------
@pytest.mark.parametrize("sprache, titel", _faelle("rechnung") + _faelle("gutschrift"))
def test_invoice_and_credit_note_are_sent(tmp_path, sprache, titel):
    beleg = _anhang(tmp_path, FIRMA + [titel] + SPRACHEN[sprache]["angaben"])
    assert (beleg.status, beleg.detail, beleg.selected) == (m.NEU, "", True)


@pytest.mark.parametrize("mit_nummer", [False, True], ids=["ohne", "mit-nummer"])
@pytest.mark.parametrize("sprache, titel", _faelle("proforma"))
def test_proforma_and_prepayment_are_never_invoices(tmp_path, sprache, titel, mit_nummer):
    """Auch mit einer „Rechnungsnummer“: Pro forma und Vorauszahlung gehen in jeder Sprache vor."""
    angaben = SPRACHEN[sprache]["angaben"] if mit_nummer else _ohne_nummer(sprache)
    beleg = _anhang(tmp_path, FIRMA + [titel] + angaben)
    assert beleg.status == m.BEIGABE and not beleg.selected
    assert beleg.detail.startswith("Proforma-Rechnung („") and beleg.detail.endswith("“) – keine Rechnung")


@pytest.mark.parametrize("sprache, titel, name", KEINE)
def test_quote_order_and_delivery_note_are_supplements(tmp_path, sprache, titel, name):
    beleg = _anhang(tmp_path, FIRMA + [titel] + _ohne_nummer(sprache))
    assert beleg.status == m.BEIGABE and beleg.detail.startswith(f"{name} („") and not beleg.selected


@pytest.mark.parametrize("sprache", ALLE)
def test_title_without_details_stays_a_suggestion(tmp_path, sprache):
    beleg = _anhang(tmp_path, FIRMA + [SPRACHEN[sprache]["rechnung"][0], "Lorem ipsum dolor sit amet"])
    assert (beleg.status, beleg.detail) == (m.VORSCHLAG, "Rechnungstitel, aber zu wenige Rechnungsangaben")


@pytest.mark.parametrize("sprache", ALLE)
def test_details_without_title_stay_a_suggestion(tmp_path, sprache):
    """Strenger als im Deutschen: Ohne Titel könnte es eine Mahnung in dieser Sprache sein."""
    assert _anhang(tmp_path, FIRMA + SPRACHEN[sprache]["angaben"]).status == m.VORSCHLAG


@pytest.mark.parametrize("sprache", ALLE)
def test_quote_with_invoice_number_stays_a_suggestion(tmp_path, sprache):
    titel = next(iter(SPRACHEN[sprache]["keine"]))
    beleg = _anhang(tmp_path, FIRMA + [titel] + SPRACHEN[sprache]["angaben"])
    assert beleg.status == m.VORSCHLAG and "enthält aber eine Rechnungsnummer" in beleg.detail


# ---------- Pro forma: Schreibweisen und Stellen ----------
@pytest.mark.parametrize("zeilen", [["FAKTURA", "PRO FORMA"], ["PRO FORMA", "FAKTURA"], ["Faktura nr 12 (pro forma)"],
                                    ["Faktura", "Muster Company", "Pro forma"], ["Faktura", "Dotyczy: faktura pro forma 5"],
["Faktura", "Firma", "Faktura proforma nr 5"]],
                         ids=" ".join)
def test_proforma_beside_the_title_is_never_sent(tmp_path, zeilen):
    beleg = _anhang(tmp_path, FIRMA + zeilen + SPRACHEN["pl"]["angaben"])
    assert beleg.status in (m.BEIGABE, m.VORSCHLAG) and not beleg.selected, beleg.detail


@pytest.mark.parametrize("sprache, satz", [
    ("cs", "Toto není daňový doklad."), ("pl", "Niniejszy dokument nie jest fakturą."), ("pt", "Este documento não serve de fatura."),
    ("it", "Il presente documento non costituisce fattura."), ("nl", "Dit is geen officiële factuur."),
    ("fr", "Document sans valeur comptable."), ("es", "Documento que no tiene validez fiscal."),
    ("tr", "Bu belge fatura yerine geçmez."), ("sv", "Detta är inte en faktura.")])
def test_document_that_denies_being_an_invoice(tmp_path, sprache, satz):
    daten = SPRACHEN[sprache]
    beleg = _anhang(tmp_path, FIRMA + [daten["rechnung"][0]] + daten["angaben"] + [satz])
    assert (beleg.status, beleg.detail) == (m.VORSCHLAG, "bezeichnet sich selbst als „keine Rechnung“")


@pytest.mark.parametrize("sprache, titel", [
    ("it", "Sollecito di pagamento"), ("nl", "Aanmaning"), ("pl", "Wezwanie do zapłaty"), ("da", "Rykker"), ("no", "Purring"),
    ("sv", "Betalningspåminnelse"), ("cs", "Upomínka"), ("hu", "Fizetési felszólítás"), ("fr", "Lettre de relance"),
    ("fr", "Mise en demeure"), ("es", "Recordatorio de pago"), ("pt", "Carta de cobrança"), ("tr", "Ödeme hatırlatması")])
def test_reminder_listing_the_invoice_is_a_supplement(tmp_path, sprache, titel):
    daten = SPRACHEN[sprache]                                                                # seit 2q nie senden
    assert _anhang(tmp_path, FIRMA + [titel, daten["rechnung"][0]] + daten["angaben"]).status == m.BEIGABE


# ---------- Schreibweisen ohne Akzente, Sperrschrift, zweisprachig ----------
@pytest.mark.parametrize("sprache, titel, status", [
    ("hu", "SZAMLA", m.NEU), ("fr", "RECU", m.NEU), ("fr", "Reçu", m.NEU), ("tr", "IADE FATURASI", m.NEU),
    ("pl", "Faktura korygujaca", m.NEU), ("pl", "F A K T U R A", m.NEU), ("cs", "ZALOHOVA FAKTURA", m.BEIGABE),
    ("hu", "Dijbekero", m.BEIGABE), ("pt", "Fatura pró forma", m.BEIGABE), ("pt", "Orcamento", m.BEIGABE),
    ("da", "Ordrebekraeftelse", m.BEIGABE), ("fr", "Facture / Invoice", m.NEU), ("pl", "Faktura / Invoice", m.NEU)])
def test_spelling_variants(tmp_path, sprache, titel, status):
    beleg = _anhang(tmp_path, FIRMA + [titel] + _ohne_nummer(sprache))
    assert beleg.status == status, beleg.detail


# ---------- Ganzwort-Regel: Alltagstexte ----------
ALLTAG = [
    ["La fatturazione elettronica cambia dal 01/12/2026", "Totale abbonati: 120,00"],
    ["La facturation électronique", "La manufacture de Lyon, total 120,00 le 01/12/2026, TVA 20 %"],
    ["Manufactura y facturación", "La manufactura creció un 12,00 el 01/12/2026", "IVA"],
    ["Bankszámlaszám: 12345678-12345678", "Bankszámla egyenlege 2026. 12. 01. összesen 12 700 Ft"],
    ["Számlaszám: 12345678", "Összesen: 12 700 Ft", "2026. 12. 01."],
    ["Avoir raison", "Nous allons avoir 120,00 € de TVA en total le 01/12/2026"],
    ["Paragon", "Our company news, total 120.00, December 1, 2026"],
    ["Kvittering for tilmelding", "Vi har modtaget din tilmelding 01.12.2026"],
    ["Reçu par la poste", "le 01/12/2026, total 120,00"],
    ["Faktura betales senest 01.12.2026 og moms er 25,00 i alt"],
    ["Rachunek bankowy", "Kwota 120,00 zł, 01.12.2026"],
    ["For egen regning", "Beløb i alt 120,00 kr. 01.12.2026, moms"],
    ["Faktura-service: 20 % rabat", "Beløb 120,00 kr. inkl. moms, 01.12.2026"],
    ["Abono para plantas", "Total 120,00 € IVA 01/12/2026"],
]


@pytest.mark.parametrize("zeilen", ALLTAG, ids=lambda z: z[0])
def test_everyday_text_is_no_invoice(zeilen):
    assert belegart.einordnen("\n".join(zeilen)).art != belegart.RECHNUNG


@pytest.mark.parametrize("betreff", [
    "Fatturazione elettronica: novità", "La manufacture recrute", "Bankszámla megnyitása", "Manufactura 2026",
    "Nous voulons avoir votre avis", "Paragon Newsletter", "Fakturaservice", "Rekibokken"])
def test_partial_words_in_subjects_are_no_invoice_mail(betreff):
    assert not er.is_invoice_like(betreff, er.load_library().rechnungswoerter)


def test_german_and_english_documents_ignore_foreign_rules():
    for zeilen in (rechnung(), rechnung("G-1", "Gutschrift") + ["Offerte 12 liegt bei", "AfA und Devis"],
                   ["Sample Ltd", "Invoice", "Invoice number: INV-7", "Total: 119.00", "by the way (btw), 2026-12-01"]):
        assert belegart.einordnen("\n".join(zeilen)).art == belegart.RECHNUNG
    assert belegart.einordnen("\n".join(["Muster GmbH", "Pro forma", "Termin 01.12.2026"])).art == belegart.UNKLAR


# ---------- Dateiname: nur Zusatzsignal ----------
SCAN = text_pdf([])


@pytest.mark.parametrize("name, daten, status, grund", [
    ("preventivo_12.pdf", SCAN, m.BEIGABE, "Dateiname enthält „preventivo“ – keine Rechnung"),
    ("Orderbekräftelse.pdf", SCAN, m.BEIGABE, "Dateiname enthält „orderbekraftelse“ – keine Rechnung"),
    ("Díjbekérő-12.pdf", SCAN, m.BEIGABE, "Dateiname enthält „dijbekero“ – keine Rechnung"),
    ("faktura_proforma_12.pdf", SCAN, m.BEIGABE, "Dateiname enthält „proforma“ – keine Rechnung"),
    ("zalohova-faktura.pdf", SCAN, m.BEIGABE, "Dateiname enthält „zalohova faktura“ – keine Rechnung"),
    ("Fattura_12.pdf", SCAN, m.VORSCHLAG, belegart.OHNE_TEXT),
    ("Faktura_12.pdf", FIRMA + ["Lorem ipsum dolor sit amet"], m.VORSCHLAG, belegart.NICHT_EINDEUTIG),
    ("Fattura_e_preventivo.pdf", SCAN, m.VORSCHLAG, belegart.OHNE_TEXT),
    ("Oferta.pdf", FIRMA + ["Faktura"] + SPRACHEN["pl"]["angaben"], m.VORSCHLAG,
     "Inhalt sieht nach Rechnung aus, der Dateiname enthält „oferta“"),
])
def test_file_name_is_only_an_additional_signal(tmp_path, name, daten, status, grund):
    beleg = _anhang(tmp_path, daten, name)
    assert (beleg.status, beleg.detail) == (status, grund)


# ---------- Mailtext ----------
def _mailtext(tmp_path, betreff, zeilen, anhaenge=()):
    html = "<html><body>" + "".join(f"<p>{z}</p>" for z in zeilen) + "</body></html>"
    raw = build_mail(subject=betreff, text="Lorem ipsum dolor sit amet, consetetur sadipscing elitr sed diam.", html=html,
                     attachments=list(anhaenge))
    ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": [raw]}), profiles=[make_profile(subject_filter="")])
    return next(b for b in collect(ctx) if b.kind == "mailtext")


@pytest.mark.parametrize("sprache", ALLE)
def test_mail_text_invoice_is_sent(tmp_path, sprache):
    daten = SPRACHEN[sprache]
    beleg = _mailtext(tmp_path, daten["betreff"], [daten["rechnung"][0]] + daten["angaben"])
    assert (beleg.status, beleg.detail) == (m.NEU, "")


@pytest.mark.parametrize("sprache", ALLE)
def test_mail_text_order_confirmation_and_proforma_are_supplements(tmp_path, sprache):
    daten = SPRACHEN[sprache]
    for betreff in (daten["betreff_keine"], daten["proforma"][0]):
        beleg = _mailtext(tmp_path, betreff, ["Lorem ipsum"] + _ohne_nummer(sprache))
        assert beleg.status == m.BEIGABE and beleg.detail.endswith("“) – keine Rechnung"), (betreff, beleg.detail)


def test_mail_text_proforma_with_invoice_number_is_never_sent(tmp_path):
    beleg = _mailtext(tmp_path, "Faktura pro forma 12", ["Faktura pro forma"] + SPRACHEN["pl"]["angaben"])
    assert beleg.status == m.BEIGABE


@pytest.mark.parametrize("sprache", ALLE)
def test_mail_text_notice_without_tax_stays_a_suggestion(tmp_path, sprache):
    daten = SPRACHEN[sprache]
    beleg = _mailtext(tmp_path, daten["betreff"], ["Lorem ipsum"] + [daten["angaben"][i] for i in (0, 1, 3)])
    assert (beleg.status, beleg.detail) == (m.VORSCHLAG, "fremdsprachige Rechnungsmail ohne Steuerangabe")


def test_mail_text_beside_an_attachment_stays_a_suggestion(tmp_path):
    daten = SPRACHEN["it"]
    beleg = _mailtext(tmp_path, daten["betreff"], daten["rechnung"][:1] + daten["angaben"],
                      [("Preventivo.pdf", sprach_pdf(FIRMA + ["Preventivo"]), PDF_T)])
    assert (beleg.status, beleg.detail) == (m.VORSCHLAG, "fremdsprachige Rechnungsmail mit Anhang, bitte prüfen")


# ---------- Mail-Filter: Auffangnetz „Vorschläge“ ----------
@pytest.mark.parametrize("sprache", ALLE)
def test_subject_is_found_as_invoice_mail(sprache):
    betreff, woerter = SPRACHEN[sprache]["betreff"], er.load_library().rechnungswoerter
    assert er.is_invoice_like(betreff, woerter)
    assert all(wort in betreff for wort in er.invoice_words_in(betreff, woerter))      # taugt als Betreff-Filter eines Profils


def test_suggestions_against_pymap(imap_server):
    betreffs = [SPRACHEN[s]["betreff"] for s in ALLE] + ["Ihre Rechnung 4713"]
    fremd = ["Fatturazione elettronica: novità", "Neuigkeiten", "Bankszámla megnyitása"]
    for nr, betreff in enumerate(betreffs + fremd):
        imap_server.append(build_mail(sender="Abo <r@abo.example.org>", subject=betreff, message_id=f"<p{nr}@abo.example.org>"))
    gefunden = {h.subject for h in fetch_suggestion_headers(
        make_account(imap_port=imap_server.port), IMAP_LOGIN_SECRET, m.AppSettings(), er.load_library().rechnungswoerter)}
    assert set(betreffs) <= gefunden and not gefunden & set(fremd)


@pytest.mark.parametrize("utf8", [False, True])
def test_many_subject_words_are_searched_in_small_groups(utf8):
    mail = FakeMail({"w3": [b"4"], "w14": [b"9"], "Számla": [b"7"]}, utf8=utf8)
    typ, data = uid_search_profile(mail, _profile(subject=",".join([f"w{i}" for i in range(15)] + ["Számla"])), _settings())
    assert typ == "OK" and data == [b"4 7 9"]
    assert len(mail.searches) == (2 if utf8 else 3) and all(args.count("SUBJECT") <= 10 for args, _ in mail.searches)


# ---------- Zusammenspiel mit 2j/2l: Schutzfunktionen gelten unverändert ----------
def _lauf(tmp_path, raw, listen=()):
    gesendet = []
    ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": [raw]}))
    ctx.conf.listen = list(listen)
    ctx.send = lambda account, password, ziel, pfad, *a: gesendet.append(pfad.read_bytes()) or SendResult("gesendet", 250, "")
    return run(ctx).belege, gesendet


FATTURA = sprach_pdf(FIRMA + ["Fattura"] + SPRACHEN["it"]["angaben"])
PREVENTIVO = sprach_pdf(FIRMA + ["Preventivo"] + _ohne_nummer("it"))


def test_only_the_foreign_invoice_is_sent(tmp_path):
    belege, gesendet = _lauf(tmp_path, build_mail(attachments=[("a.pdf", FATTURA, PDF_T), ("b.pdf", PREVENTIVO, PDF_T),
                                                               ("c.pdf", rechnung_pdf(), PDF_T)]))
    assert gesendet == [FATTURA, rechnung_pdf()]
    assert [b.status for b in belege] == [m.GESENDET, m.BEIGABE, m.GESENDET]


@pytest.mark.parametrize("kw, listen, status", [
    (dict(auth="fail"), [], m.VORSCHLAG),
    (dict(sender="DATEV <noreply@datev.de>"), [], m.DATEV),                                       # leak-gate: ok
    ({}, [m.ListenEintrag("Sammelblatt", m.LISTE_NIE)], m.BEIGABE),
    ({}, [m.ListenEintrag("Sammelblatt", m.LISTE_VORSCHLAG)], m.VORSCHLAG),
])
def test_protections_are_unchanged(tmp_path, kw, listen, status):
    belege, gesendet = _lauf(tmp_path, build_mail(attachments=[("Sammelblatt.pdf", FATTURA, PDF_T)], **kw), listen)
    assert [b.status for b in belege] == [status] and gesendet == []


def test_foreign_title_can_be_released_and_learned(tmp_path):
    """Das gelernte Stichwort ist der Titel aus dem Dokument, nicht die deutsche Bezeichnung."""
    raw = build_mail(attachments=[("b.pdf", PREVENTIVO, PDF_T)])
    belege, _ = _lauf(tmp_path, raw)
    assert belege[0].stichwort_fest == belege[0].titel == "Preventivo"
    assert belege[0].detail == "Angebot („Preventivo“) – keine Rechnung"
    belege, gesendet = _lauf(tmp_path, raw, [m.ListenEintrag("Preventivo", m.LISTE_VORSCHLAG)])
    assert belege[0].status == m.VORSCHLAG and gesendet == []


# ---------- Wortlisten ----------
def test_every_language_is_complete():
    from belegbot import sprachen
    assert {s.kuerzel for s in sprachen.SPRACHEN} == set(ALLE) and len(sprachen.SPRACHEN) == 12
    for s in sprachen.SPRACHEN:
        assert s.name and s.rechnung and s.gutschrift and s.vorab and s.nummer and s.steuer and s.betrag and s.betreff, s.kuerzel
        assert set(s.keine.values()) <= {"Angebot", "Auftragsbestätigung", "Bestellung", "Lieferschein"}
        assert {"Angebot", "Auftragsbestätigung"} <= set(s.keine.values())


def test_foreign_patterns_stay_fast():
    start = time.monotonic()
    for zeichen in ("faktura ", "facture n° ", "numero de ", "pro forma ", "celkem ", "totale ", "szamla ", "iva ", "1 ", "fatura"):
        belegart.einordnen("Faktura\nmoms\n" + zeichen * 30_000, zeichen * 300)
        belegart.einordnen_mail(zeichen * 30_000, zeichen * 300)
        er.is_invoice_like(zeichen * 300, er.load_library().rechnungswoerter)
    assert time.monotonic() - start < 20
