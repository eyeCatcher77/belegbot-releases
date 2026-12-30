"""Stufe 2h: Stichtag je Firma, „nächster Abruf“ aus dem Takt, Autostart-Rückfrage nach einer Aktualisierung.

Nur erfundene Daten. Nie echte Registrierung (Ablage als Datei, conftest sichert ab), keine Aufgabenplanung, kein Netz
außer dem lokalen Testserver (127.0.0.1).
"""

from __future__ import annotations

import imaplib
import json
import re
import time
from datetime import date, datetime, timedelta

import pytest
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QDialog, QLabel

from belegbot import autostart
from belegbot import models as m
from belegbot import stichtag as st
from belegbot.ledger import Ledger
from belegbot.mail.imap_fetch import fetch_messages, imap_date_args
from belegbot.mail.smtp_send import SendResult
from belegbot.pipeline import collect, run
from belegbot.store import load_config, save_config
from belegbot.ui import mandant, stichtag_wahl, tray
from belegbot.ui.dry_run import DryRunDialog
from belegbot.ui.setup_window import SetupWindow
from belegbot.ui.stichtag_wahl import StichtagWahl
from belegbot.util import format_imap_date
from tests.conftest import make_account, make_context, make_profile
from tests.mailservers import IMAP_LOGIN_SECRET, build_mail
from tests.pdf_hilfe import rechnung_pdf
from tests.test_mandant_ui import _window, eingerichtet
from tests.test_ui_accessibility import _beleg

PDF = rechnung_pdf()
HEUTE = date(2026, 12, 15)                                       # fest: ein Lauf über Mitternacht ändert nichts (2t)
STICHTAG = HEUTE - timedelta(days=5)
NULL_UHR = datetime.combine(STICHTAG, datetime.min.time())       # 00:00 Uhr Ortszeit am Stichtag


@pytest.fixture(autouse=True)
def feste_uhr(monkeypatch):
    """„Heute“ ist in App und Test derselbe Tag, egal wann der Lauf beginnt oder endet."""
    class Heute(date):
        @classmethod
        def today(cls):
            return HEUTE
    monkeypatch.setattr(st, "date", Heute)
    monkeypatch.setattr(stichtag_wahl, "date", Heute)


def _mail(tag: str, eingang=None, kopf=None):
    raw = build_mail(subject=f"Ihre Rechnung {tag}", message_id=f"<st-{tag}@shop.example.com>",
                     date=kopf or (eingang.astimezone() if eingang else None),
                     attachments=[(f"r{tag}.pdf", PDF + tag.encode(), "application/pdf")])
    return st.rohmail(raw, eingang) if eingang else raw


def _ctx(tmp_path, mails, calls, gesehen=None, **kw):
    def fetch(account, password, profiles, settings, log=None, should_stop=None):
        if gesehen is not None:
            gesehen.append(settings)
        for raw in mails:
            yield profiles[0], raw
    ctx = make_context(tmp_path, fetch=fetch, stichtag=STICHTAG.strftime(st.FORMAT), **kw)
    ctx.send = lambda *a: calls.append(a) or SendResult("gesendet", 250, "")
    return ctx


# ---------- 1 Stichtag: exakt ab 00:00 Uhr ----------
@pytest.mark.parametrize("fall, eingang, gesendet", [
    ("tag_davor", NULL_UHR - timedelta(days=1), False),
    ("minute_davor", NULL_UHR - timedelta(minutes=1), False),
    ("null_uhr", NULL_UHR, True),
])
def test_mail_before_stichtag_is_neither_shown_nor_sent(tmp_path, fall, eingang, gesendet):
    calls = []
    probe = collect(_ctx(tmp_path, [_mail(fall, eingang)], calls))           # Probelauf-Vorschau
    assert [b.status for b in probe] == ([m.NEU] if gesendet else [])
    report = run(_ctx(tmp_path, [_mail(fall, eingang)], calls), dry_run=False)
    assert len(calls) == (1 if gesendet else 0) and report.count(m.VORSCHLAG) == 0


@pytest.mark.parametrize("kopf, gesendet", [(NULL_UHR - timedelta(minutes=1), False), (NULL_UHR, True)])
def test_without_internaldate_the_date_header_counts(tmp_path, kopf, gesendet):
    calls = []
    run(_ctx(tmp_path, [_mail("kopf", kopf=kopf.astimezone())], calls), dry_run=False)
    assert len(calls) == (1 if gesendet else 0)


