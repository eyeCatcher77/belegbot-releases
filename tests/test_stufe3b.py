"""Stufe 3b: Quelltext zur Veröffentlichung vorbereiten. Startseite, Hinweise zum Quelltext, Workflows ohne Geheimnisse
für Fremde und Übertragung in einen vorhandenen lokalen Klon.

Alle Repos in diesen Tests sind Muster in einem Temp-Ordner, ohne Netz.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from belegbot import config as cfg
from tests.test_stufe2d1 import GEHEIM, _commit, _git, repo  # noqa: F401 – Fixture

ROOT = Path(__file__).resolve().parents[1]
ADRESSE = "https://github.com/eyeCatcher77/belegbot-releases"
SEITE = "https://eyecatcher77.github.io/belegbot-releases/"          # GitHub Pages, zeigt docs/index.html


def _text(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _dateien() -> list:
    """Genau das, was veröffentlicht würde: alle versionierten Dateien."""
    return [n for n in _git(ROOT, "ls-files").splitlines() if (ROOT / n).is_file()]


# ---------- 1 Texte ----------
def test_notice_names_the_public_source():
    notice = " ".join(_text("NOTICE").split())
    assert f"Der Quelltext von BelegBot steht unter {ADRESSE}" in notice
    assert "nicht öffentlich" not in notice


def test_start_page_links_and_images_exist():
    text = _text("README.md")
    assert "nur die fertigen Programme" not in text and "nicht der Quelltext" not in text
    assert re.search(r"Quelltext.*Programme.*Updates", text)
    ziele = re.findall(r"\]\(([^)]+)\)", text)
    lokal = [z.split("#", 1)[0] for z in ziele if not z.startswith("https://")]
    assert {"docs/TECHNIK.md", "SECURITY.md", "LICENSE", "NOTICE", "DATENSCHUTZ.md", "belegbot-github.png",
            "bilder/ablauf.png", "bilder/entscheidung.png", "bilder/start.png", "bilder/assistent-postfach.png",
            "bilder/probelauf.png"} <= set(lokal)
    versioniert = set(_dateien())
    assert [z for z in lokal if z not in versioniert] == []
    assert all(z.startswith((ADRESSE, SEITE, "https://www.paypal.com/")) for z in ziele if z.startswith("https://"))
    assert text.count(cfg.HAFTUNGSHINWEIS) == 1 and cfg.MARKENHINWEIS in text


def test_technical_guide_links_exist_and_explains_the_build():
    text = _text("docs/TECHNIK.md")
    assert "\n## Selbst bauen\n" in text and f"Stand {cfg.VERSION}," in text and "noch kein Release" not in text
    ueberschriften = {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in re.findall(r"^#+ (.+)$", text, re.M)}
    for ziel in re.findall(r"\]\(([^)]+)\)", text):
        if ziel.startswith("#"):
            assert ziel[1:] in ueberschriften, ziel
        elif not ziel.startswith("https://"):
            assert (ROOT / "docs" / ziel).resolve().is_file(), ziel


# Zusammengesetzt, damit diese Datei selbst sauber bleibt
INTERN = re.compile("|".join((r"Users[\\/]+Sta" + "rt", "AgentsToolkit" + "Projects", "BelegBot-Schlu" + "essel", "_cc-ber" + "ichte",
                              "KON" + "ZEPT", "UI-I" + "dee", r"\[[SV]" + r"(?: \d|\])", "Mandanten" + "ansicht", "Kanzlei" + "bez",
                              "Auftrag" + r"(?:geber| \d[a-z]| vom)", r"(?:im|aus dem) Ber" + r"icht\b", "Claude " + "Code",
                              "Stef" + r"ans\b", "von Stef" + "an", "57efc" + "5c6", "348dfa" + "82")))


def test_no_local_paths_and_no_internal_references():
    funde = []
    for name in _dateien():
        if Path(name).suffix in (".png", ".ico"):
            continue
        funde += [f"{name}:{nr}: {t.group(0)}" for nr, zeile in enumerate(_text(name).splitlines(), 1)
                  for t in INTERN.finditer(zeile)]
    assert funde == []


# ---------- 2 Workflows ----------
def test_workflows_give_nothing_to_foreign_pull_requests():
    workflows = sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))
    assert len(workflows) >= 2
    for datei in workflows:
        text = datei.read_text(encoding="utf-8")
        assert not re.search(r"pull_request_target|workflow_run|issue_comment", text), datei.name
        rechte = re.findall(r"^\s*permissions:.*\n((?:\s+\S.*\n)+?)(?=\s*\n|\S)", text, re.M)
        assert [r.split() for r in rechte] == [["contents:", "read"]], datei.name
        assert set(re.findall(r"secrets\.(\w+)", text)) <= {"LEAK_DENY"}, datei.name
        assert all(re.search(r"@[0-9a-f]{40} # v\d", z) for z in text.splitlines() if "uses:" in z), datei.name
        assert "persist-credentials: false" in text and "leak_gate.py --all --messages" in text, datei.name


def test_gate_without_the_secret_only_warns(tmp_path):
    """Bei Pull Requests von Fremden ist das Secret leer: Das Gate prüft alles andere und bricht nicht ab."""
    ordner = tmp_path / "klon"
    (ordner / "scripts").mkdir(parents=True)
    shutil.copy(ROOT / "scripts" / "leak_gate.py", ordner / "scripts")
    (ordner / "gut.txt").write_text("nichts zu sehen\n", encoding="utf-8")
    umgebung = {**os.environ, "LEAK_DENY": "", "GITHUB_ACTIONS": "true", "PYTHONIOENCODING": "utf-8"}

    def lauf():
        return subprocess.run([sys.executable, "scripts/leak_gate.py", "gut.txt"], cwd=ordner, env=umgebung,
                              capture_output=True, text=True, encoding="utf-8")
    ergebnis = lauf()
    assert ergebnis.returncode == 0 and "::warning::" in ergebnis.stderr
    (ordner / "gut.txt").write_text("an kontakt" + "@" + "beispielfirma-echt.de\n", encoding="utf-8")
    assert lauf().returncode == 1


# ---------- 3 Übertragung in einen vorhandenen lokalen Klon ----------
def _skript(quelle: Path, *args: str, shell: str = ""):
    umgebung = {k: v for k, v in os.environ.items() if k.upper() not in ("LEAK_DENY", "PSMODULEPATH")}
    umgebung["PATH"] = str(Path(sys.executable).parent) + os.pathsep + umgebung["PATH"]
    return subprocess.run([shell or shutil.which("pwsh") or "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                           "-File", str(quelle / "scripts" / "veroeffentlichen.ps1"), *args],
                          cwd=quelle.parent, env=umgebung, capture_output=True, text=True, errors="replace", timeout=120)


@pytest.fixture
def klon(repo, tmp_path):  # noqa: F811
    """Muster für das öffentliche Repo: ein bare-Repo als GitHub und ein lokaler Klon davon, mit einer alten Startseite."""
    fern, ordner = tmp_path / "github.git", tmp_path / "klon mit leerzeichen"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(fern))
    _git(tmp_path, "clone", "-q", str(fern), str(ordner))
    _git(ordner, "config", "user.name", "Muster Autor")
    _git(ordner, "config", "user.email", "1+muster" + "@" + "users.noreply.github.com")
    (ordner / "README.md").write_text("alte Startseite\n", encoding="utf-8")
    (ordner / "bilder").mkdir()
    (ordner / "bilder" / "alt.txt").write_text("alt\n", encoding="utf-8")
    _commit(ordner, "Startseite")
    _git(ordner, "push", "-q", "-u", "origin", "HEAD:main")
    (repo / "README.md").write_text("neue Startseite\n", encoding="utf-8")
    hook = repo / ".githooks" / "pre-commit"
    hook.parent.mkdir()
    hook.write_text("#!/bin/sh\n", encoding="utf-8", newline="\n")
    _git(repo, "add", "-A")
    _git(repo, "update-index", "--chmod=+x", ".githooks/pre-commit")
    _git(repo, "commit", "-q", "-m", "Startseite und Hook")
    return ordner


def _unberuehrt(klon: Path, kopf: str) -> None:
    assert _git(klon, "rev-parse", "HEAD") == kopf and _git(klon, "status", "--porcelain") == ""
    assert (klon / "README.md").read_text(encoding="utf-8") == "alte Startseite\n"


@pytest.mark.parametrize("shell", ["", "powershell"], ids=["pwsh", "powershell5"])
def test_transfer_is_one_commit_with_exactly_the_export_and_no_push(repo, klon, shell):  # noqa: F811
    vorher = _git(klon, "rev-parse", "HEAD")
    lauf = _skript(repo, "-Klon", str(klon), shell=shell)
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr
    assert _git(klon, "rev-parse", "HEAD~1") == vorher and _git(klon, "rev-list", "--count", "HEAD") == "2"
    assert _git(klon, "log", "-1", "--format=%s") == "BelegBot 9.9.9"
    assert _git(klon, "rev-parse", "HEAD^{tree}") == _git(repo, "rev-parse", "HEAD^{tree}")     # samt Ausführungsbit
    assert not (klon / "bilder").exists() and _git(klon, "status", "--porcelain") == ""
    assert _git(klon, "rev-parse", "origin/main") == vorher == _git(klon.parent / "github.git", "rev-parse", "main")
    assert "bilder/alt.txt" in lauf.stdout                                                  # Entferntes wird genannt
    assert f"-C '{klon}' push origin main" in lauf.stdout and "Nicht ausgefuehrt" in lauf.stdout
    assert _git(repo, "rev-parse", "HEAD") not in _git(klon, "rev-list", "--all")            # nichts aus der Historie


def test_transfer_with_a_finding_leaves_the_clone_untouched(repo, klon):  # noqa: F811
    kopf = _git(klon, "rev-parse", "HEAD")
    (repo / "notiz.md").write_text(f"Gruss aus {GEHEIM}\n", encoding="utf-8")
    _commit(repo, "mit Fund")
    lauf = _skript(repo, "-Klon", str(klon))
    assert lauf.returncode != 0 and "LEAK notiz.md:1" in lauf.stdout
    _unberuehrt(klon, kopf)


def test_transfer_needs_the_deny_list(repo, klon):  # noqa: F811
    kopf = _git(klon, "rev-parse", "HEAD")
    (repo / ".leak-deny.local").unlink()
    lauf = _skript(repo, "-Klon", str(klon))
    assert lauf.returncode != 0 and "Sperrliste fehlt" in lauf.stdout + lauf.stderr
    _unberuehrt(klon, kopf)


@pytest.mark.parametrize("fall, grund", [
    ("offen", "nicht sauber"), ("voraus", "nicht auf dem Stand"), ("ordner", "kein eigenes Git-Repo"),
    ("unterordner", "kein eigenes Git-Repo"), ("quelle", "private Repo"), ("gleiches-ziel", "private Repo")])
def test_transfer_refuses_a_wrong_target(repo, klon, tmp_path, fall, grund):  # noqa: F811
    ziel = klon
    if fall == "offen":
        (klon / "eigene-notiz.txt").write_text("wichtig\n", encoding="utf-8")
    elif fall == "voraus":
        (klon / "mehr.txt").write_text("schon ein Commit\n", encoding="utf-8")
        _commit(klon, "noch nicht gepusht")
    elif fall == "ordner":
        ziel = tmp_path / "nur-ordner"
        ziel.mkdir()
    elif fall == "unterordner":
        ziel = klon / "bilder"
    elif fall == "quelle":
        ziel = repo
    else:
        _git(repo, "remote", "add", "origin", _git(klon, "remote", "get-url", "origin"))
    kopf, kopf_quelle = _git(klon, "rev-parse", "HEAD"), _git(repo, "rev-parse", "HEAD")
    lauf = _skript(repo, "-Klon", str(ziel))
    assert lauf.returncode != 0 and grund in " ".join((lauf.stdout + lauf.stderr).split())
    assert (_git(klon, "rev-parse", "HEAD"), _git(repo, "rev-parse", "HEAD")) == (kopf, kopf_quelle)
    assert (klon / "README.md").read_text(encoding="utf-8") == "alte Startseite\n"


def test_second_transfer_without_changes_makes_no_commit(repo, klon):  # noqa: F811
    assert _skript(repo, "-Klon", str(klon)).returncode == 0
    _git(klon, "push", "-q", "origin", "main")                       # Muster-Repo im Temp-Ordner
    kopf = _git(klon, "rev-parse", "HEAD")
    lauf = _skript(repo, "-Klon", str(klon))
    assert lauf.returncode != 0 and "schon genau diesen Stand" in " ".join((lauf.stdout + lauf.stderr).split())
    assert _git(klon, "rev-parse", "HEAD") == kopf and _git(klon, "status", "--porcelain") == ""


def test_export_only_writes_files_without_a_repo(repo, tmp_path):  # noqa: F811
    ziel = tmp_path / "nur-dateien"
    lauf = _skript(repo, "-Ziel", str(ziel), "-NurExport")
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr
    dateien = {p.relative_to(ziel).as_posix() for p in ziel.rglob("*") if p.is_file()}
    assert dateien == set(_git(repo, "ls-files").splitlines()) and not (ziel / ".git").exists()


def test_script_never_pushes_clones_or_creates_a_repo():
    text = _text("scripts/veroeffentlichen.ps1")
    code = re.sub(r"<#.*?#>", "", text, flags=re.S)
    aufrufe = [z for z in code.splitlines() if re.search(r"& \$git|\bgh\b", z) and "Write-Output" not in z]
    assert aufrufe and not [z for z in aufrufe if re.search(r"\b(push|clone|fetch|remote add|gh)\b", z)]
    assert text.isascii()
