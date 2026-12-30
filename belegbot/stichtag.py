"""Stichtag je Firma (Stufe 2h): Mails, die vor dem Stichtag (00:00 Uhr Ortszeit) eingegangen sind, sendet
BelegBot nie, zeigt sie nicht im Probelauf und führt sie nicht als Vorschlag.

Eingang = IMAP INTERNALDATE (Datum, ab dem der Server die Mail führt); fehlt es, das Datum im Mail-Kopf.
Ohne lesbares Datum gilt die Mail als zu alt (lieber nicht senden als doppelt in DATEV).
"""

from __future__ import annotations

import email.utils
import imaplib
import time
from datetime import date, datetime, timedelta
from typing import Iterable, List, Optional

from belegbot import models as m

FORMAT = "%Y-%m-%d"


class Rohmail(bytes):
    """Rohmail aus dem IMAP-Abruf mit dem Eingangsdatum des Servers (``eingang``, Ortszeit ohne Zeitzone)."""

    eingang: Optional[datetime] = None


def rohmail(raw: bytes, eingang: Optional[datetime]) -> Rohmail:
    mail = Rohmail(raw)
    mail.eingang = eingang
    return mail


def internaldate(meta) -> Optional[datetime]:
    """INTERNALDATE aus der FETCH-Antwortzeile → Ortszeit ohne Zeitzone; None, wenn nicht enthalten."""
    if isinstance(meta, str):
        meta = meta.encode("ascii", "ignore")
    if not isinstance(meta, (bytes, bytearray)):
        return None
    parsed = imaplib.Internaldate2tuple(bytes(meta))
    return datetime.fromtimestamp(time.mktime(parsed)) if parsed else None


def kopfdatum(date_header: str) -> Optional[datetime]:
    try:
        value = email.utils.parsedate_to_datetime(str(date_header or ""))
        return value.astimezone().replace(tzinfo=None) if value.tzinfo else value
    except (TypeError, ValueError, IndexError, AttributeError, OverflowError, OSError):     # auch Jahr 1 oder 9999
        return None


def kopfdatum_aus_tag(text: str) -> Optional[datetime]:
    """JJJJ-MM-TT (Kopfzeilen-Übersicht ohne INTERNALDATE) → Tagesbeginn."""
    tag = lesen(text)
    return datetime.combine(tag, datetime.min.time()) if tag else None


def eingang(raw: bytes, date_header: str) -> Optional[datetime]:
    return getattr(raw, "eingang", None) or kopfdatum(date_header)


def lesen(text: str) -> Optional[date]:
    try:
        return datetime.strptime(text or "", FORMAT).date()
    except ValueError:
        return None


def anzeigen(text: str) -> str:
    """JJJJ-MM-TT → TT.MM.JJJJ (für Texte)."""
    tag = lesen(text)
    return tag.strftime("%d.%m.%Y") if tag else ""


def vor_stichtag(zeit: Optional[datetime], stichtag: Optional[date]) -> bool:
    """True = nicht senden. Maßgeblich ist 00:00 Uhr Ortszeit am Stichtag."""
    if stichtag is None:
        return False
    return zeit is None or zeit < datetime.combine(stichtag, datetime.min.time())


def von_firma(conf: m.Config, firma_id: str, heute: Optional[date] = None) -> date:
    """Stichtag einer Firma; ohne Eintrag (nur vor der ersten Einrichtung) „ab heute“."""
    firma = conf.firma(firma_id) if firma_id else None
    return (lesen(firma.stichtag) if firma else None) or (heute or date.today())


def fuer_unklar(conf: m.Config, heute: Optional[date] = None) -> date:
    """Mail ohne eindeutige Firma: der späteste Stichtag aller Firmen (nie zu früh senden)."""
    return max((von_firma(conf, f.id, heute) for f in conf.firmen), default=heute or date.today())


def fuer_postfach(conf: m.Config, account: m.MailAccount, heute: Optional[date] = None) -> date:
    """Frühester Stichtag der Firmen, deren Mails im Postfach liegen können (Suchbeginn)."""
    ids = {account.firma_id} | set(account.empfaenger_firmen.values())
    ids = {i for i in ids if i and conf.firma(i)} or {f.id for f in conf.firmen}
    return min((von_firma(conf, i, heute) for i in ids), default=heute or date.today())


def suchbeginn(settings: m.AppSettings, stichtag: Optional[date], heute: Optional[date] = None) -> Optional[date]:
    """SINCE = max(Stichtag, heute − Suchfenster); ``date_from`` ersetzt wie bisher das Suchfenster."""
    heute = heute or date.today()
    fenster = lesen(settings.date_from)
    if fenster is None and settings.date_filter_months > 0:
        fenster = heute - timedelta(days=settings.date_filter_months * 30)
    kandidaten = [d for d in (fenster, stichtag) if d is not None]
    return max(kandidaten) if kandidaten else None


