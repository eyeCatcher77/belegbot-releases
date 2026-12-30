#!/usr/bin/env python3
"""Prüft requirements.txt mit pip-audit auf bekannte Lücken. Jede gefundene Lücke = Exit-Code ungleich 0.

Ausnahmen nur über ``.pip-audit-ignore.txt``: eine Zeile je Lücke, ``<ID>  <Begründung>``
(z. B. ``GHSA-xxxx-xxxx-xxxx  betrifft nur …, BelegBot nutzt das nicht``). Leere Zeilen und ``#``-Zeilen
werden übersprungen. Ein Eintrag ohne Begründung bricht ab.
"""

from __future__ import annotations

import subprocess  # nur pip-audit, ohne Shell  # nosec B404
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IGNORE_FILE = ROOT / ".pip-audit-ignore.txt"


def ignored_ids(path: Path = IGNORE_FILE) -> list[str]:
    ids = []
    if not path.exists():
        return ids
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) < 2 or not parts[1].strip():
            raise SystemExit(f"{path.name}, Zeile {number}: Ausnahme ohne Begründung ({parts[0]})")
        ids.append(parts[0])
    return ids


def main() -> int:
    cmd = [sys.executable, "-m", "pip_audit", "-r", str(ROOT / "requirements.txt"), "--progress-spinner", "off"]
    for vuln_id in ignored_ids():
        cmd += ["--ignore-vuln", vuln_id]
    print("pip-audit:", " ".join(cmd[1:]), flush=True)
    return subprocess.call(cmd)  # feste Liste ohne Shell, IDs aus versionierter Datei  # nosec B603


if __name__ == "__main__":
    sys.exit(main())
