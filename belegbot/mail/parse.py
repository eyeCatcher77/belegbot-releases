"""Mail zerlegen: Text/HTML, eingebettete cid-Bilder, Anhänge, Message-ID."""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from email.message import Message
from html import escape
from typing import List, Optional, Tuple

from belegbot.util import decode_mail_header, dekodiere

MAX_EINGEBETTET = 30 * 1024 * 1024         # Bilder im Mailtext zusammen; dasselbe Bild zählt bei jeder Verwendung


@dataclass
class Attachment:
    filename: str
    content_type: str
    data: bytes


def _decode_part(part: Message) -> Optional[str]:
    try:
        payload = part.get_payload(decode=True)
    except (AttributeError, TypeError):
        return None
    if not payload:
        return None
    return dekodiere(payload, part.get_content_charset())


def _is_attachment(part: Message) -> bool:
    disposition = str(part.get("Content-Disposition") or "").lower()
    return disposition.startswith("attachment") or bool(part.get_filename() and not disposition.startswith("inline"))


def get_body_parts(msg: Message) -> Tuple[Optional[str], Optional[str]]:
    """Erster HTML- und erster Text-Teil, die kein Anhang sind."""
    html_content = plain_content = None
    for part in msg.walk():
        if part.get_content_maintype() == "multipart" or _is_attachment(part):
            continue
        ctype = part.get_content_type()
        if ctype == "text/html" and html_content is None:
            html_content = _decode_part(part)
        elif ctype == "text/plain" and plain_content is None:
            plain_content = _decode_part(part)
    return html_content, plain_content


def get_message_body(msg: Message) -> str:
    """Bevorzugt HTML, sonst Text (roh). Für Filter und Rückwärtskompatibilität."""
    html_content, plain_content = get_body_parts(msg)
    return html_content or plain_content or ""


def body_as_html(msg: Message) -> str:
    """HTML-Teil unverändert, sonst Text escaped in ``<pre>``."""
    html_content, plain_content = get_body_parts(msg)
    if html_content:
        return html_content
    if plain_content:
        return f"<pre style=\"white-space: pre-wrap; font-family: inherit;\">{escape(plain_content)}</pre>"
    return ""


def body_text_for_filters(msg: Message) -> str:
    """Kleingeschriebener Text für Filterbegriffe (HTML-Tags entfernt)."""
    html_content, plain_content = get_body_parts(msg)
    text = plain_content or re.sub(r"<[^<>]+>", " ", html_content or "")
    return text.lower()


def embed_cid_images(html: str, msg: Message) -> str:
    """Ersetzt ``cid:``-Verweise durch data-URIs aus den Mail-Teilen (keine Fremdabrufe nötig)."""
    if "cid:" not in html.lower():
        return html
    images = {}
    for part in msg.walk():
        cid = part.get("Content-ID")
        if not cid or part.get_content_maintype() != "image":
            continue
        data = part.get_payload(decode=True)
        if data:
            images[str(cid).strip().strip("<>").lower()] = (part.get_content_type(), data)
    frei = MAX_EINGEBETTET

    def replace(match: re.Match) -> str:
        nonlocal frei
        quote, ref = match.group(1), match.group(2)
        found = images.get(ref.strip().lower())
        if not found or len(found[1]) > frei:
            return f"src={quote}{quote}"
        ctype, data = found
        frei -= len(data)
        return f"src={quote}data:{ctype};base64,{base64.b64encode(data).decode('ascii')}{quote}"

    return re.sub(r"src\s*=\s*([\"'])cid:([^\"']+)\1", replace, html, flags=re.IGNORECASE)


def iter_attachments(msg: Message) -> List[Attachment]:
    """Echte Anhänge (keine eingebetteten Bilder des HTML-Teils)."""
    result: List[Attachment] = []
    for part in msg.walk():
        if part.get_content_maintype() == "multipart" or not _is_attachment(part):
            continue
        filename = decode_mail_header(part.get_filename() or "")
        data = part.get_payload(decode=True)
        if not data:
            continue
        result.append(Attachment(filename or "anhang", part.get_content_type(), data))
    return result


def message_id(msg: Message) -> str:
    return str(msg.get("Message-ID") or "").strip()        # str: bei kaputten Bytes liefert email ein Header-Objekt
