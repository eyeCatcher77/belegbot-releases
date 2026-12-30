"""IMAP-Abruf, nur lesend: ``select(readonly=True)`` und ``BODY.PEEK[]`` (setzt kein \\Seen)."""

from __future__ import annotations

import imaplib
import logging
import re
from datetime import datetime, timedelta
from typing import Callable, Iterator, List, Optional, Sequence, Tuple

from belegbot.models import AppSettings, InvoiceProfile, MailAccount
from belegbot.stichtag import internaldate, rohmail
from belegbot.tls import create_context
from belegbot.util import format_imap_date

logger = logging.getLogger(__name__)

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
LogFn = Callable[[str], None]
OR_GRUPPE = 10                          # höchstens so viele Betreffwörter in einer Suche


def quote_imap_string(value: str) -> str:
    escaped = (value or "").replace("\\", "\\\\").replace('"', '\\"').strip()
    return f'"{escaped}"'


def imap_filter_values(profile: InvoiceProfile) -> Tuple[List[str], List[str]]:
    senders = [s.strip().replace('"', '') for s in (profile.sender_filter or "").split(",") if s.strip()]
    subjects = [s.strip().replace('"', '') for s in (profile.subject_filter or "").split(",") if s.strip()]
    return senders, subjects


def imap_date_args(settings: AppSettings, now: Optional[datetime] = None) -> List[str]:
    args: List[str] = []
    if settings.date_from:
        try:
            args.extend(["SINCE", format_imap_date(datetime.strptime(settings.date_from, "%Y-%m-%d"))])
        except ValueError:
            pass
    if settings.date_to:
        try:
            to_date = datetime.strptime(settings.date_to, "%Y-%m-%d") + timedelta(days=1)
            args.extend(["BEFORE", format_imap_date(to_date)])
        except ValueError:
            pass
    if not args and settings.date_filter_months > 0:
        since = (now or datetime.now()) - timedelta(days=settings.date_filter_months * 30)
        args.extend(["SINCE", format_imap_date(since)])
    return args


def build_imap_search_args(profile: InvoiceProfile, settings: AppSettings) -> List[str]:
    """IMAP-Suchargumente; mehrere Werte je Feld mit OR verknüpft."""
    args = imap_date_args(settings)
    senders, subjects = imap_filter_values(profile)
    for key, values in (("FROM", senders), ("SUBJECT", subjects)):
        for i, value in enumerate(values):
            if i < len(values) - 1:
                args.append("OR")
            args.extend([key, quote_imap_string(value)])
    return args or ["ALL"]


def uid_search_profile(mail, profile: InvoiceProfile, settings: AppSettings):
    """UID SEARCH, auch mit Umlauten.

    Mit UTF8=ACCEPT gehen die Werte direkt; sonst je Wert eine Suche mit CHARSET UTF-8 und
    Literal, innerhalb einer Gruppe vereinigt (OR), zwischen Absender und Betreff geschnitten (AND).
    Viele Betreffwörter (Vorschläge in 14 Sprachen, 2p) gehen in Gruppen zu ``OR_GRUPPE`` statt als eine tief
    verschachtelte OR-Kette.
    """
    senders, subjects = imap_filter_values(profile)
    utf8 = getattr(mail, "utf8_enabled", False)
    args = build_imap_search_args(profile, settings)
    if len(subjects) <= OR_GRUPPE and (utf8 or all(arg.isascii() for arg in args)):
        return mail.uid("search", None, *args)
    date_args = imap_date_args(settings)

    def gruppen(values):
        direkt = [v for v in values if utf8 or v.isascii()]
        return ([direkt[i:i + OR_GRUPPE] for i in range(0, len(direkt), OR_GRUPPE)]
                + [[v] for v in values if v not in direkt])

    def search_group(key, values):
        if utf8 or values[0].isascii():
            oder = [a for v in values[:-1] for a in ("OR", key, quote_imap_string(v))]
            return mail.uid("search", None, *date_args, *oder, key, quote_imap_string(values[-1]))
        mail.literal = values[0].encode("utf-8")
        return mail.uid("search", "CHARSET", "UTF-8", *date_args, key)

    matched = None
    for key, values in (("FROM", senders), ("SUBJECT", subjects)):
        if not values:
            continue
        union = set()
        for gruppe in gruppen(values):
            typ, data = search_group(key, gruppe)
            if typ != "OK":
                return typ, data
            union |= set((data[0] or b"").split()) if data else set()
        matched = union if matched is None else matched & union
    return "OK", [b" ".join(sorted(matched or set(), key=int))]


