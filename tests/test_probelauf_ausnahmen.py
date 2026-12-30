"""Im Probelauf nicht gesendete Belege kommen einzeln auf die Ausnahmeliste und werden nicht nachgeschickt (Stufe 2e-2).

Nur erfundene Daten; Abruf und Versand über Attrappen, kein Netz.
"""

from __future__ import annotations

from datetime import date

import pytest
from PySide6.QtWidgets import QDialog, QMessageBox

from belegbot import einrichtung
from belegbot import models as m
from belegbot.mail.smtp_send import SendResult
from belegbot.pipeline import collect, run
from belegbot.secret_store import SecretStore
from belegbot.store import load_config
from belegbot.ui import dry_run
from belegbot.ui.dry_run import DryRunDialog
from tests.conftest import fetch_from, make_context
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung_pdf
from tests.test_assistent import _at_probelauf, _drain
from tests.test_ui_accessibility import _beleg, _unnamed


def _mail(name: str, subject: str = "Ihre Rechnung") -> bytes:
    pdf = rechnung_pdf(f"{name}-1")
    return build_mail(subject=subject, attachments=[(f"{name}.pdf", pdf, "application/pdf")],
                      message_id=f"<{name}@shop.example.com>")


def _exclusions(tmp_path):
    return load_config(tmp_path / "c.json").exclusions


# ---------- Assistent, Schritt 7 ----------

