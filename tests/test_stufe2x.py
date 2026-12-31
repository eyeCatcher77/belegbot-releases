"""Stufe 2x: die beiden Update-Schlüssel sind eingetragen, erste Fassung zum Veröffentlichen.

Nur öffentliche Schlüssel und Testschlüssel, kein Netz, kein Installer."""

from __future__ import annotations

import io
import json
import re
import urllib.request
from pathlib import Path

import pytest
from nacl.bindings import crypto_core_ed25519_is_valid_point

from belegbot import cli, neuerungen, update
from belegbot import config as cfg
from belegbot.ui.setup_window import SetupWindow
from tests.update_hilfe import ERSATZ, FREMD, HAUPT, umschlag

ROOT = Path(__file__).resolve().parents[1]
# Öffentliche Werte, unabhängig von config.py noch einmal hier: Ein Tippfehler dort fällt auf
SCHLUESSEL = ("0a0ab76d4d16d3882866ddaa9ed38e1555acd1929c8d9220350fc1f766cee939",
              "d213ef458f9702f8456ce3f4e9e1356fe606b57cbc058c1b08f8c9a9bfd31e5c")
SAETZE = (
    "BelegBot leitet Rechnungen bekannter Anbieter (mitgelieferte Vorlagen, abschaltbar) und von Absendern, die Sie "
    "festgelegt haben, automatisch an DATEV Unternehmen online weiter.",                      # Wortlaut seit 0.20.0 (3a)
    "Steht eine Rechnung nur als Text in der E-Mail, macht BelegBot daraus vorher ein PDF.",
    "Bevor BelegBot zum ersten Mal etwas sendet, sehen Sie in einem Probelauf alle gefundenen Belege und entscheiden selbst.",
    "Danach läuft BelegBot auf Wunsch unten rechts neben der Uhr weiter und sieht regelmäßig nach neuen Rechnungen.",
    "BelegBot ist kostenlos, und der Entwickler erhält keine Daten von Ihnen.")


# ---------- Schlüssel ----------
def test_exactly_the_two_released_keys_in_this_order():
    assert cfg.UPDATE_SCHLUESSEL == SCHLUESSEL and len(set(SCHLUESSEL)) == 2
    for schluessel in cfg.UPDATE_SCHLUESSEL:
        assert re.fullmatch(r"[0-9a-f]{64}", schluessel)
        assert crypto_core_ed25519_is_valid_point(bytes.fromhex(schluessel))               # brauchbar für Ed25519
    assert len(update.schluessel_gueltig(update.QUELLE)) == 2


def test_shipped_program_has_the_search_set_up(qapp, tmp_path):
    assert update.eingerichtet() and update.QUELLE.url == update.VERSION_URL
    out = io.StringIO()
    assert cli.run_cli(["--version", "--json"], out=out) == 0
    assert json.loads(out.getvalue()) == {"version": cfg.VERSION, "update_schluessel": list(SCHLUESSEL)}
    setup = SetupWindow(tmp_path / "neu.json", task_runner=lambda _a: (1, ""))
    assert setup.ck_update.isEnabled() and setup.ck_update.isChecked() and setup.btn_update.isEnabled()
    assert setup.lbl_update.text() == ""
    setup.close()


@pytest.mark.parametrize("schluessel", [HAUPT, ERSATZ, FREMD], ids=["haupt", "ersatz", "fremd"])
def test_a_file_signed_with_a_test_key_is_refused_by_the_shipped_keys(schluessel):
    angaben = {"version": "99.0.0", "datum": "2027-01-15", "sha256": "a" * 64, "groesse": 5, "hinweis": "Muster",
               "installer_url": update.QUELLE.installer_anfang + "v99.0.0/BelegBot-Setup-99.0.0.exe"}
    assert update.angebot_aus(angaben, update.QUELLE).version == "99.0.0"                  # am Inhalt liegt es nicht
    roh = umschlag(angaben, schluessel)
    with pytest.raises(update.UnterschriftFehler) as info:
        update.angebot_lesen(roh, update.QUELLE)
    assert info.value.grund == "passt zu keinem eingebauten Schlüssel"
    update.stand_speichern(update.Stand(angebot=roh.decode("ascii")))                      # auch nicht als gemerktes Angebot
    assert update.sichtbares_angebot() is None and update.stand_laden().angebot is None


# ---------- Kein Test und kein Rauchtest erreicht die echte Adresse ----------
@pytest.mark.parametrize("weg", ["suchen", "neue-quelle", "direkt"])
def test_no_way_to_the_real_address_in_tests(keine_echte_update_adresse, weg):
    tun = {"suchen": lambda: update.suchen(von_hand=True),
           "neue-quelle": lambda: update.versionsdatei_holen(update.Quelle()),
           "direkt": lambda: urllib.request.build_opener().open(update.VERSION_URL, timeout=1)}[weg]
    with pytest.raises(pytest.fail.Exception, match="echte Update-Adresse"):
        tun()
    assert keine_echte_update_adresse == [update.VERSION_URL]
    keine_echte_update_adresse.clear()                                                     # war Absicht


def test_every_search_leaves_the_trace_the_smoke_test_looks_for(keine_echte_update_adresse):
    spur = cfg.app_data_dir() / "update.json"
    assert not spur.exists()
    with pytest.raises(pytest.fail.Exception):
        update.suchen()
    assert spur.exists()                                                                   # vor dem Abruf geschrieben
    keine_echte_update_adresse.clear()


def test_smoke_test_searches_nothing_and_checks_that():
    text = (ROOT / "scripts" / "rauchtest.ps1").read_text(encoding="utf-8")
    assert "s.update_suchen = False" in text
    assert '$env:HTTPS_PROXY = "http://127.0.0.1:9"' in text and '"HTTPS_PROXY"' in text    # zweite Sicherung
    assert 'Join-Path $roaming "update.json"' in text and "-and -not $gesucht" in text


# ---------- Version und Texte ----------
def test_first_entry_is_the_released_text():
    eintrag = neuerungen.laden()[-1]                          # seit 0.20.0 steht ein neuerer Eintrag darüber
    assert eintrag.version == "0.19.3" and tuple(eintrag.saetze) == SAETZE
    assert neuerungen.erster_satz("0.19.3") == SAETZE[0]


def test_version():
    assert cfg.VERSION == "0.20.2" and 'version = "0.20.2"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "## 0.19.1" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    technik = (ROOT / "docs" / "TECHNIK.md").read_text(encoding="utf-8")
    assert "Stand 0.20.2" in technik and "Prüfschlüssel für Updates noch fehlt" not in technik


def test_guide_has_the_password_manager_way_and_full_paths():
    text = (ROOT / "docs" / "RELEASE.md").read_text(encoding="utf-8")
    for wort in ("KeePassXC", "Anhang", "zwei getrennte", "außerhalb des Rechners", "USB-Stick"):
        assert wort in text, wort
    befehle = re.findall(r"```powershell\n(.*?)```", text, re.S)
    assert len(befehle) >= 7
    for zeile in "\n".join(befehle).splitlines():
        assert not re.search(r"(?<![\w:])\.{1,2}\\", zeile), zeile                         # nichts vom Ordner abhängig
        if re.search(r"\.py\b|\.ps1|\.spec|pyinstaller", zeile):
            assert re.match(r"C:\\Projekte\\BelegBot\\", zeile.strip()), zeile
            for teil in zeile.split()[1:]:                                                 # auch jedes Argument
                assert "\\" not in teil or re.match(r"[A-Z]:\\", teil), zeile
