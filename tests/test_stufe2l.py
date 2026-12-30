"""Stufe 2l: Nach DUo gehen nur Rechnungen. Alle Muster sind erfunden und entstehen im Test."""

from __future__ import annotations

import io
import json
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel, QPushButton

from belegbot import belegart, pdfpruefung
from belegbot import models as m
from belegbot.ledger import IN_ARBEIT
from belegbot.mail.smtp_send import SendResult
from belegbot.pipeline import collect, run, send_selected
from belegbot.store import load_config, save_config
from belegbot.ui import dry_run
from belegbot.ui.dry_run import DryRunDialog
from belegbot.ui.stichwort_listen import (
    TRIFFT_RECHNUNGEN, ZU_KURZ, StichwortDialog, StichwortListen, StichwortListenDialog, pruefe_begriff,
)
from tests.conftest import fetch_from, make_context, make_profile
from tests.erechnung_fixtures import cii_xml, zugferd_pdf
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung, rechnung_pdf, text_pdf
from tests.test_ui_accessibility import _beleg, _unnamed

ECHTE_FRAGE = dry_run.frage_inhalt          # conftest ersetzt sie je Test
PDF_T = "application/pdf"
BETRAEGE = ["Datum: 01.12.2026", "Musterware 100,00 EUR", "zzgl. 19 % MwSt. 19,00 EUR", "Gesamtbetrag: 119,00 EUR",
            "USt-IdNr. DE000000000", "Zahlbar innerhalb von 14 Tagen"]
KOPF = ["Muster Lieferant GmbH", "Beispielweg 1, 12345 Musterstadt"]
VERTRAG = ["Dienstleistungsvertrag", "zwischen Muster GmbH und Firma Beispiel", "§ 1 Gegenstand",
           "Die monatliche Vergütung beträgt 100,00 EUR zzgl. 19 % MwSt."]
MIETVERTRAG = ["Mietvertrag über Gewerberäume", "zwischen Muster GmbH und Firma Beispiel", "Miete gesamt: 1.000,00 EUR"]
AUFTRAG = KOPF + ["Auftragsbestätigung Nr. AB-77"] + BETRAEGE
AGB = ["Allgemeine Geschäftsbedingungen", "der Muster Lieferant GmbH", "§ 1 Geltungsbereich",
       "§ 2 Rechnungen sind innerhalb von 14 Tagen zahlbar. Alle Preise enthalten die gesetzliche Umsatzsteuer."]
SCAN = text_pdf([])


def _ctx(tmp_path, *raws, gesendet=None, **kw):
    ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": list(raws)}), **kw)
    ctx.send = lambda account, password, ziel, pfad, *a: (
        (gesendet if gesendet is not None else []).append(pfad.read_bytes()) or SendResult("gesendet", 250, ""))
    return ctx


def _mail(*anhaenge, **kw):
    return build_mail(attachments=[(name, daten if isinstance(daten, bytes) else text_pdf(daten), PDF_T)
                                   for name, daten in anhaenge], **kw)


def _anhang(tmp_path, *anhaenge, listen=(), **kw):
    """Belege der Anhänge einer Mail (ohne einen möglichen Mailtext)."""
    ctx = _ctx(tmp_path, _mail(*anhaenge), **kw)
    ctx.conf.listen = list(listen)
    return [b for b in collect(ctx) if b.kind != "mailtext"]


# ---------- Befund: Beigaben wurden nur am Dateinamen erkannt ----------
def test_befund_only_the_invoice_is_sent(tmp_path):
    gesendet = []
    raw = _mail(("Rechnung.pdf", rechnung_pdf()), ("Vertrag.pdf", VERTRAG), ("Auftragsbestaetigung.pdf", AUFTRAG),
                ("Dokument1.pdf", AGB))
    report = run(_ctx(tmp_path, raw, gesendet=gesendet))
    assert [b.status for b in report.belege] == [m.GESENDET, m.BEIGABE, m.BEIGABE, m.BEIGABE]
    assert gesendet == [rechnung_pdf()]


def test_befund_neutral_names_do_not_help(tmp_path):
    for daten in (VERTRAG, AUFTRAG, AGB):
        raw = _mail(("Dokument1.pdf", daten), text="Guten Tag, anbei die Unterlagen zu Ihrem Vorgang bei uns.")
        assert m.NEU not in [b.status for b in collect(_ctx(tmp_path, raw))]


