"""Stufe 2s: Nachweise und Versandpapiere gehen nie an DATEV, Hinweis zum E-Rechnungspostfach, Datenschutz-Kontakt.

Alle Muster sind erfunden, kein Browser wird geöffnet, nichts geht ins Internet.
"""

from __future__ import annotations

import re
import time
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices, QTextDocument
from PySide6.QtWidgets import QGroupBox, QLabel

from belegbot import belegart
from belegbot import config as cfg
from belegbot import models as m
from belegbot.pipeline import collect, run
from belegbot.ui import theme, widgets
from belegbot.ui.dialogs import FirmaDialog
from belegbot.ui.widgets import kontrast
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung, rechnung_pdf, text_pdf
from tests.test_assistent import _wizard
from tests.test_release_paket import build  # noqa: F401 – Fixture
from tests.test_stufe2q import KOPF, NEUTRAL, OFFEN, _anhang, _ctx, _mail
from tests.test_stufe2r import PLATZHALTER, _paket
from tests.test_ui_accessibility import _unnamed

ROOT = Path(__file__).resolve().parents[1]
KONTAKT = "belegbot@mail.de"
WARNSATZ = "Upload Mail nimmt solche Dateien nicht an"

DEUTSCH = [
    "Leistungsnachweis", "Stundennachweis", "Stundenzettel", "Stundenaufstellung", "Stundenbericht", "Arbeitsnachweis",
    "Arbeitszeitnachweis", "Tätigkeitsnachweis", "Tätigkeitsbericht", "Regiebericht", "Rapport", "Aufmaß",
    "Abnahmeprotokoll", "Bautagesbericht", "Montagebericht", "Servicebericht", "Packliste", "Packzettel",
    "Versandbestätigung", "Versandmitteilung", "Rücksendeschein", "Retourenschein"]
ENGLISCH = ["Timesheet", "Time sheet", "Packing slip", "Packing list", "Shipping confirmation", "Delivery note"]
STUNDEN = ["Monteur: Muster", "01.12.2026 Montage 8,00 Std.", "02.12.2026 Montage 7,50 Std.", "Summe Stunden: 15,50"]


# ---------- Neue Belegarten: nie senden ----------
@pytest.mark.parametrize("zusatz", ["", " Nr. 12 vom 01.12.2026"])
@pytest.mark.parametrize("titel", DEUTSCH + ENGLISCH)
def test_new_kind_is_an_attachment_with_a_reason(tmp_path, titel, zusatz):
    beleg = _anhang(tmp_path, KOPF + [titel + zusatz] + STUNDEN)
    assert (beleg.status, beleg.selected) == (m.BEIGABE, False)
    assert beleg.detail.endswith(" – keine Rechnung")


@pytest.mark.parametrize("titel", ["STUNDENNACHWEIS", "S T U N D E N Z E T T E L", "Stundennachweise Dezember 2026",
                                   "Ihr Leistungsnachweis", "Aufmaße", "AUFMASS", "Aufmaßblatt", "Rapport vom 01.12.2026",
                                   "Timesheets", "Time sheet December 2026"])
def test_spelling_variants(tmp_path, titel):
    assert _anhang(tmp_path, KOPF + [titel] + STUNDEN).status == m.BEIGABE


@pytest.mark.parametrize("titel", [t for t in DEUTSCH + ENGLISCH if t != "Rapport"])
def test_file_name_of_a_scan(tmp_path, titel):
    beleg = _anhang(tmp_path, text_pdf([]), f"{titel}_12.pdf")
    assert beleg.status == m.BEIGABE and beleg.detail.startswith("Dateiname enthält „")


