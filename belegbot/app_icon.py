"""Anwendungs-Icon aus ``assets/`` (im PyInstaller-Bundle aus ``sys._MEIPASS``)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional


def resource_root() -> Path:
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def icon_path() -> Optional[Path]:
    for name in ("belegbot.ico", "belegbot.png"):
        candidate = resource_root() / "assets" / name
        if candidate.is_file():
            return candidate
    return None


def load_qicon():
    from PySide6.QtGui import QIcon
    path = icon_path()
    return QIcon(str(path)) if path else QIcon()
