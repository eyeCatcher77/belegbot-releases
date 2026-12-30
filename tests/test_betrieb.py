"""Betrieb (Stufe 2b): Kennwort, Aufgabenplanung, Laufsperre, Benachrichtigung, Rückläufer, Zustand.

Keine echte Aufgabenplanung, kein Netz: schtasks und Benachrichtigung laufen über Attrappen.
"""

from __future__ import annotations

import io
import json
from email.message import EmailMessage

from belegbot import betrieb, cli, kennwort
from belegbot import models as m
from belegbot import zustand as zs
from belegbot.pipeline import collect
from belegbot.ruecklaeufer import MUSTER, erkennen
from belegbot.store import load_config, save_config
from tests.conftest import fetch_from, make_account, make_context
from tests.mailservers import build_mail

TARGET_B = "ziel-b@uploadmail.datev.de"  # erfundene Zieladresse. leak-gate: ok


def _bounce(reason: str, target: str = TARGET_B, sender: str = "Mail Delivery System <MAILER-DAEMON@mail.example.net>",
            mid: str = "<bounce-1@mail.example.net>") -> bytes:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = "absender@example.com"
    msg["Subject"] = "Undelivered Mail Returned to Sender"
    msg["Date"] = "Thu, 03 Dec 2026 10:00:00 +0100"
    msg["Message-ID"] = mid
    msg.set_content(f"This is the mail system.\n\n<{target}>: host mx.uploadmail.datev.de said: {reason}\n")
    return msg.as_bytes()


# ---------- Kennwort ----------
def test_password_is_salted_hash_and_verifies():
    first, second = kennwort.hash_password("Geheim-123", 1000), kennwort.hash_password("Geheim-123", 1000)
    assert first != second and "Geheim-123" not in first and first.startswith("pbkdf2_sha256$1000$")
    assert kennwort.verify_password("Geheim-123", first) and not kennwort.verify_password("geheim-123", first)
    assert not kennwort.verify_password("x", "") and not kennwort.verify_password("x", "md5$1$a$b")
    assert "mindestens" in kennwort.check_new_password("kurz", "kurz")
    assert "nicht überein" in kennwort.check_new_password("lang-genug-1", "lang-genug-2")
    assert kennwort.check_new_password("lang-genug-1", "lang-genug-1") == ""


def test_cli_reset_password_keeps_settings(tmp_path):
    conf = m.Config(accounts=[make_account()])
    conf.settings.einrichtung_hash = kennwort.hash_password("Geheim-123", 1000)
    conf.settings.support_contact = "Steuerbüro Muster"
    path = save_config(conf, tmp_path / "c.json")
    out = io.StringIO()
    assert cli.has_cli_action(["--einrichtung-kennwort-zuruecksetzen"])
    assert cli.run_cli(["--einrichtung-kennwort-zuruecksetzen", "--config", str(path)], out=out) == 0
    loaded = load_config(path)
    assert loaded.settings.einrichtung_hash == "" and loaded.settings.support_contact == "Steuerbüro Muster"
    assert loaded.accounts[0].id == "acc-1" and "Strg+Umschalt+E" in out.getvalue()


# ---------- Aufgabenplanung ----------
def test_schedule_is_per_user_without_admin_rights():
    calls = []

    def runner(args):
        calls.append(args)
        return 0, "ERFOLGREICH"
    ok, _ = betrieb.enable(3, runner, command='"C:\\Programme\\BelegBot\\BelegBot.exe" --run --hintergrund')
    assert ok and calls[0][:3] == ["schtasks", "/Create", "/TN"] and calls[0][3] == betrieb.TASK_NAME
    assert "/RU" not in calls[0] and "/RL" not in calls[0]            # kein anderes Konto, keine Höchstrechte
    assert calls[0][calls[0].index("/SC") + 1] == "HOURLY" and calls[0][calls[0].index("/MO") + 1] == "3"
    assert "--hintergrund" in calls[0][calls[0].index("/TR") + 1]
    assert betrieb.disable(runner)[0] and calls[1] == ["schtasks", "/Delete", "/TN", betrieb.TASK_NAME, "/F"]
    assert betrieb.is_enabled(lambda args: (0, "")) and not betrieb.is_enabled(lambda args: (1, "nicht gefunden"))
    assert betrieb.schedule_args(99, "x")[-2] == "23"
    assert "--run --hintergrund" in betrieb.run_command()


def test_run_lock_blocks_second_run(tmp_path):
    path = tmp_path / "lauf.lock"
    with betrieb.lauf_sperre(path) as first:
        with betrieb.lauf_sperre(path) as second:
            assert first and not second
    with betrieb.lauf_sperre(path) as again:
        assert again


def _factory(tmp_path, raws, errors=False):
    def factory(conf, log):
        ctx = make_context(tmp_path, fetch=fetch_from(raws))
        if errors:
            ctx.secrets.passwords.clear()        # Postfach ohne Kennwort → Fehler im Klartext
        return ctx
    return factory


