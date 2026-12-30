"""Programmsymbol und Paketdaten (übernommen und angepasst)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from belegbot.app_icon import icon_path, load_qicon, resource_root

ROOT = Path(__file__).resolve().parents[1]


def test_master_icons_exist():
    png, ico = ROOT / "assets" / "belegbot.png", ROOT / "assets" / "belegbot.ico"
    assert png.is_file() and ico.is_file()
    with Image.open(png) as img:
        assert img.size[0] == img.size[1] >= 256 and img.mode == "RGBA"
        assert img.getextrema()[3][1] > 0
    with Image.open(ico) as img:
        assert (256, 256) in img.info.get("sizes", set()) or img.size == (256, 256)


def test_app_icon_loader_returns_valid_icon(qapp):
    assert resource_root() == ROOT
    assert icon_path() is not None and icon_path().is_file()
    icon = load_qicon()
    assert not icon.isNull()


def test_spec_bundles_assets_and_icon():
    spec = (ROOT / "belegbot.spec").read_text(encoding="utf-8")
    assert "assets" in spec and "belegbot.ico" in spec and "console=False" in spec
