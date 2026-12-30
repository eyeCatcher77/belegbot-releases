"""Ablauf: Belegtyp, Ausnahmeliste, Probelauf, Beigaben, XML/ZUGFeRD, Mailtext-PDF."""

from __future__ import annotations

import os
import time

from belegbot import models as m
from belegbot.ledger import GESENDET
from belegbot.mail.smtp_send import SendResult
from belegbot.pipeline import cleanup_outbox, collect, run, send_selected
from belegbot.render.fake import FakeRenderer
from tests.conftest import fetch_from, make_context, make_profile
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung_pdf, text_pdf
from tests.test_convert import zugferd_pdf

PDF = rechnung_pdf("P-1")
AGB = text_pdf(["Allgemeine Geschäftsbedingungen", "der Muster Lieferant GmbH"])
BODY = "Vielen Dank für Ihre Bestellung. Rechnungsbetrag 12,34 EUR, Rechnungsnummer TEST-1."


def _send(calls):
    def send(account, password, target, path, filename, subject):
        calls.append({"target": target, "filename": filename, "subject": subject, "bytes": open(path, "rb").read()})
        return SendResult(GESENDET, 250, "")
    return send


def _ctx(tmp_path, *mails, **kw):
    return make_context(tmp_path, fetch=fetch_from({"acc-1": list(mails)}), **kw)


def test_dry_run_sends_nothing(tmp_path):
    calls = []
    report = run(_ctx(tmp_path, build_mail(attachments=[("r.pdf", PDF, "application/pdf")]), send=_send(calls)),
                 dry_run=True)
    assert report.dry_run and calls == [] and report.count(m.NEU) == 1


def test_first_run_forces_dry_run(tmp_path):
    calls = []
    ctx = _ctx(tmp_path, build_mail(attachments=[("r.pdf", PDF, "application/pdf")]), send=_send(calls),
               first_run_done=False)
    assert run(ctx).dry_run and calls == []


def test_run_sends_after_first_run(tmp_path):
    calls = []
    report = run(_ctx(tmp_path, build_mail(attachments=[("r.pdf", PDF, "application/pdf")]), send=_send(calls)))
    assert not report.dry_run and report.count(m.GESENDET) == 1 and calls[0]["bytes"] == PDF


def test_only_checked_rows_are_sent(tmp_path):
    calls = []
    ctx = _ctx(tmp_path, build_mail(message_id="<1@x.example.com>", attachments=[("a.pdf", PDF, "application/pdf")]),
               build_mail(message_id="<2@x.example.com>", attachments=[("b.pdf", PDF + b"2", "application/pdf")]),
               send=_send(calls))
    belege = collect(ctx)
    belege[1].selected = False
    send_selected(ctx, belege)
    assert len(calls) == 1 and belege[1].status == m.NEU


def test_speaking_filename_and_subject(tmp_path):
    from datetime import datetime
    calls = []
    raw = build_mail(subject="Ihre Rechnung Nr. 77", date=datetime(2026, 12, 3, 10, 0),
                     attachments=[("RE_0815.pdf", PDF, "application/pdf")])
    ctx = make_context(tmp_path, profiles=[make_profile(name="Apple")], fetch=fetch_from({"acc-1": [raw]}),
                       send=_send(calls))
    send_selected(ctx, collect(ctx))
    assert calls[0]["filename"] == "Apple_2026-12-03.pdf"
    assert calls[0]["subject"] == "Beleg Apple 2026-12-03: Ihre Rechnung Nr. 77"


def test_supplements_like_agb_are_not_sent(tmp_path):
    calls = []
    raw = build_mail(attachments=[("Rechnung.pdf", PDF, "application/pdf"),
                                  ("AGB_2026.pdf", AGB, "application/pdf"),
                                  ("Widerrufsbelehrung.pdf", b"%PDF-1.4\n% Scan ohne Text\n%%EOF\n", "application/pdf")])
    ctx = _ctx(tmp_path, raw, send=_send(calls))
    belege = collect(ctx)
    assert [b.status for b in belege] == [m.NEU, m.BEIGABE, m.BEIGABE]
    send_selected(ctx, belege)
    assert [c["bytes"] for c in calls] == [PDF]


def test_supplement_keywords_are_configurable(tmp_path):
    ctx = _ctx(tmp_path, build_mail(attachments=[("Sammelblatt.pdf", PDF, "application/pdf")]))
    assert collect(ctx)[0].status == m.NEU
    ctx.conf.listen.append(m.ListenEintrag("sammelblatt"))                        # bis 0.11: excluded_attachment_keywords
    assert collect(ctx)[0].status == m.BEIGABE


def test_xml_invoice_goes_to_manual_list_and_is_never_sent(tmp_path):
    calls = []
    ctx = _ctx(tmp_path, build_mail(text=BODY, attachments=[("xrechnung.xml", b"<Invoice/>", "application/xml")]),
               send=_send(calls))
    report = run(ctx)
    assert [b.status for b in report.manual] == [m.MANUELL]
    assert calls == []  # auch kein Mailtext-PDF neben einer E-Rechnung