def test_internaldate_wins_over_date_header(tmp_path):
    mail = _mail("server", eingang=NULL_UHR - timedelta(minutes=1), kopf=(NULL_UHR + timedelta(days=1)).astimezone())
    assert collect(_ctx(tmp_path, [mail], [])) == []


def test_suggestions_before_stichtag_are_not_listed(tmp_path):
    from belegbot import erkennung as er

    def header(mid, eingang):
        return er.HeaderInfo(sender="Abo <billing@abo.example.org>", subject="Your receipt", date="2026-01-01",
                             message_id_hash=mid, eingang=eingang)
    ctx = _ctx(tmp_path, [], [], suggestions=lambda *a, **k: [header("alt", NULL_UHR - timedelta(minutes=1)),
                                                             header("neu", NULL_UHR)])
    assert [b.message_id_hash for b in collect(ctx)] == ["neu"]


def test_unclear_firm_uses_latest_stichtag(tmp_path):
    firmen = [m.Firma("fa", "Alpha GmbH", stichtag=(STICHTAG - timedelta(days=30)).strftime(st.FORMAT)),
              m.Firma("fb", "Beta GmbH", stichtag=STICHTAG.strftime(st.FORMAT))]
    account = make_account()
    account.firma_id = ""
    ctx = _ctx(tmp_path, [_mail("unklar", NULL_UHR - timedelta(days=1))], [], firmen=firmen, accounts=[account])
    assert collect(ctx) == []                                            # vor dem spätesten Stichtag: nichts


def test_real_imap_server_internaldate_reaches_the_filter(imap_server):
    conn = imap_server.client()
    try:
        typ, _ = conn.append("INBOX", None, imaplib.Time2Internaldate(time.mktime(NULL_UHR.timetuple())),
                             build_mail(subject="Ihre Rechnung ST-PYMAP", message_id="<st-pymap@shop.example.com>"))
        assert typ == "OK"
    finally:
        conn.logout()
    settings = m.AppSettings()
    settings.date_filter_months = 0
    found = list(fetch_messages(make_account(imap_port=imap_server.port), IMAP_LOGIN_SECRET,
                                [make_profile(subject_filter="ST-PYMAP", sender_filter="")], settings))
    assert len(found) == 1 and found[0][1].eingang == NULL_UHR
    assert not st.vor_stichtag(found[0][1].eingang, STICHTAG)
    assert st.vor_stichtag(found[0][1].eingang, STICHTAG + timedelta(days=1))


# ---------- 1 Suchfenster: SINCE = max(Stichtag, heute − Suchfenster) ----------
def test_since_is_later_of_stichtag_and_search_window():
    s = m.AppSettings()
    s.date_filter_months = 3
    juenger, aelter = HEUTE - timedelta(days=5), HEUTE - timedelta(days=200)
    assert st.suchbeginn(s, juenger, HEUTE) == juenger
    assert st.suchbeginn(s, aelter, HEUTE) == HEUTE - timedelta(days=90)
    assert imap_date_args(st.such_settings(s, juenger, HEUTE)) == ["SINCE", format_imap_date(
        datetime.combine(juenger, datetime.min.time()))]
    assert s.date_from == ""                                             # Einstellungen selbst bleiben unverändert


def test_collect_searches_from_stichtag(tmp_path):
    gesehen = []
    collect(_ctx(tmp_path, [], [], gesehen=gesehen))
    assert gesehen and gesehen[0].date_from == STICHTAG.strftime(st.FORMAT)


# ---------- 1 Assistent und „Weitere Firma“: Vorgabe „Ab heute“ ----------
def test_main_assistant_defaults_to_today_and_saves_it(qapp, tmp_path):
    from tests.test_assistent import _at_probelauf, _drain
    wiz = _at_probelauf(tmp_path, [], [])
    assert wiz.wahl_stichtag.option() == st.AB_HEUTE and wiz.wahl_stichtag.isEnabled()
    assert wiz.wahl_stichtag.title() == "Ab wann sollen Rechnungen gesendet werden?"
    assert wiz.wahl_stichtag.erklaerung.text() == st.ERKLAERUNG
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    assert load_config(tmp_path / "c.json").firmen[0].stichtag == HEUTE.strftime(st.FORMAT)
    wiz.close()


