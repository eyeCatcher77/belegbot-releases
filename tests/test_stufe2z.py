"""Stufe 2z: richtige Angabe zum Quelltext in ausgelieferten Texten, Warnung bei der eigenen Firmen-Domain.

Alle Namen, Adressen und Mails sind erfunden. Signiert wird mit Testschlüsseln, ohne Netz.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from belegbot import config as cfg
from belegbot import erkennung as er
from belegbot import models as m
from belegbot import neuerungen
from belegbot.pipeline import collect
from belegbot.store import load_config
from belegbot.ui import theme
from belegbot.ui.dialogs import ProfileDialog
from belegbot.ui.dry_run import DryRunDialog
from belegbot.ui.erkennung_dialogs import SenderOverviewDialog
from belegbot.ui.widgets import AboutDialog, apply_style, kontrast
from tests.conftest import fetch_from, make_account, make_context
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung_pdf
from tests.test_assistent import _wizard
from tests.test_farbschema import ausgang  # noqa: F401 – Fixture
from tests.test_stufe2t import _eingeben, _einstellungen, _knopf, _vorschlag
from tests.test_ui_accessibility import _unnamed

ROOT = Path(__file__).resolve().parents[1]
# Fester Wortlaut; bewusst hier noch einmal ausgeschrieben.
HINWEIS = ("Das ist Ihre eigene Firmen-Domain. Damit sind alle Kolleginnen und Kollegen als Absender freigegeben. "
           "Leitet jemand eine private Rechnung weiter, kann sie automatisch an DATEV gehen.")
QUELLTEXT = "Der Quelltext von BelegBot steht unter https://github.com/eyeCatcher77/belegbot-releases"     # seit 3b
POSTFACH = "rechnung@alpha.example"
KOLLEGE = "kollege@alpha.example"
ZWEITE = "belege@beta.example"
GMX = "handwerker@gmx.de"  # erfunden. leak-gate: ok


def _konten(*adressen) -> list:
    return [make_account(account_id=f"acc-{i}", email=a) for i, a in enumerate(adressen or (POSTFACH, ZWEITE), 1)]


def _dialog(absender: str, adresse: str = "", konten=None, **kw) -> ProfileDialog:
    return ProfileDialog(konten or _konten(), m.Config().belegtypen,
                         er.suggest_profile(absender, "acc-1", ["Rechnung"], adresse=adresse), **kw)


def _warnt(dialog) -> bool:
    kasten = dialog.findChild(QLabel, "profile_eigene_domain_hinweis")
    if kasten.isHidden():
        return False
    assert HINWEIS in kasten.text() and kasten.property("rolle") == "warnung"
    assert HINWEIS in kasten.accessibleDescription()
    return True


def _vorgewaehlt(dialog, adresse: str = "") -> None:
    """Hinweis sichtbar, „Nur diese Adresse“ vorausgewählt, die ganze Domain wählbar."""
    assert _warnt(dialog)
    assert dialog.rb_adresse.isChecked() and not dialog.rb_adresse.isHidden() and not dialog.rb_domain.isHidden()
    assert "Nur diese Adresse" in dialog.rb_adresse.text() and "alle Adressen von" in dialog.rb_domain.text()
    assert dialog.inp_eigene.text() == adresse and not dialog.inp_eigene.isHidden()


# ---------- 1 Quelltext-Angabe ----------
def _notice() -> str:
    return " ".join((ROOT / "NOTICE").read_text(encoding="utf-8").split())


def test_notice_says_where_the_source_is():
    assert QUELLTEXT in _notice() and "nicht öffentlich" not in _notice()
    assert "Repository enthalten" not in _notice() and "Bauanleitung" not in _notice()


def test_notice_keeps_the_rights_for_qt_and_the_origin():
    for teil in ("LGPL-3.0-only", "LGPL-3.0.txt und GPL-3.0.txt", "https://code.qt.io/cgit/pyside/pyside-setup.git/",
                 "https://download.qt.io/official_releases/", "durch eine geänderte, passende Fassung ersetzen",
                 "Das Untersuchen und Ändern des Programms für diesen Zweck ist erlaubt.",
                 "Copyright (c) 2026 Stefan Diller", "UniversalInvoiceMail von Lukas Geiger", "0ba815e"):
        assert teil in _notice(), teil


def test_notice_names_the_shipped_qt_versions():
    from PySide6.QtCore import qVersion
    lock = (ROOT / "requirements-lock.txt").read_text(encoding="utf-8")
    pyside, shiboken = (re.search(rf"^{name}==(\S+)", lock, re.M).group(1) for name in ("PySide6", "shiboken6"))
    assert f"PySide6 {pyside}, Shiboken6 {shiboken} und Qt {qVersion()}" in _notice()


def test_shipped_texts_make_no_false_claim_about_the_source(qapp):
    """Ausgeliefert werden laut belegbot.spec und Installer genau diese Texte; README und SECURITY nicht."""
    texte = {n: (ROOT / n).read_text(encoding="utf-8") for n in ("NOTICE", "LICENSE", "DATENSCHUTZ.md",
                                                                "belegbot/data/neuerungen.json")}
    texte["Über BelegBot"] = " ".join(label.text() for label in AboutDialog().findChildren(QLabel))
    for name, text in texte.items():
        assert not re.search(r"open.?source|quelloffen|im\s+repository|dieses\s+repositor", text, re.I), name
        assert not re.search(r"eyeCatcher77/belegbot(?!-releases)", text, re.I), name
    assert "ein kostenloses Programm unter der MIT-Lizenz" in texte["DATENSCHUTZ.md"]


# ---------- 2 Was ist die eigene Domain? ----------
@pytest.mark.parametrize("eintrag, treffer", [
    ("alpha.example", True), ("ALPHA.Example", True), ("@alpha.example", True), ("beta.example", True),
    ("filiale.alpha.example", True), ("lieferant.example, Alpha.example", True), ("alpha.example,beta.example", True),
    (KOLLEGE, False), ("lieferant.example", False), ("meinalpha.example", False), ("alpha.example.com", False),
    (GMX, False), ("Alpha", False), ("", False), (f"lieferant.example, {KOLLEGE}", False)])
def test_hint_only_for_the_whole_own_domain(qapp, eintrag, treffer):
    dialog = ProfileDialog(_konten(), m.Config().belegtypen)
    assert not _warnt(dialog)
    dialog.inp_sender.setText(eintrag)
    assert _warnt(dialog) is treffer
    if treffer:
        _vorgewaehlt(dialog)


def test_mailbox_on_a_subdomain_covers_the_company_domain(qapp):
    konten = _konten("rechnung@post.alpha.example")
    for eintrag, treffer in (("alpha.example", True), ("post.alpha.example", True), ("laden.beispiel.example", False)):
        assert _warnt(_dialog(eintrag, konten=konten)) is treffer, eintrag


def test_umlaut_domain_is_the_same_domain(qapp):
    assert _warnt(_dialog(er.absender_eingabe("müller.example"), konten=_konten("rechnung@Müller.example")))


def test_mailbox_at_a_provider_has_no_own_domain(qapp):
    dialog = _dialog("lieferant.example", konten=_konten(GMX))
    assert not _warnt(dialog)
    dialog.inp_sender.setText("gmx.de")
    assert not _warnt(dialog)
    dialog.accept()                                              # Sperre aus 2u unverändert
    assert "Mail-Anbieter" in dialog.lbl_error.text() and dialog.result() != dialog.DialogCode.Accepted


def test_foreign_domain_keeps_the_choice_of_2u(qapp):
    dialog = _dialog("lieferant.example", "rechnung@lieferant.example")
    assert not _warnt(dialog) and dialog.rb_domain.isChecked() and dialog.inp_eigene.isHidden()
    dialog.accept()
    assert dialog.get_profile().sender_filter == "lieferant.example"


# ---------- 2 Wahl ----------
def test_preselected_address_is_what_gets_saved(qapp):
    dialog = _dialog("alpha.example", KOLLEGE)
    _vorgewaehlt(dialog, KOLLEGE)
    assert KOLLEGE in dialog.lbl_reichweite.text() and not dialog.lbl_reichweite.isHidden()
    dialog.accept()
    assert dialog.result() == dialog.DialogCode.Accepted
    assert (dialog.get_profile().sender_filter, dialog.get_profile().name) == (KOLLEGE, KOLLEGE)
    assert _unnamed(dialog) == []


def test_whole_domain_after_an_explicit_choice(qapp):
    dialog = _dialog("alpha.example", KOLLEGE)
    dialog.rb_domain.setChecked(True)
    assert _warnt(dialog) and not dialog.inp_eigene.isEnabled()
    assert "alle Adressen von alpha.example" in dialog.lbl_reichweite.text()
    dialog.accept()
    assert dialog.result() == dialog.DialogCode.Accepted
    assert (dialog.get_profile().sender_filter, dialog.get_profile().name) == ("alpha.example",) * 2


@pytest.mark.parametrize("eingabe", ["", "alpha.example", "kollege", "kollege@", f"{KOLLEGE}, unsinn"])
def test_without_an_address_nothing_is_saved(qapp, eingabe):
    dialog = _dialog("alpha.example")
    dialog.inp_eigene.setText(eingabe)
    dialog.accept()
    assert dialog.result() != dialog.DialogCode.Accepted
    assert "volle Mailadresse" in dialog.lbl_error.text() and "alle Adressen" in dialog.lbl_error.text()


def test_list_replaces_only_the_own_domain(qapp):
    dialog = _dialog("lieferant.example")
    dialog.inp_sender.setText("lieferant.example, Alpha.example, @beta.example, shop.example")
    _vorgewaehlt(dialog)
    dialog.inp_eigene.setText(f"{KOLLEGE}, {ZWEITE}")
    dialog.accept()
    assert dialog.get_profile().sender_filter == f"lieferant.example, {KOLLEGE}, {ZWEITE}, shop.example"
    dialog.rb_domain.setChecked(True)
    assert dialog.get_profile().sender_filter == "lieferant.example, Alpha.example, @beta.example, shop.example"


def test_choice_does_not_carry_over_to_another_entry(qapp):
    """Einmal „alle Adressen“ gewählt, dann eine andere eigene Domain eingetragen: wieder die Adresse vorausgewählt."""
    dialog = _dialog("alpha.example")
    dialog.rb_domain.setChecked(True)
    dialog.inp_sender.setText("alpha.example, beta.example")
    _vorgewaehlt(dialog)
    dialog.rb_domain.setChecked(True)
    dialog.inp_sender.setText("lieferant.example")
    assert not _warnt(dialog)
    dialog.inp_sender.setText("alpha.example")
    _vorgewaehlt(dialog)


def test_own_domain_typed_over_a_learned_supplier_and_back(qapp):
    dialog = _dialog("lieferant.example", "rechnung@lieferant.example")
    dialog.inp_sender.setText("alpha.example")
    _vorgewaehlt(dialog)
    assert dialog.inp_sender.text() == "alpha.example"
    dialog.inp_sender.setText("lieferant.example")
    assert not _warnt(dialog) and dialog.rb_domain.isChecked() and dialog.inp_eigene.isHidden()
    assert "lieferant.example" in dialog.rb_domain.text() and "rechnung@lieferant.example" in dialog.rb_adresse.text()
    assert dialog.get_profile().sender_filter == "lieferant.example"


def test_own_target_address_stays_locked(qapp):
    dialog = _dialog("alpha.example", ziele=["ziel@alpha.example"])
    dialog.inp_eigene.setText("ziel@alpha.example")
    dialog.accept()
    assert dialog.result() != dialog.DialogCode.Accepted and "Schleife" in dialog.lbl_error.text()


# ---------- 2 Jeder Weg ----------
def _merken(monkeypatch, tun=lambda dialog: None) -> list:
    gesehen: list = []

    def ausfuehren(self):
        gesehen.append(self)
        tun(self)
        self.accept()
        return self.result()
    monkeypatch.setattr(ProfileDialog, "exec", ausfuehren)
    return gesehen


def _beleg_von(adresse: str) -> m.Beleg:
    beleg = _vorschlag()
    beleg.sender, beleg.account_id = f"Kollege <{adresse}>", "acc-1"
    return beleg


def test_learning_in_the_dry_run(qapp, tmp_path, monkeypatch):
    gesehen = _merken(monkeypatch, lambda d: _vorgewaehlt(d, KOLLEGE))
    win = _einstellungen(tmp_path, accounts=_konten())
    for editor in (win._profile_editor, None):                   # Einstellungen; ohne eigenen Editor
        dialog = DryRunDialog([_beleg_von(KOLLEGE)], win.conf, profile_editor=editor)
        dialog.learn_row(0)
        assert [p.sender_filter for p in dialog.new_profiles] == [KOLLEGE]
    assert len(gesehen) == 2
    win.close()


@pytest.mark.parametrize("anzahl", [1, 3, 5])
def test_learning_in_the_sender_overview(qapp, tmp_path, monkeypatch, anzahl):
    """Bis drei Adressen stehen schon da; bei mehr bleibt das Feld leer, statt alle Kollegen vorzuschlagen."""
    adressen = [f"kollege{i}@Alpha.example" for i in range(anzahl)]
    erwartet = ", ".join(a.lower() for a in adressen) if anzahl <= 3 else ""

    def pruefen(dialog):
        _vorgewaehlt(dialog, erwartet)
        dialog.inp_eigene.setText(erwartet or KOLLEGE)
    gesehen = _merken(monkeypatch, pruefen)
    win = _einstellungen(tmp_path, accounts=_konten())
    koepfe = [er.HeaderInfo(f"K <{a}>", "Ihre Rechnung", "2026-12-01", str(i)) for i, a in enumerate(adressen)]
    dialog = SenderOverviewDialog(win.conf.accounts[0], ["Rechnung"], lambda _d: koepfe, win._profile_editor,
                                  run_async=False)
    dialog.load()
    dialog.learn_row(0)
    assert len(gesehen) == 1 and dialog.new_profiles[0].sender_filter == (erwartet or KOLLEGE)
    win.close()


def test_learning_in_the_assistant(qapp, tmp_path, monkeypatch):
    gesehen = _merken(monkeypatch, lambda d: _vorgewaehlt(d, KOLLEGE))
    wiz = _wizard(tmp_path)
    wiz.conf.accounts = _konten()
    profil = wiz._profile_editor(er.suggest_profile("alpha.example", "acc-1", adresse=KOLLEGE))
    assert len(gesehen) == 1 and profil.sender_filter == KOLLEGE
    wiz.close()


def test_adding_a_sender_with_two_firms(qapp, tmp_path, monkeypatch):
    """Auch die Domain der anderen Firma ist die eigene; Speichern geht erst mit Adresse oder ausdrücklicher Wahl."""
    firmen = [m.Firma("fa", "Alpha GmbH"), m.Firma("fb", "Beta GmbH")]
    konten = _konten()
    konten[0].firma_id, konten[1].firma_id = "fa", "fb"
    win = _einstellungen(tmp_path, firmen=firmen, accounts=konten)
    _eingeben(monkeypatch, "@Beta.example")
    gesehen = _merken(monkeypatch, _vorgewaehlt)
    win.add_profile()
    assert len(gesehen) == 1 and win.conf.profiles == [] and "volle Mailadresse" in gesehen[0].lbl_error.text()
    _merken(monkeypatch, lambda d: d.rb_domain.setChecked(True))
    win.add_profile()
    assert [p.sender_filter for p in load_config(tmp_path / "config.json").profiles] == ["beta.example"]
    win.close()


def test_adding_a_single_own_address_needs_no_hint(qapp, tmp_path, monkeypatch):
    win = _einstellungen(tmp_path, accounts=_konten())
    _eingeben(monkeypatch, KOLLEGE)
    gesehen = _merken(monkeypatch)
    win.add_profile()
    assert not _warnt(gesehen[0]) and [p.sender_filter for p in win.conf.profiles] == [KOLLEGE]
    win.close()


def test_editing_another_entry_into_the_own_domain(qapp, tmp_path, monkeypatch):
    win = _einstellungen(tmp_path, [er.suggest_profile("lieferant.example", "acc-1")], accounts=_konten())
    win.list_profiles.setCurrentRow(0)

    def tun(dialog):
        assert not _warnt(dialog)
        dialog.inp_sender.setText("alpha.example")
        _vorgewaehlt(dialog)
        dialog.inp_eigene.setText(KOLLEGE)
    _merken(monkeypatch, tun)
    win.edit_profile()
    assert [p.sender_filter for p in win.conf.profiles] == [KOLLEGE]
    win.close()


# ---------- 2 Bestand ----------
def _mail(sender: str) -> bytes:
    return build_mail(sender=f"Absender <{sender}>", attachments=[("r.pdf", rechnung_pdf(), "application/pdf")],
                      message_id="<beleg-1@alpha.example>", auth="pass")


@pytest.mark.parametrize("absender, status", [("alpha.example", m.NEU), (KOLLEGE, m.NEU),
                                              ("chef@alpha.example", m.VORSCHLAG)])
def test_sending_follows_the_entry(tmp_path, absender, status):
    """Ganze Domain (Bestand oder ausdrücklich gewählt): sendet wie bisher. Einzelne Adresse: nur diese."""
    profil = er.suggest_profile(absender, "acc-1", ["Rechnung"])
    ctx = make_context(tmp_path, accounts=_konten(POSTFACH), profiles=[profil],
                       fetch=fetch_from({"acc-1": [_mail(KOLLEGE)]}))
    (beleg,) = collect(ctx)
    assert beleg.status == status


def test_sender_tab_marks_existing_entries_and_changes_nothing(qapp, tmp_path, monkeypatch):
    profile = [er.suggest_profile("alpha.example", "acc-1"), er.suggest_profile("shop.example", "acc-1"),
               er.suggest_profile(KOLLEGE, "acc-1")]
    win = _einstellungen(tmp_path, profile, accounts=_konten())
    vorher = (tmp_path / "config.json").read_text(encoding="utf-8")
    hinweis, knopf = win.findChild(QLabel, "profile_eigene_domain_label"), _knopf(win, "profile_adresse_button")
    assert not hinweis.isHidden() and not knopf.isHidden() and win.lbl_anbieter.isHidden()
    assert HINWEIS in hinweis.text() and "alpha.example" in hinweis.text() and "Auf Adresse ändern" in hinweis.text()
    assert hinweis.property("rolle") == "warnung" and hinweis.accessibleDescription() == hinweis.text()
    filter_zu = {p.id: p.sender_filter for p in profile}
    eintraege = [win.list_profiles.item(i) for i in range(3)]
    assert [filter_zu[e.data(Qt.ItemDataRole.UserRole)] for e in eintraege if "eigene Firmen-Domain" in e.text()] == [
        "alpha.example"]

    def tun(dialog):
        _vorgewaehlt(dialog)
        dialog.inp_eigene.setText(KOLLEGE)
    win.list_profiles.setCurrentRow(2)                                      # auch ohne passende Markierung
    monkeypatch.setattr(ProfileDialog, "exec", lambda self: 0)
    knopf.click()                                                           # abgebrochen
    assert (tmp_path / "config.json").read_text(encoding="utf-8") == vorher
    _merken(monkeypatch, tun)
    knopf.click()
    assert sorted(p.sender_filter for p in load_config(tmp_path / "config.json").profiles) == [
        KOLLEGE, KOLLEGE, "shop.example"]
    assert hinweis.isHidden() and knopf.isHidden()
    win.close()


def test_editing_an_existing_entry_keeps_its_domain(qapp, tmp_path, monkeypatch):
    """„Bearbeiten“ z. B. für den Belegtyp: Hinweis ja, aber die frühere Wahl der Domain bleibt."""
    win = _einstellungen(tmp_path, [er.suggest_profile("Alpha.example", "acc-1")], accounts=_konten())
    win.list_profiles.setCurrentRow(0)

    def tun(dialog):
        assert _warnt(dialog) and dialog.rb_domain.isChecked()
        dialog.inp_subject.setText("Beleg")
    _merken(monkeypatch, tun)
    win.edit_profile()
    assert [(p.sender_filter, p.subject_filter) for p in win.conf.profiles] == [("Alpha.example", "Beleg")]
    win.close()


def test_button_prefers_the_marked_entry(qapp, tmp_path, monkeypatch):
    win = _einstellungen(tmp_path, [er.suggest_profile(d, "acc-1") for d in ("alpha.example", "beta.example", "gmx.de")],
                         accounts=_konten())
    assert not win.lbl_anbieter.isHidden() and not win.findChild(QLabel, "profile_eigene_domain_label").isHidden()
    geoeffnet = []
    monkeypatch.setattr(ProfileDialog, "exec", lambda self: geoeffnet.append(self.inp_sender.text()) or 0)
    for zeile in range(3):
        win.list_profiles.setCurrentRow(zeile)
        _knopf(win, "profile_adresse_button").click()
    assert geoeffnet == ["alpha.example", "beta.example", "gmx.de"]
    win.close()


# ---------- Gestaltung ----------
@pytest.mark.parametrize("schema", ["hell", "dunkel"])
def test_hint_is_readable_and_not_cut_off(ausgang, schema):  # noqa: F811 – Fixture
    apply_style(ausgang, schema)
    dialog = _dialog("alpha.example", KOLLEGE)
    dialog.show()
    ausgang.processEvents()
    kasten, farben = dialog.findChild(QLabel, "profile_eigene_domain_hinweis"), theme.THEMES[schema]
    assert kasten.isVisible() and kasten.height() >= kasten.heightForWidth(kasten.width())
    assert kontrast(farben["orange_text2"], farben["orange_flaeche"]) >= 7
    dialog.close()


HOEHE = """
from PySide6.QtWidgets import QApplication
from belegbot import erkennung as er
from belegbot import models as m
from belegbot.ui.dialogs import ProfileDialog
from belegbot.ui.widgets import apply_style
app = QApplication([])
apply_style(app, "hell")
def fehlt(dialog):
    for _ in range(5):
        app.processEvents()
    kasten = dialog.lbl_eigene
    return max(kasten.heightForWidth(kasten.width()) - kasten.height(), 0)