# ---------- Testmatrix: ein Anhang, neutraler Dateiname, echter Absender ----------
EN = ["Sample Supplier Ltd", "Date: 2026-12-01", "Sample goods 100.00", "VAT 19 % 19.00", "Total: 119.00 EUR"]
MATRIX = {
    "rechnung": (rechnung(), m.NEU, ""),
    "gutschrift": (KOPF + ["Gutschrift", "Gutschriftnummer: G-12"] + BETRAEGE, m.NEU, ""),
    "rechnungskorrektur": (rechnung("K-3", "Rechnungskorrektur"), m.NEU, ""),
    "stornorechnung": (rechnung("S-3", "Stornorechnung"), m.NEU, ""),
    "schlussrechnung": (rechnung("S-4", "Schlussrechnung Nr. S-4 vom 01.12.2026"), m.NEU, ""),
    "gesperrt-gesetzt": (rechnung("S-5", "R E C H N U N G"), m.NEU, ""),
    "titel-in-der-zeile": (KOPF + ["Kundendienst Muster  Rechnung  Seite 1", "Rechnungsnummer: Z-1"] + BETRAEGE, m.NEU, ""),
    "quittung": (KOPF + ["Quittung", "Beleg-Nr. 4711"] + BETRAEGE, m.NEU, ""),
    "kassenbon": (KOPF + ["Kassenbon", "Bon-Nr. 4711", "Summe EUR 11,90", "MwSt. 19 % 1,90", "01.12.2026 10:15"], m.NEU, ""),
    "lieferschein-verweis": (KOPF + ["Lieferschein 123 vom 28.11.2026"] + rechnung("L-9"), m.NEU, ""),
    "rechnung-mit-agb-hinweis": (rechnung("A-9") + ["Allgemeine Geschäftsbedingungen siehe Rückseite"], m.NEU, ""),
    "auftragsbestaetigung": (AUFTRAG, m.BEIGABE, "Auftragsbestätigung – keine Rechnung"),
    "auftrag-zahlungsart-rechnung": (AUFTRAG + ["Zahlungsart:", "Rechnung", "Rechnung an: Firma Beispiel"], m.BEIGABE,
                                     "Auftragsbestätigung – keine Rechnung"),
    "bestellbestaetigung": (KOPF + ["Bestellbestätigung"] + BETRAEGE, m.BEIGABE, "Bestellbestätigung – keine Rechnung"),
    "angebot": (KOPF + ["Angebot Nr. 2026-17"] + BETRAEGE, m.BEIGABE, "Angebot – keine Rechnung"),
    "kostenvoranschlag": (KOPF + ["Kostenvoranschlag"] + BETRAEGE, m.BEIGABE, "Kostenvoranschlag – keine Rechnung"),
    "lieferschein": (KOPF + ["Lieferschein Nr. 88", "10 Stück Musterware"], m.BEIGABE, "Lieferschein – keine Rechnung"),
    "proforma": (KOPF + ["Proforma-Rechnung"] + BETRAEGE, m.BEIGABE, "Proforma-Rechnung – keine Rechnung"),
    "vertrag": (VERTRAG, m.BEIGABE, "Dienstleistungsvertrag – keine Rechnung"),
    "mietvertrag": (MIETVERTRAG, m.BEIGABE, "Mietvertrag – keine Rechnung"),
    "agb": (AGB, m.BEIGABE, "AGB – keine Rechnung"),
    "agb-zweizeilig": (["Allgemeine", "Geschäftsbedingungen", "§ 1 Geltungsbereich"], m.BEIGABE, "AGB – keine Rechnung"),
    "widerruf": (["Widerrufsbelehrung", "Sie haben das Recht, binnen vierzehn Tagen"], m.BEIGABE,
                 "Widerrufsbelehrung – keine Rechnung"),
    "datenschutz": (["Datenschutzhinweise", "Wir verarbeiten Ihre Daten"], m.BEIGABE, "Datenschutz – keine Rechnung"),
    "leistungsbeschreibung": (["Leistungsbeschreibung", "Das Produkt umfasst"], m.BEIGABE,
                              "Leistungsbeschreibung – keine Rechnung"),
    "preisliste": (["Preisliste 2027", "Musterware 100,00 EUR"], m.BEIGABE, "Preisliste – keine Rechnung"),
    "datenblatt": (["Technisches Datenblatt", "Gewicht 10 kg"], m.BEIGABE, "Datenblatt – keine Rechnung"),
    "newsletter": (["Newsletter Dezember", "Unsere Neuheiten"], m.BEIGABE, "Newsletter – keine Rechnung"),
    "invoice": (EN[:1] + ["Invoice", "Invoice number: INV-7"] + EN[1:] + ["Due date: 2026-12-15"], m.NEU, ""),
    "receipt": (EN[:1] + ["Receipt", "Receipt number: 1234-5678"] + EN[1:], m.NEU, ""),
    "order-confirmation": (EN[:1] + ["Order Confirmation", "Order number 55"] + EN[1:], m.BEIGABE,
                           "Order Confirmation – keine Rechnung"),
    "quote": (EN[:1] + ["Quotation 2026-5"] + EN[1:], m.BEIGABE, "Quote – keine Rechnung"),
    "terms": (["Terms and Conditions", "1. Scope", "Invoices are due within 14 days."], m.BEIGABE,
              "Terms and Conditions – keine Rechnung"),
    "contract": (["Service Agreement", "between Sample Ltd and Example Ltd"], m.BEIGABE, "Contract – keine Rechnung"),
    "bild-pdf": (SCAN, m.VORSCHLAG, belegart.OHNE_TEXT),
    "mahnung": (rechnung("M-5", "Zahlungserinnerung"), m.BEIGABE, "Mahnung – keine Rechnung"),                  # seit 2q
    "auftrag-mit-rechnungsnummer": (AUFTRAG + ["Rechnungsnummer: 4711"], m.VORSCHLAG,
                                    "heißt „Auftragsbestätigung“, enthält aber eine Rechnungsnummer"),
    "brief": (["Sehr geehrte Damen und Herren,", "wir melden uns wegen Ihrer Anfrage."], m.VORSCHLAG,
              belegart.NICHT_EINDEUTIG),
    "rechnungsanschreiben": (["Rechnung", "Ihre Unterlagen liegen bei."], m.VORSCHLAG,
                             "Rechnungstitel, aber zu wenige Rechnungsangaben"),
    "keine-rechnung": (rechnung("N-1") + ["Dieses Dokument ist keine Rechnung im Sinne des UStG."], m.VORSCHLAG,
                       "bezeichnet sich selbst als „keine Rechnung“"),
    "zugferd": (zugferd_pdf(), m.NEU, ""),
}


