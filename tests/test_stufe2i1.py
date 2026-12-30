"""Stufe 2i-1: EdgeRenderer wartet auf die fertige PDF, versucht „Exit 0 ohne PDF und ohne Ausgabe“ genau einmal neu
und protokolliert Edge-Ausgaben; Selbsttest ``--selbsttest-pdf``. Fake-Edge ersetzt subprocess.run, Edge wird nie
aufgerufen; nur erfundene Daten."""

from __future__ import annotations

import io
import logging
import subprocess
import threading
import time
from pathlib import Path

from belegbot import cli
from belegbot.render import edge
from belegbot.render.edge import EdgeRenderer, ist_gueltige_pdf
from belegbot.erechnung import PdfInfo
from belegbot.render.fake import minimal_pdf
from belegbot.selbsttest import selbsttest_pdf


def _ziel(args) -> Path:
    return Path(next(a for a in args if a.startswith("--print-to-pdf=")).split("=", 1)[1])


def _profil(args) -> str:
    return next(a for a in args if a.startswith("--user-data-dir="))


class FakeEdge:
    """Je Aufruf ein Verhalten: ("verzoegert", s) schreibt die PDF nach s Sekunden in zwei Teilen, erst nach dem
    Prozessende; ("stumm",) Exit 0 ohne PDF und ohne Ausgabe; ("fehler", code, stderr) ohne PDF mit Ausgabe."""

    def __init__(self, *verhalten):
        self.verhalten = list(verhalten)
        self.aufrufe = []
        self.html_da_beim_schreiben = []
        self.threads = []

    def __call__(self, args, **kw):
        self.aufrufe.append(args)
        art, *rest = self.verhalten.pop(0)
        if art == "verzoegert":
            html = Path(args[-1].replace("file:///", "", 1))
            ziel = _ziel(args)

            def schreiben():
                time.sleep(rest[0] / 2)
                ziel.write_bytes(minimal_pdf()[:40])                 # halb geschrieben: noch ohne %%EOF
                time.sleep(rest[0] / 2)
                self.html_da_beim_schreiben.append(html.is_file())
                ziel.write_bytes(minimal_pdf())
            t = threading.Thread(target=schreiben)
            t.start()
            self.threads.append(t)
            return subprocess.CompletedProcess(args, 0, "", "")
        if art == "stumm":
            return subprocess.CompletedProcess(args, 0, "", None)
        return subprocess.CompletedProcess(args, rest[0], "", rest[1])


def _renderer(monkeypatch, tmp_path, fake, timeout=5.0):
    exe = tmp_path / "msedge.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(edge.subprocess, "run", fake)
    return EdgeRenderer(edge_path=exe, profile_root=tmp_path / "edge", timeout=timeout)


def test_waits_for_complete_pdf_and_keeps_html_until_then(monkeypatch, tmp_path):
    fake = FakeEdge(("verzoegert", 0.8))
    out = tmp_path / "o.pdf"
    result = _renderer(monkeypatch, tmp_path, fake).render("<p>x</p>", out)
    for t in fake.threads:
        t.join()
    assert result.ok and ist_gueltige_pdf(out) and len(fake.aufrufe) == 1
    assert fake.html_da_beim_schreiben == [True]                    # HTML erst nach der fertigen PDF gelöscht
    assert list((tmp_path / "edge").iterdir()) == []


def test_silent_exit_retries_once_with_new_profile(monkeypatch, tmp_path, caplog):
    caplog.set_level(logging.WARNING, logger="belegbot.render.edge")
    fake = FakeEdge(("stumm",), ("verzoegert", 0.2))
    result = _renderer(monkeypatch, tmp_path, fake, timeout=1).render("<p>x</p>", tmp_path / "o.pdf")
    for t in fake.threads:
        t.join()
    assert result.ok and len(fake.aufrufe) == 2
    assert _profil(fake.aufrufe[0]) != _profil(fake.aufrufe[1])
    assert "Versuch 1) lieferte kein PDF: Exit 0, stdout='', stderr=''" in caplog.text


