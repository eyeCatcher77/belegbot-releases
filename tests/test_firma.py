"""Ebene „Firma“: Zuordnung, nicht eindeutig = nicht senden, Dublettenschutz über Firmen,
Übernahme aus 0.2.0. Nur erfundene Daten, Versand über Attrappen."""

from __future__ import annotations

import email
import json

from belegbot import models as m
from belegbot.firma import recipients, remember, resolve_firma
from belegbot.ledger import Ledger
from belegbot.mail.smtp_send import SendResult
from belegbot.pipeline import collect, send_selected
from belegbot.store import load_config, save_config
from tests.conftest import IMAP_LOGIN_SECRET, fetch_from, make_account, make_context, make_profile
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung_pdf

PDF_A = rechnung_pdf("A-1")
FIRMEN = [m.Firma("fa", "Alpha GmbH"), m.Firma("fb", "Beta GmbH")]
TARGETS = {"fa:rechnungseingang": "ziel-a@ziel.example.invalid", "fb:rechnungseingang": "ziel-b@ziel.example.invalid"}


def _mail(subject="Ihre Rechnung", to=None, pdf=PDF_A, mid=None, text=None):
    return build_mail(subject=subject, attachments=[("r.pdf", pdf, "application/pdf")], message_id=mid, text=text,
                      to=to or "kunde@example.com")


def _ctx(tmp_path, accounts, raws, profiles=None, sent=None):
    def send(account, password, target, path, filename, subject):
        sent.append((account.id, target))
        return SendResult("gesendet", 250, "")
    return make_context(tmp_path, accounts=accounts, profiles=profiles if profiles is not None else
                        [make_profile(a.id, id=f"p-{a.id}") for a in accounts],
                        fetch=fetch_from(raws), targets=TARGETS, firmen=[m.Firma(f.id, f.name) for f in FIRMEN],
                        send=send if sent is not None else None)


def _resolve(conf, account, profile, raw, sender="rechnung@shop.example.com"):
    msg = email.message_from_bytes(raw)
    from belegbot.mail.parse import body_text_for_filters
    return resolve_firma(conf, account, profile, msg, str(msg["Subject"]), body_text_for_filters(msg), "mid1", sender)


# ---------- Zuordnung nach der Tabelle 6.7 ----------
def test_fixed_account_goes_to_its_firma(tmp_path):
    account = make_account()
    account.firma_id = "fb"
    sent = []
    ctx = _ctx(tmp_path, [account], {"acc-1": [_mail()]}, sent=sent)
    belege = collect(ctx)
    assert [(b.firma_id, b.status) for b in belege] == [("fb", m.NEU)]
    send_selected(ctx, belege)
    assert sent == [("acc-1", "ziel-b@ziel.example.invalid")]
    assert Ledger(tmp_path / "ledger.json").entries[0].firma_id == "fb"


def test_alias_recipient_decides_firma():
    conf = m.Config(firmen=list(FIRMEN))
    account = make_account()
    account.empfaenger_firmen = {"b@beta.example": "fb", "a@alpha.example": "fa"}
    profile = make_profile()
    assert _resolve(conf, account, profile, _mail(to="Beta <B@Beta.example>")) == ("fb", "")
    assert _resolve(conf, account, profile, _mail(to="a@alpha.example"))[0] == "fa"
    both = _mail(to="a@alpha.example, b@beta.example")
    assert recipients(email.message_from_bytes(both)) == {"a@alpha.example", "b@beta.example"}
    firma, reason = _resolve(conf, account, profile, both)
    assert firma is None and "mehreren Firmen" in reason


def test_profile_rule_by_subject_or_text():
    conf = m.Config(firmen=list(FIRMEN))
    account = make_account()
    conf.profiles = [make_profile(id="ra", firma_id="fa", firma_regel="Alpha GmbH"),
                     make_profile(id="rb", firma_id="fb", firma_regel="Beta GmbH, Kd-Nr. 4711")]
    assert _resolve(conf, account, conf.profiles[0], _mail(subject="Rechnung für Beta GmbH"))[0] == "fb"
    assert _resolve(conf, account, conf.profiles[0], _mail(text="Kundennummer: Kd-Nr. 4711 – Rechnung"))[0] == "fb"
    assert _resolve(conf, account, conf.profiles[0], _mail(subject="Rechnung Alpha GmbH und Beta GmbH"))[0] is None