_LIST_RE = re.compile(r'^\((?P<flags>[^)]*)\)\s+(?:"(?:[^"\\]|\\.)*"|NIL)\s+(?P<name>.+)$', re.IGNORECASE)


def parse_list_line(folder_info) -> Optional[Tuple[str, str]]:
    """LIST-Antwort (RFC 3501) → (Kennzeichen, Ordnername); None, wenn unlesbar."""
    try:
        text = folder_info.decode("utf-8") if isinstance(folder_info, bytes) else str(folder_info)
    except UnicodeDecodeError:
        return None
    match = _LIST_RE.match(text.strip())
    if not match:
        return None
    name = match.group("name").strip()
    if len(name) >= 2 and name[0] == name[-1] == '"':
        name = name[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return match.group("flags").lower(), name


def get_imap_folders(mail, host: str, include_trash: bool = False, log: LogFn = logger.info) -> List[str]:
    """Relevante Ordner (ohne Spam, Entwürfe, Gesendet; Papierkorb optional), höchstens 5."""
    try:
        _, folder_list = mail.list()
    except Exception as exc:  # noqa: BLE001 – Server liefern sehr verschiedene Fehler
        log(f"Ordnerliste nicht lesbar: {exc}")
        return ["INBOX"]
    skip_names = ["spam", "junk", "drafts", "entwürfe", "sent", "gesendet"]
    skip_flags = ["\\noselect", "\\junk", "\\drafts", "\\sent"]
    if not include_trash:
        skip_names += ["trash", "papierkorb", "deleted", "gelöscht"]
        skip_flags += ["\\trash"]
    entries = [e for e in (parse_list_line(f) for f in folder_list or [] if f) if e]
    if "gmail" in host.lower():
        for flags, name in entries:
            if "\\all" in flags or any(k in name for k in ("All Mail", "Alle Nachrichten", "Alle Mails")):
                return [name]
    folders = [name for flags, name in entries
               if not any(f in flags for f in skip_flags) and not any(s in name.lower() for s in skip_names)]
    return (folders or ["INBOX"])[:5]


def connect_imap(account: MailAccount, password: str, timeout: float = 30.0):
    """IMAP-Verbindung: Port 993 = SSL, sonst STARTTLS; unverschlüsselt nur auf 127.0.0.1."""
    from belegbot.mail.autodetect import OUTLOOK_HINWEIS, NichtUnterstuetzt, ist_outlook
    if ist_outlook(account):                 # Outlook.com/Microsoft 365: kein Anmeldeversuch (2k)
        raise NichtUnterstuetzt(OUTLOOK_HINWEIS)
    host, port = account.imap_host, int(account.imap_port)
    if port == 993:
        mail = imaplib.IMAP4_SSL(host, port, ssl_context=create_context(), timeout=timeout)
    else:
        mail = imaplib.IMAP4(host, port, timeout=timeout)
        if host not in LOOPBACK_HOSTS:
            mail.starttls(ssl_context=create_context())
    try:
        mail.login(account.login, password)
    except Exception:
        try:
            mail.shutdown()
        except Exception:  # noqa: BLE001 – der Anmeldefehler folgt mit raise  # nosec B110
            pass
        raise
    if "ENABLE" in getattr(mail, "capabilities", ()):
        try:
            mail.enable("UTF8=ACCEPT")
        except (imaplib.IMAP4.error, OSError):
            pass
    return mail


def _select_arg(folder: str) -> str:
    return f'"{folder}"' if (" " in folder and not folder.startswith('"')) else folder


def _raw_from_fetch(msg_data) -> Optional[bytes]:
    """Rohmail; mit INTERNALDATE in der Antwortzeile als ``Rohmail`` mit Eingangsdatum (Stichtag)."""
    for item in msg_data or []:
        if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], (bytes, bytearray)):
            return rohmail(bytes(item[1]), internaldate(item[0]))
    return None