def test_main_assistant_saves_chosen_month_start(qapp, tmp_path):
    from tests.test_assistent import _at_probelauf, _drain
    wiz = _at_probelauf(tmp_path, [], [])
    wiz.wahl_stichtag.knoepfe[st.AB_VORMONAT].setChecked(True)
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    assert load_config(tmp_path / "c.json").firmen[0].stichtag == st.aus_option(st.AB_VORMONAT).strftime(st.FORMAT)
    wiz.close()


def test_weitere_firma_defaults_to_today(qapp, tmp_path, monkeypatch):
    from tests.test_assistent import _drain
    from tests.test_einstellungen_firma import _bis_probelauf, _config, _firma_wizard
    _config(tmp_path)
    wiz = _firma_wizard(tmp_path, monkeypatch, [], {})
    _bis_probelauf(wiz)
    assert wiz.wahl_stichtag.option() == st.AB_HEUTE
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    assert wiz.neue_firma.stichtag == HEUTE.strftime(st.FORMAT)
    wiz.close()


def test_date_picker_not_in_future_and_at_most_12_months_back(qapp):
    heute = date(2026, 12, 13)
    wahl = StichtagWahl(heute=lambda: heute)
    assert wahl.option() == st.AB_HEUTE and not wahl.datum.isEnabled()
    assert wahl.datum.maximumDate() == QDate(2026, 12, 13) and wahl.datum.minimumDate() == QDate(2025, 12, 13)
    wahl.knoepfe[st.AB_DATUM].setChecked(True)
    assert wahl.datum.isEnabled()
    wahl.datum.setDate(QDate(2027, 1, 5))
    assert wahl.stichtag() == date(2026, 12, 13)                          # nicht in der Zukunft
    wahl.datum.setDate(QDate(2024, 1, 1))
    assert wahl.stichtag() == date(2025, 12, 13)                          # höchstens 12 Monate zurück
    assert st.aus_option(st.AB_MONAT, heute) == date(2026, 12, 1)
    assert st.aus_option(st.AB_VORMONAT, heute) == date(2026, 11, 1)
    assert st.aus_option(st.AB_VORMONAT, date(2027, 1, 5)) == date(2026, 12, 1)
    assert st.frueheste(date(2028, 2, 29)) == date(2027, 2, 28)


# ---------- 1 Einrichtungsbereich: verlegen nach vorn mit Rückfrage, nach hinten ohne ----------
def _setup_mit_firma(tmp_path, stichtag: date):
    conf = m.Config(accounts=[make_account()])
    conf.settings.first_run_done = True
    conf.firmen[0].stichtag = stichtag.strftime(st.FORMAT)
    save_config(conf, tmp_path / "c.json")
    return SetupWindow(tmp_path / "c.json", task_runner=lambda a: (1, ""))


def _qdate(tag: date) -> QDate:
    return QDate(tag.year, tag.month, tag.day)


@pytest.mark.parametrize("bestaetigt", [True, False])
def test_moving_stichtag_earlier_asks_and_reopens_probelauf(qapp, tmp_path, bestaetigt):
    alt, neu = HEUTE - timedelta(days=3), HEUTE - timedelta(days=20)
    setup = _setup_mit_firma(tmp_path, alt)
    dialog = setup.make_firma_dialog(setup.conf.firmen[0])
    assert dialog.wahl_stichtag.option() in (st.AB_DATUM, st.AB_MONAT, st.AB_VORMONAT)
    assert dialog.wahl_stichtag.stichtag() == alt
    gefragt = []
    dialog.bestaetigen = lambda text: gefragt.append(text) or bestaetigt
    dialog.wahl_stichtag.knoepfe[st.AB_DATUM].setChecked(True)
    dialog.wahl_stichtag.datum.setDate(_qdate(neu))
    dialog.accept()
    assert gefragt == [f"Rechnungen ab dem {neu:%d.%m.%Y} können dann gesendet werden, auch wenn sie schon in "
                       "DATEV sind. Fortfahren?"]
    assert (dialog.result() == QDialog.DialogCode.Accepted) is bestaetigt
    if bestaetigt:
        setup.apply_firma_dialog(dialog)
        gespeichert = load_config(tmp_path / "c.json").firmen[0]
        assert gespeichert.stichtag == neu.strftime(st.FORMAT) and gespeichert.probelauf_offen
    else:
        assert load_config(tmp_path / "c.json").firmen[0].stichtag == alt.strftime(st.FORMAT)
    setup.close()


