"""Stufe 2q: Mahnungen, Zahlungsavise und Kontoauszüge gehen nie von selbst an DATEV. Alle Muster sind erfunden."""

from __future__ import annotations

import time

import pytest
from PySide6.QtWidgets import QDialog

from belegbot import belegart
from belegbot import models as m
from belegbot.mail.smtp_send import SendResult
from belegbot.pipeline import collect, run, send_selected
from belegbot.ui import dry_run
from belegbot.ui.dry_run import DryRunDialog
from tests.conftest import fetch_from, make_context, make_profile
from tests.erechnung_fixtures import cii_xml, zugferd_pdf
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung, rechnung_pdf, sprach_pdf, text_pdf
from tests.test_stufe2p import FIRMA, SPRACHEN

PDF_T = "application/pdf"
MAHNUNG = "Mahnung – keine Rechnung"
KOPIE = "Rechnungskopie zu einer Mahnung – evtl. schon in DATEV"
NEUTRAL = "Guten Tag, anbei erhalten Sie die Unterlagen zu Ihrem Vorgang bei uns im Haus."
KOPF = ["Muster Lieferant GmbH", "Beispielweg 1, 12345 Musterstadt"]
OFFEN = ["Rechnungsnummer: 4711", "Rechnungsdatum: 01.11.2026", "Gesamtbetrag: 119,00 EUR inkl. 19 % MwSt."]
EN = ["Sample Supplier Ltd", "Invoice number: INV-7", "Date: 2026-11-01", "Total: 119.00 EUR incl. VAT"]
MAHN_PDF = text_pdf(rechnung("M-5", "2. Mahnung"))


def _mail(*anhaenge, text=NEUTRAL, **kw):
    return build_mail(attachments=[(name, daten if isinstance(daten, bytes) else text_pdf(daten), PDF_T)
                                   for name, daten in anhaenge], text=text, **kw)


def _ctx(tmp_path, *raws, gesendet=None, listen=(), **kw):
    ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": list(raws)}), profiles=[make_profile(subject_filter="")], **kw)
    ctx.conf.listen = list(listen)
    ctx.send = lambda account, password, ziel, pfad, *a: (
        (gesendet if gesendet is not None else []).append(pfad.read_bytes()) or SendResult("gesendet", 250, ""))
    return ctx


def _anhang(tmp_path, daten, name="Dokument1.pdf", **kw):
    return next(b for b in collect(_ctx(tmp_path, _mail((name, daten)), **kw)) if b.kind != "mailtext")


# ---------- Mahnung mit Mahnwort ----------
@pytest.mark.parametrize("titel", [
    "Mahnung", "MAHNUNG", "M A H N U N G", "1. Mahnung", "2. Mahnung zu Rechnung 4711", "3. Mahnung", "Erste Mahnung",
    "Letzte Mahnung", "Unsere Mahnung vom 01.12.2026", "Zahlungserinnerung", "Freundliche Zahlungserinnerung",
    "Letzte Aufforderung", "Letzte Zahlungsaufforderung", "Betreff: Mahnung", "Überfällige Rechnung 4711",
    "Rechnung 4711 – Zahlungserinnerung", "Payment Reminder", "Second payment reminder", "Overdue Notice", "Overdue invoice INV-7",
    "Past due notice", "Final Notice", "Final reminder", "Dunning letter", "Reminder", "1.Mahnung", "Zahlungs-Erinnerung",
    "Mahnbescheid", "Reminder of outstanding payment"])
def test_reminder_title_is_never_sent(tmp_path, titel):
    beleg = _anhang(tmp_path, rechnung("M-5", titel))
    assert (beleg.status, beleg.detail, beleg.selected) == (m.BEIGABE, MAHNUNG, False)


def test_reminder_below_the_invoice_reference_is_still_a_reminder(tmp_path):
    beleg = _anhang(tmp_path, KOPF + ["Rechnung Nr. 4711 vom 01.11.2026", "2. Mahnung"] + OFFEN)
    assert (beleg.status, beleg.detail) == (m.BEIGABE, MAHNUNG)


