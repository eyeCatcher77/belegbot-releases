"""Stufe 2v: Updates nur mit gültiger Unterschrift, Schlüsselwerkzeug, Installer (Installieren, Aktualisieren,
Reparieren), eindeutige Exit-Codes von ``--beenden``, Windows-Aufgabe nach einer Neuinstallation.

Nur 127.0.0.1, alle Schlüssel entstehen im Testlauf, kein Installer wird gestartet."""

from __future__ import annotations

import base64
import getpass
import hashlib
import io
import json
import logging
import re
import shutil
import subprocess
import sys
import tempfile
import warnings
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtWidgets import QMessageBox

from belegbot import betrieb, cli, update
from belegbot import config as cfg
from belegbot import models as m
from belegbot.store import load_config, save_config
from belegbot.ui import tray
from belegbot.ui import update as uu
from belegbot.ui.setup_window import SetupWindow
from scripts import leak_gate
from scripts import update_schluessel as werkzeug
from tests.test_mandant_ui import _window
from tests.test_update import PAKET, _warten, gestartet, paths, release, temp  # noqa: F401 – Fixtures
from tests.update_hilfe import ERSATZ, FREMD, HAUPT, KONTEXT, b64, oeffentlich, umschlag

ROOT = Path(__file__).resolve().parents[1]
ISS = (ROOT / "installer" / "belegbot.iss").read_text(encoding="ascii")
ECHT = update.VERSION_URL.partition("latest/")[0] + "download/v99.0.0/BelegBot-Setup-99.0.0.exe"
GUT = {"version": "99.0.0", "datum": "2027-01-15", "installer_url": ECHT, "sha256": "a" * 64, "groesse": 5,
       "hinweis": "Muster"}
WORT = "Muster-Kennwort 2027"                                                              # leak-gate: ok (erfunden)


def _quelle(*schluessel):
    return update.Quelle(schluessel=oeffentlich(*schluessel))


# ---------- Unterschrift ----------
@pytest.mark.parametrize("schluessel", [HAUPT, ERSATZ], ids=["haupt", "ersatz"])
def test_each_built_in_key_is_enough(schluessel):
    roh = umschlag(GUT, schluessel)
    angebot = update.angebot_lesen(roh, _quelle(HAUPT, ERSATZ))
    assert angebot.version == "99.0.0" and angebot.hinweis == "Muster" and angebot.umschlag == roh.decode()


@pytest.mark.parametrize("feld", sorted(GUT))
def test_one_changed_byte_in_any_field_is_rejected(feld):
    roh = json.dumps(GUT).encode("utf-8")
    stelle = roh.index(json.dumps(GUT[feld]).encode("utf-8"), roh.index(f'"{feld}"'.encode()))
    stelle += 0 if feld == "groesse" else 1
    anders = bytearray(roh)
    anders[stelle] ^= 1
    assert update.angebot_lesen(umschlag(roh), _quelle(HAUPT)).version == "99.0.0"
    with pytest.raises(update.UnterschriftFehler):
        update.angebot_lesen(umschlag(roh, angaben=b64(bytes(anders))), _quelle(HAUPT))


def _unterschrift():
    return HAUPT.sign(KONTEXT + json.dumps(GUT).encode("utf-8")).signature


@pytest.mark.parametrize("roh", [
    umschlag(GUT, FREMD),
    umschlag(GUT, kontext=b""),
    umschlag(GUT, kontext=b"BelegBot-Update-v2\n"),
    umschlag(GUT, unterschrift=b64(_unterschrift()[:-1])),
    umschlag(GUT, unterschrift=b64(_unterschrift() * 2)),
    umschlag(GUT, unterschrift=b64(bytes(64))),
    umschlag(GUT, unterschrift=""),
    umschlag(GUT, unterschrift=None),
    umschlag(GUT, unterschrift=[b64(_unterschrift())]),
    umschlag(GUT, unterschrift=b64(_unterschrift()) + "\n"),
    umschlag(GUT, unterschrift=" " + b64(_unterschrift())),
    umschlag(GUT, zusatz=1),
    json.dumps({"angaben": b64(json.dumps(GUT).encode())}).encode(),
    json.dumps(GUT).encode(),                                                              # Format bis 0.17
    json.dumps({**GUT, **json.loads(umschlag(GUT))}).encode(),
    umschlag(GUT)[:-1] + f', "unterschrift": "{b64(_unterschrift())}"}}'.encode(),          # Feld doppelt
    umschlag(GUT)[:-1] + b', "angaben": "e30="}',
    b"\xef\xbb\xbf" + umschlag(GUT),
    umschlag(GUT) + b" " * (16 * 1024),
    b"", b"null", b"[]", b"[" * 9000, b"\xff\xfe",
], ids=range(24))
def test_everything_without_a_valid_signature_is_rejected(roh):
    with pytest.raises(update.UnterschriftFehler) as info:
        update.angebot_lesen(roh, _quelle(HAUPT, ERSATZ))
    assert str(info.value) == update.UNTERSCHRIFT_UNGUELTIG


def test_signature_is_checked_before_the_content_is_read(monkeypatch):
    monkeypatch.setattr(update, "angebot_aus", lambda *_a: pytest.fail("Inhalt vor der Unterschrift ausgewertet"))
    with pytest.raises(update.UnterschriftFehler):
        update.angebot_lesen(umschlag(GUT, FREMD), _quelle(HAUPT))