@pytest.mark.parametrize("zeilen", [
    KOPF + ["Stundennachweis"] + OFFEN,                                     # mit Rechnungsnummer und Betrag
    KOPF + ["Stundennachweis", "Rechnung Nr. 4711 vom 01.12.2026"] + STUNDEN,
    KOPF + ["Stundennachweis Nr. 5", "Rechnung Nr. 4711 vom 01.12.2026"] + STUNDEN,
    KOPF + ["Rechnung Nr. 4711 vom 01.12.2026", "Stundennachweis"] + STUNDEN,
    KOPF + ["Rechnung Nr. 4711 vom 01.12.2026", "Stundennachweis", "USt-IdNr.: DE000000000"] + STUNDEN,
    KOPF + ["Rechnungsnummer: 4711", "Aufmaß Nr. 3 vom 01.12.2026"] + STUNDEN,
    KOPF + ["Stundennachweis zu Rechnung Nr. 4711 vom 01.12.2026"] + STUNDEN,
], ids=range(7))
def test_proof_that_names_an_invoice_is_never_sent(tmp_path, zeilen):
    gesendet = []
    belege = run(_ctx(tmp_path, _mail(("Dokument1.pdf", zeilen)), gesendet=gesendet)).belege
    assert all(b.status in (m.BEIGABE, m.VORSCHLAG) and not b.selected for b in belege) and gesendet == []


# ---------- Gegentests: Rechnungen bleiben Rechnungen ----------
@pytest.mark.parametrize("anlage", DEUTSCH + ENGLISCH)
def test_invoice_with_the_proof_on_page_two_is_sent(tmp_path, anlage):
    gesendet, daten = [], text_pdf(rechnung(), [anlage] + STUNDEN)
    beleg = run(_ctx(tmp_path, _mail(("Dokument1.pdf", daten)), gesendet=gesendet)).belege[0]
    assert beleg.status == m.GESENDET and gesendet == [daten]


SAETZE = ["Abrechnung gemäß Stundennachweis", "laut Aufmaß vom 01.12.2026", "Montage laut Aufmaß vom 01.12.2026, 12 m²",
          "Die Arbeiten sind im Rapport 12 beschrieben.", "Rapport 12 liegt bei.",
          "Stundenzettel und Regiebericht liegen dieser Rechnung bei.", "Versandbestätigung folgt per Mail.",
          "Hours as per attached timesheet", "Leistungsnachweis siehe Anlage"]


@pytest.mark.parametrize("titel", ["Rechnung", "Rechnung Nr. 4711 vom 01.12.2026", "Rechnung 2026-4711", "Invoice"])
@pytest.mark.parametrize("satz", SAETZE + ["Stundennachweis vom 01.12.2026", "Aufmaß Nr. 3", "Stundennachweis"])
def test_invoice_that_mentions_a_proof_is_sent(tmp_path, titel, satz):
    beleg = _anhang(tmp_path, rechnung("N-1", titel) + [satz])
    assert (beleg.status, beleg.detail, beleg.selected) == (m.NEU, "", True)


@pytest.mark.parametrize("titel", ["Rechnung", "Rechnung 2026-4711"])
@pytest.mark.parametrize("verweis", ["Aufmaß vom 01.12.2026", "Stundennachweis Nr. 12", "Leistungsnachweis: 4711"])
def test_reference_line_above_the_invoice_title_is_no_title(tmp_path, titel, verweis):
    beleg = _anhang(tmp_path, KOPF + [verweis] + rechnung("N-1", titel)[3:])
    assert (beleg.status, beleg.detail) == (m.NEU, "")


def test_invoice_without_a_title_keeps_its_reference_below_the_number(tmp_path):
    beleg = _anhang(tmp_path, KOPF + OFFEN + ["Zahlbar bis 15.12.2026", "Aufmaß vom 01.11.2026"])
    assert (beleg.status, beleg.detail) == (m.NEU, "")


def test_reverse_charge_invoice_with_a_survey_line_is_sent(tmp_path):
    zeilen = KOPF + ["Rechnung", "Rechnungsnummer: 4711", "Rechnungsdatum: 01.12.2026", "Aufmaß Nr. 3",
                     "Rechnungsbetrag: 100,00 EUR", "Steuerschuldnerschaft des Leistungsempfängers"]
    assert _anhang(tmp_path, zeilen).status == m.NEU


