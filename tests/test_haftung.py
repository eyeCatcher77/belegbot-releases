"""Haftungshinweis (Stufe 2c-1): ein Wortlaut an drei Stellen, Bestätigung vor der Einrichtung, Über-Dialog.

Nur erfundene Daten, keine echten Postfächer.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import QLabel, QMainWindow, QPushButton

from belegbot import config as cfg
from belegbot import models as m
from belegbot.secret_store import MemorySecretStore
from belegbot.store import save_config
from belegbot.ui.mandant import MandantWindow
from belegbot.ui.widgets import AboutDialog
from tests.test_ui_accessibility import _unnamed

ROOT = Path(__file__).resolve().parents[1]
# Fester Wortlaut (Stufe 2e-1); bewusst hier noch einmal ausgeschrieben.
WORTLAUT = ("BelegBot ist kostenlos und wird ohne Gewähr bereitgestellt. Bitte prüfen Sie selbst, welche Belege an "
            "DATEV Unternehmen online übermittelt werden, und bewahren Sie die Original-E-Mails auf. BelegBot "
            "ersetzt keine Steuer- oder Rechtsberatung. Für Schäden durch unsachgemäße Nutzung, eine fehlerhafte "
            "eigene Einrichtung oder eigene Änderungen am Programm wird keine Haftung übernommen. Im Übrigen besteht "
            "eine Haftung nur im gesetzlich vorgeschriebenen Umfang, insbesondere bei Vorsatz und grober "
            "Fahrlässigkeit.")


def test_constant_is_the_approved_wording():
    assert cfg.HAFTUNGSHINWEIS == WORTLAUT


@pytest.mark.parametrize("name", ["README.md", "docs/TECHNIK.md"])
def test_readme_haftung_section_matches_constant_and_follows_grenzen(name):
    text = ROOT.joinpath(name).read_text(encoding="utf-8")
    headings = re.findall(r"^## (.+)$", text, flags=re.M)
    if name == "docs/TECHNIK.md":            # die kurze Startseite hat keinen Abschnitt „Grenzen“ (3b)
        assert headings.index("Haftung") == headings.index("Grenzen (ohne Gewähr)") + 1
    section = text.split("\n## Haftung\n", 1)[1].split("\n## ", 1)[0]
    paragraphs = [p.strip() for p in section.strip().split("\n\n")]
    assert paragraphs[0] == cfg.HAFTUNGSHINWEIS
    assert text.count(cfg.HAFTUNGSHINWEIS) == 1


def test_wording_defined_only_once_in_code():
    hits = [p for p in ROOT.joinpath("belegbot").rglob("*.py") if "ohne Gewähr bereitgestellt" in p.read_text("utf-8")]
    assert [p.name for p in hits] == ["config.py"]


def test_about_dialog_shows_version_license_origin_and_notice(qapp):
    dialog = AboutDialog()
    assert cfg.VERSION in dialog.findChild(QLabel, "about_dialog_title_label").text()
    license_text = dialog.findChild(QLabel, "about_license_label").text()
    assert "MIT" in license_text and "UniversalInvoiceMail" in license_text
    notice = dialog.findChild(QLabel, "about_warranty_label")
    assert notice.text() == cfg.HAFTUNGSHINWEIS and notice.accessibleName() == "Haftungshinweis"
    assert dialog.accessibleName() == "Über BelegBot"
    # seit 2m steht die Spende nur im eigenen Absatz, nie bei Lizenz oder Haftung
    assert "spende" not in " ".join(lbl.text().lower() for lbl in dialog.findChildren(QLabel)
                                    if lbl.objectName() != "about_warum_label")
    assert _unnamed(dialog) == []


# ---------- Ablauf über die Übersicht ----------

class _FakeSetup(QMainWindow):
    pass


def _save(tmp_path, **settings) -> Path:
    conf = m.Config(firmen=[m.Firma("fa", "Alpha GmbH")])
    for key, value in settings.items():
        setattr(conf.settings, key, value)
    path = tmp_path / "c.json"
    save_config(conf, path)
    return path


def _window(path, opened):
    return MandantWindow(config_path=path, ledger_path=path.with_name("l.json"), zustand_path=path.with_name("z.json"),
                         secrets=MemorySecretStore({}, {}), setup_factory=lambda: opened.append(1) or _FakeSetup())


def _open(win):
    {sc.key().toString(): sc for sc in win.findChildren(QShortcut)}["Ctrl+Shift+E"].activated.emit()


def test_mandant_view_has_about_link_but_no_extra_window(qapp, tmp_path, monkeypatch):
    path, opened = _save(tmp_path), []
    shown = []
    monkeypatch.setattr(AboutDialog, "exec", lambda self: shown.append(self) or 0)
    win = _window(path, opened)
    # seit 2e-4 sichtbar: „Einstellungen“; sonst kein weiteres Fenster und kein weiterer Knopf
    # seit 2g dazu der Umschalter Hell/Dunkel (nur Symbol, Name für Bildschirmleser)
    assert [b.accessibleName() or b.text() for b in win.findChildren(QPushButton) if not b.isHidden()] == [
        "Hell/Dunkel umschalten", "Einstellungen", "Jetzt senden"]
    link = win.findChild(QLabel, "mandant_about_link")
    assert link.accessibleName() == "Über BelegBot"
    assert link.textInteractionFlags() & Qt.TextInteractionFlag.LinksAccessibleByKeyboard
    link.linkActivated.emit("about")
    {sc.key().toString(): sc for sc in win.findChildren(QShortcut)}["F1"].activated.emit()
    assert len(shown) == 2
    assert _unnamed(win) == []
    win.close()


def test_security_md_points_to_private_reporting_without_mail():
    text = ROOT.joinpath("SECURITY.md").read_text(encoding="utf-8")
    assert "Report a vulnerability" in text and "nicht als öffentliches Issue" in text
    assert "ohne zugesagte Reaktionszeit" in text
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text)
    for name in ("README.md", "docs/TECHNIK.md"):
        assert "SECURITY.md" in ROOT.joinpath(name).read_text(encoding="utf-8"), name


# ---------- Paketprüfung und Dependabot ----------

AUSNAHME = re.compile(r"(?:CVE-\d{4}-\d{4,}|GHSA(?:-[0-9a-z]{4}){3}|PYSEC-\d{4}-\d+)  (?P<grund>\S.*?) "
                      r"Eintrag löschen, sobald \S+ .*\S")
MINDESTLAENGE_GRUND = 40


def _ausnahme_ok(line: str) -> bool:
    """Gültige Kennung, Begründung mit Mindestlänge und Hinweis, wann der Eintrag gelöscht wird."""
    treffer = AUSNAHME.fullmatch(line)
    return bool(treffer) and len(treffer["grund"]) >= MINDESTLAENGE_GRUND


def test_pip_audit_ignore_file_entries_need_id_reason_and_removal_note(tmp_path):
    from scripts.pip_audit_check import ignored_ids
    path = ROOT / ".pip-audit-ignore.txt"
    entries = [z for z in path.read_text(encoding="utf-8").splitlines() if z.strip() and not z.startswith("#")]
    assert [z for z in entries if not _ausnahme_ok(z)] == []
    ids = ignored_ids(path)
    assert ids == [z.split()[0] for z in entries] and len(ids) == len(set(ids))

    grund = "Erfundene Begründung, warum BelegBot nicht betroffen ist."
    ende = "Eintrag löschen, sobald Paket 1.2.3 da ist."
    for kennung in ("CVE-2026-12345", "GHSA-0000-0000-0000", "PYSEC-2026-1"):
        assert _ausnahme_ok(f"{kennung}  {grund} {ende}")
    for falsch in (f"XYZ-2026-12345  {grund} {ende}", f"CVE-2026  {grund} {ende}", f"{grund} {ende}",
                   "CVE-2026-12345", f"CVE-2026-12345  {grund}", f"CVE-2026-12345  {ende}",
                   f"CVE-2026-12345  zu kurz. {ende}", f"CVE-2026-12345  {grund} Eintrag löschen, sobald"):
        assert not _ausnahme_ok(falsch), falsch

    empty = tmp_path / "leer.txt"
    empty.write_text("# nur Kommentar\n", encoding="utf-8")
    assert ignored_ids(empty) == []
    good = tmp_path / "ok.txt"
    good.write_text("# Kommentar\n\nGHSA-0000-0000-0000  erfundene Begründung\n", encoding="utf-8")
    assert ignored_ids(good) == ["GHSA-0000-0000-0000"]
    bad = tmp_path / "bad.txt"
    bad.write_text("GHSA-0000-0000-0000\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="ohne Begründung"):
        ignored_ids(bad)


def test_workflows_run_pip_audit_and_dependabot_is_configured():
    for name in ("ci.yml", "build.yml"):
        assert "python scripts/pip_audit_check.py" in ROOT.joinpath(".github", "workflows", name).read_text("utf-8")
    dependabot = ROOT.joinpath(".github", "dependabot.yml").read_text(encoding="utf-8")
    assert '"pip"' in dependabot and '"github-actions"' in dependabot
    # Limit 0 (3c): keine Vorschläge, Änderungen kommen über das private Repository; Lücken meldet pip-audit
    assert dependabot.count('interval: "weekly"') == 2 and dependabot.count("open-pull-requests-limit: 0\n") == 2