HEADER_FIELDS = ("(INTERNALDATE BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID AUTHENTICATION-RESULTS "
                 "REPLY-TO RETURN-PATH SENDER TO CC DKIM-SIGNATURE)])")
BODY_FIELDS = "(INTERNALDATE BODY.PEEK[])"
SIZE_FIELDS = "(RFC822.SIZE)"
MAX_MAIL_BYTES = 60 * 1024 * 1024          # größere Mails werden nicht geladen (DATEV nimmt höchstens 20 MB)


def _zu_gross(mail, uids: Sequence[bytes]) -> set:
    """UIDs über MAX_MAIL_BYTES laut RFC822.SIZE. Nennt der Server keine Größe, wird die Mail geladen."""
    gross = set()
    for start in range(0, len(uids), 200):
        typ, data = mail.uid("fetch", b",".join(uids[start:start + 200]).decode(), SIZE_FIELDS)
        for item in (data or []) if typ == "OK" else []:
            zeile = item[0] if isinstance(item, tuple) else item
            if not isinstance(zeile, (bytes, bytearray)):
                continue
            uid, groesse = re.search(rb"\bUID (\d+)", zeile), re.search(rb"RFC822\.SIZE (\d+)", zeile)
            if uid and groesse and int(groesse.group(1)) > MAX_MAIL_BYTES:
                gross.add(uid.group(1))
    return gross


def settings_for_days(days: int, today: Optional[datetime] = None) -> AppSettings:
    """Suchzeitraum „letzte N Tage“ (Absender-Übersicht, Profil testen)."""
    since = (today or datetime.now()) - timedelta(days=max(1, int(days)))
    return AppSettings(date_from=since.strftime("%Y-%m-%d"), date_filter_months=0)


def _headers_from_fetch(msg_data) -> List[bytes]:
    return [rohmail(bytes(item[1]), internaldate(item[0])) for item in msg_data or []
            if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], (bytes, bytearray))]


