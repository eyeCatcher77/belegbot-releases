"""Stufe 2t: Absender in den Einstellungen, Knopfgruppen und Hinweis im Probelauf, Original-Dateiname, Mail-PDF ohne
leere erste Seite, Firmen-Seite ohne doppelte Knöpfe, Markenhinweis, Stichtag-Test über Mitternacht.

Alle Namen, Adressen und Mails sind erfunden. Edge druckt nur mit BelegBots Namenssperre.
"""

from __future__ import annotations

import email
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtWidgets import QGroupBox, QLabel, QPushButton

from belegbot import config as cfg
from belegbot import datev_sperre
from belegbot import erkennung as er
from belegbot import models as m
from belegbot.mail.parse import body_as_html
from belegbot.pipeline import collect
from belegbot.render.base import build_document, sanitize_mail_html
from belegbot.render.edge import EdgeRenderer
from belegbot.secret_store import MemorySecretStore
from belegbot.store import load_config, save_config
from belegbot.ui import dry_run
from belegbot.ui.dialogs import ProfileDialog
from belegbot.ui.dry_run import DryRunDialog
from belegbot.ui.setup_window import SetupWindow
from belegbot.ui.widgets import AboutDialog
from tests.conftest import TARGET, fetch_from, make_account, make_context
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung_pdf, text_pdf
from tests.test_ui_accessibility import _beleg, _unnamed

ROOT = Path(__file__).resolve().parents[1]
MARKE = "DATEV ist eine Marke der DATEV eG. BelegBot ist kein Produkt der DATEV eG."
HINWEIS = ("BelegBot prüft Mails von bekannten Anbietern und von Absendern, die Sie angelernt haben. Rechnungen von "
           "neuen Absendern erscheinen, sobald Sie den Absender anlernen (Einstellungen › Absender).")


# ---------- 1 Einstellungen › Absender ----------
def _einstellungen(tmp_path, profiles=(), firmen=None, accounts=None) -> SetupWindow:
    conf = m.Config(accounts=accounts if accounts is not None else [make_account()], profiles=list(profiles))
    if firmen:
        conf.firmen = firmen
    for account in conf.accounts:
        account.firma_id = account.firma_id or conf.firmen[0].id
    path = save_config(conf, tmp_path / "config.json")
    return SetupWindow(config_path=path, secrets=MemorySecretStore({}, {m.DEFAULT_BELEGTYP_ID: TARGET}),
                       ledger_path=tmp_path / "l.json", zustand_path=tmp_path / "z.json", task_runner=lambda *_a: (1, ""))


def _eingeben(monkeypatch, text: str) -> list:
    """„Absender hinzufügen …“ mit dieser Eingabe bestätigen; Rückgabe: Meldungen des Dialogs."""
    from belegbot.ui.dialogs import AbsenderDialog
    meldungen: list = []

    def ausfuehren(self):
        self.inp_absender.setText(text)
        self.accept()
        meldungen.append(self.lbl_error.text())
        return self.result()
    monkeypatch.setattr(AbsenderDialog, "exec", ausfuehren)
    return meldungen


def _knopf(fenster, name: str) -> QPushButton:
    return fenster.findChild(QPushButton, name)


def test_sender_tab_lists_learned_senders_per_firm(qapp, tmp_path):
    firmen = [m.Firma("fa", "Alpha GmbH"), m.Firma("fb", "Beta GmbH")]
    a, b = make_account(account_id="a"), make_account(account_id="b")
    a.firma_id, b.firma_id = "fa", "fb"
    win = _einstellungen(tmp_path, [er.suggest_profile("zeta.example", "b"), er.suggest_profile("shop.example", "a"),
                                    er.suggest_profile("abo.example", "b")], firmen, [a, b])
    titel = [win.tabs.tabText(i).replace("&", "") for i in range(win.tabs.count())]
    assert "Absender" in titel and "Profile" not in titel
    texte = [win.list_profiles.item(i).text() for i in range(win.list_profiles.count())]
    assert [next(n for n in ("shop", "abo", "zeta") if n in t) for t in texte] == ["shop", "abo", "zeta"]    # je Firma
    assert "Alpha GmbH" in texte[0] and all("Beta GmbH" in t for t in texte[1:])
    assert _knopf(win, "profile_add_button").text().replace("&", "") == "Absender hinzufügen …"
    assert _knopf(win, "profile_delete_button").text().replace("&", "") == "Entfernen"
    win.close()


