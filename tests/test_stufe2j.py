"""Stufe 2j: DATEV-Sperre, Protokoll aus dem Fenster, Warnung Zieladresse, Firmenkachel, gespeicherte Adressen,
Probelauf-Tabelle.

Nur erfundene Daten (Upload-Adressen als erfundene UUIDs), kein Netz, kein echter Schlüsselspeicher.
"""

from __future__ import annotations

import logging

import pytest

from belegbot import config as cfg
from belegbot import models as m
from belegbot.erkennung import HeaderInfo
from belegbot.mail.smtp_send import SendResult
from belegbot.pipeline import collect, run, send_selected
from tests.conftest import TARGET, fetch_from, make_context, make_profile
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung_pdf

PDF = rechnung_pdf()
# Absender wie bei DATEV-Mitteilungen; alles erfunden, nur die Domain datev.de ist öffentlich bekannt
DUO = "DATEV Unternehmen online <noreply@datev.de>"         # leak-gate: ok
DUO_FEHLER = "DATEV <noreply@service.datev.de>"             # leak-gate: ok
DATEV_NOREPLY = "noreply@datev.de"                          # leak-gate: ok
DATEV_BOUNCE = "<bounce@mail.datev.de>"                     # leak-gate: ok
AEHNLICH = "Shop <rechnung@notdatev.de>"                    # leak-gate: ok (erfunden, Gegenprobe)
UPLOAD = "c3d4e5f6-0000-4000-8000-000000000003@uploadmail.datev.de"     # leak-gate: ok (erfundene UUID)
UPLOAD_GEKUERZT = "c3d4e5f6-…003@uploadmail.datev.de"                    # leak-gate: ok (erfunden, gekürzt)
DATEV_TEXT = "DATEV-Mitteilung – wird nie gesendet"


def _duo_mail(sender: str = DUO, subject: str = "Ihre Rechnung wurde in DATEV Unternehmen online hochgeladen",
              to: str = "", extra: dict | None = None) -> bytes:
    raw = build_mail(sender=sender, subject=subject, attachments=[("rechnung.pdf", PDF, "application/pdf")])
    if to:
        raw = raw.replace(b"To: kunde@example.com", f"To: {to}".encode())
    for name, value in (extra or {}).items():
        raw = f"{name}: {value}\n".encode() + raw
    return raw


def _run_mail(tmp_path, raw: bytes, profile=None):
    sent = []
    profile = profile or make_profile(sender_filter="", subject_filter="", dkim_pflicht=False)
    ctx = make_context(tmp_path, profiles=[profile], fetch=fetch_from({"acc-1": [raw]}))
    ctx.send = lambda *a: sent.append(a) or SendResult("gesendet", 250, "")
    return run(ctx).belege, sent


# ---------- 1 DATEV-Sperre ----------

@pytest.mark.parametrize("raw", [
    _duo_mail(),                                                                    # DUo-Bestätigung
    _duo_mail(sender=DUO_FEHLER,                                                   # DUo-Fehlermeldung (Subdomain)
              subject="Rechnung konnte nicht verarbeitet werden"),
    _duo_mail(sender="Shop <rechnung@shop.example.com>", extra={"Reply-To": DATEV_NOREPLY}),
    _duo_mail(sender="Shop <rechnung@shop.example.com>", extra={"Return-Path": DATEV_BOUNCE}),
    _duo_mail(sender="Shop <rechnung@shop.example.com>",
              extra={"DKIM-Signature": "v=1; a=rsa-sha256; d=datev.de; s=sel; b=abc"}),
    _duo_mail(sender="Shop <rechnung@shop.example.com>", to=TARGET),               # an die eigene Zieladresse
    _duo_mail(sender=f"Weiterleitung <{TARGET}>"),                                  # von der eigenen Zieladresse
], ids=["duo-bestaetigung", "duo-fehlermeldung", "reply-to", "return-path", "dkim", "an-ziel", "von-ziel"])
def test_datev_mail_is_never_sent_and_shown_grey(tmp_path, raw):
    belege, sent = _run_mail(tmp_path, raw)
    assert sent == []
    assert [b.status for b in belege] == [m.DATEV]
    assert not belege[0].sendable and not belege[0].selected
    assert m.STATUS_KURZ[m.DATEV] == "DATEV-Mitteilung"
    assert belege[0].detail == DATEV_TEXT


