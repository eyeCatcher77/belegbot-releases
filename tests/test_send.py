"""Versand gegen aiosmtpd auf 127.0.0.1: genau ein PDF je Mail, Absender = Postfach, 550-Abweisung."""

from __future__ import annotations

import email
import json

from belegbot import models as m
from belegbot.mail.smtp_send import ABGEWIESEN, FEHLER, GESENDET, build_message, send_beleg
from belegbot.pipeline import collect, send_selected
from tests.conftest import TARGET, fetch_from, make_account, make_context
from tests.mailservers import IMAP_LOGIN_SECRET, build_mail
from tests.pdf_hilfe import rechnung_pdf

PDF_A = rechnung_pdf("A-1")
PDF_B = rechnung_pdf("B-1")


def _pdf_parts(envelope):
    msg = email.message_from_bytes(envelope.content)
    return msg, [p for p in msg.walk() if p.get_content_type() == "application/pdf"]


def test_build_message_has_exactly_one_pdf():
    msg = build_message("absender@example.com", TARGET, "Beleg", PDF_A, "Shop_2026-12-03.pdf")
    parts = [p for p in msg.walk() if p.get_content_type() == "application/pdf"]
    assert len(parts) == 1 and parts[0].get_payload(decode=True) == PDF_A
    assert msg["From"] == "absender@example.com" and msg["To"] == TARGET


def test_send_beleg_delivers_to_local_sink(tmp_path, smtp_server):
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(PDF_A)
    account = make_account(smtp_port=smtp_server.port)
    result = send_beleg(account, IMAP_LOGIN_SECRET, TARGET, pdf, "Shop_2026-12-03.pdf", "Beleg Shop 2026-12-03: x")
    assert result.status == GESENDET
    envelope = smtp_server.sink.envelopes[0]
    assert envelope.mail_from == account.email and envelope.rcpt_tos == [TARGET]
    msg, parts = _pdf_parts(envelope)
    assert len(parts) == 1 and parts[0].get_payload(decode=True) == PDF_A
    assert parts[0].get_filename() == "Shop_2026-12-03.pdf"
    assert msg["Subject"] == "Beleg Shop 2026-12-03: x"


def test_550_rejection_is_classified_and_masked(tmp_path, smtp_server):
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(PDF_A)
    account = make_account(smtp_port=smtp_server.port)
    smtp_server.sink.reject_senders.add(account.email)
    result = send_beleg(account, IMAP_LOGIN_SECRET, TARGET, pdf, "a.pdf", "x")
    assert result.status == ABGEWIESEN and result.code == 550
    assert "Security policy" in result.detail
    assert smtp_server.sink.envelopes == []


def test_unreachable_server_is_error_not_exception(tmp_path):
    from tests.mailservers import free_port
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(PDF_A)
    result = send_beleg(make_account(smtp_port=free_port()), "x", TARGET, pdf, "a.pdf", "x")
    assert result.status == FEHLER and result.code is None


def test_missing_pdf_is_error(tmp_path):
    result = send_beleg(make_account(), "x", TARGET, tmp_path / "fehlt.pdf", "a.pdf", "x")
    assert result.status == FEHLER and "nicht lesbar" in result.detail


def test_two_pdfs_in_one_mail_become_two_separate_mails(tmp_path, smtp_server):
    raw = build_mail(subject="Ihre Rechnung", message_id="<zwei@shop.example.com>",
                     attachments=[("rechnung-1.pdf", PDF_A, "application/pdf"),
                                  ("rechnung-2.pdf", PDF_B, "application/pdf")])
    account = make_account(smtp_port=smtp_server.port)
    ctx = make_context(tmp_path, accounts=[account], fetch=fetch_from({account.id: [raw]}))
    belege = collect(ctx)
    send_selected(ctx, belege)
    assert [b.status for b in belege] == [m.GESENDET, m.GESENDET]
    assert len(smtp_server.sink.envelopes) == 2
    payloads = sorted(_pdf_parts(e)[1][0].get_payload(decode=True) for e in smtp_server.sink.envelopes)
    assert payloads == sorted([PDF_A, PDF_B])
    for envelope in smtp_server.sink.envelopes:
        assert len(_pdf_parts(envelope)[1]) == 1
        assert envelope.mail_from == account.email


def test_pipeline_550_lands_in_ledger_as_abgewiesen_and_log_is_masked(tmp_path, smtp_server):
    raw = build_mail(subject="Ihre Rechnung", message_id="<abw@shop.example.com>",
                     attachments=[("rechnung.pdf", PDF_A, "application/pdf")])
    account = make_account(smtp_port=smtp_server.port)
    smtp_server.sink.reject_senders.add(account.email)
    lines = []
    ctx = make_context(tmp_path, accounts=[account], fetch=fetch_from({account.id: [raw]}))
    ctx.log = lines.append
    belege = send_selected(ctx, collect(ctx))
    assert belege[0].status == m.ABGEWIESEN
    entry = ctx.ledger.find(belege[0].key)
    assert entry.status == "abgewiesen" and entry.smtp_code == 550
    stored = (tmp_path / "ledger.json").read_text(encoding="utf-8")
    assert TARGET not in stored and TARGET not in "\n".join(lines)
    assert json.loads(stored)["entries"][0]["target"].endswith("@ziel.example.invalid")
