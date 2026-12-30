"""E-Rechnungen im Anhang, mit erfundenen, zur Laufzeit erzeugten Rechnungen.

Pflichttest: Die ZUGFeRD-PDF kommt im Test-SMTP (aiosmtpd, 127.0.0.1) byte-gleich an (SHA-256 vorher/nachher).
"""

from __future__ import annotations

import email
import hashlib

import pytest

from belegbot import models as m
from belegbot.erechnung import invoice_key, normalize_profile, pdf_info
from belegbot.pipeline import collect, send_selected
from belegbot.render.fake import FakeRenderer
from belegbot.models import DEFAULT_FIRMA_ID
from tests.conftest import fetch_from, make_account, make_context
from tests.erechnung_fixtures import cii_xml, plain_pdf, ubl_xml, zugferd_pdf
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung_pdf

EPOSTFACH = "erechnung-a1b2@postfach.example.invalid"
PDF_T, XML_T = "application/pdf", "application/xml"


def _collect(tmp_path, attachments, erechnung_on=True, smtp_port=1025, renderer=None):
    account = make_account(smtp_port=smtp_port)
    raw = build_mail(subject="Ihre Rechnung RE-2026-0001", attachments=attachments)
    ctx = make_context(tmp_path, accounts=[account], fetch=fetch_from({account.id: [raw]}),
                       erechnung={DEFAULT_FIRMA_ID: EPOSTFACH}, renderer=renderer)
    ctx.conf.firmen[0].erechnung_aktiv = erechnung_on
    return ctx, collect(ctx)


def _by_kind(belege, kind):
    return [b for b in belege if b.kind == kind]


# ---------- Erkennung ----------
@pytest.mark.parametrize("profile, einvoice", [("EN 16931", True), ("EXTENDED", True), ("BASIC", True),
                                               ("MINIMUM", False), ("BASIC WL", False)])
def test_zugferd_profile_from_xmp(profile, einvoice):
    info = pdf_info(zugferd_pdf(cii_xml(profile=profile), conformance=profile))
    assert info.embedded is not None and info.profile == profile and info.is_einvoice is einvoice


def test_profile_from_xml_when_xmp_missing():
    info = pdf_info(zugferd_pdf(cii_xml(profile="MINIMUM"), conformance=None))
    assert info.profile == "MINIMUM" and not info.is_einvoice


def test_other_embedded_names_and_plain_pdf():
    assert pdf_info(zugferd_pdf(embedded_name="zugferd-invoice.xml")).is_einvoice
    assert pdf_info(zugferd_pdf(embedded_name="xrechnung.xml")).is_einvoice
    assert pdf_info(plain_pdf()).embedded is None
    assert pdf_info(b"kein pdf").embedded is None


def test_zugferd1_is_not_einvoice():
    old = (b'<?xml version="1.0"?><rsm:CrossIndustryDocument xmlns:rsm="urn:ferd:CrossIndustryDocument:invoice:1p0">'
           b'</rsm:CrossIndustryDocument>')
    assert not pdf_info(zugferd_pdf(old, conformance="COMFORT", embedded_name="ZUGFeRD-invoice.xml")).is_einvoice


def test_normalize_profile():
    assert normalize_profile("urn:factur-x.eu:1p0:basicwl") == "BASIC WL"
    assert normalize_profile("EN 16931") == "EN 16931"
    assert normalize_profile("urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0") == "XRECHNUNG"


def test_invoice_key_cii_and_ubl_are_equal_for_same_invoice():
    assert invoice_key(cii_xml()) == ("RE-2026-0001", "2026-12-01", "119.00")
    assert invoice_key(ubl_xml()) == invoice_key(cii_xml())
    assert invoice_key(cii_xml(gross="119")) == invoice_key(cii_xml(gross="119.00"))
    assert invoice_key(cii_xml(gross="120.00")) != invoice_key(cii_xml())


def test_invoice_key_rejects_non_invoice_and_doctype():
    assert invoice_key(b"<bestellung><nr>1</nr></bestellung>") is None
    assert invoice_key(b"kein xml") is None
    evil = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><Invoice><ID>&a;</ID></Invoice>'
    assert invoice_key(evil) is None


# ---------- Regeln der Tabelle 6.11 ----------
def test_zugferd_with_same_xml_sends_only_pdf(tmp_path):
    _, belege = _collect(tmp_path, [("rechnung.pdf", zugferd_pdf(), PDF_T), ("factur-x.xml", cii_xml(), XML_T)])
    (p,), (x,) = _by_kind(belege, "anhang"), _by_kind(belege, "xml")
    assert p.status == m.NEU and "XML ist in der PDF enthalten" in p.detail
    assert x.status == m.IN_PDF and not x.sendable


def test_zugferd_with_different_xml_becomes_suggestion(tmp_path):
    _, belege = _collect(tmp_path, [("rechnung.pdf", zugferd_pdf(), PDF_T),
                                    ("andere.xml", cii_xml(number="RE-2026-0002"), XML_T)])
    assert {b.status for b in belege} == {m.VORSCHLAG}
    assert all("zwei verschiedene Rechnungen" in b.detail for b in belege)


