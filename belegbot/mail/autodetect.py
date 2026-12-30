"""Postfach-Autoerkennung (IMAP/SMTP aus der Mailadresse) und Fehler in Klartext.

Die eingebaute Tabelle braucht kein Netz. Für eigene Domains fragt ``autoconfig_lookup``
die Thunderbird-ISPDB ab – nur auf Knopfdruck im Einrichtungsdialog, nie im laufenden Betrieb.
"""

from __future__ import annotations

import errno
import imaplib
import smtplib
import socket
import urllib.request
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Tuple

from belegbot import xmlsicher
from belegbot.models import MailAccount
from belegbot.tls import create_context, explain_tls_error
from belegbot.util import mask_addresses_in_text


@dataclass(frozen=True)
class ServerSettings:
    provider: str
    imap_host: str
    imap_port: int
    smtp_host: str
    smtp_port: int
    smtp_security: str  # ssl | starttls
    app_password: bool = False   # Anbieter verlangt in der Regel ein App-Passwort
    hint: str = ""


OUTLOOK_HINWEIS = ("Outlook.com und Microsoft 365 erlauben Programmen wie BelegBot keine Anmeldung mit Passwort mehr. "
                   "Bitte lassen Sie die Rechnungs-Mails an ein anderes Postfach weiterleiten (z. B. GMX, WEB.DE, "
                   "Ihr Webhosting-Postfach).")
ALL_INKL = "ALL-INKL"
ALL_INKL_HINWEIS = "Ihr Webhosting-Paket muss IMAP unterstützen (einige ältere Pakete nicht)."
ALL_INKL_AUSWEICH = "Klappt das Senden über Port 465 nicht: Port 587 mit STARTTLS wählen."

# Server, Ports und Verschlüsselung je Anbieter aus den offiziellen Hilfeseiten (Stand 2k).
# Die früheren grauen Dauerhinweise („Bei GMX muss …“) sind entfallen; Hilfe gibt es jetzt als Tipp nach einem
# fehlgeschlagenen Test (TIPPS).
PRESETS: Dict[str, ServerSettings] = {
    "Gmail": ServerSettings("Gmail", "imap.gmail.com", 993, "smtp.gmail.com", 587, "starttls", True),
    "Outlook.com": ServerSettings("Outlook.com", "outlook.office365.com", 993, "smtp-mail.outlook.com", 587, "starttls",
                                  False, OUTLOOK_HINWEIS),
    "GMX": ServerSettings("GMX", "imap.gmx.net", 993, "mail.gmx.net", 465, "ssl"),
    "Web.de": ServerSettings("Web.de", "imap.web.de", 993, "smtp.web.de", 587, "starttls"),
    "T-Online": ServerSettings("T-Online", "secureimap.t-online.de", 993, "securesmtp.t-online.de", 465, "ssl"),
    "iCloud": ServerSettings("iCloud", "imap.mail.me.com", 993, "smtp.mail.me.com", 587, "starttls", True),
    "Yahoo": ServerSettings("Yahoo", "imap.mail.yahoo.com", 993, "smtp.mail.yahoo.com", 465, "ssl", True),
    "Posteo": ServerSettings("Posteo", "posteo.de", 993, "posteo.de", 465, "ssl"),
    "Mailbox.org": ServerSettings("Mailbox.org", "imap.mailbox.org", 993, "smtp.mailbox.org", 465, "ssl"),
    "freenet": ServerSettings("freenet", "mx.freenet.de", 993, "mx.freenet.de", 587, "starttls"),
    "Strato": ServerSettings("Strato", "imap.strato.de", 993, "smtp.strato.de", 465, "ssl"),
    "IONOS": ServerSettings("IONOS", "imap.ionos.de", 993, "smtp.ionos.de", 465, "ssl"),
    # Nur von Hand (keine Domain-Erkennung): Server <KAS-Login>.kasserver.com, siehe kas_host
    ALL_INKL: ServerSettings(ALL_INKL, "", 993, "", 465, "ssl", False, f"{ALL_INKL_HINWEIS} {ALL_INKL_AUSWEICH}"),
}

ANZEIGENAME = {"Web.de": "WEB.DE"}
TIPP_ALLGEMEIN = ("Bitte prüfen Sie in der Hilfe Ihres Anbieters, ob der Zugriff für E-Mail-Programme (IMAP/SMTP) "
                  "erlaubt ist.")
