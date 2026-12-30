"""Echtheit einer Mail: DKIM-Signatur selbst prüfen (2d-1), mit ``dkimpy`` in einem eigenen Prozess.

``dkimpy`` rechnet nur; was als bestanden gilt, entscheidet dieses Modul strenger als die Bibliothek: passende Domain,
Absender und Betreff signiert, kein ``l=``, nur SHA-256, RSA ab 1024 Bit, kein Testschlüssel. Alles andere, auch jeder
Fehler, jede Zeitüberschreitung und jeder DNS-Fehler, heißt „nicht bestanden“ (→ Vorschlag). DNS wird nur nach dem
Schlüssel ``<selector>._domainkey.<domain>`` gefragt, und erst, wenn alles andere an der Signatur stimmt.
"""

from __future__ import annotations

import email.parser
import json
import re
import subprocess  # nur das eigene Programm mit vollem Pfad, ohne Shell  # nosec B404
import sys
import tempfile
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

from belegbot.erkennung import aligned, domain_in

FRIST = 10.0                        # Sekunden je Mail, samt DNS
DNS_FRIST = 4.0                     # Sekunden je Schlüssel
MAX_BYTES = 40 * 1024 * 1024        # übliche Anbieter nehmen höchstens 25 MB an, base64-kodiert etwa 35 MB
MAX_SIGNATUREN = 3                  # so viele passende Signaturen werden geprüft
MIN_BITS = 1024
VERFAHREN = {b"rsa-sha256": b"rsa", b"ed25519-sha256": b"ed25519"}
# Stehen diese Kopfzeilen doppelt da, ist nur eine signiert, und BelegBot läse womöglich die andere.
EINMALIG = ("from", "sender", "reply-to", "subject", "date", "message-id", "mime-version", "content-type",
            "content-transfer-encoding")
MUSTER = "muster"                   # statt der Eingabedatei: eingebautes Muster prüfen (``--selbsttest-dkim``)
_NAME_RE = re.compile(rb"[a-z0-9_-]+(?:\.[a-z0-9_-]+)*", re.IGNORECASE)


class _Nein(Exception):
    """Nicht bestanden, mit Grund im Klartext."""


# ---------- im Programm ----------
def _befehl(ein, aus) -> list:
    programm = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "belegbot"]
    return programm + ["--dkim-pruefung", str(ein), str(aus)]


def pruefe(raw: bytes, absender: str, profil: Sequence[str] = ()) -> Tuple[bool, str]:
    """(echt, Grund). ``absender``: Domain aus ``From``; ``profil``: Domains, die das Profil als Absender nennt."""
    if len(raw) > MAX_BYTES:
        return False, f"Echtheit nicht geprüft: Mail größer als {MAX_BYTES // 1024 // 1024} MB"
    if b"dkim-signature" not in raw.lower():        # häufigster Fall, spart den Prozess
        return False, "Echtheit nicht bestätigt: Mail ohne DKIM-Signatur"
    kopf = json.dumps({"absender": absender, "profil": list(profil)}).encode("ascii") + b"\n"
    return _im_kindprozess(kopf + raw)