FREMD = [("fr", "Lettre de relance"), ("fr", "Mise en demeure"), ("fr", "Rappel de facture n° 12 non réglée"),
         ("it", "Sollecito di pagamento"), ("es", "Recordatorio de pago"), ("nl", "Betalingsherinnering"),
         ("nl", "Laatste aanmaning"), ("pl", "Wezwanie do zapłaty"), ("pl", "Przypomnienie o płatności"),
         ("pt", "Carta de cobrança"), ("da", "Rykker"), ("da", "Betalingspåmindelse"), ("sv", "Betalningspåminnelse"),
         ("sv", "Inkassokrav"), ("no", "Purring"), ("no", "Inkassovarsel"), ("cs", "Upomínka"), ("cs", "Poslední upomínka"),
         ("tr", "Ödeme hatırlatması"), ("hu", "Fizetési felszólítás")]


@pytest.mark.parametrize("sprache, titel", FREMD)
def test_foreign_reminder_is_never_sent(tmp_path, sprache, titel):
    daten = SPRACHEN[sprache]
    beleg = _anhang(tmp_path, sprach_pdf(FIRMA + [titel, daten["rechnung"][0]] + daten["angaben"]))
    assert (beleg.status, beleg.detail, beleg.selected) == (m.BEIGABE, MAHNUNG, False)


def test_every_language_has_a_reminder_case():
    assert {s for s, _ in FREMD} == set(SPRACHEN)


# ---------- Mahnung ohne Mahnwort ----------
@pytest.mark.parametrize("zeilen", [
    KOPF + OFFEN + ["Der Betrag ist seit dem 15.11.2026 überfällig."],
    KOPF + OFFEN + ["Überfällig"],
    KOPF + OFFEN + ["Fällig seit: 15.11.2026"],
    KOPF + ["Rechnung Nr. 4711 vom 01.11.2026"] + OFFEN + ["Die Rechnung ist 14 Tage überfällig."],
    KOPF + ["Rechnung"] + OFFEN + ["Die Rechnung ist seit 14 Tagen überfällig.", "Bitte begleichen Sie den offenen Betrag."],
    KOPF + OFFEN + ["Bei Durchsicht unserer Konten haben wir festgestellt, dass die", "Rechnung noch nicht beglichen ist."],
    KOPF + OFFEN + ["Die Zahlungsfrist ist abgelaufen."],
    KOPF + OFFEN + ["Das Zahlungsziel wurde überschritten."],
    KOPF + OFFEN + ["Leider konnten wir noch keinen Zahlungseingang feststellen."],
    KOPF + OFFEN + ["Wir möchten Sie an die Zahlung der Rechnung erinnern."],
    KOPF + OFFEN + ["Mahnstufe: 2"],
    KOPF + OFFEN + ["Sie befinden sich mit der Zahlung in Verzug."],
    KOPF + OFFEN + ["Mahngebühr: 5,00 EUR", "Bitte begleichen Sie den Betrag umgehend."],
    EN + ["This invoice is now 14 days overdue."],
    EN + ["Your payment is past due."],
    EN + ["Status: OVERDUE"],
    EN + ["We have not received your payment.", "Outstanding balance: 119.00 EUR"],
], ids=lambda z: z[-1])
def test_reminder_without_the_word_is_recognised(tmp_path, zeilen):
    beleg = _anhang(tmp_path, zeilen)
    assert (beleg.status, beleg.detail) == (m.BEIGABE, MAHNUNG)


@pytest.mark.parametrize("sprache, satz", [
    ("fr", "Facture impayée"), ("it", "La fattura risulta scaduta."), ("es", "Factura vencida"), ("es", "Factura impagada"),
    ("pl", "Przypominamy o zaległej płatności."), ("pt", "Fatura em atraso"), ("cs", "Faktura je po splatnosti."),
    ("tr", "Vadesi geçmiş fatura")])
def test_foreign_reminder_without_the_word(tmp_path, sprache, satz):
    beleg = _anhang(tmp_path, sprach_pdf(FIRMA + SPRACHEN[sprache]["angaben"] + [satz]))
    assert (beleg.status, beleg.detail) == (m.BEIGABE, MAHNUNG)


