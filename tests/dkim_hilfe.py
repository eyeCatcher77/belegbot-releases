"""Testschlüssel und Signaturen für DKIM: alles erfunden, beim Testlauf erzeugt, ohne DNS."""

from __future__ import annotations

import base64
import re
import secrets
from functools import lru_cache

import dkim

SELEKTOR = "test"
KOPFZEILEN = [b"from", b"to", b"subject", b"date", b"message-id", b"mime-version", b"content-type"]


def _prim(bits: int) -> int:
    while True:
        p = secrets.randbits(bits) | (3 << (bits - 2)) | 1
        if any(p % q == 0 for q in (3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47)) or p % 65537 == 1:
            continue
        if all(pow(a, p - 1, p) == 1 for a in (2, 3, 5, 7)):
            return p


def _der(art: int, inhalt: bytes) -> bytes:
    n = len(inhalt)
    laenge = bytes([n]) if n < 128 else bytes([0x80 | (n.bit_length() + 7) // 8]) + n.to_bytes((n.bit_length() + 7) // 8)
    return bytes([art]) + laenge + inhalt


def _folge(*zahlen: int) -> bytes:
    return _der(0x30, b"".join(_der(0x02, z.to_bytes(z.bit_length() // 8 + 1)) for z in zahlen))


@lru_cache
def rsa(bits: int = 1024) -> tuple:
    """(privater Schlüssel als PEM, öffentlicher als p=-Wert)."""
    p, q = _prim(bits // 2), _prim(bits // 2)
    n, e = p * q, 65537
    d = pow(e, -1, (p - 1) * (q - 1))
    privat = _folge(0, n, e, d, p, q, d % (p - 1), d % (q - 1), pow(q, -1, p))
    kennung = _der(0x30, _der(0x06, b"\x2a\x86\x48\x86\xf7\x0d\x01\x01\x01") + _der(0x05, b""))
    oeffentlich = _der(0x30, kennung + _der(0x03, b"\x00" + _folge(n, e)))
    rand = b"RSA PRIVATE" + b" KEY-----\n"
    return b"-----BEGIN " + rand + base64.encodebytes(privat) + b"-----END " + rand, base64.b64encode(oeffentlich)


@lru_cache
def ed25519() -> tuple:
    import nacl.encoding
    import nacl.signing
    schluessel = nacl.signing.SigningKey.generate()
    kodierung = nacl.encoding.Base64Encoder
    return schluessel.encode(kodierung), schluessel.verify_key.encode(kodierung)


def satz(bits: int = 1024, zusatz: bytes = b"") -> bytes:
    """TXT-Eintrag zum RSA-Testschlüssel."""
    return b"v=DKIM1; k=rsa; " + zusatz + b"p=" + rsa(bits)[1]


def schluessel(name: str) -> bytes:
    """Gefälschtes DNS der Tests: Jede Domain, auch die eines Angreifers, hat ihren gültigen Schlüssel."""
    assert re.fullmatch(r"[\w-]+\._domainkey\.[\w.-]+\.", name), name
    return satz()


def signiere(raw: bytes, domain: str, kopfzeilen=None, verfahren: bytes = b"rsa-sha256", bits: int = 1024,
             teil: bool = False) -> bytes:
    """Mail mit gültiger Signatur der Domain. ``teil``: mit ``l=``."""
    privat = ed25519()[0] if verfahren.startswith(b"ed25519") else rsa(bits)[0]
    vorhanden = [name.lower() for name, _wert in dkim.rfc822_parse(raw)[0]]
    signiert = [k for k in (kopfzeilen or KOPFZEILEN) if k in vorhanden]
    kopf = dkim.DKIM(raw).sign(SELEKTOR.encode(), domain.encode("ascii"), privat, signature_algorithm=verfahren,
                               canonicalize=(b"relaxed", b"relaxed"), include_headers=signiert, length=teil)
    return (kopf if b"\r\n" in raw else kopf.replace(b"\r\n", b"\n")) + raw
