"""Stufe 2u: Mail-Anbieter nur als Einzeladresse (Anlernen, Speichern, Senden, „Nie senden“), „Schon gesendet“ ohne
angelernten Absender, Platz für die Liste im Probelauf, passende Sätze, Markierung, Gründe an gesperrten Knöpfen,
Datenordner im Release-Skript.

Alle Namen, Adressen und Mails sind erfunden. Signiert wird mit Testschlüsseln, ohne Netz.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtWidgets import QLabel, QPushButton

from belegbot import config as cfg
from belegbot import erkennung as er
from belegbot import models as m
from belegbot.mail.filters import is_excluded
from belegbot.pipeline import collect, run, send_selected
from belegbot.store import load_config
from belegbot.ui import theme
from belegbot.ui.dialogs import ProfileDialog
from belegbot.ui.dry_run import DryRunDialog
from belegbot.ui.erkennung_dialogs import SenderOverviewDialog
from belegbot.ui.widgets import apply_style, kontrast
from belegbot.util import message_id_hash
from tests.conftest import fetch_from, make_account, make_context, make_profile
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung_pdf
from tests.test_stufe2t import _eingeben, _einstellungen, _knopf, _vorschlag
from tests.test_ui_accessibility import _beleg, _unnamed

ROOT = Path(__file__).resolve().parents[1]
HANDWERKER = "handwerker@gmx.de"  # erfunden. leak-gate: ok
FREMD = "fremd@gmx.de"  # erfunden. leak-gate: ok
FIRMA = "rechnung@lieferant.example"
MID = "<beleg-1@lieferant.example>"


def _mail(sender: str, mid: str = MID, auth: str | None = "pass") -> bytes:
    return build_mail(sender=f"Absender <{sender}>", attachments=[("r.pdf", rechnung_pdf(), "application/pdf")],
                      message_id=mid, auth=auth)


def _status(tmp_path, sender: str, profile: m.InvoiceProfile) -> m.Beleg:
    (beleg,) = collect(make_context(tmp_path, profiles=[profile], fetch=fetch_from({"acc-1": [_mail(sender)]})))
    return beleg


# ---------- 1 Liste der Mail-Anbieter ----------
@pytest.mark.parametrize("domain", [
    "gmx.de", "gmx.net", "gmx.at", "gmx.ch", "web.de", "gmail.com", "googlemail.com", "t-online.de", "magenta.de",
    "outlook.com", "outlook.de", "outlook.co.id", "hotmail.com", "hotmail.co.uk", "live.de", "live.com.au", "msn.com",
    "icloud.com", "me.com", "mac.com", "yahoo.de", "yahoo.com", "yahoo.co.uk", "ymail.com", "freenet.de", "online.de",
    "posteo.de", "posteo.net", "mailbox.org", "mail.de", "aol.com", "aol.de", "proton.me", "protonmail.com", "pm.me",
    "arcor.de", "vodafone.de", "vodafonemail.de", "kabelmail.de", "unitybox.de", "o2online.de", "o2mail.de", "aon.at",
    "chello.at", "bluewin.ch", "hispeed.ch", "sunrise.ch", "GMX.DE", "gmx.de.", "mail.gmx.de"])
def test_mail_providers_are_known(domain):
    from belegbot import mailanbieter
    assert mailanbieter.ist_anbieter(domain)


@pytest.mark.parametrize("domain", ["", "de", "lieferant.example", "gmx.example", "web.de.example", "telekom.de",
                                    "amazon.de", "meingmx.de", "live.example.com", "google.com"])
def test_other_domains_are_not_mail_providers(domain):
    from belegbot import mailanbieter
    assert not mailanbieter.ist_anbieter(domain)


def test_every_mailbox_domain_of_the_autodetection_is_on_the_list():
    from belegbot import mailanbieter
    from belegbot.mail.autodetect import DOMAINS
    assert [d for d in DOMAINS if not mailanbieter.ist_anbieter(d)] == []


# ---------- 1 Anlernen: über keinen Weg die ganze Domain ----------
GANZ = ["gmx.de", "@gmx.de", "GMX.de", "mail.gmx.de", "web.de"]


@pytest.mark.parametrize("eingabe", GANZ)
def test_adding_in_settings_refuses_provider_domains(qapp, tmp_path, monkeypatch, eingabe):
    win = _einstellungen(tmp_path)
    monkeypatch.setattr(win, "_profile_editor", lambda p: pytest.fail("Anbieter-Domain vorgeschlagen"))
    meldungen = _eingeben(monkeypatch, eingabe)
    win.add_profile()
    assert "Mail-Anbieter" in meldungen[0] and "volle Mailadresse" in meldungen[0] and win.conf.profiles == []
    win.close()


@pytest.mark.parametrize("filter_text", GANZ + ["gmx", "GMX", "gmx.", "lieferant.example, gmx.de", "gmx.de,web.de",
                                                f"{HANDWERKER}, @gmx.de", "*@gmx.de", "co.uk"])
def test_shared_editor_refuses_provider_domains_on_every_way(qapp, tmp_path, monkeypatch, filter_text):
    """Anlernen (Probelauf, Übersicht, Hinzufügen) und Bearbeiten nutzen denselben Dialog."""
    win = _einstellungen(tmp_path, [er.suggest_profile("shop.example", "acc-1")])
    gesehen = []

    def ausfuehren(self):
        self.inp_sender.setText(filter_text)
        self.accept()
        gesehen.append(self.lbl_error.text())
        return self.result()
    monkeypatch.setattr(ProfileDialog, "exec", ausfuehren)
    assert win._profile_editor(er.suggest_profile("neu.example", "acc-1")) is None
    win.list_profiles.setCurrentRow(0)
    win.edit_profile()
    assert len(gesehen) == 2 and all("Mail-Anbieter" in t for t in gesehen)
    assert win.conf.profiles[0].sender_filter == "shop.example"
    win.close()


@pytest.mark.parametrize("filter_text", [HANDWERKER, f"lieferant.example, {HANDWERKER}", "Shop, Müller GmbH", ""])
def test_editor_accepts_full_addresses_and_free_text(qapp, filter_text):
    dialog = ProfileDialog([make_account()], m.Config().belegtypen, er.suggest_profile("neu.example", "acc-1"))
    dialog.inp_sender.setText(filter_text)
    dialog.accept()
    assert dialog.result() == dialog.DialogCode.Accepted and dialog.get_profile().sender_filter == filter_text


def test_learning_in_the_dry_run_suggests_the_full_address(qapp):
    beleg = _vorschlag()
    beleg.sender = f"Handwerker <{HANDWERKER}>"
    dialog = DryRunDialog([beleg], m.Config(), profile_editor=lambda p: p)
    dialog.table.setCurrentCell(0, 1)
    dialog.btn_learn.click()
    assert [p.sender_filter for p in dialog.new_profiles] == [HANDWERKER]


def test_sender_overview_lists_provider_senders_one_by_one(qapp):
    koepfe = [er.HeaderInfo(f"A <{adresse}>", "Ihre Rechnung", "2026-12-01", str(i))
              for i, adresse in enumerate((HANDWERKER, FREMD, HANDWERKER, FIRMA, "info@lieferant.example"))]
    dialog = SenderOverviewDialog(make_account(), ["Rechnung"], lambda _d: koepfe, lambda p: p, run_async=False)
    dialog.load()
    zeilen = {dialog.table.item(r, 0).text(): dialog.table.item(r, 1).text() for r in range(dialog.table.rowCount())}
    assert zeilen == {HANDWERKER: "2", FREMD: "1", "lieferant.example": "2"}
    zeile = [g.domain for g in dialog.groups].index(HANDWERKER)
    dialog.learn_row(zeile)
    dialog.never_row(zeile)
    assert dialog.new_profiles[0].sender_filter == HANDWERKER
    assert [e.key for e in dialog.new_exclusions] == [f"absender:{HANDWERKER}"]
    dialog.close()


# ---------- 1 Reichweite sichtbar, mit Wahl ----------
def _lerndialog(sender: str) -> ProfileDialog:
    beleg, gesehen = _vorschlag(), []
    beleg.sender = f"Absender <{sender}>"
    DryRunDialog([beleg], m.Config(), profile_editor=lambda p: gesehen.append(p)).learn_row(0)
    return ProfileDialog([make_account()], m.Config().belegtypen, gesehen[0])


def test_learning_a_company_domain_shows_its_reach_and_offers_the_address(qapp):
    dialog = _lerndialog(FIRMA)
    assert "alle Adressen von lieferant.example" in dialog.rb_domain.text() and dialog.rb_domain.isChecked()
    assert "Nur diese Adresse" in dialog.rb_adresse.text() and FIRMA in dialog.rb_adresse.text()
    assert dialog.get_profile().sender_filter == "lieferant.example"
    dialog.rb_adresse.setChecked(True)
    assert (dialog.get_profile().sender_filter, dialog.get_profile().name) == (FIRMA, FIRMA)
    dialog.rb_domain.setChecked(True)
    assert (dialog.get_profile().sender_filter, dialog.get_profile().name) == ("lieferant.example",) * 2
    assert _unnamed(dialog) == []


def test_learning_a_provider_address_says_it_is_only_this_address(qapp):
    dialog = _lerndialog(HANDWERKER)
    assert dialog.rb_domain.isHidden() and dialog.rb_adresse.isHidden() and not dialog.lbl_reichweite.isHidden()
    assert f"nur für {HANDWERKER}" in dialog.lbl_reichweite.text() and "Mail-Anbieter" in dialog.lbl_reichweite.text()
    dialog.inp_sender.setText("lieferant.example")
    assert "alle Adressen von lieferant.example" in dialog.lbl_reichweite.text()


def test_reach_choice_is_not_saved():
    profil = er.suggest_profile("lieferant.example", "acc-1", adresse=FIRMA)
    assert "lern_adresse" not in profil.to_dict()


# ---------- 1 Prüfung beim Senden ----------
def test_other_addresses_of_the_provider_are_never_new(tmp_path):
    """Der Fund: gültige Signatur von gmx.de, aber ein anderer Nutzer desselben Anbieters."""
    beleg = _vorschlag()
    beleg.sender = f"Handwerker <{HANDWERKER}>"
    dialog = DryRunDialog([beleg], m.Config(), profile_editor=lambda p: p, words=["Rechnung"])
    dialog.learn_row(0)
    (profil,) = dialog.new_profiles
    profil.account_id = "acc-1"
    assert _status(tmp_path, HANDWERKER, profil).status == m.NEU
    beleg = _status(tmp_path, FREMD, profil)
    assert beleg.status == m.VORSCHLAG and beleg.unbestaetigt and not beleg.selected


@pytest.mark.parametrize("sender_filter", ["gmx.de", "@gmx.de", "lieferant.example,gmx.de", "gmx", "mail.gmx.de,gmx.de"])
@pytest.mark.parametrize("sender", [HANDWERKER, FREMD])
def test_old_entry_with_provider_domain_only_suggests(tmp_path, sender_filter, sender):
    gesendet = []
    ctx = make_context(tmp_path, profiles=[make_profile(sender_filter=sender_filter)],
                       fetch=fetch_from({"acc-1": [_mail(sender)]}), send=lambda *a: gesendet.append(a))
    (beleg,) = run(ctx).belege
    assert beleg.status == m.VORSCHLAG and beleg.unbestaetigt and gesendet == []


def test_old_entry_names_the_reason_and_keeps_other_parts(tmp_path):
    profil = make_profile(sender_filter="lieferant.example,gmx.de")
    assert "Mail-Anbieter" in _status(tmp_path, FREMD, profil).detail
    assert _status(tmp_path, FIRMA, profil).status == m.NEU
    assert _status(tmp_path, HANDWERKER, make_profile(sender_filter=f"gmx.de,{HANDWERKER}")).status == m.NEU


def test_broad_domain_does_not_cover_a_provider(tmp_path):
    beleg = _status(tmp_path, "a@yahoo.co.uk", make_profile(sender_filter="co.uk"))  # erfunden. leak-gate: ok
    assert beleg.status == m.VORSCHLAG


def test_mail_of_the_learned_address_still_needs_its_signature(tmp_path):
    profil = er.suggest_profile(HANDWERKER, "acc-1", ["Rechnung"])
    ctx = make_context(tmp_path, profiles=[profil], fetch=fetch_from({"acc-1": [_mail(HANDWERKER, auth=None)]}))
    assert [b.status for b in collect(ctx)] == [m.VORSCHLAG]


@pytest.mark.parametrize("sender", [FIRMA, "buchhaltung@lieferant.example"])
def test_company_domain_still_covers_all_addresses(tmp_path, sender):
    assert _status(tmp_path, sender, er.suggest_profile("lieferant.example", "acc-1", ["Rechnung"])).status == m.NEU


def test_built_in_template_with_provider_domain_only_suggests(tmp_path):
    """„Vodafone“ und „O2“: unter diesen Domains haben auch Kunden Postfächer."""
    vorlage = next(p for p in er.template_profiles(make_account(), er.load_library()) if "vodafone" in p.id)
    beleg = _status(tmp_path, "kunde@vodafone.de", vorlage)  # erfunden. leak-gate: ok
    assert beleg.status == m.VORSCHLAG


# ---------- 1 Altbestand im Reiter „Absender“ ----------
def test_settings_mark_old_entries_and_lead_to_the_address(qapp, tmp_path, monkeypatch):
    win = _einstellungen(tmp_path, [er.suggest_profile("gmx.de", "acc-1"), er.suggest_profile("shop.example", "acc-1")])
    vorher = (tmp_path / "config.json").read_text(encoding="utf-8")
    hinweis = win.findChild(QLabel, "profile_anbieter_hinweis_label")
    knopf = _knopf(win, "profile_adresse_button")
    assert not hinweis.isHidden() and "gmx.de" in hinweis.text() and "Auf Adresse ändern" in hinweis.text()
    assert not knopf.isHidden() and knopf.text().replace("&", "") == "Auf Adresse ändern …"
    texte = [win.list_profiles.item(i).text() for i in range(2)]
    assert "nur Vorschläge" in texte[0] and "nur Vorschläge" not in texte[1]
    assert (tmp_path / "config.json").read_text(encoding="utf-8") == vorher          # nichts still umgeschrieben
    gesehen = []

    def ausfuehren(self):
        gesehen.append(self.lbl_error.text())
        self.inp_sender.setText(HANDWERKER)
        self.accept()
        return self.result()
    monkeypatch.setattr(ProfileDialog, "exec", ausfuehren)
    win.list_profiles.setCurrentRow(1)                                       # auch ohne passende Markierung
    knopf.click()
    assert "Mail-Anbieter" in gesehen[0]                                    # der Dialog nennt den Grund sofort
    assert {p.sender_filter for p in load_config(tmp_path / "config.json").profiles} == {HANDWERKER, "shop.example"}
    assert hinweis.isHidden() and knopf.isHidden()
    win.close()


# ---------- 1 Gegenrichtung: „Nie senden“ ----------
def test_never_send_blocks_only_the_address_at_a_provider():
    assert er.sender_exclusion_keys(f"A <{HANDWERKER}>") == [f"absender:{HANDWERKER}"]
    assert is_excluded("", "", {f"absender:{HANDWERKER}"}, sender=HANDWERKER)
    assert not is_excluded("", "", {f"absender:{HANDWERKER}"}, sender=FREMD)
    assert not is_excluded("", "", {"absender:gmx.de"}, sender=FREMD)
    assert is_excluded("", "", {"absender:lieferant.example"}, sender=FIRMA)


def test_old_domain_exclusion_never_turns_into_automatic_sending(tmp_path):
    """Altbestand „Nie senden“ für gmx.de: sperrt die Domain nicht mehr, der angelernte Absender geht aber nicht
    plötzlich von selbst hinaus."""
    ctx = make_context(tmp_path, profiles=[er.suggest_profile(HANDWERKER, "acc-1", ["Rechnung"])],
                       fetch=fetch_from({"acc-1": [_mail(HANDWERKER)]}))
    ctx.conf.exclusions = [m.ExclusionEntry(key="absender:gmx.de", label="Absender gmx.de")]
    (beleg,) = collect(ctx)
    assert beleg.status == m.VORSCHLAG and "gmx.de" in beleg.detail and "Ausnahmeliste" in beleg.detail
    assert [e.key for e in ctx.conf.exclusions] == ["absender:gmx.de"]


def test_settings_mark_old_domain_exclusion(qapp, tmp_path):
    win = _einstellungen(tmp_path)
    win.conf.exclusions = [m.ExclusionEntry(key="absender:gmx.de", label="Absender gmx.de", added="2026-12-01"),
                           m.ExclusionEntry(key="absender:shop.example", label="Absender shop.example")]
    win.refresh_all()
    texte = [win.list_exclusions.item(i).text() for i in range(2)]
    assert "Mail-Anbieter" in texte[0] and "Mail-Anbieter" not in texte[1]
    win.close()


# ---------- 2 „Schon gesendet“ ----------
def _kopfzeilen(sender: str):
    kopf = er.HeaderInfo(f"Absender <{sender}>", "Ihre Rechnung", "2026-12-20", message_id_hash(MID))
    return lambda *a, **k: [kopf]


def test_sent_mail_stays_sent_after_removing_the_sender(tmp_path):
    from belegbot.mail.smtp_send import SendResult
    gesendet = []

    def senden(*a):
        gesendet.append(a)
        return SendResult(m.GESENDET, 250, "")

    def lauf(profile, mails):
        ctx = make_context(tmp_path, profiles=profile, fetch=fetch_from({"acc-1": mails}), send=senden,
                           suggestions=_kopfzeilen(FIRMA))
        return run(ctx).belege
    profil, raw = er.suggest_profile("lieferant.example", "acc-1", ["Rechnung"]), _mail(FIRMA)
    assert [b.status for b in lauf([profil], [raw])] == [m.GESENDET]
    (ohne,) = lauf([], [])                                                   # Absender entfernt
    assert ohne.status == m.DUBLETTE and m.STATUS_KURZ[ohne.status] == "Schon gesendet"
    assert "gesendet am 20" in ohne.detail and not ohne.sendable
    assert [b.status for b in lauf([profil], [raw])] == [m.DUBLETTE]           # wieder angelernt
    assert len(gesendet) == 1


def test_unsent_mail_without_sender_stays_a_suggestion(tmp_path):
    (beleg,) = collect(make_context(tmp_path, profiles=[], fetch=fetch_from({}), suggestions=_kopfzeilen(FIRMA)))
    assert beleg.status == m.VORSCHLAG


def test_unclear_earlier_attempt_is_shown_without_sender(tmp_path):
    ctx = make_context(tmp_path, profiles=[], fetch=fetch_from({}), suggestions=_kopfzeilen(FIRMA))
    ctx.ledger.begin("pdf:x", message_id_hash=message_id_hash(MID))
    (beleg,) = collect(ctx)
    assert beleg.status == m.UNKLAR and send_selected(ctx, [beleg]) == [beleg] and not beleg.sendable


# ---------- 3 Platz für die Liste ----------
GROESSE = """
import sys
from PySide6.QtWidgets import QApplication, QGroupBox, QPushButton
from belegbot import models as m
from belegbot.ui.dry_run import STANDARD, DryRunDialog
from belegbot.ui.widgets import apply_style
from tests.test_ui_accessibility import _beleg
breite, hoehe = int(sys.argv[1]), int(sys.argv[2])
app = QApplication([])
apply_style(app, "hell")
belege = [_beleg(i) for i in range(14)]
belege[3].status, belege[4].kind = m.AUSGESCHLOSSEN, "mailtext"
dialog = DryRunDialog(belege, m.Config(firmen=[m.Firma("firma-1", "Alpha GmbH"), m.Firma("fb", "Beta GmbH")]))
dialog.resize(min(STANDARD[0], breite - 40), min(STANDARD[1], hoehe - 60))       # wie fenstergroesse()
dialog.show()
for _ in range(5):
    app.processEvents()
