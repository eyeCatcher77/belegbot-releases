"""Stufe 3e: Mausrad verstellt keine Werte, neueste Version beim Klick auf „Herunterladen“, Knopf „Weiter“ im Assistenten.

Nur erfundene Daten und Server auf 127.0.0.1; kein Installer wird gestartet."""

from __future__ import annotations

import hashlib
import re
import threading
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QComboBox, QDateEdit, QDialog, QLabel, QScrollArea, QSpinBox, QStackedWidget,
    QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from belegbot import betrieb, neuerungen, secret_store, update
from belegbot import config as cfg
from belegbot import models as m
from belegbot.secret_store import MemorySecretStore, SecretStore
from belegbot.store import load_config
from belegbot.ui import theme
from belegbot.ui import update as uu
from belegbot.ui.dialogs import AbsenderDialog, AccountDialog, BelegtypDialog, FirmaDialog, ProfileDialog
from belegbot.ui.dry_run import DryRunDialog, _choose_firma
from belegbot.ui.erkennung_dialogs import ProfileTestDialog, SenderOverviewDialog
from belegbot.ui.firma_assistent import FirmaAssistent
from belegbot.ui.setup_window import SetupWindow
from belegbot.ui.stichwort_listen import StichwortDialog
from belegbot.ui.widgets import apply_style
from tests.conftest import TARGET, make_account, make_profile
from tests.test_assistent import _complete_config, _wizard
from tests.test_stufe2n import stil  # noqa: F401 – Fixture
from tests.test_ui_accessibility import _beleg
from tests.test_update import (  # noqa: F401 – Fixtures
    PAKET, _anbieten, _fenster_mit_angebot, _warten, gestartet, paths, release, temp,
)
from tests.update_hilfe import FREMD, umschlag

ROOT = Path(__file__).resolve().parents[1]
FELDER = (QComboBox, QAbstractSpinBox)
FIRMEN = [m.Firma("fa", "Alpha GmbH"), m.Firma("fb", "Beta GmbH")]


# ---------- 1 Mausrad ----------
def _rad(widget: QWidget, schritte: int = -1) -> None:
    """Mausrad wie von Windows: Ereignis ans Fenster, Qt sucht das Widget unter dem Mauszeiger und reicht es weiter."""
    fenster, mitte = widget.window(), widget.rect().center()
    ort = widget.mapTo(fenster, mitte) if widget is not fenster else mitte
    unter = fenster.childAt(ort) or fenster
    assert unter is widget or widget in _vorfahren(unter), f"{widget.objectName()} liegt nicht unter dem Mauszeiger"
    QTest.wheelEvent(fenster.windowHandle(), QPointF(ort), QPoint(0, 120 * schritte))


def _zeigen(feld) -> None:
    """Reiter, Assistentenseite und Rollbereich so stellen, dass das Feld wirklich zu sehen ist."""
    kette = _vorfahren(feld)
    for kind, eltern in zip([feld, *kette], kette):
        if not eltern.isWindow() and isinstance(eltern.parentWidget(), QTabWidget):      # eltern = innerer Stapel
            eltern.parentWidget().setCurrentWidget(kind)
        elif isinstance(eltern, QStackedWidget):
            eltern.setCurrentWidget(kind)
        kind.show()
    for _ in range(3):                                       # die Seite ordnet sich nach dem Wechsel erst neu an
        QApplication.processEvents()
        for eltern in reversed(kette):
            if isinstance(eltern, QScrollArea):
                eltern.ensureWidgetVisible(feld)


def _wert(feld):
    return feld.currentIndex() if isinstance(feld, QComboBox) else feld.text()


def _setup(tmp_path) -> SetupWindow:
    path = _complete_config(tmp_path)
    return SetupWindow(config_path=path, secrets=MemorySecretStore({}, {}), ledger_path=tmp_path / "l.json",
                       zustand_path=tmp_path / "z.json", task_runner=lambda *_a, **_k: (1, ""))


def _firma_assistent(tmp_path) -> FirmaAssistent:
    return FirmaAssistent(tmp_path / "c.json", SecretStore(), ledger_path=tmp_path / "l.json",
                          zustand_path=tmp_path / "z.json")