def fetch_headers(
    account: MailAccount,
    password: str,
    settings: AppSettings,
    profile: Optional[InvoiceProfile] = None,
    limit: int = 2000,
    log: LogFn = logger.info,
    should_stop: Callable[[], bool] = lambda: False,
    connect: Callable = connect_imap,
) -> list:
    """Nur Kopfzeilen (Absender, Betreff, Datum, Message-ID, Angaben für DATEV-Sperre und Signatur), nur lesend.

    Ohne ``profile`` alle Mails im Zeitraum, sonst die Treffer des Profils.
    """
    import email.parser

    from belegbot.erkennung import HeaderInfo, absender_lesen
    from belegbot.stichtag import eingang
    from belegbot.util import decode_mail_header, message_id_hash, parse_mail_date

    profile = profile or InvoiceProfile(id="", name="Übersicht", account_id=account.id)
    parser = email.parser.BytesHeaderParser()
    result, seen = [], set()
    mail = connect(account, password)
    try:
        for folder in get_imap_folders(mail, account.imap_host, settings.include_trash, log):
            if should_stop() or len(result) >= limit:
                break
            status, _ = mail.select(_select_arg(folder), readonly=True)
            if status != "OK":
                continue
            typ, data = uid_search_profile(mail, profile, settings)
            if typ != "OK" or not data:
                log(f"Suche fehlgeschlagen ({profile.name}, {folder})")
                continue
            uids = (data[0] or b"").split()[-(limit - len(result)):]
            for start in range(0, len(uids), 200):
                if should_stop():
                    break
                chunk = b",".join(uids[start:start + 200]).decode()
                typ, msg_data = mail.uid("fetch", chunk, HEADER_FIELDS)
                if typ != "OK":
                    continue
                for raw in _headers_from_fetch(msg_data):
                    try:
                        msg = parser.parsebytes(raw)
                        mid = message_id_hash(str(msg.get("Message-ID") or "").strip())
                        if mid and mid in seen:
                            continue
                        seen.add(mid)
                        result.append(HeaderInfo(sender=absender_lesen(msg)[0],
                                                 subject=decode_mail_header(msg.get("Subject", "")),
                                                 date=parse_mail_date(msg.get("Date", "")), message_id_hash=mid,
                                                 eingang=eingang(raw, msg.get("Date", "")), kopf=msg))
                    except Exception as exc:  # noqa: BLE001 – eine kaputte Mail darf das Postfach nicht stoppen (2d)
                        log(f"Kopfzeilen einer Mail nicht lesbar ({type(exc).__name__}), übersprungen")
        try:
            mail.logout()
        except Exception:  # noqa: BLE001 – nur Abmelden, alles ist schon gelesen  # nosec B110
            pass
    finally:
        try:
            mail.shutdown()
        except Exception:  # noqa: BLE001 – nur Schließen  # nosec B110
            pass
    return result


def fetch_messages(
    account: MailAccount,
    password: str,
    profiles: Sequence[InvoiceProfile],
    settings: AppSettings,
    log: LogFn = logger.info,
    should_stop: Callable[[], bool] = lambda: False,
    connect: Callable = connect_imap,
) -> Iterator[Tuple[InvoiceProfile, bytes]]:
    """Liefert (Profil, Rohmail) je Treffer; jede Mail höchstens einmal je Lauf."""
    mail = None
    seen = set()
    try:
        mail = connect(account, password)
        folders = get_imap_folders(mail, account.imap_host, settings.include_trash, log)
        for folder in folders:
            if should_stop():
                break
            status, _ = mail.select(_select_arg(folder), readonly=True)
            if status != "OK":
                continue
            for profile in profiles:
                if should_stop():
                    break
                typ, data = uid_search_profile(mail, profile, settings)
                if typ != "OK" or not data:
                    log(f"Suche fehlgeschlagen ({profile.name}, {folder})")
                    continue
                uids = (data[0] or b"").split()[-max(1, settings.max_emails_per_run):]
                log(f"{profile.name} / {folder}: {len(uids)} Treffer")
                uids = [u for u in uids if (folder, u) not in seen]
                gross = _zu_gross(mail, uids)
                if gross:
                    seen.update((folder, u) for u in gross)
                    uids = [u for u in uids if u not in gross]
                    log(f"{profile.name} / {folder}: {len(gross)} Mail(s) zu groß (über "
                        f"{MAX_MAIL_BYTES // 1024 // 1024} MB), nicht geladen – bitte manuell prüfen")
                for uid in uids:
                    if should_stop():
                        break
                    if (folder, uid) in seen:
                        continue
                    seen.add((folder, uid))
                    typ, msg_data = mail.uid("fetch", uid, BODY_FIELDS)
                    raw = _raw_from_fetch(msg_data) if typ == "OK" else None
                    if raw is None:
                        log(f"Keine Daten für UID {uid.decode(errors='ignore') if isinstance(uid, bytes) else uid}")
                        continue
                    yield profile, raw
        try:
            mail.logout()
        except Exception:  # noqa: BLE001 – nur Abmelden, alles ist schon gelesen  # nosec B110
            pass
    finally:
        if mail is not None:
            try:
                mail.shutdown()
            except Exception:  # noqa: BLE001 – nur Schließen  # nosec B110
                pass