t = dialog.table
ganz = sum(1 for r in range(t.rowCount()) if t.rowViewportPosition(r) + t.rowHeight(r) <= t.viewport().height())
knoepfe = [k for g in dialog.findChildren(QGroupBox) for k in g.findChildren(QPushButton) if k.isVisible()]
oben = {k.mapTo(dialog, k.rect().topLeft()).y() for k in knoepfe}
drin = all(dialog.rect().contains(k.mapTo(dialog, k.rect().bottomRight())) and k.width() >= k.sizeHint().width()
           and k.parentWidget().contentsRect().contains(k.geometry()) for k in knoepfe) and not any(
    a is not b and a.parent() is b.parent() and a.geometry().intersects(b.geometry()) for a in knoepfe for b in knoepfe)
drin = drin and all(k.height() >= k.sizeHint().height() for k in knoepfe)            # nichts gestaucht oder überlagert
drin = drin and t.geometry().bottom() < dialog.lbl_erklaerung.mapTo(dialog, dialog.lbl_erklaerung.rect().topLeft()).y()
print(ganz, len(oben), int(drin), dialog.width(), dialog.height())
dialog.btn_hinweise.click()                                    # aufgeklappt bleibt das Fenster auf dem Bildschirm
for _ in range(5):
    app.processEvents()