def _firma_auswahl(monkeypatch) -> QDialog:
    """„Firma zuordnen“ aus dem Probelauf entsteht erst beim Aufruf: hier festhalten statt ausführen."""
    offen, eltern = [], QWidget()
    with monkeypatch.context() as mp:
        mp.setattr(QDialog, "exec", lambda self: offen.append(self) or QDialog.DialogCode.Rejected)
        _choose_firma(eltern, FIRMEN, _beleg(1))
    offen[0].eltern = eltern                                 # sonst verschwindet der Dialog mit seinem Elternfenster
    return offen[0]


def _alle_fenster(tmp_path, monkeypatch) -> list:
    konten = [make_account(), make_account(account_id="b", email="zwei@example.com")]
    typen = load_config(tmp_path / "leer.json").belegtypen
    return [_setup(tmp_path), _wizard(tmp_path), _firma_assistent(tmp_path),
            AccountDialog(None, firmen=FIRMEN), ProfileDialog(konten, typen, None, firmen=FIRMEN),
            AbsenderDialog(konten), BelegtypDialog(typen[0]), FirmaDialog(FIRMEN[0], typen, konten, {}),
            StichwortDialog(m.LISTE_NIE, FIRMEN), DryRunDialog([_beleg(1)], load_config(tmp_path / "c.json")),
            SenderOverviewDialog(konten[0], ["Rechnung"], lambda _d: [], lambda p: p, run_async=False),
            ProfileTestDialog(make_profile(), lambda _d: [], run_async=False), _firma_auswahl(monkeypatch)]


def _felder(fenster) -> list:
    return [f for art in FELDER for f in fenster.findChildren(art)]


def _vorfahren(widget) -> list:
    kette = []
    while widget.parentWidget() is not None and not widget.isWindow():
        widget = widget.parentWidget()
        kette.append(widget)
    return kette


def _bereit(feld) -> None:
    """Verstellbar machen: frei, mindestens drei Einträge bzw. Luft nach oben und unten; nichts wird gespeichert."""
    feld.blockSignals(True)
    for widget in (feld, *_vorfahren(feld)):
        widget.setEnabled(True)
    if isinstance(feld, QComboBox):
        while feld.count() < 3:
            feld.addItem(f"Muster {feld.count()}")
        feld.setCurrentIndex(1)
    elif isinstance(feld, QDateEdit):
        feld.setDate(feld.minimumDate().addDays(20))
    else:
        feld.setValue(feld.minimum() + 5)


def test_wheel_never_changes_any_field_in_any_window(stil, tmp_path, monkeypatch):  # noqa: F811
    apply_style(stil, theme.HELL)
    gefunden = set()
    for fenster in _alle_fenster(tmp_path, monkeypatch):
        fenster.show()
        fenster.activateWindow()
        for feld in _felder(fenster):
            _bereit(feld)
            gefunden.add(feld.objectName())
            vorher = _wert(feld)
            for fokus in (False, True):
                feld.setFocus() if fokus else feld.clearFocus()
                for richtung in (-1, 1):
                    _zeigen(feld)                            # der letzte Schritt kann die Seite gerollt haben
                    _rad(feld, richtung)
                    assert _wert(feld) == vorher, (type(fenster).__name__, feld.objectName(), fokus, richtung)
        fenster.hide()
    # Jedes Feld, das der Quelltext anlegt, kam oben vor: ein neues Fenster muss in _alle_fenster ergänzt werden
    quelle = "\n".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "belegbot" / "ui").glob("*.py")))
    angelegt = len(re.findall(r"\bQ(?:ComboBox|(?:Double)?SpinBox|(?:Date|Time|DateTime)Edit)\(\)", quelle))
    zeitraum = {"sender_overview_days_spin", "profile_test_days_spin"}       # zwei Felder aus einer Zeile Quelltext
    assert "" not in gefunden and zeitraum <= gefunden
    assert angelegt >= 18 and len(gefunden) - 1 == angelegt, (angelegt, sorted(gefunden))


