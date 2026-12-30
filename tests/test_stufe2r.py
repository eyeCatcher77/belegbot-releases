"""Stufe 2r: Herausgeber, Deinstallation samt Kennwörtern, Datenschutzerklärung, Lizenztexte.

Der Anmeldeinformationsspeicher ist immer eine Attrappe, der Installer wird nie gestartet, nichts geht ins Internet.
"""

from __future__ import annotations

import ast
import hashlib
import io
import re
import shutil
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices, QTextDocument
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QPushButton, QTextBrowser

from belegbot import cli
from belegbot import config as cfg
from belegbot.ui import widgets
from belegbot.ui.widgets import AboutDialog
from tests.test_assistent import _wizard
from tests.test_release_paket import build  # noqa: F401 – Fixture
from tests.test_stufe2v import _release
from tests.test_ui_accessibility import _unnamed

ROOT = Path(__file__).resolve().parents[1]
ISS = (ROOT / "installer" / "belegbot.iss").read_text(encoding="ascii")
PLATZHALTER = "[DATENSCHUTZ-KONTAKT]"
FREMD = "erfundenes-anderes-programm"


# ---------- Installer ----------
def test_publisher_is_belegbot_and_copyright_stays():
    assert re.search(r"^AppPublisher=BelegBot$", ISS, re.M)
    assert "Stefan" not in ISS
    assert "Copyright (c) 2026 Stefan Diller" in (ROOT / "LICENSE").read_text(encoding="utf-8")


def test_uninstall_deletes_credentials_only_after_no_and_before_the_program_is_gone():
    code = ISS.split("[Code]", 1)[1]
    frage = code[code.index("procedure EinstellungenLoeschen"):code.index("procedure CurUninstallStepChanged")]
    schritt = code[code.index("procedure CurUninstallStepChanged"):]
    # still: raus, bevor gefragt oder gelöscht wird; danach nur im Zweig „Nein“
    assert frage.index("UninstallSilent") < frage.index("Exit;") < frage.index("MsgBox") < frage.index("= IDNO")
    assert frage.index("= IDNO") < frage.index("--deinstallieren-aufraeumen") < frage.index("DelTree")
    assert ISS.count("'--deinstallieren-aufraeumen'") == 1
    assert "--deinstallieren-aufraeumen" not in ISS.split("[Code]", 1)[0]          # nie ohne Rückfrage
    # usUninstall läuft, solange BelegBot.exe noch da ist (usPostUninstall wäre zu spät)
    assert re.search(r"= usUninstall then\s+EinstellungenLoeschen", schritt)
    assert "Kennw'#246'rter werden ebenfalls gel'#246'scht" in frage and "bleiben erhalten" in frage
    assert "bleiben in beiden" not in frage


def test_installer_brings_privacy_and_licence_texts():
    # aus dem Build-Ordner: fehlt die Datei dort, bricht Inno Setup ab
    assert r'Source: "{#Quelle}\_internal\DATENSCHUTZ.md"; DestDir: "{app}"' in ISS
    assert 'Source: "{#Quelle}\\*"' in ISS                                        # mit _internal\lizenzen


# ---------- Aufräumen im Anmeldeinformationsspeicher ----------
class _Win32Cred:
    """Attrappe für win32cred: Zielname → Benutzername. ``CredEnumerate`` filtert wie Windows (Name oder Anfang*)."""
    CRED_TYPE_GENERIC = 1

    def __init__(self, eintraege, gesperrt=()):
        self.eintraege, self.gesperrt, self.filter = dict(eintraege), set(gesperrt), []

    def CredEnumerate(self, Filter=None, Flags=0):  # noqa: N802, N803 – Windows-Namen
        self.filter.append(Filter)
        assert Filter, "ohne Filter kämen auch fremde Kennwörter in den Speicher"
        passt = (lambda n: n.startswith(Filter[:-1])) if Filter.endswith("*") else (lambda n: n == Filter)
        treffer = [{"TargetName": n, "UserName": u, "Type": 1} for n, u in self.eintraege.items() if passt(n)]
        if not treffer:
            fehler = OSError("nicht gefunden")
            fehler.winerror = 1168
            raise fehler
        return treffer

    def CredDelete(self, TargetName, Type, Flags=0):  # noqa: N802, N803
        assert Type == self.CRED_TYPE_GENERIC
        if TargetName in self.gesperrt:
            raise OSError("gesperrt")
        del self.eintraege[TargetName]


def _eintraege(dienst):
    """So legt keyring sie ab: der jüngste unter dem Dienstnamen, alle früheren als „<Schlüssel>@<Dienst>“."""
    alt = [f"postfach:{i}" for i in ("a", "b")] + ["zieladresse:firma-1:rechnungseingang", "zieladresse:altbestand",
                                                   "erechnung:firma:firma-1"]
    return {dienst: "postfach:c", **{f"{k}@{dienst}": k for k in alt}}