assert dialog.hinweise.isVisible() and dialog.height() <= hoehe, dialog.height()
"""


def _messen(breite: int, hoehe: int, faktor: str) -> list:
    schriften = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR=faktor, PYTHONPATH=str(ROOT),
               QT_SCALE_FACTOR_ROUNDING_POLICY="PassThrough", QT_QPA_FONTDIR=str(schriften))
    lauf = subprocess.run([sys.executable, "-c", GROESSE, str(breite), str(hoehe)], env=env, cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    return list(map(int, lauf.stdout.split()[-5:]))


@pytest.mark.parametrize("breite, hoehe, faktor, zeilen, reihen", [
    (1920, 1032, "1", 8, 1),           # Full HD (freie Fläche ohne Taskleiste, logische Pixel)
    (1536, 816, "1.25", 8, 1),         # Full HD bei 125 %
    (1280, 672, "1.5", 8, 1),          # Full HD bei 150 %
    (1366, 720, "1", 8, 1),            # 1366×768
    (1093, 566, "1.25", 4, 2),         # 1366×768 bei 125 %
    (910, 464, "1.5", 1, 2)])          # 1366×768 bei 150 %: alles noch auf dem Bildschirm
def test_list_gets_the_space(breite, hoehe, faktor, zeilen, reihen):
    ganz, knopfreihen, drin, b, h = _messen(breite, hoehe, faktor)
    assert ganz >= zeilen and knopfreihen <= reihen and drin, (ganz, knopfreihen, drin, b, h)
    assert b <= breite and h <= hoehe, (b, h)


def test_explanations_fold_away_and_stay_reachable(qapp):
    dialog = DryRunDialog([_beleg(1), _beleg(2, status=m.MANUELL, source_name="x.xml")], m.Config())
    dialog.show()
    hinweis = dialog.findChild(QLabel, "dry_run_absender_hinweis_label")
    assert not hinweis.isVisible() and not dialog.manual_list.isVisible()
    assert "1" in dialog.btn_hinweise.text() and "manuell" in dialog.btn_hinweise.text()  # nicht unbemerkt eingeklappt
    dialog.btn_hinweise.click()
    assert hinweis.isVisible() and dialog.manual_list.isVisible() and "ausblenden" in dialog.btn_hinweise.text()
    dialog.btn_hinweise.click()
    assert not hinweis.isVisible() and "Hinweise" in dialog.btn_hinweise.text()
    assert _unnamed(dialog) == []
    dialog.close()


@pytest.mark.parametrize("kind, da", [("mailtext", True), ("anhang", False)])
def test_mail_text_hint_only_with_converted_mail_texts(qapp, kind, da):
    beleg = _beleg(1)
    beleg.kind = kind
    dialog = DryRunDialog([beleg], m.Config())
    assert (dialog.findChild(QLabel, "dry_run_portal_hint_label") is not None) is da


# ---------- 4 Satz je Lage ----------
LEER = "Noch keine Rechnungen gefunden – das ist bei einer neuen Einrichtung normal."


def test_sentence_for_a_new_setup(qapp):
    dialog = DryRunDialog([_vorschlag()], m.Config())
    assert not dialog.lbl_leer.isHidden() and dialog.lbl_leer.text() == LEER


@pytest.mark.parametrize("stati, gesendet", [((m.DUBLETTE, m.VORSCHLAG), False), ((m.VORSCHLAG,), True),
                                             ((m.AUSGESCHLOSSEN,), True)])
def test_sentence_after_sending(qapp, stati, gesendet):
    belege = [_beleg(i, status=s, path="") for i, s in enumerate(stati)]
    dialog = DryRunDialog(belege, m.Config(), schon_gesendet=gesendet)
    assert not dialog.lbl_leer.isHidden() and dialog.lbl_leer.text() == (
        "Keine neuen Rechnungen. Alles Gefundene ist schon gesendet, ausgenommen oder nur ein Vorschlag.")


def test_sentence_does_not_hide_open_work(qapp):
    dialog = DryRunDialog([_beleg(1, status=m.DUBLETTE), _beleg(2, status=m.MANUELL)], m.Config())
    assert "Keine neuen Rechnungen" in dialog.lbl_leer.text() and "Alles Gefundene" not in dialog.lbl_leer.text()
    dialog = DryRunDialog([_beleg(1)], m.Config(), schon_gesendet=True)
    assert dialog.lbl_leer.isHidden()


def test_settings_pass_on_that_something_was_sent(qapp, tmp_path, monkeypatch):
    from belegbot.ledger import Ledger
    win = _einstellungen(tmp_path)
    ledger = Ledger(win.ledger_path)
    ledger.finish(ledger.begin("pdf:alt"), m.GESENDET)
    saetze = []
    monkeypatch.setattr(DryRunDialog, "exec", lambda self: saetze.append(self.lbl_leer.text()) or 0)
    win._pending_dry_run = True
    win.on_collected([_vorschlag()])
    assert len(saetze) == 1 and saetze[0].startswith("Keine neuen Rechnungen.")
    win.close()


# ---------- 5 Markierung beim Öffnen ----------
@pytest.mark.parametrize("schema", [theme.HELL, theme.DUNKEL])
def test_first_row_is_visibly_selected_on_opening(qapp, schema):
    apply_style(qapp, schema)
    try:
        dialog = DryRunDialog([_beleg(1, status=m.BEIGABE, detail="AGB"), _beleg(2)], m.Config())
        dialog.show()
        qapp.processEvents()
        assert [i.row() for i in dialog.table.selectionModel().selectedRows()] == [0] and dialog.table.currentRow() == 0
        assert "AGB" in dialog.lbl_erklaerung.text()
        dialog.btn_send.setFocus()                                           # deutlich auch ohne Fokus
        qapp.processEvents()
        bild = dialog.table.viewport().grab().toImage()
        skala = bild.devicePixelRatio()
        farben = [bild.pixelColor(int(120 * skala), int((dialog.table.rowViewportPosition(r) + 3) * skala)).name()
                  for r in (0, 1)]
        assert kontrast(*farben) >= 3, farben
        dialog.close()
    finally:
        apply_style(qapp, theme.HELL)


def test_empty_list_selects_nothing_and_gives_no_reason(qapp):
    dialog = DryRunDialog([], m.Config())
    dialog.show()
    assert dialog.table.currentRow() == -1 and "markieren" in dialog.lbl_erklaerung.text()
    dialog.close()


# ---------- 6 Gründe an gesperrten Knöpfen ----------
@pytest.mark.parametrize("status", [m.NEU, m.VORSCHLAG, m.DATEV, m.AUSGESCHLOSSEN, m.DUBLETTE])
def test_locked_buttons_say_why(qapp, status):
    firmen = [m.Firma("firma-1", "Alpha GmbH"), m.Firma("fb", "Beta GmbH")]
    dialog = DryRunDialog([_beleg(1, status=status), _beleg(2, status=m.AUSGESCHLOSSEN)], m.Config(firmen=firmen))
    dialog.table.selectRow(0)
    gesperrt = [k for k in dialog.findChildren(QPushButton) if not k.isEnabled() and not k.isHidden()]
    assert gesperrt
    for knopf in gesperrt:
        assert knopf.toolTip() and knopf.accessibleDescription() == knopf.toolTip(), knopf.objectName()


def test_nothing_selected_locks_every_row_button(qapp):
    dialog = DryRunDialog([], m.Config())
    for knopf in (dialog.btn_preview, dialog.btn_never, dialog.btn_art, dialog.btn_learn, dialog.btn_never_sender):
        assert not knopf.isEnabled() and knopf.toolTip() == knopf.accessibleDescription() == (
            "Bitte zuerst eine Zeile markieren."), knopf.objectName()


def test_unlocked_button_describes_its_action_again(qapp):
    dialog = DryRunDialog([_beleg(1), _vorschlag(2)], m.Config())
    dialog.table.selectRow(1)
    gesperrt = dialog.btn_never.accessibleDescription()
    assert "liegt kein Dokument vor" in gesperrt
    dialog.table.selectRow(0)
    assert dialog.btn_never.isEnabled() and dialog.btn_never.accessibleDescription() not in ("", gesperrt)


# ---------- 7 Release-Skript ----------
EXE_ATTRAPPE = """using System; using System.IO;
class P { static void Main() {
  File.WriteAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "gesehen.txt"),
                    Environment.GetEnvironmentVariable("BELEGBOT_HOME") ?? "");
  Console.WriteLine("BelegBot VERSION"); } }"""
ISCC_ATTRAPPE = """$o = ($args | Where-Object { $_ -like '/DAusgabe=*' }).Substring(10)
$v = ($args | Where-Object { $_ -like '/DVersion=*' }).Substring(10)
[IO.File]::WriteAllText((Join-Path $o "BelegBot-Setup-$v.exe"), 'Muster-Installer')
Write-Output "HOME=[$env:BELEGBOT_HOME]"
exit 0
"""


@pytest.mark.parametrize("vorher", ["", "C:\\Vorher Muster"])
def test_release_script_asks_the_exe_in_its_own_data_folder(tmp_path, vorher):
    build = tmp_path / "BelegBot"
    (build / "_internal" / "lizenzen").mkdir(parents=True)
    quelle, iscc = tmp_path / "p.cs", tmp_path / "ISCC.ps1"
    quelle.write_text(EXE_ATTRAPPE.replace("VERSION", cfg.VERSION), encoding="ascii")
    iscc.write_text(ISCC_ATTRAPPE, encoding="ascii")
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("PSMODULEPATH", "BELEGBOT_HOME")}
    subprocess.run(["powershell", "-NoProfile", "-Command", f"Add-Type -Path '{quelle}' -OutputType ConsoleApplication "
                    f"-OutputAssembly '{build / 'BelegBot.exe'}'"], env=env, check=True, timeout=120)
    if vorher:
        env["BELEGBOT_HOME"] = vorher
    lauf = subprocess.run([shutil.which("pwsh") or "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                           str(ROOT / "scripts" / "release-paket.ps1"), "-Python", sys.executable, "-Build", str(build),
                           "-Ausgabe", str(tmp_path / "aus"), "-Iscc", str(iscc), "-Testpaket"], cwd=tmp_path, env=env,
                          capture_output=True, text=True, errors="replace", timeout=120)
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr
    ordner = (build / "gesehen.txt").read_text(encoding="utf-8")
    assert "belegbot-release-" in ordner and ordner != vorher
    assert not Path(ordner).exists()                                         # danach gelöscht
    assert f"HOME=[{vorher}]" in lauf.stdout                                 # danach zurückgesetzt


# ---------- Version und Texte ----------
def test_version():
    assert cfg.VERSION == "0.20.0"
    assert 'version = "0.20.0"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "## 0.17.0" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


def test_readme_explains_address_or_domain():
    text = (ROOT / "docs" / "TECHNIK.md").read_text(encoding="utf-8")
    assert "Mail-Anbieter" in text and "volle Mailadresse" in text and "Stand 0.20.0" in text