def _im_kindprozess(daten: Optional[bytes]) -> Tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="belegbot-dkim-", ignore_cleanup_errors=True) as tmp:
        ein, aus = Path(tmp) / "ein.eml", Path(tmp) / "aus.json"
        try:
            if daten is not None:
                ein.write_bytes(daten)
            proc = subprocess.run(  # feste Argumente, nur eigene Dateipfade, ohne Shell  # nosec B603
                _befehl(MUSTER if daten is None else ein, aus), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, timeout=FRIST, check=False, cwd=Path(__file__).resolve().parents[1],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            ergebnis = json.loads(aus.read_text(encoding="ascii")) if proc.returncode == 0 else {}
            if ergebnis.get("echt") is True:
                return True, ""
            return False, "Echtheit nicht bestätigt: " + str(ergebnis.get("grund") or "Prüfung abgebrochen")
        except subprocess.TimeoutExpired:
            return False, f"Echtheit nicht bestätigt: Prüfung nach {FRIST:.0f} s nicht fertig"
        except (OSError, ValueError, AttributeError) as exc:
            return False, f"Echtheit nicht bestätigt: Prüfung ohne Ergebnis ({type(exc).__name__})"


# ---------- im Kindprozess ----------
def kind(ein: str, aus: str) -> int:
    if ein == MUSTER:
        grund = _muster_pruefen()
    else:
        kopf, _, raw = Path(ein).read_bytes().partition(b"\n")
        angaben = json.loads(kopf)
        grund = grund_dagegen(raw, angaben["absender"], angaben["profil"], dns_schluessel)
    Path(aus).write_text(json.dumps({"echt": grund == "", "grund": grund}), encoding="ascii")
    return 0


def _resolver():
    import dns.resolver
    return dns.resolver.Resolver()          # die in Windows eingestellten DNS-Server


def dns_schluessel(name: str) -> bytes:
    """TXT-Eintrag eines DKIM-Schlüssels. Nicht genau ein Eintrag: ungültig (RFC 6376, 3.6.2.2)."""
    import dns.exception
    try:
        antwort = _resolver().resolve(name, "TXT", lifetime=DNS_FRIST, search=False)
        saetze = [b"".join(satz.strings) for satz in antwort]
    except (dns.exception.DNSException, OSError) as exc:
        raise _Nein(f"Schlüssel des Absenders nicht abrufbar (DNS: {type(exc).__name__})") from None
    if len(saetze) != 1:
        raise _Nein("Schlüssel des Absenders nicht eindeutig")
    return saetze[0]


def _domain_passt(signiert: str, absender: str, profil: Sequence[str]) -> bool:
    """Gleiche Domain, Ober- oder Unterdomain des Absenders, oder beide unter derselben Domain des Profils. Andere
    Schwesterdomains zählen nicht: Ohne Liste öffentlicher Endungen sähe ``a.co.uk`` wie eine Schwester von ``b.co.uk`` aus."""
    return aligned(absender, signiert) or any(
        "." in p and domain_in(absender, [p]) and domain_in(signiert, [p]) for p in profil)


def grund_dagegen(raw: bytes, absender: str, profil: Sequence[str], schluessel: Callable[[str], bytes]) -> str:
    """"" = bestanden, sonst der Grund."""
    import dkim
    try:
        mail = dkim.DKIM(raw, minkey=MIN_BITS)
        _kopf_eindeutig(raw, mail)
        signaturen = [wert for name, wert in mail.headers if name.lower() == b"dkim-signature"]
        if not signaturen:
            raise _Nein("Mail ohne DKIM-Signatur")
        passend = [i for i, wert in enumerate(signaturen)
                   if _domain_passt(_signierende_domain(wert), absender, profil)]
        if not passend:
            raise _Nein(f"keine Signatur von {absender or 'der Absender-Domain'}")
    except _Nein as nein:
        return str(nein)
    except Exception as exc:  # noqa: BLE001 – präparierte Mail: jeder Fehler heißt nicht bestanden
        return f"Signatur nicht lesbar ({type(exc).__name__})"
    grund = ""
    for i in passend[:MAX_SIGNATUREN]:
        try:
            _signatur_pruefen(mail, i, signaturen[i], schluessel)
            return ""
        except _Nein as nein:
            grund = str(nein)
        except Exception as exc:  # noqa: BLE001 – siehe oben
            grund = f"Signatur ungültig ({type(exc).__name__})"
    return grund


def _kopf_eindeutig(raw: bytes, mail) -> None:
    """``dkimpy`` und der Mail-Parser, den BelegBot sonst nutzt, müssen dieselben Kopfzeilen sehen."""
    gelesen = [name.lower() for name in email.parser.BytesHeaderParser().parsebytes(raw).keys()]
    if gelesen != [name.decode("ascii").lower() for name, _wert in mail.headers]:
        raise _Nein("Kopfzeilen nicht eindeutig lesbar")
    doppelt = [name for name in EINMALIG if gelesen.count(name) > 1]
    if doppelt:
        raise _Nein(f"Kopfzeile mehrfach vorhanden ({doppelt[0]})")


def _angaben(wert: bytes) -> dict:
    from dkim.util import InvalidTagValueList, parse_tag_value
    try:
        return parse_tag_value(wert)
    except InvalidTagValueList:
        return {}


def _signierende_domain(wert: bytes) -> str:
    domain = _angaben(wert).get(b"d", b"")
    return domain.decode("ascii").lower() if _NAME_RE.fullmatch(domain) else ""


def _signatur_pruefen(mail, nummer: int, wert: bytes, schluessel: Callable[[str], bytes]) -> None:
    sig = _angaben(wert)
    art = VERFAHREN.get(sig.get(b"a", b""))
    if art is None:
        raise _Nein("Signaturverfahren nicht zugelassen")
    if b"l" in sig:
        raise _Nein("Signatur deckt nur einen Teil der Mail ab")
    signiert = [name.lower() for name in re.split(rb"\s*:\s*", sig.get(b"h", b"").strip())]
    for name in (b"from", b"subject"):
        if name not in signiert:
            raise _Nein(f"{name.decode('ascii').capitalize()} ist nicht signiert")
    if not _NAME_RE.fullmatch(sig.get(b"s", b"")):
        raise _Nein("Name des Schlüssels ungültig")

    def abfrage(name: bytes, timeout: int = 5) -> bytes:
        satz = schluessel(name.decode("ascii"))
        angaben = _angaben(satz)
        if b"y" in [teil.strip().lower() for teil in angaben.get(b"t", b"").split(b":")]:
            raise _Nein("Absender nutzt nur einen Testschlüssel")
        if angaben.get(b"k", b"rsa") != art:
            raise _Nein("Schlüssel passt nicht zum Signaturverfahren")
        return satz

    if mail.verify(idx=nummer, dnsfunc=abfrage) is not True:
        raise _Nein("Signatur ungültig: Mail verändert oder Schlüssel unbrauchbar")


# ---------- Selbsttest ----------
def selbsttest() -> Tuple[bool, str]:
    """Im gebauten Programm: rechnet der Kindprozess richtig? Ohne DNS-Abfrage."""
    return _im_kindprozess(None)


def _muster_pruefen() -> str:
    import dns.rdtypes.ANY.TXT  # noqa: F401 – lädt dnspython sonst erst mit der ersten Antwort

    from belegbot import dkim_muster as muster
    _resolver()                             # liest nur die DNS-Einstellungen, fragt nichts ab
    fehler: List[str] = []
    for name, raw in muster.MAILS.items():
        def abfrage(_gefragt: str, satz: bytes = muster.SCHLUESSEL[name]) -> bytes:
            return satz
        if grund := grund_dagegen(raw, muster.DOMAIN, [], abfrage):
            fehler.append(f"{name}: {grund}")
        if not grund_dagegen(raw.replace(b"2,99", b"9,99"), muster.DOMAIN, [], abfrage):
            fehler.append(f"{name}: veränderte Mail bestanden")
    return "; ".join(fehler)
