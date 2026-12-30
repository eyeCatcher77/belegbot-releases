"""Erkennung in drei Ebenen: Vorlagen-Bibliothek, Vorlagen je Postfach, Vorschläge, DKIM."""

from __future__ import annotations

import json

import pytest

from belegbot import erkennung as er
from belegbot import models as m
from belegbot.mail.filters import is_excluded
from belegbot.mail.imap_fetch import fetch_headers, settings_for_days
from belegbot.pipeline import collect, fetch_suggestion_headers, run
from tests.conftest import fetch_from, make_account, make_context, make_profile
from tests.mailservers import IMAP_LOGIN_SECRET, build_mail
from tests.pdf_hilfe import rechnung_pdf

PDF = rechnung_pdf()
PDF_ATT = [("rechnung.pdf", PDF, "application/pdf")]


# ---------- Ebene 1: Bibliothek ----------
def test_library_file_is_valid_and_every_value_has_a_source():
    data = json.loads(er.library_file().read_text(encoding="utf-8"))
    lib = er.parse_library(data)
    assert len(lib.vorlagen) >= 11 and {"apple", "paddle", "fastspring", "stripe"} <= {v.id for v in lib.vorlagen}
    for raw in data["vorlagen"]:
        for value in raw["absender"] + raw["betreff"]:
            assert value["beleg"] == er.UNGEPRUEFT or value["beleg"].startswith("https://")
    assert "Rechnung" in lib.rechnungswoerter and "Invoice" in lib.rechnungswoerter


def test_unverified_templates_are_marked():
    lib = er.load_library()
    assert lib.get("google").ungeprueft and lib.get("google").label.endswith("(ungeprüft)")
    assert not lib.get("paddle").ungeprueft


def test_profile_templates_no_longer_in_code():
    assert not hasattr(m, "PROFILE_TEMPLATES")


# ---------- Ebene 2: je Postfach an- und abwählbar ----------
def test_all_templates_on_by_default_and_deselectable():
    lib = er.load_library()
    account = make_account()
    assert len(er.template_profiles(account, lib)) == len(lib.vorlagen)
    account.vorlagen_aus = ["telekom", "o2"]
    ids = {p.vorlage_id for p in er.template_profiles(account, lib)}
    assert "telekom" not in ids and "o2" not in ids and "apple" in ids


def test_template_hit_needs_matching_domain(tmp_path):
    # erfundene Vorlage: keine echte Absenderadresse im Test
    apple = er.Vorlage("shop", "Shop", [("email.shop.example", "erfunden")], [("Your receipt from Shop", "erfunden")])
    account = make_account()
    profile = er.template_profiles(account, er.Library([apple], []))[0]
    good = build_mail(sender="Shop <no_reply@email.shop.example>", subject="Your receipt from Shop.",
                      text="Receipt number: 12-34\nAmount paid: 10.00 EUR\nDate paid: December 1, 2026")
    fake = build_mail(sender="Shop <no_reply@email.shop.example.betrug.example>", subject="Your receipt from Shop.",
                      text="Erfundene Quittung " * 5)
    ctx = make_context(tmp_path, accounts=[account], profiles=[],
                       fetch=lambda acc, pw, profiles, settings, **kw: iter([(profile, good), (profile, fake)]))
    ctx.library = er.Library([apple], [])
    belege = collect(ctx)
    assert len(belege) == 1 and belege[0].status == m.NEU and belege[0].profile_name == "Shop"


# ---------- DKIM ----------
@pytest.mark.parametrize("sender_filter, domains", [
    ("shop.example.com", ["shop.example.com"]),
    ("@Shop.example.com, r@abo.example.org", ["shop.example.com", "abo.example.org"]),
    ("Shop, Müller GmbH, ", []), ("", []),
])
def test_profil_domains(sender_filter, domains):
    assert er.profil_domains(sender_filter) == domains


@pytest.mark.parametrize("auth, status", [("pass", m.NEU), ("fail", m.VORSCHLAG), (None, m.VORSCHLAG)])
def test_profile_hit_counts_only_with_dkim_pass(tmp_path, auth, status):
    raw = build_mail(attachments=PDF_ATT, auth=auth)
    belege = collect(make_context(tmp_path, fetch=fetch_from({"acc-1": [raw]})))
    assert [b.status for b in belege] == [status]
    if status == m.VORSCHLAG:
        assert belege[0].unbestaetigt and not belege[0].selected and "Echtheit" in belege[0].detail


def test_dkim_duty_switched_off_means_suggestions_only(tmp_path):
    raw = build_mail(attachments=PDF_ATT, auth=None)
    ctx = make_context(tmp_path, profiles=[make_profile(dkim_pflicht=False)], fetch=fetch_from({"acc-1": [raw]}))
    (beleg,) = collect(ctx)
    assert beleg.status == m.VORSCHLAG and "abgeschaltet" in beleg.detail          # seit 2d-1 nie automatisch


def test_dkim_suggestion_is_never_sent_automatically(tmp_path):
    calls = []
    raw = build_mail(attachments=PDF_ATT, auth="fail")
    ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": [raw]}), send=lambda *a: calls.append(a))
    report = run(ctx, dry_run=False)
    assert calls == [] and report.count(m.VORSCHLAG) == 1