def test_new_fields_and_editors_in_tables_are_covered_too(stil):  # noqa: F811
    apply_style(stil, theme.HELL)
    tabelle = QTableWidget(40, 2)
    auswahl, zahl = QComboBox(), QSpinBox()
    auswahl.addItems(["a", "b", "c"])
    tabelle.setCellWidget(0, 0, auswahl)
    tabelle.setCellWidget(1, 0, zahl)
    eintrag = QTableWidgetItem()
    eintrag.setData(Qt.ItemDataRole.EditRole, 7)
    tabelle.setItem(2, 1, eintrag)
    tabelle.resize(400, 200)
    tabelle.show()

    def editor():
        tabelle.editItem(eintrag)
        return next(s for s in tabelle.findChildren(QSpinBox) if s is not zahl)
    for holen in (lambda: auswahl, lambda: zahl, editor):
        tabelle.verticalScrollBar().setValue(0)
        feld = holen()
        stil.processEvents()
        vorher = _wert(feld)
        _rad(feld)
        assert _wert(feld) == vorher and tabelle.verticalScrollBar().value() > 0


def test_page_scrolls_while_the_mouse_is_over_a_field(stil, tmp_path):  # noqa: F811
    """Die Seite rollt unter dem Feld weiter; gespeichert wird dabei nichts."""
    apply_style(stil, theme.HELL)
    setup = _setup(tmp_path)
    setup.resize(setup.minimumSize())
    setup.show()
    gespeichert = (tmp_path / "c.json").read_bytes()
    gerollt = set()
    for seite in range(setup.tabs.count()):
        setup.tabs.setCurrentIndex(seite)
        stil.processEvents()
        for feld in _felder(setup.tabs.currentWidget()):
            leiste = next(w for w in _vorfahren(feld) if isinstance(w, QScrollArea)).verticalScrollBar()
            assert leiste.maximum() > 0, feld.objectName()
            for fokus in (False, True):
                feld.setFocus() if fokus else feld.clearFocus()
                for richtung in (-1, 1):
                    _zeigen(feld)
                    leiste.setValue(min(max(leiste.value(), 1), leiste.maximum() - 1))     # Luft nach oben und unten
                    vorher = leiste.value()
                    _rad(feld, richtung)
                    assert (leiste.value() - vorher) * richtung < 0, (feld.objectName(), fokus, richtung)
            gerollt.add(feld.objectName())
    assert gerollt == {"farbschema_combo", "tray_minuten_combo", "task_hours_spin"}
    assert (tmp_path / "c.json").read_bytes() == gespeichert
    setup.close()


def test_open_list_still_scrolls_with_the_wheel(stil):  # noqa: F811
    apply_style(stil, theme.HELL)
    auswahl = QComboBox()
    auswahl.addItems([f"Eintrag {i}" for i in range(80)])
    auswahl.show()
    auswahl.showPopup()
    stil.processEvents()
    leiste = auswahl.view().verticalScrollBar()
    assert auswahl.view().isVisible() and leiste.maximum() > 0
    vorher = leiste.value()
    _rad(auswahl.view().viewport())
    assert leiste.value() > vorher and auswahl.currentIndex() == 0
    auswahl.hidePopup()


def test_keyboard_still_changes_values(stil):  # noqa: F811
    apply_style(stil, theme.HELL)
    fenster = QWidget()
    box = QVBoxLayout(fenster)
    auswahl, zahl, tag = QComboBox(), QSpinBox(), QDateEdit()
    auswahl.addItems(["Alpha", "Beta", "Gamma"])
    for feld in (auswahl, zahl, tag):
        box.addWidget(feld)
    fenster.show()
    fenster.activateWindow()
    for feld, taste in ((auswahl, Qt.Key.Key_Down), (zahl, Qt.Key.Key_Up), (tag, Qt.Key.Key_Up)):
        feld.setFocus()
        vorher = _wert(feld)
        QTest.keyClick(feld, taste)
        assert _wert(feld) != vorher
    QTest.keyClicks(auswahl, "G")
    assert auswahl.currentText() == "Gamma"
    zahl.selectAll()
    QTest.keyClicks(zahl, "42")
    assert zahl.value() == 42