def test_moving_stichtag_later_needs_no_question(qapp, tmp_path):
    setup = _setup_mit_firma(tmp_path, HEUTE - timedelta(days=20))
    dialog = setup.make_firma_dialog(setup.conf.firmen[0])
    dialog.bestaetigen = lambda text: pytest.fail("nach hinten keine Rückfrage")
    dialog.wahl_stichtag.knoepfe[st.AB_HEUTE].setChecked(True)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    setup.apply_firma_dialog(dialog)
    gespeichert = load_config(tmp_path / "c.json").firmen[0]
    assert gespeichert.stichtag == HEUTE.strftime(st.FORMAT) and not gespeichert.probelauf_offen
    assert "sendet ab " + HEUTE.strftime("%d.%m.%Y") in setup.list_firmen.item(0).text()
    setup.close()


# ---------- 1 Umstellung bestehender Installationen: nichts rückwirkend ----------
def _alte_installation(tmp_path):
    conf = m.Config(accounts=[make_account()], profiles=[make_profile()])
    conf.settings.first_run_done = True
    path = save_config(conf, tmp_path / "c.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    for firma in data["firmen"]:
        firma.pop("stichtag", None)                                      # wie von 0.6.0 geschrieben
    data["settings"].pop("autostart_frage", None)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_upgrade_with_ledger_uses_first_sent_date_and_sends_nothing_older(tmp_path):
    path = _alte_installation(tmp_path)
    ledger = Ledger(tmp_path / "versandprotokoll.json")
    for key, tag in (("k1", "2026-11-05T10:00:00"), ("k2", "2026-11-02T10:00:00")):
        entry = ledger.begin(key, firma_id=m.DEFAULT_FIRMA_ID)
        ledger.finish(entry, "gesendet")
        entry.finished = tag
    ledger._save()
    conf = load_config(path)
    assert conf.firmen[0].stichtag == "2026-11-02"
    assert json.loads(path.read_text(encoding="utf-8"))["firmen"][0]["stichtag"] == "2026-11-02"   # gespeichert
    calls = []
    ctx = _ctx(tmp_path, [_mail("vorher", datetime(2026, 11, 1, 23, 59))], calls)
    ctx.conf.firmen = conf.firmen
    run(ctx, dry_run=False)
    assert calls == []


def test_upgrade_without_ledger_starts_today_and_sends_nothing_older(tmp_path):
    path = _alte_installation(tmp_path)
    conf = load_config(path)
    assert conf.firmen[0].stichtag == HEUTE.strftime(st.FORMAT)
    calls = []
    gestern = datetime.combine(HEUTE, datetime.min.time()) - timedelta(minutes=1)
    ctx = _ctx(tmp_path, [_mail("gestern", gestern)], calls)
    ctx.conf.firmen = conf.firmen
    run(ctx, dry_run=False)
    assert calls == []
    assert load_config(path).firmen[0].stichtag == HEUTE.strftime(st.FORMAT)          # bleibt (kein Wandern)


def test_new_installation_gets_no_stichtag_before_the_assistant(tmp_path):
    path = save_config(m.Config(), tmp_path / "c.json")
    assert load_config(path).firmen[0].stichtag == ""                   # setzt der Assistent vor dem Probelauf


# ---------- 1 Texte: Kachel und Probelauf ----------
def _details(win):
    return [lbl.text() for lbl in win.centralWidget().findChildren(QLabel) if lbl.property("rolle") == "detail"]


def test_tile_names_stichtag_only_while_nothing_sent_this_month(qapp, tmp_path):
    paths = eingerichtet(tmp_path)
    conf = load_config(paths["config_path"])
    conf.firmen[0].stichtag = "2026-12-13"
    save_config(conf, paths["config_path"])
    assert st.kachel_text(conf.firmen[0]) == "sendet Rechnungen ab 13.12.2026"
    win = _window(paths)                                                 # Monat mit gesendeten Belegen
    leer = mandant.MandantWindow(secrets=win.secrets, today=date(2030, 1, 15), **paths)   # Monat ohne Versand
    for fenster in (win, leer):                         # seit 2j: Kurzzeile „Ab …“ immer, nicht mehr „sendet …“
        assert _details(fenster)[0].startswith("Ab 13.12.2026")
        assert not any("sendet Rechnungen ab" in t for t in _details(fenster))
    win.close()
    leer.close()


def test_probelauf_hint_line_names_stichtag(qapp):
    conf = m.Config(firmen=[m.Firma("fa", "Alpha GmbH", stichtag="2026-12-13")])
    dialog = DryRunDialog([_beleg(1, firma_id="fa")], conf)
    assert dialog.lbl_stichtag.text() == ("Gezeigt werden Rechnungen ab dem 13.12.2026. Rechnungen, die schon in "
                                          "DATEV sind, bitte abwählen.")
    conf.firmen.append(m.Firma("fb", "Beta GmbH", stichtag="2026-12-01"))
    assert st.hinweis_probelauf(conf, ["fa", "fb"]) == (
        "Gezeigt werden Rechnungen ab dem 01.12.2026 (Beta GmbH), 13.12.2026 (Alpha GmbH). Rechnungen, die schon "
        "in DATEV sind, bitte abwählen.")
    dialog.close()


# ---------- 2 „Nächster Abruf“ ----------
@pytest.fixture
def paths(tmp_path):
    return eingerichtet(tmp_path)


def test_next_fetch_from_tray_takt(qapp, paths):
    win = _window(paths)
    controller = tray.TrayController(win, verfuegbar=lambda: True)
    controller.aktualisieren()
    naechster, kein = win.naechster_abruf()
    erwartet = datetime.now() + timedelta(minutes=30)
    assert not kein and abs((naechster - erwartet).total_seconds()) < 60
    assert re.search(r"· nächster Abruf( am \d\d\.\d\d\.)? gegen \d\d:\d\d Uhr$", win.lbl_last.text()), win.lbl_last.text()
    assert re.search(r"· nächster Abruf( am \d\d\.\d\d\.)? gegen \d\d:\d\d Uhr$", controller.icon.toolTip())
    controller.timer.stop()
    controller.icon.hide()
    qapp.setQuitOnLastWindowClosed(True)
    win.close()


def test_next_fetch_from_task_scheduler_when_no_tray(qapp, paths):
    win = _window(paths, task_runner=lambda a: (0, ""))                  # Aufgabe vorhanden, kein Infobereich
    erwartet = mandant.naechster_aus_aufgabe("2026-12-11T14:05:00", win.conf.settings.hintergrund_stunden)
    naechster, kein = win.naechster_abruf()
    assert (naechster, kein) == (erwartet, False) and erwartet is not None
    assert win.lbl_last.text().endswith(mandant.naechster_text(erwartet, win.today))
    win.close()


def test_no_automatic_fetch_and_none_while_all_probelaeufe_open(qapp, paths):
    win = _window(paths)
    assert win.naechster_abruf() == (None, True)
    assert win.lbl_last.text().endswith("· Kein automatischer Abruf eingestellt")
    win.close()
    conf = load_config(paths["config_path"])
    for firma in conf.firmen:
        firma.probelauf_offen = True
    save_config(conf, paths["config_path"])
    win = _window(paths, task_runner=lambda a: (0, ""))
    assert win.naechster_abruf() == (None, False)
    assert "nächster" not in win.lbl_last.text() and "Kein automatischer" not in win.lbl_last.text()
    win.close()


def test_status_line_without_any_fetch_yet():
    heute = date(2026, 12, 13)
    assert mandant.status_zeile("", heute, datetime(2026, 12, 13, 22, 35)) == (
        "Es wurde noch nicht abgerufen. Nächster Abruf gegen 22:35 Uhr.")
    assert mandant.status_zeile("", heute, None, True) == (
        "Es wurde noch nicht abgerufen. Kein automatischer Abruf eingestellt.")


# ---------- 3 Autostart-Rückfrage nach einer Aktualisierung ----------
def test_flag_is_set_only_for_settings_without_autostart_field(tmp_path):
    path = _alte_installation(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["settings"].pop("autostart")
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_config(path).settings.autostart_frage
    assert not load_config(save_config(m.Config(), tmp_path / "neu.json")).settings.autostart_frage


def _einstellungen(frage=True):
    s = m.AppSettings()
    s.autostart_frage = frage
    return s


def test_question_exactly_once_and_answer_saved(tmp_path):
    ablage, gespeichert, gefragt = autostart.DateiAblage(tmp_path / "a.json"), [], []
    s = _einstellungen()
    assert autostart.beim_start(s, True, lambda: gefragt.append(1) or True, lambda: gespeichert.append(1),
                                ablage) is True
    assert gefragt == [1] and gespeichert == [1] and ablage.lesen() and s.autostart and not s.autostart_frage
    assert autostart.beim_start(s, True, lambda: pytest.fail("nur einmal fragen"), lambda: None, ablage) is None


def test_answer_no_writes_no_entry(tmp_path):
    ablage = autostart.DateiAblage(tmp_path / "a.json")
    s = _einstellungen()
    assert autostart.beim_start(s, True, lambda: False, lambda: None, ablage) is False
    assert ablage.lesen() is None and not s.autostart and not s.autostart_frage


def test_existing_entry_from_060_is_not_asked_again(tmp_path):
    ablage = autostart.DateiAblage(tmp_path / "a.json")
    ablage.schreiben('"C:\\Programme\\BelegBot\\BelegBot.exe" --tray')
    s = _einstellungen()
    assert autostart.beim_start(s, True, lambda: pytest.fail("Eintrag vorhanden"), lambda: None, ablage) is None
    assert s.autostart and not s.autostart_frage


@pytest.mark.parametrize("fertig, tray_an", [(False, True), (True, False)])
def test_never_silent_entry_before_setup_or_without_tray(tmp_path, fertig, tray_an):
    ablage = autostart.DateiAblage(tmp_path / "a.json")
    s = _einstellungen()
    s.tray = tray_an
    assert autostart.beim_start(s, fertig, lambda: pytest.fail("nicht fragen"), lambda: None, ablage,
                                abgleich=True) is None
    assert ablage.lesen() is None and s.autostart_frage                 # später fragen, nie still eintragen


def test_new_installation_is_not_asked_and_keeps_2g_behaviour(tmp_path):
    ablage = autostart.DateiAblage(tmp_path / "a.json")
    s = _einstellungen(frage=False)
    assert autostart.beim_start(s, True, lambda: pytest.fail("nicht fragen"), lambda: None, ablage) is None
    assert ablage.lesen() is None                                       # ohne Abgleich (Quelltext) nichts
    autostart.beim_start(s, True, lambda: pytest.fail("nicht fragen"), lambda: None, ablage, abgleich=True)
    assert ablage.lesen()                                               # EXE: Abgleich wie in 2g (Schritt 8: an)


def test_window_start_asks_once_and_persists_answer(qapp, paths, tmp_path):
    data = json.loads(paths["config_path"].read_text(encoding="utf-8"))
    data["settings"].pop("autostart")
    data["settings"].pop("autostart_frage", None)
    paths["config_path"].write_text(json.dumps(data), encoding="utf-8")
    ablage, gefragt = autostart.DateiAblage(tmp_path / "a.json"), []
    win = _window(paths)
    assert mandant.autostart_beim_start(win, fragen=lambda: gefragt.append(1) or False, ablage=ablage) is False
    assert gefragt == [1] and ablage.lesen() is None
    win.close()
    s = load_config(paths["config_path"]).settings
    assert not s.autostart_frage and not s.autostart
    win = _window(paths)
    assert mandant.autostart_beim_start(win, fragen=lambda: pytest.fail("nicht erneut"), ablage=ablage) is None
    win.close()


def test_autostart_question_texts():
    assert autostart.FRAGE == ("BelegBot kann mit Windows starten und unten rechts im Infobereich weiterlaufen. So "
                               "werden neue Rechnungen tagsüber zeitnah weitergeleitet.")
    assert (autostart.JA.replace("&", ""), autostart.NEIN.replace("&", "")) == ("Ja, mit Windows starten", "Nein")


def test_question_boxes_buttons_and_defaults(qapp):
    from belegbot.ui.dialogs import rueckfrage_vorverlegen_box
    box = rueckfrage_vorverlegen_box(st.rueckfrage_vorverlegen(date(2026, 11, 1)))
    assert [b.text() for b in box.buttons()] == ["&Fortfahren", "&Abbrechen"] or \
        sorted(b.text() for b in box.buttons()) == ["&Abbrechen", "&Fortfahren"]
    assert box.defaultButton().text() == "&Abbrechen" and box.text().startswith("Rechnungen ab dem 01.11.2026")
    frage = mandant.autostart_box()
    assert frage.defaultButton() is frage.btn_ja and frage.text() == autostart.FRAGE
    assert sorted(b.text() for b in frage.buttons()) == ["&Ja, mit Windows starten", "&Nein"]
    box.close()
    frage.close()
