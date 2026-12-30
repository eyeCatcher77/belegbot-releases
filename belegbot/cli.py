"""Kommandozeile: --version, --list-accounts, --list-profiles, --run, --dry-run und die Selbsttests (--selbsttest-…).

``--run`` ist für die spätere Aufgabenplanung gedacht. Solange der erste Probelauf in der
Oberfläche nicht bestätigt ist, sendet auch ``--run`` nichts (Exit-Code 2).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Callable, List, Optional, Sequence, TextIO

from belegbot import config as cfg
from belegbot import models as m
from belegbot.store import load_config

ACTIONS = ("--version", "--list-accounts", "--list-profiles", "--run", "--dry-run",
           "--einrichtung-kennwort-zuruecksetzen", "--selbsttest-pdf", "--selbsttest-nachladen",
           "--selbsttest-dkim", "--selbsttest-update", "--beenden", "--deinstallieren-aufraeumen")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="BelegBot", description="Rechnungs-Mails an DATEV Upload Mail senden.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--version", action="store_true", help="Version ausgeben")
    group.add_argument("--list-accounts", action="store_true", help="Postfächer auflisten")
    group.add_argument("--list-profiles", action="store_true", help="Suchprofile auflisten")
    group.add_argument("--run", action="store_true", help="Abrufen und senden (nach bestätigtem Probelauf)")
    group.add_argument("--dry-run", action="store_true", help="Abrufen ohne Senden")
    group.add_argument("--tray", action="store_true", help="Nur im Infobereich starten (ohne Fenster)")
    group.add_argument("--einrichtung-kennwort-zuruecksetzen", action="store_true", dest="reset_password",
                       help="Kennwort des Einrichtungsbereichs löschen (Einstellungen bleiben erhalten)")
    group.add_argument("--selbsttest-pdf", action="store_true", dest="selbsttest_pdf",
                       help="PDF-Erzeugung mit einem erfundenen Muster-Beleg prüfen (Exit 0 nur bei gültiger PDF; "
                            "Ergebnis mit Dateigröße im Protokoll, die PDF wird danach gelöscht)")
    group.add_argument("--selbsttest-nachladen", action="store_true", dest="selbsttest_nachladen",
                       help="Präparierten Muster-Beleg gegen einen Zähl-Server auf diesem PC drucken "
                            "(Exit 0 nur bei 0 Abrufen und gültiger PDF)")
    group.add_argument("--selbsttest-dkim", action="store_true", dest="selbsttest_dkim",
                       help="Echtheitsprüfung (DKIM) mit eingebauten Muster-Mails prüfen, ohne DNS-Abfrage "
                            "(Exit 0 nur, wenn echte Muster bestehen und veränderte nicht)")
    group.add_argument("--selbsttest-update", action="store_true", dest="selbsttest_update",
                       help="Update-Suche und Download gegen einen Muster-Server auf diesem PC prüfen "
                            "(startet nie eine Installation)")
    group.add_argument("--beenden", action="store_true",
                       help="Laufendes BelegBot beenden (für den Installer; Exit 10, wenn es weiterläuft oder sendet)")
    group.add_argument("--deinstallieren-aufraeumen", action="store_true", dest="aufraeumen",
                       help="Alle Kennwörter und Zieladressen von BelegBot aus der Windows-Anmeldeinformationsverwaltung "
                            "löschen, ohne Rückfrage (für die Deinstallation; Exit 1, wenn etwas übrig bleibt)")
    parser.add_argument("--hintergrund", action="store_true",
                        help="Lauf aus der Aufgabenplanung: Windows-Benachrichtigung nur bei neuen Fehlern")
    parser.add_argument("--json", action="store_true", help="Ausgabe als JSON")
    parser.add_argument("--config", help="Pfad zur config.json (Vorgabe: %%APPDATA%%\\BelegBot)")
    return parser


def has_cli_action(argv: Sequence[str]) -> bool:
    return any(arg.split("=", 1)[0] in ACTIONS for arg in argv)


def _default_context(conf: m.Config, log: Callable[[str], None]):
    from belegbot.ledger import Ledger
    from belegbot.pipeline import RunContext
    from belegbot.render.edge import EdgeRenderer
    from belegbot.secret_store import SecretStore
    return RunContext(conf=conf, secrets=SecretStore(), renderer=EdgeRenderer(),
                      ledger=Ledger(cfg.ledger_file()), outbox=cfg.outbox_dir(), log=log)


def _print_run(report, out: TextIO, as_json: bool) -> None:
    if as_json:
        out.write(json.dumps({
            "dry_run": report.dry_run,
            "belege": [{"datei": b.filename, "status": b.status, "datum": b.date, "absender": b.sender,
                        "belegtyp": b.belegtyp_id, "detail": b.detail} for b in report.belege],
        }, ensure_ascii=False, indent=2) + "\n")
        return
    for b in report.belege:
        out.write(f"{b.date}  {m.STATUS_TEXT.get(b.status, b.status):<45}  {b.filename or b.source_name}\n")
    out.write(f"{len(report.belege)} Einträge, {report.count(m.GESENDET)} gesendet, "
              f"{report.count(m.ABGEWIESEN)} abgewiesen, {len(report.manual)} bitte manuell hochladen\n")


class _InsProtokoll:
    """Ohne Konsole (Fenster-Build: sys.stdout ist None): Ausgaben zeilenweise ins Protokoll statt auf die Konsole."""

    def write(self, text: str) -> int:
        for zeile in text.splitlines():
            if zeile.strip():
                logging.getLogger("belegbot.cli").info(zeile)
        return len(text)


def _notify(title: str, text: str) -> None:
    from belegbot.betrieb import notify
    notify(title, text)


def run_cli(argv: Optional[Sequence[str]] = None, out: Optional[TextIO] = None,
            context_factory: Callable = _default_context, notifier: Callable[[str, str], None] = _notify) -> int:
    out = out or sys.stdout or _InsProtokoll()
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    if args.version:
        if args.json:                          # scripts\release-paket.ps1: passen Version und Schlüssel des Baus? (2v)
            out.write(json.dumps({"version": cfg.VERSION, "update_schluessel": list(cfg.UPDATE_SCHLUESSEL)}) + "\n")
        else:
            out.write(f"{cfg.APP_NAME} {cfg.VERSION}\n")
        return 0
    if args.selbsttest_pdf:
        from belegbot.selbsttest import selbsttest_pdf
        return selbsttest_pdf(out)
    if args.selbsttest_nachladen:
        from belegbot.selbsttest import selbsttest_nachladen
        return selbsttest_nachladen(out)
    if args.selbsttest_dkim:
        from belegbot.selbsttest import selbsttest_dkim
        return selbsttest_dkim(out)
    if args.selbsttest_update:
        from belegbot.selbsttest import selbsttest_update
        return selbsttest_update(out)
    if args.beenden:
        from belegbot.ui.tray import LAEUFT_NOCH, laufendes_beenden
        return 0 if laufendes_beenden() else LAEUFT_NOCH
    if args.aufraeumen:
        from belegbot.secret_store import alle_loeschen
        from belegbot.util import anzahl
        geloescht, offen = alle_loeschen()
        out.write(f"Anmeldeinformationen: {anzahl(geloescht, 'Eintrag', 'Einträge')} gelöscht"
                  + (f", {offen} nicht löschbar" if offen else "") + ".\n")
        return 1 if offen else 0

    config_path = Path(args.config) if args.config else None
    conf = load_config(config_path)
    if args.reset_password:
        from belegbot.store import save_config
        conf.settings.einrichtung_hash = ""
        save_config(conf, config_path)
        logging.getLogger("belegbot.cli").warning("Kennwort des Einrichtungsbereichs zurückgesetzt")
        out.write("Das Kennwort des Einrichtungsbereichs wurde gelöscht. Alle Einstellungen bleiben erhalten.\n"
                  "Beim nächsten Öffnen des Einrichtungsbereichs (Knopf „Einstellungen“ oder Strg+Umschalt+E) "
                  "wird ein neues festgelegt.\n")
        return 0
    if args.list_accounts:
        rows = [{"id": a.id, "name": a.name, "imap": f"{a.imap_host}:{a.imap_port}",
                 "smtp": f"{a.smtp_host}:{a.smtp_port}"} for a in conf.accounts]
        out.write(json.dumps(rows, ensure_ascii=False, indent=2) + "\n" if args.json
                  else "".join(f"{r['name']}  IMAP {r['imap']}  SMTP {r['smtp']}\n" for r in rows) or "Keine Postfächer.\n")
        return 0
    if args.list_profiles:
        rows = [{"id": p.id, "name": p.name, "account_id": p.account_id, "belegtyp": p.belegtyp_id,
                 "enabled": p.enabled} for p in conf.profiles]
        out.write(json.dumps(rows, ensure_ascii=False, indent=2) + "\n" if args.json
                  else "".join(f"{'[x]' if r['enabled'] else '[ ]'} {r['name']}  → {r['belegtyp']}\n" for r in rows)
                  or "Keine Profile.\n")
        return 0
    if args.run or args.dry_run:
        from belegbot.betrieb import lauf_sperre
        with lauf_sperre(wer="geplanter Lauf" if args.hintergrund else "Kommandozeile") as free:
            if not free:
                out.write("Ein anderer Abruf läuft gerade. Es wurde nichts gesendet.\n")
                return 3
            return _run(args, conf, out, context_factory, notifier)
    return -1


def _abbruch(args, state, out: TextIO, notifier: Callable[[str, str], None]) -> int:
    from belegbot import programmdateien
    from belegbot import zustand as zs
    programmdateien.protokolliere(*sys.exc_info())
    out.write(f"{zs.ABRUF_ABGEBROCHEN} Einzelheiten stehen im Protokoll.\n")
    new = zs.update_abbruch(state)
    zs.save(state)
    if args.hintergrund and new:
        notifier(f"{cfg.APP_NAME}: Fehler", new[0])
    return 1


def _run(args, conf: m.Config, out: TextIO, context_factory: Callable, notifier: Callable[[str, str], None]) -> int:
    from belegbot import zustand as zs
    from belegbot.ledger import LedgerError
    from belegbot.pipeline import cleanup_outbox, run
    log_lines: List[str] = []
    state = zs.load()
    try:
        ctx = context_factory(conf, log_lines.append)
    except LedgerError as exc:
        out.write(f"{exc}. Es wird nichts gesendet.\n")
        new = zs.update_from_run(state, conf, [], [("", f"{exc}. Es wird nichts gesendet.")])
        zs.save(state)
        if args.hintergrund and new:
            notifier(f"{cfg.APP_NAME}: Fehler", new[0])
        return 1
    except Exception:  # noqa: BLE001 – Abbruch als rote Ampel mit Klartext, Einzelheiten ins Protokoll
        return _abbruch(args, state, out, notifier)
    try:
        report = run(ctx, dry_run=args.dry_run)
    except Exception:  # noqa: BLE001 – siehe oben
        return _abbruch(args, state, out, notifier)
    cleanup_outbox(ctx.outbox, conf.settings.keep_outbox_days)
    for line in log_lines:
        logging.getLogger("belegbot.run").info(line)
    new = zs.update_from_run(state, conf, report.belege, ctx.errors, ctx.ruecklaeufer)
    zs.save(state)
    _print_run(report, out, args.json)
    if args.hintergrund and new:
        notifier(f"{cfg.APP_NAME}: bitte prüfen", new[0] + (f" (und {len(new) - 1} weitere)" if len(new) > 1 else ""))
    if args.run and report.dry_run:
        out.write("Erster Lauf: Bitte zuerst den Probelauf in der Oberfläche bestätigen. Es wurde nichts gesendet.\n")
        return 2
    return 1 if report.count(m.ABGEWIESEN) or report.count(m.FEHLER) or ctx.errors else 0
