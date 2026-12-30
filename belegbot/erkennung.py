"""Erkennung in drei Ebenen: Vorlagen-Bibliothek, Profile je Postfach, Auffangnetz „Vorschläge“.

Ein Profiltreffer wird nur automatisch gesendet, wenn BelegBot die DKIM-Signatur selbst geprüft hat
(``belegbot.dkimpruefung``). Sonst, oder bei im Profil abgeschalteter Prüfung, ist er ein Vorschlag (2d-1).
Das Prüfergebnis des Mailanbieters (``Authentication-Results``) zählt dafür nicht: Es ließe sich fälschen.
"""

from __future__ import annotations

import json
import re
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from email.message import Message
from email.utils import getaddresses, parseaddr
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple

from belegbot import mailanbieter, sprachen
from belegbot.models import DEFAULT_BELEGTYP_ID, InvoiceProfile, MailAccount
from belegbot.util import decode_mail_header

UNGEPRUEFT = "ungeprüft"


def _data_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", "")) / "belegbot" if getattr(sys, "frozen", False) else Path(__file__).parent
    return base / "data"


def library_file() -> Path:
    return _data_dir() / "vorlagen.json"


@dataclass
class Vorlage:
    id: str
    name: str
    domains: List[Tuple[str, str]]   # (Domain, Beleg)
    betreff: List[Tuple[str, str]]   # (Text, Beleg)

    @property
    def ungeprueft(self) -> bool:
        return any(beleg == UNGEPRUEFT for _, beleg in self.domains + self.betreff)

    @property
    def label(self) -> str:
        return self.name + (f" ({UNGEPRUEFT})" if self.ungeprueft else "")


@dataclass
class Library:
    vorlagen: List[Vorlage] = field(default_factory=list)
    rechnungswoerter: List[str] = field(default_factory=list)

    def get(self, vorlage_id: str) -> Optional[Vorlage]:
        return next((v for v in self.vorlagen if v.id == vorlage_id), None)


def parse_library(data: dict) -> Library:
    vorlagen = []
    for raw in data.get("vorlagen", []):
        domains = [(d["domain"].strip().lower(), d.get("beleg", UNGEPRUEFT)) for d in raw.get("absender", [])]
        betreff = [(b["text"].strip(), b.get("beleg", UNGEPRUEFT)) for b in raw.get("betreff", [])]
        if raw.get("id") and domains:
            vorlagen.append(Vorlage(raw["id"], raw.get("name", raw["id"]), domains, betreff))
    return Library(vorlagen, [w for w in data.get("rechnungswoerter", []) if w.strip()])


def load_library(path: Optional[Path] = None) -> Library:
    """Vorlagen und Rechnungswörter; hinter den deutschen und englischen stehen die Suchstämme aus ``sprachen``."""
    library = parse_library(json.loads((path or library_file()).read_text(encoding="utf-8")))
    library.rechnungswoerter += [w for w in sprachen.SUCHWOERTER if w not in library.rechnungswoerter]
    return library


def template_profiles(account: MailAccount, library: Library) -> List[InvoiceProfile]:
    """Ebene 1+2: Profile aus allen Vorlagen, die für das Postfach nicht abgewählt sind."""
    return [InvoiceProfile(id=f"vorlage:{v.id}@{account.id}", name=v.name, account_id=account.id,
                           sender_filter=",".join(d for d, _ in v.domains),
                           subject_filter=",".join(t for t, _ in v.betreff),
                           belegtyp_id=DEFAULT_BELEGTYP_ID, vorlage_id=v.id)
            for v in library.vorlagen if v.id not in set(account.vorlagen_aus)]


# ---------- Absender und DKIM ----------
def sender_address(from_header: str) -> str:
    return parseaddr(from_header or "")[1].strip().lower()


def domain_of(address: str) -> str:
    return address.rsplit("@", 1)[-1].strip().lower().rstrip(">") if "@" in (address or "") else ""


def domain_in(domain: str, allowed: Iterable[str]) -> bool:
    """Domain gleich einer erlaubten oder deren Subdomain (``email.apple.com`` ∈ ``apple.com``)."""
    domain = (domain or "").lower()
    return any(domain == a or domain.endswith("." + a) for a in (x.strip().lower() for x in allowed) if a)