@pytest.mark.parametrize("fall", MATRIX)
def test_matrix_single_attachment(tmp_path, fall):
    daten, status, grund = MATRIX[fall]
    beleg, = _anhang(tmp_path, ("Dokument1.pdf", daten))
    assert (beleg.status, beleg.detail) == (status, grund)
    assert beleg.selected == (status == m.NEU)


@pytest.mark.parametrize("name, daten, status, grund", [
    ("Auftragsbestaetigung_77.pdf", SCAN, m.BEIGABE, "Dateiname enthält „auftragsbestaetigung“ – keine Rechnung"),
    ("AuftragsBestätigung.pdf", SCAN, m.BEIGABE, "Dateiname enthält „auftragsbestaetigung“ – keine Rechnung"),
    ("ShopAGB2026.pdf", SCAN, m.BEIGABE, "Dateiname enthält „agb2026“ – keine Rechnung"),
    ("order-confirmation.pdf", SCAN, m.BEIGABE, "Dateiname enthält „order confirmation“ – keine Rechnung"),
    ("Rechnung_4711.pdf", SCAN, m.VORSCHLAG, belegart.OHNE_TEXT),             # der Name allein macht keine Rechnung
    ("Rechnung_zum_Vertrag_12.pdf", SCAN, m.VORSCHLAG, belegart.OHNE_TEXT),
    ("Rechnung.pdf", AUFTRAG, m.BEIGABE, "Auftragsbestätigung – keine Rechnung"),
    ("Angebot_5.pdf", rechnung(), m.VORSCHLAG, "Inhalt sieht nach Rechnung aus, der Dateiname enthält „angebot“"),
    ("Vertragsnummer_12.pdf", rechnung(), m.NEU, ""),
])
def test_file_name_is_only_an_additional_signal(tmp_path, name, daten, status, grund):
    beleg, = _anhang(tmp_path, (name, daten))
    assert (beleg.status, beleg.detail) == (status, grund)


# ---------- Mehrere Anhänge ----------
def test_several_invoices_are_all_sent(tmp_path):
    gesendet, pdfs = [], [rechnung_pdf("A-1"), rechnung_pdf("B-2"), rechnung_pdf("C-3")]
    run(_ctx(tmp_path, _mail(*((f"d{i}.pdf", pdf) for i, pdf in enumerate(pdfs))), gesendet=gesendet))
    assert gesendet == pdfs


def test_attachment_without_invoice_traits_beside_an_invoice_is_a_supplement(tmp_path):
    brief = ["Sehr geehrte Damen und Herren,", "wir danken für die gute Zusammenarbeit."]
    belege = _anhang(tmp_path, ("a.pdf", brief), ("b.pdf", rechnung_pdf()), ("scan.pdf", SCAN))
    assert [(b.status, b.detail) for b in belege] == [
        (m.BEIGABE, belegart.BEIGELEGT), (m.NEU, ""), (m.VORSCHLAG, belegart.OHNE_TEXT)]    # Scan: könnte eine sein
    assert belege[1].filename == "Shop_" + belege[1].date + ".pdf"                        # Beigaben zählen nicht mit


def test_docx_is_classified_by_its_converted_pdf(tmp_path):
    from docx import Document
    from belegbot.render.base import RenderResult
    puffer = io.BytesIO()
    Document().save(puffer)

    class Drucker:
        def __init__(self, zeilen):
            self.zeilen = zeilen

        def render(self, html, ziel):
            ziel.parent.mkdir(parents=True, exist_ok=True)
            ziel.write_bytes(text_pdf(self.zeilen))
            return RenderResult(True, ziel, "")
    for zeilen, status in ((rechnung(), m.NEU), (AUFTRAG, m.BEIGABE)):
        raw = build_mail(attachments=[("Dokument.docx", puffer.getvalue(), "application/octet-stream")])
        beleg = collect(_ctx(tmp_path, raw, renderer=Drucker(zeilen)))[0]
        assert beleg.status == status, beleg.detail


def test_aborted_analysis_never_sends_any_pdf_of_the_mail(tmp_path, monkeypatch):
    from belegbot import pipeline
    aufrufe = []

    def pruefen(daten):
        aufrufe.append(1)
        if len(aufrufe) == 2:
            raise pdfpruefung.ZuAufwendig("Muster")
        return pdfpruefung.pdf_pruefen(daten)
    monkeypatch.setattr(pipeline, "pdf_pruefen", pruefen)
    belege = _anhang(tmp_path, ("a.pdf", rechnung_pdf("A-1")), ("b.pdf", rechnung_pdf("B-1")), ("c.pdf", rechnung_pdf("C-1")))
    assert {b.status for b in belege} == {m.MANUELL} and len(aufrufe) == 2


