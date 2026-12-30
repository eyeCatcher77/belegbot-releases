"""Stufe 3a: Fassung für den Microsoft Store (MSIX). Die Paketidentität ist nachgestellt.

Nichts wird installiert, registriert, signiert oder geladen; ``makeappx`` ist eine Attrappe. Alle Namen sind erfunden.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PySide6.QtWidgets import QCheckBox, QGroupBox, QLabel

from belegbot import __main__ as start
from belegbot import autostart, betrieb, neuerungen, update
from belegbot import config as cfg
from belegbot import models as m
from belegbot.store import load_config, save_config
from belegbot.ui import mandant
from tests.test_assistent import _wizard
from tests.test_stufe2t import _einstellungen
from tests.test_ui_accessibility import _unnamed

ROOT = Path(__file__).resolve().parents[1]
PAKETNAME = "BelegBot.Muster_0.20.0.0_x64__abcdefgh12345"
STORE_SATZ = "Updates für BelegBot kommen über den Microsoft Store."
# Fester Wortlaut; bewusst hier noch einmal ausgeschrieben.
HINWEIS = ("BelegBot leitet Rechnungen bekannter Anbieter (mitgelieferte Vorlagen, abschaltbar) und von Absendern, die Sie "
           "festgelegt haben, automatisch an DATEV Unternehmen online weiter.")
NS = {"f": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
      "uap": "http://schemas.microsoft.com/appx/manifest/uap/windows10",
      "uap3": "http://schemas.microsoft.com/appx/manifest/uap/windows10/3",
      "uap5": "http://schemas.microsoft.com/appx/manifest/uap/windows10/5",
      "desktop": "http://schemas.microsoft.com/appx/manifest/desktop/windows10",
      "rescap": "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"}


@pytest.fixture
def store(monkeypatch, tmp_path):
    """BelegBot läuft mit Paketidentität; %LOCALAPPDATA% ist leer, also keine Installer-Fassung daneben."""
    from belegbot import paket
    monkeypatch.setattr(paket, "paketname", lambda: PAKETNAME)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "lokal"))
    return tmp_path / "lokal"


@pytest.fixture
def kein_prozess(monkeypatch):
    """Jeder Prozessstart macht den Test rot."""
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail(f"Prozess gestartet: {a}"))


def _installer_fassung(lokal: Path) -> None:
    ordner = lokal / "Programs" / "BelegBot"
    ordner.mkdir(parents=True)
    (ordner / "BelegBot.exe").write_bytes(b"Muster")


# ---------- Erkennung ----------
def test_tests_run_without_package_identity():
    from belegbot import paket
    assert paket.paketname() == "" and not paket.aktiv()


@pytest.mark.parametrize("code, name, erwartet", [(15700, "", ""), (0, PAKETNAME, PAKETNAME), (5, "", "")],
                         ids=["ohne-paket", "mit-paket", "fehler"])
def test_identity_comes_from_the_windows_api(monkeypatch, code, name, erwartet):
    """GetCurrentPackageFullName: 15700 = keine Paketidentität, sonst erst die Länge, dann der Name."""
    import ctypes

    from belegbot import paket

    class Kernel32:
        @staticmethod
        def GetCurrentPackageFullName(laenge, puffer):  # noqa: N802 – Windows-Name
            if code:
                return code
            if puffer is None:
                laenge._obj.value = len(name) + 1
                return 122
            puffer.value = name
            return 0
    monkeypatch.setattr(ctypes, "WinDLL", lambda *_a, **_k: Kernel32)
    assert paket.paketname() == erwartet and paket.aktiv() is bool(erwartet)


def test_identity_is_asked_in_one_place_only():
    stellen = [p.name for p in (ROOT / "belegbot").rglob("*.py")
               if "GetCurrentPackageFullName" in p.read_text(encoding="utf-8")]
    assert stellen == ["paket.py"]


# ---------- Ohne Paket: wie bisher ----------
def test_without_a_package_everything_stays(qapp, tmp_path):
    assert update.eingerichtet() and isinstance(autostart.standard(), autostart.DateiAblage)
    win = _einstellungen(tmp_path)
    assert win.findChild(QCheckBox, "update_checkbox").isEnabled()
    assert not win.findChild(QGroupBox, "hintergrundlauf_gruppe").isHidden()
    assert win.findChild(QLabel, "store_updates_label") is None and win.findChild(QLabel, "store_autostart_label") is None
    s = m.AppSettings()
    assert autostart.abgleichen(s) and autostart.standard().lesen() == autostart.befehl()
    win.close()
    wiz = _wizard(tmp_path)
    assert not wiz.ck_hintergrund.isHidden() and not wiz.spin_stunden.isHidden()
    wiz.close()


# ---------- Mit Paket: Updates ----------
def test_no_search_no_download_no_installer(store, kein_prozess, keine_echte_update_adresse):
    assert not update.eingerichtet() and update.sichtbares_angebot() is None
    muster = update.Angebot("99.0.0", "2027-01-15", update.QUELLE.installer_anfang + "v99.0.0/a.exe", "a" * 64, 5)
    for tun in (lambda: update.suchen(von_hand=True), lambda: update.versionsdatei_holen(update.Quelle()),
                lambda: update.herunterladen(muster),
                lambda: update.installer_starten(update.Paket(store / "gibt-es-nicht" / "a.exe", muster), "tray")):
        with pytest.raises(update.UpdateFehler, match="Microsoft Store"):
            tun()
    assert keine_echte_update_adresse == [] and not update.stand_datei().exists()


def test_the_daily_timer_does_nothing(store, qapp, tmp_path):
    from belegbot.ui.update import UpdateSteuerung
    fenster = mandant.MandantWindow(tmp_path / "c.json", task_runner=lambda _a: (1, ""))
    assert UpdateSteuerung(fenster).takt() is False and not update.stand_datei().exists()
    fenster.close()


def test_the_offline_self_test_still_works(store):
    """Der Selbsttest nutzt nur 127.0.0.1 und einen Testschlüssel, er soll auch im Paket laufen."""
    from belegbot.selbsttest import _update_pruefen
    assert _update_pruefen() == ""


def test_settings_name_the_store_instead_of_the_switch(store, qapp, tmp_path):
    win = _einstellungen(tmp_path)
    text = win.findChild(QLabel, "store_updates_label")
    assert STORE_SATZ in text.text() and STORE_SATZ in text.accessibleDescription() + text.accessibleName()
    assert win.findChild(QCheckBox, "update_checkbox") is None and not hasattr(win, "btn_update")
    assert win.findChild(QGroupBox, "hintergrundlauf_gruppe").isHidden()
    assert "Autostart" in win.findChild(QLabel, "store_autostart_label").text()
    assert "Aufgabe" not in win.ck_tray.accessibleDescription() + win.cb_minuten.accessibleDescription()
    assert _unnamed(win) == []
    win.close()


# ---------- Mit Paket: Start mit Windows, Hintergrundlauf ----------
def test_no_run_entry(store, qapp, tmp_path):
    s = m.AppSettings()
    assert autostart.abgleichen(s) is True                            # die Startaufgabe des Pakets übernimmt
    s.autostart = False
    assert autostart.abgleichen(s) is False
    assert autostart.standard().lesen() is None and not (cfg.app_data_dir() / "autostart.json").exists()
    win = _einstellungen(tmp_path)
    win.ck_autostart.setChecked(False)
    win.ck_autostart.setChecked(True)
    assert load_config(win.config_path).settings.autostart
    assert not (cfg.app_data_dir() / "autostart.json").exists()
    win.close()


@pytest.mark.parametrize("tray, an, erwartet", [(True, True, ["--tray"]), (True, False, None), (False, True, None)])
def test_start_with_windows_follows_the_setting(monkeypatch, tray, an, erwartet):
    """Die Startaufgabe ruft BelegBot-Autostart.exe ohne Argumente auf; ist der Schalter aus, endet sie sofort."""
    conf = m.Config()
    conf.settings.tray, conf.settings.autostart = tray, an
    save_config(conf)
    aufrufe = []
    monkeypatch.setattr(mandant, "run_gui", lambda argv: aufrufe.append(argv) or 7)
    monkeypatch.setattr(sys, "executable", r"C:\Muster\BelegBot-Autostart.exe")
    assert start.main([]) == (7 if erwartet else 0) and aufrufe == ([erwartet] if erwartet else [])


def test_other_calls_of_the_startup_program_are_unchanged(monkeypatch):
    aufrufe = []
    monkeypatch.setattr(mandant, "run_gui", lambda argv: aufrufe.append(argv) or 7)
    monkeypatch.setattr(sys, "executable", r"C:\Muster\BelegBot-Autostart.exe")
    assert start.main(["--tray"]) == 7
    monkeypatch.setattr(sys, "executable", r"C:\Muster\BelegBot.exe")
    assert start.main([]) == 7
    assert aufrufe == [["--tray"], []]


def test_no_task_in_the_windows_scheduler(store, qapp, tmp_path):
    aufrufe = []
    runner = lambda args: aufrufe.append(args) or (0, "")  # noqa: E731
    assert not betrieb.is_enabled(runner) and betrieb.enable(3, runner)[0] is False and betrieb.disable(runner)[0] is False
    s = m.AppSettings()
    s.hintergrund = "an"
    assert not betrieb.aufgabe_beim_start(s, True, lambda: None, runner, gebaut=True)
    wiz = _wizard(tmp_path, task_runner=runner)
    assert wiz.ck_hintergrund.isHidden() and wiz.spin_stunden.isHidden()
    assert wiz.findChild(QLabel, "assistent_hintergrund_hinweis").isHidden()
    wiz._enter_betrieb()
    wiz._leave_betrieb()
    wiz._enter_fertig()
    assert "Hintergrundlauf" not in wiz.lbl_summary.text() and "mit Windows starten" in wiz.lbl_summary.text()
    assert aufrufe == []
    wiz.close()


def test_first_log_line_names_the_store_version(store, caplog):
    with caplog.at_level("INFO"):
        mandant.protokolliere_start(True)
    assert "gestartet (Infobereich), Fassung aus dem Microsoft Store" in caplog.text


# ---------- Beide Fassungen auf einem PC ----------
def test_store_version_refuses_to_start_next_to_the_installer_version(store, qapp, monkeypatch):
    _installer_fassung(store)
    meldungen = []
    monkeypatch.setattr(mandant, "zeige_meldung", lambda text, parent=None: meldungen.append(text))
    monkeypatch.setattr(mandant, "MandantWindow", lambda *a, **k: pytest.fail("Fenster geöffnet"))
    assert mandant.run_gui([]) == 1
    assert "doppelt" in meldungen[0] and "deinstallier" in meldungen[0]


def test_store_version_never_sends_next_to_the_installer_version(store):
    with betrieb.lauf_sperre(wer="Test") as frei:
        assert frei
    _installer_fassung(store)
    with betrieb.lauf_sperre(wer="Test") as frei:
        assert not frei


def test_installer_version_does_not_look_for_another_one(monkeypatch, tmp_path):
    from belegbot import paket
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    _installer_fassung(tmp_path)
    assert not paket.andere_fassung()
    with betrieb.lauf_sperre(wer="Test") as frei:
        assert frei


# ---------- Manifest und Skript ----------
def _skript(tmp_path, *args, shell=""):
    umgebung = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    return subprocess.run([shell or shutil.which("pwsh") or "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                           "-File", str(ROOT / "scripts" / "msix-paket.ps1"), "-Python", sys.executable, *args],
                          cwd=tmp_path, env=umgebung, capture_output=True, text=True, errors="replace", timeout=120)


@pytest.fixture
def build(tmp_path):
    ordner = tmp_path / "Bau mit Leerzeichen" / "BelegBot"
    (ordner / "_internal" / "lizenzen").mkdir(parents=True)
    (ordner / "BelegBot.exe").write_bytes(b"Muster")
    (ordner / "_internal" / "DATENSCHUTZ.md").write_text("Muster", encoding="utf-8")
    return ordner


@pytest.fixture
def gebaut(tmp_path, build):
    aus = tmp_path / "aus"
    lauf = _skript(tmp_path, "-Build", str(build), "-Ausgabe", str(aus), "-Version", cfg.VERSION)
    return lauf, aus


def test_folder_without_makeappx(gebaut):
    lauf, aus = gebaut
    assert lauf.returncode == 2, lauf.stdout + lauf.stderr
    assert "makeappx.exe" in lauf.stdout and "-MakeAppx" in lauf.stdout and "nicht gepackt" in lauf.stdout
    assert not list(aus.rglob("*.msix"))
    ordner = aus / "paket"
    assert (ordner / "BelegBot.exe").read_bytes() == (ordner / "BelegBot-Autostart.exe").read_bytes() == b"Muster"
    assert (ordner / "_internal" / "DATENSCHUTZ.md").exists() and (ordner / "NOTICE").exists() and (ordner / "LICENSE").exists()


def test_manifest_is_valid_and_matches_the_version(gebaut):
    ordner = gebaut[1] / "paket"
    wurzel = ET.parse(ordner / "AppxManifest.xml").getroot()
    identitaet = wurzel.find("f:Identity", NS)
    assert identitaet.get("Version") == f"{cfg.VERSION}.0" and identitaet.get("ProcessorArchitecture") == "x64"
    assert "OID.2.25.311729368913984317654407730594956997722=1" in identitaet.get("Publisher")
    app = wurzel.find("f:Applications/f:Application", NS)
    assert app.get("Executable") == "BelegBot.exe" and app.get("EntryPoint") == "Windows.FullTrustApplication"
    start_ext = app.find("f:Extensions/uap5:Extension", NS)
    assert start_ext.get("Category") == "windows.startupTask" and start_ext.get("Executable") == "BelegBot-Autostart.exe"
    assert start_ext.find("uap5:StartupTask", NS).get("DisplayName") == "BelegBot"
    assert app.find("f:Extensions/uap3:Extension/uap3:AppExecutionAlias/desktop:ExecutionAlias", NS).get("Alias") == "belegbot.exe"
    rechte = [c.get("Name") for c in wurzel.find("f:Capabilities", NS)]
    assert rechte == ["runFullTrust"]
    for datei in re.findall(r'"(Assets\\[^"]+)"|>(Assets\\[^<]+)<', (ordner / "AppxManifest.xml").read_text(encoding="utf-8")):
        assert (ordner / "".join(datei)).is_file(), datei


def test_windows_itself_accepts_the_manifest(gebaut):
    """Dieselbe Prüfung, die Windows beim Lesen eines Pakets macht; sie liest nur. Eigener Prozess: Windows fängt dabei
    eigene Ausnahmen ab, die pytest sonst seitenlang ausgibt."""
    manifest = gebaut[1] / "paket" / "AppxManifest.xml"
    kaputt = manifest.with_name("kaputt.xml")
    kaputt.write_text(manifest.read_text(encoding="utf-8").replace("windows.startupTask", "windows.gibtEsNicht"), encoding="utf-8")
    code = "import sys, pathlib, msix_paket; print([msix_paket.windows_fehler(pathlib.Path(p)) for p in sys.argv[1:]])"
    lauf = subprocess.run([sys.executable, "-c", code, str(manifest), str(kaputt)], cwd=ROOT / "scripts", timeout=60,
                          capture_output=True, text=True)
    assert re.fullmatch(r"\['', '0x[0-9A-F]{8}'\]", lauf.stdout.strip()), lauf.stdout + lauf.stderr


def test_logos_have_the_requested_sizes(gebaut):
    from PIL import Image
    assets = gebaut[1] / "paket" / "Assets"
    for name, groesse in {"StoreLogo.png": (50, 50), "Square44x44Logo.png": (44, 44), "Square150x150Logo.png": (150, 150),
                          "Wide310x150Logo.png": (310, 150), "Square150x150Logo.scale-200.png": (300, 300),
                          "Square44x44Logo.targetsize-16.png": (16, 16),
                          "Square44x44Logo.targetsize-256_altform-unplated.png": (256, 256),
                          "Square44x44Logo.targetsize-32_altform-lightunplated.png": (32, 32)}.items():
        with Image.open(assets / name) as bild:
            assert bild.size == groesse and bild.mode == "RGBA" and bild.getchannel("A").getextrema()[1] == 255, name


def test_no_personal_or_office_data_in_package_files():
    texte = [p for ordner in ("packaging/msix",) for p in (ROOT / ordner).rglob("*") if p.is_file()]
    texte += [ROOT / "scripts" / "msix-paket.ps1", ROOT / "scripts" / "msix_paket.py"]
    assert len(texte) >= 3
    for pfad in texte:
        text = pfad.read_text(encoding="utf-8")
        assert not re.search(r"Diller|Stefan|Steuerberat|Kanzlei|Mandant|eyeCatcher|C:\\Users", text, re.I), pfad.name


def test_script_downloads_installs_registers_and_signs_nothing():
    text = "\n".join((ROOT / "scripts" / n).read_text(encoding="utf-8") for n in ("msix-paket.ps1", "msix_paket.py"))
    assert not re.search(r"Invoke-WebRequest|Invoke-RestMethod|\biwr\b|curl|Start-BitsTransfer|urllib|https://|winget|nuget|"
                         r"Add-Appx|signtool|New-SelfSigned|Import-|Start-Process|Set-ItemProperty|New-ItemProperty", text, re.I)
    assert (ROOT / "scripts" / "msix-paket.ps1").read_bytes().isascii()


FAKE_MAKEAPPX = """$p = $args[[array]::IndexOf($args, '/p') + 1]
[IO.File]::WriteAllText($p, ($args -join '|'))
exit 0
"""


@pytest.mark.parametrize("shell", ["", "powershell"], ids=["pwsh", "powershell5"])
def test_packs_only_with_the_given_tool(tmp_path, build, shell):
    werkzeug = tmp_path / "makeappx.ps1"
    werkzeug.write_text(FAKE_MAKEAPPX, encoding="ascii")
    aus = tmp_path / "aus"
    lauf = _skript(tmp_path, "-Build", str(build), "-Ausgabe", str(aus), "-Version", cfg.VERSION, "-MakeAppx", str(werkzeug),
                   "-Name", "12345Muster.BelegBot", "-Herausgeber", "CN=00000000-0000-4000-8000-000000000000",
                   "-HerausgeberAnzeige", "Muster & Söhne", shell=shell)
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr
    datei = aus / f"BelegBot-{cfg.VERSION}.0-x64.msix"
    assert datei.read_text(encoding="utf-8-sig").startswith("pack|") and str(aus / "paket") in datei.read_text(encoding="utf-8-sig")
    wurzel = ET.parse(aus / "paket" / "AppxManifest.xml").getroot()
    assert wurzel.find("f:Identity", NS).get("Name") == "12345Muster.BelegBot"
    assert wurzel.find("f:Properties/f:PublisherDisplayName", NS).text == "Muster & Söhne"
    assert "1.0.0" in lauf.stdout                                      # Hinweis: der Store lehnt eine 0 am Anfang ab


@pytest.mark.parametrize("args, grund", [
    (("-MakeAppx", "gibt-es-nicht.exe"), "makeappx.exe nicht gefunden"), (("-Version", "9.9.9"), "Bitte neu bauen"),
    (("-Name", "Mit Leerzeichen"), "Paketname"), (("-Herausgeber", "Muster"), "CN=")])
def test_script_stops_with_a_reason(tmp_path, build, args, grund):
    version = () if "-Version" in args else ("-Version", cfg.VERSION)
    lauf = _skript(tmp_path, "-Build", str(build), "-Ausgabe", str(tmp_path / "aus"), *version, *args)
    assert lauf.returncode not in (0, 2) and grund in " ".join((lauf.stdout + lauf.stderr).split())
    assert not list(tmp_path.rglob("*.msix"))


def test_script_never_clears_a_foreign_folder(tmp_path, build):
    aus = tmp_path / "aus"
    (aus / "paket").mkdir(parents=True)
    fremd = aus / "paket" / "wichtig.txt"
    fremd.write_text("Muster", encoding="utf-8")
    lauf = _skript(tmp_path, "-Build", str(build), "-Ausgabe", str(aus), "-Version", cfg.VERSION)
    assert lauf.returncode not in (0, 2) and fremd.exists()


# ---------- Texte und Version ----------
def test_update_hint_names_the_templates_too():
    assert neuerungen.erster_satz(cfg.VERSION) == HINWEIS
    text = (ROOT / "belegbot" / "data" / "neuerungen.json").read_text(encoding="utf-8")
    assert "Rechnungen von Absendern, die Sie festgelegt haben, automatisch" not in text


def test_privacy_text_and_guide_describe_the_store_version():
    datenschutz = (ROOT / "DATENSCHUTZ.md").read_text(encoding="utf-8")
    assert "Microsoft Store" in datenschutz and "Anmeldeinformationsverwaltung" in datenschutz.split("## Löschen", 1)[1]
    anleitung = (ROOT / "docs" / "STORE.md").read_text(encoding="utf-8")
    for teil in ("Add-AppxPackage", "-AllowUnsigned", "Remove-AppxPackage", "makeappx.exe", "--selbsttest-pdf", "runFullTrust",
                 "nur vermutet", "erst am installierten Paket", "1.0.0"):
        assert teil in anleitung, teil


def test_liability_text_is_unchanged():
    assert cfg.HAFTUNG_FASSUNG == "2ec443847319f2d0"


def test_version():
    assert cfg.VERSION == "0.20.0"
    assert 'version = "0.20.0"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "## 0.20.0" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "Stand 0.20.0" in (ROOT / "docs" / "TECHNIK.md").read_text(encoding="utf-8")
    assert "(Version 0.20.0)" in (ROOT / "DATENSCHUTZ.md").read_text(encoding="utf-8")