@pytest.mark.parametrize("eingabe, wert", [
    ("shop.example.com", "shop.example.com"), ("  Rechnung@Shop.Example.com ", "rechnung@shop.example.com"),
    ("@shop.example.com", "shop.example.com"), ("Shop <rechnung@shop.example.com>", "rechnung@shop.example.com"),
    ("müller.example", "xn--mller-kva.example")])                          # so steht die Domain im Mail-Kopf
def test_sender_input_is_normalised(eingabe, wert):
    assert er.absender_eingabe(eingabe) == wert


@pytest.mark.parametrize("eingabe", ["", "   ", "shop", "shop.", "a@b", "a b.example", "https://shop.example/x",
                                     "x@@shop.example", "a.example, b.example", ".example", "shop..example",
                                     "-a.example", "1.2.3.4", "@"])
def test_implausible_sender_input_is_refused(eingabe):
    assert er.absender_eingabe(eingabe) == ""


def test_adding_in_settings_equals_learning_in_the_dry_run(qapp, tmp_path, monkeypatch):
    """Derselbe Dialog mit demselben Vorschlag; das gespeicherte Profil unterscheidet sich nur in der ID."""
    win = _einstellungen(tmp_path)
    monkeypatch.setattr(ProfileDialog, "exec", lambda self: self.accept() or self.result())
    beleg = _beleg(1)
    beleg.sender, beleg.subject, beleg.account_id = "Neu <rechnung@neu.example>", "Unterlagen", "acc-1"
    dialog = DryRunDialog([beleg], win.conf, profile_editor=win._profile_editor, words=win.library.rechnungswoerter)
    dialog.learn_row(0)
    _eingeben(monkeypatch, "neu.example")
    _knopf(win, "profile_add_button").click()
    gespeichert = load_config(tmp_path / "config.json").profiles
    assert len(gespeichert) == len(dialog.new_profiles) == 1
    assert {**gespeichert[0].to_dict(), "id": ""} == {**dialog.new_profiles[0].to_dict(), "id": ""}
    assert gespeichert[0].dkim_pflicht and win.list_profiles.count() == 1
    win.close()


def test_added_sender_is_found_by_the_next_run(qapp, tmp_path, monkeypatch):
    win = _einstellungen(tmp_path, accounts=[make_account(email="postfach@firma.example")])   # Shop ist fremd (2z)
    monkeypatch.setattr(ProfileDialog, "exec", lambda self: self.accept() or self.result())
    _eingeben(monkeypatch, "shop.example.com")
    win.add_profile()
    raw = build_mail(subject="Ihre Rechnung", attachments=[("r.pdf", rechnung_pdf(), "application/pdf")])
    ctx = make_context(tmp_path, profiles=win.conf.profiles, fetch=fetch_from({"acc-1": [raw]}))
    assert [b.source_name for b in collect(ctx)] == ["r.pdf"]
    win.close()


DATEV_MAIL = "noreply@datev.de"                                              # leak-gate: ok


@pytest.mark.parametrize("eingabe", ["datev.de", "service.datev.de", DATEV_MAIL, TARGET, TARGET.upper()])
def test_locked_senders_cannot_be_added(qapp, tmp_path, monkeypatch, eingabe):
    win = _einstellungen(tmp_path)
    monkeypatch.setattr(win, "_profile_editor", lambda p: pytest.fail("Profil trotz Sperre vorgeschlagen"))
    meldungen = _eingeben(monkeypatch, eingabe)
    win.add_profile()
    assert datev_sperre.MELDUNG in meldungen[0] and win.conf.profiles == []
    win.close()


@pytest.mark.parametrize("filter_text", ["datev.de", TARGET, f"shop.example, {TARGET}"])
def test_shared_editor_refuses_locked_senders_on_every_way(qapp, tmp_path, monkeypatch, filter_text):
    """Auch wer den Absender erst im zweiten Dialog einträgt (Anlernen, Bearbeiten), kommt nicht an der Sperre vorbei."""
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
    assert len(gesehen) == 2 and all(datev_sperre.MELDUNG in t for t in gesehen)
    assert win.conf.profiles[0].sender_filter == "shop.example"
    win.close()


