"""Hilfsfunktionen: Dateinamen, Hashes, Mail-Kopfzeilen, sprechende Namen."""

from __future__ import annotations

import base64
import codecs
import email.errors
import email.header
import email.utils
import hashlib
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

_WIN_RESERVED_DEVICE_NAMES = {
    "CON", "PRN", "AUX", "NUL", "CLOCK$",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9", "CONIN$", "CONOUT$",
}
_HOCHZAHLEN = str.maketrans("¹²³", "123")             # Windows behandelt COM¹ wie COM1

# Fremdtext aus Mails (2d): Steuerzeichen und Zeilenumbrüche könnten Kopfzeilen oder Protokollzeilen fälschen,
# unsichtbare Richtungszeichen die Anzeige von Dateinamen (eine .exe sähe aus wie eine .pdf).
_STEUERZEICHEN = re.compile("[\x00-\x1f\x7f-\x9f\U00002028\U00002029\ud800-\udfff]+[ \t]*")
_UNSICHTBAR = re.compile(r"[\U0000200b-\U0000200f\U0000202a-\U0000202e\U00002060-\U00002069\U0000feff]")
# Kodierungen, die kein Mailprogramm nutzt: sehr langsam (punycode) oder sie erzeugen unzulässige Zeichen
_KODIERUNG_VERBOTEN = {"punycode", "idna", "unicode-escape", "raw-unicode-escape", "undefined", "mbcs", "oem"}


def einzeilig(text: str) -> str:
    """Fremdtext ohne Steuerzeichen, Zeilenumbrüche und unsichtbare Richtungszeichen."""
    return _UNSICHTBAR.sub("", _STEUERZEICHEN.sub(" ", str(text or "")))


def dekodiere(data: bytes, charset: Optional[str], errors: str = "replace") -> str:
    """Bytes einer Mail mit der angegebenen Kodierung lesen; unbekannte oder verbotene: UTF-8."""
    try:
        name = codecs.lookup(charset or "utf-8").name
        if name not in _KODIERUNG_VERBOTEN:
            return data.decode(name, errors=errors)
    except (LookupError, ValueError):
        pass
    return data.decode("utf-8", errors=errors)


def sanitize_filename(name: str) -> str:
    """Entfernt ungültige Zeichen, kürzt auf 120 Zeichen.

    Gehärtet gegen '.'/'..', Punkte/Leerzeichen am Ende und Windows-Gerätenamen.
    """
    if not name:
        return "unnamed"
    s = re.sub(r'[<>:"/\\|?*]', '_', einzeilig(name))
    s = re.sub(r'\s+', '_', s)
    s = re.sub(r'_+', '_', s)
    cleaned = s.strip('_. ')[:120].rstrip('. ')
    if not cleaned or cleaned in {".", ".."}:
        return "unnamed"
    stem = cleaned.split(".")[0].upper().translate(_HOCHZAHLEN)
    if stem in _WIN_RESERVED_DEVICE_NAMES:
        cleaned = f"_{cleaned}"
    return cleaned or "unnamed"


def format_imap_date(dt: datetime) -> str:
    """IMAP-Datum (RFC 3501) immer mit englischen Monatsnamen."""
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
              "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    return f"{dt.day:02d}-{months[dt.month - 1]}-{dt.year}"


def safe_b64decode(data: str) -> bytes:
    """Base64 mit Padding-Korrektur und ohne Leerraum."""
    if not data:
        return b""
    data = re.sub(r"\s+", "", data)
    missing_padding = len(data) % 4
    if missing_padding:
        data += '=' * (4 - missing_padding)
    return base64.urlsafe_b64decode(data)


def calculate_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def calculate_file_hash(path: Path) -> Optional[str]:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def decode_mail_header(header_val) -> str:
    if not header_val:
        return ""
    try:
        result = ""
        for text, encoding in email.header.decode_header(header_val):
            if isinstance(text, bytes):
                result += dekodiere(text, encoding, errors='ignore')
            else:
                result += str(text)
        return einzeilig(result).strip()
    except (email.errors.HeaderParseError, LookupError, ValueError):
        return einzeilig(header_val).strip()


def normalize_message_id(raw: str) -> str:
    """Message-ID ohne spitze Klammern und Leerraum, klein geschrieben."""
    value = (raw or "").strip()
    match = re.search(r"<([^>]+)>", value)
    if match:
        value = match.group(1)
    return re.sub(r"\s+", "", value).lower()