def test_clear_invoice_title_with_one_reminder_sentence_is_a_suggestion(tmp_path):
    """Neue Rechnung, die nebenbei einen Rückstand nennt: nicht von selbst senden, aber auch nicht verstecken."""
    beleg = _anhang(tmp_path, rechnung() + ["Ihre Rechnung vom Oktober ist seit dem 15.11.2026 überfällig."])
    assert (beleg.status, beleg.detail) == (m.VORSCHLAG, "Rechnungstitel, aber Hinweise auf eine Mahnung")


# ---------- Gegentests: normale Rechnungen bleiben Rechnungen ----------
NORMAL = [
    "Zahlbar bis 15.12.2026", "Fällig am 15.12.2026", "Fälligkeit: 15.12.2026", "Zahlbar sofort ohne Abzug",
    "Der Betrag ist am 15.12.2026 fällig.", "Bitte begleichen Sie den Rechnungsbetrag bis zum 15.12.2026.",
    "Offener Betrag: 119,00 EUR", "Offener Betrag: 119,00 EUR. Bitte begleichen Sie ihn bis zum 15.12.2026.",
    "Nach Ablauf der Zahlungsfrist kommen Sie auch ohne Mahnung in Verzug.",
    "Sie geraten ohne weitere Mahnung 30 Tage nach Zugang dieser Rechnung in Verzug.",
    "Bei Zahlungsverzug berechnen wir Mahngebühren von 5,00 EUR.", "Je Mahnung berechnen wir eine Mahngebühr von 5,00 EUR.",
    "Wird das Zahlungsziel überschritten, berechnen wir Verzugszinsen.",
    "Ist die Zahlungsfrist abgelaufen, fallen Verzugszinsen an.",
    "Für überfällige Beträge berechnen wir Zinsen von 9 Prozentpunkten.", "Davon überfällig: 0,00 EUR", "Mahngebühren: 0,00 EUR",
    "Mahnstufe: 0", "Wenn die Zahlung überfällig ist, stellen wir die Leistung ein.",
    "Für jede Zahlungserinnerung berechnen wir 3,00 EUR.",
    "Die Ware bleibt unser Eigentum, solange kein Zahlungseingang erfolgt ist.",
    "Falls Sie noch nicht bezahlt haben, überweisen Sie bitte bis zum 15.12.2026.",
    "Vielen Dank für Ihren Auftrag. Zahlungsziel 14 Tage netto.", "Dieser Beleg ist keine Mahnung.",
    "Due date: 2026-12-15", "Payment due within 14 days", "Amount due: 119.00 EUR", "This invoice is due on 2026-12-15.",
    "Overdue invoices are subject to interest of 1.5 % per month.", "If payment is overdue, we may charge a late fee.",
    "Invoices not paid within 30 days are past due.", "Outstanding balance: 119.00 EUR", "Balance overdue: 0.00 EUR",
    "Remittance advice: please return this slip with your payment.", "Die Miete ist seit 01.01.2020 monatlich fällig.",
    "Mahnung 5,00 EUR je Schreiben", "Ihre bisherigen Rechnungen sind bezahlt, nichts ist überfällig.",
    "Sie erhalten 3 Tage vor Abbuchung eine Erinnerung an die Zahlung.",
    "Rechnungen, die nicht bis zum Fälligkeitstag bezahlt sind, sind überfällig.",
    "Ab der zweiten Mahnung stellen wir Mahngebühren in Rechnung.", "Interest accrues on past due amounts.",
]


@pytest.mark.parametrize("titel", ["Rechnung", "Rechnung Nr. 4711 vom 01.12.2026", "Invoice", "Invoice No. INV-7"])
@pytest.mark.parametrize("satz", NORMAL)
def test_normal_invoice_with_due_date_is_still_sent(tmp_path, titel, satz):
    beleg = _anhang(tmp_path, rechnung("N-1", titel)[:-1] + [satz])
    assert (beleg.status, beleg.detail, beleg.selected) == (m.NEU, "", True)