def such_settings(settings: m.AppSettings, stichtag: Optional[date], heute: Optional[date] = None) -> m.AppSettings:
    """Kopie der Einstellungen mit dem Suchbeginn als ``date_from`` (IMAP SINCE, tagesgenau)."""
    beginn = suchbeginn(settings, stichtag, heute)
    if beginn is None:
        return settings
    kopie = m.AppSettings.from_dict(settings.to_dict())
    kopie.date_from = beginn.strftime(FORMAT)
    return kopie


# ---------- Auswahl im Assistenten ----------
AB_HEUTE, AB_MONAT, AB_VORMONAT, AB_DATUM = "heute", "monat", "vormonat", "datum"
OPTIONEN = [
    (AB_HEUTE, "Ab &heute"),
    (AB_MONAT, "Ab Anfang &dieses Monats"),
    (AB_VORMONAT, "Ab Anfang des &vorigen Monats"),
    (AB_DATUM, "Ab &Datum …"),
]
FRAGE = "Ab wann sollen Rechnungen gesendet werden?"
ERKLAERUNG = ("Ältere Rechnungen sendet BelegBot nicht – auch nicht später. So entstehen in DATEV keine doppelten "
              "Belege, wenn Sie ältere Rechnungen schon selbst hochgeladen haben.")


def frueheste(heute: Optional[date] = None) -> date:
    """Höchstens 12 Monate zurück (gleicher Tag; am 29.02. der 28.02.)."""
    heute = heute or date.today()
    try:
        return heute.replace(year=heute.year - 1)
    except ValueError:
        return heute.replace(year=heute.year - 1, day=28)


def aus_option(option: str, heute: Optional[date] = None, datum: Optional[date] = None) -> date:
    heute = heute or date.today()
    if option == AB_MONAT:
        return heute.replace(day=1)
    if option == AB_VORMONAT:
        return (heute.replace(day=1) - timedelta(days=1)).replace(day=1)
    if option == AB_DATUM and datum is not None:
        return min(max(datum, frueheste(heute)), heute)
    return heute


def option_fuer(stichtag: Optional[date], heute: Optional[date] = None) -> str:
    heute = heute or date.today()
    if stichtag is None or stichtag == heute:
        return AB_HEUTE
    for option in (AB_MONAT, AB_VORMONAT):
        if aus_option(option, heute) == stichtag:
            return option
    return AB_DATUM


# ---------- Umstellung bestehender Installationen ----------
def ergaenzen(conf: m.Config, eintraege: Iterable, heute: Optional[date] = None) -> List[str]:
    """Firmen ohne Stichtag: erster gesendeter Beleg laut Versandprotokoll, sonst heute. Liefert die Firmen-IDs.

    Nichts wird dadurch rückwirkend gesendet: Der Stichtag liegt nie vor dem ersten Versand der Firma.
    """
    heute = heute or date.today()
    offen = [f for f in conf.firmen if not lesen(f.stichtag)]
    if not offen:
        return []
    gesendet = [e for e in eintraege if getattr(e, "status", "") == "gesendet" and lesen((e.finished or "")[:10])]
    einzige = len(conf.firmen) == 1
    for firma in offen:
        tage = [lesen(e.finished[:10]) for e in gesendet if e.firma_id == firma.id or (einzige and not e.firma_id)]
        firma.stichtag = min(min(tage), heute).strftime(FORMAT) if tage else heute.strftime(FORMAT)
    return [f.id for f in offen]


# ---------- Texte ----------
def hinweis_probelauf(conf: m.Config, firma_ids: Iterable[str] = (), heute: Optional[date] = None) -> str:
    """Hinweiszeile oben in der Probelauf-Vorschau; bei verschiedenen Stichtagen je Firma mit Namen."""
    ids = [i for i in dict.fromkeys(firma_ids) if i and conf.firma(i)] or [f.id for f in conf.firmen]
    tage = {i: von_firma(conf, i, heute) for i in ids}
    if len(set(tage.values())) == 1:
        ab = next(iter(tage.values())).strftime("%d.%m.%Y")
    else:
        ab = ", ".join(f"{tag:%d.%m.%Y} ({conf.firma(i).name})" for i, tag in sorted(tage.items(), key=lambda x: x[1]))
    return f"Gezeigt werden Rechnungen ab dem {ab}. Rechnungen, die schon in DATEV sind, bitte abwählen."


def kachel_text(firma: m.Firma) -> str:
    """Detailzeile der Firmenkachel, solange in diesem Monat noch nichts gesendet wurde."""
    ab = anzeigen(firma.stichtag)
    return f"sendet Rechnungen ab {ab}" if ab else ""


def rueckfrage_vorverlegen(neu: date) -> str:
    return (f"Rechnungen ab dem {neu:%d.%m.%Y} können dann gesendet werden, auch wenn sie schon in DATEV sind. "
            "Fortfahren?")
