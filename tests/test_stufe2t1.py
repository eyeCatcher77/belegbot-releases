"""Stufe 2t-1: befristete Pillow-Ausnahme in der Paketprüfung (CVE-2026-137940, PIL.ImageMath)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from packaging.version import Version

from scripts.pip_audit_check import ignored_ids

ROOT = Path(__file__).resolve().parents[1]
PILLOW_CVE = "CVE-2026-137940"
LETZTE_BETROFFENE = Version("13.0.0")


def _pruefe_pillow_ausnahme(lock: str, ausnahmen: list[str]) -> None:
    gefunden = re.findall(r"^pillow==([^\s;]+)", lock, flags=re.M | re.I)
    assert len(gefunden) == 1, "Pillow steht nicht genau einmal in requirements-lock.txt"
    if Version(gefunden[0]) > LETZTE_BETROFFENE:
        assert PILLOW_CVE not in ausnahmen, f"Pillow-Ausnahme {PILLOW_CVE} entfernen"


def test_pillow_exception_must_go_once_a_fixed_version_is_locked():
    _pruefe_pillow_ausnahme((ROOT / "requirements-lock.txt").read_text(encoding="utf-8"), ignored_ids())


def test_pillow_exception_check_fires_only_for_newer_versions():
    for neu in ("13.0.1", "13.1.0", "14.0.0"):
        with pytest.raises(AssertionError, match=f"Pillow-Ausnahme {PILLOW_CVE} entfernen"):
            _pruefe_pillow_ausnahme(f"pillow=={neu} --hash=sha256:0", [PILLOW_CVE])
        _pruefe_pillow_ausnahme(f"pillow=={neu} --hash=sha256:0", [])
    _pruefe_pillow_ausnahme("pillow==13.0.0 --hash=sha256:0", [PILLOW_CVE])


def test_belegbot_never_uses_imagemath():
    """Stützt die Begründung der Ausnahme: Das Wort kommt im ganzen Paket nicht vor, auch nicht als später Import."""
    quellen = {p: p.read_text(encoding="utf-8") for p in (ROOT / "belegbot").rglob("*.py")}
    assert any("from PIL import" in text for text in quellen.values())  # die Suche erfasst die Pillow-Nutzung
    assert [str(p.relative_to(ROOT)) for p, text in quellen.items() if "ImageMath" in text] == []
