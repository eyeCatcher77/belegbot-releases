"""Sprechender Betreff und Dateiname und gekürzte Adressen."""

from __future__ import annotations

from belegbot.util import mask_address, mask_addresses_in_text, sender_label, speaking_filename, speaking_subject


def test_speaking_filename_from_profile_and_date():
    assert speaking_filename("Apple", "2026-12-03") == "Apple_2026-12-03.pdf"
    assert speaking_filename("Apple", "2026-12-03", "2") == "Apple_2026-12-03_2.pdf"


def test_speaking_filename_is_sanitized():
    assert speaking_filename('Shop: "A/B"', "2026-12-03") == "Shop_A_B_2026-12-03.pdf"


def test_sender_label_falls_back_to_display_name_or_domain():
    assert sender_label("", "Mein Shop <rechnung@shop.example.com>") == "Mein Shop"
    assert sender_label("", "rechnung@shop.example.com") == "Example"
    assert sender_label("Apple", "irgendwer@example.com") == "Apple"


def test_speaking_subject_contains_label_date_and_short_subject():
    subject = speaking_subject("Apple", "2026-12-03", "Ihre Rechnung\n von Apple " + "x" * 200)
    assert subject.startswith("Beleg Apple 2026-12-03: Ihre Rechnung von Apple")
    assert len(subject) < 120


def test_mask_address_shortens_local_part():
    masked = mask_address("a1b2c3d4-1111-2222-3333-444444444001@ziel.example.invalid")
    assert masked == "a1b2c3d4-…001@ziel.example.invalid"
    assert mask_address("ab@example.com") == "a…@example.com"


def test_mask_addresses_in_text():
    text = mask_addresses_in_text("550 an a1b2c3d4-1111-2222-3333-444444444001@ziel.example.invalid abgelehnt")
    assert "1111-2222" not in text and "@ziel.example.invalid" in text