# (Tipp, offizielle Hilfeseite). GMX und WEB.DE: Klickweg nach der offiziellen Hilfe (geprüft 2d, 15.12.2026); die
# übrigen nur aus der Hilfe des Anbieters, sonst TIPP_ALLGEMEIN.
TIPPS: Dict[str, Tuple[str, str]] = {
    "GMX": ("Bei GMX ist der Zugriff für Programme wie BelegBot ab Werk ausgeschaltet. 1. Bei gmx.net im Browser "
            "anmelden. 2. Rechts oben auf Ihre Initialen, dann ‚E-Mail-Einstellungen‘. 3. Unter ‚E-Mail empfangen‘ "
            "‚POP3/IMAP‘ öffnen und ‚POP3- und IMAP-Zugriff erlauben‘ einschalten (kurze Sicherheitsabfrage). Danach "
            "hier erneut ‚Verbindung testen‘. Mit Zwei-Faktor-Anmeldung brauchen Sie zusätzlich ein App-Passwort.",
            "https://hilfe.gmx.net/pop-imap/einschalten.html"),
    "Web.de": ("Bei WEB.DE ist der Zugriff ab Werk ausgeschaltet. 1. Bei web.de anmelden. 2. Rechts oben auf Ihre "
               "Initialen, dann ‚E-Mail-Einstellungen‘. 3. Unter ‚E-Mail empfangen‘ ‚POP3/IMAP‘ öffnen und ‚POP3- und "
               "IMAP-Zugriff erlauben‘ einschalten (kurze Sicherheitsabfrage). Bei Anmeldeproblemen hilft oft ein "
               "App-Passwort.",
               "https://hilfe.web.de/pop-imap/einschalten.html"),
    "Gmail": ("Mit der Bestätigung in zwei Schritten braucht Gmail für Programme wie BelegBot ein App-Passwort. "
              "Erstellen Sie es in Ihrem Google-Konto unter ‚App-Passwörter‘ und tragen Sie es hier statt des "
              "normalen Passworts ein.",
              "https://support.google.com/accounts/answer/185833"),
    "iCloud": ("iCloud Mail braucht für Programme wie BelegBot ein app-spezifisches Passwort. Erstellen Sie es unter "
               "account.apple.com bei ‚Anmeldung und Sicherheit‘ → ‚App-spezifische Passwörter‘ und tragen Sie es "
               "hier ein.",
               "https://support.apple.com/de-de/102654"),
    "Yahoo": ("Yahoo braucht für Programme wie BelegBot ein App-Passwort. Erstellen Sie es in Ihrem Yahoo-Konto "
              "unter ‚Kontosicherheit‘ und tragen Sie es hier ein.",
              "https://help.yahoo.com/kb/generate-manage-rd-party-passwords-sln15241.html"),
    "T-Online": ("T-Online braucht für E-Mail-Programme ein eigenes ‚Passwort für E-Mail-Programme‘ (nicht das "
                 "Kennwort des Kundencenters). Legen Sie es im Telekom Kundencenter an und tragen Sie es hier ein.",
                 "https://www.telekom.de/hilfe/apps-dienste/e-mail/programm-passwort-verwalten"),
    "Posteo": ("Ist bei Posteo die Zwei-Faktor-Authentifizierung eingeschaltet, brauchen Programme wie BelegBot ein "
               "App-Passwort. Sie legen es in den Posteo-Einstellungen an.",
               "https://posteo.de/en/help/app-passwords"),
    "Mailbox.org": (TIPP_ALLGEMEIN, "https://kb.mailbox.org/de/privat/e-mail/e-mail-konfiguration/"),
    "freenet": (TIPP_ALLGEMEIN, "https://kundenservice.freenet.de/faq/e-mail-client-mail/"
                                "einstellungen-serverdaten-fuer-alle-e-mail-programme/"),
    "Strato": (TIPP_ALLGEMEIN, "https://www.strato.de/faq/mail/externes-e-mail-programm-mit-strato-e-mail-adresse-"
                               "nutzen/"),
    "IONOS": (TIPP_ALLGEMEIN, "https://www.ionos.de/hilfe/e-mail/problemloesungen-mail-basicmail-business/"
                              "die-einrichtung-des-e-mail-programms-schlaegt-fehl/"),
    ALL_INKL: (ALL_INKL_HINWEIS + " " + TIPP_ALLGEMEIN,
               "https://all-inkl.com/wichtig/anleitungen/programme/e-mail/outlook/outlook-fuer-windows_638.html"),
}


def tipp(provider: str) -> Tuple[str, str]:
    """(„💡 Tipp für <Anbieter>: …“, Link zur offiziellen Hilfe). Unbekannter Anbieter: allgemeiner Satz ohne Link."""
    if provider in TIPPS:
        text, url = TIPPS[provider]
        return f"💡 Tipp für {ANZEIGENAME.get(provider, provider)}: {text}", url
    return f"💡 Tipp: {TIPP_ALLGEMEIN}", ""


def tipp_klartext(provider: str) -> str:
    """Tipp für Felder ohne Verweise (Übersicht): Link als Adresse ausgeschrieben."""
    text, url = tipp(provider)
    return f"{text} Hilfe: {url}" if url else text


