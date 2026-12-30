"""Stufe 2d-1: eigene DKIM-Prüfung und Senden von Vorschlägen nach Rückfrage. Alles erfunden, Schlüssel je
Testlauf neu, DNS gefälscht oder als eigener Server auf 127.0.0.1."""

from __future__ import annotations

import base64
import hashlib
import socket
import sys
import threading

import dkim
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from belegbot import models as m
from belegbot.mail.smtp_send import SendResult
from belegbot.pipeline import collect, run, send_selected
from belegbot.ui import dry_run
from belegbot.ui.dry_run import DryRunDialog
from tests import dkim_hilfe as h
from tests.conftest import fetch_from, make_account, make_context, make_profile
from tests.pdf_hilfe import rechnung_pdf

try:
    from belegbot import dkimpruefung
except ImportError:                 # Stand vor der Behebung (Gegenprobe): die Tests sollen scheitern, nicht das Laden
    dkimpruefung = None

ECHTE_RUECKFRAGE = getattr(dry_run, "frage_unbestaetigt", None)         # conftest ersetzt sie je Test
FRAGE = "Dieser Absender ist nicht bestätigt. Trotzdem an DATEV senden?"
SHOP = "shop.example.com"
BOESE = "boese.example.org"


def _mail(nr: str = "1", absender: str = f"Shop <r@{SHOP}>", betreff: str = "Ihre Rechnung") -> bytes:
    pdf = base64.b64encode(rechnung_pdf(f"R-{nr}-1")).decode()
    return (f"From: {absender}\r\nTo: kunde@example.com\r\nSubject: {betreff}\r\n"
            f"Date: Mon, 07 Dec 2026 10:00:00 +0100\r\nMessage-ID: <{nr}@{SHOP}>\r\nMIME-Version: 1.0\r\n"
            f'Content-Type: application/pdf; name="r{nr}.pdf"\r\nContent-Transfer-Encoding: base64\r\n'
            f'Content-Disposition: attachment; filename="r{nr}.pdf"\r\n\r\n{pdf}\r\n').encode("utf-8")


def _ctx(tmp_path, *raws, gesendet=None, zeilen=None, **kw):
    ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": list(raws)}), **kw)
    ctx.send = lambda *a: (gesendet if gesendet is not None else []).append(a) or SendResult("gesendet", 250, "")
    if zeilen is not None:
        ctx.log = zeilen.append
    return ctx


def _grund(raw, absender=SHOP, profil=(), satz=None):
    """Grund gegen die Echtheit, "" = bestanden; ``satz``: TXT-Eintrag statt des üblichen Testschlüssels."""
    return dkimpruefung.grund_dagegen(raw, absender, profil, (lambda name: satz) if satz is not None else h.schluessel)


def _nackt(raw, satz=None) -> bool:
    """Was ``dkim.verify`` ohne die Schranken von BelegBot sagt."""
    return dkim.verify(raw, dnsfunc=lambda name, timeout=5: satz or h.satz())


def _ohne_from_signiert(raw: bytes) -> bytes:
    """``h=`` ohne ``from``: dkimpy signiert so nicht, deshalb von Hand."""
    from dkim.canonicalization import CanonicalizationPolicy
    from dkim.crypto import parse_pem_private_key
    d = dkim.DKIM(raw)
    d.hasher = hashlib.sha256
    regel = CanonicalizationPolicy.from_c_value(b"relaxed/relaxed")
    summe = base64.b64encode(hashlib.sha256(regel.canonicalize_body(d.body)).digest())
    felder = [(b"v", b"1"), (b"a", b"rsa-sha256"), (b"c", b"relaxed/relaxed"), (b"d", SHOP.encode()), (b"s", b"test"),
              (b"h", b"to : subject"), (b"bh", summe), (b"b", b"0" * 60)]
    return b"DKIM-Signature: " + d.gen_header(felder, (b"to", b"subject"), regel, b"DKIM-Signature",
                                              parse_pem_private_key(h.rsa(1024)[0])) + raw


