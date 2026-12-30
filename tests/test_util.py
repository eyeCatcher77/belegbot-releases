"""Hilfsfunktionen (übernommen aus test_helpers.py des Ausgangsrepos)."""

import os
import tempfile
import unittest
from datetime import datetime

from belegbot.util import (
    calculate_file_hash, calculate_hash, decode_mail_header, format_imap_date, safe_b64decode, sanitize_filename,
)


class TestSanitizeFilename(unittest.TestCase):

    def test_basic(self):
        self.assertEqual(sanitize_filename("invoice.pdf"), "invoice.pdf")

    def test_special_chars(self):
        result = sanitize_filename('Rechnung<>:"/\\|?*.pdf')
        self.assertNotIn("<", result)
        self.assertNotIn(">", result)
        self.assertNotIn(":", result)
        self.assertTrue(result.endswith(".pdf"))

    def test_only_invalid_chars_falls_back_to_unnamed(self):
        self.assertEqual(sanitize_filename('<>:"/\\|?*'), "unnamed")

    def test_spaces(self):
        result = sanitize_filename("my   file   name.pdf")
        self.assertNotIn("  ", result)

    def test_empty(self):
        self.assertEqual(sanitize_filename(""), "unnamed")
        self.assertEqual(sanitize_filename(None), "unnamed")

    def test_max_length(self):
        long_name = "x" * 200 + ".pdf"
        result = sanitize_filename(long_name)
        self.assertLessEqual(len(result), 120)


class TestFormatImapDate(unittest.TestCase):

    def test_basic(self):
        dt = datetime(2026, 3, 8)
        self.assertEqual(format_imap_date(dt), "08-Mar-2026")

    def test_january(self):
        dt = datetime(2026, 1, 1)
        self.assertEqual(format_imap_date(dt), "01-Jan-2026")

    def test_december(self):
        dt = datetime(2025, 12, 31)
        self.assertEqual(format_imap_date(dt), "31-Dec-2025")

    def test_english_month_names(self):
        """Stellt sicher dass Monatsnamen IMMER englisch sind (nicht locale-abhaengig)."""
        for month in range(1, 13):
            result = format_imap_date(datetime(2026, month, 15))
            month_part = result.split("-")[1]
            self.assertIn(month_part, ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                                        "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])


class TestSafeB64Decode(unittest.TestCase):

    def test_empty(self):
        self.assertEqual(safe_b64decode(""), b"")
        self.assertEqual(safe_b64decode(None), b"")

    def test_valid(self):
        import base64
        original = b"Hello World"
        encoded = base64.urlsafe_b64encode(original).decode()
        self.assertEqual(safe_b64decode(encoded), original)

    def test_missing_padding(self):
        import base64
        original = b"Test Data"
        encoded = base64.urlsafe_b64encode(original).decode().rstrip("=")
        self.assertEqual(safe_b64decode(encoded), original)

    def test_whitespace_in_base64(self):
        import base64
        original = b"Test"
        encoded = base64.urlsafe_b64encode(original).decode()
        # Simuliere Newlines wie in E-Mails
        encoded_with_newlines = encoded[:2] + "\n" + encoded[2:]
        self.assertEqual(safe_b64decode(encoded_with_newlines), original)


class TestCalculateHash(unittest.TestCase):

    def test_basic(self):
        result = calculate_hash(b"test")
        self.assertEqual(len(result), 64)

    def test_deterministic(self):
        self.assertEqual(calculate_hash(b"abc"), calculate_hash(b"abc"))

    def test_different_input(self):
        self.assertNotEqual(calculate_hash(b"abc"), calculate_hash(b"def"))


class TestCalculateFileHash(unittest.TestCase):

    def test_existing_file(self):
        with tempfile.NamedTemporaryFile(delete=False, suffix=".txt") as f:
            f.write(b"test content for hashing")
            path = f.name
        try:
            result = calculate_file_hash(path)
            self.assertIsNotNone(result)
            self.assertEqual(len(result), 64)
        finally:
            os.unlink(path)

    def test_nonexistent(self):
        self.assertIsNone(calculate_file_hash("/nonexistent/path.txt"))

    def test_deterministic(self):
        with tempfile.NamedTemporaryFile(delete=False, suffix=".txt") as f:
            f.write(b"deterministic content")
            path = f.name
        try:
            self.assertEqual(calculate_file_hash(path), calculate_file_hash(path))
        finally:
            os.unlink(path)


class TestDecodeMailHeader(unittest.TestCase):

    def test_plain_text(self):
        self.assertEqual(decode_mail_header("Hello"), "Hello")

    def test_empty(self):
        self.assertEqual(decode_mail_header(""), "")
        self.assertEqual(decode_mail_header(None), "")