def test_unclear_is_not_sent_and_answer_is_remembered(tmp_path):
    account = make_account()            # gemeinsames Postfach (firma_id ""), zwei Firmen
    sent = []
    raw = _mail(mid="<apple-1@shop.example.com>")
    ctx = _ctx(tmp_path, [account], {"acc-1": [raw]}, sent=sent)
    belege = collect(ctx)
    assert [(b.status, b.firma_id, b.sendable) for b in belege] == [(m.FIRMA_OFFEN, "", False)]
    assert "nicht eindeutig" in belege[0].detail
    send_selected(ctx, belege)
    assert sent == []                                         # nicht eindeutig = nicht senden
    remember(ctx.conf, belege[0], "fa", for_sender=False)     # Auswahl im Probelauf
    again = collect(ctx)
    assert [(b.status, b.firma_id) for b in again] == [(m.NEU, "fa")]
    other = _mail(mid="<apple-2@shop.example.com>", pdf=rechnung_pdf("B-1"))
    ctx.fetch = fetch_from({"acc-1": [other]})
    assert collect(ctx)[0].status == m.FIRMA_OFFEN            # nur diese Mail gemerkt
    remember(ctx.conf, belege[0], "fb", for_sender=True, sender_addr="Rechnung@Shop.example.com")
    assert collect(ctx)[0].firma_id == "fb"                   # jetzt für den ganzen Absender


def test_single_firma_needs_no_assignment(tmp_path):
    ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": [_mail()]}))
    assert [(b.firma_id, b.status) for b in collect(ctx)] == [(m.DEFAULT_FIRMA_ID, m.NEU)]


def test_duplicate_protection_across_firmen(tmp_path):
    a, b = make_account(account_id="acc-1"), make_account(account_id="acc-2", email="zwei@example.com")
    a.firma_id, b.firma_id = "fa", "fb"
    sent = []
    ctx = _ctx(tmp_path, [a, b], {"acc-1": [_mail()], "acc-2": [_mail()]}, sent=sent)
    ctx.secrets.passwords["acc-2"] = IMAP_LOGIN_SECRET
    belege = collect(ctx)
    assert [b.status for b in belege] == [m.NEU, m.DUBLETTE]
    send_selected(ctx, belege)
    assert len(sent) == 1
    ctx2 = _ctx(tmp_path, [b], {"acc-2": [_mail()]}, sent=sent)      # späterer Lauf nur Firma B
    assert collect(ctx2)[0].status == m.DUBLETTE


def test_only_firma_skips_other_firmen(tmp_path):
    a, b = make_account(account_id="acc-1"), make_account(account_id="acc-2")
    a.firma_id, b.firma_id = "fa", "fb"
    fetched = []

    def fetch(account, password, profiles, settings, log=None, should_stop=None):
        fetched.append(account.id)
        yield profiles[0], _mail()
    ctx = _ctx(tmp_path, [a, b], {})
    ctx.secrets.passwords["acc-2"] = IMAP_LOGIN_SECRET
    ctx.fetch, ctx.only_firma = fetch, "fb"
    assert [x.firma_id for x in collect(ctx)] == ["fb"] and fetched == ["acc-2"]


def test_targets_and_vorlagen_are_per_firma(tmp_path):
    account = make_account()
    account.firma_id = "fb"
    ctx = _ctx(tmp_path, [account], {"acc-1": [_mail()]})
    ctx.secrets.targets = {"fa:rechnungseingang": "ziel-a@ziel.example.invalid"}    # Firma B ohne Zieladresse
    assert collect(ctx)[0].status == m.OHNE_ZIEL
    from belegbot.pipeline import _template_profiles
    from belegbot.erkennung import load_library
    library = load_library()
    ctx.conf.firma("fb").vorlagen_aus = [library.vorlagen[0].id]
    assert library.vorlagen[0].id not in {p.vorlage_id for p in _template_profiles(ctx, account, library)}