_ADRESSE_RE = re.compile(r"[^@\s<>]+@[^@\s<>]+")
_DOMAIN_BEGRIFF_RE = re.compile(r"[\w-]+(?:\.[\w-]+)+")


def absender_lesen(msg: Message) -> Tuple[str, str, bool]:
    """(Anzeige, Adresse, eindeutig) aus ``From`` (2d). Die Adresse kommt aus der rohen Kopfzeile, vor dem Dekodieren
    des Namens: ein Name wie ``=?utf-8?q?x=40shop.example?=`` kann so nie als Adresse gelten. Eindeutig heißt: genau
    eine Kopfzeile mit genau einer Adresse."""
    koepfe = [str(v) for v in msg.get_all("From") or []]
    paare = getaddresses(koepfe) if len(koepfe) == 1 else []
    if len(paare) == 1 and _ADRESSE_RE.fullmatch(paare[0][1]):
        name = decode_mail_header(paare[0][0]).replace('"', "").replace("\\", "")[:60].strip()
        if re.search(r"[()<>@,:;\[\]]", name):
            name = f'"{name}"'
        return (f"{name} <{paare[0][1]}>" if name else paare[0][1]), paare[0][1].lower(), True
    roh = decode_mail_header(koepfe[0]) if koepfe else ""
    return roh, sender_address(roh), False


def absender_passt(sender_filter: str, adresse: str) -> Optional[bool]:
    """Gehört die Adresse zu den Absendern eines Profils? IMAP ``FROM`` findet nur Teiltext, auch im Namen (2d).

    True: Domain (oder volle Adresse) passt. False: das Profil nennt Domains, keine passt. None: nicht entscheidbar,
    weil das Profil nur freien Text oder gar keinen Absender nennt."""
    begriffe = [b.strip().lower() for b in (sender_filter or "").split(",") if b.strip()]
    offen = not begriffe
    for begriff in begriffe:
        if "@" in begriff[1:]:
            if adresse == begriff:
                return True
        elif _DOMAIN_BEGRIFF_RE.fullmatch(begriff.lstrip("@")):
            if domain_in(domain_of(adresse), [begriff.lstrip("@")]):
                return True
        else:
            offen = True
    return None if offen else False


_EINGABE_DOMAIN_RE = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]")


def absender_eingabe(text: str) -> str:
    """Von Hand eingetragener Absender (2t): genau eine Mailadresse oder Domain, wie sie im Mail-Kopf steht (Umlaute
    in der Domain als „xn--…“). „“ = nicht plausibel."""
    wert = (parseaddr(text)[1] if "<" in (text or "") else (text or "")).strip().lower().removeprefix("@")
    name, _, domain = wert.rpartition("@")
    try:
        domain = domain.encode("idna").decode("ascii")
    except UnicodeError:                                     # leere oder zu lange Teile
        return ""
    if not _EINGABE_DOMAIN_RE.fullmatch(domain) or re.search(r"[\s@<>,;:\"()\[\]\\]", name) or wert.startswith("@"):
        return ""
    return f"{name}@{domain}" if name else domain


def profil_domains(sender_filter: str) -> List[str]:
    """Domains, die ein Profil als Absender nennt (auch aus vollen Adressen), ohne freien Text."""
    begriffe = [b.strip().lower() for b in (sender_filter or "").split(",")]
    domains = [domain_of(b) if "@" in b[1:] else b.lstrip("@") for b in begriffe]
    return [d for d in domains if _DOMAIN_BEGRIFF_RE.fullmatch(d)]


def aligned(sender_domain: str, dkim_domain: str) -> bool:
    """Gleiche Domain, oder eine ist Unterdomain der anderen."""
    sender_domain, dkim_domain = sender_domain.rstrip("."), dkim_domain.rstrip(".")
    if "." not in dkim_domain or "." not in sender_domain:
        return False
    return (sender_domain == dkim_domain or sender_domain.endswith("." + dkim_domain)
            or dkim_domain.endswith("." + sender_domain))


