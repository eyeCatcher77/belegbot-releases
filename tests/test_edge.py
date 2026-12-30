"""EdgeRenderer: Pfadsuche, Aufruf, Zeitüberschreitung und echter Druck (Windows)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from belegbot.render import edge
from belegbot.render.base import build_document
from belegbot.render.edge import EdgeRenderer, find_edge
from belegbot.render.fake import FakeRenderer, minimal_pdf


def test_find_edge_on_windows():
    path = find_edge()
    assert path is not None and path.name.lower() == "msedge.exe" and path.is_file()


def test_find_edge_respects_override(monkeypatch, tmp_path):
    fake = tmp_path / "msedge.exe"
    fake.write_bytes(b"")
    monkeypatch.setenv("BELEGBOT_EDGE", str(fake))
    assert find_edge() == fake
    monkeypatch.setenv("BELEGBOT_EDGE", str(tmp_path / "fehlt.exe"))
    assert find_edge() is None


def test_command_uses_headless_own_profile_and_no_header(tmp_path):
    renderer = EdgeRenderer(edge_path=Path("msedge.exe"), profile_root=tmp_path)
    cmd = renderer.command(tmp_path / "a.html", tmp_path / "a.pdf", tmp_path / "profil")
    assert "--headless" in cmd and "--no-pdf-header-footer" in cmd
    assert f"--user-data-dir={tmp_path / 'profil'}" in cmd
    assert cmd[-1].startswith("file:///")


def test_missing_edge_reports_clear_error(tmp_path):
    result = EdgeRenderer(edge_path=tmp_path / "fehlt.exe", profile_root=tmp_path).render("<p>x</p>", tmp_path / "o.pdf")
    assert not result.ok and "Edge" in result.detail


def test_timeout_is_reported_and_profile_removed(monkeypatch, tmp_path):
    exe = tmp_path / "msedge.exe"
    exe.write_bytes(b"")

    def slow(*a, **k):
        raise subprocess.TimeoutExpired(cmd="msedge", timeout=1)

    monkeypatch.setattr(edge.subprocess, "run", slow)
    renderer = EdgeRenderer(edge_path=exe, profile_root=tmp_path / "edge", timeout=1)
    result = renderer.render("<p>x</p>", tmp_path / "o.pdf")
    assert not result.ok and "nicht geantwortet" in result.detail
    assert list((tmp_path / "edge").iterdir()) == []


def test_real_edge_renders_pdf_with_text_layer(tmp_path):
    from pypdf import PdfReader
    doc = build_document("<h1>Rechnung TEST-0001</h1><p>Summe 29,85 EUR</p>",
                         {"sender": "Shop <rechnung@shop.example.com>", "subject": "Ihre Rechnung", "date": "2026-12-03"})
    out = tmp_path / "beleg.pdf"
    result = EdgeRenderer(profile_root=tmp_path / "edge").render(doc, out)
    assert result.ok, result.detail
    text = "".join(page.extract_text() for page in PdfReader(str(out)).pages)
    assert "TEST-0001" in text and "29,85" in text and "Ihre Rechnung" in text
    assert list((tmp_path / "edge").iterdir()) == []  # eigenes Profil wieder gelöscht


def test_fake_renderer_writes_valid_pdf(tmp_path):
    from pypdf import PdfReader
    renderer = FakeRenderer()
    assert renderer.render("<p>x</p>", tmp_path / "f.pdf").ok
    assert len(PdfReader(str(tmp_path / "f.pdf")).pages) == 1
    assert minimal_pdf().startswith(b"%PDF-1.4")
