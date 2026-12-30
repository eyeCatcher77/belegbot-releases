"""Anhang → PDF. PDF (auch ZUGFeRD) wird byte-gleich übernommen, nie neu geschrieben."""

from __future__ import annotations

import io
import logging
import re
import zipfile
from datetime import date, datetime
from html import escape
from pathlib import Path
from typing import List, Optional, Tuple

from belegbot.config import (
    IMAGE_ATTACHMENT_EXTENSIONS, LEGACY_ATTACHMENT_EXTENSIONS, PDF_ATTACHMENT_EXTENSIONS,
    XML_ATTACHMENT_EXTENSIONS,
)
from belegbot.render.base import PdfRenderer, build_document
from belegbot.xmlsicher import hat_dtd

logger = logging.getLogger(__name__)

# Grenzen gegen präparierte Anhänge (2d): kleine Datei, riesiger Inhalt
MAX_ENTPACKT = 200 * 1024 * 1024
MAX_ZELLEN = 200_000
MAX_PIXEL = 100_000_000
BILDFORMATE = ("PNG", "JPEG", "MPO", "BMP", "TIFF", "WEBP")     # nach Inhalt, nie EPS (startet Ghostscript)
ZU_GROSS = "zu groß zum Umwandeln, bitte manuell hochladen"

try:
    from PIL import Image, ImageOps
except ImportError:  # pragma: no cover
    Image = ImageOps = None

try:
    from openpyxl import load_workbook
except ImportError:  # pragma: no cover
    load_workbook = None

try:
    from docx import Document as DocxDocument
except ImportError:  # pragma: no cover
    DocxDocument = None

PDF, IMAGE, DOCX, XLSX, XML, LEGACY = "pdf", "image", "docx", "xlsx", "xml", "legacy_office"


def get_attachment_conversion_type(filename: str, content_type: str = "") -> Optional[str]:
    ext = Path(filename or "").suffix.lower()
    ctype = (content_type or "").lower()
    if ext in PDF_ATTACHMENT_EXTENSIONS or ctype == "application/pdf":
        return PDF
    if ext in IMAGE_ATTACHMENT_EXTENSIONS:
        return IMAGE
    if ext == ".docx":
        return DOCX
    if ext == ".xlsx":
        return XLSX
    if ext in XML_ATTACHMENT_EXTENSIONS or ctype in ("application/xml", "text/xml"):
        return XML
    if ext in LEGACY_ATTACHMENT_EXTENSIONS:
        return LEGACY
    return None


def format_attachment_cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        rendered = value.strftime("%Y-%m-%d %H:%M")
    elif isinstance(value, date):
        rendered = value.isoformat()
    else:
        rendered = str(value)
    return escape(rendered).replace("\n", "<br>")


def _pruefe_office(file_data: bytes) -> None:
    """Vor dem Öffnen: entpackte Größe begrenzen und XML mit DTD (Entitäten) ablehnen."""
    with zipfile.ZipFile(io.BytesIO(file_data)) as archiv:
        eintraege = archiv.infolist()
        if len(eintraege) > 5000 or sum(e.file_size for e in eintraege) > MAX_ENTPACKT:
            raise ValueError(f"Office-Datei ist {ZU_GROSS}")
        for eintrag in eintraege:
            if eintrag.filename.lower().endswith((".xml", ".rels")) and eintrag.file_size:
                with archiv.open(eintrag) as teil:
                    if hat_dtd(teil):
                        raise ValueError("Office-Datei enthält unzulässiges XML, bitte manuell hochladen")