# ---------- Mailtext ----------
APPLE = """<html><head><title>x</title><style>.a{color:red}</style></head><body><h1>Rechnung</h1>
<table><tr><td>APPLE-ID</td><td>kunde@example.com</td></tr><tr><td>DATUM</td><td>01.12.2026</td></tr>
<tr><td>BESTELLNUMMER</td><td>M000ABC111</td></tr><tr><td>DOKUMENTNR.</td><td>123456789</td></tr></table>
<table><tr><td>Muster-Abo (monatlich)</td><td>2,99 &euro;</td></tr><tr><td>Inkl. 19 % MwSt.</td><td>0,48 &euro;</td></tr>
<tr><td>GESAMT</td><td>2,99 &euro;</td></tr></table></body></html>"""
BESTELLUNG = """<p>Vielen Dank f&uuml;r Ihre Bestellung!</p><p>Bestellnummer 4711 vom 01.12.2026</p>
<p>Gesamtbetrag: 119,00 EUR inkl. 19 % MwSt.</p><p>Zahlungsart: Rechnung</p>"""


@pytest.mark.parametrize("betreff, html, status", [
    ("Deine Rechnung von Muster Store", APPLE, m.NEU),
    ("Your receipt from Sample Store", "<p>Receipt from Sample Store</p><p>Receipt number: 12-34</p><p>Amount paid $10.00</p>"
                                       "<p>Date paid December 1, 2026</p>", m.NEU),
    ("Ihre Bestellung bei Muster Shop", BESTELLUNG, m.BEIGABE),
    ("Bestellbestätigung 4711", BESTELLUNG, m.BEIGABE),
    ("Auftragsbestätigung AB-77", BESTELLUNG, m.BEIGABE),
    ("Order Confirmation 55", "<p>Thank you for your order.</p><p>Total: 119.00 EUR incl. VAT</p>", m.BEIGABE),
    ("Ihre Bestellung bei Muster Shop", BESTELLUNG + "<p>Rechnungsnummer: 4711</p>", m.VORSCHLAG),
    ("Ihre Rechnung", "<p>Guten Tag, Ihre neue Rechnung über 19,99 EUR vom 01.12.2026 steht im Kundenportal bereit. "
                      "Gesamtbetrag: 19,99 EUR</p>", m.VORSCHLAG),
    ("Neuigkeiten zu Ihrem Konto", "<p>Guten Tag, wir haben etwas Neues für Sie vorbereitet, schauen Sie vorbei.</p>",
     m.VORSCHLAG),
    ("Newsletter Dezember", "<p>Unsere Angebote im Dezember, nur für kurze Zeit in unserem Shop.</p>", m.BEIGABE),
])
def test_mail_text_matrix(tmp_path, betreff, html, status):
    raw = build_mail(subject=betreff, text="Ihr Mailprogramm zeigt nur die Textfassung dieser Nachricht an.", html=html)
    beleg, = collect(_ctx(tmp_path, raw, profiles=[make_profile(subject_filter="")]))
    assert (beleg.kind, beleg.status) == ("mailtext", status), beleg.detail


def test_mail_text_invoice_beside_agb_is_still_sent(tmp_path):
    belege = collect(_ctx(tmp_path, _mail(("AGB.pdf", AGB), subject="Deine Rechnung von Muster Store", html=APPLE)))
    assert [(b.kind, b.status) for b in belege] == [("anhang", m.BEIGABE), ("mailtext", m.NEU)]


def test_mail_text_that_points_to_the_attachment_is_not_sent_alone(tmp_path):
    text = "Anbei die Rechnung. Rechnungsnummer: 5, Gesamtbetrag: 119,00 EUR inkl. 19 % MwSt., zahlbar sofort."
    belege = collect(_ctx(tmp_path, _mail(("AGB.pdf", AGB), text=text)))
    assert [b.status for b in belege] == [m.BEIGABE, m.VORSCHLAG]


def test_html_text_extraction_is_linear_and_hides_styles():
    text = belegart.text_aus_html("<style>Rechnung</style><p>Rech<b>nung</b></p><!-- Rechnung --><td>a</td><td>b &amp; c</td>")
    assert text.split() == ["Rechnung", "a", "b", "&", "c"]
    start = time.monotonic()
    for boese in ("<" * 400_000, "<style>" * 100_000, "<!--" * 200_000, "<a " * 300_000, "&" * 400_000):
        belegart.einordnen_mail(boese, "Rechnung")
    for zeichen in ("a", "1", "- ", "rechnung ", "gesamt ", "rechnungsnummer ", "a " * 10, "0.", "vertrag", "agb "):
        belegart.einordnen(zeichen * 30_000, zeichen * 300)
    assert time.monotonic() - start < 20


# ---------- Eigene Listen ----------
def _nie(begriff, firma_id=""):
    return m.ListenEintrag(begriff, m.LISTE_NIE, firma_id)


def _nur(begriff, firma_id=""):
    return m.ListenEintrag(begriff, m.LISTE_VORSCHLAG, firma_id)


def test_own_suggest_list_beats_fixed_rule(tmp_path):
    beleg, = _anhang(tmp_path, ("Dokument1.pdf", MIETVERTRAG), listen=[_nur("Mietvertrag")])
    assert beleg.status == m.VORSCHLAG and not beleg.selected and beleg.inhalt_unklar
    assert beleg.detail == "„Mietvertrag“ steht auf Ihrer Liste „Nur vorschlagen“; Mietvertrag – keine Rechnung"


@pytest.mark.parametrize("umgekehrt", [False, True])
def test_never_beats_suggest(tmp_path, umgekehrt):
    listen = [_nur("Mietvertrag"), _nie("vertrag")]
    beleg, = _anhang(tmp_path, ("Dokument1.pdf", MIETVERTRAG), listen=listen[::-1] if umgekehrt else listen)
    assert (beleg.status, beleg.detail) == (m.BEIGABE, "„vertrag“ steht auf Ihrer Liste „Nie senden“")


