"""Anhang → PDF (übernommen) sowie PDF/ZUGFeRD byte-gleich, XML und Altformate → manuell (neu)."""

from __future__ import annotations

import io

from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter

from belegbot.convert import convert_attachment, get_attachment_conversion_type
from belegbot.render.fake import FakeRenderer
from belegbot.util import extract_order_id, sanitize_filename


def zugferd_pdf() -> bytes:
    """Erfundenes PDF mit eingebetteter Rechnungs-XML (ZUGFeRD-Prinzip)."""
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    writer.add_attachment("factur-x.xml", b"<?xml version='1.0'?><rsm:CrossIndustryInvoice>TEST</rsm:CrossIndustryInvoice>")
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


# ---------- übernommen ----------

def test_attachment_type_detection():
    assert get_attachment_conversion_type("invoice.pdf") == "pdf"
    assert get_attachment_conversion_type("scan.PNG") == "image"
    assert get_attachment_conversion_type("report.docx") == "docx"
    assert get_attachment_conversion_type("table.xlsx") == "xlsx"
    assert get_attachment_conversion_type("legacy.xls") == "legacy_office"
    assert get_attachment_conversion_type("archive.zip") is None


def test_convert_xlsx_attachment_uses_html_pipeline(tmp_path):
    from openpyxl import Workbook
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Rechnungen"
    sheet.append(["Bestellung", "Betrag"])
    sheet.append(["A-100", 19.99])
    buf = io.BytesIO()
    workbook.save(buf)
    renderer = FakeRenderer()
    ok, message = convert_attachment(buf.getvalue(), "rechnung.xlsx", tmp_path / "a.pdf", renderer)
    assert ok and "XLSX" in message
    assert "Bestellung" in renderer.calls[0] and "A-100" in renderer.calls[0]


def test_legacy_attachment_is_reported_for_manual_upload(tmp_path):
    ok, message = convert_attachment(b"\xd0\xcf\x11\xe0", "alt.doc", tmp_path / "a.pdf", FakeRenderer())
    assert not ok and "manuell" in message
    assert not (tmp_path / "a.pdf").exists()


def test_palette_image_with_transparency_composites_on_white(tmp_path):
    im = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle([10, 10, 22, 22], fill=(255, 0, 0, 255))
    buf = io.BytesIO()
    im.convert("P").save(buf, format="PNG")
    ok, msg = convert_attachment(buf.getvalue(), "logo.png", tmp_path / "t.pdf", FakeRenderer())
    assert ok, msg
    img = PdfReader(str(tmp_path / "t.pdf")).pages[0].images[0].image
    assert min(img.getpixel((0, 0))) > 220
    fg = img.getpixel((16, 16))
    assert fg[0] > 180 and fg[1] < 80


def test_exif_orientation_is_transposed(tmp_path):
    im = Image.new("RGB", (100, 200), (255, 255, 255))
    exif = im.getexif()
    exif[0x0112] = 6
    buf = io.BytesIO()
    im.save(buf, format="JPEG", exif=exif)
    ok, msg = convert_attachment(buf.getvalue(), "receipt.jpg", tmp_path / "e.pdf", FakeRenderer())
    assert ok, msg
    assert PdfReader(str(tmp_path / "e.pdf")).pages[0].images[0].image.size == (200, 100)


def test_sanitize_filename_prevents_directory_traversal():
    for name in ("..", ".", "...", "../", "..\\"):
        assert sanitize_filename(name) == "unnamed"


def test_sanitize_filename_windows_reserved_and_trailing_dots():
    assert sanitize_filename("invoice.pdf.") == "invoice.pdf"
    assert sanitize_filename("invoice.pdf ") == "invoice.pdf"
    assert sanitize_filename("CON") == "_CON"
    assert sanitize_filename("aux.pdf") == "_aux.pdf"
    assert sanitize_filename("nul.txt") == "_nul.txt"


def test_extract_order_id_resilience():
    assert extract_order_id(None) == ""
    assert extract_order_id("") == ""
    assert extract_order_id(12345) == ""
    assert extract_order_id(["Bestellnummer: 12345"]) == ""
    assert extract_order_id("Bestellnummer: ABC-12345") == "ABC-12345"
    assert extract_order_id("Auftrags-Nr. XYZ-98765") == "XYZ-98765"


def test_sanitize_filename_clock_device_name():
    for name in ("CLOCK$.pdf", "clock$", "clock$.txt", "NUL.txt", "CON"):
        assert sanitize_filename(name).startswith("_")


# ---------- neu ----------

def test_pdf_attachment_is_written_byte_identical(tmp_path):
    data = b"%PDF-1.7\n" + bytes(range(256)) + b"\n%%EOF\n"
    ok, _ = convert_attachment(data, "rechnung.pdf", tmp_path / "r.pdf", FakeRenderer())
    assert ok and (tmp_path / "r.pdf").read_bytes() == data


def test_zugferd_pdf_keeps_embedded_xml(tmp_path):
    data = zugferd_pdf()
    ok, _ = convert_attachment(data, "rechnung.pdf", tmp_path / "z.pdf", FakeRenderer())
    assert ok and (tmp_path / "z.pdf").read_bytes() == data
    assert "factur-x.xml" in PdfReader(str(tmp_path / "z.pdf")).attachments


def test_xml_invoice_is_reported_for_manual_upload(tmp_path):
    assert get_attachment_conversion_type("xrechnung.xml") == "xml"
    assert get_attachment_conversion_type("rechnung", "application/xml") == "xml"
    ok, message = convert_attachment(b"<Invoice/>", "xrechnung.xml", tmp_path / "x.pdf", FakeRenderer())
    assert not ok and "manuell" in message


def test_broken_image_does_not_raise(tmp_path):
    ok, message = convert_attachment(b"kein bild", "scan.png", tmp_path / "b.pdf", FakeRenderer())
    assert not ok and message
    assert not (tmp_path / "b.pdf").exists()