def test_partial_selection_sends_selected_and_excludes_rest(qapp, tmp_path, monkeypatch):
    sent, asked = [], []
    monkeypatch.setattr(DryRunDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(DryRunDialog, "selected_belege", lambda self: [self.belege[0]])
    monkeypatch.setattr(dry_run, "frage_nicht_gesendet", lambda parent, count: asked.append(count) or True)
    wiz = _at_probelauf(tmp_path, [_mail("a"), _mail("b", "Rechnung Nr. 2")], sent)
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    assert len(sent) == 1 and asked == [1]
    rest = [b for b in wiz._last_belege if b.send_subject != sent[0][5]]
    entries = _exclusions(tmp_path)
    assert [e.key for e in entries] == [rest[0].key]
    assert entries[0].label.startswith("im Probelauf nicht gesendet – ") and rest[0].filename in entries[0].label
    assert entries[0].added == date.today().isoformat()
    assert not entries[0].key.startswith("absender:")                       # einzelner Beleg, nicht der Absender
    assert load_config(tmp_path / "c.json").settings.first_run_done
    wiz.close()


def test_trotzdem_abschliessen_with_hits_excludes_all_shown(qapp, tmp_path, monkeypatch):
    sent, asked = [], []
    monkeypatch.setattr(DryRunDialog, "exec", lambda self: 0)                # Vorschau nur geschlossen
    monkeypatch.setattr(dry_run, "frage_nicht_gesendet", lambda parent, count: asked.append(count) or True)
    wiz = _at_probelauf(tmp_path, [_mail("a"), _mail("b", "Rechnung Nr. 2")], sent)
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    assert asked == [] and _exclusions(tmp_path) == []                       # nur geschlossen: noch nichts
    wiz.next()                                                               # 2k: „Weiter“ statt Sonderknopf
    assert asked == [2] and sent == []
    assert sorted(e.key for e in _exclusions(tmp_path)) == sorted(b.key for b in wiz._last_belege)
    assert load_config(tmp_path / "c.json").settings.first_run_done and wiz.name == "betrieb"
    wiz.back()
    assert wiz.lbl_probelauf.text().endswith("Freigeben können Sie sie später unter Einstellungen → Ausnahmen.")
    wiz.close()


def test_preview_only_closed_enters_nothing_and_does_not_finish(qapp, tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(DryRunDialog, "exec", lambda self: 0)
    wiz = _at_probelauf(tmp_path, [_mail("a")], sent)
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    conf = load_config(tmp_path / "c.json")
    assert conf.exclusions == [] and not conf.settings.first_run_done
    assert not einrichtung.abgeschlossen(conf, SecretStore())
    assert wiz.btn_next.isEnabled()                         # 2k: „Weiter“ frei, bestätigt erst beim Verlassen
    assert wiz.lbl_probelauf.text().startswith("Es wurde nichts gesendet.") and "Ausnahmen" not in wiz.lbl_probelauf.text()
    wiz.close()


def test_back_to_preview_enters_nothing_and_reopens_preview(qapp, tmp_path, monkeypatch):
    sent, asked, shown = [], [], []
    answers = iter([False, True])                                             # erst „Zurück zur Vorschau“

    def fake_exec(self):
        shown.append(len(load_config(tmp_path / "c.json").exclusions))
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(DryRunDialog, "exec", fake_exec)
    monkeypatch.setattr(DryRunDialog, "selected_belege", lambda self: [self.belege[0]])
    monkeypatch.setattr(dry_run, "frage_nicht_gesendet", lambda parent, count: asked.append(count) or next(answers))
    wiz = _at_probelauf(tmp_path, [_mail("a"), _mail("b", "Rechnung Nr. 2")], sent)
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    assert asked == [1, 1] and shown == [0, 0]            # Vorschau zweimal, beim zweiten Mal noch nichts eingetragen
    assert len(_exclusions(tmp_path)) == 1 and len(sent) == 1
    wiz.close()


def test_back_to_preview_from_trotzdem_abschliessen_does_not_finish(qapp, tmp_path, monkeypatch):
    sent, shown = [], []
    monkeypatch.setattr(DryRunDialog, "exec", lambda self: shown.append(1) or 0)
    monkeypatch.setattr(dry_run, "frage_nicht_gesendet", lambda parent, count: False)
    wiz = _at_probelauf(tmp_path, [_mail("a")], sent)
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    wiz.next()
    conf = load_config(tmp_path / "c.json")
    assert shown == [1, 1] and conf.exclusions == [] and not conf.settings.first_run_done
    assert wiz.name == "probelauf"
    wiz.close()


def test_no_hint_when_nothing_is_affected(qapp, tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(DryRunDialog, "exec", lambda self: QDialog.DialogCode.Accepted)   # alles ausgewählt
    wiz = _at_probelauf(tmp_path, [_mail("a")], sent)                  # conftest: jeder Hinweis ließe den Test scheitern
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    assert len(sent) == 1 and _exclusions(tmp_path) == []
    wiz.close()


# ---------- Auswahl der Einträge ----------

def test_not_sendable_belege_are_not_entered():
    conf = m.Config()
    belege = [_beleg(1), _beleg(2, status=m.VORSCHLAG), _beleg(3, status=m.BEIGABE),
              _beleg(4, status=m.DUBLETTE), _beleg(5, status=m.IN_PDF), _beleg(6, status=m.UNKLAR),
              _beleg(7, status=m.MANUELL), _beleg(8, status=m.FIRMA_OFFEN), _beleg(9, status=m.AUSGESCHLOSSEN),
              _beleg(10, path="")]
    for beleg in belege:
        beleg.selected = False
    assert [e.key for e in dry_run.nicht_gesendet(belege, [], conf)] == ["pdf:c1"]


def test_no_duplicate_entries():
    conf = m.Config(exclusions=[m.ExclusionEntry("pdf:c1", "Nie senden", "2026-12-01")])
    belege = [_beleg(1), _beleg(2), _beleg(3)]                               # c1 steht schon da, c2 doppelt
    belege[2].key = "pdf:c2"
    entries = dry_run.nicht_gesendet(belege, [], conf)
    assert [e.key for e in entries] == ["pdf:c2"]
    assert dry_run.nicht_gesendet(belege, belege, conf) == []               # alles gesendet: nichts eintragen


# ---------- Hinweis ----------

@pytest.mark.parametrize("count, text", [
    (3, "3 Belege aus dem Probelauf werden nicht gesendet. BelegBot schickt sie auch später nicht nach. "
        "Sie können sie unter Einrichtung → Ausnahmen wieder freigeben."),
    (1, "1 Beleg aus dem Probelauf wird nicht gesendet. BelegBot schickt ihn auch später nicht nach. "
        "Sie können ihn unter Einrichtung → Ausnahmen wieder freigeben.")])   # Einzahl „ihn“ (Stufe 2e-3)
def test_hint_shows_count_and_buttons(qapp, count, text):
    box = dry_run.hinweis_nicht_gesendet(None, count)
    assert box.text() == text
    assert box.btn_weiter.text().replace("&", "") == "Fortfahren"
    assert box.btn_zurueck.text().replace("&", "") == "Zurück zur Vorschau"
    assert box.defaultButton() is box.btn_weiter and box.escapeButton() is box.btn_zurueck
    assert box.btn_weiter.accessibleName() == "Fortfahren" and box.btn_zurueck.accessibleName() == "Zurück zur Vorschau"
    assert _unnamed(box) == []


@pytest.mark.echter_hinweis                              # echte Funktion statt der Attrappe aus conftest
def test_hint_answer_back_returns_false(qapp, monkeypatch):
    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: self.btn_zurueck)
    assert dry_run.frage_nicht_gesendet(None, 2) is False
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: self.btn_weiter)
    assert dry_run.frage_nicht_gesendet(None, 2) is True


# ---------- Nächster Lauf (Hintergrund und „Jetzt senden“ nutzen pipeline.run) ----------

def test_next_run_skips_excluded_beleg_sends_new_one_and_sends_it_after_release(tmp_path):
    sent = []
    ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": [_mail("a")]}))
    ctx.send = lambda account, pw, target, path, filename, subject: sent.append(subject) or SendResult("gesendet")
    probelauf = collect(ctx)
    ctx.conf.exclusions.extend(dry_run.nicht_gesendet(probelauf, [], ctx.conf))   # „a“ im Probelauf nicht gesendet
    assert len(ctx.conf.exclusions) == 1
    ctx.fetch = fetch_from({"acc-1": [_mail("a"), _mail("c", "Rechnung Nr. 3")]})
    report = run(ctx)
    assert not report.dry_run and len(sent) == 1 and sent[0] != probelauf[0].send_subject   # neuer Beleg desselben Absenders
    assert any(b.status == m.AUSGESCHLOSSEN for b in report.belege)
    ctx.conf.exclusions = []                                       # unter Einrichtung → Ausnahmen freigegeben
    run(ctx)
    assert len(sent) == 2 and sent[1] == probelauf[0].send_subject    # jetzt gesendet; „c“ ist Dublette