@pytest.fixture
def speicher(monkeypatch):
    def setzen(eintraege, **kw):
        fake = _Win32Cred(eintraege, **kw)
        monkeypatch.setattr("belegbot.secret_store._win32cred", lambda: fake)
        return fake
    return setzen


def _aufraeumen():
    out = io.StringIO()
    return cli.run_cli(["--deinstallieren-aufraeumen"], out=out), out.getvalue()


def test_cleanup_removes_only_belegbots_own_entries(monkeypatch, speicher):
    fremd = {FREMD: "postfach:c", f"postfach:a@{FREMD}": "postfach:a", "BelegBot-test-0123456789ab": "postfach:c",
             "postfach:a@BelegBot-test-0123456789ab": "postfach:a", "BelegBotX": "jemand",
             "jemand@BelegBot": "jemand", "zieladresse:x@BelegBotX": "zieladresse:x"}
    fake = speicher({**_eintraege("BelegBot"), **fremd})
    monkeypatch.delenv("BELEGBOT_HOME")                                           # echter Dienstname, Attrappe als Speicher
    code, text = _aufraeumen()
    assert (code, fake.eintraege) == (0, fremd)
    assert "6 Einträge" in text and "postfach" not in text                        # keine Kennungen in der Ausgabe
    assert _aufraeumen()[0] == 0 and fake.eintraege == fremd                      # nichts mehr da: kein Fehler


def test_cleanup_in_test_mode_stays_in_the_test_namespace(speicher):
    dienst = cfg.keyring_service()
    assert dienst.startswith("BelegBot-test-")
    fake = speicher({**_eintraege("BelegBot"), **_eintraege(dienst)})
    assert _aufraeumen()[0] == 0
    assert fake.eintraege == _eintraege("BelegBot") and "BelegBot" not in fake.filter


def test_cleanup_reports_what_it_could_not_delete(speicher):
    dienst = cfg.keyring_service()
    fake = speicher(_eintraege(dienst), gesperrt={dienst})
    code, text = _aufraeumen()
    assert code == 1 and list(fake.eintraege) == [dienst] and "nicht" in text


def test_cleanup_is_a_command_line_action():
    assert "--deinstallieren-aufraeumen" in cli.ACTIONS


# ---------- Platzhalter-Sperre im Release-Skript ----------
def _paket(tmp_path, build, text, *args):  # noqa: F811
    """Seit 2v verlangt das Skript eingetragene Schlüssel: Es läuft in einer Kopie, nur dort steht ein Musterschlüssel."""
    (build / "_internal" / "DATENSCHUTZ.md").write_text(text, encoding="utf-8")
    return _release(tmp_path, *args, schluessel=("ab" * 32,), build=build)


def test_release_stops_while_the_contact_is_a_placeholder(tmp_path, build):  # noqa: F811
    lauf, aus = _paket(tmp_path, build, f"Kontakt: {PLATZHALTER}")
    assert lauf.returncode != 0 and "DATENSCHUTZ-KONTAKT" in lauf.stdout + lauf.stderr
    assert not aus.exists()


def test_release_runs_with_a_real_contact(tmp_path, build):  # noqa: F811
    lauf, aus = _paket(tmp_path, build, "Kontakt: datenschutz@example.invalid")
    assert lauf.returncode == 0 and (aus / "angaben.json").is_file(), lauf.stdout + lauf.stderr
    assert "unterschreiben --schluessel" in lauf.stdout                            # hochladen erst danach (2v)


def test_test_package_is_built_but_never_offered_for_upload(tmp_path, build):  # noqa: F811
    lauf, aus = _paket(tmp_path, build, f"Kontakt: {PLATZHALTER}", "-Testpaket")
    assert lauf.returncode == 0 and (aus / "angaben.json").is_file(), lauf.stdout + lauf.stderr
    assert "TESTPAKET" in lauf.stdout and "gh release" not in lauf.stdout