# ---------- Schranken der Prüfung ----------
@pytest.mark.parametrize("raw, absender, profil", [
    (h.signiere(_mail(), SHOP), SHOP, []),
    (h.signiere(_mail(), f"mail.{SHOP}"), SHOP, []),                        # Unterdomain signiert
    (h.signiere(_mail(), SHOP), f"rechnung.{SHOP}", []),                    # Oberdomain signiert
    (h.signiere(_mail(), f"versand.{SHOP}"), f"rechnung.{SHOP}", [SHOP]),   # beide unter der Domain des Profils
    (h.signiere(h.signiere(_mail(), SHOP), BOESE), SHOP, []),               # Versanddienst signiert zusätzlich
])
def test_genuine_signature_passes(raw, absender, profil):
    assert _grund(raw, absender, profil) == ""


def test_ed25519_signature_passes():
    satz = b"v=DKIM1; k=ed25519; p=" + h.ed25519()[1]
    raw = h.signiere(_mail(), SHOP, verfahren=b"ed25519-sha256")
    assert _grund(raw, satz=satz) == "" and _grund(raw.replace(b"Ihre Rechnung", b"Ihre Mahnung"), satz=satz)


ECHT = h.signiere(_mail(), SHOP)


@pytest.mark.parametrize("raw", [
    ECHT + b"mehr Text\r\n", ECHT.replace(b"Subject: Ihre", b"Subject: Neue"), ECHT.replace(b"r@shop", b"x@shop")],
    ids=["text", "betreff", "from"])
def test_changed_mail_fails(raw):
    assert raw != ECHT and _grund(raw)


# Hier sagt die Bibliothek allein „gültig“; erst die Schranken von BelegBot weisen die Mail ab.
@pytest.mark.parametrize("raw, satz, grund", [
    (h.signiere(_mail(), BOESE), None, "keine Signatur von"),
    (_ohne_from_signiert(_mail()), None, "From ist nicht signiert"),
    (h.signiere(_mail(), SHOP, kopfzeilen=[b"from", b"date"]), None, "Subject ist nicht signiert"),
    (h.signiere(_mail(), SHOP, verfahren=b"rsa-sha1"), None, "Signaturverfahren"),
    (h.signiere(_mail(), SHOP, teil=True) + b"angehaengt\r\n", None, "nur einen Teil"),
    (b"Subject: Ganz andere Rechnung\r\n" + ECHT, None, "mehrfach"),
    (ECHT, h.satz(zusatz=b"t=y; "), "Testschlüssel"),
], ids=["fremde-domain", "h-ohne-from", "h-ohne-betreff", "rsa-sha1", "l-teil", "zweiter-betreff", "testschluessel"])
def test_rules_stricter_than_library(raw, satz, grund):
    assert _nackt(raw, satz) is True
    assert grund in _grund(raw, satz=satz)


def test_short_key_fails():
    raw = h.signiere(_mail(), SHOP, bits=768)
    assert _grund(raw, satz=h.satz(768))
    assert _grund(h.signiere(_mail(), SHOP, bits=1024), satz=h.satz(1024)) == ""


@pytest.mark.parametrize("satz", [b"", b"kaputt", b"v=DKIM1; k=rsa; p=", b"v=DKIM1; k=rsa; p=AAAA", b"v=DKIM1; p=%%%",
                                  b"v=DKIM1; k=ed25519; p=" + h.ed25519()[1], b"\xff\x00" * 50])
def test_broken_key_fails(satz):
    assert _grund(ECHT, satz=satz)


@pytest.mark.parametrize("profil", [[], ["co.example"], [""], ["com"]])
def test_sister_domain_needs_profile_domain(profil):
    """Eine Schwesterdomain signiert nicht mit, solange das Profil die gemeinsame Domain nicht nennt."""
    assert _grund(h.signiere(_mail(), "boese.example.com"), SHOP, profil)


