"""Assistent „Weitere Firma hinzufügen“ (Stufe 2e-4): dieselben Seiten und Prüfungen wie der Haupt-Assistent.

Schritte: Firma, Postfach, Zieladressen, Vorlagen, Probelauf nur für diese Firma, Zusammenfassung. Bis zum
bestätigten Probelauf bleibt alles im Speicher (Einstellungen und Geheimnisse); Abbrechen legt nichts an.
Erst mit dem bestätigten Probelauf wird die Firma gespeichert und darf danach auch im Hintergrund senden.
"""

from __future__ import annotations

import uuid
from typing import Dict, List, Optional, Tuple

from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QLineEdit, QWidget

from belegbot import config as cfg
from belegbot import models as m
from belegbot import secret_store
from belegbot.belegtyp import is_valid_target
from belegbot.ui.assistent import EinrichtungsAssistent, ziel_zeilen
from belegbot.ui.widgets import describe

FIRMA_SCHRITTE = ["firma", "postfach", "ziel", "absender", "probelauf", "fertig"]
MITBENUTZEN_HINWEIS = ("Rechnungen an diese Empfängeradresse gehen an die neue Firma. Alle anderen Mails des "
                       "Postfachs bleiben bei ihrer bisherigen Firma.")


class _Vorgemerkt:
    """Geheimnisse der neuen Firma bis zum bestätigten Probelauf nur im Speicher, sonst wie gespeichert."""

    def __init__(self, base):
        self.base = base
        self.passwords: Dict[str, str] = {}
        self.targets: Dict[Tuple[str, str], str] = {}
        self.erechnung: Dict[str, str] = {}

    def password(self, account_id: str) -> Optional[str]:
        return self.passwords.get(account_id) or self.base.password(account_id)

    def target_address(self, firma_id: str, belegtyp_id: str) -> Optional[str]:
        return self.targets.get((firma_id, belegtyp_id)) or self.base.target_address(firma_id, belegtyp_id)

    def erechnung_address(self, firma_id: str) -> Optional[str]:
        return self.erechnung.get(firma_id) or self.base.erechnung_address(firma_id)


