"""Stufe 2o: Mailinhalt bleibt nie im Temp-Ordner liegen, auch wenn Edge-Kindprozesse noch Dateien offen halten.

Ursache des CI-Fehlers vom 18.12.2026: Kindprozesse von Edge erben die Ausgabedateien (stdout/stderr) und halten sie
noch kurz nach dem Ende des Hauptprozesses offen; Löschen scheitert dann mit WinError 32 und wurde verschluckt.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from belegbot.render import edge
from belegbot.render.edge import EdgeRenderer
from belegbot.render.fake import minimal_pdf


@pytest.fixture
def temp(tmp_path, monkeypatch):
    ordner = tmp_path / "temp"
    ordner.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(ordner))
    return ordner


@pytest.fixture
def kinder():
    prozesse = []
    yield prozesse
    for proc in prozesse:
        proc.kill()
        proc.wait(10)


def _edge_mit_kind(kinder, sekunden):
    """Attrappe: schreibt die PDF und endet sofort, ein Kindprozess hält stderr weiter offen (wie Edge)."""
    def lauf(args, **kw):
        kinder.append(subprocess.Popen([sys.executable, "-c", f"import time; time.sleep({sekunden})"],
                                       stdout=kw["stdout"], stderr=kw["stderr"], stdin=subprocess.DEVNULL))
        Path(next(a for a in args if a.startswith("--print-to-pdf=")).split("=", 1)[1]).write_bytes(minimal_pdf())
        return subprocess.CompletedProcess(args, 0, "", "")
    return lauf


def _renderer(tmp_path):
    exe = tmp_path / "msedge.exe"
    exe.write_bytes(b"")
    return EdgeRenderer(edge_path=exe, profile_root=tmp_path / "edge", timeout=5)


def test_folder_is_removed_although_a_child_keeps_the_output_open(tmp_path, temp, kinder, monkeypatch):
    monkeypatch.setattr(edge.subprocess, "run", _edge_mit_kind(kinder, 1.5))
    assert _renderer(tmp_path).render("<p>x</p>", tmp_path / "o.pdf").ok
    assert list(temp.iterdir()) == []


def test_mail_content_goes_at_once_and_the_rest_with_the_next_document(tmp_path, temp, kinder, monkeypatch, caplog):
    """Hält ein Prozess länger als die Wartezeit: die HTML ist trotzdem weg, der Ordner folgt beim nächsten Beleg."""
    monkeypatch.setattr(edge, "LOESCHEN_WARTEN", 0.3)
    monkeypatch.setattr(edge.subprocess, "run", _edge_mit_kind(kinder, 60))
    renderer = _renderer(tmp_path)
    assert renderer.render("<p>Geheimer Mailtext</p>", tmp_path / "o.pdf").ok
    assert not list(temp.rglob("*.html")) and len(list(temp.iterdir())) == 1
    assert "noch gesperrt" in caplog.text
    kinder[0].kill()
    kinder[0].wait(10)
    monkeypatch.setattr(edge.subprocess, "run", _edge_mit_kind(kinder, 0))
    monkeypatch.setattr(edge, "LOESCHEN_WARTEN", 5.0)
    assert renderer.render("<p>y</p>", tmp_path / "o.pdf").ok
    assert list(temp.iterdir()) == []


def test_start_removes_old_leftovers_only(tmp_path, temp):
    profile = tmp_path / "edge"
    alt, neu = time.time() - 2 * 3600, time.time()
    for wurzel, name, zeit in ((temp, "belegbot-html-alt", alt), (temp, "belegbot-pdf-alt", alt),
                               (temp, "belegbot-dkim-alt", alt), (temp, "belegbot-update-alt", alt),
                               (temp, "belegbot-html-neu", neu), (temp, "fremd-alt", alt), (profile, "a" * 32, alt)):
        ordner = wurzel / name
        ordner.mkdir(parents=True)
        (ordner / "beleg.html").write_text("x", encoding="utf-8")
        os.utime(ordner, (zeit, zeit))
    edge.reste_aufraeumen(profile)
    # frische Ordner können einem zweiten, gerade laufenden Abruf gehören; Fremdes bleibt immer
    assert sorted(p.name for p in temp.iterdir()) == ["belegbot-html-neu", "fremd-alt"]
    assert list(profile.iterdir()) == []


def test_window_and_command_line_clean_up_at_start(monkeypatch, tmp_path):
    from belegbot import __main__ as einstieg
    aufrufe = []
    monkeypatch.setattr(edge, "reste_aufraeumen", lambda *a: aufrufe.append(1))
    monkeypatch.setattr("belegbot.cli.run_cli", lambda argv: 0)
    monkeypatch.setattr("belegbot.ui.mandant.run_gui", lambda argv: 0)
    assert einstieg.main(["--run"]) == 0 and einstieg.main([]) == 0
    assert len(aufrufe) == 2