def test_datev_lookalike_domain_is_not_blocked(tmp_path):
    # Seit 2d-1 geht nichts ohne bestandene Echtheitsprüfung hinaus: Profil mit Domain und passendem Prüfergebnis
    domain = AEHNLICH.rsplit("@", 1)[1].rstrip(">")
    profil = make_profile(sender_filter=domain, subject_filter="")
    belege, sent = _run_mail(tmp_path, _duo_mail(sender=AEHNLICH), profile=profil)
    assert [b.status for b in belege] == [m.GESENDET] and len(sent) == 1   # Gegenprobe: nur datev.de und Subdomains


def test_profile_for_datev_does_not_lift_the_block(tmp_path):
    profile = make_profile(sender_filter="datev.de", subject_filter="", dkim_pflicht=False)
    belege, sent = _run_mail(tmp_path, _duo_mail(), profile=profile)
    assert sent == [] and [b.status for b in belege] == [m.DATEV]


def test_datev_suggestion_is_marked_not_proposed(tmp_path):
    headers = [HeaderInfo(sender=DUO, subject="Neue Rechnung hochgeladen", date="2026-12-14",
                          message_id_hash="duo1"),
               HeaderInfo(sender="Shop <info@shop.example.com>", subject="Ihre Rechnung", date="2026-12-14",
                          message_id_hash="shop1")]
    ctx = make_context(tmp_path, fetch=fetch_from({}), suggestions=lambda *a, **k: headers)
    by_mid = {b.message_id_hash: b for b in collect(ctx)}
    assert by_mid["duo1"].status == m.DATEV and by_mid["duo1"].detail == DATEV_TEXT
    assert by_mid["shop1"].status == m.VORSCHLAG


def test_send_refuses_datev_sender_even_if_marked_sendable(tmp_path):
    sent = []
    ctx = make_context(tmp_path)
    ctx.send = lambda *a: sent.append(a) or SendResult("gesendet", 250, "")
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(PDF)
    beleg = m.Beleg(id="b1", account_id="acc-1", profile_id="p", profile_name="p", belegtyp_id=m.DEFAULT_BELEGTYP_ID,
                    sender=DUO, subject="Hochgeladen", date="2026-12-14", message_id_hash="h", content_hash="c",
                    kind="anhang", filename="x.pdf", path=str(pdf), key="pdf:c", firma_id=m.DEFAULT_FIRMA_ID)
    send_selected(ctx, [beleg])
    assert sent == [] and beleg.status == m.DATEV


def _datev_row():
    from tests.test_ui_accessibility import _beleg
    beleg = _beleg(1, status=m.DATEV, path="", detail=DATEV_TEXT)
    beleg.sender = DUO
    return beleg


def test_learn_in_probelauf_refused_for_datev_with_message(qapp):
    from belegbot.ui.dry_run import DryRunDialog
    shown = []
    dialog = DryRunDialog([_datev_row()], m.Config(), profile_editor=lambda p: pytest.fail("kein Profil für DATEV"),
                          meldung=shown.append)
    assert dialog.row_hints(0)["anlernen"].startswith("Mitteilungen von DATEV")
    dialog.learn_row(0)
    assert dialog.new_profiles == [] and len(shown) == 1 and "Schleife" in shown[0]
    dialog.close()


