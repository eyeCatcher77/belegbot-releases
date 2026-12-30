"""Gemeinsame Fixtures. Jeder Test läuft mit eigenem Datenordner und ohne echten Anmeldeinformationsspeicher."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from belegbot import models as m  # noqa: E402
from belegbot import secret_store  # noqa: E402
from belegbot.ledger import Ledger  # noqa: E402
from belegbot.pipeline import RunContext  # noqa: E402
from belegbot.render.fake import FakeRenderer  # noqa: E402
from belegbot.secret_store import MemorySecretStore  # noqa: E402
from tests.mailservers import IMAP_LOGIN_SECRET, IMAP_USER, ImapServer, SmtpServer  # noqa: E402

TARGET = "a1b2c3d4-0000-4000-8000-000000000001@ziel.example.invalid"


def pytest_configure(config):
    config.addinivalue_line("markers", "echter_hinweis: echte Funktion frage_nicht_gesendet statt der Attrappe")
    config.addinivalue_line("markers", "echter_kindprozess: DKIM-Prüfung wirklich im eigenen Prozess")
    config.addinivalue_line("markers", "echte_pdfpruefung: PDF-Auswertung wirklich im eigenen Prozess")
    config.addinivalue_line("markers", "echte_zielfrage: echte Rückfrage bestaetige_fremde_zieladresse")


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch, request):
    """Eigener BELEGBOT_HOME; keyring durch ein Wörterbuch ersetzt (nie den echten Speicher berühren)."""
    monkeypatch.setenv("BELEGBOT_HOME", str(tmp_path / "home"))
    vault: dict = {}
    monkeypatch.setattr(secret_store, "_get", vault.get)
    monkeypatch.setattr(secret_store, "_set", lambda key, value: vault.__setitem__(key, value) or True)
    # Aufgabenplanung nie echt abfragen oder ändern (eine echte Windows-Aufgabe bleibt unberührt)
    from belegbot import betrieb
    monkeypatch.setattr(betrieb, "_run", lambda args: (1, ""))
    # Autostart nie in die echte Registrierung (Stufe 2g): BELEGBOT_HOME lenkt auf eine Datei, das hier sichert ab
    from belegbot import autostart
    for name in ("lesen", "schreiben", "entfernen"):
        monkeypatch.setattr(autostart.RegistryAblage, name,
                            lambda self, *a, _n=name: pytest.fail(f"echte Registrierung berührt ({_n})"))
    # Hinweis „… werden nicht gesendet“ ist modal: jeder Test, der ihn auslöst, muss ihn selbst beantworten
    if "echter_hinweis" not in request.keywords:
        from belegbot.ui import dry_run
        monkeypatch.setattr(dry_run, "frage_nicht_gesendet",
                            lambda parent, count: pytest.fail(f"Hinweis nicht abgefangen ({count} Belege)"))
    # Echtheitsprüfung (2d-1): dieselbe Rechnung wie im Kindprozess, aber mit gefälschtem DNS. Nie eine echte Abfrage.
    from belegbot import dkimpruefung
    from tests import dkim_hilfe
    if "echter_kindprozess" not in request.keywords:
        def im_prozess(daten):
            kopf, _, raw = daten.partition(b"\n")
            grund = dkimpruefung.grund_dagegen(raw, *json.loads(kopf).values(), dkim_hilfe.schluessel)
            return not grund, grund and "Echtheit nicht bestätigt: " + grund
        monkeypatch.setattr(dkimpruefung, "_im_kindprozess", im_prozess)
    # PDF-Auswertung (2l: jede PDF): dieselben Grenzen wie im Kindprozess, aber ohne je PDF einen Prozess zu starten
    from belegbot import pdfpruefung
    monkeypatch.setattr(pdfpruefung, "_bekannt", {})
    if "echte_pdfpruefung" not in request.keywords:
        monkeypatch.setattr(pdfpruefung, "_starten", lambda ein, aus: pdfpruefung.kind(str(ein), str(aus)))
    # Rückfragen vor dem Senden (2d-1 Absender, 2l Inhalt) sind modal: jeder Test beantwortet sie selbst
    from belegbot.ui import dry_run as probelauf
    for name in ("frage_unbestaetigt", "frage_inhalt"):
        monkeypatch.setattr(probelauf, name, lambda parent, beleg: pytest.fail("Rückfrage nicht abgefangen"))
    # Hinweis vor dem Öffnen einer fremden PDF (2d-1) ist modal: Vorgabe „Öffnen“, je Test ohne Vorgeschichte
    monkeypatch.setattr(probelauf, "frage_fremde_pdf", lambda parent: (True, False))
    monkeypatch.setattr(probelauf, "_pdf_hinweis_bestaetigt", False)
    # Rückfrage „keine DATEV-Upload-Mail-Adresse“ (2j) ist modal; Testadressen enden auf example.invalid
    if "echte_zielfrage" not in request.keywords:
        from belegbot.ui import dialogs
        monkeypatch.setattr(dialogs, "bestaetige_fremde_zieladresse", lambda parent=None: True)
    return vault


@pytest.fixture(autouse=True)
def keine_echte_update_adresse(monkeypatch):
    """Update-Suche (2o) nie ins Internet; Tests bauen eine eigene Quelle auf 127.0.0.1. Seit 2x sind Schlüssel
    eingetragen, die Suche wäre also scharf: gesperrt ist jede Adresse außerhalb dieses Rechners, und auch ein Versuch
    in einem Hintergrund-Thread macht den Test rot."""
    import urllib.request
    from urllib.parse import urlsplit
    versuche: list = []
    oeffnen = urllib.request.OpenerDirector.open

    def nur_lokal(self, fullurl, *args, **kw):
        url = fullurl if isinstance(fullurl, str) else fullurl.full_url
        if urlsplit(url).hostname not in ("127.0.0.1", "localhost"):
            versuche.append(url)
            pytest.fail(f"echte Update-Adresse aufgerufen: {url}")
        return oeffnen(self, fullurl, *args, **kw)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", nur_lokal)
    yield versuche
    assert versuche == [], "Abruf außerhalb dieses Rechners versucht"


@pytest.fixture(autouse=True)
def fenster_aufraeumen():
    """Nach jedem Test übrig gebliebene Fenster schließen und löschen (Stilwechsel poliert sonst alle neu)."""
    yield
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        return
    for widget in app.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def smtp_server():
    with SmtpServer() as server:
        yield server


@pytest.fixture
def imap_server():
    with ImapServer() as server:
        yield server


def make_account(imap_port: int = 1143, smtp_port: int = 1025, account_id: str = "acc-1",
                 email: str = "absender@example.com") -> m.MailAccount:
    return m.MailAccount(id=account_id, name=f"Testpostfach {account_id}", email=email, username=IMAP_USER,
                         imap_host="127.0.0.1", imap_port=imap_port, smtp_host="127.0.0.1",
                         smtp_port=smtp_port, smtp_security="none")


def make_profile(account_id: str = "acc-1", **kw) -> m.InvoiceProfile:
    data = dict(id=f"prof-{account_id}", name="Shop", account_id=account_id, sender_filter="shop.example.com",
                subject_filter="Rechnung")
    data.update(kw)
    return m.InvoiceProfile(**data)


def make_context(tmp_path: Path, accounts=None, profiles=None, fetch=None, send=None, targets=None,
                 renderer=None, first_run_done: bool = True, ledger_path: Path | None = None,
                 suggestions=None, erechnung: dict | None = None, bounces=None, firmen=None,
                 stichtag: str = "2026-01-01") -> RunContext:
    accounts = accounts if accounts is not None else [make_account()]
    conf = m.Config(accounts=accounts, profiles=profiles if profiles is not None else [make_profile()])
    conf.settings.first_run_done = first_run_done
    if firmen is not None:
        conf.firmen = firmen
    for firma in conf.firmen:          # Testmails sind älter als „heute“ (Stichtag, 2h)
        firma.stichtag = firma.stichtag or stichtag
    if erechnung:   # Firmen mit eingetragenem E-Rechnungspostfach gelten als eingeschaltet
        for firma in conf.firmen:
            firma.erechnung_aktiv = firma.id in erechnung
    secrets = MemorySecretStore({a.id: IMAP_LOGIN_SECRET for a in accounts},
                                {m.DEFAULT_BELEGTYP_ID: TARGET} if targets is None else targets, erechnung)
    ctx = RunContext(conf=conf, secrets=secrets, renderer=renderer or FakeRenderer(),
                     ledger=Ledger(ledger_path or tmp_path / "ledger.json"), outbox=tmp_path / "ausgang",
                     log=lambda line: None,
                     fetch_suggestions=suggestions or (lambda *a, **k: []),
                     fetch_bounces=bounces or (lambda *a, **k: []))
    if fetch is not None:
        ctx.fetch = fetch
    if send is not None:
        ctx.send = send
    return ctx


def fetch_from(raw_by_account: dict):
    """Fetch-Double: liefert vorgegebene Rohmails je Postfach an das erste Profil."""
    def fetch(account, password, profiles, settings, log=None, should_stop=None):
        for raw in raw_by_account.get(account.id, []):
            yield profiles[0], raw
    return fetch