@pytest.mark.parametrize("eintrag, status", [(_nie("Sammelblatt"), m.BEIGABE), (_nur("sammel BLATT"), m.VORSCHLAG)])
def test_own_lists_apply_to_real_invoices_too_and_never_send(tmp_path, eintrag, status):
    gesendet = []
    ctx = _ctx(tmp_path, _mail(("Sammelblatt_12.pdf", rechnung_pdf()), html=APPLE), gesendet=gesendet)
    ctx.conf.listen = [eintrag]
    assert [b.status for b in run(ctx).belege] == [status] and gesendet == []    # auch der Mailtext geht nicht ersatzweise


def test_list_entry_counts_only_for_its_firm(tmp_path):
    firmen = [m.Firma("fa", "Alpha GmbH"), m.Firma("fb", "Beta GmbH")]
    for firma_id, eintrag, status in (("fa", _nie("Sammelblatt", "fa"), m.BEIGABE), ("fb", _nie("Sammelblatt", "fa"), m.NEU),
                                      ("", _nie("Sammelblatt", "fa"), m.VORSCHLAG), ("", _nie("Sammelblatt"), m.BEIGABE)):
        ctx = _ctx(tmp_path, _mail(("Sammelblatt.pdf", rechnung_pdf())), firmen=firmen,
                   targets={f"{f.id}:rechnungseingang": f"{f.id}@ziel.example.invalid" for f in firmen})
        ctx.conf.accounts[0].firma_id = firma_id
        ctx.conf.listen = [eintrag]
        assert collect(ctx)[0].status == status


@pytest.mark.parametrize("eintrag", [_nie("Sammelblatt"), _nur("Sammelblatt")])
def test_xml_twin_is_no_way_around_the_own_list(tmp_path, eintrag):
    raw = build_mail(attachments=[("Sammelblatt.pdf", rechnung_pdf(), PDF_T), ("daten.xml", cii_xml(), "application/xml")])
    ctx = _ctx(tmp_path, raw, erechnung={m.DEFAULT_FIRMA_ID: "eingang@rechnung.example.invalid"})
    assert {b.kind: b.status for b in collect(ctx)}["xml"] == m.NEU                # ohne Eintrag: wie bisher
    ctx.conf.listen = [eintrag]
    belege = collect(ctx)
    assert m.NEU not in {b.status for b in belege}
    assert {b.kind: b.status for b in belege}["xml"] == m.VORSCHLAG


def test_lists_never_open_the_datev_lock(tmp_path):
    raw = _mail(("Mietvertrag.pdf", MIETVERTRAG), sender="DATEV <noreply@datev.de>")         # leak-gate: ok
    ctx = _ctx(tmp_path, raw)
    ctx.conf.listen = [_nur("Mietvertrag"), _nur("DATEV")]
    assert [b.status for b in collect(ctx)] == [m.DATEV]


@pytest.mark.parametrize("auth", ["fail", None])
def test_lists_never_replace_the_authenticity_check(tmp_path, auth):
    gesendet = []
    ctx = _ctx(tmp_path, _mail(("Mietvertrag.pdf", MIETVERTRAG), ("r.pdf", rechnung_pdf()), auth=auth), gesendet=gesendet)
    ctx.conf.listen = [_nur("Mietvertrag")]
    belege = run(ctx).belege
    assert [b.status for b in belege] == [m.VORSCHLAG, m.VORSCHLAG] and gesendet == []
    assert all(b.unbestaetigt for b in belege)
    assert belege[0].detail.startswith("„Mietvertrag“ steht auf Ihrer Liste") and "; " in belege[0].detail


def test_suggestions_by_content_need_approval_even_if_selected(tmp_path):
    gesendet = []
    ctx = _ctx(tmp_path, _mail(("scan.pdf", SCAN)), gesendet=gesendet)
    belege = collect(ctx)
    for beleg in belege:
        beleg.selected = True
    send_selected(ctx, belege)
    assert gesendet == []
    belege[0].von_hand = True
    send_selected(ctx, belege)
    assert len(gesendet) == 1 and belege[0].status == m.GESENDET


def test_already_sent_attachment_is_not_analysed_again(tmp_path, monkeypatch):
    ctx = _ctx(tmp_path, _mail(("r.pdf", rechnung_pdf())))
    assert run(ctx).belege[0].status == m.GESENDET
    from belegbot import pipeline
    monkeypatch.setattr(pipeline, "pdf_pruefen", lambda daten: pytest.fail("erneut ausgewertet"))
    assert collect(ctx)[0].status == m.DUBLETTE


@pytest.mark.echte_pdfpruefung
def test_real_child_process_reads_text_once_per_file(monkeypatch):
    aufrufe, echt = [], pdfpruefung._starten
    monkeypatch.setattr(pdfpruefung, "_starten", lambda ein, aus: aufrufe.append(1) or echt(ein, aus))
    for _ in range(2):
        info = pdfpruefung.pdf_pruefen(text_pdf(["Rechnung für Bürostühle", "Größe 5 €"], ["Seite zwei"]))
        assert info.text.split("\f")[0].splitlines()[:2] == ["Rechnung für Bürostühle", "Größe 5 €"]
        assert "Seite zwei" in info.text
    assert len(aufrufe) == 1