def test_learn_in_sender_overview_refused_for_datev(qapp):
    from belegbot.ui.erkennung_dialogs import SenderOverviewDialog
    shown = []
    headers = [HeaderInfo(sender=DUO, subject="Rechnung hochgeladen", date="2026-12-14")]
    dialog = SenderOverviewDialog(m.MailAccount(id="acc-1", name="Muster"), ["rechnung"], lambda days: headers,
                                  lambda p: pytest.fail("kein Profil für DATEV"), run_async=False, meldung=shown.append)
    dialog.load()
    dialog.learn_row(0)
    assert dialog.new_profiles == [] and len(shown) == 1 and "Schleife" in shown[0]
    dialog.close()


def test_profile_dialog_refuses_datev_sender(qapp):
    from belegbot.ui.dialogs import ProfileDialog
    dialog = ProfileDialog([m.MailAccount(id="acc-1", name="Muster")], m.Config().belegtypen)
    dialog.inp_sender.setText("shop.example.com, mail.datev.de")
    dialog.accept()
    assert dialog.result() != 1 and "Schleife" in dialog.lbl_error.text()
    dialog.inp_sender.setText("shop.example.com")
    dialog.accept()
    assert dialog.result() == 1


# ---------- 2 Protokoll aus dem Fenster ----------

def test_run_from_window_writes_lines_to_log_file(qapp, tmp_path):
    """Abruf über „Jetzt senden“ (offscreen) schreibt Zeilen in belegbot.log (Datenordner des Tests)."""
    from belegbot.__main__ import _setup_logging
    from tests.test_einstellungen_firma import _config, _mandant

    def factory(log, should_stop):          # wie MandantWindow._default_context: Zeilen gehen an „log“
        ctx = make_context(tmp_path, fetch=fetch_from({}), ledger_path=tmp_path / "l.json")
        ctx.log, ctx.should_stop = log, should_stop
        return ctx
    root = logging.getLogger()
    alt_handlers, alt_level = root.handlers[:], root.level
    root.handlers = []                         # wie im Programm: vor dem Start kein Handler (pytest hängt eigene an)
    try:
        _setup_logging()
        win = _mandant(_config(tmp_path), context_factory=factory)
        assert win.start_run()
        for _ in range(4):
            win.worker.wait(10000)
            qapp.processEvents()
        for handler in root.handlers:
            handler.flush()
        text = cfg.log_file().read_text(encoding="utf-8")
        win.close()
    finally:
        for handler in root.handlers:
            handler.close()
        root.handlers, root.level = alt_handlers, alt_level
    assert "Postfach „Testpostfach acc-1“ wird gelesen" in text      # Zeile des Laufs (bis 0.8.1 nur im Fenster)
    assert "Abruf gestartet (Jetzt senden)" in text and "Abruf beendet (Jetzt senden)" in text


@pytest.mark.parametrize("nur_tray, wo", [(True, "Infobereich"), (False, "Fenster")])
def test_start_writes_log_line(caplog, nur_tray, wo):
    from belegbot.ui import mandant
    caplog.set_level(logging.INFO)
    mandant.protokolliere_start(nur_tray)
    assert f"BelegBot {cfg.VERSION} gestartet ({wo})" in caplog.text

# ---------- 3 Warnung bei falscher Zieladresse ----------



def _firma_dialog(qapp, masked=None, **kw):
    from belegbot.ui.dialogs import FirmaDialog
    conf = m.Config()
    return FirmaDialog(conf.firmen[0], conf.belegtypen, [], masked or {}, **kw)


def test_target_warning_shown_and_must_be_confirmed(qapp):
    from belegbot.belegtyp import WARNUNG_ZIEL
    antworten = []
    dialog = _firma_dialog(qapp, bestaetigen_ziel=lambda: antworten.append(1) or False)
    dialog.show()
    edit = dialog.target_inputs[m.DEFAULT_BELEGTYP_ID]
    warnung = dialog.target_warnungen[m.DEFAULT_BELEGTYP_ID]
    edit.setText(TARGET)                                   # example.invalid: keine Upload-Mail-Adresse
    assert warnung.isVisible() and WARNUNG_ZIEL in warnung.text()
    assert WARNUNG_ZIEL == ("Das ist keine DATEV-Upload-Mail-Adresse. Bitte die Adresse aus DATEV Unternehmen "
                            "online, Belegtyp → Zieladresse, kopieren.")
    dialog.accept()
    assert antworten == [1] and dialog.result() != 1 and WARNUNG_ZIEL in dialog.lbl_error.text()
    dialog.bestaetigen_ziel = lambda: True                 # bewusst bestätigt: kein Verbot (Testumgebungen)
    dialog.accept()
    assert dialog.result() == 1
    dialog.close()