def test_invoice_with_all_usual_payment_terms_is_sent(tmp_path):
    for zeilen in (
            ["Zahlbar bis 15.12.2026. Bei Zahlungsverzug berechnen wir", "Mahngebühren von 5,00 EUR und Verzugszinsen.",
             "Offener Betrag: 119,00 EUR", "Bitte begleichen Sie den Betrag bis zum 15.12.2026."],
            ["Wird die Rechnung nicht rechtzeitig bezahlt, kommen Sie ohne", "Mahnung in Verzug. Für überfällige Beträge fallen Zinsen an."]):
        assert _anhang(tmp_path, rechnung() + zeilen).status == m.NEU


@pytest.mark.parametrize("sprache, satz", [
    ("fr", "En cas de facture impayée, des pénalités de retard sont dues."), ("fr", "Date d'échéance : 15/12/2026"),
    ("it", "Scadenza: 15/12/2026"), ("es", "Fecha de vencimiento: 15/12/2026"), ("nl", "Te betalen voor 15-12-2026"),
    ("pl", "Termin płatności: 2026-12-15"), ("pt", "Data de vencimento: 15-12-2026"), ("da", "Forfaldsdato: 15.12.2026"),
    ("sv", "Förfallodatum: 2026-12-15"), ("no", "Forfallsdato: 15.12.2026"), ("cs", "Datum splatnosti: 15. 12. 2026"),
    ("cs", "V případě, že je faktura po splatnosti, účtujeme penále."), ("tr", "Son ödeme tarihi: 15.12.2026"),
    ("hu", "Fizetési határidő: 2026. 12. 15.")])
def test_normal_foreign_invoice_with_due_date_is_still_sent(tmp_path, sprache, satz):
    daten = SPRACHEN[sprache]
    beleg = _anhang(tmp_path, sprach_pdf(FIRMA + [daten["rechnung"][0]] + daten["angaben"] + [satz]))
    assert (beleg.status, beleg.detail) == (m.NEU, "")


def test_zugferd_invoice_is_still_sent(tmp_path):
    assert _anhang(tmp_path, zugferd_pdf()).status == m.NEU


# ---------- Zahlungsavis und Kontoauszug ----------
@pytest.mark.parametrize("titel, grund", [
    ("Zahlungsavis", "Zahlungsavis"), ("Zahlungsavis Nr. 12 vom 01.12.2026", "Zahlungsavis"), ("Remittance Advice", "Zahlungsavis"),
    ("Payment advice", "Zahlungsavis"), ("Kontoauszug", "Kontoauszug"), ("Kontoauszug Nr. 12/2026", "Kontoauszug"),
    ("Account statement", "Kontoauszug"), ("Statement of Account", "Kontoauszug"), ("Bank statement", "Kontoauszug")])
def test_advice_and_statement_are_never_sent(tmp_path, titel, grund):
    beleg = _anhang(tmp_path, rechnung("M-5", titel))
    assert (beleg.status, beleg.detail, beleg.selected) == (m.BEIGABE, f"{grund} – keine Rechnung", False)


# ---------- Dateiname: nur Zusatzsignal ----------
SCAN = text_pdf([])


@pytest.mark.parametrize("name, daten, status, grund", [
    ("Mahnung_4711.pdf", SCAN, m.BEIGABE, "Dateiname enthält „mahnung“ – keine Rechnung"),
    ("2. Mahnung Rechnung 4711.pdf", SCAN, m.BEIGABE, "Dateiname enthält „mahnung“ – keine Rechnung"),
    ("Zahlungserinnerung.pdf", SCAN, m.BEIGABE, "Dateiname enthält „zahlungserinnerung“ – keine Rechnung"),
    ("payment-reminder.pdf", SCAN, m.BEIGABE, "Dateiname enthält „payment reminder“ – keine Rechnung"),
    ("Upomínka_12.pdf", SCAN, m.BEIGABE, "Dateiname enthält „upominka“ – keine Rechnung"),
    ("Kontoauszug_12.pdf", SCAN, m.BEIGABE, "Dateiname enthält „kontoauszug“ – keine Rechnung"),
    ("Zahlungsavis.pdf", SCAN, m.BEIGABE, "Dateiname enthält „zahlungsavis“ – keine Rechnung"),
    ("Mahnung_4711.pdf", rechnung(), m.VORSCHLAG, "Inhalt sieht nach Rechnung aus, der Dateiname enthält „mahnung“"),
    ("Abmahnung.pdf", SCAN, m.VORSCHLAG, belegart.OHNE_TEXT),
])
def test_file_name(tmp_path, name, daten, status, grund):
    beleg = _anhang(tmp_path, daten, name)
    assert (beleg.status, beleg.detail) == (status, grund)


