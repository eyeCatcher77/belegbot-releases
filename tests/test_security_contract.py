"""Sicherheitsvertrag: keine festen Nutzerpfade, kein Tracking, Lizenz und Herkunft (übernommen und angepasst)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY_FILES = list((ROOT / "belegbot").rglob("*.py")) + list((ROOT / "scripts").glob("*.py")) + list((ROOT / "tests").glob("*.py"))


def test_no_hardcoded_user_paths_in_python_code():
    pattern = re.compile(r"(?i)C:[/\\]Users[/\\][^/\\\s\"']+[/\\]")
    hits = [f"{p.name}:{no}" for p in PY_FILES
            for no, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if pattern.search(line)]
    assert len(PY_FILES) > 20 and hits == []


def test_local_first_and_offline_invariants():
    """Kein Tracking; Netz nur zu Postfach-Servern und auf Knopfdruck zur Thunderbird-ISPDB."""
    trackers = re.compile(r"google-analytics\.com|mixpanel\.com|segment\.io|sentry\.io", re.IGNORECASE)
    urls = set()
    for path in (ROOT / "belegbot").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not trackers.search(text), path.name
        urls |= set(re.findall(r"https?://[^\s\"'<>)]+", text))
    # Hilfeseiten der Anbieter (2k) öffnet nur der Browser auf Klick im Tipp-Kasten; BelegBot ruft sie nie ab.
    from belegbot.mail.autodetect import TIPPS
    hilfe = {url for _text, url in TIPPS.values()}
    teile = {u for u in urls if not any(h.startswith(u) for h in hilfe)}       # umbrochene Adressen im Quelltext
    # Der Nachlade-Test (2d) druckt gegen einen eigenen Zähl-Server auf diesem PC, kein Zugriff nach außen.
    # Die Spendenseite (2m) öffnet nur der Browser auf Klick in „Über BelegBot“; BelegBot ruft sie nie ab.
    # Die Registrierung bei DATEV (2s) öffnet ebenso nur der Browser auf Klick im Hinweis zum E-Rechnungspostfach.
    from belegbot.config import ERECHNUNG_REGISTRIERUNG_URL, SPENDEN_URL
    # Update-Hinweis (2o): einziger Abruf von selbst, einmal am Tag, abschaltbar (tests/test_update.py).
    update_url = "https://github.com/eyeCatcher77/belegbot-releases/releases/latest/download/version.json"
    assert update_url in teile
    assert teile <= {"https://autoconfig.thunderbird.net/v1.1/{domain}", "http://127.0.0.1:{server.server_port}",
                     SPENDEN_URL, ERECHNUNG_REGISTRIERUNG_URL, update_url, "http://fremd.example.invalid/version.json"}      # letzte: Selbsttest
    assert all(url.startswith("https://") for url in hilfe)


def test_license_and_notice_name_only_the_author():
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    assert "MIT License" in license_text and "Copyright (c) 2026 Stefan Diller" in license_text
    assert "All rights reserved" not in notice
    assert "UniversalInvoiceMail" in notice and "0ba815e" in notice


def test_build_uses_pinned_versions_and_pinned_actions():
    """Bau aus festgelegten Versionen mit Prüfsummen; Actions per Commit statt per verschiebbarem Tag (2d)."""
    zeilen = [z for z in (ROOT / "requirements-lock.txt").read_text(encoding="utf-8").splitlines() if z and z[0] != "#"]
    assert len(zeilen) > 20 and all(re.fullmatch(r"[\w.-]+==[\w.]+ --hash=sha256:[0-9a-f]{64}", z) for z in zeilen)
    gesperrt = {re.sub(r"[-_.]+", "-", z.split("==")[0]).lower() for z in zeilen}
    for zeile in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        if zeile and zeile[0] != "#":
            assert re.sub(r"[-_.]+", "-", re.split("[>=]=", zeile)[0]).lower() in gesperrt, zeile
    for name in ("ci.yml", "build.yml"):
        text = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
        assert all(re.search(r"@[0-9a-f]{40} # v\d", z) for z in text.splitlines() if "uses:" in z), name
        assert "--require-hashes -r requirements-lock.txt" in text


def test_licence_notes_name_qt_and_lgpl():
    for name in ("docs/TECHNIK.md", "NOTICE"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "PySide6" in text and "LGPL" in text and "lgpl-3.0" in text, name


def test_gitignore_keeps_secrets_and_builds_out():
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").split()
    for entry in ("dist/", "build/", "*.eml", "*.pdf", "config*.json", ".env*", ".claude/"):
        assert entry in ignored


def test_secrets_never_written_to_config_module():
    store = (ROOT / "belegbot" / "store.py").read_text(encoding="utf-8")
    assert "keyring" not in store and "password" not in store.lower()