def test_wheel_over_a_field_still_counts_as_input_for_the_15_minutes(stil, tmp_path):  # noqa: F811
    apply_style(stil, theme.HELL)
    setup = _setup(tmp_path)
    setup.show()
    for feld in (setup.cb_farbschema, setup.cb_minuten, setup.spin_hours):
        _zeigen(feld)
        setup.leerlauf.stop()
        _rad(feld)
        assert setup.leerlauf.isActive(), feld.objectName()
    setup.close()


# ---------- 2 Neueste Version beim Klick ----------
NEU = PAKET + b"neuere Fassung"


def _nachlegen(release, version: str) -> None:  # noqa: F811
    """Auf dem Muster-Server liegt jetzt ``version`` mit eigenem Installer."""
    release.antworten[f"/r/{version}.exe"] = NEU
    release.setzen(version=version, installer_url=f"{release.basis}/r/{version}.exe", groesse=len(NEU),
                   sha256=hashlib.sha256(NEU).hexdigest(), hinweis=f"Hinweis {version}.")


def _pfade(release) -> list:  # noqa: F811
    return [pfad for pfad, _kopf in release.abrufe]


@pytest.fixture
def klick(qapp, paths, release, temp, gestartet, monkeypatch):  # noqa: F811
    """Übersicht mit gemerktem Angebot 99.0.0. Aufruf = Klick; zurück kommen die Version aus der Rückfrage (None = keine)
    und der Text des Download-Fensters beim Öffnen und am Ende. Fehler schließt der Test, die Rückfrage verneint er."""
    win, _beendet = _fenster_mit_angebot(paths, release, monkeypatch)
    release.abrufe.clear()
    gefragt, texte = [], []
    monkeypatch.setattr(uu, "frage_installieren", lambda _p, angebot: gefragt.append(angebot.version))
    zeigen, fertig = uu.DownloadDialog.showEvent, uu.DownloadDialog._fertig

    def geoeffnet(dialog, event):
        texte.append(dialog.lbl_text.text())
        zeigen(dialog, event)

    def beendet(dialog, paket, fehler):
        fertig(dialog, paket, fehler)
        texte.append(dialog.lbl_text.text())
        if fehler is not None:
            dialog.reject()
    monkeypatch.setattr(uu.DownloadDialog, "showEvent", geoeffnet)
    monkeypatch.setattr(uu.DownloadDialog, "_fertig", beendet)

    def ausloesen():
        gefragt.clear()
        texte.clear()
        win.btn_update_laden.click()
        return (gefragt or [None])[0], list(texte)
    ausloesen.fenster = win
    return ausloesen


def _titel(win) -> str:
    return win.update_banner.findChild(QLabel, "mandant_update_titel").text()


def test_click_loads_the_version_published_since_the_hint(klick, release, temp):  # noqa: F811
    _nachlegen(release, "99.0.3")
    version, texte = klick()
    assert version == "99.0.3"
    assert texte == ["Die neueste Version wird gesucht …", "Version 99.0.3 wird heruntergeladen …"]
    assert _pfade(release) == ["/version.json", "/r/99.0.3.exe"]
    assert _titel(klick.fenster) == "Version 99.0.3 ist verfügbar"                        # Übersicht nachgezogen
    assert klick.fenster.update_version == "99.0.3" and update.sichtbares_angebot().version == "99.0.3"
    assert list(temp.iterdir()) == []                                                     # Rückfrage verneint


def test_same_version_is_loaded_as_before(klick, release):  # noqa: F811
    version, texte = klick()
    assert version == "99.0.0" and texte[-1] == "Version 99.0.0 wird heruntergeladen …"
    assert _pfade(release) == ["/version.json", "/r/BelegBot-Setup.exe"]
    assert _titel(klick.fenster) == "Version 99.0.0 ist verfügbar"


@pytest.mark.parametrize("alt", ["98.0.0", cfg.VERSION, "0.0.1"])
def test_older_result_never_downgrades(klick, release, alt):  # noqa: F811
    _nachlegen(release, alt)
    version, _texte = klick()
    assert version == "99.0.0" and _pfade(release) == ["/version.json", "/r/BelegBot-Setup.exe"]
    assert update.sichtbares_angebot().version == "99.0.0" and _titel(klick.fenster) == "Version 99.0.0 ist verfügbar"