# ---------- Einstellungen: Migration und Pflege ----------
def test_old_keywords_move_to_the_never_list(tmp_path):
    pfad = tmp_path / "c.json"
    alt = ["agb", "widerruf", "datenschutz", "bedingungen", "Kundenkarte", "kundenkarte ", "", "--"]
    pfad.write_text(json.dumps({"schema": 2, "settings": {"excluded_attachment_keywords": alt}}), encoding="utf-8")
    conf = load_config(pfad)
    assert [(e.begriff, e.liste, e.firma_id) for e in conf.listen][:5] == [
        (b, m.LISTE_NIE, "") for b in ("agb", "widerruf", "datenschutz", "bedingungen", "Kundenkarte")]
    conf.listen = [_nur("Mietvertrag", "fa")]
    save_config(conf, pfad)
    neu = load_config(pfad)
    assert neu.listen == [_nur("Mietvertrag", "fa")]                       # gelöschte kommen nicht zurück
    assert neu.settings.excluded_attachment_keywords == alt                # alte Werte bleiben in der Datei
    conf.listen = []
    save_config(conf, pfad)
    assert load_config(pfad).listen == []


def test_new_installation_starts_with_empty_lists(tmp_path):
    assert load_config(tmp_path / "fehlt.json").listen == []


def test_damaged_list_entries_fall_back_to_the_stricter_list(tmp_path):
    pfad = tmp_path / "c.json"
    roh = [{"begriff": "Plan", "liste": "immer senden"}, {"begriff": "Skizze", "liste": 7}, {"begriff": ""}, {"liste": "nie"},
           5, None, {"begriff": ["x"]}]
    pfad.write_text(json.dumps({"schema": 2, "listen": roh}), encoding="utf-8")
    assert load_config(pfad).listen == [_nie("Plan"), _nie("Skizze")]
    pfad.write_text(json.dumps({"schema": 2, "listen": "kaputt"}), encoding="utf-8")
    assert load_config(pfad).listen == []


@pytest.mark.parametrize("begriff, fehler", [("", ZU_KURZ), ("a!", ZU_KURZ), ("AGB", ""), ("Rechnung", TRIFFT_RECHNUNGEN),
                                             ("ung", TRIFFT_RECHNUNGEN), ("Mietvertrag", "")])
def test_term_is_checked(begriff, fehler):
    assert pruefe_begriff(begriff) == fehler


def test_maintaining_both_lists(qapp):
    antworten = [_nie("Skizze"), _nur("Mietvertrag", "fa"), _nur("Pachtvertrag"), None]
    widget = StichwortListen([], [m.Firma("fa", "Alpha GmbH")], frage=lambda *a, **k: antworten.pop(0))
    gemeldet = []
    widget.geaendert.connect(lambda: gemeldet.append(list(widget.listen)))
    widget.findChild(QPushButton, "stichwort_nie_hinzufuegen_button").click()
    widget.findChild(QPushButton, "stichwort_vorschlag_hinzufuegen_button").click()
    assert widget.ansichten[m.LISTE_NIE].item(0).text() == "Skizze  –  Alle Firmen"
    assert widget.ansichten[m.LISTE_VORSCHLAG].item(0).text() == "Mietvertrag  –  Alpha GmbH"
    widget.ansichten[m.LISTE_VORSCHLAG].setCurrentRow(0)
    widget.findChild(QPushButton, "stichwort_vorschlag_bearbeiten_button").click()
    assert widget.listen == [_nie("Skizze"), _nur("Pachtvertrag")]
    widget.hinzufuegen(m.LISTE_NIE)                                       # abgebrochen: keine Änderung
    widget.ansichten[m.LISTE_NIE].setCurrentRow(0)
    widget.findChild(QPushButton, "stichwort_nie_entfernen_button").click()
    assert widget.listen == [_nur("Pachtvertrag")] and len(gemeldet) == 4


def test_word_dialog_checks_and_returns_entry(qapp):
    dialog = StichwortDialog(m.LISTE_NIE, [m.Firma("fa", "Alpha GmbH")], "Rechnung", "fa", anlernen=True)
    assert _unnamed(dialog) == [] and "künftig nie gesendet" in dialog.findChild(QLabel, "stichwort_intro_label").text()
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted and TRIFFT_RECHNUNGEN in dialog.lbl_fehler.text()
    dialog.inp_begriff.setText("  Miet  vertrag ")
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted and dialog.eintrag() == _nie("Miet vertrag", "fa")


def test_lists_are_reachable_without_password_from_the_firm_dialog(qapp, tmp_path, monkeypatch):
    from belegbot.secret_store import SecretStore
    from belegbot.ui import stichwort_listen
    from belegbot.ui.dialogs import firma_dialog_fuer, firma_dialog_uebernehmen
    conf = m.Config(listen=[_nie("Skizze")])
    dialog = firma_dialog_fuer(conf, SecretStore(), conf.firmen[0])
    monkeypatch.setattr(stichwort_listen, "bearbeite_listen", lambda listen, firmen, parent: listen + [_nur("Mietvertrag")])
    dialog.findChild(QPushButton, "firma_stichwoerter_button").click()
    assert conf.listen == [_nie("Skizze")]                                # erst mit „OK“
    firma_dialog_uebernehmen(conf, dialog)
    assert conf.listen == [_nie("Skizze"), _nur("Mietvertrag")]
    assert _unnamed(dialog) == [] and _unnamed(StichwortListenDialog(conf.listen, conf.firmen)) == []