def test_oversized_mail_is_never_processed(monkeypatch):
    monkeypatch.setattr(dkimpruefung, "MAX_BYTES", len(ECHT) - 1)
    monkeypatch.setattr(dkimpruefung, "_im_kindprozess", lambda daten: pytest.fail("trotzdem geprüft"))
    echt, grund = dkimpruefung.pruefe(ECHT, SHOP)
    assert not echt and "größer als" in grund


# ---------- Eigener Prozess und DNS ----------
class _Dns:
    """Kleiner DNS-Server auf 127.0.0.1; ``antworten``: TXT-Sätze, None = schweigt."""

    def __init__(self, antworten):
        self.antworten, self.fragen = antworten, []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.faden = threading.Thread(target=self._laufen, daemon=True)
        self.faden.start()

    def _laufen(self):
        import dns.message
        import dns.rdatatype
        import dns.rrset
        while True:
            try:
                daten, wer = self.sock.recvfrom(4096)
            except OSError:
                return
            frage = dns.message.from_wire(daten)
            name, art = frage.question[0].name, dns.rdatatype.to_text(frage.question[0].rdtype)
            self.fragen.append((name.to_text(), art))
            if self.antworten is None:
                continue
            antwort = dns.message.make_response(frage)
            texte = ['"' + '" "'.join(s[i:i + 200] for i in range(0, len(s), 200)) + '"' for s in self.antworten]
            antwort.answer.append(dns.rrset.from_text(name, 60, "IN", "TXT", *texte))
            self.sock.sendto(antwort.to_wire(), wer)


@pytest.fixture
def kind_mit_dns(monkeypatch):
    server = []

    def starten(antworten, dns_frist=4.0):
        dns = _Dns(antworten)
        server.append(dns)
        code = ("import sys, dns.resolver; from belegbot import dkimpruefung as d; "
                "r = dns.resolver.Resolver(configure=False); r.nameservers = ['127.0.0.1']; "
                f"r.port = {dns.port}; d._resolver = lambda: r; d.DNS_FRIST = {dns_frist}; "
                "sys.exit(d.kind(*sys.argv[1:]))")
        monkeypatch.setattr(dkimpruefung, "_befehl", lambda ein, aus: [sys.executable, "-c", code, str(ein), str(aus)])
        return dns
    yield starten
    for dns in server:
        dns.sock.close()


@pytest.mark.echter_kindprozess
def test_child_process_asks_only_for_the_key(kind_mit_dns):
    dns = kind_mit_dns([h.satz().decode()])
    assert dkimpruefung.pruefe(ECHT, SHOP) == (True, "")
    assert dns.fragen == [(f"test._domainkey.{SHOP}.", "TXT")]
    assert dkimpruefung.pruefe(h.signiere(_mail(), BOESE), SHOP)[0] is False
    assert len(dns.fragen) == 1                                             # fremde Signatur: gar keine Abfrage


@pytest.mark.echter_kindprozess
@pytest.mark.parametrize("antworten, grund", [(None, "DNS: LifetimeTimeout"), ([], "DNS: "),
                                              (["v=DKIM1; p=AAAA", "v=DKIM1; p=BBBB"], "nicht eindeutig")])
def test_child_process_dns_trouble_fails(kind_mit_dns, antworten, grund):
    kind_mit_dns(antworten, dns_frist=0.7)
    echt, text = dkimpruefung.pruefe(ECHT, SHOP)
    assert not echt and grund in text


@pytest.mark.echter_kindprozess
@pytest.mark.parametrize("code, grund", [("import time; time.sleep(60)", "nicht fertig"),
                                         ("import os; os._exit(3)", "abgebrochen"), ("pass", "ohne Ergebnis")])
def test_child_process_hang_or_crash_fails(monkeypatch, code, grund):
    monkeypatch.setattr(dkimpruefung, "FRIST", 1.5)
    monkeypatch.setattr(dkimpruefung, "_befehl", lambda ein, aus: [sys.executable, "-c", code])
    echt, text = dkimpruefung.pruefe(ECHT, SHOP)
    assert not echt and grund in text