def test_zugferd_pdf_is_sent_byte_identical(tmp_path):
    calls = []
    data = zugferd_pdf()
    run(_ctx(tmp_path, build_mail(attachments=[("zugferd.pdf", data, "application/pdf")]), send=_send(calls)))
    assert calls[0]["bytes"] == data


def test_mail_text_becomes_pdf_when_no_attachment(tmp_path):
    renderer = FakeRenderer()
    belege = collect(_ctx(tmp_path, build_mail(text=BODY), renderer=renderer))
    assert [b.kind for b in belege] == ["mailtext"] and belege[0].status == m.NEU
    assert "TEST-1" in renderer.calls[0] and "Content-Security-Policy" in renderer.calls[0]


def test_short_mail_text_without_attachment_is_ignored(tmp_path):
    assert collect(_ctx(tmp_path, build_mail(text="Hallo"))) == []


def test_render_error_is_shown_not_sent(tmp_path):
    belege = collect(_ctx(tmp_path, build_mail(text=BODY), renderer=FakeRenderer(fail=True)))
    assert belege[0].status == m.FEHLER and not belege[0].selected


def test_exclusion_list_by_key_and_by_mail(tmp_path):
    raw = build_mail(message_id="<aus@x.example.com>", attachments=[("a.pdf", PDF, "application/pdf")])
    ctx = _ctx(tmp_path, raw)
    beleg = collect(ctx)[0]
    ctx.conf.exclusions.append(m.ExclusionEntry(key=beleg.key, label="Testausnahme"))
    assert collect(ctx)[0].status == m.AUSGESCHLOSSEN
    ctx.conf.exclusions[:] = [m.ExclusionEntry(key=f"mail:{beleg.message_id_hash}", label="ganze Mail")]
    assert collect(ctx)[0].status == m.AUSGESCHLOSSEN


def test_belegtyp_default_and_target_lookup(tmp_path):
    calls = []
    ctx = _ctx(tmp_path, build_mail(attachments=[("a.pdf", PDF, "application/pdf")]), send=_send(calls))
    belege = send_selected(ctx, collect(ctx))
    assert belege[0].belegtyp_id == m.DEFAULT_BELEGTYP_ID
    assert calls[0]["target"].endswith("@ziel.example.invalid")


def test_inactive_or_unconfigured_belegtyp_blocks_sending(tmp_path):
    ctx = _ctx(tmp_path, build_mail(attachments=[("a.pdf", PDF, "application/pdf")]), targets={})
    assert collect(ctx)[0].status == m.OHNE_ZIEL
    ctx = make_context(tmp_path, profiles=[make_profile(belegtyp_id="rechnungsausgang")],
                       fetch=fetch_from({"acc-1": [build_mail(attachments=[("a.pdf", PDF, "application/pdf")])]}),
                       targets={"rechnungsausgang": "x@ziel.example.invalid"})
    assert collect(ctx)[0].status == m.OHNE_ZIEL  # Rechnungsausgang ist in V1 inaktiv


def test_second_belegtyp_routes_to_its_own_target(tmp_path):
    calls = []
    ctx = make_context(tmp_path, profiles=[make_profile(belegtyp_id="rechnungsausgang")],
                       fetch=fetch_from({"acc-1": [build_mail(attachments=[("a.pdf", PDF, "application/pdf")])]}),
                       targets={"rechnungsausgang": "ausgang@ziel.example.invalid"}, send=_send(calls))
    ctx.conf.belegtyp("rechnungsausgang").active = True
    send_selected(ctx, collect(ctx))
    assert calls[0]["target"] == "ausgang@ziel.example.invalid"


def test_blacklisted_mail_is_skipped(tmp_path):
    ctx = make_context(tmp_path, profiles=[make_profile(blacklist="newsletter")],
                       fetch=fetch_from({"acc-1": [build_mail(subject="Rechnung Newsletter",
                                                              attachments=[("a.pdf", PDF, "application/pdf")])]}))
    assert collect(ctx) == []


def test_mailbox_error_does_not_stop_other_mailboxes(tmp_path):
    from tests.conftest import make_account

    def fetch(account, *a, **k):
        if account.id == "acc-a":
            raise OSError("Verbindung abgebrochen")
        yield make_profile("acc-b"), build_mail(attachments=[("a.pdf", PDF, "application/pdf")])

    ctx = make_context(tmp_path, accounts=[make_account(account_id="acc-a"), make_account(account_id="acc-b")],
                       profiles=[make_profile("acc-a"), make_profile("acc-b")], fetch=fetch)
    assert len(collect(ctx)) == 1


def test_cleanup_outbox_removes_old_folders(tmp_path):
    old, new = tmp_path / "alt", tmp_path / "neu"
    old.mkdir()
    new.mkdir()
    past = time.time() - 100 * 86400
    os.utime(old, (past, past))
    assert cleanup_outbox(tmp_path, 90) == 1
    assert not old.exists() and new.exists()