@pytest.mark.parametrize("profile", ["MINIMUM", "BASIC WL"])
def test_minimum_or_basicwl_pdf_with_xml_treats_xml_as_einvoice(tmp_path, profile):
    pdf = zugferd_pdf(cii_xml(profile=profile), conformance=profile)
    _, belege = _collect(tmp_path, [("rechnung.pdf", pdf, PDF_T), ("xrechnung.xml", ubl_xml(), XML_T)])
    (p,), (x,) = _by_kind(belege, "anhang"), _by_kind(belege, "xml")
    assert p.status == m.PDF_ZUR_XML and not p.sendable
    assert x.status == m.NEU and x.filename.endswith(".xml")


def test_galaxus_case_pdf_not_sent_xml_to_epostfach(tmp_path, smtp_server):
    renderer = FakeRenderer()
    xml = ubl_xml()
    ctx, belege = _collect(tmp_path, [("rechnung.pdf", plain_pdf(), PDF_T), ("rechnung.xml", xml, XML_T)],
                           smtp_port=smtp_server.port, renderer=renderer)
    (p,), (x,) = _by_kind(belege, "anhang"), _by_kind(belege, "xml")
    assert p.status == m.PDF_ZUR_XML and x.status == m.NEU and x.key.startswith("xml:")
    send_selected(ctx, belege)
    assert renderer.calls == []                           # nie eine PDF aus der XML erzeugt
    assert x.status == m.GESENDET and len(smtp_server.sink.envelopes) == 1
    envelope = smtp_server.sink.envelopes[0]
    assert envelope.rcpt_tos == [EPOSTFACH]
    parts = [pt for pt in email.message_from_bytes(envelope.content).walk() if pt.get_filename()]
    assert len(parts) == 1 and parts[0].get_content_type() == "application/xml"
    assert parts[0].get_payload(decode=True) == xml
    assert EPOSTFACH not in (tmp_path / "ledger.json").read_text(encoding="utf-8")


def test_galaxus_case_without_epostfach_sends_nothing(tmp_path):
    _, belege = _collect(tmp_path, [("rechnung.pdf", plain_pdf(), PDF_T), ("rechnung.xml", ubl_xml(), XML_T)],
                         erechnung_on=False)
    (p,), (x,) = _by_kind(belege, "anhang"), _by_kind(belege, "xml")
    assert p.status == m.PDF_ZUR_XML
    assert x.status == m.MANUELL and "Upload online oder E-Rechnungsplattform" in x.detail
    assert not any(b.sendable for b in belege)


def test_only_xml_goes_to_epostfach(tmp_path):
    _, belege = _collect(tmp_path, [("rechnung.xml", cii_xml(), XML_T)])
    assert [(b.kind, b.status) for b in belege] == [("xml", m.NEU)]


def test_only_pdf_unchanged_behaviour(tmp_path):
    _, belege = _collect(tmp_path, [("rechnung.pdf", rechnung_pdf(), PDF_T)])
    assert [(b.kind, b.status) for b in belege] == [("anhang", m.NEU)]


def test_non_invoice_xml_stays_manual(tmp_path):
    _, belege = _collect(tmp_path, [("rechnung.pdf", rechnung_pdf(), PDF_T), ("daten.xml", b"<liste/>", XML_T)])
    assert {(b.kind, b.status) for b in belege} == {("anhang", m.NEU), ("xml", m.MANUELL)}


# ---------- Pflichttest: byte-gleich durch den Test-SMTP ----------
def test_zugferd_pdf_arrives_byte_identical_in_test_smtp(tmp_path, smtp_server):
    pdf = zugferd_pdf()
    before = hashlib.sha256(pdf).hexdigest()
    ctx, belege = _collect(tmp_path, [("rechnung.pdf", pdf, PDF_T), ("factur-x.xml", cii_xml(), XML_T)],
                           smtp_port=smtp_server.port)
    send_selected(ctx, belege)
    assert len(smtp_server.sink.envelopes) == 1                       # XML nicht separat gesendet
    msg = email.message_from_bytes(smtp_server.sink.envelopes[0].content)
    (part,) = [pt for pt in msg.walk() if pt.get_content_type() == "application/pdf"]
    received = part.get_payload(decode=True)
    after = hashlib.sha256(received).hexdigest()
    print(f"\nSHA-256 vorher  {before}\nSHA-256 nachher {after}")
    assert after == before
    info = pdf_info(received)                                          # ZUGFeRD bleibt lesbar
    assert info.is_einvoice and invoice_key(info.embedded) == invoice_key(cii_xml())
    entry = ctx.ledger.find(_by_kind(belege, "anhang")[0].key)
    assert entry.status == "gesendet" and "XML ist in der PDF enthalten" in entry.detail


def test_send_xml_build_message_keeps_bytes():
    from belegbot.mail.smtp_send import build_message
    xml = cii_xml()
    msg = build_message("absender@example.com", EPOSTFACH, "Beleg", xml, "Shop_2026-12-01.xml")
    (part,) = [pt for pt in msg.walk() if pt.get_filename()]
    assert part.get_content_type() == "application/xml" and part.get_payload(decode=True) == xml