# ---------- Mahnungs-Mail mit Rechnungskopie ----------
@pytest.mark.parametrize("betreff, text", [
    ("Mahnung zu Rechnung 4711", NEUTRAL), ("Zahlungserinnerung", NEUTRAL), ("Ihre Rechnung 4711 ist überfällig", NEUTRAL),
    ("Erinnerung: Rechnung 4711", NEUTRAL), ("Letzte Aufforderung zu Rechnung 4711", NEUTRAL), ("Payment reminder INV-7", NEUTRAL),
    ("Your invoice INV-7 is overdue", NEUTRAL), ("Sollecito di pagamento fattura 12", NEUTRAL), ("Factura vencida 12", NEUTRAL),
    ("Ihre Rechnung 4711", "Guten Tag,\n\nleider konnten wir noch keinen Zahlungseingang feststellen. Die Rechnung liegt bei."),
    ("Ihre Rechnung 4711", "Guten Tag,\n\nwir möchten Sie freundlich an die Zahlung der beigefügten Rechnung erinnern."),
    ("Ihre Rechnung 4711", "Zahlungserinnerung\n\nGuten Tag, anbei senden wir Ihnen die Rechnung noch einmal als Kopie."),
    ("Ihre Rechnung 4711", "Guten Tag, anbei erhalten Sie unsere Mahnung und eine Kopie der Rechnung."),
    ("Your invoice INV-7", "Dear customer, invoice INV-7 is now 14 days overdue. Please find a copy attached."),
])
def test_invoice_copy_in_a_reminder_mail_is_only_suggested(tmp_path, betreff, text):
    gesendet = []
    belege = run(_ctx(tmp_path, _mail(("Rechnung_4711.pdf", rechnung_pdf()), subject=betreff, text=text), gesendet=gesendet)).belege
    assert [(b.status, b.detail, b.selected) for b in belege] == [(m.VORSCHLAG, KOPIE, False)] and gesendet == []
    assert belege[0].inhalt_unklar                                                    # Rückfrage vor dem Senden


def test_invoice_copy_beside_a_reminder_pdf_is_only_suggested(tmp_path):
    for anhaenge in ([("a.pdf", MAHN_PDF), ("b.pdf", rechnung_pdf())], [("b.pdf", rechnung_pdf()), ("a.pdf", MAHN_PDF)]):
        gesendet = []
        belege = run(_ctx(tmp_path, _mail(*anhaenge), gesendet=gesendet)).belege
        assert {b.source_name: (b.status, b.detail) for b in belege} == {
            "a.pdf": (m.BEIGABE, MAHNUNG), "b.pdf": (m.VORSCHLAG, KOPIE)} and gesendet == []


def test_xml_and_zugferd_in_a_reminder_mail_are_not_sent(tmp_path):
    gesendet = []
    raw = build_mail(subject="Mahnung", text=NEUTRAL, attachments=[("daten.xml", cii_xml(), "application/xml")])
    zug = build_mail(subject="Mahnung", text=NEUTRAL, attachments=[("z.pdf", zugferd_pdf(), PDF_T)])
    belege = run(_ctx(tmp_path, raw, zug, gesendet=gesendet,
                      erechnung={m.DEFAULT_FIRMA_ID: "eingang@rechnung.example.invalid"})).belege
    assert [(b.kind, b.status) for b in belege] == [("xml", m.VORSCHLAG), ("anhang", m.VORSCHLAG)] and gesendet == []


