"""Stufe 3d: Anleitung mit Quelle im Repo, fester Download-Link, zweite Installer-Datei, Kontakt im Datenschutzhinweis.

Schlüssel entstehen im Testlauf, ISCC ist eine Attrappe, kein Installer wird gestartet, nichts geht ins Netz."""

from __future__ import annotations

import re
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from belegbot import config as cfg
from belegbot import neuerungen, update
from scripts import leak_gate
from scripts import update_schluessel as werkzeug
from tests.test_stufe2d1 import _git
from tests.test_stufe2v import WORT, _eintragen, _release, eingabe, ordner, schluessel, stick  # noqa: F401 – Fixtures
from tests.update_hilfe import ERSATZ, HAUPT, oeffentlich

ROOT = Path(__file__).resolve().parents[1]
ANLEITUNG = ROOT / "anleitung"
KOPIE = "BelegBot-Setup-win64.exe"
FESTER_LINK = f"https://github.com/eyeCatcher77/belegbot-releases/releases/latest/download/{KOPIE}"


def _text(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


# ---------- 1 Anleitung ----------
def test_guide_is_exactly_what_its_source_builds(tmp_path):
    ziel = tmp_path / "index.html"
    subprocess.run([sys.executable, str(ANLEITUNG / "bauen.py"), str(ziel)], check=True, timeout=60)
    assert ziel.read_bytes() == (ROOT / "docs" / "index.html").read_bytes(), \
        "docs/index.html ist veraltet: python anleitung/bauen.py docs/index.html"


def test_guide_shows_every_picture_and_highlights_stay_inside():
    quelle = _text("anleitung/index.html")
    bilder = {p.stem for p in (ANLEITUNG / "img").iterdir()}
    assert bilder == set(re.findall(r'img:"([^"]+)"', quelle)) and len(bilder) == 22
    stellen = re.findall(r"\{l:([\d.]+),t:([\d.]+),w:([\d.]+),h:([\d.]+)\}", quelle)
    assert len(stellen) >= 15
    for links, oben, breite, hoehe in (map(float, s) for s in stellen):
        assert links + breite <= 100 and oben + hoehe <= 100
    assert "Bilder mit Musterdaten. Die Bilder vom Installer stammen aus einer früheren Version." in quelle
    assert "teils aus früheren Versionen" not in quelle


@pytest.mark.parametrize("name, groesse", [("01-", (900, 760)), ("32-", (1140, 720)),
                                           *((f"{nr}-", (980, 700)) for nr in range(60, 69))])
def test_program_pictures_keep_their_size(name, groesse):
    pfad, = (ANLEITUNG / "img").glob(f"{name}*.png")
    assert struct.unpack(">II", pfad.read_bytes()[16:24]) == groesse


def test_guide_and_pictures_are_on_the_publication_list():
    inventar = leak_gate.lade_inventar()
    namen = [n for n in _git(ROOT, "ls-files").splitlines()
             if n.startswith(("anleitung/", "docs/index", "bilder/", ".gitattributes"))]
    assert len(namen) >= 27
    for name in namen:
        assert leak_gate.inventar_fehler(name, (ROOT / name).read_bytes(), inventar) == "", name


def test_line_endings_of_the_guide_are_never_converted():
    assert "docs/index.html -text" in _text(".gitattributes").splitlines()
    assert _git(ROOT, "check-attr", "text", "--", "docs/index.html").endswith("text: unset")
    assert b"\r\n" not in (ROOT / "docs" / "index.html").read_bytes()


# ---------- 2 fester Download-Link ----------
@pytest.mark.parametrize("name", ["README.md", "anleitung/index.html", "docs/index.html"])
def test_download_link_is_fixed_and_names_no_version(name):
    text = _text(name)
    assert text.count(FESTER_LINK) == 1
    assert not re.search(r"releases/download/|BelegBot-Setup-\d|releases/tag/", text)


def test_start_page_offers_download_and_guide_without_a_version():
    text = _text("README.md")
    assert f"### [⬇ BelegBot für Windows herunterladen]({FESTER_LINK})\n" in text
    assert "https://eyecatcher77.github.io/belegbot-releases/" in text


# ---------- 3 zweite Installer-Datei ----------
def test_package_holds_two_identical_installers(tmp_path):
    (tmp_path / "aus").mkdir()
    (tmp_path / "aus" / KOPIE).write_bytes(b"alte Kopie")
    lauf, aus = _release(tmp_path, schluessel=oeffentlich(HAUPT, ERSATZ))
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr
    mit_version = f"BelegBot-Setup-{cfg.VERSION}.exe"
    assert {p.name for p in aus.iterdir()} == {mit_version, KOPIE, "angaben.json"}
    assert (aus / KOPIE).read_bytes() == (aus / mit_version).read_bytes()
    angaben = update.angaben_lesen((aus / "angaben.json").read_bytes())
    assert angaben.installer_url.endswith(f"/v{cfg.VERSION}/{mit_version}")               # Update-Suche wie bisher


@pytest.fixture
def paket(schluessel, ordner, eingabe, monkeypatch, capsys):  # noqa: F811
    """(Ordner, Inhalt des Installers, Aufruf zum Unterschreiben); das Kennwort ist immer richtig."""
    pfad, offen = schluessel
    _eintragen(monkeypatch, offen)

    def unterschreiben():
        eingabe[:] = [WORT]
        return werkzeug.main(["unterschreiben", "--schluessel", str(pfad), str(ordner)])
    return ordner, (ordner / "BelegBot-Setup-99.0.0.exe").read_bytes(), unterschreiben


def test_upload_command_names_both_installers(paket, capsys):
    ablage, inhalt, unterschreiben = paket
    (ablage / KOPIE).write_bytes(inhalt)
    assert unterschreiben() == 0
    befehl, = (z for z in capsys.readouterr().out.splitlines() if "gh release create" in z)
    for name in ("BelegBot-Setup-99.0.0.exe", KOPIE, "version.json"):
        assert f"'{ablage.resolve() / name}'" in befehl
    assert werkzeug.main(["pruefen", str(ablage)]) == 0


@pytest.mark.parametrize("fall, grund", [("fehlt", "fehlt"), ("anders", "nicht gleich"), ("gekuerzt", "nicht gleich")])
def test_missing_or_different_copy_stops_signing_and_checking(paket, capsys, fall, grund):
    ablage, inhalt, unterschreiben = paket

    def verderben():
        (ablage / KOPIE).unlink(missing_ok=True)
        if fall != "fehlt":
            (ablage / KOPIE).write_bytes(inhalt[:-1] + (b"" if fall == "gekuerzt" else b"\x00"))
    verderben()
    assert unterschreiben() == 1
    aus = capsys.readouterr().out
    assert KOPIE in aus and grund in aus and "gh release" not in aus and not (ablage / "version.json").exists()
    (ablage / KOPIE).write_bytes(inhalt)
    assert unterschreiben() == 0
    verderben()
    capsys.readouterr()
    assert werkzeug.main(["pruefen", str(ablage)]) == 1
    aus = capsys.readouterr().out
    assert KOPIE in aus and grund in aus


# ---------- 4 Texte ----------
def test_privacy_notice_says_what_happens_to_mails():
    kontakt = _text("DATENSCHUTZ.md").partition("\nKontakt: ")[2].partition("\n## ")[0]
    assert ("Wenn Sie an belegbot@mail.de schreiben, werden Ihre Adresse und Ihre Nachricht nur zur Beantwortung "
            "verwendet und danach gelöscht.") in kontakt


def test_news_for_0_20_1():
    eintrag = next(e for e in neuerungen.laden() if e.version == "0.20.1")
    assert list(eintrag.saetze) == [
        "Auf der Projektseite gibt es jetzt eine Anleitung mit Bildern zum Durchklicken.",
        "Der Datenschutzhinweis sagt jetzt auch, was mit E-Mails an die Kontaktadresse geschieht.",
        "An der Bedienung ändert sich mit dieser Version nichts."]


def test_guides_for_the_publisher_name_the_new_steps():
    release = _text("docs/RELEASE.md")
    assert KOPIE in release and "anleitung\\bauen.py" in release and "scripts\\freigabeliste.txt" in release
    assert "gehen beim nächsten Export verloren" in _text("docs/VEROEFFENTLICHUNG.md")