def test_signed_but_ambiguous_content_is_rejected():
    doppelt = json.dumps(GUT).encode()[:-1] + b', "version": "100.0.0"}'
    for angaben in (doppelt, b"[]", b"{}", b"\xff"):
        with pytest.raises(update.UpdateFehler, match="Versionsdatei"):
            update.angebot_lesen(umschlag(angaben), _quelle(HAUPT))


@pytest.mark.parametrize("schluessel", ["", "00", "0" * 64, "01" + "0" * 62, "zz" * 32, None, b"x" * 32, 5])
def test_unusable_keys_never_accept_anything(schluessel):
    q = update.Quelle(schluessel=(schluessel,))
    for unterschrift in (bytes(64), b"\x01" + bytes(63), _unterschrift()):
        with pytest.raises(update.UpdateFehler):
            update.angebot_lesen(umschlag(GUT, unterschrift=b64(unterschrift)), q)


@pytest.mark.parametrize("fall", ["fremd", "alt", "veraendert"])
def test_search_without_valid_signature_loads_and_remembers_nothing(release, temp, caplog, fall):  # noqa: F811
    angaben = release.daten
    release.antworten["/version.json"] = {
        "fremd": umschlag(angaben, FREMD), "alt": json.dumps(angaben).encode(),
        "veraendert": umschlag(angaben, angaben=b64(json.dumps({**angaben, "version": "99.0.1"}).encode()))}[fall]
    with pytest.raises(update.UnterschriftFehler):
        update.suchen(von_hand=True)
    assert update.stand_laden().angebot is None and update.sichtbares_angebot() is None
    assert [a[0] for a in release.abrufe] == ["/version.json"] and list(temp.iterdir()) == []
    assert "Unterschrift" in caplog.text


def test_older_or_same_signed_version_is_no_offer(release):  # noqa: F811
    for version in (cfg.VERSION, "0.0.1"):
        release.setzen(version=version)
        assert update.suchen() is None and update.sichtbares_angebot() is None


# ---------- Gemerktes Angebot, Austausch zwischen Laden und Starten ----------
def test_remembered_offer_is_checked_again(release, monkeypatch):  # noqa: F811
    update.suchen()
    gut = update.stand_laden().angebot
    assert isinstance(gut, str) and update.sichtbares_angebot().version == "99.0.0"
    for falsch in (umschlag(release.daten, FREMD).decode(), dict(release.daten), json.dumps(release.daten), "\ud800", 5,
                   gut.replace('"angaben": "', '"angaben": "AAAA')):
        update.stand_datei().write_text(json.dumps({"letzte_pruefung": 1, "spaeter": "", "angebot": falsch}),
                                        encoding="utf-8")
        assert update.sichtbares_angebot() is None, falsch
    stand = update.stand_laden()
    stand.angebot = gut
    update.stand_speichern(stand)
    assert update.sichtbares_angebot() is not None
    monkeypatch.setattr(update, "QUELLE", replace(update.QUELLE, schluessel=oeffentlich(ERSATZ)))    # Schlüssel getauscht
    assert update.sichtbares_angebot() is None


def test_exchanged_offer_is_never_downloaded(release, temp):  # noqa: F811
    angebot = update.suchen()
    for falsch in (replace(angebot, sha256="0" * 64), replace(angebot, umschlag=""),
                   replace(angebot, version="99.0.1"), replace(angebot, installer_url=ECHT)):
        with pytest.raises(update.UnterschriftFehler):
            update.herunterladen(falsch)
    assert [a[0] for a in release.abrufe] == ["/version.json"] and list(temp.iterdir()) == []


@pytest.mark.parametrize("fall", ["angebot", "beides", "installer", "schluessel", "version", "weg"])
def test_exchange_between_download_and_start_is_noticed(release, temp, gestartet, monkeypatch, fall):  # noqa: F811
    paket = update.herunterladen(update.suchen())
    fremd = b"fremdes Programm"
    if fall in ("beides", "installer"):
        paket.pfad.write_bytes(fremd)
    if fall in ("angebot", "beides"):
        paket = replace(paket, angebot=replace(paket.angebot, sha256=hashlib.sha256(fremd).hexdigest(),
                                               groesse=len(fremd)))
    if fall == "schluessel":
        monkeypatch.setattr(update, "QUELLE", replace(update.QUELLE, schluessel=()))
    if fall == "version":
        monkeypatch.setattr(cfg, "VERSION", "99.0.0")
    if fall == "weg":
        paket.pfad.unlink()
    with pytest.raises(update.UpdateFehler):
        update.installer_starten(paket, "tray")
    assert gestartet == [] and list(temp.iterdir()) == []


@pytest.mark.skipif(sys.platform != "win32", reason="Dateisperren gibt es so nur unter Windows")
def test_installer_cannot_be_exchanged_between_check_and_start(release, temp, monkeypatch):  # noqa: F811
    paket = update.herunterladen(update.suchen())
    versuche = []

    def popen(_args, **_kw):
        for tun in (lambda: paket.pfad.write_bytes(b"x"), paket.pfad.unlink,
                    lambda: paket.pfad.parent.rename(temp / "anders")):
            with pytest.raises(OSError):
                tun()
            versuche.append(1)
    monkeypatch.setattr(update.subprocess, "Popen", popen)
    update.installer_starten(paket, "tray")
    assert len(versuche) == 3 and paket.pfad.read_bytes() == PAKET


