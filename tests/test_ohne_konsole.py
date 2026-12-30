"""Stufe 2h-1: Bedingungen des gebauten Programms (``console=False``): ``sys.stdout``/``sys.stderr`` sind None,
``sys.frozen`` ist gesetzt, subprocess liefert None-Ausgaben oder schlägt fehl. Nur erfundene Daten; die echte
Aufgabenplanung und Edge werden nie aufgerufen (subprocess.run ist jeweils ersetzt).
"""

from __future__ import annotations

import logging
import subprocess
import sys

import pytest

from belegbot import __main__ as einstieg
from belegbot import betrieb, cli
from belegbot import models as m
from belegbot.render import edge
from belegbot.store import save_config
from tests.test_betrieb import _factory
from tests.test_mandant_ui import _window, eingerichtet

_run_echt = betrieb._prozess    # echter Prozessweg (subprocess ersetzt); _run lenkt mit BELEGBOT_HOME auf eine Datei


@pytest.fixture
def ohne_konsole(monkeypatch):
    """Wie im Paket: keine Standardausgabe, gefrorenes Programm, keine Konsole zum Anhängen (Aufgabenplanung).
    Aufruf erst im Testkörper: pytest setzt sys.stdout zwischen Vorbereitung und Test wieder auf seine Erfassung."""
    def aus():
        monkeypatch.setattr(sys, "stdout", None)
        monkeypatch.setattr(sys, "stderr", None)
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(einstieg, "_ensure_console", lambda: None)
    return aus


def _ergebnis(stdout=None, stderr=None, code=0, aufrufe=None):
    def run(args, **kw):
        if aufrufe is not None:
            aufrufe.append(kw)
        return subprocess.CompletedProcess(args, code, stdout, stderr)
    return run


# ---------- Befund 1: betrieb._run und is_enabled ----------
def test_run_survives_none_output_and_detaches_stdin(monkeypatch):
    aufrufe = []
    monkeypatch.setattr(betrieb.subprocess, "run", _ergebnis(None, None, 0, aufrufe))
    assert _run_echt(["schtasks", "/Query", "/TN", betrieb.TASK_NAME]) == (0, "")
    assert aufrufe[0]["stdin"] == subprocess.DEVNULL


def test_run_decodes_german_console_output(monkeypatch):
    oem = "FEHLER: Das System kann die angegebene Datei nicht finden. Prüfung über".encode("cp850")
    monkeypatch.setattr(betrieb.subprocess, "run", _ergebnis(b"", oem + b"\x81\xff", 1))
    code, text = _run_echt(["schtasks"])
    assert code == 1 and text.startswith("FEHLER: Das System kann") and "Prüfung über" in text   # ü = 0x81 (cp850/cp437)


def test_run_real_child_with_oem_umlaut_gives_text_not_none():
    """Ursache Befund 1: Mit text=True dekodiert subprocess im Lesethread mit cp1252; das ü der deutschen
    schtasks-Ausgabe (cp850: 0x81) ist dort undefiniert, der Lesethread scheitert und stdout wird None."""
    kind = [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'Status: Wird ausgef\\x81hrt')"]
    code, text = _run_echt(kind)
    assert code == 0 and text.startswith("Status: Wird ausgef") and text.endswith("hrt")


def test_run_reports_failure_instead_of_raising(monkeypatch):
    def kaputt(args, **kw):
        raise OSError("schtasks nicht gefunden")
    monkeypatch.setattr(betrieb.subprocess, "run", kaputt)
    code, text = _run_echt(["schtasks"])
    assert code != 0 and "schtasks nicht gefunden" in text


def test_is_enabled_never_raises_and_logs(caplog):
    def runner(args):
        raise TypeError("unsupported operand type(s) for +: 'NoneType' and 'str'")
    with caplog.at_level(logging.WARNING):
        assert betrieb.is_enabled(runner) is False
    assert "Aufgabenplanung nicht abfragbar" in caplog.text