def test_settings_tab_saves_and_deleting_a_firm_removes_its_entries(qapp, tmp_path, monkeypatch):
    from belegbot.secret_store import SecretStore
    from belegbot.ui.setup_window import SetupWindow
    pfad = tmp_path / "c.json"
    save_config(m.Config(firmen=[m.Firma("fa", "Alpha GmbH"), m.Firma("fb", "Beta GmbH")],
                         listen=[_nie("Skizze", "fb"), _nur("Mietvertrag")]), pfad)
    fenster = SetupWindow(pfad, SecretStore(), ledger_path=tmp_path / "l.json", zustand_path=tmp_path / "z.json")
    fenster.stichwoerter.frage = lambda *a, **k: _nie("Entwurf")
    fenster.stichwoerter.hinzufuegen(m.LISTE_NIE)
    assert load_config(pfad).listen == [_nie("Skizze", "fb"), _nur("Mietvertrag"), _nie("Entwurf")]
    monkeypatch.setattr(fenster, "_confirm", lambda text: True)
    fenster.list_firmen.setCurrentRow(1)
    fenster.delete_firma()
    assert load_config(pfad).listen == [_nur("Mietvertrag"), _nie("Entwurf")]
    assert fenster.stichwoerter.ansichten[m.LISTE_NIE].count() == 1
    fenster.close()


# ---------- Probelauf ----------
def _probelauf(qapp, tmp_path, *anhaenge, antwort=None, listen=(), **kw):
    ctx = _ctx(tmp_path, _mail(*anhaenge), **kw)
    ctx.conf.listen = list(listen)
    fragen, meldungen = [], []

    def frage(liste, firmen, begriff, firma_id, parent, anlernen):
        fragen.append((liste, begriff, anlernen))
        return m.ListenEintrag(antwort or begriff, liste)
    dialog = DryRunDialog(collect(ctx), ctx.conf, stichwort_frage=frage, meldung=meldungen.append)
    dialog.fragen, dialog.meldungen = fragen, meldungen
    return ctx, dialog


def test_supplement_row_is_grey_with_reason(qapp, tmp_path):
    from belegbot.ui import theme
    _, dialog = _probelauf(qapp, tmp_path, ("r.pdf", rechnung_pdf()), ("a.pdf", AUFTRAG))
    assert [dialog.table.item(r, 1).text() for r in range(2)] == ["Neu", "Beigabe"]
    assert dialog.table.item(1, 5).foreground().color().name() == theme.farben()["leise"].lower()
    assert "Auftragsbestätigung – keine Rechnung" in dialog.table.item(1, 1).toolTip()
    dialog.table.setCurrentCell(1, 1)
    assert dialog.lbl_erklaerung.text() == "Beigabe, wird nicht gesendet (Auftragsbestätigung – keine Rechnung)"
    assert not dialog.table.item(1, 0).flags() & Qt.ItemFlag.ItemIsUserCheckable and _unnamed(dialog) == []


def test_learning_never_from_the_preview(qapp, tmp_path):
    ctx, dialog = _probelauf(qapp, tmp_path, ("Skizze_7.pdf", rechnung_pdf()), ("r.pdf", rechnung_pdf("B-2")))
    dialog.learn_word_row(0, m.LISTE_NIE)
    assert dialog.fragen == [(m.LISTE_NIE, "Skizze", True)]
    assert [b.status for b in dialog.belege] == [m.BEIGABE, m.NEU] and not dialog.belege[0].selected
    assert ctx.conf.listen == [_nie("Skizze")] and dialog.einstellungen_geaendert and not dialog.meldungen
    assert [b.status for b in collect(ctx)] == [m.BEIGABE, m.NEU]                  # nächster Abruf: dasselbe


def test_learning_suggest_from_a_supplement_proposes_the_recognised_title(qapp, tmp_path):
    ctx, dialog = _probelauf(qapp, tmp_path, ("Dokument1.pdf", MIETVERTRAG))
    dialog.learn_word_row(0, m.LISTE_VORSCHLAG)
    assert dialog.fragen == [(m.LISTE_VORSCHLAG, "Mietvertrag", True)]
    assert dialog.belege[0].status == m.VORSCHLAG and not dialog.belege[0].selected
    assert collect(ctx)[0].status == m.VORSCHLAG


def test_learning_a_term_that_does_not_occur_says_so(qapp, tmp_path):
    _, dialog = _probelauf(qapp, tmp_path, ("r.pdf", rechnung_pdf()), antwort="Lageplan")
    dialog.learn_word_row(0, m.LISTE_NIE)
    assert dialog.belege[0].status == m.NEU and "kommt in diesem Dokument" in dialog.meldungen[0]


def test_send_anyway_is_one_time_and_asks(qapp, tmp_path, monkeypatch):
    gesendet, gefragt, antwort = [], [], [False]
    ctx, dialog = _probelauf(qapp, tmp_path, ("r.pdf", rechnung_pdf()), ("a.pdf", AUFTRAG), gesendet=gesendet)
    dialog.send_anyway_row(1)
    beleg = dialog.belege[1]
    assert beleg.status == m.VORSCHLAG and beleg.selected and ctx.conf.listen == []
    monkeypatch.setattr(dry_run, "frage_inhalt", lambda parent, b: gefragt.append(b.id) or antwort[0])
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted and not beleg.selected               # „Nein“
    dialog.table.item(1, 0).setCheckState(Qt.CheckState.Checked)
    antwort[0] = True
    dialog.accept()
    assert gefragt == [beleg.id] * 2 and dialog.result() == QDialog.DialogCode.Accepted
    send_selected(ctx, dialog.selected_belege())
    assert gesendet == [rechnung_pdf(), text_pdf(AUFTRAG)]
    assert collect(ctx)[1].status == m.DUBLETTE                                                # kein zweites Mal