def test_failed_search_uses_the_remembered_offer(klick, release):  # noqa: F811
    release.antworten["/version.json"] = 503
    version, _texte = klick()
    assert version == "99.0.0" and _pfade(release) == ["/version.json", "/r/BelegBot-Setup.exe"]
    release.antworten["/r/BelegBot-Setup.exe"] = 503                                      # Download geht auch nicht
    version, texte = klick()
    assert version is None and texte[-1] == uu.DOWNLOAD_FEHLER
    assert update.sichtbares_angebot().version == "99.0.0"


def test_bad_signature_loads_nothing(klick, release, temp, gestartet):  # noqa: F811
    release.antworten["/version.json"] = umschlag({**release.daten, "version": "99.0.9"}, FREMD)
    version, texte = klick()
    assert version is None and texte[-1] == update.UNTERSCHRIFT_UNGUELTIG
    assert _pfade(release) == ["/version.json"] and gestartet == [] and list(temp.iterdir()) == []


def test_changed_remembered_offer_stops_before_the_search(release):  # noqa: F811
    angebot = _anbieten(release)
    release.abrufe.clear()
    with pytest.raises(update.UnterschriftFehler):
        update.neuestes(replace(angebot, sha256="0" * 64))
    assert release.abrufe == []


def test_window_stays_usable_and_search_can_be_cancelled(qapp, release, temp):  # noqa: F811
    angebot = _anbieten(release)
    gefragt, weiter = threading.Event(), threading.Event()

    def haengt(_h):
        gefragt.set()
        weiter.wait(10)
        return None
    release.antworten["/version.json"] = haengt
    release.abrufe.clear()
    dialog = uu.DownloadDialog(angebot)
    dialog.show()
    _warten(gefragt.is_set)
    assert dialog.lbl_text.text() == "Die neueste Version wird gesucht …"
    assert dialog.balken.maximum() == 0 and dialog.btn_abbrechen.isEnabled()              # läuft, noch ohne Stand
    dialog.btn_abbrechen.click()
    assert not dialog.isVisible() and dialog.result() == QDialog.DialogCode.Rejected
    weiter.set()
    _warten(lambda: dialog.lader not in uu._laufend)
    assert _pfade(release) == ["/version.json"] and list(temp.iterdir()) == [] and dialog.paket is None


def test_run_that_starts_during_the_search_ends_only_the_search(release, monkeypatch):  # noqa: F811
    angebot = _anbieten(release)
    _nachlegen(release, "99.0.3")
    monkeypatch.setattr(betrieb, "lauf_aktiv", lambda: True)
    assert update.neuestes(angebot) == angebot


# ---------- 3 „Weiter“ ----------
def _wizards(tmp_path) -> list:
    _complete_config(tmp_path)
    secret_store.set_target_address(m.DEFAULT_FIRMA_ID, m.DEFAULT_BELEGTYP_ID, TARGET)
    wiz = _wizard(tmp_path)
    wiz.show_step(0)
    return [wiz, _firma_assistent(tmp_path)]


def _ausfuellen(wiz) -> None:
    """Was im Schritt für „Weiter“ fehlt, mit erfundenen Angaben eintragen."""
    if wiz.btn_next.isEnabled():
        return
    if wiz.name == "firma":
        wiz.inp_firma.setText("Muster B GmbH")
    elif wiz.name == "postfach":
        wiz.ck_mitbenutzen.setChecked(True)
        wiz.inp_alias.setText("rechnung@firma-b.example")
    elif wiz.name == "ziel":
        wiz.target_inputs[m.DEFAULT_BELEGTYP_ID].setText("b" + TARGET[1:])
    elif wiz.name == "probelauf":
        wiz._offen_lassen("Muster: Probelauf gelaufen")


