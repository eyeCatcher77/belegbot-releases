"""Mail zerlegen: Anhänge, eingebettete Bilder, Message-ID, Filtertext (neu)."""

from __future__ import annotations

import email

from belegbot.mail.parse import body_text_for_filters, iter_attachments, message_id
from belegbot.util import message_id_hash, normalize_message_id
from tests.mailservers import build_mail
from tests.test_render import PNG_1PX


def test_attachments_exclude_inline_cid_images():
    raw = build_mail(html='<img src="cid:logo">', inline_images=[("logo", PNG_1PX)],
                     attachments=[("rechnung.pdf", b"%PDF-1.4 x", "application/pdf")])
    names = [a.filename for a in iter_attachments(email.message_from_bytes(raw))]
    assert names == ["rechnung.pdf"]


def test_attachment_filename_with_umlauts_is_decoded():
    raw = build_mail(attachments=[("Gebührenübersicht.pdf", b"%PDF-1.4 x", "application/pdf")])
    assert iter_attachments(email.message_from_bytes(raw))[0].filename == "Gebührenübersicht.pdf"


def test_message_id_normalised_and_hashed():
    msg = email.message_from_bytes(build_mail(message_id="<ABC.123@Shop.Example.com>"))
    assert normalize_message_id(message_id(msg)) == "abc.123@shop.example.com"
    assert message_id_hash(" <abc.123@shop.example.com> ") == message_id_hash(message_id(msg))
    assert message_id_hash("") == ""


def test_filter_text_strips_html_tags():
    msg = email.message_from_bytes(build_mail(text=None, html="<p>Ihre <b>Rechnung</b></p>"))
    assert "ihre" in body_text_for_filters(msg) and "<b>" not in body_text_for_filters(msg)
