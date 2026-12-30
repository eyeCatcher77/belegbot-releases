"""Stufe 2o: Installer-Skript und Release-Skript. ISCC ist eine Attrappe, nichts wird installiert oder hochgeladen."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from belegbot import config as cfg
from belegbot import update

ROOT = Path(__file__).resolve().parents[1]
ISS = ROOT / "installer" / "belegbot.iss"
# Attrappe für ISCC: schreibt eine Musterdatei dorthin, wo Inno Setup den Installer ablegen würde
FAKE_ISCC = """$o = ($args | Where-Object { $_ -like '/DAusgabe=*' }).Substring(10)
$v = ($args | Where-Object { $_ -like '/DVersion=*' }).Substring(10)
[IO.File]::WriteAllText((Join-Path $o "BelegBot-Setup-$v.exe"), 'Muster-Installer')
exit 0
"""


def _skript(tmp_path, *args, shell=""):
    umgebung = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    return subprocess.run([shell or shutil.which("pwsh") or "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                           "-File", str(ROOT / "scripts" / "release-paket.ps1"), "-Python", sys.executable, *args],
                          cwd=tmp_path, env=umgebung, capture_output=True, text=True, errors="replace", timeout=120)


@pytest.fixture
def build(tmp_path):
    ordner = tmp_path / "Bau mit Leerzeichen" / "BelegBot"
    (ordner / "_internal" / "lizenzen").mkdir(parents=True)
    (ordner / "BelegBot.exe").write_bytes(b"Muster")
    return ordner


@pytest.mark.parametrize("shell", ["", "powershell"], ids=["pwsh", "powershell5"])
def test_script_writes_valid_data_and_uploads_nothing(tmp_path, build, shell):
    iscc = tmp_path / "ISCC.ps1"
    iscc.write_text(FAKE_ISCC, encoding="ascii")
    aus = tmp_path / "aus"
    lauf = _skript(tmp_path, "-Build", str(build), "-Ausgabe", str(aus), "-Iscc", str(iscc), "-Version", cfg.VERSION,
                   "-Hinweis", "Schöner, schneller „neu“.", "-Testpaket", shell=shell)
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr
    roh = (aus / "angaben.json").read_bytes()                                             # unterschrieben wird später (2v)
    angebot = update.angaben_lesen(roh, update.Quelle())
    installer = aus / f"BelegBot-Setup-{cfg.VERSION}.exe"
    assert not roh.startswith(b"\xef\xbb\xbf") and angebot.version == cfg.VERSION
    assert angebot.sha256 == hashlib.sha256(installer.read_bytes()).hexdigest()
    assert angebot.groesse == installer.stat().st_size and angebot.hinweis == "Schöner, schneller „neu“."
    assert angebot.installer_url == (update.Quelle().installer_anfang + f"v{cfg.VERSION}/{installer.name}")
    assert "gh release" not in lauf.stdout                                                 # nennt erst update_schluessel.py


def test_script_without_inno_setup_names_the_command_and_stops(tmp_path, build):
    lauf = _skript(tmp_path, "-Build", str(build), "-Ausgabe", str(tmp_path / "aus"), "-Iscc",
                   str(tmp_path / "fehlt.exe"), "-Version", cfg.VERSION)
    assert lauf.returncode == 2 and "winget install JRSoftware.InnoSetup" in lauf.stdout
    assert not (tmp_path / "aus").exists()


def test_script_refuses_a_build_of_another_version(tmp_path, build):
    iscc = tmp_path / "ISCC.ps1"
    iscc.write_text(FAKE_ISCC, encoding="ascii")
    lauf = _skript(tmp_path, "-Build", str(build), "-Ausgabe", str(tmp_path / "aus"), "-Iscc", str(iscc),
                   "-Version", "0.0.1")
    assert lauf.returncode != 0 and not (tmp_path / "aus" / "version.json").exists()


def test_script_never_uploads_or_installs():
    text = (ROOT / "scripts" / "release-paket.ps1").read_text(encoding="utf-8-sig")
    for zeile in text.split("#>", 1)[1].splitlines():
        if re.search(r"\bgh (release|repo|api)\b|winget|git push", zeile):
            assert "Write-Output" in zeile, zeile                                         # nur ausgegeben, nie ausgeführt
    assert "Invoke-WebRequest" not in text and "Start-Process" not in text


def test_installer_script_is_per_user_and_keeps_settings():
    text = ISS.read_text(encoding="ascii")                                                # ohne BOM überall gleich lesbar
    assert re.search(r"^PrivilegesRequired=lowest$", text, re.M)
    assert re.search(r"^DefaultDirName=\{localappdata\}\\Programs\\BelegBot$", text, re.M)
    assert "PrivilegesRequiredOverridesAllowed" not in text
    for datei in ("LICENSE", "NOTICE"):
        assert re.search(rf'Source: "{{#Repo}}\\{datei}"; DestDir: "{{app}}"', text), datei
    assert 'Source: "{#Quelle}\\*"' in text and "recursesubdirs" in text                  # mit _internal\lizenzen
    assert "Flags: unchecked" not in text and "{autodesktop}" in text and "Tasks: desktopicon" in text  # abwählbar (2v)
    assert "{userprograms}" in text
    assert "HKLM" not in text and "{commonpf" not in text
    # sauber beenden statt abschießen
    assert "--beenden" in text and "CloseApplications=force" not in text and "taskkill" not in text.lower()
    # Deinstallation: fragen, Vorgabe behalten, still = behalten; Kennwörter bleiben immer
    frage = text[text.index("EinstellungenLoeschen"):]
    assert "UninstallSilent" in frage and "MB_YESNO" in frage and "MB_DEFBUTTON2" not in frage
    assert "= IDNO" in frage and "cmdkey" not in text
    assert r"{userappdata}\BelegBot" in text
    assert "{param:NEUSTART|}" in text and '--tray' in text
    assert "[UninstallDelete]" not in text


def test_release_files_are_on_the_publication_list():
    from scripts.leak_gate import lade_inventar
    endungen, _namen, _summen = lade_inventar()
    assert ".iss" in endungen