def test_background_run_notifies_only_on_new_errors(tmp_path):
    notes = []
    args = ["--run", "--hintergrund", "--config", str(save_config(m.Config(), tmp_path / "c.json"))]
    factory = _factory(tmp_path, {}, errors=True)
    assert cli.run_cli(args, out=io.StringIO(), context_factory=factory, notifier=lambda *a: notes.append(a)) == 1
    assert len(notes) == 1 and "kein Kennwort" in notes[0][1]
    cli.run_cli(args, out=io.StringIO(), context_factory=factory, notifier=lambda *a: notes.append(a))
    assert len(notes) == 1                                     # gleicher Fehler: keine zweite Meldung
    state = zs.load()
    assert state.letzter_abruf and state.fehler(m.DEFAULT_FIRMA_ID) == []
    assert any("kein Kennwort" in e for e in state.allgemeine_fehler())   # Postfach ohne feste Firma
    cli.run_cli(args, out=io.StringIO(), context_factory=_factory(tmp_path, {}), notifier=lambda *a: notes.append(a))
    assert len(notes) == 1 and zs.load().alle_fehler() == set()          # ohne Fehler: keine Meldung, Ampel grün


def test_cli_run_refuses_while_other_run_holds_lock(tmp_path):
    sent = []
    args = ["--run", "--config", str(save_config(m.Config(), tmp_path / "c.json"))]
    with betrieb.lauf_sperre() as free:
        assert free
        out = io.StringIO()
        code = cli.run_cli(args, out=out, context_factory=lambda conf, log: sent.append(1))
    assert code == 3 and sent == [] and "anderer Abruf" in out.getvalue()


# ---------- Rückläufer ----------
def test_bounce_patterns_are_recognised_and_marked_unchecked():
    sender = erkennen(_bounce("550 5.7.1 Security policy violation: sender address not authorized"))
    assert sender.muster_id == "absender" and "Absenderadresse" in sender.grund and sender.ungeprueft
    assert sender.ziel_adressen == [TARGET_B] and sender.datum == "2026-12-03"
    attachment = erkennen(_bounce("Die Nachricht enthält keinen gültigen Anhang."))
    assert attachment.muster_id == "anhang" and "Anhang" in attachment.grund
    unknown = erkennen(_bounce("552 mailbox full"))
    assert unknown.muster_id == "" and "nicht erkannt" in unknown.grund
    assert all(mu.ungeprueft for mu in MUSTER)                 # keine echte Rückmeldung bisher
    assert erkennen(_bounce("550 user unknown", target="jemand@example.com")) is None   # nicht an DATEV
    assert erkennen(build_mail(text="sender address not authorized uploadmail.datev.de")) is None  # kein Rückläufer


def test_bounce_turns_firma_red_until_marked_done(tmp_path):
    account = make_account()
    account.firma_id = "fa"
    ctx = make_context(tmp_path, accounts=[account], firmen=[m.Firma("fa", "Alpha"), m.Firma("fb", "Beta")],
                       targets={"fb:rechnungseingang": TARGET_B}, fetch=fetch_from({}),
                       bounces=lambda *a, **k: [_bounce("sender address not authorized")] * 2)
    collect(ctx)
    assert len(ctx.ruecklaeufer) == 1 and ctx.ruecklaeufer[0].firma_id == "fb"   # über die Zieladresse
    assert ctx.ruecklaeufer[0].ziel_adressen == []
    state = zs.Zustand()
    zs.update_from_run(state, ctx.conf, [], ctx.errors, ctx.ruecklaeufer)
    assert state.fehler("fb") and state.fehler("fa") == []
    zs.save(state, tmp_path / "z.json")
    assert "uploadmail" not in (tmp_path / "z.json").read_text(encoding="utf-8")
    zs.update_from_run(state, ctx.conf, [], [], ctx.ruecklaeufer)               # gleicher Rückläufer erneut
    assert len(state.ruecklaeufer) == 1
    assert zs.ruecklaeufer_erledigt(state) == 1 and state.fehler("fb") == []


# ---------- Zustand für die Übersicht ----------
def _b(i, status, firma_id="fa", **kw):
    return m.Beleg(id=f"b{i}", account_id="a", profile_id="p", profile_name="P", belegtyp_id="rechnungseingang",
                   sender="Lieferant <r@lieferant.example>", subject=f"Rechnung {i}", date=f"2026-12-0{i}",
                   message_id_hash=f"h{i}", content_hash=f"c{i}", kind="anhang", status=status, firma_id=firma_id,
                   **kw)


def test_zustand_collects_errors_manual_list_and_unclear_per_firma(tmp_path):
    conf = m.Config(firmen=[m.Firma("fa", "Alpha"), m.Firma("fb", "Beta")])
    belege = [_b(1, m.GESENDET), _b(2, m.ABGEWIESEN, "fb", filename="Shop_2.pdf"),
              _b(3, m.MANUELL, "fa", source_name="rechnung.xml"), _b(4, m.FIRMA_OFFEN, ""), _b(5, m.OHNE_ZIEL, "fa")]
    state = zs.Zustand()
    new = zs.update_from_run(state, conf, belege, [("fb", "Postfach „B“: Anmeldung abgelehnt")])
    assert "DATEV hat einen Beleg abgewiesen (Shop_2.pdf)." in state.fehler("fb")
    assert "Postfach „B“: Anmeldung abgelehnt" in state.fehler("fb")
    assert any("Zieladresse" in r for r in state.fehler("fa"))
    assert state.allgemeine_fehler() == ["1 Rechnung konnte keiner Firma eindeutig zugeordnet werden."]
    assert state.manuell() == [("fa", "2026-12-03  Lieferant <r@lieferant.example>  –  rechnung.xml")]
    assert len(new) == 4
    zs.save(state, tmp_path / "z.json")
    loaded = zs.load(tmp_path / "z.json")
    assert loaded.fehler("fb") == state.fehler("fb") and json.loads((tmp_path / "z.json").read_text("utf-8"))
    assert zs.load(tmp_path / "fehlt.json").letzter_abruf == ""