def message_id_hash(raw: str) -> str:
    norm = normalize_message_id(raw)
    return calculate_hash(norm.encode("utf-8", "replace")) if norm else ""


def extract_order_id(text: str) -> str:
    """Bestell- oder Rechnungsnummer aus Betreff oder Text (nur mit Schlüsselwort)."""
    if not text or not isinstance(text, str):
        return ""
    patterns = [
        r'(?:Bestellnummer|Bestell-Nr\.?|Bestellnr\.?|Auftragsnummer|Auftrags-Nr\.?)\s*[:.]?\s*([A-Z0-9-]{5,20})',
        r'(?:Rechnungsnummer|Rechnungs-Nr\.?|Rechnung\s*Nr\.?)\s*[:.]?\s*([A-Z0-9-]{5,20})',
        r'(?:Order\s*#?|Order\s*ID|Order\s*Number|Order\s*No\.?)\s*[:.]?\s*([A-Z0-9-]{5,20})',
        r'(?:Invoice\s*#?|Invoice\s*ID|Invoice\s*Number)\s*[:.]?\s*([A-Z0-9-]{5,20})',
        r'(?:Reference\s*#?|Ref\.?\s*#?)\s*[:.]?\s*([A-Z0-9-]{5,20})',
        r'#\s*([0-9]{3}-[0-9]{7}-[0-9]{7})',
        r'(?:PO|SO)[#:\s]*([0-9A-Z]{10,20})',
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            result = match.group(1)
            if re.match(r'^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$', result, re.IGNORECASE):
                continue
            return sanitize_filename(result)
    return ""


def parse_mail_date(date_header: str) -> str:
    """Datum einer Mail als YYYY-MM-DD; heute, wenn unlesbar."""
    try:
        return email.utils.parsedate_to_datetime(str(date_header or "")).strftime("%Y-%m-%d")
    except (ValueError, TypeError, OverflowError, IndexError):
        return datetime.now().strftime("%Y-%m-%d")


def sender_label(profile_name: str, sender: str) -> str:
    """Kurzer Name des Rechnungsstellers für Betreff und Dateiname."""
    if profile_name and profile_name.strip():
        return profile_name.strip()
    name, addr = email.utils.parseaddr(sender or "")
    if name:
        return name
    domain = addr.split("@")[-1] if "@" in addr else ""
    parts = [p for p in domain.split(".") if p]
    return parts[-2].capitalize() if len(parts) >= 2 else "Beleg"


def speaking_filename(label: str, date_str: str, suffix: str = "") -> str:
    """z. B. ``Apple_2026-12-03.pdf``; ``suffix`` unterscheidet mehrere PDFs einer Mail."""
    stem = sanitize_filename(f"{label}_{date_str}{('_' + suffix) if suffix else ''}")
    return f"{stem}.pdf"


def speaking_subject(label: str, date_str: str, subject: str) -> str:
    """Betreff der Versandmail, z. B. ``Beleg Apple 2026-12-03: Ihre Rechnung``."""
    short = re.sub(r"\s+", " ", subject or "").strip()[:80]
    return einzeilig(f"Beleg {label} {date_str}" + (f": {short}" if short else ""))


def mask_address(address: str) -> str:
    """Adresse gekürzt für Anzeige und Protokoll: ``a1b2c3d4-…001@example.invalid``."""
    if not address or "@" not in address:
        return "…" if address else ""
    local, domain = address.rsplit("@", 1)
    if len(local) <= 4:
        shown = local[:1] + "…"
    elif len(local) <= 12:
        shown = local[:2] + "…" + local[-1:]
    else:
        shown = local[:9] + "…" + local[-3:]
    return f"{shown}@{domain}"


_ADDR_RE = re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def mask_addresses_in_text(text: str) -> str:
    """Alle Mailadressen in einem Text kürzen (Fehlermeldungen, Protokoll)."""
    return _ADDR_RE.sub(lambda m: mask_address(m.group(0)), text or "")


def anzahl(n: int, einzahl: str, mehrzahl: str, null: str = "keine") -> str:
    """Mengenangabe in ganzen Wörtern: „keine Belege“, „1 Beleg“, „3 Belege“ (statt „Beleg(e)“)."""
    if n == 0:
        return f"{null} {mehrzahl}"
    return f"1 {einzahl}" if n == 1 else f"{n} {mehrzahl}"
