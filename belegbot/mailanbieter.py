"""Mail-Anbieter (2u): Unter ``gmx.de`` oder ``gmail.com`` kann jeder eine Adresse haben. Eine gültige Signatur sagt dort
nur, dass die Mail über den Anbieter lief, nicht, wer sie schrieb. Solche Domains gelten deshalb nie als Ganzes als
Rechnungsabsender, nur einzelne Adressen.

Quellen: Thunderbird-Datenbank (autoconfig.thunderbird.net) und Hilfeseiten der Anbieter, der Rest nach allgemeiner
Kenntnis. Die Liste ist nie vollständig; beim Anlernen steht darum immer dabei, für welche Adressen der Eintrag gilt.
"""

from __future__ import annotations

import re
from typing import Iterable, List, Optional

# Marken mit vielen Länderdomains: jede übliche Endung zählt (outlook.de, hotmail.co.uk, live.com.au)
_MARKEN = ("gmx", "outlook", "hotmail", "live", "yahoo", "ymail", "rocketmail", "aol", "posteo", "yandex", "proton",
           "protonmail", "icloud", "gmail", "googlemail", "zohomail", "tutanota")
_MARKE_RE = re.compile(rf"(?:{'|'.join(_MARKEN)})\.(?:com?\.)?[a-z]{{2,4}}")

DOMAINS = frozenset("""
    mein.gmx mail.gmx email.gmx web.de email.de
    msn.com windowslive.com livemail.tw passport.com
    me.com mac.com
    myyahoo.com aim.com netscape.net netscape.com compuserve.com compuserve.de
    pm.me tuta.com tuta.io tutamail.com keemail.me zoho.com zoho.eu
    t-online.de magenta.de
    freenet.de freenetmail.de
    online.de onlinehome.de sofortstart.de sofort-start.de sofortsurf.de sofort-surf.de go4more.de
    mailbox.org mail.de mail.com email.com fastmail.com fastmail.fm hey.com
    arcor.de vodafone.de vodafonemail.de nexgo.de kabelmail.de unitybox.de unity-mail.de kabelbw.de ish.de
    o2online.de o2mail.de alice.de alice-dsl.de alice-dsl.net hanse.net
    netcologne.de ewetel.net ewe.net osnanet.de versanet.de versatel.de htp-tel.de t-mobile.de lycos.de
    firemail.de directbox.com smart-mail.de eclipso.de eclipso.at
    aon.at a1.net chello.at inode.at utanet.at tele2.at liwest.at kabsi.at drei.at sms.at
    bluewin.ch bluemail.ch hispeed.ch sunrise.ch swissonline.ch quickline.ch tele2.ch freesurf.ch green.ch
    mail.ru inbox.ru list.ru bk.ru ya.ru wp.pl o2.pl onet.pl interia.pl seznam.cz libero.it orange.fr free.fr
    laposte.net sfr.fr wanadoo.fr btinternet.com comcast.net verizon.net att.net
""".split())
_BEKANNT = DOMAINS | {f"{marke}.{endung}" for marke in _MARKEN for endung in ("com", "de", "at", "ch", "net", "co.uk")}
_NAMEN = {teil for domain in _BEKANNT for teil in domain.split(".")[:-1]} - {"co"}
_LOKAL_RE = re.compile(r"[^\s@<>*?%]+")


def ist_anbieter(domain: str) -> bool:
    """Mail-Anbieter oder Unterdomain davon."""
    teile = (domain or "").strip().lower().strip(".").split(".")
    enden = [".".join(teile[i:]) for i in range(len(teile) - 1)]
    return any(ende in DOMAINS or _MARKE_RE.fullmatch(ende) for ende in enden)


def begriffe(sender_filter: str) -> List[str]:
    return [b.strip().lower() for b in (sender_filter or "").split(",") if b.strip()]


def _zu_weit(begriff: str) -> bool:
    """Träfe der Begriff mehr als eine einzelne Adresse eines Mail-Anbieters?"""
    name, _, domain = begriff.strip().lower().rpartition("@")
    domain = domain.strip(".<> ")
    if name:
        return ist_anbieter(domain) and not _LOKAL_RE.fullmatch(name)      # „*@…“, „Name <…“
    return ist_anbieter(domain) or domain in _NAMEN or (
        "." in domain and any(d.endswith("." + domain) for d in _BEKANNT))  # „co.uk“


def zu_weit(eintraege: Iterable[str]) -> List[str]:
    """Begriffe, die als Rechnungsabsender nicht erlaubt sind, weil sie einen ganzen Mail-Anbieter treffen."""
    return [b.strip() for b in eintraege if b and b.strip() and _zu_weit(b)]


def meldung(eintraege: Iterable[str]) -> Optional[str]:
    treffer = zu_weit(eintraege)
    if not treffer:
        return None
    return (f"„{', '.join(treffer)}“ steht für einen Mail-Anbieter. Dort kann jeder eine Adresse haben, auch Fremde "
            "könnten so Rechnungen einschleusen. Bitte die volle Mailadresse des Absenders eintragen.")


# ---------- Eigene Firmen-Domain (2z) ----------
EIGENE_DOMAIN_HINWEIS = ("Das ist Ihre eigene Firmen-Domain. Damit sind alle Kolleginnen und Kollegen als Absender "
                         "freigegeben. Leitet jemand eine private Rechnung weiter, kann sie automatisch an DATEV gehen.")


def _domain(text: str) -> str:
    """Wie im Mail-Kopf: klein geschrieben, Umlaute als „xn--…“."""
    text = text.strip().lower().strip("@. ")
    try:
        return text.encode("idna").decode("ascii")
    except UnicodeError:                                         # leere oder zu lange Teile
        return text


def eigene_domains(postfaecher: Iterable[str]) -> List[str]:
    """Domains der eingerichteten Postfächer, ohne Mail-Anbieter (dort gilt ohnehin nur die volle Adresse)."""
    domains = dict.fromkeys(_domain(a.rpartition("@")[2]) for a in postfaecher if "@" in (a or ""))
    return [d for d in domains if "." in d and not ist_anbieter(d)]


def eigene_in(sender_filter: str, eigene: Iterable[str]) -> List[str]:
    """Begriffe eines Absender-Filters, die eine eigene Domain als Ganzes freigeben, auch eine Unterdomain davon oder
    die Domain über einem Postfach wie ``rechnung@post.firma.example``. Einzelne Adressen zählen nicht."""
    eigene = list(eigene)

    def trifft(begriff: str) -> bool:
        domain = _domain(begriff)
        return "@" not in domain and "." in domain and not ist_anbieter(domain) and any(
            domain == e or domain.endswith("." + e) or e.endswith("." + domain) for e in eigene)
    return list(dict.fromkeys(b for b in begriffe(sender_filter) if trifft(b)))


def nur_als_adresse(sender_filter: str, adresse: str) -> bool:
    """Prüfung beim Senden: Adresse bei einem Mail-Anbieter, die nicht selbst (Zeichen für Zeichen) eingetragen ist."""
    return ist_anbieter(adresse.rpartition("@")[2]) and adresse.lower() not in begriffe(sender_filter)