def test_upload_address_needs_no_confirmation(qapp):
    dialog = _firma_dialog(qapp, bestaetigen_ziel=lambda: pytest.fail("keine Rückfrage bei Upload-Mail-Adresse"))
    dialog.show()
    dialog.target_inputs[m.DEFAULT_BELEGTYP_ID].setText(UPLOAD)
    assert not dialog.target_warnungen[m.DEFAULT_BELEGTYP_ID].isVisible()
    dialog.accept()
    assert dialog.result() == 1
    dialog.close()


@pytest.mark.echte_zielfrage
def test_target_question_buttons(qapp):
    from belegbot.ui.dialogs import zieladresse_box
    box = zieladresse_box()
    assert box.btn_ja.text() == "&Trotzdem speichern" and box.defaultButton().text() == "&Zurück"
    box.close()


# ---------- 4 Firmenkachel und Kennwort ----------

def _kachel(win, art):
    from PySide6.QtWidgets import QLabel
    return win.findChild(QLabel, f"mandant_{art}_{m.DEFAULT_FIRMA_ID}")


def test_kurzzeile_names_active_belegtypen_and_missing_target(qapp, tmp_path):
    from belegbot import secret_store
    from belegbot.store import load_config, save_config
    from belegbot.ui.mandant import kurzzeile
    from tests.test_einstellungen_firma import _config, _mandant
    path = _config(tmp_path)
    win = _mandant(path)
    assert _kachel(win, "kurzzeile").text() == "Ab 01.01.2026 · Eingang an DATEV"
    assert _kachel(win, "ziel_hinweis") is not None            # Testadresse ist keine Upload-Mail-Adresse
    conf = load_config(path)
    conf.belegtypen[1].active = True
    save_config(conf, path)
    store = secret_store.SecretStore()
    assert kurzzeile(conf, conf.firmen[0], store) == "Ab 01.01.2026 · Eingang an DATEV · Ausgang: keine Adresse"
    secret_store.set_target_address(m.DEFAULT_FIRMA_ID, m.DEFAULT_BELEGTYP_ID, UPLOAD)
    secret_store.set_target_address(m.DEFAULT_FIRMA_ID, "rechnungsausgang", UPLOAD.replace("c3", "d4"))
    assert kurzzeile(conf, conf.firmen[0], store) == "Ab 01.01.2026 · Eingang und Ausgang an DATEV"
    from belegbot.ui.mandant import fremde_zieladresse
    assert not fremde_zieladresse(conf, conf.firmen[0], store)          # nur Upload-Mail-Adressen: kein Hinweis
    win.close()