@pytest.mark.skipif(sys.platform != "win32", reason="Windows-Programm")
def test_locked_file_can_still_be_started(tmp_path):
    kopie = tmp_path / "where.exe"
    shutil.copy2(Path(update.os.environ["SystemRoot"]) / "System32" / "where.exe", kopie)
    with update._unveraenderbar(kopie):
        assert subprocess.run([str(kopie), "cmd.exe"], capture_output=True, timeout=30).returncode == 0


# ---------- Ohne Schlüssel ----------
def test_shipped_keys_are_well_formed_and_the_only_source():
    assert isinstance(cfg.UPDATE_SCHLUESSEL, tuple) and len(cfg.UPDATE_SCHLUESSEL) == 2      # leer war bis 2w erlaubt
    assert all(re.fullmatch(r"[0-9a-f]{64}", s) for s in cfg.UPDATE_SCHLUESSEL)
    assert len(set(cfg.UPDATE_SCHLUESSEL)) == len(cfg.UPDATE_SCHLUESSEL)
    assert update.Quelle().schluessel is cfg.UPDATE_SCHLUESSEL and update.Quelle().url == update.VERSION_URL


@pytest.fixture
def ohne(release, monkeypatch):  # noqa: F811
    update.suchen()
    release.abrufe.clear()
    monkeypatch.setattr(update, "QUELLE", replace(update.QUELLE, schluessel=()))
    return release


def test_without_keys_nothing_is_requested(ohne):
    assert not update.eingerichtet() and update.sichtbares_angebot() is None
    for tun in (update.suchen, lambda: update.suchen(von_hand=True), lambda: update.versionsdatei_holen(update.QUELLE)):
        with pytest.raises(update.UpdateFehler) as info:
            tun()
        assert str(info.value) == update.KEINE_SCHLUESSEL
    assert ohne.abrufe == []


def test_without_keys_window_does_not_search_and_settings_say_why(qapp, paths, ohne, tmp_path):  # noqa: F811
    win = _window(paths)
    update.stand_speichern(replace(update.stand_laden(), letzte_pruefung=0.0))              # wäre sonst fällig
    assert not uu.UpdateSteuerung(win).takt() and win.update_banner is None
    setup = SetupWindow(tmp_path / "neu.json", task_runner=lambda _a: (1, ""))
    assert setup.lbl_update.text() == uu.NICHT_EINGERICHTET
    assert not setup.btn_update.isEnabled() and not setup.ck_update.isEnabled() and not setup.ck_update.isChecked()
    assert setup.conf.settings.update_suchen                                               # Einstellung bleibt
    setup.close()
    assert ohne.abrufe == []


def test_no_environment_variable_or_setting_adds_a_key():
    fremd = oeffentlich(FREMD)[0]
    daten = cfg.app_data_dir()
    daten.mkdir(parents=True)
    for name in ("config.json", "update.json", "schluessel.json"):
        (daten / name).write_text(json.dumps({"UPDATE_SCHLUESSEL": [fremd], "schluessel": [fremd],
                                              "settings": {"update_schluessel": [fremd], "schluessel": fremd}}))
    umgebung = {n: fremd for n in ("UPDATE_SCHLUESSEL", "BELEGBOT_UPDATE_SCHLUESSEL", "BELEGBOT_SCHLUESSEL")}
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from belegbot import update, config; "
            "print(config.UPDATE_SCHLUESSEL == update.QUELLE.schluessel, sys.argv[2] in update.QUELLE.schluessel)")
    lauf = subprocess.run([sys.executable, "-I", "-c", code, str(ROOT), fremd], capture_output=True, text=True,
                          env={**update.os.environ, **umgebung}, timeout=60)
    assert lauf.stdout.split() == ["True", "False"], lauf.stderr
    quelltext = Path(update.__file__).read_text(encoding="utf-8")
    assert quelltext.count("os.environ") == 1                                              # nur Umgebung des Installers
    assert "load_config" not in quelltext and "schluessel" not in " ".join(m.AppSettings.__dataclass_fields__)


def test_no_switch_on_the_command_line():
    text = cli.build_parser().format_help().lower()
    assert "schlüssel" not in text and "schluessel" not in text and "unterschrift" not in text


# ---------- Oberfläche ----------
def test_manual_search_names_the_bad_signature_in_plain_words(qapp, release, tmp_path):  # noqa: F811
    release.antworten["/version.json"] = umschlag(release.daten, FREMD)
    win = SetupWindow(tmp_path / "c.json", task_runner=lambda _a: (1, ""))
    win.btn_update.click()
    _warten(win.btn_update.isEnabled)
    assert win.lbl_update.text() == update.UNTERSCHRIFT_UNGUELTIG
    for wort in ("Ed25519", "Signatur", "JSON", "Hash"):
        assert wort not in update.UNTERSCHRIFT_UNGUELTIG
    win.close()


def test_exchanged_offer_shows_the_reason_and_starts_nothing(qapp, release, temp, gestartet):  # noqa: F811
    dialog = uu.DownloadDialog(replace(update.suchen(), sha256="0" * 64))
    dialog.show()
    _warten(lambda: dialog.btn_abbrechen.text() == "Schließen")
    assert dialog.lbl_text.text() == update.UNTERSCHRIFT_UNGUELTIG and dialog.paket is None and gestartet == []