def test_implausible_input_shows_a_message_and_adds_nothing(qapp, tmp_path, monkeypatch):
    win = _einstellungen(tmp_path)
    monkeypatch.setattr(win, "_profile_editor", lambda p: pytest.fail("kein Vorschlag"))
    meldungen = _eingeben(monkeypatch, "keine adresse")
    win.add_profile()
    assert "Mailadresse oder Domain" in meldungen[0] and win.conf.profiles == []
    win.close()


@pytest.mark.parametrize("ja", [True, False])
def test_removing_a_sender_asks_first(qapp, tmp_path, monkeypatch, ja):
    win = _einstellungen(tmp_path, [er.suggest_profile("shop.example", "acc-1"), er.suggest_profile("abo.example", "acc-1")])
    fragen = []
    monkeypatch.setattr(win, "_confirm", lambda text: fragen.append(text) or ja)
    win.list_profiles.setCurrentRow(1)                                       # nach Name sortiert: shop.example
    _knopf(win, "profile_delete_button").click()
    assert len(fragen) == 1 and "shop.example" in fragen[0] and "entfernen" in fragen[0]
    rest = [p.name for p in load_config(tmp_path / "config.json").profiles]
    assert rest == (["abo.example"] if ja else ["shop.example", "abo.example"])
    win.close()


def test_sender_dialog_is_accessible(qapp):
    from belegbot.ui.dialogs import AbsenderDialog
    dialog = AbsenderDialog([make_account(), make_account(account_id="b")])
    assert _unnamed(dialog) == [] and dialog.windowTitle() == "Absender hinzufügen"
    dialog.close()


# ---------- 2 Probelauf: Knöpfe nach Dokument und Absender ----------
def _vorschlag(i: int = 1) -> m.Beleg:
    beleg = _beleg(i, status=m.VORSCHLAG, path="")
    beleg.kind, beleg.filename, beleg.sender = "vorschlag", "", "Abo <r@abo.example>"
    return beleg


def _gruppen(dialog) -> dict:
    return {g.title(): [k.text().replace("&", "") for k in g.findChildren(QPushButton)]
            for g in dialog.findChildren(QGroupBox)}


def test_dry_run_buttons_are_grouped(qapp):
    dialog = DryRunDialog([_beleg(1)], m.Config())
    assert _gruppen(dialog) == {
        "Dieses Dokument": ["Vorschau", "Nicht senden", "Dokumentart", "Von der Ausnahmeliste nehmen"],
        "Dieser Absender": ["Als Rechnungsabsender anlernen", "Nie senden"]}
    assert _unnamed(dialog) == []
    kuerzel = [re.search("&(.)", k.text()).group(1).lower() for g in dialog.findChildren(QGroupBox)
               for k in g.findChildren(QPushButton)]
    assert len(set(kuerzel)) == len(kuerzel)
    dialog.close()


def test_document_button_blocks_the_document_only(qapp):
    dialog = DryRunDialog([_beleg(1), _beleg(2)], m.Config())
    dialog.table.setCurrentCell(0, 1)
    assert dialog.btn_never.isEnabled() and not dialog.btn_never_sender.isEnabled()
    assert dialog.btn_never_sender.toolTip()                                  # Grund steht am Knopf
    dialog.btn_never.click()
    assert [e.key for e in dialog.new_exclusions] == ["pdf:c1"]
    dialog.close()


def test_sender_button_blocks_the_sender_of_a_suggestion(qapp):
    dialog = DryRunDialog([_vorschlag()], m.Config())
    dialog.table.setCurrentCell(0, 1)
    assert dialog.btn_never_sender.isEnabled() and not dialog.btn_never.isEnabled() and dialog.btn_never.toolTip()
    dialog.btn_never_sender.click()
    assert [e.key for e in dialog.new_exclusions] == ["absender:r@abo.example"]
    dialog.close()