def test_bearbeiten_opens_firma_dialog_without_password(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog
    from belegbot.store import load_config
    from belegbot.ui.dialogs import FirmaDialog
    from belegbot.ui.mandant import KennwortDialog
    from tests.test_einstellungen_firma import RICHTIG, _config, _mandant
    path = _config(tmp_path, schutz=RICHTIG)
    monkeypatch.setattr(KennwortDialog, "exec", lambda self: pytest.fail("Bearbeiten ohne Kennwort"))
    gesehen = []

    def ausfuellen(self):
        gesehen.append([b.text() for b in self.findChildren(QPushButton)])
        self.inp_name.setText("Alpha GmbH & Co. KG")
        self.accept()
        return self.result()
    from PySide6.QtWidgets import QPushButton
    monkeypatch.setattr(FirmaDialog, "exec", ausfuellen)
    win = _mandant(path)
    assert _kachel(win, "bearbeiten").accessibleName() == "Bearbeiten"
    win.firma_bearbeiten(m.DEFAULT_FIRMA_ID)
    assert load_config(path).firmen[0].name == "Alpha GmbH & Co. KG"
    assert QDialog.DialogCode.Accepted
    assert not any("löschen" in t.lower() or "postfach" in t.lower() for t in gesehen[0])   # nichts Technisches
    win.close()


def test_postfach_und_firma_loeschen_bleiben_hinter_kennwort(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMainWindow
    from belegbot.ui.mandant import KennwortDialog
    from tests.test_einstellungen_firma import RICHTIG, _config, _enter, _mandant
    opened, asked = [], []
    win = _mandant(_config(tmp_path, schutz=RICHTIG), setup_factory=lambda: opened.append(1) or QMainWindow(),
                   assistent_factory=lambda: pytest.fail("kein Assistent"))
    monkeypatch.setattr(KennwortDialog, "exec", _enter("falsch", asked))
    win.btn_settings.click()                      # Einstellungen: Postfächer, Firma löschen, Betrieb, Ausnahmeliste
    win.add_firma()                               # weitere Firma legt auch ein Postfach an
    assert asked == ["falsch", "falsch"] and opened == []
    monkeypatch.setattr(KennwortDialog, "exec", _enter(RICHTIG, asked))
    win.btn_settings.click()
    assert opened == [1]
    win.setup_window.close()
    qapp.processEvents()
    win.close()


# ---------- 5 Gespeicherte Adressen sichtbar, nur gekürzt ----------

def test_saved_address_line_with_change_button(qapp):
    from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton
    from belegbot.util import mask_address
    masked = mask_address(UPLOAD)
    dialog = _firma_dialog(qapp, masked={m.DEFAULT_BELEGTYP_ID: masked})
    dialog.show()
    oid = f"firma_target_input_{m.DEFAULT_BELEGTYP_ID}"
    gespeichert = dialog.findChild(QLabel, f"{oid}_gespeichert")
    aendern = dialog.findChild(QPushButton, f"{oid}_aendern")
    edit = dialog.target_inputs[m.DEFAULT_BELEGTYP_ID]
    assert gespeichert.text() == f"✓ Gespeichert: {UPLOAD_GEKUERZT}" and aendern.text() == "Ändern"
    assert not edit.isVisible()
    ausgang = dialog.target_inputs["rechnungsausgang"]      # ohne gespeicherte Adresse: gleich das Eingabefeld
    assert ausgang.isVisible() and dialog.findChild(QPushButton, "firma_target_input_rechnungsausgang_aendern") is None
    aendern.click()
    assert edit.isVisible() and edit.text() == "" and not gespeichert.isVisible()
    texte = [w.text() for w in dialog.findChildren(QLabel)] + [w.placeholderText() for w in dialog.findChildren(QLineEdit)]
    assert not any(UPLOAD in t for t in texte)              # nie die volle Adresse
    dialog.accept()                                         # leer gelassen = unverändert
    assert dialog.result() == 1 and dialog.targets() == {}
    dialog.close()


def test_log_lines_mask_addresses(caplog):
    from belegbot.ui.worker import PipelineWorker
    caplog.set_level(logging.INFO)
    PipelineWorker(lambda log, stop: None, "run")._zeile(f"Rückläufer an {UPLOAD}")
    assert UPLOAD not in caplog.text and UPLOAD_GEKUERZT in caplog.text


# ---------- 6 Probelauf-Tabelle ----------

def _probelauf(qapp, belege, conf=None, **kw):
    from belegbot.ui.dry_run import DryRunDialog
    dialog = DryRunDialog(belege, conf or m.Config(), **kw)
    dialog.show()
    qapp.processEvents()
    return dialog


def test_status_column_short_with_tooltip_and_detail_line(qapp):
    from tests.test_ui_accessibility import _beleg
    belege = [_beleg(1), _beleg(2, status=m.VORSCHLAG, detail="rechnungsähnlich, aber kein Profil"),
              _beleg(3, status=m.AUSGESCHLOSSEN), _beleg(4, status=m.GESENDET), _datev_row(),
              _beleg(6, status=m.FEHLER, detail="PDF nicht lesbar")]
    belege[1].sender = "Ein sehr langer Absendername für eine Prüfung <rechnungen-versand@sehr-lange-domain.example.com>"
    dialog = _probelauf(qapp, belege)
    assert [dialog.table.item(r, 1).text() for r in range(6)] == ["Neu", "Vorschlag", "Ausnahme", "Gesendet",
                                                                  "DATEV-Mitteilung", "Fehler"]
    assert dialog.table.item(1, 1).toolTip() == "Vorschlag – wird nicht automatisch gesendet (rechnungsähnlich, aber kein Profil)"
    assert dialog.table.item(1, 3).toolTip() == belege[1].sender
    dialog.table.setCurrentCell(4, 1)
    assert dialog.lbl_erklaerung.text() == "DATEV-Mitteilung – wird nie gesendet."        # ohne Doppelung (2k)
    from belegbot.ui import theme
    assert dialog.table.item(4, 3).foreground().color().name().upper() == theme.farben()["leise"]   # grau
    dialog.resize(1100, 600)                                            # vorgesehene Größe (fenstergroesse)
    qapp.processEvents()
    t = dialog.table                                                    # Absender ganz sichtbar, ohne Querscrollen
    assert not t.wordWrap()                                             # einzeilig: kein „Shop …“ nach Umbruch
    assert t.horizontalScrollBar().value() == 0 and t.columnViewportPosition(3) + t.columnWidth(3) <= t.viewport().width()
    dialog.close()


def test_von_der_ausnahmeliste_nehmen(qapp, tmp_path):
    from PySide6.QtWidgets import QPushButton
    from belegbot.ui.setup_window import SetupWindow
    from tests.test_ui_accessibility import _beleg
    belege = [_beleg(1), _beleg(2, status=m.AUSGESCHLOSSEN)]
    conf = m.Config(exclusions=[m.ExclusionEntry(key="pdf:c2", label="2026-12-03 Shop – Rechnung 2", added="2026-12-14"),
                                m.ExclusionEntry(key="pdf:c9", label="anderer Beleg", added="2026-12-14")])
    dialog = _probelauf(qapp, belege, conf)
    knopf = dialog.findChild(QPushButton, "dry_run_unexclude_button")
    assert knopf.isVisible() and knopf.text() == "Von der Ausnahmeliste n&ehmen"
    dialog.table.setCurrentCell(0, 1)
    assert not knopf.isEnabled()                                        # Zeile „Neu“: nichts aufzuheben
    dialog.table.setCurrentCell(1, 1)
    assert knopf.isEnabled() and "aufheben" in [a.data() for a in dialog.build_menu(1).actions()]
    knopf.click()
    assert "pdf:c2" in dialog.removed_exclusions and belege[1].status == m.VORSCHLAG
    assert dialog.table.item(1, 1).text() == "Vorschlag" and "nächsten Abruf" in dialog.lbl_erklaerung.text()
    SetupWindow._apply_learned(_Speicher(conf), [], [], dialog.removed_exclusions)
    assert [e.key for e in conf.exclusions] == ["pdf:c9"]                # nur dieser Eintrag gelöscht
    dialog.close()


class _Speicher:
    """Minimaler Ersatz für SetupWindow in _apply_learned (speichern ohne Datei)."""
    def __init__(self, conf):
        self.conf = conf

    def save(self):
        pass

    def refresh_all(self):
        pass

    def statusBar(self):
        from PySide6.QtWidgets import QStatusBar
        return QStatusBar()