# ---------- Ebene 3: Auffangnetz „Vorschläge“ ----------
def _header(sender="Abo Dienst <billing@abo.example.org>", subject="Your receipt #123", mid="m-1"):
    return er.HeaderInfo(sender=sender, subject=subject, date="2026-12-01", message_id_hash=mid)


def test_invoice_like_mail_without_profile_becomes_suggestion(tmp_path):
    calls = []
    ctx = make_context(tmp_path, fetch=fetch_from({}), send=lambda *a: calls.append(a),
                       suggestions=lambda *a, **k: [_header()])
    report = run(ctx, dry_run=False)
    (beleg,) = report.belege
    assert beleg.status == m.VORSCHLAG and beleg.kind == "vorschlag" and not beleg.sendable
    assert calls == []


def test_profile_hit_is_not_repeated_as_suggestion(tmp_path):
    from belegbot.util import message_id_hash
    raw = build_mail(attachments=PDF_ATT, message_id="<treffer@shop.example.com>")
    mid = message_id_hash("<treffer@shop.example.com>")
    ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": [raw]}),
                       suggestions=lambda *a, **k: [_header(sender="r@shop.example.com", mid=mid)])
    assert [b.status for b in collect(ctx)] == [m.NEU]


def test_excluded_sender_is_not_suggested(tmp_path):
    ctx = make_context(tmp_path, fetch=fetch_from({}), suggestions=lambda *a, **k: [_header()])
    ctx.conf.exclusions.append(m.ExclusionEntry(key="absender:abo.example.org"))
    assert collect(ctx) == []


def test_sender_exclusion_keys_and_is_excluded():
    assert er.sender_exclusion_keys("Abo <Billing@Abo.example.org>") == [
        "absender:billing@abo.example.org", "absender:abo.example.org"]
    assert is_excluded("", "", {"absender:abo.example.org"}, sender="x <y@abo.example.org>")
    assert not is_excluded("", "", {"absender:abo.example.org"}, sender="x <y@shop.example.com>")


# ---------- Absender-Übersicht (Gruppierung) ----------
def test_group_by_domain_highlights_invoice_like_first():
    words = er.load_library().rechnungswoerter
    headers = [_header("a <n@news.example.org>", "Newsletter Dezember", "1"),
               _header("a <n@news.example.org>", "Newsletter November", "2"),
               _header("a <n@news.example.org>", "Newsletter Oktober", "3"),
               _header("b <r@abo.example.org>", "Ihre Rechnung Dezember", "4"),
               _header("b <r@abo.example.org>", "Receipt for your payment", "5")]
    groups = er.group_by_domain(headers, words, examples=2)
    assert [g.domain for g in groups] == ["abo.example.org", "news.example.org"]
    assert groups[0].invoice_like and groups[0].count == 2 and set(groups[0].words) == {"Rechnung", "Receipt"}
    assert not groups[1].invoice_like and len(groups[1].subjects) == 2


def test_suggest_profile_from_domain():
    profile = er.suggest_profile("abo.example.org", "acc-1", ["Rechnung", "Receipt"])
    assert profile.sender_filter == "abo.example.org" and profile.subject_filter == "Rechnung,Receipt"
    assert profile.belegtyp_id == m.DEFAULT_BELEGTYP_ID and profile.dkim_pflicht


# ---------- nur Kopfzeilen gegen pymap (127.0.0.1) ----------
def test_fetch_headers_against_pymap_reads_only_headers(imap_server):
    imap_server.append(build_mail(sender="Abo <r@abo.example.org>", subject="Ihre Rechnung 4711",
                                  attachments=PDF_ATT, message_id="<h1@abo.example.org>"))
    imap_server.append(build_mail(sender="News <n@news.example.org>", subject="Neuigkeiten",
                                  message_id="<h2@news.example.org>"))
    account = make_account(imap_port=imap_server.port)
    flags_before = imap_server.flags()
    headers = fetch_headers(account, IMAP_LOGIN_SECRET, settings_for_days(90))
    ours = [h for h in headers if h.domain in ("abo.example.org", "news.example.org")]
    assert {h.subject for h in ours} == {"Ihre Rechnung 4711", "Neuigkeiten"}
    assert all(h.signiert for h in ours)
    assert imap_server.flags() == flags_before          # nur lesend: kein \Seen gesetzt


def test_suggestion_headers_and_profile_test_against_pymap(imap_server):
    imap_server.append(build_mail(sender="Abo <r@abo.example.org>", subject="Ihre Rechnung 4712",
                                  message_id="<h3@abo.example.org>"))
    account = make_account(imap_port=imap_server.port)
    words = er.load_library().rechnungswoerter
    found = fetch_suggestion_headers(account, IMAP_LOGIN_SECRET, m.AppSettings(), words)
    assert any(h.subject == "Ihre Rechnung 4712" for h in found)
    profile = make_profile(sender_filter="abo.example.org", subject_filter="Rechnung")
    hits = fetch_headers(account, IMAP_LOGIN_SECRET, settings_for_days(90), profile=profile)
    assert [h.subject for h in hits] == ["Ihre Rechnung 4712"]


def test_settings_for_days():
    from datetime import datetime
    s = settings_for_days(90, today=datetime(2026, 12, 11))
    assert s.date_from == "2026-09-12" and s.date_filter_months == 0