def test_send_anyway_asks_about_the_sender_when_not_verified(qapp, tmp_path, monkeypatch):
    ctx = _ctx(tmp_path, _mail(("a.pdf", AUFTRAG), auth="fail"))
    dialog = DryRunDialog(collect(ctx), ctx.conf)
    dialog.send_anyway_row(0)
    gefragt = []
    monkeypatch.setattr(dry_run, "frage_unbestaetigt", lambda parent, b: gefragt.append(b.detail) or False)
    dialog.accept()
    assert len(gefragt) == 1 and "Auftragsbestätigung" in gefragt[0]


def test_release_fixed_keyword_turns_into_suggestion(qapp, tmp_path):
    ctx, dialog = _probelauf(qapp, tmp_path, ("a.pdf", AUFTRAG), ("scan_AGB.pdf", SCAN))
    dialog.release_word_row(0)
    assert ctx.conf.listen == [_nur("Auftragsbestätigung")] and dialog.einstellungen_geaendert
    assert [b.status for b in dialog.belege][:2] == [m.VORSCHLAG, m.BEIGABE]
    dialog.release_word_row(1)
    assert [b.status for b in collect(ctx)][:2] == [m.VORSCHLAG, m.VORSCHLAG]
    assert not any(b.selected for b in dialog.belege)


def test_release_own_keyword_removes_it(qapp, tmp_path):
    ctx, dialog = _probelauf(qapp, tmp_path, ("Skizze.pdf", rechnung_pdf()), listen=[_nie("skizze"), _nie("Entwurf")])
    dialog.release_word_row(0)
    assert ctx.conf.listen == [_nie("Entwurf")] and dialog.belege[0].status == m.VORSCHLAG
    assert collect(ctx)[0].status == m.NEU


def test_actions_are_locked_where_they_would_do_nothing(qapp, tmp_path):
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(rechnung_pdf())
    datev, kopf = _beleg(1, status=m.DATEV, path=str(pdf)), _beleg(2, status=m.VORSCHLAG, path="")
    kopf.kind = "vorschlag"
    gesperrt, ohne_wort = _beleg(3, status=m.BEIGABE, path=str(pdf)), _beleg(4, status=m.BEIGABE, path="")
    conf = m.Config(exclusions=[m.ExclusionEntry(key=gesperrt.key)])
    dialog = DryRunDialog([datev, kopf, gesperrt, ohne_wort], conf, stichwort_frage=lambda *a: pytest.fail("gesperrt"))
    assert set(dialog.art_hints(0).values()) == {"DATEV-Mitteilungen sendet BelegBot ohnehin nie."}
    assert dialog.art_hints(1)["lernen_nie"] == "Für diese Zeile liegt kein Dokument vor."
    assert dialog.art_hints(2)["doch_senden"] == "Dieser Beleg steht auf der Ausnahmeliste."
    assert dialog.art_hints(3)["doch_senden"] == "Für diese Zeile gibt es keine PDF-Datei."
    assert dialog.art_hints(3)["stichwort_frei"] == "Diese Beigabe beruht nicht auf einem Stichwort."
    for zeile in range(4):
        dialog.send_anyway_row(zeile)
        dialog.release_word_row(zeile)
    dialog.learn_word_row(0, m.LISTE_NIE)
    dialog.learn_word_row(1, m.LISTE_VORSCHLAG)
    assert [b.status for b in dialog.belege] == [m.DATEV, m.VORSCHLAG, m.BEIGABE, m.BEIGABE] and conf.listen == []
    dialog.table.setCurrentCell(3, 1)
    dialog.menu_art.aboutToShow.emit()
    assert [a.data() for a in dialog.menu_art.actions()] == ["lernen_nie", "lernen_vorschlag", "doch_senden",
                                                              "stichwort_frei"]


def test_send_anyway_respects_the_ledger(qapp, tmp_path):
    """Ein früherer Versand ohne Ergebnis wird auch über „Doch senden“ nicht wiederholt."""
    gesendet = []
    ctx, dialog = _probelauf(qapp, tmp_path, ("a.pdf", AUFTRAG), gesendet=gesendet)
    beleg = dialog.belege[0]
    ctx.ledger.begin(beleg.key, message_id_hash=beleg.message_id_hash, content_hash=beleg.content_hash)
    assert ctx.ledger.find(beleg.key).status == IN_ARBEIT
    dialog.send_anyway_row(0)
    beleg.von_hand = True
    send_selected(ctx, [beleg])
    assert gesendet == []


def test_question_text_and_default_button(qapp):
    box = dry_run.rueckfrage_inhalt(None, _beleg(1, status=m.VORSCHLAG))
    assert box.text() == "Dieses Dokument ist nicht eindeutig eine Rechnung. Trotzdem an DATEV senden?"
    assert box.defaultButton() is box.btn_nein and box.escapeButton() is box.btn_nein
    assert callable(ECHTE_FRAGE)
    box.deleteLater()
