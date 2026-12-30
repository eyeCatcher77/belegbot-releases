"""Leak-Gate: findet echte Adressen, IBAN, Kennwörter, Zieladressen; erlaubt Testdomains.

Die verbotenen Muster werden zur Laufzeit zusammengesetzt, damit diese Datei selbst sauber bleibt.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import leak_gate  # noqa: E402

AT = "@"


def _rules(text):
    return [rule for _, rule, _ in leak_gate.scan_text(text)]


def test_test_domains_are_allowed():
    text = "\n".join(["rechnung" + AT + "shop.example.com", "x" + AT + "ziel.example.invalid",
                      "noreply" + AT + "github.com", "a" + AT + "localhost",
                      "Co-Authored-By: Claude <noreply" + AT + "anthropic.com>"])
    assert _rules(text) == []
    assert _rules("jemand" + AT + "anthropic.com") == ["mailadresse"]      # nur die noreply-Adresse ist frei


def test_real_address_and_upload_target_are_found():
    assert _rules("kontakt" + AT + "beispielfirma-echt.de") == ["mailadresse"]
    assert "zieladresse" in _rules("abc-123" + AT + "upload" + "mail.datev" + ".de")


def test_iban_and_secret_are_found():
    assert _rules("IBAN " + "DE89 3704 0044 " + "0532 0130 00") == ["iban"]
    assert _rules("pass" + "word = " + '"' + "Sommer2026!" + '"') == ["kennwort"]


def test_marker_skips_line_and_hits_are_masked():
    line = "kontakt" + AT + "beispielfirma-echt.de"
    marked = line + "  # leak-gate" + ": ok"
    assert leak_gate.scan_text(marked, marker_gilt=True) == []          # nur für Dateien unter tests/ (2d-1)
    assert _rules(marked) == ["mailadresse"]
    shown = leak_gate.scan_text(line)[0][2]
    assert shown != line and "…" in shown


def test_no_hashes_left_in_gate():
    source = (ROOT / "scripts" / "leak_gate.py").read_text(encoding="utf-8")
    # Sperrliste nie als Prüfsummen im Repo; sha256 dient seit 2d-1 nur der Freigabe von Bildern
    assert "DENY_HASHES" not in source and not re.search(r"\b[0-9a-f]{32,}\b", source)


def test_deny_list_plain_words_and_phrases(monkeypatch):
    monkeypatch.setattr(leak_gate, "DENY_WORDS", leak_gate.parse_deny_list("muster" + "kanzlei\n# Kommentar\n"
                                                                            "beispiel partner gmbh, erfundenstadt"))
    assert _rules("Erstellt von Muster" + "kanzlei Elmsbach") == ["sperrliste"]
    assert _rules("Beispiel Partner GmbH, Erfundenstadt") == ["sperrliste", "sperrliste"]
    assert _rules("Musterkanzleien und Stefan") == []  # Einzelwort nur als ganzes Wort


def test_deny_list_from_file_and_env(tmp_path):
    deny = tmp_path / ".leak-deny.local"
    deny.write_text("wortaus" + "datei\n", encoding="utf-8")
    words, origin = leak_gate.load_deny_list(env={"LEAK_DENY": "wortaus" + "secret"}, path=deny)
    assert words == {"wortausdatei", "wortaussecret"} and origin == [".leak-deny.local", "LEAK_DENY"]
    assert leak_gate.load_deny_list(env={}, path=tmp_path / "fehlt") == (set(), [])


def test_missing_deny_list_warns_but_does_not_fail(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(leak_gate, "DENY_FILE", tmp_path / "fehlt")
    monkeypatch.delenv("LEAK_DENY", raising=False)
    clean = tmp_path / "ok.txt"
    clean.write_text("nichts zu sehen", encoding="utf-8")
    assert leak_gate.main([str(clean)]) == 0
    assert "WARNUNG Leak-Gate: keine Sperrliste" in capsys.readouterr().err


def test_counterprobe_with_temporary_deny_file(tmp_path, monkeypatch, capsys):
    deny = tmp_path / ".leak-deny.local"
    deny.write_text("quarkelwitz\n", encoding="utf-8")
    monkeypatch.setattr(leak_gate, "DENY_FILE", deny)
    monkeypatch.delenv("LEAK_DENY", raising=False)
    dirty = tmp_path / "leck.txt"
    dirty.write_text("Gruss aus Quarkelwitz", encoding="utf-8")
    assert leak_gate.main([str(dirty)]) == 1
    out = capsys.readouterr().out
    assert "sperrliste" in out and "Quarkelwitz" not in out and "quarkelwitz" not in out


def test_cli_exit_code_on_file(tmp_path, capsys):
    clean, dirty = tmp_path / "ok.txt", tmp_path / "leck.txt"
    clean.write_text("nichts zu sehen", encoding="utf-8")
    dirty.write_text("an " + "abc" + AT + "upload" + "mail.datev.de", encoding="utf-8")
    assert leak_gate.main([str(clean)]) == 0
    assert leak_gate.main([str(dirty)]) == 1
    assert "LEAK" in capsys.readouterr().out
