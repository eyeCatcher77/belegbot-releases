"""Stufe 2k: Neueinrichtung ohne Stolpersteine. Nur erfundene Daten, Attrappen statt Netz und Windows-Speicher."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog

from belegbot import config as cfg
from belegbot import einrichtung, secret_store
from belegbot import models as m
from belegbot.mail.smtp_send import SendResult
from belegbot.secret_store import SecretStore
from belegbot.store import load_config, save_config
from belegbot.ui.dry_run import DryRunDialog
from tests.conftest import TARGET, fetch_from, make_context
from tests.mailservers import build_mail
from tests.test_assistent import _detect, _drain, _wizard

ROOT = Path(__file__).resolve().parents[1]
DUO = "DATEV Unternehmen online <noreply@datev.de>"         # leak-gate: ok


def _kopie(modul: str):
    """Frische Kopie eines Moduls ohne die Attrappen aus conftest (dort sind _get/_set bzw. _run ersetzt)."""
    pfad = ROOT / "belegbot" / f"{modul}.py"
    spec = importlib.util.spec_from_file_location(f"_kopie_{modul}", pfad)
    kopie = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kopie)
    return kopie


def _factory(tmp_path, mails, sent):
    def factory(log, should_stop):
        ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": mails}), ledger_path=tmp_path / "l.json",
                           first_run_done=False)
        ctx.send = lambda *a: sent.append(a) or SendResult("gesendet", 250, "")
        return ctx
    return factory


# ---------- Fehler 1: Weiter und Zurück gehen genau einen Schritt ----------

def _ausfuellen(qapp, wiz, vorhanden: bool) -> None:
    """Pflichtangaben des aktuellen Schritts, damit „Weiter“ frei ist."""
    if wiz.name == "willkommen":
        wiz.ck_haftung.setChecked(True)
    elif wiz.name == "kennwort":
        wiz.rb_ohne.setChecked(True)
    elif wiz.name == "firma":
        wiz.inp_firma.setText("Muster GmbH")
    elif wiz.name == "postfach" and not wiz.btn_next.isEnabled():
        wiz.ck_betrieblich.setChecked(True)
        wiz.inp_email.setText("postfach@example.com")
        wiz.inp_pass.setText("erfundenes-app-passwort")
        wiz.test_postfach()
    elif wiz.name == "ziel" and not vorhanden:
        wiz.target_inputs[m.DEFAULT_BELEGTYP_ID].setText(TARGET)
    elif wiz.name == "probelauf" and not wiz.btn_next.isEnabled():
        wiz.btn_probelauf.click()
        _drain(qapp, wiz)


@pytest.mark.parametrize("vorhanden", [False, True], ids=["ohne_eintrag", "mit_zieladresse_im_speicher"])
def test_weiter_und_zurueck_gehen_je_genau_einen_schritt(qapp, tmp_path, monkeypatch, vorhanden):
    _detect(monkeypatch)
    wiz = _wizard(tmp_path, context_factory=_factory(tmp_path, [], []))
    if vorhanden:                       # Alt-Eintrag im (Fake-)Anmeldeinformationsspeicher für genau diese Firma
        secret_store.set_target_address(wiz.firma.id, m.DEFAULT_BELEGTYP_ID, TARGET)
    vor = [wiz.name]
    for _ in range(len(einrichtung.SCHRITTE) - 1):
        _ausfuellen(qapp, wiz, vorhanden)
        wiz.next()
        vor.append(wiz.name)
    assert vor == einrichtung.SCHRITTE
    zurueck = [wiz.name]
    for _ in range(len(einrichtung.SCHRITTE) - 1):
        wiz.back()
        zurueck.append(wiz.name)
    assert zurueck == list(reversed(einrichtung.SCHRITTE))
    wiz.close()


def test_vorhandene_zieladresse_erscheint_als_gespeichert_mit_aendern(qapp, tmp_path, monkeypatch):
    _detect(monkeypatch)
    wiz = _wizard(tmp_path)
    secret_store.set_target_address(wiz.firma.id, m.DEFAULT_BELEGTYP_ID, TARGET)
    for _ in range(4):
        _ausfuellen(qapp, wiz, True)
        wiz.next()
    assert wiz.name == "ziel" and wiz.btn_next.isEnabled()
    zeile = wiz.ziel_gespeichert[m.DEFAULT_BELEGTYP_ID]
    assert not zeile.isHidden() and zeile.text().startswith("✓ Gespeichert: ")
    assert TARGET not in zeile.text()                                       # gekürzt, nie die ganze Adresse
    edit = wiz.target_inputs[m.DEFAULT_BELEGTYP_ID]
    assert edit.isHidden()
    wiz.ziel_aendern[m.DEFAULT_BELEGTYP_ID].click()
    assert not edit.isHidden() and zeile.isHidden()
    wiz.close()


def test_erledigte_schritte_sind_in_der_liste_anklickbar(qapp, tmp_path, monkeypatch):
    _detect(monkeypatch)
    wiz = _wizard(tmp_path)
    for _ in range(3):
        _ausfuellen(qapp, wiz, False)
        wiz.next()
    assert wiz.name == "postfach"
    knoepfe = wiz.schritt_knoepfe
    assert [k.isEnabled() for k in knoepfe[:4]] == [True, True, True, False]     # aktueller Schritt: kein Sprung
    assert not any(k.isEnabled() for k in knoepfe[4:])
    wiz.springe(0)
    assert wiz.name == "willkommen"
    assert knoepfe[2].isEnabled() and knoepfe[3].isEnabled()   # erledigt bzw. erster offener: erreichbar
    wiz.springe(2)
    assert wiz.name == "firma"
    wiz.close()


def test_wiedereinstieg_ueberspringt_nur_den_start_alles_bleibt_erreichbar(qapp, tmp_path, monkeypatch):
    _detect(monkeypatch)
    wiz = _wizard(tmp_path)
    for _ in range(5):
        _ausfuellen(qapp, wiz, False)
        wiz.next()
    assert wiz.name == "absender"
    wiz.reject()
    again = _wizard(tmp_path)
    assert again.name == "absender"
    for name in reversed(einrichtung.SCHRITTE[:5]):
        again.back()
        assert again.name == name
    for name in einrichtung.SCHRITTE[1:6]:
        _ausfuellen(qapp, again, True)
        again.next()
        assert again.name == name                       # Postfach und Ziel: „✓ Gespeichert“ genügt
    again.close()


# ---------- Fehler 2: neue Einrichtung übernimmt keine alten Geheimnisse ----------

def test_neue_einrichtung_uebernimmt_keine_alten_eintraege(qapp, tmp_path, monkeypatch, isolated_home):
    _detect(monkeypatch)
    isolated_home["zieladresse:firma-1:rechnungseingang"] = TARGET          # Rest einer früheren Einrichtung
    isolated_home["zieladresse:firma-1:rechnungsausgang"] = TARGET
    conf = load_config(tmp_path / "gibt-es-nicht.json")
    assert conf.firmen[0].id != m.DEFAULT_FIRMA_ID
    assert not einrichtung.erledigt(conf, SecretStore())["ziel"]
    wiz = _wizard(tmp_path)
    assert wiz.firma.id != m.DEFAULT_FIRMA_ID
    for _ in range(4):
        _ausfuellen(qapp, wiz, False)
        wiz.next()
    assert wiz.name == "ziel" and not wiz.btn_next.isEnabled()
    assert all(z.isHidden() for z in wiz.ziel_gespeichert.values())
    wiz.close()


def test_kennungen_je_anlage_eindeutig_bestehende_bleiben(tmp_path):
    a, b = load_config(tmp_path / "a.json"), load_config(tmp_path / "b.json")
    assert a.firmen[0].id != b.firmen[0].id
    alt = m.Config()                                    # Einstellungsdatei aus 0.9.0 mit „firma-1“
    alt.firmen = [m.Firma(m.DEFAULT_FIRMA_ID, "Alt GmbH")]
    save_config(alt, tmp_path / "alt.json")
    assert load_config(tmp_path / "alt.json").firmen[0].id == m.DEFAULT_FIRMA_ID


class _FakeKeyring:
    class errors:
        class KeyringError(Exception):
            pass

        class PasswordDeleteError(KeyringError):
            pass

    def __init__(self):
        self.dienste = []
        self.daten = {}

    def get_password(self, dienst, key):
        self.dienste.append(dienst)
        return self.daten.get((dienst, key))

    def set_password(self, dienst, key, value):
        self.dienste.append(dienst)
        self.daten[(dienst, key)] = value

    def delete_password(self, dienst, key):
        self.dienste.append(dienst)
        self.daten.pop((dienst, key), None)


def test_testmodus_hat_eigenen_namensraum_im_anmeldeinformationsspeicher(tmp_path, monkeypatch):
    echt = _kopie("secret_store")
    fake = _FakeKeyring()
    monkeypatch.setattr(echt, "keyring", fake)
    monkeypatch.setattr(echt, "KEYRING_AVAILABLE", True)
    fake.daten[("BelegBot", "zieladresse:firma-1:rechnungseingang")] = TARGET     # echter Namensraum
    assert echt.get_target_address("firma-1", "rechnungseingang") is None
    assert echt.set_password("acc-x", "erfunden")
    assert fake.dienste and "BelegBot" not in fake.dienste
    assert all(d.startswith("BelegBot-test-") for d in fake.dienste)
    monkeypatch.setenv("BELEGBOT_HOME", str(tmp_path / "anderer"))
    assert cfg.keyring_service() not in fake.dienste                          # je Datenordner eigener Name
    monkeypatch.delenv("BELEGBOT_HOME")
    assert cfg.keyring_service() == "BelegBot"


def test_testmodus_fasst_echte_aufgabenplanung_nicht_an(tmp_path, monkeypatch):
    echt = _kopie("betrieb")
    monkeypatch.setattr(echt.subprocess, "run", lambda *a, **k: pytest.fail("echte Aufgabenplanung berührt"))
    assert not echt.is_enabled(echt._run)
    ok, _out = echt.enable(4, echt._run, command="pythonw -m belegbot --run")
    assert ok and echt.is_enabled(echt._run)
    assert (cfg.app_data_dir() / "aufgabe.json").is_file()
    assert echt.disable(echt._run)[0] and not echt.is_enabled(echt._run)


# ---------- Fehler 3: Probelauf ohne Sendbares ist abschließbar ----------

def test_probelauf_nur_datev_zeigt_fertig_statt_sackgasse(qapp):
    from tests.test_ui_accessibility import _beleg
    beleg = _beleg(1, status=m.DATEV, path="", detail="DATEV-Mitteilung – wird nie gesendet")
    beleg.sender = DUO
    dialog = DryRunDialog([beleg], m.Config(), first_run=True)
    assert dialog.btn_send.isEnabled() and dialog.btn_send.text().replace("&", "") == "Fertig"
    assert not dialog.lbl_leer.isHidden()
    assert dialog.lbl_leer.text() == "Noch keine Rechnungen gefunden – das ist bei einer neuen Einrichtung normal."
    dialog.close()


@pytest.mark.parametrize("first_run", [True, False])
def test_probelauf_ohne_haken_heisst_ohne_senden_bestaetigen(qapp, first_run):
    from tests.test_ui_accessibility import _beleg
    dialog = DryRunDialog([_beleg(1)], m.Config(), first_run=first_run)
    dialog._set_all(False)
    assert dialog.btn_send.isEnabled() and dialog.btn_send.text().replace("&", "") == "Ohne Senden bestätigen"
    assert dialog.lbl_leer.isHidden()
    dialog._set_all(True)
    assert dialog.btn_send.text().replace("&", "") == "Ausgewählte senden"
    dialog.close()


def _datev_beleg(i=1, status=m.DATEV):
    from tests.test_ui_accessibility import _beleg
    beleg = _beleg(i, status=status, path="", detail="DATEV-Mitteilung – wird nie gesendet")
    beleg.sender = DUO
    return beleg


# ---------- Punkt 5: DATEV-Zeilen konsequent ----------

def test_probelauf_datev_zeile_sperrt_alle_aktionen_sichtbar(qapp):
    from tests.test_ui_accessibility import _beleg
    conf = m.Config()
    datev = _datev_beleg()
    conf.exclusions = [m.ExclusionEntry(key=datev.key, label="erfunden", added="2026-12-14")]   # auf der Liste
    dialog = DryRunDialog([_beleg(2, status=m.AUSGESCHLOSSEN), datev], conf)
    dialog.table.setCurrentCell(1, 1)
    assert dialog.table.item(1, 1).text() == "DATEV-Mitteilung"
    gesperrt = [dialog.btn_preview, dialog.btn_learn, dialog.btn_never, dialog.btn_unexclude]
    assert all(not b.isHidden() and not b.isEnabled() for b in gesperrt)
    assert all(b.toolTip() for b in gesperrt)                                # Grund steht am Knopf
    assert dialog.lbl_erklaerung.text() == "DATEV-Mitteilung – wird nie gesendet."
    dialog.exclude_row(1)
    assert dialog.belege[1].status == m.DATEV and dialog.new_exclusions == []
    dialog.table.setCurrentCell(0, 1)
    assert dialog.btn_preview.isEnabled() and dialog.btn_unexclude.isEnabled()
    dialog.close()


def _uebersicht(qapp, schema="hell"):
    from belegbot.erkennung import HeaderInfo
    from belegbot.ui.erkennung_dialogs import SenderOverviewDialog
    from belegbot.ui.widgets import apply_style
    apply_style(qapp, schema)
    kopf = [HeaderInfo(sender=DUO, subject="Rechnung hochgeladen", date="2026-12-01"),
            HeaderInfo(sender="Upload <a1b2c3d4-0000-4000-8000-000000000009@uploadmail.datev.de>",  # leak-gate: ok
                       subject="Ihre Rechnung", date="2026-12-02"),
            HeaderInfo(sender="Shop <rechnung@shop.example.com>", subject="Ihre Rechnung 4711", date="2026-12-03"),
            HeaderInfo(sender="News <info@news.example.org>", subject="Neuigkeiten", date="2026-12-04")]
    dialog = SenderOverviewDialog(m.MailAccount(id="a", name="Test", email="t@example.com"), ["Rechnung"],
                                  lambda days: kopf, lambda p: p, run_async=False)
    dialog.load()
    return dialog


@pytest.mark.parametrize("schema", ["hell", "dunkel"])
def test_absender_uebersicht_datev_grau_nie_hervorgehoben_und_lesbar(qapp, schema):
    from belegbot.ui import theme
    from belegbot.ui.widgets import kontrast
    dialog = _uebersicht(qapp, schema)
    f = theme.farben(schema)
    zeilen = {dialog.groups[r].domain: r for r in range(len(dialog.groups))}
    for domain in ("datev.de", "uploadmail.datev.de"):                       # leak-gate: ok
        r = zeilen[domain]
        assert dialog.table.item(r, 2).text() == "DATEV-Mitteilung – wird nie gesendet"
        assert dialog.table.item(r, 0).foreground().color().name().upper() == f["leise"]
        assert dialog.table.item(r, 0).background().style() == Qt.BrushStyle.NoBrush        # nie hervorgehoben
    shop = zeilen["shop.example.com"]
    vorne = dialog.table.item(shop, 0).foreground().color().name().upper()
    hinten = dialog.table.item(shop, 0).background().color().name().upper()
    assert (vorne, hinten) == (f["hervor_text"], f["hervor_flaeche"]) and kontrast(vorne, hinten) >= 4.5
    assert "1 davon rechnungsähnlich" in dialog.lbl_status.text()
    dialog.close()
    from belegbot.ui.widgets import apply_style
    apply_style(qapp, "hell")


def test_absender_uebersicht_spaltenkoepfe_ganz_sichtbar(qapp):
    from PySide6.QtGui import QFontMetrics
    dialog = _uebersicht(qapp)
    dialog.show()
    qapp.processEvents()
    kopf = dialog.table.horizontalHeader()
    fm = QFontMetrics(kopf.font())
    for col, text in enumerate(dialog.COLUMNS[:3]):
        assert kopf.sectionSize(col) >= fm.horizontalAdvance(text) + 8, text
    dialog.close()


# ---------- Punkt 6: Knöpfe nie abgeschnitten (Reserve 24 px, fette Schrift) ----------

def test_knoepfe_im_probelauf_haben_reserve_auch_fett(qapp):
    from PySide6.QtGui import QFont, QFontMetricsF
    from PySide6.QtWidgets import QPushButton, QStyle, QStyleOptionButton
    from belegbot.ui.widgets import KNOPF_RESERVE, apply_style
    from tests.test_ui_accessibility import _beleg
    apply_style(qapp, "hell")
    dialog = DryRunDialog([_beleg(1), _datev_beleg(2), _beleg(3, status=m.AUSGESCHLOSSEN)], m.Config(),
                          first_run=True)
    dialog.show()
    qapp.processEvents()
    geprueft = []
    for knopf in dialog.findChildren(QPushButton):
        text = knopf.text().replace("&", "")
        if knopf.isHidden() or not text:
            continue
        schrift = QFont(knopf.font())
        schrift.setWeight(QFont.Weight.DemiBold)                  # Standardknopf („:default“) ist fett
        opt = QStyleOptionButton()
        knopf.initStyleOption(opt)
        opt.rect = knopf.rect()
        inhalt = knopf.style().subElementRect(QStyle.SubElement.SE_PushButtonContents, opt, knopf)
        breite = QFontMetricsF(schrift).horizontalAdvance(text)
        assert inhalt.width() >= breite + KNOPF_RESERVE - 1, (text, inhalt.width(), breite)
        geprueft.append(text)
    assert {"Vorschau", "Nie senden", "Ausgewählte senden", "Abbrechen"} <= set(geprueft)
    from belegbot.ui.widgets import knopf_mindestbreite
    vorher = dialog.btn_send.minimumWidth()
    dialog._set_all(False)                                     # Textwechsel „Ohne Senden bestätigen“: Breite zieht nach
    qapp.processEvents()
    assert dialog.btn_send.minimumWidth() == knopf_mindestbreite(dialog.btn_send) > vorher
    dialog.close()


# ---------- Punkt 7: Hervorhebungsfarben ----------

def test_hervorhebungen_haben_in_beiden_paletten_mindestens_4_5():
    from belegbot.ui import theme
    from belegbot.ui.widgets import kontrast
    for name in (theme.HELL, theme.DUNKEL):
        f = theme.THEMES[name]
        for vorne, hinten in (("hervor_text", "hervor_flaeche"), ("leise", "flaeche"), ("leise", "grund")):
            assert kontrast(f[vorne], f[hinten]) >= 4.5, (name, vorne, hinten, round(kontrast(f[vorne], f[hinten]), 2))


# ---------- Punkt 8: Tipp-Kasten ----------

ABGELEHNT = "Lesen (IMAP): Anmeldung abgelehnt. Bitte Benutzername und Passwort prüfen (ggf. ein App-Passwort verwenden)."


@pytest.mark.parametrize("adresse, anbieter, anfang, hilfe", [
    ("jemand@gmx.de", "GMX", "💡 Tipp für GMX: Bei GMX ist der Zugriff für Programme wie BelegBot ab Werk "  # leak-gate: ok
     "ausgeschaltet. 1. Bei gmx.net im Browser anmelden.", "https://hilfe.gmx.net/pop-imap/einschalten.html"),
    ("jemand@web.de", "Web.de", "💡 Tipp für WEB.DE: Bei WEB.DE ist der Zugriff ab Werk ausgeschaltet.",  # leak-gate: ok
     "https://hilfe.web.de/pop-imap/einschalten.html"),
])
def test_fehlgeschlagener_test_zeigt_tipp_mit_link(qapp, tmp_path, adresse, anbieter, anfang, hilfe):
    wiz = _wizard(tmp_path, tester=lambda account, password: (False, ABGELEHNT))
    wiz.inp_email.setText(adresse)
    wiz.inp_pass.setText("erfunden")
    wiz._show_server()
    assert "Bei GMX muss" not in wiz.lbl_server.text() and wiz.lbl_server.text() == f"Erkannt: {anbieter}."
    assert wiz.lbl_tipp.isHidden()                                           # vor dem Test kein Kasten
    wiz.test_postfach()
    assert not wiz.lbl_tipp.isHidden()
    assert wiz.lbl_tipp.accessibleDescription().startswith(anfang)
    assert f'href="{hilfe}"' in wiz.lbl_tipp.text() and wiz.lbl_tipp.openExternalLinks()
    wiz.inp_pass.setText("anders")                                           # Eingabe ändert sich: Kasten weg
    assert wiz.lbl_tipp.isHidden()
    wiz.close()


def test_tipp_nur_bei_anmelde_oder_zugriffsfehler_und_allgemein_ohne_anbieter(qapp, tmp_path):
    from belegbot.mail import autodetect
    wiz = _wizard(tmp_path, tester=lambda account, password: (False, "Lesen (IMAP): Der Server wurde nicht gefunden."))
    wiz.inp_email.setText("jemand@gmx.de")  # leak-gate: ok
    wiz.test_postfach()
    assert wiz.lbl_tipp.isHidden()
    wiz.close()
    assert autodetect.tipp("") == ("💡 Tipp: " + autodetect.TIPP_ALLGEMEIN, "")
    for anbieter in ("Gmail", "iCloud", "Yahoo", "T-Online", "Posteo", "Mailbox.org", "freenet", "Strato", "IONOS"):
        text, url = autodetect.tipp(anbieter)
        assert text.startswith(f"💡 Tipp für {anbieter}: ") and url.startswith("https://"), anbieter


def test_kontodialog_zeigt_tipp_nach_fehlgeschlagenem_test(qapp):
    from belegbot.ui.dialogs import AccountDialog
    dialog = AccountDialog(tester=lambda account, password: (False, ABGELEHNT))
    dialog.inp_email.setText("jemand@web.de")  # leak-gate: ok
    dialog.detect_servers()
    dialog.run_test()
    assert dialog.lbl_tipp.accessibleDescription().startswith("💡 Tipp für WEB.DE: ")
    assert "hilfe.web.de" in dialog.lbl_tipp.text()
    dialog.close()


def test_abruf_mit_anmeldefehler_bringt_tipp_ins_fehlerfeld(tmp_path):
    import imaplib
    from dataclasses import replace
    from belegbot.pipeline import collect
    from tests.conftest import make_account

    def fetch(*a, **k):
        raise imaplib.IMAP4.error("[AUTHENTICATIONFAILED] Invalid credentials")
    ctx = make_context(tmp_path, accounts=[replace(make_account(), provider="GMX")], fetch=fetch)
    collect(ctx)
    (_firma, text), = ctx.errors
    assert "Anmeldung abgelehnt" in text and "💡 Tipp für GMX: Bei GMX ist der Zugriff" in text
    assert "Hilfe: https://hilfe.gmx.net/pop-imap/einschalten.html" in text
    from belegbot.ui.mandant import was_tun_satz
    assert "Passwort" in was_tun_satz([text])                                 # „Was tun?“ wie bisher


# ---------- Punkt 9: ALL-INKL ----------

def test_all_inkl_von_hand_mit_kas_login(qapp):
    from belegbot.mail import autodetect
    from belegbot.ui.dialogs import AccountDialog
    dialog = AccountDialog()
    assert not dialog._form.isRowVisible(dialog.inp_kas)
    dialog.cb_provider.setCurrentText("ALL-INKL")
    assert dialog._form.isRowVisible(dialog.inp_kas)
    assert dialog.inp_kas.placeholderText() == "steht im KAS-Kundenbereich"
    dialog.inp_kas.setText("w0000000")                                        # erfundener KAS-Login
    account, _ = dialog.get_account()
    assert (account.imap_host, account.imap_port) == ("w0000000.kasserver.com", 993)
    assert (account.smtp_host, account.smtp_port, account.smtp_security) == ("w0000000.kasserver.com", 465, "ssl")
    assert account.provider == "ALL-INKL"
    assert dialog.lbl_hint.text().startswith("Ihr Webhosting-Paket muss IMAP unterstützen (einige ältere Pakete nicht).")
    assert "587" in dialog.lbl_hint.text()
    wieder = AccountDialog(account)                                           # gespeichert: Login wieder sichtbar
    assert wieder.inp_kas.text() == "w0000000" and wieder._form.isRowVisible(wieder.inp_kas)
    dialog.cb_provider.setCurrentText("GMX")
    assert not dialog._form.isRowVisible(dialog.inp_kas)
    assert autodetect.detect("info@eigene-domain.example") is None            # keine Domain-Erkennung
    assert "kasserver" not in str(autodetect.DOMAINS)
    for d in (dialog, wieder):
        d.close()


# ---------- Punkt 10: Outlook.com / Microsoft 365 ----------

OUTLOOK = "jemand@outlook.de"  # leak-gate: ok


@pytest.mark.parametrize("adresse", ["a@outlook.com", "a@outlook.de", "a@hotmail.com", "a@hotmail.de",  # leak-gate: ok
                                     "a@live.com", "a@live.de", "a@live.co.uk", "a@msn.com"])  # leak-gate: ok
def test_outlook_adressen_werden_erkannt(adresse):
    from belegbot.mail import autodetect
    assert autodetect.ist_outlook_adresse(adresse)


def test_outlook_server_werden_erkannt_andere_nicht():
    from belegbot.mail import autodetect
    for host in ("outlook.office365.com", "smtp-mail.outlook.com", "smtp.office365.com", "mail.firma.office365.com"):
        assert autodetect.ist_outlook_server(host), host
    for adresse in ("a@gmx.de", "a@web.de", "a@outlook-fan.example", "a@live.example.com"):  # leak-gate: ok
        assert not autodetect.ist_outlook_adresse(adresse), adresse
    assert not autodetect.ist_outlook_server("imap.gmx.net")


def test_outlook_kein_anmeldeversuch(monkeypatch):
    import imaplib
    import smtplib
    from belegbot.mail import autodetect
    from belegbot.mail.imap_fetch import connect_imap
    from belegbot.mail.smtp_send import open_smtp

    def verboten(*a, **k):
        pytest.fail("Anmeldeversuch bei Outlook")
    for name in ("IMAP4", "IMAP4_SSL"):
        monkeypatch.setattr(imaplib, name, verboten)
    for name in ("SMTP", "SMTP_SSL"):
        monkeypatch.setattr(smtplib, name, verboten)
    preset = autodetect.PRESETS["Outlook.com"]
    konto = m.MailAccount(id="o", name="O", email=OUTLOOK, imap_host=preset.imap_host, smtp_host=preset.smtp_host,
                          smtp_port=587, smtp_security="starttls", provider="Outlook.com")
    assert autodetect.check_account(konto, "erfunden") == (False, autodetect.OUTLOOK_HINWEIS)
    eigene_domain = m.MailAccount(id="o2", name="O", email="a@firma.example", imap_host="outlook.office365.com",
                                  smtp_host="smtp.office365.com")
    for verbinde in (connect_imap, open_smtp):
        for k in (konto, eigene_domain):
            with pytest.raises(autodetect.NichtUnterstuetzt):
                verbinde(k, "erfunden")
    assert autodetect.explain_error(autodetect.NichtUnterstuetzt(autodetect.OUTLOOK_HINWEIS)) == \
        autodetect.OUTLOOK_HINWEIS


def test_outlook_im_assistenten_hinweis_statt_test(qapp, tmp_path):
    from belegbot.mail import autodetect
    aufrufe = []
    wiz = _wizard(tmp_path, tester=lambda account, password: aufrufe.append(account) or (True, "ok"))
    wiz.inp_email.setText(OUTLOOK)
    wiz.inp_pass.setText("erfunden")
    wiz._show_server()
    assert wiz.lbl_server.text() == autodetect.OUTLOOK_HINWEIS == (
        "Outlook.com und Microsoft 365 erlauben Programmen wie BelegBot keine Anmeldung mit Passwort mehr. Bitte "
        "lassen Sie die Rechnungs-Mails an ein anderes Postfach weiterleiten (z. B. GMX, WEB.DE, Ihr "
        "Webhosting-Postfach).")
    wiz.test_postfach()
    assert aufrufe == [] and wiz.lbl_test.text() == "✗ " + autodetect.OUTLOOK_HINWEIS
    assert not wiz._can_postfach()
    wiz.close()


def test_alte_einstellung_mit_outlook_laedt_und_zeigt_hinweis(qapp, tmp_path):
    from belegbot.mail import autodetect
    from belegbot.ui.dialogs import AccountDialog
    preset = autodetect.PRESETS["Outlook.com"]
    path = tmp_path / "c.json"
    conf = m.Config(accounts=[m.MailAccount(id="alt", name="Outlook", email=OUTLOOK, imap_host=preset.imap_host,
                                            smtp_host=preset.smtp_host, smtp_port=587, smtp_security="starttls",
                                            provider="Outlook.com")])
    save_config(conf, path)
    geladen = load_config(path)
    assert geladen.accounts[0].email == OUTLOOK
    dialog = AccountDialog(geladen.accounts[0])
    assert dialog.lbl_hint.text() == autodetect.OUTLOOK_HINWEIS
    dialog.run_test()
    assert dialog.lbl_result.text() == "✖ " + autodetect.OUTLOOK_HINWEIS
    dialog.close()
    wiz = _wizard(tmp_path)
    wiz.conf.accounts = geladen.accounts
    wiz._enter_postfach()
    assert autodetect.OUTLOOK_HINWEIS in wiz.lbl_postfach_gespeichert.text()
    wiz.close()


def test_serverdaten_nach_offiziellen_seiten():
    from belegbot.mail import autodetect
    p = autodetect.PRESETS
    assert (p["Gmail"].smtp_port, p["Gmail"].smtp_security) == (587, "starttls")      # korrigiert (vorher 465)
    assert (p["GMX"].imap_host, p["GMX"].smtp_host) == ("imap.gmx.net", "mail.gmx.net")
    assert (p["Web.de"].smtp_port, p["Web.de"].smtp_security) == (587, "starttls")
    assert all(not s.hint for n, s in p.items() if n not in ("Outlook.com", "ALL-INKL"))   # keine Dauerzeilen


def test_zurueck_zu_zieladressen_zeigt_gespeichert_statt_feld(qapp, tmp_path, monkeypatch):
    """Beim Offscreen-Bild gefunden: nach „Weiter“ und „Zurück“ stand die Adresse wieder offen im Feld."""
    _detect(monkeypatch)
    wiz = _wizard(tmp_path, context_factory=_factory(tmp_path, [], []))
    while wiz.name != "ziel":
        _ausfuellen(qapp, wiz, False)
        wiz.next()
    wiz.target_inputs[m.DEFAULT_BELEGTYP_ID].setText(UPLOAD)
    wiz.next()
    wiz.back()
    assert wiz.name == "ziel"
    edit = wiz.target_inputs[m.DEFAULT_BELEGTYP_ID]
    assert wiz.ziel_gespeichert[m.DEFAULT_BELEGTYP_ID].isVisibleTo(wiz) and not edit.isVisibleTo(wiz)
    assert wiz.ziel_gespeichert[m.DEFAULT_BELEGTYP_ID].text() == "✓ Gespeichert: b2c3d4e5-…002@uploadmail.datev.de"  # leak-gate: ok
    assert edit.text() == ""
    wiz.next()
    assert wiz.name == "absender" and SecretStore().target_address(wiz.firma.id, m.DEFAULT_BELEGTYP_ID) == UPLOAD
    wiz.close()


# ---------- Punkt 11: Schritt „Fertig“ ----------

UPLOAD = "b2c3d4e5-0000-4000-8000-000000000002@uploadmail.datev.de"  # erfunden. leak-gate: ok


def test_fertig_zeigt_je_belegtyp_ziel_maskiert_mit_warnung(qapp, tmp_path):
    from belegbot.belegtyp import WARNUNG_ZIEL
    from belegbot.secret_store import MemorySecretStore
    from belegbot.ui.assistent import ziel_zeilen
    conf = m.Config()
    zeilen = ziel_zeilen(conf, MemorySecretStore({}, {"rechnungseingang": UPLOAD}), conf.firmen[0].id)
    assert zeilen == ["Rechnungseingang → ✓ b2c3d4e5-…002@uploadmail.datev.de",  # leak-gate: ok
                      "Rechnungsausgang → – keine Adresse –"]
    fremd = ziel_zeilen(conf, MemorySecretStore({}, {"rechnungseingang": TARGET}), conf.firmen[0].id)
    assert fremd[0].startswith("Rechnungseingang → ✓ a1b2c3d4-…001@ziel.example.invalid")
    assert fremd[1] == f"    ⚠ {WARNUNG_ZIEL}"
    wiz = _wizard(tmp_path)
    wiz.show_step(einrichtung.SCHRITTE.index("fertig"))
    text = wiz.lbl_summary.text()
    assert "Kennwort für Postfach-Einstellungen: " in text and "Kennwort für die Einrichtung" not in text
    assert "Rechnungseingang → " in text and "Zieladressen:" not in text
    wiz.close()


# ---------- Punkt 12: ein Abrufweg als Standard ----------

def test_betrieb_infobereich_standard_hintergrund_zusatz_aus(qapp, tmp_path):
    from belegbot.ui.assistent import HINTERGRUND_SATZ
    wiz = _wizard(tmp_path)
    wiz.show_step(einrichtung.SCHRITTE.index("betrieb"))
    assert wiz.ck_tray.text() == "Im &Infobereich weiterlaufen, mit Windows starten" and wiz.ck_tray.isChecked()
    assert not wiz.ck_hintergrund.isChecked() and not wiz.spin_stunden.isEnabled()
    seite = wiz.stack.currentWidget()
    assert seite.layout().indexOf(wiz.ck_tray) < seite.layout().indexOf(wiz.ck_hintergrund)   # Infobereich zuerst
    assert HINTERGRUND_SATZ == "Nur nötig, wenn BelegBot nicht dauerhaft im Infobereich laufen soll."
    assert any(lbl.text() == HINTERGRUND_SATZ for lbl in seite.findChildren(type(wiz.lbl_summary)))
    assert wiz.focus_widgets["betrieb"] is wiz.ck_tray
    wiz.ck_hintergrund.setChecked(True)
    assert wiz.spin_stunden.isEnabled()
    wiz.ck_hintergrund.setChecked(False)
    wiz.next()
    s = load_config(tmp_path / "c.json").settings
    assert s.tray and s.autostart and not wiz.task_runner.on                  # keine Aufgabe angelegt
    wiz.close()


def test_betrieb_bestehende_aufgabe_bleibt(qapp, tmp_path):
    wiz = _wizard(tmp_path)
    wiz.task_runner.on = True                                                  # bestehende Installation mit Aufgabe
    wiz.show_step(einrichtung.SCHRITTE.index("betrieb"))
    assert wiz.ck_hintergrund.isChecked() and wiz.spin_stunden.isEnabled()
    wiz.next()
    assert wiz.task_runner.on
    wiz.close()


def test_erster_lauf_nur_mit_datev_mitteilung_ist_abschliessbar(qapp, tmp_path, monkeypatch, isolated_home):
    _detect(monkeypatch)
    mail = build_mail(sender=DUO, subject="Beleg hochgeladen")
    sent = []
    monkeypatch.setattr(DryRunDialog, "exec", lambda self: QDialog.DialogCode.Accepted if self.btn_send.isEnabled()
                        else QDialog.DialogCode.Rejected)
    wiz = _wizard(tmp_path, context_factory=_factory(tmp_path, [mail], sent))
    for _ in range(6):
        _ausfuellen(qapp, wiz, False)
        wiz.next()
    assert wiz.name == "probelauf"
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    assert [b.status for b in wiz._last_belege] == [m.DATEV]
    assert load_config(tmp_path / "c.json").settings.first_run_done and sent == []
    assert wiz.btn_next.isEnabled()
    wiz.next()
    assert wiz.name == "betrieb"
    wiz.close()
