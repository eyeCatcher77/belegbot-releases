"""HTML-Aufbereitung für den Druck: Bereinigung, Mail-Kopf, CSP (übernommen und neu)."""

from __future__ import annotations

import email

from belegbot.mail.parse import body_as_html, embed_cid_images
from belegbot.render.base import CSP, build_document, sanitize_mail_html
from tests.mailservers import build_mail

PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")


# ---------- übernommen ----------

def test_sanitizer_removes_script_end_tags_with_spaces():
    cleaned = sanitize_mail_html("<p>OK</p><script>alert(1)</script ><p>Done</p>")
    assert "<p>OK</p>" in cleaned and "<p>Done</p>" in cleaned
    assert "alert(1)" not in cleaned and "<script" not in cleaned.lower()


def test_sanitizer_keeps_cid_reference_for_embedding_but_removes_script():
    cleaned = sanitize_mail_html('<p>OK</p><script type="text/javascript">alert(1)</script ><img src="data:image/png;base64,AA">')
    assert "<p>OK</p>" in cleaned and "data:image/png" in cleaned
    assert "alert(1)" not in cleaned


def test_sender_with_angle_brackets_is_escaped():
    doc = build_document("<p>Inhalt</p>", {"sender": "Shop <noreply@shop.example.com>", "subject": "x", "date": "2026-01-15"})
    assert "&lt;noreply@shop.example.com&gt;" in doc
    assert "<noreply@shop.example.com>" not in doc


def test_subject_with_ampersand_is_escaped():
    doc = build_document("<p>Inhalt</p>", {"sender": "a", "subject": "Rechnung für Artikel A & B", "date": ""})
    assert "Artikel A &amp; B" in doc


def test_subject_with_angle_brackets_is_escaped():
    doc = build_document("<p>Inhalt</p>", {"sender": "a", "subject": "Preis < 10 EUR > Aktionsware", "date": ""})
    assert "Preis &lt; 10 EUR &gt; Aktionsware" in doc


def test_backslash_in_sender_does_not_duplicate_body_tag():
    doc = build_document("<html><body><p>Test</p></body></html>",
                         {"sender": r"CORP\1administrator", "subject": "Rechnung", "date": "2026-01-01"})
    assert doc.lower().count("<body>") == 1
    assert "CORP\\1administrator" in doc


def test_plain_text_special_chars_are_escaped():
    msg = email.message_from_bytes(build_mail(text="Preis < 10 EUR & Steuer > 0"))
    result = body_as_html(msg)
    assert "&lt;" in result and "&gt;" in result and "&amp;" in result
    assert "< 10" not in result


def test_html_body_is_returned_unescaped():
    msg = email.message_from_bytes(build_mail(html="<p>Hello <b>World</b></p>"))
    assert body_as_html(msg).strip() == "<p>Hello <b>World</b></p>"


# ---------- neu ----------

def test_document_has_csp_against_external_requests():
    doc = build_document("<p>x</p>")
    assert f'content="{CSP}"' in doc
    assert "default-src 'none'" in CSP and "img-src data:" in CSP


def test_external_images_lose_src_and_data_images_stay():
    cleaned = sanitize_mail_html('<img src="https://tracker.example.com/p.gif"><img src="data:image/png;base64,AA">')
    assert "tracker.example.com" not in cleaned
    assert 'src="data:image/png;base64,AA"' in cleaned


def test_stylesheet_links_imports_and_css_urls_are_removed():
    cleaned = sanitize_mail_html('<link rel="stylesheet" href="https://x.example.com/a.css">'
                                 '<style>@import url(https://x.example.com/b.css); .a{background:url(https://x.example.com/c.png)}</style>')
    assert "x.example.com" not in cleaned
    assert "<style>" in cleaned  # Inline-CSS bleibt für das Layout


def test_head_styles_are_kept_and_body_inner_used():
    doc = build_document("<html><head><style>.preis{color:red}</style></head><body><p class='preis'>9,99</p></body></html>",
                         {"sender": "a", "subject": "b", "date": "c"})
    assert ".preis{color:red}" in doc and "9,99" in doc
    assert doc.count("<head>") == 1


def test_cid_images_are_embedded_as_data_uri():
    raw = build_mail(html='<p>Logo</p><img src="cid:logo123">', inline_images=[("logo123", PNG_1PX)])
    msg = email.message_from_bytes(raw)
    html = embed_cid_images(body_as_html(msg), msg)
    assert 'src="data:image/png;base64,' in html
    assert "cid:" not in html


def test_unknown_cid_is_neutralised():
    msg = email.message_from_bytes(build_mail(html='<img src="cid:fehlt">'))
    assert "cid:" not in embed_cid_images(body_as_html(msg), msg)