def render_docx_attachment_html(file_data: bytes) -> str:
    if DocxDocument is None:
        raise RuntimeError("python-docx nicht installiert")
    _pruefe_office(file_data)
    document = DocxDocument(io.BytesIO(file_data))
    blocks: List[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        style_name = (paragraph.style.name or "").lower() if paragraph.style else ""
        heading = re.search(r"heading\s*(\d+)", style_name)
        if heading:
            level = max(1, min(6, int(heading.group(1))))
            blocks.append(f"<h{level}>{format_attachment_cell(text)}</h{level}>")
        else:
            blocks.append(f"<p>{format_attachment_cell(text)}</p>")
    for table in document.tables:
        rows = []
        for row_index, row in enumerate(table.rows):
            tag = "th" if row_index == 0 else "td"
            cells = "".join(f"<{tag}>{format_attachment_cell(c.text.strip()) or '&nbsp;'}</{tag}>" for c in row.cells)
            rows.append(f"<tr>{cells}</tr>")
        if rows:
            blocks.append(f"<table border='1' cellspacing='0' cellpadding='4'>{''.join(rows)}</table>")
    return "".join(blocks) or "<p>(Leeres Dokument)</p>"


def render_xlsx_attachment_html(file_data: bytes) -> str:
    if load_workbook is None:
        raise RuntimeError("openpyxl nicht installiert")
    _pruefe_office(file_data)
    # Nur lesend: zeilenweise statt ganz im Speicher, verbundene Bereiche werden nicht aufgefüllt
    workbook = load_workbook(io.BytesIO(file_data), data_only=True, read_only=True)
    sections: List[str] = []
    zellen = 0
    try:
        for sheet in workbook.worksheets:
            sections.append(f"<h2>{escape(sheet.title)}</h2>")
            sheet.reset_dimensions()              # die Maßangabe in der Datei kann falsch sein
            rows = []
            for zeile in sheet.iter_rows(values_only=True):
                zellen += max(1, len(zeile))
                if zellen > MAX_ZELLEN:
                    raise ValueError(f"Tabelle ist {ZU_GROSS}")
                if any(c not in (None, "") for c in zeile):
                    rows.append(tuple(zeile))
            if not rows:
                sections.append("<p><em>Leeres Blatt</em></p>")
                continue
            html_rows = ["<tr>" + "".join(f"<th>{format_attachment_cell(c) or '&nbsp;'}</th>" for c in rows[0]) + "</tr>"]
            html_rows += ["<tr>" + "".join(f"<td>{format_attachment_cell(c) or '&nbsp;'}</td>" for c in r) + "</tr>"
                          for r in rows[1:]]
            sections.append(f"<table border='1' cellspacing='0' cellpadding='4'>{''.join(html_rows)}</table>")
    finally:
        workbook.close()
    return "".join(sections) or "<p>(Leere Arbeitsmappe)</p>"


def image_to_pdf(file_data: bytes, output_path: Path) -> None:
    if Image is None:
        raise RuntimeError("Pillow nicht installiert")
    with Image.open(io.BytesIO(file_data), formats=BILDFORMATE) as img:
        if img.width * img.height > MAX_PIXEL:
            raise ValueError(f"Bild ist {ZU_GROSS}")
        try:
            img = ImageOps.exif_transpose(img)
        except Exception:  # noqa: BLE001 – defekte EXIF-Daten: Bild ungedreht nutzen  # nosec B110
            pass
        has_alpha = (img.mode in {"RGBA", "LA", "PA"}
                     or (img.mode == "P" and "transparency" in img.info)
                     or "A" in img.getbands())
        if has_alpha:
            rgba = img.convert("RGBA")
            background = Image.new("RGB", rgba.size, (255, 255, 255))
            background.paste(rgba, mask=rgba.getchannel("A"))
            img = background
        elif img.mode != "RGB":
            img = img.convert("RGB")
        img.save(output_path, "PDF", resolution=150.0)


def convert_attachment(file_data: bytes, source_name: str, output_path: Path,
                       renderer: PdfRenderer, content_type: str = "") -> Tuple[bool, str]:
    """(erfolgreich, Meldung). XML und Altformate werden nicht umgewandelt (→ manuell)."""
    kind = get_attachment_conversion_type(source_name, content_type)
    output_path = Path(output_path)
    try:
        if kind == PDF:
            if b"%PDF-" not in file_data[:1024]:
                return False, "Der Anhang heißt PDF, ist aber keine PDF-Datei"
            output_path.write_bytes(file_data)  # byte-gleich, ZUGFeRD bleibt erhalten
            return True, "PDF-Anhang unverändert übernommen"
        if kind == IMAGE:
            image_to_pdf(file_data, output_path)
            return output_path.is_file() and output_path.stat().st_size > 0, "Bild-Anhang umgewandelt"
        if kind in (DOCX, XLSX):
            html = render_docx_attachment_html(file_data) if kind == DOCX else render_xlsx_attachment_html(file_data)
            result = renderer.render(build_document(html), output_path)
            return result.ok, f"{kind.upper()}-Anhang umgewandelt" if result.ok else result.detail
        if kind in (XML, LEGACY):
            return False, "bitte manuell hochladen"
        return False, f"Dateityp {Path(source_name or '').suffix or '(ohne Endung)'} wird nicht unterstützt"
    except Exception as exc:  # noqa: BLE001 – defekte Anhänge dürfen den Lauf nicht stoppen
        logger.warning("Anhang nicht umwandelbar (%s): %s", source_name, exc)
        output_path.unlink(missing_ok=True)
        return False, str(exc)