def test_context_menu_says_what_is_blocked(qapp):
    dialog = DryRunDialog([_beleg(1), _vorschlag(2)], m.Config())
    texte = [next(a.text().replace("&", "") for a in dialog.build_menu(row).actions() if a.data() == "nie")
             for row in (0, 1)]
    assert texte == ["Dieses Dokument nicht senden", "Diesen Absender nie senden"]
    dialog.close()


BREITE = """
from PySide6.QtWidgets import QApplication
from belegbot import models as m
from belegbot.ui.dry_run import DryRunDialog
from belegbot.ui.widgets import apply_style
from tests.test_ui_accessibility import _beleg
app = QApplication([])
apply_style(app, "hell")
firmen = [m.Firma("fa", "Alpha GmbH"), m.Firma("fb", "Beta GmbH")]
dialog = DryRunDialog([_beleg(1, status=m.AUSGESCHLOSSEN), _beleg(2)], m.Config(firmen=firmen))
dialog.show()
app.processEvents()
assert not dialog.btn_unexclude.isHidden()
print(dialog.minimumSizeHint().width(), dialog.minimumSizeHint().height())
"""


@pytest.mark.parametrize("faktor", ["1.25", "1.5"])
def test_button_groups_fit_into_the_window(faktor):
    """Alle Knöpfe sichtbar, echte Windows-Schrift: passt auf 1366×768 bei 125 % (1093×614 logische Pixel)."""
    schriften = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR=faktor, PYTHONPATH=str(ROOT),
               QT_SCALE_FACTOR_ROUNDING_POLICY="PassThrough", QT_QPA_FONTDIR=str(schriften))
    lauf = subprocess.run([sys.executable, "-c", BREITE], env=env, cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", timeout=120)
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    breite, hoehe = map(int, lauf.stdout.split()[-2:])
    assert breite <= 1093 and hoehe <= 570


# ---------- 3 Hinweis zu unbekannten Absendern ----------
@pytest.mark.parametrize("belege", [[], [1]])
def test_hint_about_unknown_senders_is_always_visible(qapp, belege):
    dialog = DryRunDialog([_beleg(i) for i in belege], m.Config())
    label = dialog.findChild(QLabel, "dry_run_absender_hinweis_label")
    assert label.text() == HINWEIS == dry_run.HINWEIS_ABSENDER and not label.isHidden() and label.wordWrap()
    dialog.close()


# ---------- 4 Original-Dateiname ----------
def test_column_shows_original_names_of_one_mail(qapp, tmp_path):
    raw = build_mail(subject="Ihre Rechnung", attachments=[
        ("Rechnung_4711.pdf", rechnung_pdf(), "application/pdf"),
        ("AGB.pdf", text_pdf(["Allgemeine Geschäftsbedingungen", "1. Geltungsbereich"]), "application/pdf")])
    ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": [raw]}))
    belege = collect(ctx)
    dialog = DryRunDialog(belege, ctx.conf)
    zellen = [dialog.table.item(row, 5) for row in range(2)]
    assert [z.text() for z in zellen] == ["Rechnung_4711.pdf", "AGB.pdf"]
    for zelle, beleg in zip(zellen, belege):
        assert beleg.filename and beleg.filename != beleg.source_name and beleg.filename in zelle.toolTip()
    dialog.close()


def test_column_names_mail_text(qapp):
    beleg = _beleg(1)
    beleg.kind = "mailtext"
    dialog = DryRunDialog([beleg, _beleg(2), _vorschlag(3)], m.Config())
    assert [dialog.table.item(row, 5).text() for row in range(3)] == ["Mailtext", "Shop_2.pdf", ""]
    assert "Shop_1.pdf" in dialog.table.item(0, 5).toolTip()
    dialog.close()


# ---------- 5 Mail-PDF ----------
META = {"sender": "Erika Beispiel <erika@firma.example>", "subject": "WG: Ihre Rechnung TEST-4711", "date": "2026-12-28"}
OUTLOOK = """<html xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:w="urn:schemas-microsoft-com:office:word">
<head><meta name=Generator content="Microsoft Word 15 (filtered medium)">
<style><!--
/* Font Definitions */
@font-face {font-family:Calibri; panose-1:2 15 5 2 2 2 4 3 2 4;}
/* Style Definitions */
p.MsoNormal, li.MsoNormal, div.MsoNormal {margin:0cm; font-size:11.0pt; font-family:"Calibri",sans-serif;}
span.E-MailFormatvorlage20 {mso-style-type:personal-reply; color:windowtext;}
@page WordSection1 {size:612.0pt 792.0pt; margin:70.85pt 70.85pt 2.0cm 70.85pt;}
div.WordSection1 {page:WordSection1;}
--></style></head>
<body lang=DE link="#0563C1" vlink="#954F72" style='word-wrap:break-word'><div class=WordSection1>
<p class=MsoNormal>Zur Ablage.<o:p></o:p></p><p class=MsoNormal><o:p>&nbsp;</o:p></p>
<div><div style='border:none;border-top:solid #E1E1E1 1.0pt;padding:3.0pt 0cm 0cm 0cm'>
<p class=MsoNormal><b>Von:</b> Muster Lieferant &lt;rechnung@lieferant.example&gt; <br><b>Gesendet:</b> Montag, 28.
Dezember 2026 09:12<br><b>An:</b> Erika Beispiel &lt;erika@firma.example&gt;<br><b>Betreff:</b> Ihre Rechnung
TEST-4711<o:p></o:p></p></div></div>
<p class=MsoNormal>Rechnungsnummer: TEST-4711<o:p></o:p></p>
<table class=MsoNormalTable border=0 cellspacing=0 cellpadding=0 width=600 style='width:450.0pt'>
<tr><td style='padding:3pt'><p class=MsoNormal>Musterware</p></td><td><p class=MsoNormal>100,00 EUR</p></td></tr>
<tr><td style='padding:3pt'><p class=MsoNormal>zzgl. 19 % MwSt.</p></td><td><p class=MsoNormal>19,00 EUR</p></td></tr>
<tr><td style='padding:3pt'><p class=MsoNormal><b>Rechnungsbetrag</b></p></td><td><p class=MsoNormal>119,00 EUR</p></td></tr>
</table></div></body></html>"""
UST = "DE000000000"
LANG = ("Muster Lieferant GmbH - Beispielweg 1 - 12345 Musterstadt - Amtsgericht Musterstadt HRB 00000 - "
        f"Geschaeftsfuehrung Max Beispiel - Telefon 0000 000000 - USt-IdNr. {UST}")


def _drucken(tmp_path, html: str, meta=META) -> Path:
    out = tmp_path / "mail.pdf"
    ergebnis = EdgeRenderer(profile_root=tmp_path / "edge").render(build_document(html, meta), out)
    assert ergebnis.ok, ergebnis.detail
    return out


def _texte(pdf: Path) -> list:
    from pypdf import PdfReader
    return [" ".join(seite.extract_text().split()) for seite in PdfReader(str(pdf)).pages]


def _rechter_rand(pdf: Path, text: str) -> tuple:
    """(rechte Kante des Texts, Seitenbreite) in Punkt: Abgeschnittenes steht im Text der PDF, aber neben der Seite."""
    from PySide6.QtPdf import QPdfDocument
    doc = QPdfDocument()
    doc.load(str(pdf))
    inhalt = doc.getAllText(0).text()
    assert text in inhalt, inhalt
    auswahl = doc.getSelectionAtIndex(0, inhalt.index(text), len(text))
    kante, breite = auswahl.boundingRectangle().right(), doc.pagePointSize(0).width()
    doc.close()
    return kante, breite


def test_forwarded_outlook_mail_is_one_page_with_content(qapp, tmp_path):
    msg = email.message_from_bytes(build_mail(html=OUTLOOK))
    seiten = _texte(_drucken(tmp_path, body_as_html(msg)))
    assert len(seiten) == 1, seiten
    for text in ("WG: Ihre Rechnung TEST-4711", "Von: Muster Lieferant", "Rechnungsnummer: TEST-4711", "119,00 EUR"):
        assert text in seiten[0]


def test_direct_mail_is_one_page(qapp, tmp_path):
    html = "<p>Guten Tag,</p><p>Rechnungsnummer: TEST-4712</p><p>Rechnungsbetrag: 29,85 EUR</p>"
    seiten = _texte(_drucken(tmp_path, html))
    assert len(seiten) == 1 and "TEST-4712" in seiten[0] and "29,85 EUR" in seiten[0]


@pytest.mark.parametrize("umbruch", ["page-break-before:always", "break-before:page",
                                     "PAGE-BREAK-BEFORE : right !important", "p\\61 ge:Eigene",
                                     "break-inside:avoid;page:Eigene"])
def test_foreign_page_rules_do_not_leave_an_empty_first_page(qapp, tmp_path, umbruch):
    html = f'<div style="{umbruch}">Rechnungsnummer: TEST-4713<br>Rechnungsbetrag: 29,85 EUR</div>'
    seiten = _texte(_drucken(tmp_path, html))
    assert len(seiten) == 1 and "TEST-4713" in seiten[0]


@pytest.mark.parametrize("vorlage", [
    "<pre>{0}</pre>", "<pre style='white-space:pre;overflow-wrap:normal'>{0}</pre>",
    "<style>pre {{white-space:pre !important; word-wrap:normal !important}}</style><pre>{0}</pre>",
    "<div style='white-space:nowrap'>{0}</div>", "<table width=1200><tr><td nowrap>{0}</td></tr></table>",
    "<table style='width:1200px;min-width:1200px'><tr><td style='white-space:nowrap'>{0}</td></tr></table>"],
    ids=["pre", "pre_inline", "pre_wichtig", "nowrap", "tabelle_attribut", "tabelle_stil"])
def test_long_line_is_wrapped_and_not_cut_off(qapp, tmp_path, vorlage):
    pdf = _drucken(tmp_path, vorlage.format(LANG))
    seiten = _texte(pdf)
    assert len(seiten) == 1 and LANG.replace(" ", "") in seiten[0].replace(" ", "")
    kante, breite = _rechter_rand(pdf, UST)
    assert kante <= breite - 40, (kante, breite)                     # Seitenrand 1,5 cm = 42,5 pt


def test_long_mail_text_keeps_several_pages(qapp, tmp_path):
    zeilen = "".join(f"<p>Position {i}: Musterware 1,00 EUR</p>" for i in range(1, 121))
    seiten = _texte(_drucken(tmp_path, OUTLOOK.replace("<table", zeilen + "<table", 1)))
    assert len(seiten) >= 3 and "Position 1:" in seiten[0] and "119,00 EUR" in seiten[-1]
    assert all(f"Position {i}:" in " ".join(seiten) for i in range(1, 121))


@pytest.mark.parametrize("css, bleibt, weg", [
    ("@page WordSection1 {size:612pt 792pt; margin:2cm} .a{color:red}", ".a{color:red}", "size"),
    ("@page{margin:1cm; @top-left{content:'x'}} .a{color:red}", ".a{color:red}", "margin"),
    ("@media print{@page :first{margin:0} .a{color:red}}", ".a{color:red}", "margin"),
    ("div.WordSection1{page:WordSection1;color:red}", "color:red", "page:"),
    ("p{page-break-after:always;color:red}", "color:red", "break"),
    (".page:first-child{color:red}", ".page:first-child{color:red}", "page-break"),
    ("#page:hover{color:red}", "#page:hover{color:red}", "page-break"),
    (".a{color:red} @page", ".a{color:red}", "@page"),
    ("@pa/**/ge{size:A5} .a{color:red}", ".a{color:red}", "size")])
def test_page_rules_go_and_other_styles_stay(css, bleibt, weg):
    sauber = sanitize_mail_html(f"<style>{css}</style><p>Inhalt</p>")
    assert bleibt in sauber and weg not in sauber and "<p>Inhalt</p>" in sauber


def test_page_rule_cleaning_is_fast():
    start = time.monotonic()
    for muster in ("@page", "@page{", "@page{{", "@page{a{", "page:", "page-break-before", "white-space:"):
        sanitize_mail_html(f"<style>{muster * 100_000}</style>")
    assert time.monotonic() - start < 20


def test_pdf_attachments_stay_byte_identical(tmp_path):
    daten = rechnung_pdf("BYTE-1")
    ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": [build_mail(
        subject="Ihre Rechnung", attachments=[("r.pdf", daten, "application/pdf")])]}))
    assert [Path(b.path).read_bytes() for b in collect(ctx)] == [daten]