@pytest.mark.echter_kindprozess
def test_selftest_runs_in_child_process():
    assert dkimpruefung.selbsttest() == (True, "")


# ---------- Im Abruf ----------
def test_only_verified_mail_is_sent_automatically(tmp_path):
    """Viele gefälschte Mails ändern nichts: Gesendet wird genau die echte."""
    gesendet = []
    behauptet = f"Authentication-Results: mx.boese.example; dkim=pass header.d={SHOP}\r\n".encode()
    falsch = [behauptet + _mail(f"a{i}") for i in range(40)]
    falsch += [h.signiere(_mail(f"b{i}"), BOESE) for i in range(40)]
    falsch += [h.signiere(_mail(f"c{i}"), SHOP).replace(b"Subject: Ihre", b"Subject: Neue") for i in range(20)]
    report = run(_ctx(tmp_path, *falsch, h.signiere(_mail("echt"), SHOP), gesendet=gesendet))
    assert len(gesendet) == 1 and report.count(m.GESENDET) == 1 and report.count(m.VORSCHLAG) == 100


def test_sent_mail_is_not_verified_again(tmp_path, monkeypatch):
    """Jeder Takt findet dieselben Mails wieder; für Gesendetes braucht es keinen Prozess und keine DNS-Abfrage."""
    gesendet = []
    ctx = _ctx(tmp_path, ECHT, gesendet=gesendet)
    run(ctx)
    assert len(gesendet) == 1
    monkeypatch.setattr(dkimpruefung, "pruefe", lambda *a: pytest.fail("noch einmal geprüft"))
    assert [b.status for b in run(ctx).belege] == [m.DUBLETTE] and len(gesendet) == 1


# ---------- Vorschläge von Hand senden ----------
def _anhaken(dialog, row=0):
    assert dialog.table.item(row, 0).flags() & Qt.ItemFlag.ItemIsUserCheckable
    dialog.table.item(row, 0).setCheckState(Qt.CheckState.Checked)


def test_suggestion_is_sent_after_yes(qapp, tmp_path, monkeypatch):
    gesendet, zeilen, gefragt = [], [], []
    ctx = _ctx(tmp_path, _mail(), gesendet=gesendet, zeilen=zeilen)
    belege = collect(ctx)
    assert [b.status for b in belege] == [m.VORSCHLAG] and not belege[0].selected
    dialog = DryRunDialog(belege, ctx.conf)
    _anhaken(dialog)
    monkeypatch.setattr(dry_run, "frage_unbestaetigt", lambda parent, beleg: gefragt.append(beleg.id) or True)
    dialog.btn_send.click()
    assert dialog.result() == 1 and gefragt == [belege[0].id]
    nochmal = DryRunDialog(belege, ctx.conf)                                # „Zurück zur Vorschau“: nicht noch einmal
    nochmal.btn_send.click()
    assert nochmal.result() == 1 and len(gefragt) == 1
    send_selected(ctx, nochmal.selected_belege())
    assert len(gesendet) == 1 and belege[0].status == m.GESENDET
    assert any("von Hand freigegeben, Absender nicht bestätigt" in z for z in zeilen)
    assert "Absender nicht bestätigt" in ctx.ledger.find(belege[0].key).detail
    assert [b.status for b in collect(ctx)] == [m.DUBLETTE]                 # danach nicht wieder vorgeschlagen


def test_suggestion_is_not_sent_after_no(qapp, tmp_path, monkeypatch):
    gesendet = []
    ctx = _ctx(tmp_path, _mail("1"), _mail("2"), gesendet=gesendet)
    belege = collect(ctx)
    dialog = DryRunDialog(belege, ctx.conf)
    _anhaken(dialog, 0)
    _anhaken(dialog, 1)
    monkeypatch.setattr(dry_run, "frage_unbestaetigt", lambda parent, beleg: beleg is belege[1])
    dialog.btn_send.click()
    assert dialog.result() == 0 and dialog.selected_belege() == [belege[1]]     # bleibt offen, „Nein“ ist abgewählt
    dialog.btn_send.click()
    assert dialog.result() == 1
    send_selected(ctx, belege)
    assert len(gesendet) == 1 and belege[0].status == m.VORSCHLAG