def neu(absender):
    dialog = ProfileDialog([m.MailAccount(id="a", name="A", email="rechnung@alpha.example")], m.Config().belegtypen,
                           er.suggest_profile(absender, "a", ["Rechnung"]))
    dialog.show()
    return dialog
dialog = neu("alpha.example")
dialog.accept()                                       # Meldung direkt nach dem Öffnen
werte = [fehlt(dialog)]
dialog = neu("lieferant.example")
fehlt(dialog)
dialog.inp_sender.setText("alpha.example")            # Hinweis erscheint erst im offenen Dialog
werte.append(fehlt(dialog))
for breite in (dialog.width() + 60, dialog.width()):
    dialog.resize(breite, dialog.height())
    werte.append(fehlt(dialog))
print(*werte)
"""


@pytest.mark.parametrize("faktor", ["1", "1.25", "1.5"])
def test_hint_appearing_later_is_not_cut_off(faktor):
    """Mit echter Schrift gemessen, wie in 2u: fehlende Höhe des Hinweises in vier Lagen."""
    schriften = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR=faktor, PYTHONPATH=str(ROOT),
               QT_SCALE_FACTOR_ROUNDING_POLICY="PassThrough", QT_QPA_FONTDIR=str(schriften))
    lauf = subprocess.run([sys.executable, "-c", HOEHE], env=env, cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", timeout=120)
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    assert lauf.stdout.split() == ["0"] * 4


def test_missing_address_scrolls_to_the_field(ausgang):  # noqa: F811 – Fixture
    apply_style(ausgang, "hell")
    dialog = _dialog("alpha.example")
    dialog.resize(576, 473)                                      # wie auf einem kleinen Bildschirm bei 150 %
    dialog.show()
    ausgang.processEvents()
    assert dialog.inp_eigene.visibleRegion().boundingRect().height() < dialog.inp_eigene.height()
    dialog.accept()
    for _ in range(3):
        ausgang.processEvents()
    assert dialog.inp_eigene.visibleRegion().boundingRect().height() == dialog.inp_eigene.height()
    dialog.close()


def test_sender_tab_fits_a_narrow_window(ausgang, tmp_path):  # noqa: F811 – Fixture
    """Knopf bei seinem Hinweis statt in der Knopfreihe; Kacheln folgen der Breite, sonst fehlt „Bearbeiten“."""
    apply_style(ausgang, "hell")
    win = _einstellungen(tmp_path, [er.suggest_profile(d, "acc-1") for d in ("alpha.example", "shop.example")],
                         accounts=_konten())
    win.tabs.setCurrentWidget(next(win.tabs.widget(i) for i in range(win.tabs.count())
                                   if win.tabs.widget(i).isAncestorOf(win.list_profiles)))
    win.show()
    liste, knopf = win.list_profiles, _knopf(win, "profile_adresse_button")
    for breite in (1300, win.minimumSizeHint().width()):
        win.resize(breite, 700)
        for _ in range(5):
            ausgang.processEvents()
        assert [liste.itemWidget(liste.item(i)).width() for i in range(2)] == [liste.viewport().width()] * 2
    kasten = win.findChild(QLabel, "profile_eigene_domain_label")
    assert kasten.geometry().bottom() < knopf.y() < liste.y()
    win.close()


# ---------- 3 README, Version ----------
def test_readme_recommends_forwarding_by_the_server():
    text = (ROOT / "docs" / "TECHNIK.md").read_text(encoding="utf-8")
    abschnitt = text.split("\n## Welches Postfach?\n", 1)[1].split("\n## ", 1)[0]
    for teil in ("automatische Weiterleitung", "ohne Fußzeile", "ohne Zusatz im Betreff", "nicht von Hand",
                 "nur mit Testmails geprüft"):
        assert teil in abschnitt, teil
    assert HINWEIS in text


def test_liability_text_is_unchanged():
    assert cfg.HAFTUNG_FASSUNG == "2ec443847319f2d0"


def test_version_and_first_entry():
    assert cfg.VERSION == "0.20.2"
    assert 'version = "0.20.2"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "## 0.19.3" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "Stand 0.20.2" in (ROOT / "docs" / "TECHNIK.md").read_text(encoding="utf-8")
    assert "(Version 0.20.2)" in (ROOT / "DATENSCHUTZ.md").read_text(encoding="utf-8")
    assert neuerungen.laden()[-1].version == "0.19.3"
    assert "0.19.2" not in (ROOT / "docs" / "RELEASE.md").read_text(encoding="utf-8")