# ---------- 6 Firmen-Seite und Kopf ----------
def test_firm_page_has_one_way_to_add_and_edit_at_the_firm(qapp, tmp_path):
    win = _einstellungen(tmp_path)
    seite = win.tabs.widget(0)
    texte = [k.text().replace("&", "") for k in seite.findChildren(QPushButton)]
    assert sorted(texte) == sorted(["Firma hinzufügen …", "Löschen", "Nur diese Firma abrufen"])
    links = seite.findChildren(QLabel, "kachel_bearbeiten")
    assert [k.accessibleName() for k in links] == [f"{win.conf.firmen[0].name} bearbeiten"]
    geoeffnet = []
    win._edit_firma_dialog = geoeffnet.append
    links[0].linkActivated.emit("bearbeiten")
    qapp.processEvents()
    assert geoeffnet == [win.conf.firmen[0]]
    win.close()


def test_send_now_in_the_settings_header_is_not_primary(qapp, tmp_path):
    win = _einstellungen(tmp_path)
    assert win.btn_run.property("art") == "ruhig" and win.btn_dry_run.property("art") == "ruhig"
    assert win.btn_close.property("art") == "haupt" and win.btn_close.text().replace("&", "") == "Schließen"
    win.show()
    win.btn_close.click()
    assert not win.isVisible()