def test_selftest_notices_a_missing_signature_check(monkeypatch):
    from nacl.signing import VerifyKey
    monkeypatch.setattr(VerifyKey, "verify", lambda self, daten, *_a: daten)
    out = io.StringIO()
    assert cli.run_cli(["--selbsttest-update"], out=out) == 1 and "Unterschrift" in out.getvalue()


# ---------- Schlüsselwerkzeug ----------
@pytest.fixture
def eingabe(monkeypatch):
    """Antworten auf die verdeckte Kennworteingabe; schnelle Ableitung nur im Test."""
    monkeypatch.setattr(werkzeug, "OPSLIMIT", werkzeug.OPSLIMIT_MIN)
    monkeypatch.setattr(werkzeug, "MEMLIMIT", werkzeug.MEMLIMIT_MIN)
    antworten: list = []
    monkeypatch.setattr(getpass, "getpass", lambda *_a, **_k: antworten.pop(0))
    return antworten


@pytest.fixture
def stick():
    """Wie ein USB-Stick außerhalb des Repos; ``tmp_path`` liegt im Repo, dort verweigert das Werkzeug jeden Schlüssel."""
    with tempfile.TemporaryDirectory(prefix="belegbot-stick-") as ordner:
        yield Path(ordner)


@pytest.fixture
def schluessel(stick, eingabe, capsys):
    pfad = stick / "haupt.belegbotkey"
    eingabe[:] = [WORT, WORT]
    assert werkzeug.main(["erzeugen", "--datei", str(pfad)]) == 0
    return pfad, re.search(r"\b[0-9a-f]{64}\b", capsys.readouterr().out).group(0)


def test_key_file_is_encrypted_and_only_the_public_key_is_shown(stick, eingabe, capsys, caplog):
    caplog.set_level(logging.DEBUG)
    pfad = stick /"haupt.belegbotkey"
    eingabe[:] = [WORT, WORT]
    assert werkzeug.main(["erzeugen", "--datei", str(pfad)]) == 0
    aus = "".join(capsys.readouterr())
    zeile, _, rest = pfad.read_text(encoding="ascii").partition("\n")
    daten = json.loads(rest)
    geheim = bytes(werkzeug.entsperren(pfad, WORT))
    assert zeile == werkzeug.KENNUNG and daten["ableitung"] == "argon2id"
    assert daten["opslimit"] and daten["memlimit"] and daten["salz"]
    assert re.findall(r"\b[0-9a-f]{64}\b", aus) == [daten["oeffentlich"]]
    alles = aus + caplog.text + pfad.read_text(encoding="ascii")
    for verboten in (WORT, geheim.hex(), b64(geheim), base64.b16encode(geheim).decode()):
        assert verboten not in alles


def test_shipped_derivation_is_strong():
    from nacl.pwhash import argon2id
    assert werkzeug.OPSLIMIT >= argon2id.OPSLIMIT_MODERATE and werkzeug.MEMLIMIT >= argon2id.MEMLIMIT_MODERATE


def test_key_file_is_never_overwritten(schluessel, eingabe):
    pfad, _ = schluessel
    vorher = pfad.read_bytes()
    eingabe[:] = [WORT, WORT]
    assert werkzeug.main(["erzeugen", "--datei", str(pfad)]) == 1 and pfad.read_bytes() == vorher
    assert len(eingabe) == 2                                                               # gar nicht erst gefragt


@pytest.mark.parametrize("antworten, grund", [
    (["kurz", "kurz"], "zu kurz"), (["elf-Zeichen", "elf-Zeichen"], "zu kurz"), (["", ""], "zu kurz"),
    ([WORT, WORT + "x"], "verschieden")])
def test_short_or_mistyped_password_creates_nothing(stick, eingabe, capsys, antworten, grund):
    eingabe[:] = list(antworten)
    assert werkzeug.main(["erzeugen", "--datei", str(stick / "a.belegbotkey")]) == 1
    assert list(stick.iterdir()) == [] and grund in capsys.readouterr().out


def test_repo_folders_and_other_endings_are_refused(tmp_path, stick, eingabe, capsys):
    anderes = stick / "anderes-repo"
    (anderes / ".git").mkdir(parents=True)
    (anderes / "tief").mkdir()
    for ziel, grund in ((ROOT / "x.belegbotkey", "Projektordner"), (ROOT / "tests" / "x.belegbotkey", "Projektordner"),
                        (ROOT / "docs" / ".." / "x.belegbotkey", "Projektordner"),
                        (tmp_path / "x.belegbotkey", "Projektordner"),
                        (anderes / "tief" / "x.belegbotkey", "Projektordner"),
                        (stick / "x.txt", "enden"), (stick / "gibt-es-nicht" / "x.belegbotkey", "gibt es nicht")):
        assert werkzeug.main(["erzeugen", "--datei", str(ziel)]) == 1, ziel
        assert not ziel.exists() and grund in capsys.readouterr().out, ziel