# ---------- Auffangnetz und Absender-Übersicht ----------
def invoice_words_in(subject: str, words: Sequence[str]) -> List[str]:
    """Deutsch und Englisch als Teilwort („Monatsrechnung“); bei den weiteren Sprachen das ganze Wort aus dem Betreff,
    nicht der Suchstamm: „Fatturazione“ ist keine Rechnung."""
    low = (subject or "").lower()
    found = [w for w in words if w not in sprachen.SUCHWOERTER and w.lower() in low]
    if any(w in sprachen.SUCHWOERTER for w in words):
        found += [w for w in sprachen.betreff_woerter(subject or "") if w not in found]
    return found


def is_invoice_like(subject: str, words: Sequence[str]) -> bool:
    return bool(invoice_words_in(subject, words))


@dataclass
class HeaderInfo:
    """Nur Kopfzeilen einer Mail (Absender-Übersicht, Vorschläge, Profil testen)."""
    sender: str
    subject: str
    date: str
    message_id_hash: str = ""
    eingang: Optional[datetime] = None      # INTERNALDATE bzw. Mail-Kopf (Stichtag)
    kopf: Optional[Message] = field(default=None, repr=False)   # gelesene Kopfzeilen (DATEV-Sperre, Signatur)

    @property
    def address(self) -> str:
        return sender_address(self.sender)

    @property
    def domain(self) -> str:
        return domain_of(self.address)

    @property
    def signiert(self) -> bool:
        """Trägt eine DKIM-Signatur. Ob sie stimmt, zeigt erst der Abruf: dafür braucht es die ganze Mail."""
        return self.kopf is not None and "DKIM-Signature" in self.kopf


@dataclass
class SenderGroup:
    domain: str                   # bei Mail-Anbietern die volle Adresse (2u)
    count: int = 0
    subjects: List[str] = field(default_factory=list)
    invoice_like: bool = False
    words: List[str] = field(default_factory=list)
    adressen: List[str] = field(default_factory=list)


def anlern_absender(adresse: str) -> str:
    """Was für diese Adresse angelernt wird: die Domain, bei einem Mail-Anbieter nur die volle Adresse (2u)."""
    domain = domain_of(adresse)
    return adresse if mailanbieter.ist_anbieter(domain) else domain


def group_by_domain(headers: Iterable[HeaderInfo], words: Sequence[str], examples: int = 3) -> List[SenderGroup]:
    """Nach Domain gruppiert, bei Mail-Anbietern nach Adresse; rechnungsähnliche zuerst, dann nach Anzahl."""
    groups: dict = {}
    for h in headers:
        name = anlern_absender(h.address) or "(ohne Absender)"
        group = groups.setdefault(name, SenderGroup(name))
        group.count += 1
        if h.address not in group.adressen:
            group.adressen.append(h.address)
        found = invoice_words_in(h.subject, words)
        if found:
            group.invoice_like = True
            group.words.extend(w for w in found if w not in group.words)
        if h.subject and h.subject not in group.subjects and len(group.subjects) < examples:
            group.subjects.append(h.subject)
    return sorted(groups.values(), key=lambda g: (not g.invoice_like, -g.count, g.domain))


def suggest_profile(domain: str, account_id: str, words: Sequence[str] = (),
                    belegtyp_id: str = DEFAULT_BELEGTYP_ID, adresse: str = "") -> InvoiceProfile:
    """„Als Rechnungsabsender anlernen“: Absender (``anlern_absender``) und typische Betreffwörter vorschlagen.
    ``adresse``: Alternative zur ganzen Domain, im Dialog als „nur diese Adresse“ wählbar."""
    profile = InvoiceProfile(id=uuid.uuid4().hex, name=domain, account_id=account_id, sender_filter=domain,
                             subject_filter=",".join(words), belegtyp_id=belegtyp_id)
    profile.lern_adresse = adresse if adresse != domain else ""
    return profile


def sender_exclusion_keys(sender: str) -> List[str]:
    """Einträge der Ausnahmeliste, die diesen Absender sperren: Adresse und Domain, bei einem Mail-Anbieter nur die
    Adresse (2u). Ein alter Eintrag für dessen ganze Domain wirkt nur noch in ``pipeline.classify``."""
    address = sender_address(sender)
    return list(dict.fromkeys((f"absender:{address}", f"absender:{anlern_absender(address)}"))) if address else []