def test_overview_reload_survives_scheduler_without_output(qapp, tmp_path, monkeypatch):
    """Befund 1: Farbschema-Wechsel und Ende eines Abrufs laden die Übersicht neu → is_enabled → _run."""
    monkeypatch.setattr(betrieb.subprocess, "run", _ergebnis(None, None, 0))
    monkeypatch.setattr(betrieb, "_run", _run_echt)
    win = _window(eingerichtet(tmp_path))                  # ohne task_runner: echter Pfad über betrieb._run
    assert win.hintergrund is True
    win.show()
    win._schema_gewechselt("dunkel")                       # wie beim Umschalten des Farbschemas
    win.reload()                                           # wie nach einem Abruf (on_done)
    win.close()


# ---------- Befund 2: Kommandozeile und Hintergrundlauf ohne Konsole ----------
def test_version_without_console(ohne_konsole):
    ohne_konsole()
    assert einstieg.main(["--version"]) == 0


@pytest.mark.parametrize("als_json", [False, True])
def test_background_run_without_console_logs_instead_of_printing(ohne_konsole, tmp_path, caplog, als_json):
    ohne_konsole()
    args = ["--run", "--hintergrund", "--config", str(save_config(m.Config(), tmp_path / "c.json"))]
    with caplog.at_level(logging.INFO):
        code = cli.run_cli(args + (["--json"] if als_json else []), context_factory=_factory(tmp_path, {}),
                           notifier=lambda *a: None)
    assert code == 0
    assert ("0 Einträge, 0 gesendet" in caplog.text) or ('"belege": []' in caplog.text)


def test_busy_lock_message_without_console(ohne_konsole, tmp_path, caplog):
    ohne_konsole()
    args = ["--run", "--hintergrund", "--config", str(save_config(m.Config(), tmp_path / "c.json"))]
    with betrieb.lauf_sperre(wer="Test") as frei, caplog.at_level(logging.INFO):
        assert frei
        assert cli.run_cli(args, context_factory=_factory(tmp_path, {}), notifier=lambda *a: None) == 3
    assert "Ein anderer Abruf läuft gerade" in caplog.text


@pytest.mark.parametrize("hintergrund", [True, False])
def test_main_catches_any_cli_error_without_window(ohne_konsole, monkeypatch, caplog, hintergrund):
    ohne_konsole()
    meldungen = []

    def kaputt(argv, **kw):
        raise AttributeError("'NoneType' object has no attribute 'write'")
    monkeypatch.setattr(cli, "run_cli", kaputt)
    monkeypatch.setattr(betrieb, "notify", lambda titel, text, *a, **k: meldungen.append((titel, text)))
    with caplog.at_level(logging.ERROR):
        assert einstieg.main(["--run"] + (["--hintergrund"] if hintergrund else [])) == 1
    assert "Unerwarteter Fehler" in caplog.text and "NoneType" in caplog.text
    assert len(meldungen) == (1 if hintergrund else 0)
    if hintergrund:
        assert meldungen[0][0] == "BelegBot: Fehler"


def test_notification_failure_never_escapes(ohne_konsole, monkeypatch):
    ohne_konsole()
    def kaputt(argv, **kw):
        raise RuntimeError("Abruf kaputt")

    def keine_meldung(*a, **k):
        raise RuntimeError("kein Infobereich")
    monkeypatch.setattr(cli, "run_cli", kaputt)
    monkeypatch.setattr(betrieb, "notify", keine_meldung)
    assert einstieg.main(["--run", "--hintergrund"]) == 1


# ---------- Edge: gleiche Behandlung ----------
def test_edge_survives_none_output_and_detaches_stdin(monkeypatch, tmp_path):
    aufrufe = []
    monkeypatch.setattr(edge.subprocess, "run", _ergebnis(None, None, 1, aufrufe))
    exe = tmp_path / "msedge.exe"
    exe.write_bytes(b"")
    result = edge.EdgeRenderer(edge_path=exe, profile_root=tmp_path).render("<p>x</p>", tmp_path / "o.pdf")
    assert not result.ok and "Exit 1" in result.detail
    assert aufrufe[0]["stdin"] == subprocess.DEVNULL
