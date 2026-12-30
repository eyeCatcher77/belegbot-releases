"""Stufe 2d-1: Funde der unabhängigen Prüfung. Je Fund ein Test, der die Lücke nachstellt. Alles erfunden und offline."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import zlib
from email.message import Message
from pathlib import Path

import pytest

from belegbot import erkennung as er
from belegbot import models as m
from belegbot.pipeline import collect, run
from belegbot.render import edge
from belegbot.ui import dry_run as probelauf
from tests.conftest import fetch_from, make_account, make_context, make_profile
from tests.erechnung_fixtures import cii_xml, zugferd_pdf
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung_pdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import leak_gate  # noqa: E402

ECHTE_FRAGE = getattr(probelauf, "frage_fremde_pdf", None)      # conftest ersetzt sie je Test; im alten Stand fehlt sie
PDF = rechnung_pdf("A-1")
ANHANG = [("r.pdf", PDF, "application/pdf")]
AT = "@"
GEHEIM = "quarkel" + "witz"          # erfundener Eintrag der Muster-Sperrliste


# ---------- Fund 1: angelernte Kennung ----------
@pytest.mark.parametrize("anzahl", [5, 10, 50])
def test_f1_poisoned_mailbox_never_sends(tmp_path, anzahl):
    """Der Angreifer füllt das Postfach mit seiner Kennung und schickt dann ein gefälschtes Prüfergebnis."""
    gesendet = []
    konto = make_account()
    konto.imap_host = "imap.unbekannt.example"
    raw = build_mail(attachments=ANHANG, auth="attacker.example; dkim=pass header.d=shop.example.com")
    ctx = make_context(tmp_path, accounts=[konto], fetch=fetch_from({"acc-1": [raw]}), send=lambda *a: gesendet.append(a))
    ctx.fetch_kennungen = lambda *a, **k: ["attacker.example"] * anzahl
    assert [b.status for b in collect(ctx)] == [m.VORSCHLAG]
    run(ctx)
    assert gesendet == []


@pytest.mark.parametrize("host, kennung", [("imap.gmail.com", "mx.google.com"), ("imap.gmx.net", "gmx.net"),
                                           ("imap.web.de", "web.de")])
def test_f1_provider_without_documented_id_is_not_trusted(tmp_path, host, kennung):
    """Ohne belastbare Quelle des Anbieters ist seine Kennung kein Vertrauensanker."""
    konto = make_account()
    konto.imap_host = host
    raw = build_mail(attachments=ANHANG, auth=f"{kennung}; dkim=pass header.i=@shop.example.com")
    ctx = make_context(tmp_path, accounts=[konto], fetch=fetch_from({"acc-1": [raw]}))
    assert [b.status for b in collect(ctx)] == [m.VORSCHLAG]


def test_f1_profile_test_never_promises_more_than_the_run():
    """„Profil testen“ liest nur Kopfzeilen: ein behauptetes Prüfergebnis zählt nicht, „signiert“ ist keine Zusage."""
    kopf = Message()
    kopf["Authentication-Results"] = "attacker.example; dkim=pass header.d=shop.example.com"
    assert not er.HeaderInfo(sender="Shop <r@shop.example.com>", subject="Rechnung", date="2026-12-01", kopf=kopf).signiert


# ---------- Fund 2: abgeschaltete Echtheitsprüfung ----------
@pytest.mark.parametrize("auth", [None, "fail", "pass"])
@pytest.mark.parametrize("absender", ["shop.example.com", ""])
def test_f2_without_dkim_duty_only_suggestion(tmp_path, auth, absender):
    gesendet = []
    ctx = make_context(tmp_path, profiles=[make_profile(dkim_pflicht=False, sender_filter=absender)],
                       fetch=fetch_from({"acc-1": [build_mail(attachments=ANHANG, auth=auth)]}),
                       send=lambda *a: gesendet.append(a))
    assert [b.status for b in collect(ctx)] == [m.VORSCHLAG]
    run(ctx)
    assert gesendet == []


def test_f2_dialog_explains_consequence(qapp):
    from belegbot.ui.dialogs import ProfileDialog
    dialog = ProfileDialog([make_account()], m.Config().belegtypen)
    assert dialog.lbl_dkim.isHidden()
    dialog.ck_dkim.setChecked(False)
    assert not dialog.lbl_dkim.isHidden() and "nur als Vorschlag" in dialog.lbl_dkim.text()


# ---------- Fund 3: PDF-Auswertung ohne Ressourcenlimit ----------
def _pdf_aus(*objekte: bytes) -> bytes:
    """Gültig aufgebaute PDF mit Querverweistabelle; sonst bricht pypdf schon vor der eigentlichen Stelle ab."""
    pdf, stellen = b"%PDF-1.7\n", []
    for nr, objekt in enumerate(objekte, start=1):
        stellen.append(len(pdf))
        pdf += b"%d 0 obj\n" % nr + objekt + b"\nendobj\n"
    tabelle = b"".join(b"%010d 00000 n \n" % stelle for stelle in stellen)
    return (pdf + b"xref\n0 %d\n0000000000 65535 f \n" % (len(objekte) + 1) + tabelle +
            b"trailer\n<< /Root 1 0 R /Size %d >>\nstartxref\n%d\n%%%%EOF\n" % (len(objekte) + 1, len(pdf)))


def _pdf_mit_xml(xml: bytes) -> bytes:
    daten = zlib.compress(xml, 9)
    return _pdf_aus(
        b"<< /Type /Catalog /Pages 2 0 R /Names << /EmbeddedFiles << /Names [(factur-x.xml) 3 0 R] >> >> >>",
        b"<< /Type /Pages /Kids [] /Count 0 >>",
        b"<< /Type /Filespec /F (factur-x.xml) /UF (factur-x.xml) /EF << /F 4 0 R >> >>",
        b"<< /Type /EmbeddedFile /Filter /FlateDecode /Length %d >>\nstream\n" % len(daten) + daten + b"\nendstream")


def _bombe_anhang() -> bytes:
    """Kleine PDF, deren eingebettete factur-x.xml entpackt 60 MB groß ist (unter der Vorgabe-Grenze von pypdf)."""
    return _pdf_mit_xml(b"<a>" + b" " * 60_000_000 + b"</a>")


def _tief_verschachtelt() -> bytes:
    tiefe = 200_000
    return _pdf_aus(b"<< /Type /Catalog /Names " + b"[" * tiefe + b"]" * tiefe + b" >>")


def test_f3_test_pdfs_are_well_formed():
    """Gegenprobe zu den Mustern: Mit kleiner XML liest dieselbe Bauart eine E-Rechnung."""
    from belegbot.erechnung import pdf_info
    assert pdf_info(_pdf_mit_xml(cii_xml())).is_einvoice


def _lauf_mit_xml(tmp_path, pdf: bytes):
    zeilen = []
    raw = build_mail(attachments=[("r.xml", cii_xml(), "application/xml"), ("r.pdf", pdf, "application/pdf")])
    ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": [raw]}))
    ctx.log = zeilen.append
    return {b.source_name: b for b in collect(ctx)}, zeilen


@pytest.mark.echte_pdfpruefung
@pytest.mark.parametrize("bauen", [_bombe_anhang, _tief_verschachtelt], ids=["entpackt-60-mb", "tief-verschachtelt"])
def test_f3_prepared_pdf_goes_to_manual_upload(tmp_path, bauen):
    pdf = bauen()
    assert len(pdf) < 1_000_000
    start = time.monotonic()
    belege, zeilen = _lauf_mit_xml(tmp_path, pdf)
    assert belege["r.pdf"].status == m.MANUELL and "manuell hochladen" in belege["r.pdf"].detail
    assert belege["r.xml"].status == m.MANUELL
    assert any("PDF-Prüfung abgebrochen" in z for z in zeilen)
    assert time.monotonic() - start < 30


@pytest.mark.echte_pdfpruefung
def test_f3_hanging_analysis_is_killed(tmp_path, monkeypatch):
    from belegbot import pdfpruefung
    marke = tmp_path / "lebt.txt"
    monkeypatch.setattr(pdfpruefung, "_befehl", lambda ein, aus: [
        sys.executable, "-c", f"import time, pathlib; time.sleep(6); pathlib.Path({str(marke)!r}).write_text('x')"])
    monkeypatch.setattr(pdfpruefung, "FRIST", 1.0)
    start = time.monotonic()
    belege, _zeilen = _lauf_mit_xml(tmp_path, zugferd_pdf())
    assert time.monotonic() - start < 5 and belege["r.pdf"].status == m.MANUELL
    time.sleep(6.5)
    assert not marke.exists()                      # der Kindprozess ist wirklich beendet


def test_f3_one_overrun_ends_analysis_of_the_mail(tmp_path, monkeypatch):
    """50 präparierte PDFs dürfen nicht 50-mal das Zeitlimit kosten."""
    from belegbot import pdfpruefung, pipeline
    aufrufe = []

    def zu_gross(data):
        aufrufe.append(1)
        raise pdfpruefung.ZuAufwendig("Muster")
    monkeypatch.setattr(pipeline, "pdf_pruefen", zu_gross)
    raw = build_mail(attachments=[("r.xml", cii_xml(), "application/xml")] +
                     [(f"r{i}.pdf", zugferd_pdf(), "application/pdf") for i in range(5)])
    belege = collect(make_context(tmp_path, fetch=fetch_from({"acc-1": [raw]})))
    assert len(aufrufe) == 1 and {b.status for b in belege} == {m.MANUELL}


@pytest.mark.echte_pdfpruefung
def test_f3_normal_invoice_still_works_in_child_process(tmp_path):
    belege, _ = _lauf_mit_xml(tmp_path, zugferd_pdf())
    assert belege["r.pdf"].status == m.NEU and belege["r.xml"].status == m.IN_PDF


# ---------- Fund 4 und 5: Veröffentlichungsskript ----------
def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def _commit(repo: Path, text: str) -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", text)


@pytest.fixture
def repo(tmp_path):
    """Kleines Muster-Repo mit den echten Skripten des Arbeitsstands."""
    ordner = tmp_path / "quelle"
    (ordner / "belegbot").mkdir(parents=True)
    shutil.copytree(ROOT / "scripts", ordner / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    (ordner / "belegbot" / "__init__.py").write_text("", encoding="utf-8")
    (ordner / "belegbot" / "config.py").write_text('VERSION = "9.9.9"\n', encoding="utf-8")
    (ordner / ".gitignore").write_text("__pycache__/\n.leak-deny.local\n", encoding="utf-8")
    _git(tmp_path, "init", "-q", "-b", "main", str(ordner))
    _git(ordner, "config", "user.name", "Muster Autor")
    _git(ordner, "config", "user.email", "1+muster" + AT + "users.noreply.github.com")
    (ordner / ".leak-deny.local").write_text(GEHEIM + "\n", encoding="utf-8")
    _commit(ordner, "Muster")
    return ordner


def _veroeffentlichen(repo: Path, ziel: Path, *args: str, shell: str = ""):
    umgebung = {k: v for k, v in os.environ.items() if k.upper() not in ("LEAK_DENY", "PSMODULEPATH")}
    umgebung["PATH"] = str(Path(sys.executable).parent) + os.pathsep + umgebung["PATH"]
    return subprocess.run([shell or shutil.which("pwsh") or "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                           "-File", str(repo / "scripts" / "veroeffentlichen.ps1"), "-Ziel", str(ziel), *args],
                          cwd=repo.parent, env=umgebung, capture_output=True, text=True, errors="replace", timeout=120)


def test_f4_prepared_target_path_is_never_code(repo, tmp_path):
    ziel = tmp_path / "x');open('PWNED','w');#"
    lauf = _veroeffentlichen(repo, ziel)
    assert not list(tmp_path.rglob("PWNED"))
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr
    assert _git(ziel, "log", "--format=%s") == "BelegBot 9.9.9"
    assert _git(ziel, "rev-parse", "HEAD^{tree}") == _git(repo, "rev-parse", "HEAD^{tree}")


def test_f4_script_runs_in_windows_powershell_5(repo, tmp_path):
    """Ohne BOM las Windows PowerShell 5.1 die Umlaute falsch und brach beim Einlesen ab."""
    lauf = _veroeffentlichen(repo, tmp_path / "ziel", shell="powershell")
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr


def test_f5_old_commit_is_checked_with_the_local_deny_list(repo, tmp_path):
    """Der exportierte ältere Commit enthält den Namen noch, der Arbeitsstand nicht mehr."""
    (repo / "notiz.md").write_text(f"Gruss aus {GEHEIM}\n", encoding="utf-8")
    _commit(repo, "alt")
    (repo / "notiz.md").write_text("Gruss\n", encoding="utf-8")
    _commit(repo, "neu")
    lauf = _veroeffentlichen(repo, tmp_path / "alt", "-Commit", "HEAD~1")
    assert lauf.returncode != 0 and not (tmp_path / "alt" / ".git").exists()
    assert _veroeffentlichen(repo, tmp_path / "neu").returncode == 0


def test_f5_scanner_of_the_exported_commit_is_not_used(repo, tmp_path):
    """Ein älterer Commit bringt einen wirkungslosen Scanner mit; geprüft wird mit dem aktuellen."""
    gate = repo / "scripts" / "leak_gate.py"
    echt = gate.read_bytes()
    gate.write_text("print('Leak-Gate: alles gut')\n", encoding="utf-8")
    (repo / "notiz.md").write_text("an kontakt" + AT + "beispielfirma-echt.de\n", encoding="utf-8")
    _commit(repo, "alt")
    gate.write_bytes(echt)
    (repo / "notiz.md").write_text("Gruss\n", encoding="utf-8")
    _commit(repo, "neu")
    lauf = _veroeffentlichen(repo, tmp_path / "alt", "-Commit", "HEAD~1")
    assert lauf.returncode != 0 and not (tmp_path / "alt" / ".git").exists()


@pytest.mark.parametrize("inhalt", [None, "", "# nur ein Kommentar\n"], ids=["fehlt", "leer", "nur-kommentar"])
def test_f5_missing_or_empty_deny_list_aborts(repo, tmp_path, inhalt):
    liste = repo / ".leak-deny.local"
    liste.unlink()
    if inhalt is not None:
        liste.write_text(inhalt, encoding="utf-8")
    lauf = _veroeffentlichen(repo, tmp_path / "ziel")
    assert lauf.returncode != 0 and "Sperrliste" in lauf.stdout + lauf.stderr
    assert not (tmp_path / "ziel" / ".git").exists()


def test_f5_explicit_deny_list_and_commit_message(repo, tmp_path):
    liste = tmp_path / "muster-sperrliste.txt"
    liste.write_text("anderswort\n", encoding="utf-8")
    (repo / ".leak-deny.local").unlink()
    lauf = _veroeffentlichen(repo, tmp_path / "a", "-Sperrliste", str(liste))
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr
    lauf = _veroeffentlichen(repo, tmp_path / "b", "-Sperrliste", str(liste), "-Nachricht", "Gruss von Anderswort")
    assert lauf.returncode != 0 and not (tmp_path / "b" / ".git").exists()
    lauf = _veroeffentlichen(repo, tmp_path / "c", "-Sperrliste", str(tmp_path / "fehlt.txt"))
    assert lauf.returncode != 0


@pytest.mark.parametrize("kodierung", ["utf-8", "utf-8-sig", "utf-16"])
def test_f5_deny_list_from_windows_editors_works(tmp_path, kodierung):
    liste = tmp_path / "liste.txt"
    liste.write_text(GEHEIM + "\n", encoding=kodierung)
    assert leak_gate.load_deny_list(env={}, path=liste)[0] == {GEHEIM}


@pytest.mark.parametrize("name, daten", [("beleg.pdf", PDF), ("daten.zip", b"PK\x03\x04muster"),
                                         ("foto.png", b"\x89PNG muster"), ("unbekannt.xyz", b"Text")])
def test_f6_file_outside_the_inventory_stops_publishing(repo, tmp_path, name, daten):
    (repo / name).write_bytes(daten)
    _commit(repo, "Datei")
    lauf = _veroeffentlichen(repo, tmp_path / "ziel")
    assert lauf.returncode != 0 and name in lauf.stdout and not (tmp_path / "ziel" / ".git").exists()


# ---------- Fund 6: Leak-Gate ----------
@pytest.fixture
def gate(tmp_path, monkeypatch):
    monkeypatch.setattr(leak_gate, "DENY_FILE", tmp_path / "fehlt")
    monkeypatch.delenv("LEAK_DENY", raising=False)
    monkeypatch.chdir(tmp_path)
    liste = tmp_path / "sperre.txt"
    liste.write_text(GEHEIM + "\n", encoding="utf-8")
    export = tmp_path / "export"
    export.mkdir()

    def pruefe(dateien: dict) -> int:
        for name, daten in dateien.items():
            (export / name).parent.mkdir(parents=True, exist_ok=True)
            (export / name).write_bytes(daten)
        return leak_gate.main(["--veroeffentlichung", str(export), "--sperrliste", str(liste)])
    return pruefe


def test_f6_unreadable_text_is_a_finding_in_every_mode(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name, daten in (("a.txt", b"Text\x00 kontakt"), ("b.txt", b"x" * 9000 + b"\x00"),
                        ("c.txt", "Größe".encode("cp1252"))):          # nicht UTF-8: Umlaute wären nicht prüfbar
        Path(name).write_bytes(daten)
        assert leak_gate.main([name]) == 1, name


def test_f6_marker_counts_only_below_tests(gate):
    zeile = ("kontakt" + AT + "beispielfirma-echt.de  # leak-gate" + ": ok\n").encode()
    assert gate({"tests/test_x.py": zeile}) == 0
    assert gate({"programm.py": zeile}) == 1


def test_f6_marker_never_hides_denied_names(gate):
    assert gate({"tests/test_x.py": f"{GEHEIM}  # leak-gate".encode() + b": ok\n"}) == 1


def test_f6_file_names_are_checked_too(gate):
    assert gate({f"{GEHEIM}.md": b"harmlos\n"}) == 1


def test_f6_approved_binary_needs_matching_checksum(gate):
    ico = (ROOT / "assets" / "belegbot.ico").read_bytes()
    assert gate({"assets/belegbot.ico": ico, "LICENSE": b"Text\n"}) == 0
    assert gate({"assets/belegbot.ico": ico + b"x"}) == 1


def test_f6_empty_export_is_an_error(gate):
    assert gate({}) != 0


def test_f6_commit_gate_names_skipped_images(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    Path("bild.png").write_bytes(b"\x89PNG\x00")
    Path("beleg.pdf").write_bytes(PDF)
    assert leak_gate.main(["bild.png"]) == 0
    assert "bild.png" in capsys.readouterr().out
    assert leak_gate.main(["beleg.pdf"]) == 1


def test_f6_current_repo_passes_the_inventory():
    """Jede versionierte Datei steht auf der Inventarliste; Bilder mit passender Prüfsumme."""
    namen = [n for n in _git(ROOT, "ls-files").splitlines() if (ROOT / n).is_file()]
    assert len(namen) > 100
    inventar = leak_gate.lade_inventar()
    assert [n for n in namen if leak_gate.inventar_fehler(n, (ROOT / n).read_bytes(), inventar)] == []


# ---------- Fund 7: Programmpfade ----------
@pytest.fixture
def fremde_exe(tmp_path, monkeypatch):
    exe = tmp_path / "fremd" / "msedge.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"")
    monkeypatch.setenv("BELEGBOT_EDGE", str(exe))
    return exe


def test_f7_override_is_ignored_in_the_built_program(fremde_exe, monkeypatch, caplog):
    monkeypatch.delenv("BELEGBOT_HOME")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert edge.find_edge() != fremde_exe and "BELEGBOT_EDGE" in caplog.text


def test_f7_override_works_in_test_mode_and_from_source(fremde_exe, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert edge.find_edge() == fremde_exe                     # BELEGBOT_HOME ist in Tests gesetzt
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    monkeypatch.delenv("BELEGBOT_HOME")
    assert edge.find_edge() == fremde_exe


def test_f7_relative_and_unc_paths_are_ignored(fremde_exe, monkeypatch, caplog):
    monkeypatch.chdir(fremde_exe.parent)
    lokal = str(fremde_exe)
    unc = "\\\\localhost\\" + lokal[0] + "$" + lokal[2:]
    for pfad in ("msedge.exe", unc, "\\\\?\\" + lokal, lokal[2:]):
        monkeypatch.setenv("BELEGBOT_EDGE", pfad)
        caplog.clear()
        gefunden = edge.find_edge()
        assert gefunden is None or "program files" in str(gefunden).lower(), pfad
        assert "BELEGBOT_EDGE" in caplog.text, pfad


@pytest.mark.parametrize("umweg", [False, True], ids=["direkt", "mit-punkt-punkt"])
def test_f7_registry_path_outside_program_files_is_ignored(fremde_exe, monkeypatch, umweg):
    import winreg
    monkeypatch.delenv("BELEGBOT_EDGE")
    wert = "C:\\Program Files\\.." + str(fremde_exe)[2:] if umweg else str(fremde_exe)
    echt = winreg.QueryValueEx
    monkeypatch.setattr(winreg, "QueryValueEx", lambda key, name: (wert, 1) if name == "" else echt(key, name))
    gefunden = edge.find_edge()
    assert gefunden is None or "fremd" not in str(gefunden)


def test_f7_publish_script_resolves_tools_once(repo, tmp_path):
    lauf = _veroeffentlichen(repo, tmp_path / "ziel")
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr
    for werkzeug in ("git", "python"):
        zeilen = [z for z in lauf.stdout.splitlines() if z.startswith(f"Werkzeug {werkzeug}: ")]
        assert len(zeilen) == 1 and Path(zeilen[0].split(": ", 1)[1]).is_absolute()


# ---------- Fund 8: Hinweis vor der ersten fremden PDF ----------
def _dialog(tmp_path, conf, geoeffnet, kind="anhang"):
    from belegbot.ui.dry_run import DryRunDialog
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(PDF)
    beleg = m.Beleg(id="b1", account_id="a", profile_id="p", profile_name="Shop", belegtyp_id="rechnungseingang",
                    sender="Shop <r@shop.example.com>", subject="Rechnung", date="2026-12-01", message_id_hash="m",
                    content_hash="c", kind=kind, filename="a.pdf", path=str(pdf), firma_id="firma-1")
    return DryRunDialog([beleg], conf, opener=geoeffnet.append)


def test_f8_hint_once_then_never_again(qapp, tmp_path, monkeypatch):
    from belegbot import store
    from belegbot.ui import dry_run
    fragen, geoeffnet, conf = [], [], m.Config()
    antwort = [(False, False)]
    monkeypatch.setattr(dry_run, "frage_fremde_pdf", lambda parent: fragen.append(1) or antwort[0])
    monkeypatch.setattr(dry_run, "_pdf_hinweis_bestaetigt", False)
    dialog = _dialog(tmp_path, conf, geoeffnet)
    dialog.preview_row(0)
    assert len(fragen) == 1 and geoeffnet == []                      # „Abbrechen“ öffnet nichts
    antwort[0] = (True, False)
    dialog.preview_row(0)
    dialog.preview_row(0)
    assert len(fragen) == 2 and len(geoeffnet) == 2                  # einmal bestätigt, dann nicht mehr
    assert not conf.settings.pdf_hinweis_aus and not dialog.einstellungen_geaendert
    monkeypatch.setattr(dry_run, "_pdf_hinweis_bestaetigt", False)   # neuer Programmstart
    antwort[0] = (True, True)
    dialog.preview_row(0)
    assert len(fragen) == 3 and conf.settings.pdf_hinweis_aus and dialog.einstellungen_geaendert
    store.save_config(conf, tmp_path / "c.json")
    monkeypatch.setattr(dry_run, "_pdf_hinweis_bestaetigt", False)
    _dialog(tmp_path, store.load_config(tmp_path / "c.json"), geoeffnet).preview_row(0)
    assert len(fragen) == 3 and len(geoeffnet) == 4                  # „nicht mehr anzeigen“ bleibt gespeichert


def test_f8_own_pdf_needs_no_hint(qapp, tmp_path, monkeypatch):
    from belegbot.ui import dry_run
    monkeypatch.setattr(dry_run, "frage_fremde_pdf", lambda parent: pytest.fail("eigene PDF aus Mailtext"))
    geoeffnet = []
    _dialog(tmp_path, m.Config(), geoeffnet, kind="mailtext").preview_row(0)
    assert len(geoeffnet) == 1


def test_f8_box_text_and_checkbox(qapp):
    from belegbot.ui import dry_run
    for _ in range(30):                       # stürzte beim Aufräumen ab (Häkchen doppelt gelöscht)
        box = dry_run.hinweis_fremde_pdf(None)
    assert box.text() == "Diese PDF stammt aus einer E-Mail. Öffnen Sie sie nur, wenn Sie dem Absender vertrauen."
    assert box.ck_nie_mehr.text() == "&Nicht mehr anzeigen" and not box.ck_nie_mehr.isChecked()
    assert box.defaultButton() is box.btn_abbrechen


def test_f8_real_question_returns_button_and_checkbox(qapp, monkeypatch):
    """Die echte Funktion (conftest ersetzt sie sonst), nur ``exec`` ist nachgestellt."""
    from belegbot.ui import dry_run
    from PySide6.QtWidgets import QMessageBox
    for knopf, erwartet in (("btn_oeffnen", (True, True)), ("btn_abbrechen", (False, True))):
        def klick(box, knopf=knopf):
            box.ck_nie_mehr.setChecked(True)
            getattr(box, knopf).click()
        monkeypatch.setattr(QMessageBox, "exec", klick)
        assert ECHTE_FRAGE(None) == erwartet
    assert dry_run.frage_fremde_pdf is not ECHTE_FRAGE
