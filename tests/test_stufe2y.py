"""Stufe 2y: Hinweis „kein privates Postfach“, ein Häkchen je Einrichtung, „Keine offizielle DATEV-Software“.

Nur erfundene Daten; Postfach-Test, Abruf und Versand über Attrappen, kein Netz."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QCheckBox, QDialog, QLabel, QWidget

from belegbot import config as cfg
from belegbot import models as m
from belegbot import neuerungen, secret_store
from belegbot.mail.smtp_send import SendResult
from belegbot.pipeline import run
from belegbot.secret_store import SecretStore
from belegbot.store import load_config, save_config
from belegbot.ui import theme
from belegbot.ui.dialogs import AccountDialog
from belegbot.ui.dry_run import DryRunDialog
from belegbot.ui.setup_window import SetupWindow
from belegbot.ui.widgets import AboutDialog, apply_style, kontrast
from tests.conftest import TARGET, fetch_from, make_account, make_context, make_profile
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung_pdf
from tests.test_assistent import FakeTasks, _complete_config, _detect, _drain, _factory, _mandant, _wizard
from tests.test_einstellungen_firma import _config as _config_firma
from tests.test_einstellungen_firma import _firma_wizard
from tests.test_farbschema import ausgang  # noqa: F401 – Fixture
from tests.test_ui_accessibility import _unnamed

ROOT = Path(__file__).resolve().parents[1]
# Fester Wortlaut; bewusst hier noch einmal ausgeschrieben.
TITEL = "Bitte kein privates Postfach verbinden."
TEXT = ("Sonst können auch private Rechnungen bei Ihrer Steuerkanzlei landen. Am besten nehmen Sie ein eigenes Postfach "
        "nur für Rechnungen, zum Beispiel rechnung@, rechnungen@ oder invoice@ Ihrer Firma.")
BEWUSST = "Mir ist bewusst, dass ich nur betrieblich genutzte E-Mail-Konten verwenden soll."
HERKUNFT = "Keine offizielle DATEV-Software. BelegBot ist ein privates Hobbyprojekt, kostenlos und ohne Gewähr."
GMX = "jemand@gmx.de"  # erfundene Adresse. leak-gate: ok
FIRMA = "postfach@example.com"


def _kasten(fenster) -> QLabel:
    kasten, = [k for k in fenster.findChildren(QLabel) if k.property("rolle") == "warnung"]
    return kasten


def _kasten_pruefen(fenster, eingabe) -> None:
    """Wortlaut, Name für Screenreader, sichtbar und über dem Adressfeld."""
    kasten = _kasten(fenster)
    assert kasten.text() == f"<b>⚠ {TITEL}</b><br>{TEXT}" and kasten.wordWrap()
    assert kasten.accessibleName() == TITEL and kasten.accessibleDescription() == TEXT
    assert kasten.isVisible() and eingabe.isVisible()
    assert kasten.mapTo(fenster, QPoint(0, kasten.height())).y() <= eingabe.mapTo(fenster, QPoint(0, 0)).y()
    assert kasten.height() >= kasten.heightForWidth(kasten.width())
    assert TITEL in eingabe.accessibleDescription()                 # auch wer direkt im Feld landet, hört es


def _bis_postfach(wiz) -> None:
    wiz.ck_haftung.setChecked(True)
    wiz.next()
    wiz.rb_ohne.setChecked(True)
    wiz.next()
    wiz.inp_firma.setText("Muster GmbH")
    wiz.next()
    assert wiz.name == "postfach"


def _postfach_testen(wiz, adresse: str) -> None:
    wiz.inp_email.setText(adresse)
    wiz.inp_pass.setText("erfundenes-app-passwort")
    wiz.test_postfach()
    assert wiz._tested is not None


# ---------- Wortlaut ----------
def test_constants_are_the_ordered_wording():
    assert (cfg.POSTFACH_WARNUNG_TITEL, cfg.POSTFACH_WARNUNG_TEXT) == (TITEL, TEXT)
    assert (cfg.POSTFACH_BEWUSST, cfg.HERKUNFTSHINWEIS) == (BEWUSST, HERKUNFT)


# ---------- Warnkasten auf jedem Weg ----------
def test_warning_in_the_assistant_before_the_address(ausgang, tmp_path, monkeypatch):  # noqa: F811 – Fixture
    apply_style(ausgang, "hell")
    _detect(monkeypatch)
    wiz = _wizard(tmp_path)
    wiz.show()
    _bis_postfach(wiz)
    ausgang.processEvents()
    _kasten_pruefen(wiz, wiz.inp_email)
    unten = _kasten(wiz).mapTo(wiz, QPoint(0, _kasten(wiz).height())).y()
    assert unten <= wiz.ck_betrieblich.mapTo(wiz, QPoint(0, 0)).y() < wiz.inp_email.mapTo(wiz, QPoint(0, 0)).y()
    wiz.close()


def test_warning_returns_when_the_assistant_changes_the_address(ausgang, tmp_path, monkeypatch):  # noqa: F811
    _detect(monkeypatch)
    wiz = _wizard(tmp_path)
    wiz.show()
    _bis_postfach(wiz)
    wiz.ck_betrieblich.setChecked(True)
    _postfach_testen(wiz, FIRMA)
    wiz.next()
    wiz.back()
    assert wiz.name == "postfach" and wiz.btn_next.isEnabled()        # „✓ Gespeichert … [Ändern]“
    wiz.btn_postfach_aendern.click()
    ausgang.processEvents()
    _kasten_pruefen(wiz, wiz.inp_email)
    assert wiz.ck_betrieblich.isChecked()
    wiz.close()


def test_warning_for_another_firm(ausgang, tmp_path, monkeypatch):  # noqa: F811
    path = _config_firma(tmp_path)
    conf = load_config(path)
    conf.settings.postfach_betrieblich = True
    save_config(conf, path)
    wiz = _firma_wizard(tmp_path, monkeypatch, [], {})
    wiz.show()
    wiz.inp_firma.setText("Beta GmbH")
    wiz.next()
    ausgang.processEvents()
    _kasten_pruefen(wiz, wiz.inp_email)
    assert not wiz.ck_betrieblich.isVisible()                         # schon gesetzt: nur der Warnkasten
    _postfach_testen(wiz, "neu@example.com")
    assert wiz.btn_next.isEnabled()
    wiz.close()


@pytest.mark.parametrize("weg", ["hinzufuegen", "bearbeiten"])
def test_warning_in_the_settings_dialog(ausgang, tmp_path, monkeypatch, weg):  # noqa: F811
    """Einstellungen › Postfächer; derselbe Dialog öffnet sich im Assistenten bei „Server von Hand eintragen …“."""
    apply_style(ausgang, "hell")
    path = _complete_config(tmp_path)
    win = SetupWindow(config_path=path, secrets=SecretStore(), ledger_path=tmp_path / "l.json",
                      zustand_path=tmp_path / "z.json", task_runner=FakeTasks())
    gesehen = []

    def exec_(dialog):
        dialog.show()
        ausgang.processEvents()
        _kasten_pruefen(dialog, dialog.inp_email)
        assert dialog.findChild(QCheckBox, "assistent_betrieblich_checkbox") is None
        gesehen.append(dialog)
        dialog.inp_email.setText("rechnung@muster.example")
        dialog.accept()                                              # Speichern geht ohne jedes Häkchen
        return dialog.result()
    monkeypatch.setattr(AccountDialog, "exec", exec_)
    if weg == "hinzufuegen":
        win.add_account()
    else:
        win.list_accounts.setCurrentRow(0)
        win.edit_account()
    assert len(gesehen) == 1 and _unnamed(gesehen[0]) == []
    after = load_config(path)
    assert "rechnung@muster.example" in [a.email for a in after.accounts]
    assert len(after.accounts) == (2 if weg == "hinzufuegen" else 1)
    assert after.settings.postfach_betrieblich is False              # keine nachträgliche Rückfrage, nichts gemerkt
    win.close()


def test_every_place_that_creates_a_mailbox_has_the_warning():
    """Neue Wege fallen auf: Ein Postfach entsteht nur an diesen beiden Stellen der Oberfläche."""
    quellen = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "belegbot" / "ui").glob("*.py")}
    treffer = sorted(name for name, text in quellen.items() if "MailAccount(id=" in text or "= MailAccount(" in text)
    assert treffer == ["assistent.py", "dialogs.py"]
    assert [name for name in treffer if "postfach_warnung(" not in quellen[name]] == []


# ---------- Häkchen ----------
@pytest.mark.parametrize("adresse", [FIRMA, GMX], ids=["firma", "gmx"])
def test_next_needs_the_tick_for_every_address(qapp, tmp_path, monkeypatch, adresse):
    if adresse == FIRMA:
        _detect(monkeypatch)
    wiz = _wizard(tmp_path)
    _bis_postfach(wiz)
    kaestchen = wiz.ck_betrieblich
    assert kaestchen.text().replace("&", "").replace("\n", " ") == BEWUSST == kaestchen.accessibleName()
    assert not kaestchen.isHidden() and not kaestchen.isChecked()
    _postfach_testen(wiz, adresse)
    assert not wiz.btn_next.isEnabled()
    wiz.next()
    assert wiz.name == "postfach" and load_config(tmp_path / "c.json").accounts == []
    kaestchen.setChecked(True)
    assert wiz.btn_next.isEnabled()
    kaestchen.setChecked(False)
    assert not wiz.btn_next.isEnabled()                              # Gegenprobe
    kaestchen.setChecked(True)
    wiz.next()
    assert wiz.name == "ziel" and [a.email for a in load_config(tmp_path / "c.json").accounts] == [adresse]
    wiz.close()


def test_locked_next_names_the_reason(qapp, tmp_path, monkeypatch):
    _detect(monkeypatch)
    wiz = _wizard(tmp_path)

    def grund() -> str:
        text = wiz.lbl_sperrgrund.text()
        assert wiz.btn_next.toolTip() == wiz.btn_next.accessibleDescription() == text
        return text
    assert not wiz.btn_next.isEnabled() and "Haftungshinweis" in grund()
    _bis_postfach(wiz)
    assert "nur betrieblich genutzte" in grund()
    wiz.ck_betrieblich.setChecked(True)
    assert "Verbindung testen" in grund()
    _postfach_testen(wiz, FIRMA)
    assert wiz.btn_next.isEnabled() and grund() == ""
    wiz.close()


def test_tick_is_kept_after_address_change_back_and_reopening(qapp, tmp_path, monkeypatch):
    _detect(monkeypatch)
    wiz = _wizard(tmp_path)
    _bis_postfach(wiz)
    wiz.ck_betrieblich.setChecked(True)
    wiz.inp_email.setText(FIRMA)
    wiz.inp_email.setText(GMX)
    assert wiz.ck_betrieblich.isChecked()
    wiz.back()
    wiz.next()
    assert wiz.name == "postfach" and wiz.ck_betrieblich.isChecked()
    wiz.reject()                                                     # vor „Weiter“ abgebrochen
    wieder = _wizard(tmp_path)
    assert wieder.name == "postfach" and wieder.ck_betrieblich.isChecked()
    wieder.close()


def test_tick_works_with_the_keyboard(ausgang, tmp_path, monkeypatch):  # noqa: F811
    _detect(monkeypatch)
    wiz = _wizard(tmp_path)
    wiz.show()
    wiz.activateWindow()
    _bis_postfach(wiz)
    ausgang.processEvents()
    assert wiz.focusWidget() is wiz.ck_betrieblich                   # zuerst die Warnung, dann die Eingabe
    assert TITEL in wiz.ck_betrieblich.accessibleDescription() and TEXT in wiz.ck_betrieblich.accessibleDescription()
    QTest.keyClick(wiz.ck_betrieblich, Qt.Key.Key_Space)
    assert wiz.ck_betrieblich.isChecked()
    QTest.keyClick(wiz.ck_betrieblich, Qt.Key.Key_Tab)
    assert wiz.focusWidget() is wiz.inp_email and _unnamed(wiz) == []
    wiz.back()
    wiz.next()
    assert wiz.focusWidget() is wiz.inp_email                        # schon gesetzt: gleich zur Eingabe
    wiz.close()


def test_another_firm_asks_once_if_the_tick_was_never_set(qapp, tmp_path, monkeypatch, isolated_home):
    """Vor 2y eingerichtet: Die nächste weitere Firma fragt einmal, danach keine mehr."""
    path = _config_firma(tmp_path)
    vorher = path.read_bytes()
    monkeypatch.setattr(DryRunDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    wiz = _firma_wizard(tmp_path, monkeypatch, [], {})
    wiz.inp_firma.setText("Beta GmbH")
    wiz.next()
    assert not wiz.ck_betrieblich.isHidden()
    _postfach_testen(wiz, "neu@example.com")
    assert not wiz.btn_next.isEnabled()
    wiz.ck_betrieblich.setChecked(True)
    assert wiz.btn_next.isEnabled() and path.read_bytes() == vorher   # bis zum Probelauf nichts gespeichert
    wiz.next()
    wiz.target_inputs[m.DEFAULT_BELEGTYP_ID].setText(TARGET)
    wiz.next()
    wiz.next()
    wiz.btn_probelauf.click()
    _drain(qapp, wiz)
    wiz.next()
    assert len(load_config(path).firmen) == 2 and load_config(path).settings.postfach_betrieblich is True
    wiz.close()
    dritte = _firma_wizard(tmp_path, monkeypatch, [], {})
    assert dritte.ck_betrieblich.isHidden() and dritte.ck_betrieblich.isChecked()
    dritte.close()


def test_sharing_an_existing_mailbox_needs_no_tick(qapp, tmp_path, monkeypatch):
    _config_firma(tmp_path)
    wiz = _firma_wizard(tmp_path, monkeypatch, [], {})
    wiz.inp_firma.setText("Beta GmbH")
    wiz.next()
    wiz.ck_mitbenutzen.setChecked(True)
    wiz.inp_alias.setText("rechnung@firma-b.example")
    assert wiz.btn_next.isEnabled() and not wiz.ck_betrieblich.isEnabled()
    wiz.close()


# ---------- Bestehende Einrichtungen ----------
def _alte_einrichtung(tmp_path) -> Path:
    """GMX-Postfach, eingerichtet mit 0.19.1: Die Einstellungen kennen das neue Feld nicht."""
    path = _complete_config(tmp_path)
    conf = load_config(path)
    conf.accounts = [make_account(email=GMX)]
    save_config(conf, path)
    daten = json.loads(path.read_text(encoding="utf-8"))
    daten["settings"].pop("postfach_betrieblich", None)
    path.write_text(json.dumps(daten), encoding="utf-8")
    secret_store.set_target_address(m.DEFAULT_FIRMA_ID, m.DEFAULT_BELEGTYP_ID, TARGET)
    return path


def test_existing_setup_starts_fetches_and_sends(qapp, tmp_path):
    path = _alte_einrichtung(tmp_path)
    win = _mandant(path, assistent_factory=lambda: pytest.fail("Assistent geöffnet"))
    win.start()
    assert win.fertig and win.btn_run.isEnabled()
    win.close()
    gesendet = []
    mail = build_mail(attachments=[("r.pdf", rechnung_pdf(), "application/pdf")])
    ctx = make_context(tmp_path, accounts=load_config(path).accounts, profiles=[make_profile()],
                       fetch=fetch_from({"acc-1": [mail]}),
                       send=lambda *a: gesendet.append(a) or SendResult("gesendet", 250, ""))
    ctx.conf.settings = load_config(path).settings
    assert [b.status for b in run(ctx).belege] == [m.GESENDET] and len(gesendet) == 1


def test_existing_setup_passes_the_mailbox_page_without_the_tick(qapp, tmp_path):
    path = _alte_einrichtung(tmp_path)
    conf = load_config(path)
    conf.settings.haftung_fassung = "0000000000000000"               # Assistent öffnet sich aus anderem Grund
    save_config(conf, path)
    wiz = _wizard(tmp_path, context_factory=_factory(tmp_path, []))
    wiz.ck_haftung.setChecked(True)
    while wiz.name != "postfach":
        wiz.next()
    assert not wiz.ck_betrieblich.isChecked() and wiz.btn_next.isEnabled() and wiz.lbl_sperrgrund.text() == ""
    wiz.next()
    assert wiz.name == "ziel" and [a.email for a in load_config(path).accounts] == [GMX]
    wiz.close()


# ---------- Gestaltung ----------
@pytest.mark.parametrize("schema", ["hell", "dunkel"])
def test_warning_box_is_no_small_grey_text(ausgang, schema):  # noqa: F811
    apply_style(ausgang, schema)
    dialog = AccountDialog()
    dialog.show()
    ausgang.processEvents()
    kasten, farben = _kasten(dialog), theme.THEMES[schema]
    bild = kasten.grab().toImage()
    assert bild.pixelColor(bild.width() - 8, bild.height() // 2).name().upper() == farben["orange_flaeche"]
    assert kontrast(farben["orange_text2"], farben["orange_flaeche"]) >= 7
    assert kasten.font().pixelSize() >= theme.MASSE["s_text"]
    dialog.close()


def test_mailbox_page_does_not_widen_the_assistant(ausgang, tmp_path):  # noqa: F811
    """Verglichen mit einer Seite von vorher, weil die Ersatzschrift offscreen breiter läuft als Segoe UI."""
    apply_style(ausgang, "hell")
    wiz = _wizard(tmp_path)
    wiz.show()
    ausgang.processEvents()
    breite = {n: wiz.findChild(QWidget, f"assistent_seite_{n}").minimumSizeHint().width() for n in ("postfach", "ziel")}
    assert 0 < breite["postfach"] <= breite["ziel"]
    wiz.close()


# ---------- Herkunft ----------
def test_origin_note_on_the_first_page(ausgang, tmp_path):  # noqa: F811
    wiz = _wizard(tmp_path)
    wiz.show()
    ausgang.processEvents()
    hinweis = wiz.findChild(QLabel, "assistent_herkunft_label")
    haftung = wiz.findChild(QLabel, "assistent_haftung_text")
    assert hinweis.text() == HERKUNFT and hinweis.isVisible() and hinweis.property("rolle") != "hinweis"
    assert hinweis.mapTo(wiz, QPoint(0, 0)).y() < haftung.mapTo(wiz, QPoint(0, 0)).y()
    wiz.close()


def test_origin_note_in_about_next_to_the_trademark(ausgang):  # noqa: F811
    dialog = AboutDialog()
    dialog.show()
    ausgang.processEvents()
    hinweis, marke = (dialog.findChild(QLabel, f"about_{n}_label") for n in ("herkunft", "marke"))
    assert hinweis.text() == HERKUNFT and marke.text() == cfg.MARKENHINWEIS
    assert hinweis.parentWidget() is marke.parentWidget() and hinweis.y() < marke.y()
    dialog.close()


def test_readme_starts_with_the_origin_and_recommends_an_own_mailbox():
    technik, start = ((ROOT / n).read_text(encoding="utf-8") for n in ("docs/TECHNIK.md", "README.md"))
    assert HERKUNFT in technik.split("\n## ", 1)[0]
    assert HERKUNFT in start.split("\n## ", 1)[0].replace("**", "")          # dort nur der erste Satz fett (3b)
    for text in (technik, start):
        abschnitt = text.split("\n## Welches Postfach?\n", 1)[1].split("\n## ", 1)[0]
        assert cfg.MARKENHINWEIS in text and TITEL in abschnitt and TEXT in abschnitt
        assert BEWUSST in abschnitt or text is start


def test_privacy_text_recommends_an_own_mailbox():
    text = (ROOT / "DATENSCHUTZ.md").read_text(encoding="utf-8")
    assert "kein privates Postfach" in text and "eigenes Postfach nur für Rechnungen" in text


# ---------- Haftung und Version ----------
def test_liability_text_and_version_id_are_unchanged():
    assert cfg.HAFTUNG_FASSUNG == "2ec443847319f2d0"
    assert HERKUNFT not in cfg.HAFTUNGSHINWEIS and TITEL not in cfg.HAFTUNGSHINWEIS


def test_version_and_first_entry():
    assert cfg.VERSION == "0.20.0"
    assert 'version = "0.20.0"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "## 0.19.3" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "Stand 0.20.0" in (ROOT / "docs" / "TECHNIK.md").read_text(encoding="utf-8")
    assert neuerungen.laden()[-1].version == "0.19.3"