def test_question_text_and_buttons(qapp, tmp_path, monkeypatch):
    beleg = collect(_ctx(tmp_path, _mail(betreff="<b>Ihre</b> Rechnung")))[0]
    box = dry_run.rueckfrage_unbestaetigt(None, beleg)
    assert box.text() == FRAGE and box.textFormat() == Qt.TextFormat.PlainText
    assert [b.text().replace("&", "") for b in (box.btn_ja, box.btn_nein)] == ["Ja", "Nein"]
    assert box.defaultButton() is box.btn_nein and box.escapeButton() is box.btn_nein
    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
    for knopf, antwort in (("btn_ja", True), ("btn_nein", False)):
        monkeypatch.setattr(QMessageBox, "clickedButton", lambda self, k=knopf: getattr(self, k))
        assert ECHTE_RUECKFRAGE(None, beleg) is antwort


def test_select_all_leaves_suggestions_unchecked(qapp, tmp_path):
    ctx = _ctx(tmp_path, _mail("1"), h.signiere(_mail("2"), SHOP))
    belege = collect(ctx)
    dialog = DryRunDialog(belege, ctx.conf)
    dialog.btn_none.click()
    dialog.btn_all.click()
    assert dialog.selected_belege() == [belege[1]]


@pytest.mark.parametrize("profil", [{}, {"dkim_pflicht": False}])
def test_selected_suggestion_is_never_sent_without_release(tmp_path, profil):
    """Auch wenn ein Haken sitzt: Ohne Rückfrage im Probelauf geht nichts hinaus, im automatischen Lauf nie."""
    gesendet = []
    ctx = _ctx(tmp_path, _mail(), gesendet=gesendet, profiles=[make_profile(**profil)])
    run(ctx)
    belege = collect(ctx)
    belege[0].selected = True
    assert belege[0].sendable                                               # anhakbar, aber nicht freigegeben
    send_selected(ctx, belege)
    assert gesendet == [] and ctx.ledger.find(belege[0].key) is None


def test_datev_mail_stays_blocked_even_by_hand(qapp, tmp_path):
    gesendet = []
    datev = "datev" + ".de"
    ctx = _ctx(tmp_path, h.signiere(_mail(absender=f"Bestätigung <noreply@{datev}>".encode("ascii", "ignore").decode()),
                                    datev), gesendet=gesendet, profiles=[make_profile(sender_filter=datev)])
    belege = collect(ctx)
    assert [b.status for b in belege] == [m.DATEV]
    dialog = DryRunDialog(belege, ctx.conf)
    assert not dialog.table.item(0, 0).flags() & Qt.ItemFlag.ItemIsUserCheckable
    belege[0].selected = belege[0].von_hand = True
    send_selected(ctx, belege)
    belege[0].status, belege[0].path, belege[0].firma_id = m.VORSCHLAG, "x.pdf", "firma-1"      # letzte Sicherung
    send_selected(ctx, belege)
    assert gesendet == [] and belege[0].status == m.DATEV


def test_suggestion_without_company_can_be_assigned(qapp, tmp_path, monkeypatch):
    konto = make_account()
    konto.firma_id = ""
    firmen = [m.Firma("firma-1", "Alpha"), m.Firma("firma-2", "Beta")]
    ctx = _ctx(tmp_path, _mail(), accounts=[konto], firmen=firmen)
    belege = collect(ctx)
    assert belege[0].status == m.VORSCHLAG and not belege[0].firma_id and not belege[0].sendable
    dialog = DryRunDialog(belege, ctx.conf, firma_chooser=lambda beleg: ("firma-2", False))
    dialog.assign_firma_row(0)
    assert belege[0].firma_id == "firma-2" and belege[0].status == m.VORSCHLAG and not belege[0].selected
    _anhaken(dialog)