def test_count_sent_per_firma_counts_old_entries_for_first_firma(tmp_path):
    ledger = Ledger(tmp_path / "l.json")
    for key, firma in (("k1", ""), ("k2", "fa"), ("k3", "fb")):
        ledger.finish(ledger.begin(key, firma_id=firma), "gesendet")
    month = ledger.entries[0].finished[:7]
    assert ledger.count_sent(month) == 3
    assert ledger.count_sent(month, "fa", default_firma="fa") == 2
    assert ledger.count_sent(month, "fb", default_firma="fa") == 1


# ---------- Übernahme aus 0.2.0 ----------
def test_migration_from_020_is_lossless_with_backup(tmp_path, isolated_home):
    old = {"schema": 1,
           "accounts": [{"id": "a1", "name": "Arbeit", "email": "arbeit@example.com", "erechnung_aktiv": True},
                        {"id": "a2", "name": "Apple-ID", "email": "apple@example.com"}],
           "profiles": [{"id": "p1", "name": "Shop", "account_id": "a1", "belegtyp_id": "rechnungsausgang"}],
           "belegtypen": [{"id": "rechnungseingang", "name": "Rechnungseingang", "active": True},
                          {"id": "rechnungsausgang", "name": "Ausgang", "active": True}],
           "exclusions": [{"key": "pdf:abc", "label": "AGB"}],
           "settings": {"first_run_done": True, "support_contact": "Steuerbüro Muster, Tel. 0000"}}
    path = tmp_path / "config.json"
    raw = json.dumps(old, ensure_ascii=False)
    path.write_text(raw, encoding="utf-8")
    isolated_home["zieladresse:rechnungseingang"] = "ein-1@ziel.example.invalid"
    isolated_home["zieladresse:rechnungsausgang"] = "aus-1@ziel.example.invalid"
    isolated_home["erechnung:a1"] = "erechnung@postfach.example.invalid"

    conf = load_config(path)

    backups = list(tmp_path.glob("config.vor-0.3.0-*.json"))
    assert len(backups) == 1 and backups[0].read_text(encoding="utf-8") == raw      # Sicherung vorher, unverändert
    assert [(f.id, f.name, f.erechnung_aktiv) for f in conf.firmen] == [("firma-1", "Firma 1", True)]
    assert [(a.id, a.firma_id) for a in conf.accounts] == [("a1", "firma-1"), ("a2", "firma-1")]
    assert conf.profiles[0].belegtyp_id == "rechnungsausgang" and conf.exclusions[0].key == "pdf:abc"
    assert conf.settings.first_run_done and conf.settings.support_contact == "Steuerbüro Muster, Tel. 0000"
    assert [b.name for b in conf.belegtypen] == ["Rechnungseingang", "Ausgang"]
    assert isolated_home["zieladresse:firma-1:rechnungseingang"] == "ein-1@ziel.example.invalid"
    assert isolated_home["zieladresse:firma-1:rechnungsausgang"] == "aus-1@ziel.example.invalid"
    assert isolated_home["erechnung:firma:firma-1"] == "erechnung@postfach.example.invalid"
    assert isolated_home["zieladresse:rechnungseingang"] == "ein-1@ziel.example.invalid"   # alte Einträge bleiben
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["schema"] == 2 and "ziel.example" not in path.read_text(encoding="utf-8")
    load_config(path)
    assert len(list(tmp_path.glob("config.vor-0.3.0-*.json"))) == 1                      # nur einmal übernommen


def test_new_config_roundtrip_keeps_firmen_and_zuordnungen(tmp_path):
    conf = m.Config(firmen=list(FIRMEN), zuordnungen={"mail:h1": "fb"})
    account = make_account()
    account.empfaenger_firmen = {"b@beta.example": "fb"}
    conf.accounts = [account]
    conf.profiles = [make_profile(firma_id="fa", firma_regel="Alpha")]
    loaded = load_config(save_config(conf, tmp_path / "c.json"))
    assert loaded.firmen == conf.firmen and loaded.zuordnungen == {"mail:h1": "fb"}
    assert loaded.accounts[0].empfaenger_firmen == {"b@beta.example": "fb"}
    assert loaded.profiles[0].firma_regel == "Alpha"