@pytest.mark.parametrize("umgekehrt", [False, True])
def test_invoice_pdf_is_sent_and_the_timesheet_pdf_is_not(tmp_path, umgekehrt):
    zettel, beleg_pdf, gesendet = text_pdf(KOPF + ["Stundenzettel"] + STUNDEN), rechnung_pdf(), []
    anhaenge = [("a.pdf", beleg_pdf), ("b.pdf", zettel)]
    belege = run(_ctx(tmp_path, _mail(*(anhaenge[::-1] if umgekehrt else anhaenge)), gesendet=gesendet)).belege
    assert {b.source_name: b.status for b in belege} == {"a.pdf": m.GESENDET, "b.pdf": m.BEIGABE}
    assert next(b.detail for b in belege if b.source_name == "b.pdf") == "Stundenzettel – keine Rechnung"
    assert gesendet == [beleg_pdf]


@pytest.mark.parametrize("satz", ["Rapport der Woche ist noch offen", "Die Monteure haben einen Rapport geschrieben"])
def test_rapport_counts_only_as_a_title(tmp_path, satz):
    beleg = _anhang(tmp_path, KOPF + [satz, "Mit freundlichen Grüßen"])
    assert beleg.status == m.VORSCHLAG and "Rapport" not in beleg.detail


@pytest.mark.parametrize("wort", ["Leistungsnachweispflicht", "Rapportierung", "Aufmaßtechnik", "Stundenzettelmuster"])
def test_longer_words_are_no_title(wort):
    assert belegart.einordnen("\n".join(KOPF + [wort, "Guten Tag"])).art == belegart.UNKLAR


def test_crafted_lines_stay_fast():
    zeilen = ["Aufmaß " + "1:" * 200, "Aufmaß " + "1 " * 200 + "x", "Stundennachweis: " + "9" * 400, "Rapport " + "nr. " * 200]
    start = time.perf_counter()
    belegart.einordnen("\n".join(zeilen * 10))
    assert time.perf_counter() - start < 2


# ---------- Mailtext ----------
@pytest.mark.parametrize("betreff, zeilen, status", [
    ("Stundennachweis Dezember", STUNDEN, m.BEIGABE), ("Versandmitteilung zu Ihrer Sendung", STUNDEN, m.BEIGABE),
    ("Shipping confirmation", STUNDEN, m.BEIGABE), ("Rapport 12", STUNDEN, m.BEIGABE),
    ("Ihre Unterlagen", ["Stundenzettel"] + STUNDEN, m.BEIGABE),
    ("Rechnung 4711 mit Stundennachweis", ["Rechnung"] + OFFEN, m.NEU),
    ("Ihre Rechnung 4711", ["Rechnung"] + OFFEN + ["Abrechnung gemäß Stundennachweis"], m.NEU)])
def test_mail_text(tmp_path, betreff, zeilen, status):
    html = "".join(f"<p>{z}</p>" for z in zeilen)
    beleg, = collect(_ctx(tmp_path, build_mail(subject=betreff, text=NEUTRAL, html=html)))
    assert (beleg.kind, beleg.status) == ("mailtext", status)


def test_own_suggest_entry_brings_a_timesheet_back_as_a_suggestion(tmp_path):
    raw = _mail(("Dokument1.pdf", KOPF + ["Stundenzettel"] + STUNDEN))
    beleg = collect(_ctx(tmp_path, raw, listen=[m.ListenEintrag("Stundenzettel", m.LISTE_VORSCHLAG)]))[0]
    assert beleg.status == m.VORSCHLAG and not beleg.selected


# ---------- Hinweis zum E-Rechnungspostfach ----------
@pytest.fixture(params=["assistent", "firma"])
def hinweis(request, qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: pytest.fail(f"von selbst geöffnet: {url}"))
    if request.param == "assistent":
        fenster = _wizard(tmp_path)
    else:
        fenster = FirmaDialog(m.Firma("firma-1", "Firma 1"), list(m.DEFAULT_BELEGTYPEN), [], {})
    yield fenster, fenster.findChild(QLabel, f"{request.param}_erechnung_hinweis")
    fenster.close()


def _klartext(html):
    doc = QTextDocument()
    doc.setHtml(html)
    return doc.toPlainText()