def test_password_is_no_argument_and_never_read_visibly(stick, monkeypatch, capsys):
    with pytest.raises(SystemExit):
        werkzeug.main(["erzeugen", "--datei", str(stick / "a.belegbotkey"), "--kennwort", WORT])
    capsys.readouterr()

    def sichtbar(*_a, **_k):                                                               # so warnt Python ohne Konsole
        warnings.warn("Can not control echo on the terminal.", getpass.GetPassWarning, stacklevel=2)
        return WORT
    monkeypatch.setattr(getpass, "getpass", sichtbar)
    assert werkzeug.main(["erzeugen", "--datei", str(stick / "a.belegbotkey")]) == 1
    aus = "".join(capsys.readouterr())
    assert list(stick.iterdir()) == [] and WORT not in aus and "nicht verdeckt" in aus


@pytest.fixture
def ordner(tmp_path):
    """Release-Ordner, wie ihn release-paket.ps1 ohne Unterschrift hinterlässt."""
    ziel = tmp_path / "release"
    ziel.mkdir()
    for name in ("BelegBot-Setup-99.0.0.exe", "BelegBot-Setup-win64.exe"):                 # gleiche Kopie seit 3d
        (ziel / name).write_bytes(PAKET)
    angaben = {**GUT, "sha256": hashlib.sha256(PAKET).hexdigest(), "groesse": len(PAKET)}
    (ziel / "angaben.json").write_bytes(json.dumps(angaben, indent=1).encode())
    return ziel


def _eintragen(monkeypatch, *oeffentliche):
    monkeypatch.setattr(cfg, "UPDATE_SCHLUESSEL", tuple(oeffentliche))


def test_signing_shows_the_facts_first_and_belegbot_accepts_the_result(schluessel, ordner, monkeypatch, capsys):
    pfad, offen = schluessel
    _eintragen(monkeypatch, *oeffentlich(FREMD), offen)
    vorher = []
    monkeypatch.setattr(getpass, "getpass", lambda *_a, **_k: vorher.append(capsys.readouterr().out) or WORT)
    assert werkzeug.main(["unterschreiben", "--schluessel", str(pfad), str(ordner)]) == 0
    for wort in ("99.0.0", "BelegBot-Setup-99.0.0.exe", hashlib.sha256(PAKET).hexdigest()):
        assert wort in vorher[0]
    nachher = capsys.readouterr().out
    assert "gh release create v99.0.0" in nachher and WORT not in nachher
    angebot = update.angebot_lesen((ordner / "version.json").read_bytes(), update.Quelle(schluessel=(offen,)))
    assert angebot.sha256 == hashlib.sha256(PAKET).hexdigest()
    assert werkzeug.main(["pruefen", str(ordner)]) == 0
    (ordner / "BelegBot-Setup-99.0.0.exe").write_bytes(PAKET + b"x")
    assert werkzeug.main(["pruefen", str(ordner)]) == 1


@pytest.mark.parametrize("fall", ["kennwort", "installer", "nicht-eingetragen", "testpaket", "schon-da", "fremder-name",
                                  "oeffentlich-getauscht"])
def test_signing_refuses_and_leaves_no_version_file(schluessel, ordner, eingabe, monkeypatch, capsys, fall):
    pfad, offen = schluessel
    _eintragen(monkeypatch, *([] if fall == "nicht-eingetragen" else [offen]))
    eingabe[:] = ["falsches Kennwort" if fall == "kennwort" else WORT]
    if fall == "installer":
        (ordner / "BelegBot-Setup-99.0.0.exe").write_bytes(PAKET[:-1] + b"X")
    if fall == "testpaket":
        (ordner / "TESTPAKET.txt").write_text("x")
    if fall == "schon-da":
        (ordner / "version.json").write_text("alt")
    if fall == "fremder-name":
        angaben = json.loads((ordner / "angaben.json").read_bytes())
        angaben["installer_url"] = ECHT.replace("Setup-99.0.0", "Setup-98.0.0")
        (ordner / "angaben.json").write_text(json.dumps(angaben))
    if fall == "oeffentlich-getauscht":
        _eintragen(monkeypatch, *oeffentlich(FREMD))
        kopf, _, rest = pfad.read_text().partition("\n")
        pfad.write_text(kopf + "\n" + json.dumps({**json.loads(rest), "oeffentlich": oeffentlich(FREMD)[0]}))
    assert werkzeug.main(["unterschreiben", "--schluessel", str(pfad), str(ordner)]) == 1
    grund = {"kennwort": "Kennwort ist falsch", "installer": "passt nicht zu den Angaben", "testpaket": "Testpaket",
             "nicht-eingetragen": "UPDATE_SCHLUESSEL", "schon-da": "schon unterschrieben",
             "fremder-name": "Download-Adresse", "oeffentlich-getauscht": "wurde verändert"}[fall]
    aus = capsys.readouterr().out
    assert grund in aus and "gh release" not in aus
    if fall == "schon-da":
        assert (ordner / "version.json").read_text() == "alt"
    else:
        assert not (ordner / "version.json").exists()


def test_damaged_key_files_end_with_a_plain_message(schluessel, ordner, eingabe, monkeypatch, capsys):
    pfad, offen = schluessel
    _eintragen(monkeypatch, offen)
    kopf, _, rest = pfad.read_text().partition("\n")
    gut = json.loads(rest)
    for inhalt in ("", "nichts", kopf, kopf + "\n{}", kopf + "\n[]", *(kopf + "\n" + json.dumps({**gut, **a}) for a in (
            {"memlimit": 2**62}, {"opslimit": 0}, {"salz": "!"}, {"ableitung": "x"}, {"geheim": "AAAA"}))):
        pfad.write_text(inhalt)
        eingabe[:] = [WORT]
        assert werkzeug.main(["unterschreiben", "--schluessel", str(pfad), str(ordner)]) == 1, inhalt
        assert "Traceback" not in capsys.readouterr().err