def _blau(wiz, schema: str) -> None:
    QApplication.processEvents()
    knopf, wo = wiz.btn_next, (type(wiz).__name__, wiz.name)
    assert knopf.isDefault(), wo                            # auch gesperrt bleibt er Standardknopf
    if knopf.isEnabled():
        farbe = knopf.grab().toImage().pixelColor(12, knopf.height() // 2).name()
        assert farbe == theme.THEMES[schema]["akzent"].lower(), wo


@pytest.mark.parametrize("schema", [theme.HELL, theme.DUNKEL])
@pytest.mark.parametrize("nr", [0, 1])
def test_next_stays_blue_and_default_in_every_step(stil, tmp_path, schema, nr):  # noqa: F811
    apply_style(stil, schema)
    wiz = _wizards(tmp_path)[nr]
    wiz.show()
    wiz.activateWindow()
    for _runde in range(2):
        while wiz.index < len(wiz.schritte) - 1:
            _blau(wiz, schema)
            _ausfuellen(wiz)
            _blau(wiz, schema)
            vorher = wiz.index
            QTest.mouseClick(wiz.btn_next, Qt.MouseButton.LeftButton)
            assert wiz.index == vorher + 1, wiz.name
        _blau(wiz, schema)
        while wiz.index > 0:
            QTest.mouseClick(wiz.btn_back, Qt.MouseButton.LeftButton)
            _blau(wiz, schema)
    wiz.close()


@pytest.mark.parametrize("nr", [0, 1])
def test_enter_goes_on_in_every_step(stil, tmp_path, nr):  # noqa: F811
    wiz = _wizards(tmp_path)[nr]
    wiz.show()
    wiz.activateWindow()
    stil.processEvents()                                            # erst im aktiven Fenster zeigte sich der Fehler
    _ausfuellen(wiz)
    QTest.mouseClick(wiz.btn_next, Qt.MouseButton.LeftButton)       # danach war „Weiter“ nicht mehr Standardknopf
    while wiz.index < len(wiz.schritte) - 1:
        _ausfuellen(wiz)
        vorher = wiz.index
        QTest.keyClick(wiz.focusWidget(), Qt.Key.Key_Return)
        assert wiz.index == vorher + 1, wiz.name
    QTest.keyClick(wiz.focusWidget(), Qt.Key.Key_Return)
    assert wiz.result() == QDialog.DialogCode.Accepted


# ---------- 4 bis 6 Texte ----------
def _text(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def test_privacy_notice_names_guide_and_search_on_click():
    punkt, = (z for z in _text("DATENSCHUTZ.md").splitlines() if z.startswith("- **GitHub:**"))
    assert ("Die Anleitung mit Bildern liegt bei GitHub (GitHub Pages). Wenn Sie sie im Browser öffnen, sieht GitHub "
            "Ihre IP-Adresse.") in punkt
    assert ("Klicken Sie auf „Herunterladen und installieren“, fragt BelegBot noch einmal nach und lädt dann die neueste "
            "Version von dort.") in punkt
    assert "Ein Update lädt BelegBot erst nach Ihrem Klick von dort." not in punkt


def test_news_for_0_20_2():
    eintrag = next(e for e in neuerungen.laden() if e.version == "0.20.2")
    assert list(eintrag.saetze) == [
        "Beim Scrollen verstellt das Mausrad keine Einstellungen mehr.",
        "Beim Aktualisieren lädt BelegBot jetzt immer gleich die neueste Version.",
        "Im Einrichtungs-Assistenten ist der Knopf „Weiter“ jetzt immer deutlich zu sehen."]


def test_changelog_counts_the_pictures_of_the_start_page_correctly():
    alt = _text("CHANGELOG.md").partition("\n## 0.20.1 ")[2].partition("\n## ")[0]
    assert "zwei Bilder der Startseite" not in alt and "ein Bild der Startseite" in alt


def test_version():
    assert cfg.VERSION == "0.20.2"
    assert 'version = "0.20.2"' in _text("pyproject.toml")
    assert "Stand 0.20.2" in _text("docs/TECHNIK.md") and "(Version 0.20.2)" in _text("DATENSCHUTZ.md")
    assert neuerungen.laden()[0].version == "0.20.2" and "\n## 0.20.2 – " in _text("CHANGELOG.md")