def test_silent_exit_twice_gives_clear_error(monkeypatch, tmp_path, caplog):
    caplog.set_level(logging.WARNING, logger="belegbot.render.edge")
    fake = FakeEdge(("stumm",), ("stumm",))
    out = tmp_path / "o.pdf"
    result = _renderer(monkeypatch, tmp_path, fake, timeout=0.5).render("<p>x</p>", out)
    assert not result.ok and len(fake.aufrufe) == 2 and not out.exists()
    assert result.detail == ("Edge hat sich zweimal ohne Ausgabe beendet und kein PDF erzeugt (Exit 0). "
                             "Edge einmal öffnen und schließen, dann erneut versuchen.")
    assert "Versuch 1)" in caplog.text and "Versuch 2)" in caplog.text


def test_silent_exit_waits_short_not_full_timeout(monkeypatch, tmp_path):
    standard = EdgeRenderer(edge_path=tmp_path / "x.exe", profile_root=tmp_path)
    assert (standard.stumm_wartezeit, standard.timeout) == (15.0, 60.0)
    fake = FakeEdge(("stumm",), ("stumm",))
    renderer = _renderer(monkeypatch, tmp_path, fake, timeout=60)
    renderer.stumm_wartezeit = 0.3
    start = time.monotonic()
    result = renderer.render("<p>x</p>", tmp_path / "o.pdf")
    assert not result.ok and len(fake.aufrufe) == 2
    assert time.monotonic() - start < 5                             # 2 × 0,3 s statt 2 × 60 s


def test_failure_with_output_is_logged_and_not_retried(monkeypatch, tmp_path, caplog):
    caplog.set_level(logging.WARNING, logger="belegbot.render.edge")
    fake = FakeEdge(("fehler", 0, "erfundene Meldung von Edge"))
    result = _renderer(monkeypatch, tmp_path, fake, timeout=0.5).render("<p>x</p>", tmp_path / "o.pdf")
    assert not result.ok and len(fake.aufrufe) == 1
    assert result.detail == "Edge lieferte kein PDF (Exit 0) erfundene Meldung von Edge"
    assert "stderr='erfundene Meldung von Edge'" in caplog.text


def test_selbsttest_passes_with_delayed_fake_edge(monkeypatch, tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="belegbot.selbsttest")
    geprueft = []                                                    # Fake-Edge ersetzt subprocess.run überall (2d-1)
    muster = PdfInfo(text="Rechnung\nRechnungsnummer MS-1\nRechnungsdatum 01.12.2026\nGesamt 2,99 €")
    monkeypatch.setattr("belegbot.pdfpruefung.pdf_pruefen", lambda daten: geprueft.append(daten) or muster)
    fake = FakeEdge(("verzoegert", 0.5))
    out = io.StringIO()
    assert selbsttest_pdf(out, _renderer(monkeypatch, tmp_path, fake)) == 0
    for t in fake.threads:
        t.join()
    groesse = len(minimal_pdf())
    assert out.getvalue() == f"Selbsttest PDF bestanden: {groesse} Bytes\n"
    assert f"Selbsttest PDF bestanden: {groesse} Bytes" in caplog.text
    assert not _ziel(fake.aufrufe[0]).exists()                      # Temp-PDF wieder gelöscht
    assert geprueft == [minimal_pdf()]


def test_selbsttest_fails_when_pdf_check_process_fails(monkeypatch, tmp_path):
    from belegbot import pdfpruefung

    def kaputt(_daten):
        raise pdfpruefung.ZuAufwendig("Muster")
    monkeypatch.setattr(pdfpruefung, "pdf_pruefen", kaputt)
    out = io.StringIO()
    assert selbsttest_pdf(out, _renderer(monkeypatch, tmp_path, FakeEdge(("verzoegert", 0.1)))) == 1
    assert "Selbsttest PDF-Auswertung nicht bestanden: Muster" in out.getvalue()


def test_selbsttest_fails_when_edge_writes_nothing(monkeypatch, tmp_path, caplog):
    fake = FakeEdge(("stumm",), ("stumm",))
    out = io.StringIO()
    assert selbsttest_pdf(out, _renderer(monkeypatch, tmp_path, fake, timeout=0.3)) == 1
    assert out.getvalue().startswith("Selbsttest PDF nicht bestanden: Edge hat sich zweimal ohne Ausgabe beendet")


def test_cli_offers_selbsttest_in_help():
    assert "--selbsttest-pdf" in cli.build_parser().format_help()