# ---------- Leak-Gate, .gitignore ----------
def test_leak_gate_finds_key_files_under_any_name(schluessel, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(leak_gate, "DENY_FILE", tmp_path / "fehlt")
    pfad, _ = schluessel
    inhalt = pfad.read_text()
    for name, daten in (("a.belegbotkey", inhalt.encode()), ("notiz.txt", inhalt.encode()), ("bild.png", inhalt.encode()),
                        ("b.md", ("Text\n\n  " + inhalt).encode()), ("c.txt", inhalt.encode("utf-8-sig")),
                        ("d.png", inhalt.encode("utf-16")), ("leer.belegbotkey", b"")):
        ziel = tmp_path / name
        ziel.write_bytes(daten)
        assert leak_gate.main([str(ziel)]) == 1, name
        assert "schluesseldatei" in capsys.readouterr().out, name
    assert leak_gate.KENNUNG_SCHLUESSEL == werkzeug.KENNUNG and werkzeug.ENDUNG == leak_gate.ENDUNG_SCHLUESSEL


def test_git_ignores_key_files():
    assert f"*{werkzeug.ENDUNG}" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()


# ---------- --beenden ----------
def test_exit_codes_of_beenden_are_distinct(qapp, monkeypatch):
    assert tray.LAEUFT_NOCH not in (0, 1, 2, 3)                                             # 1 = Absturz, 2/3 schon vergeben
    monkeypatch.setattr(tray, "BEENDEN_WARTEN", 0.2)
    assert cli.run_cli(["--beenden"], out=io.StringIO()) == 0
    with betrieb.lauf_sperre(wer="geplanter Lauf"):
        assert cli.run_cli(["--beenden"], out=io.StringIO()) == tray.LAEUFT_NOCH
    einzel = tray.Einzelinstanz(tray.instanz_name())                                        # läuft, antwortet aber nicht
    assert einzel.erste()
    try:
        assert cli.run_cli(["--beenden"], out=io.StringIO()) == tray.LAEUFT_NOCH
    finally:
        einzel.beenden()


def test_crash_of_beenden_is_not_mistaken_for_running(monkeypatch):
    from belegbot import __main__ as start
    monkeypatch.setattr(tray, "laufendes_beenden", lambda: 1 / 0)
    assert start.main(["--beenden"]) == 1


# ---------- Windows-Aufgabe ----------
class Aufgaben:
    """Attrappe für schtasks."""

    def __init__(self, an=False, fehler=False):
        self.an, self.fehler, self.aufrufe = an, fehler, []

    def __call__(self, args):
        self.aufrufe.append(args[1])
        if args[1] == "/Query":
            return (0, "") if self.an else (1, "")
        if self.fehler:
            return 1, "Zugriff verweigert"
        self.an = args[1] == "/Create"
        return 0, ""


def _start(settings, aufgaben, fertig=True, gebaut=True):
    gespeichert = []
    betrieb.aufgabe_beim_start(settings, fertig, lambda: gespeichert.append(settings.hintergrund), aufgaben, gebaut)
    return gespeichert


def test_missing_task_comes_back_after_reinstall(caplog):
    caplog.set_level(logging.INFO)
    s, aufgaben = m.AppSettings(hintergrund="an", hintergrund_stunden=5), Aufgaben()
    _start(s, aufgaben)
    assert aufgaben.an and aufgaben.aufrufe == ["/Query", "/Create"] and "wieder eingerichtet" in caplog.text
    _start(s, aufgaben)
    assert aufgaben.aufrufe[2:] == ["/Query"]                                               # vorhanden: nichts tun


def test_existing_setups_are_remembered_and_nothing_new_is_created():
    s, mit, ohne_aufgabe = m.AppSettings(), Aufgaben(an=True), Aufgaben()
    assert s.hintergrund == "" and _start(s, ohne_aufgabe) == [] and ohne_aufgabe.aufrufe == ["/Query"]
    assert s.hintergrund == "" and _start(s, mit) == ["an"] and mit.aufrufe == ["/Query"]


def test_task_stays_off_and_is_only_touched_by_the_built_program():
    for s, kw in ((m.AppSettings(hintergrund="aus"), {}), (m.AppSettings(hintergrund="an"), {"gebaut": False}),
                  (m.AppSettings(hintergrund="an"), {"fertig": False})):
        aufgaben = Aufgaben()
        assert _start(s, aufgaben, **kw) == [] and not aufgaben.an and "/Create" not in aufgaben.aufrufe


def test_failure_to_restore_is_only_logged(caplog):
    s = m.AppSettings(hintergrund="an")
    _start(s, Aufgaben(fehler=True))
    assert s.hintergrund == "an" and "Zugriff verweigert" in caplog.text


def test_settings_window_remembers_on_and_off(qapp, tmp_path):
    aufgaben = Aufgaben()
    win = SetupWindow(tmp_path / "c.json", task_runner=aufgaben)
    for an, soll in ((True, "an"), (False, "aus")):
        win.ck_task.setChecked(an)
        win.apply_task()
        assert load_config(tmp_path / "c.json").settings.hintergrund == soll and aufgaben.an is an
    aufgaben.fehler = True
    win.ck_task.setChecked(True)
    win.apply_task()
    assert load_config(tmp_path / "c.json").settings.hintergrund == "aus"                   # nicht eingerichtet: nicht merken
    win.close()


@pytest.mark.parametrize("an, soll", [(True, "an"), (False, "aus")])
def test_assistant_remembers_the_choice(qapp, tmp_path, an, soll):
    from belegbot.ui.assistent import EinrichtungsAssistent
    dlg = EinrichtungsAssistent(tmp_path / "c.json", task_runner=Aufgaben())
    dlg.ck_hintergrund.setChecked(an)
    dlg._leave_betrieb()
    assert load_config(tmp_path / "c.json").settings.hintergrund == soll
    dlg.close()


def test_window_start_restores_the_task(qapp, paths, monkeypatch):  # noqa: F811
    from belegbot.ui import mandant
    conf = load_config(paths["config_path"])
    conf.settings.hintergrund = "an"
    save_config(conf, paths["config_path"])
    aufgaben = Aufgaben()
    monkeypatch.setattr(QMessageBox, "exec", lambda self: pytest.fail("Rückfrage gezeigt"))
    win = _window(paths, task_runner=aufgaben)
    win.fertig = True                                                                      # Einrichtung abgeschlossen
    mandant.aufgabe_beim_start(win, gebaut=False)
    assert not aufgaben.an
    mandant.aufgabe_beim_start(win, gebaut=True)
    assert aufgaben.an


# ---------- Installer-Skript (ohne Ausführen) ----------
def _funktion(name):
    return re.search(rf"^(?:function|procedure) {name}\b.*?^end;", ISS, re.M | re.S).group(0)


def test_installer_knows_the_exit_code_and_never_waits_forever():
    assert re.search(rf"^\s*LAEUFT_NOCH = {tray.LAEUFT_NOCH};", ISS, re.M)
    aufrufen = _funktion("ProgrammAufrufen")
    assert "WaitForSingleObject" in aufrufen and "HatFenster" in aufrufen and "TerminateProcess" in aufrufen
    code = ISS[ISS.index("[Code]"):]
    assert "ewWaitUntilTerminated" not in code                                             # wartete auf das Fehlerfenster
    assert code.count("ProgrammAufrufen('--") == 2                                         # --beenden, Aufräumen
    frist = int(re.search(r"ProgrammAufrufen\('--beenden', (\d+)", code).group(1))
    assert frist > tray.BEENDEN_WARTEN


def test_installer_blocks_only_when_belegbot_really_runs():
    blockiert = _funktion("BelegBotBlockiert")
    assert "LAEUFT_NOCH" in blockiert and "ProgrammLaeuft" in blockiert
    assert "ERROR_SHARING_VIOLATION" in _funktion("ProgrammLaeuft")
    for name in ("PrepareToInstall", "InitializeUninstall"):
        assert "BelegBotBlockiert" in _funktion(name)
    assert "taskkill" not in ISS.lower() and "CloseApplications=force" not in ISS


def test_installer_names_install_update_and_repair():
    guid = re.search(r"^AppId=\{\{([0-9A-F-]{36})\}$", ISS, re.M).group(1)
    assert f"Uninstall\\{{{guid}}}_is1" in ISS and "DisplayVersion" in ISS
    for wort in ("&Aktualisieren", "&Reparieren", "Programmdateien werden erneuert", "Versandprotokoll"):
        assert wort in ISS, wort
    start = _funktion("InitializeSetup")
    assert "MB_DEFBUTTON2" in start and "WizardSilent" in start and "ComparePackedVersion" in ISS


def test_desktop_icon_is_preselected_and_the_earlier_choice_stays():
    zeile = re.search(r'^Name: "desktopicon".*$', ISS, re.M).group(0)
    assert "unchecked" not in zeile and "checkedonce" not in zeile
    assert re.search(r"^UsePreviousTasks=yes$", ISS, re.M)


# ---------- Release-Skript ----------
def _release(tmp_path, *args, schluessel=(), build=None, frage_exe=False, neuerungen=None, im_bau="gleich", shell=""):
    """Eigene Kopie von Skript, Installer-Skript und Paket: nur dort steht ein Testschlüssel in config.py.
    ``neuerungen``: anderer Text für neuerungen.json; ``im_bau``: dessen Fassung im Bau („gleich“, Text, None = fehlt)."""
    from tests.test_release_paket import FAKE_ISCC
    repo = tmp_path / "kopie"
    for name in ("belegbot", "installer"):
        shutil.copytree(ROOT / name, repo / name, ignore=shutil.ignore_patterns("__pycache__"), dirs_exist_ok=True)
    (repo / "scripts").mkdir(exist_ok=True)
    shutil.copy2(ROOT / "scripts" / "release-paket.ps1", repo / "scripts")
    datei = repo / "belegbot" / "config.py"
    text, treffer = re.subn(r"^UPDATE_SCHLUESSEL.*?= \(.*?\)$", lambda _t: f"UPDATE_SCHLUESSEL = {schluessel!r}",
                            datei.read_text(encoding="utf-8"), flags=re.M | re.S)
    assert treffer == 1
    datei.write_text(text, encoding="utf-8")
    if build is None:
        build = tmp_path / "BelegBot"
        (build / "_internal" / "lizenzen").mkdir(parents=True)
        (build / "BelegBot.exe").write_bytes(b"Muster")
    texte = repo / "belegbot" / "data" / "neuerungen.json"                                 # Pflicht seit 2w
    if neuerungen is not None:
        texte.write_text(neuerungen, encoding="utf-8")
    if im_bau is not None and texte.exists():
        (build / "_internal" / "belegbot" / "data").mkdir(parents=True, exist_ok=True)
        (build / "_internal" / "belegbot" / "data" / texte.name).write_bytes(
            texte.read_bytes() if im_bau == "gleich" else im_bau.encode("utf-8"))
    (tmp_path / "ISCC.ps1").write_text(FAKE_ISCC, encoding="ascii")
    umgebung = {k: v for k, v in update.os.environ.items() if k.upper() != "PSMODULEPATH"}
    lauf = subprocess.run([shell or shutil.which("pwsh") or "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                           str(repo / "scripts" / "release-paket.ps1"), "-Python", sys.executable, "-Build", str(build),
                           "-Ausgabe", str(tmp_path / "aus"), "-Iscc", str(tmp_path / "ISCC.ps1"),
                           *(() if frage_exe else ("-Version", cfg.VERSION)), *args],
                          env=umgebung, capture_output=True, text=True, errors="replace", timeout=120)
    return lauf, tmp_path / "aus"


EXE_ATTRAPPE = """using System;
class P { static void Main(string[] a) {
  Console.WriteLine(a.Length == 1 ? "BelegBot VERSION" : "{\\"version\\": \\"VERSION\\", \\"update_schluessel\\": [LISTE]}"); } }"""


@pytest.mark.parametrize("im_bau", ["gleich", "keine", "fremd"])
def test_release_script_refuses_a_build_without_the_entered_keys(tmp_path, im_bau):
    """Schlüssel eingetragen, aber nicht neu gebaut: Diese Version fände nie wieder ein Update."""
    schluessel = oeffentlich(HAUPT, ERSATZ)
    liste = {"gleich": schluessel, "keine": (), "fremd": oeffentlich(FREMD)}[im_bau]
    build, quelle = tmp_path / "BelegBot", tmp_path / "p.cs"
    (build / "_internal" / "lizenzen").mkdir(parents=True)
    quelle.write_text(EXE_ATTRAPPE.replace("VERSION", cfg.VERSION).replace(
        "LISTE", ", ".join(f'\\"{s}\\"' for s in liste)), encoding="ascii")
    umgebung = {k: v for k, v in update.os.environ.items() if k.upper() != "PSMODULEPATH"}
    subprocess.run(["powershell", "-NoProfile", "-Command", f"Add-Type -Path '{quelle}' -OutputType ConsoleApplication "
                    f"-OutputAssembly '{build / 'BelegBot.exe'}'"], env=umgebung, check=True, timeout=120)
    lauf, aus = _release(tmp_path, schluessel=schluessel, build=build, frage_exe=True)
    if im_bau == "gleich":
        assert lauf.returncode == 0 and (aus / "angaben.json").exists(), lauf.stdout + lauf.stderr
    else:
        assert lauf.returncode != 0 and "Bitte neu bauen" in lauf.stdout + lauf.stderr and not aus.exists()


def test_version_as_json_names_the_built_in_keys():
    out = io.StringIO()
    assert cli.run_cli(["--version", "--json"], out=out) == 0
    assert json.loads(out.getvalue()) == {"version": cfg.VERSION, "update_schluessel": list(cfg.UPDATE_SCHLUESSEL)}


def test_release_script_refuses_without_keys(tmp_path):
    lauf, aus = _release(tmp_path)
    assert lauf.returncode != 0 and "UPDATE_SCHLUESSEL" in lauf.stdout + lauf.stderr and not aus.exists()


def test_unsigned_package_names_signing_but_not_the_upload(tmp_path):
    lauf, aus = _release(tmp_path, schluessel=oeffentlich(HAUPT, ERSATZ))
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr
    assert "update_schluessel.py' unterschreiben --schluessel" in lauf.stdout and "gh release" not in lauf.stdout
    assert (aus / "angaben.json").exists() and not (aus / "version.json").exists() and not (aus / "TESTPAKET.txt").exists()


def test_test_package_is_marked_and_names_neither(tmp_path):
    lauf, aus = _release(tmp_path, "-Testpaket")
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr
    assert "TESTPAKET" in lauf.stdout and "gh release" not in lauf.stdout and "unterschreiben" not in lauf.stdout
    assert (aus / "TESTPAKET.txt").exists() and not (aus / "version.json").exists()


def test_guide_for_laymen_is_complete():
    text = (ROOT / "docs" / "RELEASE.md").read_text(encoding="utf-8")
    for wort in ("update_schluessel.py erzeugen", "update_schluessel.py unterschreiben", "update_schluessel.py pruefen",
                 "USB-Stick", "Ersatzschlüssel", "verloren", "gestohlen", "UPDATE_SCHLUESSEL"):
        assert wort in text, wort


def test_version():
    assert cfg.VERSION == "0.20.1"
    assert 'version = "0.20.1"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "## 0.18.0" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "Stand 0.20.1" in (ROOT / "docs" / "TECHNIK.md").read_text(encoding="utf-8")