class FirmaAssistent(EinrichtungsAssistent):
    schritte = FIRMA_SCHRITTE
    nav_titel = "WEITERE FIRMA"
    firma_hinweis = "Am besten so, wie der Bestand in DATEV Unternehmen online heißt."

    # ---------- Vorbereitung ----------
    def _vorbereiten(self) -> None:
        self.neue_firma = m.Firma(id=uuid.uuid4().hex[:12], name="", probelauf_offen=True)
        self.conf.firmen.append(self.neue_firma)
        self.secrets = _Vorgemerkt(self.secrets)
        self.angelegt = False
        inner = self.context_factory

        def factory(log, should_stop):
            ctx = inner(log, should_stop)
            ctx.conf, ctx.secrets, ctx.only_firma = self.conf, self.secrets, self.neue_firma.id
            return ctx
        self.context_factory = factory

    @property
    def firma(self) -> m.Firma:
        return self.neue_firma

    def _start_index(self) -> int:
        describe(self, "Weitere Firma hinzufügen", "Name, Postfach, Zieladressen, Vorlagen und Probelauf für die "
                                                   "neue Firma. Abbrechen legt nichts an.")
        return 0

    def _erledigt(self) -> dict:
        return {}                               # Schrittliste: nur zurück, nichts gilt vorab als erledigt

    def _fenstertitel(self, index: int, titel: str) -> str:
        return f"{cfg.APP_NAME} – Weitere Firma, Schritt {index + 1} von {len(self.schritte)}: {titel}"

    def save(self) -> None:
        if self.angelegt:                       # vorher bleibt alles im Speicher
            super().save()

    def _record(self, belege: List[m.Beleg]) -> None:
        """Der Probelauf einer einzelnen Firma überschreibt nicht den Zustand der Übersicht."""

    def _store_password(self, account_id: str, password: str) -> bool:
        self.secrets.passwords[account_id] = password
        return True

    def _store_target(self, firma_id: str, belegtyp_id: str, address: str) -> bool:
        self.secrets.targets[(firma_id, belegtyp_id)] = address.strip()
        return True

    def _store_erechnung(self, firma_id: str, address: str) -> bool:
        self.secrets.erechnung[firma_id] = address.strip()
        return True

    def anlegen(self) -> bool:
        """Probelauf bestätigt: Geheimnisse und Einstellungen speichern; erst jetzt gibt es die Firma."""
        if self.angelegt:
            return True
        ok = all(secret_store.set_password(a, p) for a, p in self.secrets.passwords.items())
        ok = ok and all(secret_store.set_target_address(f, b, v) for (f, b), v in self.secrets.targets.items())
        ok = ok and all(secret_store.set_erechnung_address(f, v) for f, v in self.secrets.erechnung.items())
        if not ok:
            self.lbl_probelauf.setText("✗ Zugangsdaten oder Zieladressen konnten nicht im "
                                       "Anmeldeinformationsspeicher abgelegt werden. Die Firma wurde nicht angelegt.")
            return False
        self.neue_firma.probelauf_offen = False
        self.angelegt = True
        self.save()
        return True

    # ---------- Postfach: neu oder vorhandenes mit eigener Empfängeradresse ----------
    def _page_postfach(self, box) -> None:
        super()._page_postfach(box)
        self.ck_betrieblich.setVisible(not self.conf.settings.postfach_betrieblich)    # schon gesetzt: nur der Warnkasten
        self.ck_mitbenutzen = describe(QCheckBox("Ein &vorhandenes Postfach mitbenutzen"),
                                       "Ein vorhandenes Postfach mitbenutzen", MITBENUTZEN_HINWEIS,
                                       object_name="firma_mitbenutzen_checkbox")
        self.box_mitbenutzen = QWidget()
        form = QFormLayout(self.box_mitbenutzen)
        form.setContentsMargins(0, 0, 0, 0)
        self.cb_postfach = self._field(form, "&Postfach:", QComboBox(), "Vorhandenes Postfach",
                                       "firma_postfach_combo")
        for account in self.conf.accounts:
            self.cb_postfach.addItem(account.email or account.name, account.id)
        self.inp_alias = self._field(form, "Empfängeradresse dieser &Firma:", QLineEdit(),
                                     "Empfängeradresse dieser Firma", "firma_alias_input", MITBENUTZEN_HINWEIS)
        self.inp_alias.setPlaceholderText("z. B. rechnung@firma-b.example")
        box.addWidget(self.ck_mitbenutzen)
        box.addWidget(self.box_mitbenutzen)
        self.lbl_mitbenutzen = self._text(box, "", "firma_mitbenutzen_label", hint=True)
        self.ck_mitbenutzen.toggled.connect(lambda _on: self._mitbenutzen_changed())
        self.inp_alias.textChanged.connect(lambda _t: self._mitbenutzen_changed())
        self.cb_postfach.currentIndexChanged.connect(lambda _i: self._mitbenutzen_changed())
        self.ck_mitbenutzen.setVisible(bool(self.conf.accounts))
        self._mitbenutzen_changed()

    def _mitbenutzen_problem(self) -> str:
        alias = self.inp_alias.text().strip().lower()
        if not alias:
            return "Bitte die Empfängeradresse dieser Firma eintragen."
        if not is_valid_target(alias):
            return "Das ist keine gültige Mailadresse."
        account = self.conf.account(self.cb_postfach.currentData() or "")
        if account and alias in {a.strip().lower() for a in account.empfaenger_firmen}:
            return "Diese Empfängeradresse ist schon einer Firma zugeordnet."
        return ""

    def _mitbenutzen_changed(self) -> None:
        on = self.ck_mitbenutzen.isChecked()
        for widget in (self.ck_betrieblich, self.inp_email, self.inp_pass, self.btn_test, self.btn_manual):
            widget.setEnabled(not on)
        self.box_mitbenutzen.setVisible(on)
        problem = self._mitbenutzen_problem() if on else ""
        self.lbl_mitbenutzen.setText((MITBENUTZEN_HINWEIS + (f"\n✗ {problem}" if problem else "")) if on else "")
        if hasattr(self, "btn_next"):
            self.update_buttons()

    def _gespeichertes_postfach(self) -> Optional[m.MailAccount]:
        return self._postfach_der_firma()

    def _enter_postfach(self) -> None:
        super()._enter_postfach()
        gespeichert = self._postfach_gespeichert()
        self.ck_mitbenutzen.setVisible(bool(self.conf.accounts) and not gespeichert)
        self.box_mitbenutzen.setVisible(self.ck_mitbenutzen.isChecked() and not gespeichert)
        self.lbl_mitbenutzen.setVisible(not gespeichert)

    def _can_postfach(self) -> bool:
        if self._postfach_gespeichert():
            return True
        if self.ck_mitbenutzen.isChecked():
            return not self._mitbenutzen_problem()
        return super()._can_postfach()

    def _grund_postfach(self) -> str:
        return self._mitbenutzen_problem() if self.ck_mitbenutzen.isChecked() else super()._grund_postfach()

    def _leave_postfach(self) -> bool:
        if self._postfach_gespeichert():
            return True
        if not self.ck_mitbenutzen.isChecked():
            email = self.inp_email.text().strip().lower()
            if any(a.email.strip().lower() == email for a in self.conf.accounts):   # nie zweimal anlegen
                self.lbl_test.setText("✗ Dieses Postfach ist schon eingerichtet. Bitte „Ein vorhandenes Postfach "
                                      "mitbenutzen“ wählen und die Empfängeradresse dieser Firma eintragen.")
                return False
            return super()._leave_postfach()
        account = self.conf.account(self.cb_postfach.currentData())
        account.empfaenger_firmen = {**account.empfaenger_firmen,
                                     self.inp_alias.text().strip().lower(): self.neue_firma.id}
        return True

    def _postfach_der_firma(self) -> Optional[m.MailAccount]:
        return next((a for a in self.conf.accounts if a.firma_id == self.neue_firma.id
                     or self.neue_firma.id in a.empfaenger_firmen.values()), None)

    # ---------- Vorlagen: gelten für die neue Firma, bestehende Postfächer bleiben unverändert ----------
    def _enter_absender(self) -> None:
        self.btn_overview.hide()
        self.ck_vorlagen.setChecked(not self.neue_firma.vorlagen_aus)
        self.lbl_absender.setText("Weitere Absender können Sie später unter Einstellungen → Absender anlernen.")

    def _leave_absender(self) -> bool:
        self.neue_firma.vorlagen_aus = [] if self.ck_vorlagen.isChecked() else [v.id for v in self.library.vorlagen]
        return True

    # ---------- Probelauf nur für diese Firma: erst der Abschluss legt die Firma an ----------
    ABSCHLUSS = "Die Firma ist angelegt."

    def _bestaetigt(self) -> bool:
        return self.angelegt

    def _abschliessen(self) -> bool:
        return self.anlegen()

    # ---------- Zusammenfassung ----------
    def _page_fertig(self, box) -> None:
        self._text(box, "Die neue Firma ist angelegt.")
        self.lbl_summary = describe(self._text(box, ""), "Zusammenfassung", object_name="assistent_summary_label")
        self._text(box, "Mit „Fertig“ kehren Sie zur Übersicht zurück. Alles lässt sich später unter Einstellungen "
                        "→ Firmen ändern.", hint=True)

    def _enter_fertig(self) -> None:
        account = self._postfach_der_firma()
        alias = next((a for a, f in account.empfaenger_firmen.items() if f == self.neue_firma.id), "") \
            if account else ""
        lines = [f"Firma: {self.neue_firma.name}",
                 f"Postfach: {account.email if account else '–'}" + (f" (Empfängeradresse {alias})" if alias else ""),
                 *ziel_zeilen(self.conf, self.secrets, self.neue_firma.id),
                 *(["E-Rechnungspostfach: an"] if self.neue_firma.erechnung_aktiv else []),
                 f"Vorlagen: {'an' if not self.neue_firma.vorlagen_aus else 'aus'}",
                 f"Probelauf: {'bestätigt' if self.angelegt else 'offen'}"]
        self.lbl_summary.setText("\n".join(lines))
        self.lbl_summary.setAccessibleDescription(". ".join(lines))
