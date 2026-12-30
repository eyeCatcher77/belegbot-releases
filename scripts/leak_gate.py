#!/usr/bin/env python3
"""Leak-Gate: verhindert, dass Adressen, Zieladressen, IBANs, Kennwörter oder gesperrte Namen ins Repo gelangen.

Nur Standardbibliothek. Aufrufe:
  leak_gate.py --staged              gestagte Dateien (pre-commit-Hook)
  leak_gate.py --commit-msg DATEI    Commit-Nachricht (commit-msg-Hook)
  leak_gate.py --all                 alle versionierten Dateien (CI)
  leak_gate.py --messages            alle Commit-Nachrichten (CI)
  leak_gate.py DATEI …               einzelne Dateien (Gegenprobe)
  leak_gate.py --veroeffentlichung ORDNER [--sperrliste DATEI] [DATEI …]
                                     Export vor der Veröffentlichung: jede Datei muss auf der Inventarliste
                                     ``freigabeliste.txt`` stehen, und eine Sperrliste ist Pflicht

Gesperrte Namen prüft das Gate gegen eine Sperrliste im Klartext aus ``.leak-deny.local``
(lokal, nie im Repo) und/oder der Umgebungsvariable ``LEAK_DENY`` (CI-Secret). Fehlt beides,
warnt es deutlich, bricht aber nicht ab (Ausnahme: ``--veroeffentlichung``). Das ist auch bei Pull Requests aus
fremden Forks so: GitHub gibt ihnen das Secret nicht; alle anderen Regeln gelten weiter.

Treffer werden nur gekürzt ausgegeben. Eine Zeile mit ``leak-gate: ok`` wird nur in Dateien unter ``tests/``
übersprungen (erfundene Testwerte) und nie bei gesperrten Namen. Dateien, die kein UTF-8-Text sind, gelten als
Treffer; Bilder überspringt das Commit-Gate und nennt sie. Exit-Code 1 bei Treffern, 2 ohne Pflicht-Sperrliste.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess  # nur git, ohne Shell  # nosec B404
import sys
from pathlib import Path
from typing import Iterable, List, Tuple

ALLOWED_EMAIL_DOMAINS = ("example.com", "example.org", "example.net", "localhost")
ALLOWED_EMAIL_SUFFIXES = (".invalid", ".example", ".test")
ALLOWED_EMAILS = {"noreply@github.com", "noreply@anthropic.com",  # öffentliche Absender in Commit-Trailern
                  "belegbot@mail.de"}  # Datenschutz-Kontakt in DATENSCHUTZ.md, zur Veröffentlichung bestimmt

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
UPLOADMAIL_RE = re.compile(r"@uploadmail\.datev\.de", re.IGNORECASE)
IBAN_RE = re.compile(r"\bDE\d{2}(?: ?\d{4}){4} ?\d{2}\b")
SECRET_RE = re.compile(r"\b(password|passwort|kennwort|pwd|secret|token)\s*[:=]\s*([\"'])[^\"'\s]{4,}\2", re.IGNORECASE)
TOKEN_RE = re.compile(r"[a-zäöüß0-9-]+")

# Sperrliste (Namen und Orte) steht nie im Repo: lokal in DENY_FILE (per .gitignore ausgeschlossen),
# in der CI im GitHub-Secret LEAK_DENY. Ein Eintrag je Zeile (oder kommagetrennt), "#" = Kommentar.
DENY_FILE = Path(__file__).resolve().parents[1] / ".leak-deny.local"
DENY_ENV = "LEAK_DENY"
DENY_WORDS: set = set()

BILDER = {".ico", ".png", ".jpg", ".jpeg", ".gif"}      # im Commit-Gate übersprungen und aufgelistet
# Inhalt meist gepackt; eine PDF kann trotzdem reines ASCII sein und gälte sonst als geprüfter Text
NICHT_PRUEFBAR = {".pdf", ".zip", ".exe", ".dll", ".pyd", ".docx", ".xlsx", ".xlsm", ".pptx", ".7z", ".msi", ".msix"}
MARKER = "leak-gate: ok"
# Private Schlüssel für Updates (scripts/update_schluessel.py): am Anfang einer Zeile unter jedem Dateinamen gesperrt
KENNUNG_SCHLUESSEL, ENDUNG_SCHLUESSEL = "BELEGBOT-UPDATE-SCHLUESSEL-V1", ".belegbotkey"
FREIGABELISTE = Path(__file__).resolve().with_name("freigabeliste.txt")


def _mask(text: str) -> str:
    text = text.strip()
    return text[:3] + "…" + text[-3:] if len(text) > 8 else text[:2] + "…"


def _email_allowed(address: str, domain: str) -> bool:
    domain = domain.lower()
    return (address.lower() in ALLOWED_EMAILS or domain in ALLOWED_EMAIL_DOMAINS
            or domain.endswith(tuple("." + d for d in ALLOWED_EMAIL_DOMAINS))
            or domain.endswith(ALLOWED_EMAIL_SUFFIXES))


def _muster(line: str) -> List[Tuple[str, str]]:
    findings = []
    if UPLOADMAIL_RE.search(line):
        findings.append(("zieladresse", "…@upload…"))
    for match in EMAIL_RE.finditer(line):
        if not UPLOADMAIL_RE.search(match.group(0)) and not _email_allowed(match.group(0), match.group(1)):
            findings.append(("mailadresse", _mask(match.group(0))))
    findings += [("iban", _mask(match.group(0))) for match in IBAN_RE.finditer(line)]
    findings += [("kennwort", match.group(1) + "=…") for match in SECRET_RE.finditer(line)]
    return findings


def scan_text(text: str, marker_gilt: bool = False) -> List[Tuple[int, str, str]]:
    """(Zeile, Regel, gekürzter Treffer) je Fund. ``marker_gilt`` nur für Dateien unter ``tests/``."""
    findings = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not (marker_gilt and MARKER in line):
            findings += [(lineno, rule, shown) for rule, shown in _muster(line)]
        if line.lstrip("\ufeff \t").startswith(KENNUNG_SCHLUESSEL):
            findings.append((lineno, "schluesseldatei", "privater Schlüssel für Updates"))
        lower = line.lower()
        tokens = set(TOKEN_RE.findall(lower))
        for word in DENY_WORDS:
            if (word in tokens) if TOKEN_RE.fullmatch(word) else (word in lower):
                findings.append((lineno, "sperrliste", _mask(word)))
    return findings


def parse_deny_list(text: str) -> set:
    words = set()
    for line in (text or "").splitlines():
        line = line.split("#", 1)[0]
        words.update(w.strip().lower() for w in line.split(",") if w.strip())
    return words


def load_deny_list(env: dict | None = None, path: Path | None = None) -> Tuple[set, List[str]]:
    """Sperrliste aus Datei und/oder Umgebungsvariable; zweiter Wert = Herkunft (leer = keine)."""
    env = os.environ if env is None else env
    path = DENY_FILE if path is None else path
    words, origin = set(), []
    if path.is_file():
        data = path.read_bytes()         # Windows-Editoren schreiben auch UTF-8 mit BOM oder UTF-16
        utf16 = data.startswith((b"\xff\xfe", b"\xfe\xff"))
        words |= parse_deny_list(data.decode("utf-16" if utf16 else "utf-8-sig", errors="replace"))
        origin.append(path.name)
    if env.get(DENY_ENV, "").strip():
        words |= parse_deny_list(env[DENY_ENV])
        origin.append(DENY_ENV)
    return words, origin


WARN_NO_DENY = ("WARNUNG Leak-Gate: keine Sperrliste gefunden (weder .leak-deny.local "
                "noch Secret LEAK_DENY). Namen werden NICHT geprüft. Vorlage: .leak-deny.local.example")


def _git(*args: str) -> bytes:
    # Entwicklerwerkzeug, feste Argumente ohne Shell; git kommt aus dem Suchpfad des Entwicklers
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout  # nosec B603 B607


def _decode(data: bytes) -> str | None:
    """Text oder None, wenn der Inhalt nicht sicher prüfbar ist (NUL-Byte an beliebiger Stelle, kein UTF-8)."""
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _ist_schluesseldatei(name: str, data: bytes) -> bool:
    """Auch als Bild getarnt oder von einem Windows-Editor in UTF-16 gespeichert."""
    kopf = data.removeprefix(b"\xef\xbb\xbf").removeprefix(b"\xff\xfe").removeprefix(b"\xfe\xff")
    return name.lower().endswith(ENDUNG_SCHLUESSEL) or kopf.startswith(
        tuple(KENNUNG_SCHLUESSEL.encode(k) for k in ("utf-8", "utf-16-le", "utf-16-be")))


def _text(name: str, data: bytes) -> str | None:
    if _ist_schluesseldatei(name, data):
        return KENNUNG_SCHLUESSEL              # scan_text meldet sie, der Inhalt wird nie ausgegeben
    return None if Path(name).suffix.lower() in NICHT_PRUEFBAR else _decode(data)


def _ist_bild(path: str) -> bool:
    return Path(path).suffix.lower() in BILDER


def _unter_tests(name: str) -> bool:
    return name.replace("\\", "/").startswith("tests/")


# ---------- Inventarliste für die Veröffentlichung ----------
def lade_inventar(path: Path | None = None) -> Tuple[set, set, dict]:
    """(erlaubte Endungen, erlaubte Dateinamen, Pfad → SHA-256 für nicht lesbare Dateien)."""
    endungen, namen, summen = set(), set(), {}
    for line in (path or FREIGABELISTE).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        summe = re.fullmatch(r"([0-9a-f]{64}) +(\S.*)", line)
        if not line or line.startswith("#"):
            continue
        if summe:
            summen[summe.group(2)] = summe.group(1)
        elif line.startswith("*."):
            endungen.add(line[1:])
        else:
            namen.add(line)
    return endungen, namen, summen


def inventar_fehler(name: str, data: bytes, inventar: Tuple[set, set, dict]) -> str:
    """Leerer Text = erlaubt, sonst der Grund."""
    endungen, namen, summen = inventar
    if name in summen:
        return "" if hashlib.sha256(data).hexdigest() == summen[name] else "Prüfsumme passt nicht zur Freigabeliste"
    if name not in namen and Path(name).suffix not in endungen:
        return "steht nicht auf der Freigabeliste"
    return "" if _decode(data) is not None else "nicht prüfbar (kein UTF-8-Text)"


def pruefe_export(ordner: Path) -> Tuple[int, int]:
    """(geprüfte Dateien, Treffer): jede Datei des Exports gegen Inventarliste, Muster und Sperrliste, samt Namen."""
    inventar = lade_inventar()
    checked = total = 0
    for pfad in sorted(p for p in ordner.rglob("*") if not p.is_dir()):
        name, data = pfad.relative_to(ordner).as_posix(), pfad.read_bytes()
        checked += 1
        im_namen = scan_text(name)
        for _, rule, shown in im_namen:
            print(f"LEAK Dateiname: {rule} ({shown})")
        gezeigt = _mask(name) if im_namen else name
        fehler = inventar_fehler(name, data, inventar)
        if fehler:
            print(f"SPERRE {gezeigt}: {fehler}")
        text = _text(name, data) if _ist_schluesseldatei(name, data) else _decode(data)
        funde = scan_text(text or "", _unter_tests(name))
        for lineno, rule, shown in funde:
            print(f"LEAK {gezeigt}:{lineno}: {rule} ({shown})")
        total += len(im_namen) + len(funde) + bool(fehler)
    return checked, total


def _quelle(name: str, data: bytes, uebersprungen: List[str]) -> Iterable[Tuple[str, str | None]]:
    if _ist_bild(name) and not _ist_schluesseldatei(name, data):
        uebersprungen.append(name)
    else:
        yield name, _text(name, data)


def sources(args, uebersprungen: List[str]) -> Iterable[Tuple[str, str | None]]:
    """(Name, Text); Text None = nicht prüfbar. Bilder kommen nur auf die Liste ``uebersprungen``."""
    if args.staged:
        names = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").decode().split("\0")
        for name in filter(None, names):
            yield from _quelle(name, _git("show", f":{name}"), uebersprungen)
    if args.all:
        for name in filter(None, _git("ls-files", "-z").decode().split("\0")):
            if Path(name).is_file():
                yield from _quelle(name, Path(name).read_bytes(), uebersprungen)
    if args.messages:
        log = _git("log", "--all", "--format=%H%x00%B%x01").decode("utf-8", errors="replace")
        for record in filter(str.strip, log.split("\x01")):
            commit, _, body = record.strip().partition("\x00")
            yield f"commit {commit[:9]}", body
    if args.commit_msg:
        lines = Path(args.commit_msg).read_text(encoding="utf-8", errors="replace").splitlines()
        yield "Commit-Nachricht", "\n".join(line for line in lines if not line.startswith("#"))
    for name in args.files:
        yield from _quelle(name, Path(name).read_bytes(), uebersprungen)


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--staged", action="store_true")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--messages", action="store_true")
    parser.add_argument("--commit-msg")
    parser.add_argument("--veroeffentlichung", type=Path, metavar="ORDNER")
    parser.add_argument("--sperrliste", type=Path, metavar="DATEI")
    parser.add_argument("files", nargs="*")
    args = parser.parse_args(argv)
    global DENY_WORDS
    DENY_WORDS, origin = load_deny_list(path=args.sperrliste)
    pflicht = args.veroeffentlichung is not None or args.sperrliste is not None
    if pflicht and (not DENY_WORDS or (args.sperrliste is not None and not args.sperrliste.is_file())):
        print("FEHLER Leak-Gate: Sperrliste fehlt oder ist leer. Ohne sie bleiben Namen ungeprüft, deshalb Abbruch.")
        return 2
    if origin:
        print(f"Leak-Gate: Sperrliste aus {' + '.join(origin)} ({len(DENY_WORDS)} Einträge)")
    else:
        print(("::warning::" if os.environ.get("GITHUB_ACTIONS") else "") + WARN_NO_DENY, file=sys.stderr)
    total = checked = 0
    uebersprungen: List[str] = []
    if args.veroeffentlichung is not None:
        checked, total = pruefe_export(args.veroeffentlichung)
        if not checked:
            print("FEHLER Leak-Gate: Der Export ist leer oder fehlt.")
            return 1
    for name, text in sources(args, uebersprungen):
        checked += 1
        if text is None:
            total += 1
            print(f"LEAK {name}: nicht prüfbar (kein UTF-8-Text)")
            continue
        for lineno, rule, shown in scan_text(text, _unter_tests(name)):
            total += 1
            print(f"LEAK {name}:{lineno}: {rule} ({shown})")
    for name in uebersprungen:
        print(f"Leak-Gate: übersprungen, Bild nicht prüfbar: {name}")
    print(f"Leak-Gate: {checked} Quelle(n) geprüft, {total} Treffer")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