@pytest.mark.parametrize("betreff, text", [
    ("Ihre Rechnung 4711", NEUTRAL), ("Ihre Rechnung 4711", "Anbei Ihre Rechnung, fällig am 15.12.2026, zahlbar ohne Abzug."),
    ("Rechnung 4711, zahlbar bis 15.12.2026", NEUTRAL), ("Your invoice INV-7 is due on December 15", NEUTRAL),
    ("Ihre Rechnung 4711", "Anbei Ihre Rechnung. Bei Verzug berechnen wir ab der zweiten Mahnung eine Mahngebühr von 5,00 EUR."),
    ("Ihre Rechnung 4711", "Anbei Ihre Rechnung. Bitte begleichen Sie den offenen Betrag von 119,00 EUR bis zum 15.12.2026."),
    ("Ihre Rechnung 4711", "Anbei Ihre Rechnung. Sie kommen nach 30 Tagen auch ohne Mahnung in Verzug. Vielen Dank."),
    ("Muster-Abmahnungshandbuch: Ihre Rechnung", NEUTRAL),
    ("Your invoice INV-7", "Please find your invoice attached. If payment is overdue, we may charge a late fee of 5 EUR."),
])
def test_normal_invoice_mail_is_still_sent(tmp_path, betreff, text):
    beleg, = collect(_ctx(tmp_path, _mail(("Rechnung.pdf", rechnung_pdf()), subject=betreff, text=text)))
    assert (beleg.status, beleg.detail) == (m.NEU, "")


# ---------- Mailtext ----------
@pytest.mark.parametrize("betreff, zeilen, status, grund", [
    ("Mahnung", OFFEN, m.BEIGABE, MAHNUNG), ("Zahlungserinnerung zu Rechnung 4711", OFFEN, m.BEIGABE, MAHNUNG),
    ("Ihre Rechnung 4711", ["Rechnung"] + OFFEN + ["Die Rechnung ist seit 14 Tagen überfällig."], m.BEIGABE, MAHNUNG),
    ("Your invoice is overdue", EN, m.BEIGABE, MAHNUNG),
    ("Kontoauszug Dezember", OFFEN, m.BEIGABE, "Kontoauszug – keine Rechnung"),
    ("Zahlungsavis zu Rechnung 4711", OFFEN, m.BEIGABE, "Zahlungsavis – keine Rechnung"),
    ("Ihre Rechnung 4711", ["Rechnung"] + OFFEN + ["Zahlbar bis 15.12.2026, danach auch ohne Mahnung in Verzug."], m.NEU, ""),
])
def test_mail_text(tmp_path, betreff, zeilen, status, grund):
    html = "".join(f"<p>{z}</p>" for z in zeilen)
    beleg, = collect(_ctx(tmp_path, build_mail(subject=betreff, text=NEUTRAL, html=html)))
    assert (beleg.kind, beleg.status, beleg.detail) == ("mailtext", status, grund)


def test_mail_text_beside_a_reminder_pdf_is_never_sent(tmp_path):
    html = "".join(f"<p>{z}</p>" for z in ["Rechnung"] + OFFEN)
    belege = collect(_ctx(tmp_path, _mail(("a.pdf", MAHN_PDF), html=html)))
    assert [(b.kind, b.status) for b in belege] == [("anhang", m.BEIGABE), ("mailtext", m.VORSCHLAG)]


# ---------- Eigene Listen, Sperren, „Doch senden“ ----------
def _nur(begriff):
    return m.ListenEintrag(begriff, m.LISTE_VORSCHLAG)


@pytest.mark.parametrize("titel, begriff", [("2. Mahnung", "Mahnung"), ("Zahlungserinnerung", "Mahnung"),
                                            ("Zahlungserinnerung", "Zahlungserinnerung"), ("Kontoauszug", "Kontoauszug")])
