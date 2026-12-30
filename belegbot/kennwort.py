"""Kennwort des Einrichtungsbereichs: nur als PBKDF2-Hash mit zufälligem Salz, kein Generalschlüssel.

Vergessen: ``BelegBot.exe --einrichtung-kennwort-zuruecksetzen`` löscht nur den Hash (Einstellungen bleiben);
beim nächsten Öffnen des Einrichtungsbereichs wird ein neues Kennwort festgelegt (siehe docs/TECHNIK.md).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os

ALGO = "pbkdf2_sha256"
ITERATIONS = 600_000
MIN_LENGTH = 8


def hash_password(password: str, iterations: int = ITERATIONS) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "$".join([ALGO, str(iterations), base64.b64encode(salt).decode(), base64.b64encode(digest).decode()])


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt, digest = stored.split("$")
        if algo != ALGO:
            return False
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), base64.b64decode(salt), int(iterations))
        return hmac.compare_digest(candidate, base64.b64decode(digest))
    except (ValueError, TypeError):
        return False


def check_new_password(password: str, repeat: str) -> str:
    """Leerer Text = in Ordnung, sonst der Grund in Klartext."""
    if len(password) < MIN_LENGTH:
        return f"Das Kennwort muss mindestens {MIN_LENGTH} Zeichen lang sein."
    if password != repeat:
        return "Die beiden Eingaben stimmen nicht überein."
    return ""
