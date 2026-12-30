"""Versandprotokoll: Doppelversand-Schutz über Postfächer und Neustarts hinweg."""

from __future__ import annotations

import pytest

from belegbot import models as m
from belegbot.ledger import ABGEWIESEN, GESENDET, IN_ARBEIT, Ledger, LedgerError, ledger_key
from belegbot.mail.smtp_send import SendResult
from belegbot.pipeline import collect, send_selected
from tests.conftest import fetch_from, make_account, make_context, make_profile
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung_pdf

PDF = rechnung_pdf("L-1")


def _recording_send(calls, status=GESENDET, code=250):
    def send(account, password, target, path, filename, subject):
        calls.append((account.id, filename))
        return SendResult(status, code, "")
    return send


def _mail(mid="<l1@shop.example.com>", pdf=PDF):
    return build_mail(subject="Ihre Rechnung", message_id=mid, attachments=[("rechnung.pdf", pdf, "application/pdf")])


def test_ledger_key_variants():
    assert ledger_key("anhang", "m", "c") == "pdf:c"
    assert ledger_key("mailtext", "m", "c") == "mid:m"
    assert ledger_key("mailtext", "", "c") == "body:c"


def test_find_prefers_sent_over_rejected(tmp_path):
    ledger = Ledger(tmp_path / "l.json")
    ledger.finish(ledger.begin("pdf:x"), ABGEWIESEN, 550)
    ledger.finish(ledger.begin("pdf:x"), GESENDET, 250)
    assert Ledger(tmp_path / "l.json").find("pdf:x").status == GESENDET


def test_unreadable_ledger_blocks_everything(tmp_path):
    (tmp_path / "l.json").write_text("{ kaputt", encoding="utf-8")
    with pytest.raises(LedgerError):
        Ledger(tmp_path / "l.json")


def test_same_mail_in_two_mailboxes_is_sent_once(tmp_path):
    acc_a, acc_b = make_account(account_id="acc-a"), make_account(account_id="acc-b", email="zweit@example.com")
    raw = _mail()
    calls = []
    ctx = make_context(tmp_path, accounts=[acc_a, acc_b],
                       profiles=[make_profile("acc-a"), make_profile("acc-b")],
                       fetch=fetch_from({"acc-a": [raw], "acc-b": [raw]}), send=_recording_send(calls))
    belege = send_selected(ctx, collect(ctx))
    assert [b.status for b in belege] == [m.GESENDET, m.DUBLETTE]
    assert len(calls) == 1


def test_second_run_finds_duplicate_in_ledger(tmp_path):
    calls = []
    fetch = fetch_from({"acc-1": [_mail()]})
    send_selected(make_context(tmp_path, fetch=fetch, send=_recording_send(calls)),
                  collect(make_context(tmp_path, fetch=fetch)))
    ctx = make_context(tmp_path, fetch=fetch, send=_recording_send(calls))
    belege = send_selected(ctx, collect(ctx))
    assert belege[0].status == m.DUBLETTE and "gesendet am" in belege[0].detail
    assert len(calls) == 1


def test_same_pdf_with_other_message_id_is_duplicate(tmp_path):
    calls = []
    ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": [_mail("<a@x.example.com>"), _mail("<b@x.example.com>")]}),
                       send=_recording_send(calls))
    belege = send_selected(ctx, collect(ctx))
    assert [b.status for b in belege] == [m.GESENDET, m.DUBLETTE]


def test_in_arbeit_after_crash_is_never_resent_automatically(tmp_path):
    ledger_path = tmp_path / "ledger.json"
    first = make_context(tmp_path, fetch=fetch_from({"acc-1": [_mail()]}))
    beleg = collect(first)[0]
    first.ledger.begin(beleg.key)  # Absturz zwischen „in Arbeit“ und Ergebnis
    calls = []
    ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": [_mail()]}), send=_recording_send(calls),
                       ledger_path=ledger_path)
    belege = collect(ctx)
    assert belege[0].status == m.UNKLAR and not belege[0].selected
    send_selected(ctx, belege)
    assert calls == []
    belege[0].selected = True  # Nutzer bestätigt im Probelauf: nicht angekommen
    send_selected(ctx, belege)
    assert len(calls) == 1 and ctx.ledger.find(belege[0].key).status == GESENDET


def test_rejected_beleg_can_be_sent_again(tmp_path):
    calls = []
    fetch = fetch_from({"acc-1": [_mail()]})
    ctx = make_context(tmp_path, fetch=fetch, send=_recording_send(calls, ABGEWIESEN, 550))
    assert send_selected(ctx, collect(ctx))[0].status == m.ABGEWIESEN
    ctx = make_context(tmp_path, fetch=fetch, send=_recording_send(calls))
    belege = collect(ctx)
    assert belege[0].status == m.NEU
    assert send_selected(ctx, belege)[0].status == m.GESENDET


def test_ledger_entry_written_before_send(tmp_path):
    seen = []
    ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": [_mail()]}))

    def send(account, password, target, path, filename, subject):
        seen.append(Ledger(tmp_path / "ledger.json").entries[-1].status)
        return SendResult(GESENDET, 250, "")

    ctx.send = send
    send_selected(ctx, collect(ctx))
    assert seen == [IN_ARBEIT]


def test_count_sent_per_month(tmp_path):
    ledger = Ledger(tmp_path / "l.json")
    ledger.finish(ledger.begin("pdf:1"), GESENDET, 250)
    ledger.finish(ledger.begin("pdf:2"), ABGEWIESEN, 550)
    month = ledger.entries[0].finished[:7]
    assert ledger.count_sent(month) == 1