def ist_zugriffsfehler(meldung: str) -> bool:
    """Anmeldung abgelehnt oder Zugriff für Programme nicht freigeschaltet: dann den Tipp zeigen."""
    return "Anmeldung abgelehnt" in meldung or "IMAP-Zugriff" in meldung


def kas_host(kas_login: str) -> str:
    """ALL-INKL: Server aus dem KAS-Login (steht im KAS-Kundenbereich)."""
    login = (kas_login or "").strip().lower()
    return f"{login}.kasserver.com" if login else ""


class NichtUnterstuetzt(Exception):
    """Anbieter ohne Passwort-Anmeldung (Outlook.com, Microsoft 365): BelegBot versucht keine Anmeldung."""


_OUTLOOK_STAEMME = ("outlook", "hotmail", "live")
_OUTLOOK_SERVER = ("outlook.office365.com", "smtp-mail.outlook.com")


def ist_outlook_adresse(address: str) -> bool:
    """outlook.*, hotmail.*, live.* (z. B. .com, .de, .co.uk) und msn.com."""
    domain = domain_of(address)
    teile = domain.split(".")
    landesendung = len(teile) == 2 or (len(teile) == 3 and teile[1] in ("co", "com"))   # .de, .co.uk, .com.au
    return domain == "msn.com" or (landesendung and teile[0] in _OUTLOOK_STAEMME)


def ist_outlook_server(host: str) -> bool:
    host = (host or "").strip().lower()
    return host in _OUTLOOK_SERVER or host.endswith(".office365.com")


def ist_outlook(account: MailAccount) -> bool:
    """Postfach bei Outlook.com/Hotmail/Live/Microsoft 365 (Adresse, Server oder gespeicherter Anbieter)."""
    return (account.provider == "Outlook.com" or ist_outlook_adresse(account.email)
            or ist_outlook_server(account.imap_host) or ist_outlook_server(account.smtp_host))

DOMAINS: Dict[str, str] = {
    "gmail.com": "Gmail", "googlemail.com": "Gmail",
    "outlook.com": "Outlook.com", "outlook.de": "Outlook.com", "hotmail.com": "Outlook.com",
    "hotmail.de": "Outlook.com", "live.com": "Outlook.com", "live.de": "Outlook.com", "msn.com": "Outlook.com",
    "gmx.de": "GMX", "gmx.net": "GMX", "gmx.at": "GMX", "gmx.ch": "GMX",
    "web.de": "Web.de",
    "t-online.de": "T-Online", "magenta.de": "T-Online",
    "icloud.com": "iCloud", "me.com": "iCloud", "mac.com": "iCloud",
    "yahoo.com": "Yahoo", "yahoo.de": "Yahoo",
    "posteo.de": "Posteo", "posteo.net": "Posteo",
    "mailbox.org": "Mailbox.org",
    "freenet.de": "freenet",
}

ISPDB_URL = "https://autoconfig.thunderbird.net/v1.1/{domain}"


def domain_of(address: str) -> str:
    return address.rsplit("@", 1)[-1].strip().lower() if "@" in (address or "") else ""


def detect(address: str) -> Optional[ServerSettings]:
    """Eingebaute Tabelle; None bei unbekannter Domain (dann Anbieter wählen oder ISPDB auf Knopfdruck)."""
    provider = DOMAINS.get(domain_of(address))
    return PRESETS.get(provider) if provider else None


def _default_fetch(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "BelegBot-Autoconfig"})
    with urllib.request.urlopen(req, timeout=timeout, context=create_context()) as resp:  # noqa: S310 – feste https-URL  # nosec B310
        return resp.read(200_000)


def parse_autoconfig(xml_bytes: bytes, provider: str) -> Optional[ServerSettings]:
    root = xmlsicher.lies(xml_bytes)
    if root is None:
        return None
    imap = root.find(".//incomingServer[@type='imap']")
    smtp = root.find(".//outgoingServer[@type='smtp']")
    if imap is None or smtp is None:
        return None

    def text(node, tag, default=""):
        found = node.find(tag)
        return (found.text or default).strip() if found is not None and found.text else default

    smtp_socket = text(smtp, "socketType", "SSL").upper()
    try:
        return ServerSettings(
            provider,
            text(imap, "hostname"), int(text(imap, "port", "993")),
            text(smtp, "hostname"), int(text(smtp, "port", "465")),
            "starttls" if smtp_socket == "STARTTLS" else "ssl",
        )
    except ValueError:
        return None


def autoconfig_lookup(address: str, fetch: Callable[[str, float], bytes] = _default_fetch,
                      timeout: float = 10.0) -> Optional[ServerSettings]:
    """Thunderbird-ISPDB (übermittelt nur die Domain). Nur auf Knopfdruck aufrufen."""
    domain = domain_of(address)
    if not domain:
        return None
    try:
        data = fetch(ISPDB_URL.format(domain=domain), timeout)
    except (OSError, ValueError):
        return None
    return parse_autoconfig(data, domain)