def test_hint_is_shown_with_warning_and_registration_link(hinweis):
    fenster, label = hinweis
    text = _klartext(label.text())
    assert text == _klartext(widgets.erechnung_hinweis("x").text())                       # an beiden Stellen gleich
    for teil in ("XRechnung", "nur als XML-Datei", WARNSATZ, "bitte manuell hochladen", "DATEV-Konto", "Ausweis",
                 "kostenfrei", "Noch kein E-Rechnungspostfach? Registrierung bei DATEV"):
        assert teil in text, teil
    assert re.findall(r'href="([^"]+)"', label.text()) == [cfg.ERECHNUNG_REGISTRIERUNG_URL]
    assert label.openExternalLinks() and label.wordWrap() and not label.isHidden()
    assert label.textInteractionFlags() & Qt.TextInteractionFlag.LinksAccessibleByKeyboard
    assert WARNSATZ in label.accessibleDescription() and cfg.ERECHNUNG_REGISTRIERUNG_URL in label.accessibleDescription()
    assert _unnamed(fenster) == []


def test_hint_is_part_of_the_mailbox_group(qapp):
    dialog = FirmaDialog(m.Firma("firma-1", "Firma 1"), list(m.DEFAULT_BELEGTYPEN), [], {})
    gruppe = next(g for g in dialog.findChildren(QGroupBox) if g.title() == "E-Rechnungspostfach (optional)")
    assert gruppe.findChild(QLabel, "firma_erechnung_hinweis") is not None


@pytest.mark.parametrize("name", [theme.HELL, theme.DUNKEL])
def test_warning_is_bold_and_readable(qapp, name):
    vorher = theme.aktiv()
    try:
        widgets.apply_style(qapp, name)
        farben = theme.THEMES[name]
        html = widgets.erechnung_hinweis("x").text()
        treffer = re.search(r'<b style="color:(#[0-9A-Fa-f]{6});">([^<]+)</b>', html)
        assert treffer and WARNSATZ in treffer.group(2) and treffer.group(1) == farben["orange"]
        assert kontrast(farben["orange"], farben["grund"]) >= 4.5                         # Kasten: Rolle „tipp“
        assert kontrast(farben["link"], farben["grund"]) >= 4.5
    finally:
        widgets.apply_style(qapp, vorher)


def test_registration_address_is_a_constant():
    assert cfg.ERECHNUNG_REGISTRIERUNG_URL == "https://e-rechnungsplattform.apps.datev.de/register"
    quellen = [p.name for p in (ROOT / "belegbot").rglob("*.py")
               if "e-rechnungsplattform" in p.read_text(encoding="utf-8")]
    assert quellen == ["config.py"]


# ---------- Datenschutz-Kontakt ----------
def test_privacy_contact_is_set_and_no_support(qapp):
    datei = (ROOT / "DATENSCHUTZ.md").read_text(encoding="utf-8")
    assert PLATZHALTER not in datei and datei.count(KONTAKT) == 2                         # Kontakt und Löschsatz
    assert datei.count(f"Kontakt: {KONTAKT} (") == datei.count(f"Wenn Sie an {KONTAKT} schreiben, ") == 1
    dialog = widgets.DatenschutzDialog()                                                  # „Über“ und Assistent
    for text in (datei, dialog.text.toPlainText()):
        zeile = next(z for z in text.splitlines() if KONTAKT in z)
        assert "nur für Datenschutzfragen, kein Support" in zeile
    assert "DATEV" in next(z for z in datei.splitlines() if "nur in Ihrem Browser" in z)  # neuer Link


def test_release_lock_still_works_on_a_copy_with_the_placeholder(tmp_path, build):  # noqa: F811
    datei = (ROOT / "DATENSCHUTZ.md").read_text(encoding="utf-8")
    lauf, aus = _paket(tmp_path, build, datei.replace(KONTAKT, PLATZHALTER))
    assert lauf.returncode != 0 and "DATENSCHUTZ-KONTAKT" in lauf.stdout + lauf.stderr and not aus.exists()
    lauf, aus = _paket(tmp_path, build, datei)
    assert lauf.returncode == 0 and (aus / "angaben.json").is_file(), lauf.stdout + lauf.stderr   # Unterschrift: 2v