def test_own_suggest_entry_brings_it_back_as_a_suggestion_only(tmp_path, titel, begriff):
    gesendet = []
    ctx = _ctx(tmp_path, _mail(("Dokument1.pdf", rechnung("M-5", titel))), gesendet=gesendet, listen=[_nur(begriff)])
    beleg = run(ctx).belege[0]
    assert beleg.status == m.VORSCHLAG and not beleg.selected and beleg.inhalt_unklar and gesendet == []
    assert beleg.detail.startswith(f"„{begriff}“ steht auf Ihrer Liste „Nur vorschlagen“; ")


def test_own_never_entry_still_wins_for_the_invoice_copy(tmp_path):
    raw = _mail(("Sammelblatt.pdf", rechnung_pdf()), subject="Mahnung")
    beleg = collect(_ctx(tmp_path, raw, listen=[m.ListenEintrag("Sammelblatt", m.LISTE_NIE)]))[0]
    assert (beleg.status, beleg.detail) == (m.BEIGABE, "„Sammelblatt“ steht auf Ihrer Liste „Nie senden“")


def test_datev_lock_and_authenticity_are_unchanged(tmp_path):
    datev = _mail(("a.pdf", MAHN_PDF), sender="DATEV <noreply@datev.de>")                            # leak-gate: ok
    assert [b.status for b in collect(_ctx(tmp_path, datev, listen=[_nur("Mahnung")]))] == [m.DATEV]
    falsch = collect(_ctx(tmp_path, _mail(("r.pdf", rechnung_pdf()), subject="Mahnung", auth="fail")))[0]
    assert falsch.status == m.VORSCHLAG and falsch.unbestaetigt and falsch.detail.startswith(f"{KOPIE}; ")


def test_send_anyway_asks_first(qapp, tmp_path, monkeypatch):
    gesendet, gefragt, antwort = [], [], [False]
    ctx = _ctx(tmp_path, _mail(("a.pdf", MAHN_PDF), ("r.pdf", rechnung_pdf())), gesendet=gesendet)
    dialog = DryRunDialog(collect(ctx), ctx.conf)
    monkeypatch.setattr(dry_run, "frage_nicht_gesendet", lambda parent, anzahl: True)
    monkeypatch.setattr(dry_run, "frage_inhalt", lambda parent, b: gefragt.append(b.id) or antwort[0])
    beleg = dialog.belege[0]
    assert beleg.status == m.BEIGABE and dialog.art_hints(0)["doch_senden"] is None
    dialog.send_anyway_row(0)
    assert beleg.status == m.VORSCHLAG and beleg.selected and ctx.conf.listen == []
    assert beleg.detail == f"Beigabe, einmalig zum Senden ausgewählt: {MAHNUNG}"
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted and gesendet == []                          # „Nein“
    beleg.selected, antwort[0] = True, True
    dialog.accept()
    assert gefragt == [beleg.id] * 2
    send_selected(ctx, dialog.selected_belege())
    assert gesendet == [MAHN_PDF]


def test_release_in_the_preview_turns_reminders_into_suggestions(qapp, tmp_path):
    ctx = _ctx(tmp_path, _mail(("a.pdf", rechnung("M-5", "Zahlungserinnerung")), ("b.pdf", MAHN_PDF)))
    dialog = DryRunDialog(collect(ctx), ctx.conf)
    dialog.release_word_row(0)
    assert ctx.conf.listen == [_nur("Mahnung")]
    assert [b.status for b in collect(ctx)][:2] == [m.VORSCHLAG, m.VORSCHLAG]


def test_patterns_stay_fast():
    start = time.monotonic()
    for zeichen in ("mahnung ", "überfällig ", "seit ", "ist ", "is ", "erinnern ", "zahlung ", "zahlungsfrist ", "overdue ",
                    "keine ", "offener betrag ", "faktura po ", "1 ", ". ", "a", "received "):
        belegart.einordnen("Rechnung\n" + zeichen * 30_000, zeichen * 300)
        belegart.einordnen_mail(zeichen * 30_000, zeichen * 300)
        belegart.mahnungsmail(zeichen * 30_000, zeichen * 300)
    assert time.monotonic() - start < 20