# Netzfehler im laufenden Betrieb (2i): Die Einstellungen sind unverändert, meist sperrt das Netz (Gäste-WLAN,
# Firewall, VPN) oder es fehlt das Internet. „Port und Verschlüsselung prüfen“ nur im Testknopf der Einrichtung.
NETZ_GESPERRT = ("Keine Verbindung zum Postfach-Server. Häufig sperrt das Netzwerk den Zugang (z. B. Gäste-WLAN, "
                 "Firmen-Firewall oder VPN). Ihre Einstellungen wurden nicht verändert.")
KEIN_INTERNET = "Keine Internetverbindung oder Server nicht gefunden."
_NETZ_UNERREICHBAR = {10051, 10065}            # WSAENETUNREACH, WSAEHOSTUNREACH


def netzfehler(exc: BaseException) -> str:
    """„dns“ (Name nicht auflösbar), „netz“ (abgelehnt, Zeitüberschreitung, unerreichbar) oder ""."""
    if isinstance(exc, socket.gaierror):
        return "dns"
    if isinstance(exc, (ConnectionRefusedError, socket.timeout, TimeoutError)):
        return "netz"
    if isinstance(exc, OSError) and (getattr(exc, "winerror", None) in _NETZ_UNERREICHBAR
                                     or exc.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH)):
        return "netz"
    return ""


def explain_error(exc: BaseException, provider: str = "", test: bool = False) -> str:
    """Technischen Fehler in einen Satz für Menschen übersetzen. test=True: Testknopf der Einrichtung, wo sich die
    Einstellungen gerade ändern (dort mit Hinweis auf Serveradresse, Port und Verschlüsselung)."""
    if isinstance(exc, NichtUnterstuetzt):
        return str(exc)
    if isinstance(exc, UnicodeError):        # der Fehlertext nennt ein Zeichen des Kennworts (2d)
        return "Benutzername oder Passwort enthält Zeichen, die der Server nicht annimmt."
    text = str(exc)
    low = text.lower()
    preset = PRESETS.get(provider)
    art = netzfehler(exc)
    if art and not test:
        return KEIN_INTERNET if art == "dns" else NETZ_GESPERRT
    if isinstance(exc, socket.gaierror):
        return "Der Server wurde nicht gefunden. Bitte die Serveradresse prüfen."
    if isinstance(exc, ConnectionRefusedError):
        return "Der Server lehnt die Verbindung ab. Bitte Port und Verschlüsselung prüfen."
    tls_text = explain_tls_error(exc)
    if tls_text:
        return tls_text
    auth_markers = ("authenticationfailed", "invalid credentials", "authentication failed",
                    "login failed", "535", "username and password not accepted", "logon failure")
    if isinstance(exc, smtplib.SMTPAuthenticationError) or any(m in low for m in auth_markers):
        if preset and preset.app_password:
            return "Anmeldung abgelehnt. Dieses Postfach braucht ein App-Passwort."
        return "Anmeldung abgelehnt. Bitte Benutzername und Passwort prüfen (ggf. ein App-Passwort verwenden)."
    if "not enabled for imap" in low or "imap access is disabled" in low or "imap" in low and "disabled" in low:
        return "Der IMAP-Zugriff ist für dieses Postfach nicht freigeschaltet. Bitte im Webmailer aktivieren."
    if isinstance(exc, (imaplib.IMAP4.error, smtplib.SMTPException)):
        return "Der Server meldet einen Fehler: " + mask_addresses_in_text(text)[:200]
    return "Verbindung fehlgeschlagen: " + mask_addresses_in_text(text)[:200]


def check_account(account: MailAccount, password: str) -> Tuple[bool, str]:
    """Testknopf: IMAP-Anmeldung und SMTP-Anmeldung, ohne eine Mail zu senden."""
    from belegbot.mail.imap_fetch import connect_imap
    from belegbot.mail.smtp_send import open_smtp

    if ist_outlook(account):                 # kein Anmeldeversuch (2k)
        return False, OUTLOOK_HINWEIS
    try:
        mail = connect_imap(account, password, timeout=15)
        try:
            mail.logout()
        except Exception:  # noqa: BLE001 – nur Abmelden, die Prüfung ist schon bestanden  # nosec B110
            pass
    except Exception as exc:  # noqa: BLE001
        return False, "Lesen (IMAP): " + explain_error(exc, account.provider, test=True)
    try:
        conn = open_smtp(account, password, timeout=15)
        conn.quit()
    except Exception as exc:  # noqa: BLE001
        return False, "Senden (SMTP): " + explain_error(exc, account.provider, test=True)
    return True, "Lesen und Senden funktionieren."