# ---------- Lizenztexte ----------
def test_full_lgpl_and_gpl_texts_go_into_the_build():
    ordner = ROOT / "lizenzen" / "Qt-PySide6"
    lgpl = (ordner / "LGPL-3.0.txt").read_text(encoding="utf-8")
    gpl = (ordner / "GPL-3.0.txt").read_text(encoding="utf-8")
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in lgpl and "6. Revised Versions of the GNU Lesser" in lgpl
    assert "GNU GENERAL PUBLIC LICENSE" in gpl and "17. Interpretation of Sections 15 and 16." in gpl
    assert "END OF TERMS AND CONDITIONS" in gpl
    summen = {"LGPL-3.0.txt": "e3a994d82e644b03a792a930f574002658412f62407f5fee083f2555c5f23118",
              "GPL-3.0.txt": "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"}
    for name, summe in summen.items():                                             # Wortlaut wie bei gnu.org
        roh = (ordner / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(roh).hexdigest() == summe, name
    spec = (ROOT / "belegbot.spec").read_text(encoding="utf-8")
    assert "lizenzen/Qt-PySide6" in spec and "DATENSCHUTZ.md" in spec
    assert r"_internal\lizenzen\Qt-PySide6" in (ROOT / "NOTICE").read_text(encoding="utf-8")


# ---------- Datenschutzerklärung und Anzeige ----------
@pytest.fixture
def kein_browser(monkeypatch):
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: pytest.fail(f"nach außen geöffnet: {url}"))


@pytest.fixture
def gezeigt(monkeypatch, kein_browser):
    dialoge = []
    monkeypatch.setattr(widgets.DatenschutzDialog, "exec", lambda self: dialoge.append(self) or 0)
    return dialoge


def _klartext(markdown):
    doc = QTextDocument()
    doc.setMarkdown(markdown)
    return doc.toPlainText()


def test_dialog_text_equals_the_file(qapp, kein_browser):
    dialog = widgets.DatenschutzDialog()
    feld = dialog.findChild(QTextBrowser, "datenschutz_text")
    datei = (ROOT / "DATENSCHUTZ.md").read_text(encoding="utf-8")
    assert feld.toPlainText() == _klartext(datei) and len(feld.toPlainText()) > 1500
    assert not feld.openExternalLinks() and not feld.openLinks()
    assert _unnamed(dialog) == []


def test_dialog_reads_the_shipped_file(qapp, tmp_path, monkeypatch, kein_browser):
    shutil.copytree(ROOT / "assets", tmp_path / "assets")
    monkeypatch.setattr("belegbot.app_icon.resource_root", lambda: tmp_path)
    (tmp_path / "DATENSCHUTZ.md").write_text("# Erfundene Fassung", encoding="utf-8")
    assert widgets.DatenschutzDialog().text.toPlainText() == "Erfundene Fassung"
    (tmp_path / "DATENSCHUTZ.md").unlink()                                         # fehlt: Klartext statt Absturz
    assert "fehlt" in widgets.DatenschutzDialog().text.toPlainText()


def test_about_button_and_assistant_link_open_it(qapp, tmp_path, gezeigt):
    dialog = AboutDialog()
    knopf = dialog.findChild(QPushButton, "about_datenschutz_button")
    assert knopf.text() == "Datenschutzerklärung" and not knopf.autoDefault()
    QTest.mouseClick(knopf, Qt.MouseButton.LeftButton)
    wiz = _wizard(tmp_path)
    link = wiz.findChild(QLabel, "assistent_datenschutz_link")
    assert wiz.name == "willkommen" and link.accessibleName() == "Datenschutzerklärung"
    assert link.textInteractionFlags() & Qt.TextInteractionFlag.LinksAccessibleByKeyboard
    assert not link.openExternalLinks()
    link.linkActivated.emit("datenschutz")
    assert len(gezeigt) == 2
    wiz.close()


def test_privacy_code_never_opens_a_url():
    baum = ast.parse((ROOT / "belegbot" / "ui" / "widgets.py").read_text(encoding="utf-8"))
    klasse = next(k for k in baum.body if isinstance(k, ast.ClassDef) and k.name == "DatenschutzDialog")
    assert "openUrl" not in ast.unparse(klasse) and "http" not in ast.unparse(klasse)


def test_privacy_statement_names_every_connection_and_place():
    text = (ROOT / "DATENSCHUTZ.md").read_text(encoding="utf-8")
    for wort in ("kein technischer Support", "keine Telemetrie", "GitHub", "IP-Adresse", "PayPal", "Microsoft Edge",
                 "DATEV", "DNS", "Thunderbird", r"%APPDATA%\BelegBot", r"%LOCALAPPDATA%\BelegBot",
                 "Anmeldeinformationsverwaltung", "90 Tage", "Einstellungen löschen", "NOTICE", "Stand:"):
        assert wort in text, wort
    assert PLATZHALTER in text or re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text)       # Platzhalter oder echte Adresse
    assert "(DATENSCHUTZ.md)" in (ROOT / "README.md").read_text(encoding="utf-8")
    technik = (ROOT / "docs" / "TECHNIK.md").read_text(encoding="utf-8")
    assert "(../DATENSCHUTZ.md)" in technik.split("\n## Datenschutz\n", 1)[1].split("\n## ", 1)[0]


def test_versions_match():
    assert f'version = "{cfg.VERSION}"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f"Stand {cfg.VERSION}," in (ROOT / "docs" / "TECHNIK.md").read_text(encoding="utf-8")