# ---------- 7 Markenhinweis ----------
def test_trademark_note_in_about_and_readme(qapp):
    dialog = AboutDialog()
    assert dialog.findChild(QLabel, "about_marke_label").text() == MARKE == cfg.MARKENHINWEIS
    for name in ("README.md", "docs/TECHNIK.md"):
        assert MARKE in (ROOT / name).read_text(encoding="utf-8"), name
    dialog.close()


def test_no_datev_graphics_in_the_repository():
    dateien = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    bilder = {Path(d).name for d in dateien if Path(d).suffix.lower() in
              {".svg", ".png", ".ico", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".pdf"}}
    assert bilder == {"beleg.svg", "belegbot.ico", "belegbot.png", "haekchen.svg", "mond.svg", "pfeil_hoch.svg",
                      "pfeil_runter.svg", "punkt.svg", "sonne.svg", "zahnrad.svg",       # neue Grafik: Marke prüfen
                      # Startseite (3b), angesehen: DATEV nur als Wort, kein Logo
                      "belegbot-github.png", "ablauf.png", "assistent-postfach.png", "entscheidung.png", "probelauf.png",
                      "start.png",
                      # Anleitung (3d), angesehen: Fenster von BelegBot, vom Installer und von Windows, kein Logo von DATEV
                      "01-uebersicht.png", "32-probelauf.png", "50-setup-symbol.png", "51-setup-bereit.png",
                      "52-setup-fertig.png", "60-assistent-willkommen.png", "61-assistent-kennwort.png",
                      "62-assistent-firma.png", "63-assistent-postfach.png", "64-assistent-ziel.png",
                      "65-assistent-absender.png", "66-assistent-probelauf.png", "67-assistent-betrieb.png",
                      "68-assistent-fertig.png", "69-erechnungspostfach.png", "79-aktualisieren.png",
                      "80-reparieren.png", "81-repariert.png", "90-apps.png", "91-entfernen.png", "92-behalten.png",
                      "93-entfernt.png"}
    for name in (d for d in dateien if d.endswith(".svg")):
        assert "datev" not in (ROOT / name).read_text(encoding="utf-8").lower()


# ---------- 8 Stichtag-Test über Mitternacht ----------
def test_stichtag_tests_survive_midnight(tmp_path):
    """Lädt test_stichtag.py um 23:59:59 Uhr und führt die Tests ab 00:00:01 Uhr am nächsten Tag aus."""
    lauf = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "tests.mitternacht", "-p", "no:cacheprovider",
                           f"--basetemp={tmp_path / 'pt'}", "tests/test_stichtag.py"], cwd=ROOT, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=300)
    assert lauf.returncode == 0, lauf.stdout[-3000:]
    assert re.search(r"\d+ passed", lauf.stdout) and "skipped" not in lauf.stdout


def test_version():
    assert cfg.VERSION == "0.20.2"
    assert 'version = "0.20.2"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
