"""IMAP: Suche, Abruf nur lesend, Fehlerpfade (übernommen) und Abruf gegen pymap (neu)."""

from __future__ import annotations

import email
import imaplib
from email import message as email_message
from unittest.mock import MagicMock, patch

import pytest

from belegbot.mail.filters import check_message_filters
from belegbot.mail.imap_fetch import (
    build_imap_search_args, connect_imap, fetch_messages, get_imap_folders, uid_search_profile,
)
from belegbot.mail.parse import get_message_body
from belegbot.models import AppSettings, InvoiceProfile, MailAccount
from belegbot.pipeline import collect
from tests.conftest import make_account, make_context, make_profile
from tests.mailservers import IMAP_LOGIN_SECRET, build_mail

PW = "test" + "geheim"


def _account(port=993):
    return MailAccount(id="acc1", name="Test", email="user@example.com", imap_host="imap.example.com",
                       imap_port=port)


def _profile(sender="", subject="", **kw):
    return InvoiceProfile(id="p", name="Shop", account_id="acc1", sender_filter=sender, subject_filter=subject, **kw)


def _settings():
    settings = AppSettings()
    settings.date_filter_months = 0  # sonst steht ein datumsabhängiges SINCE vor den Argumenten
    return settings


class FakeMail:
    """Kodiert str-Argumente wie imaplib (ASCII, mit UTF8=ACCEPT UTF-8); Literal über .literal."""

    def __init__(self, hits=None, utf8=False, fetch_result=None):
        self.hits, self.utf8_enabled, self.literal = hits or {}, utf8, None
        self.capabilities = ()
        self.searches, self.fetched, self.selected = [], [], []
        self.fetch_result = fetch_result
        self.closed = False

    def list(self):
        return "OK", [b'(\\HasNoChildren) "/" INBOX']

    def select(self, folder, readonly=False):
        self.selected.append((folder, readonly))
        return "OK", [b"1"]

    def uid(self, command, *args):
        encoding = "utf-8" if self.utf8_enabled else "ascii"
        for arg in args:
            if isinstance(arg, str):
                bytes(arg, encoding)
        if command == "fetch" and args[1] == "(RFC822.SIZE)":       # Größenabfrage vor dem Laden (2d)
            return "OK", [None]
        if command == "fetch":
            self.fetched.append((args[0], args[1]))
            return "OK", self.fetch_result if self.fetch_result is not None else [None]
        literal, self.literal = self.literal, None
        self.searches.append((args, literal))
        values = [literal.decode("utf-8")] if literal is not None else []
        values += [a.strip('"') for a in args if isinstance(a, str) and a.startswith('"')]
        matched = set()
        for value in values:
            matched |= set(self.hits.get(value, []))
        if len(values) > 1 and "OR" not in args:
            matched = set.intersection(*(set(self.hits.get(v, [])) for v in values))
        return "OK", [b" ".join(sorted(matched, key=int))]

    def logout(self):
        pass

    def shutdown(self):
        self.closed = True


def _fetch_all(mail, profile, log=None):
    return list(fetch_messages(_account(), PW, [profile], _settings(), log=log or (lambda s: None),
                               connect=lambda a, p: mail))


# ---------- übernommen: Suchargumente ----------

@pytest.mark.parametrize("sender,subject,expected", [
    ("amazon.de", "", ["FROM", '"amazon.de"']),
    ("amazon.de, amazon.com", "", ["OR", "FROM", '"amazon.de"', "FROM", '"amazon.com"']),
    ("a.de, b.de, c.de", "", ["OR", "FROM", '"a.de"', "OR", "FROM", '"b.de"', "FROM", '"c.de"']),
    ("", "Rechnung", ["SUBJECT", '"Rechnung"']),
    ("", "Rechnung, Invoice", ["OR", "SUBJECT", '"Rechnung"', "SUBJECT", '"Invoice"']),
    ("shop@example.com", "Rechnung", ["FROM", '"shop@example.com"', "SUBJECT", '"Rechnung"']),
    ("a.de, b.de", "R, I", ["OR", "FROM", '"a.de"', "FROM", '"b.de"', "OR", "SUBJECT", '"R"', "SUBJECT", '"I"']),
    ("a.de, b.de", "Rechnung", ["OR", "FROM", '"a.de"', "FROM", '"b.de"', "SUBJECT", '"Rechnung"']),
])
def test_build_imap_search_args(sender, subject, expected):
    assert build_imap_search_args(_profile(sender, subject), _settings()) == expected


def test_build_imap_search_args_multi_subject_no_drop():
    args = build_imap_search_args(_profile(subject="Rechnung, Invoice, Beleg"), _settings())
    assert args.count("OR") == 2
    assert {'"Rechnung"', '"Invoice"', '"Beleg"'} <= set(args)


# ---------- übernommen: Umlaute ----------

def test_imap_search_with_umlaut_subject_works():
    mail = FakeMail({"Rückerstattung": [b"4", b"9"]})
    _fetch_all(mail, _profile(subject="Rückerstattung"))
    assert [uid for uid, _ in mail.fetched] == [b"4", b"9"]


def test_imap_search_umlaut_sender_or_group_and_subject():
    mail = FakeMail({"Müller GmbH": [b"1", b"2"], "shop.example": [b"3"], "Rechnung": [b"2", b"3", b"8"]})
    typ, data = uid_search_profile(mail, _profile("Müller GmbH, shop.example", "Rechnung"), _settings())
    assert typ == "OK" and data == [b"2 3"]  # (Müller ODER shop) UND Rechnung


# ---------- übernommen: Verbindung und Abruf ----------

def test_imap_connect_success():
    mock_mail = MagicMock(capabilities=())
    with patch("imaplib.IMAP4_SSL", return_value=mock_mail):
        connect_imap(_account(), PW)
    mock_mail.login.assert_called_once_with("user@example.com", PW)


def test_imap_connect_no_password(tmp_path):
    lines = []
    ctx = make_context(tmp_path)
    ctx.secrets.passwords.clear()
    ctx.log = lines.append
    assert collect(ctx) == []
    assert any("kein Kennwort" in line for line in lines)


def test_imap_connect_auth_error(tmp_path):
    lines = []

    def failing_fetch(*a, **k):
        raise imaplib.IMAP4.error("[AUTHENTICATIONFAILED] Invalid credentials")
        yield  # macht die Funktion zum Generator

    ctx = make_context(tmp_path, fetch=failing_fetch)
    ctx.log = lines.append
    collect(ctx)
    assert any("Anmeldung abgelehnt" in line for line in lines)


def test_shutdown_called_on_login_error():
    mock_mail = MagicMock()
    mock_mail.login.side_effect = imaplib.IMAP4.error("LOGIN failed")
    with patch("imaplib.IMAP4_SSL", return_value=mock_mail), pytest.raises(imaplib.IMAP4.error):
        connect_imap(_account(), PW)
    mock_mail.shutdown.assert_called_once()


def test_shutdown_called_on_success():
    mail = FakeMail()
    _fetch_all(mail, _profile(subject="Rechnung"))
    assert mail.closed


def test_uid_called_not_msn():
    mail = FakeMail()
    mail.search = MagicMock()
    _fetch_all(mail, _profile(subject="Rechnung"))
    mail.search.assert_not_called()
    assert mail.searches


def test_uid_nil_response_guard():
    lines = []
    mail = FakeMail({"Rechnung": [b"42"]}, fetch_result=[None])
    assert _fetch_all(mail, _profile(subject="Rechnung"), lines.append) == []
    assert any("Keine Daten" in line for line in lines)


def test_imap_message_body_charset():
    raw_body = "Rechnung für Müller & Söhne GmbH".encode("iso-8859-1")
    part = email_message.Message()
    part["Content-Type"] = 'text/plain; charset="iso-8859-1"'

    class FakeMsg:
        def walk(self):
            return [part]

    with patch.object(type(part), "get_payload", return_value=raw_body):
        result = get_message_body(FakeMsg())
    assert "Müller" in result and "Söhne" in result


# ---------- übernommen: Inhaltsfilter ----------

def test_filter_messages_blacklist():
    profile = _profile(blacklist="newsletter,werbung")
    assert check_message_filters(profile, "Dein Newsletter", "")
    assert check_message_filters(profile, "Rechnung", "tolle werbung hier")


def test_filter_messages_passes():
    profile = _profile(blacklist="newsletter", body_must_contain="rechnung")
    assert check_message_filters(profile, "Ihre Rechnung bei Shop", "ihre rechnung ist beigefuegt") is None


def test_filter_messages_body_must_contain_fails():
    profile = _profile(body_must_contain="rechnung,invoice")
    assert check_message_filters(profile, "Hallo", "keine relevanten inhalte hier")


# ---------- neu: nur lesend ----------

def test_fetch_uses_readonly_select_and_body_peek():
    mail = FakeMail({"Rechnung": [b"7"]}, fetch_result=[(b"7 (BODY[] {3}", b"abc"), b")"])
    result = _fetch_all(mail, _profile(subject="Rechnung"))
    assert mail.selected == [("INBOX", True)]
    assert mail.fetched == [(b"7", "(INTERNALDATE BODY.PEEK[])")]
    assert result[0][1] == b"abc"


def test_folders_skip_spam_sent_and_trash():
    mail = MagicMock()
    mail.list.return_value = ("OK", [b'(\\HasNoChildren) "/" INBOX', b'(\\Junk) "/" Spam',
                                     b'(\\Sent) "/" "Gesendet"', b'(\\Trash) "/" Papierkorb',
                                     b'(\\HasNoChildren) "/" "Rechnungen 2026"'])
    assert get_imap_folders(mail, "imap.example.com") == ["INBOX", "Rechnungen 2026"]


# ---------- neu: gegen pymap (127.0.0.1) ----------

def _pymap_account(server):
    return make_account(imap_port=server.port)


def test_pymap_fetch_finds_mail_and_leaves_it_unread(imap_server):
    imap_server.append(build_mail(subject="Ihre Rechnung PYMAP-1", message_id="<pymap-1@shop.example.com>"))
    profile = make_profile(subject_filter="PYMAP-1", sender_filter="")
    found = list(fetch_messages(_pymap_account(imap_server), IMAP_LOGIN_SECRET, [profile], AppSettings()))
    assert len(found) == 1
    assert email.message_from_bytes(found[0][1])["Subject"] == "Ihre Rechnung PYMAP-1"
    conn = imap_server.client()
    try:
        conn.select("INBOX", readonly=True)
        _, data = conn.uid("search", None, "SUBJECT", '"PYMAP-1"')
        uid = data[0].split()[-1]
        _, flags = conn.uid("fetch", uid, "(FLAGS)")
    finally:
        conn.logout()
    assert b"\\Seen" not in flags[0]


def test_pymap_umlaut_search_uses_charset_fallback(imap_server):
    imap_server.append(build_mail(subject="Rückerstattung Abo", message_id="<pymap-2@shop.example.com>"))
    imap_server.append(build_mail(subject="Ihre Rechnung", message_id="<pymap-3@shop.example.com>"))
    profile = make_profile(subject_filter="Rückerstattung", sender_filter="")
    found = list(fetch_messages(_pymap_account(imap_server), IMAP_LOGIN_SECRET, [profile], AppSettings()))
    subjects = [email.message_from_bytes(raw)["Subject"] for _, raw in found]
    assert any("Abo" in str(s) for s in subjects)
    assert not any(str(s) == "Ihre Rechnung" for s in subjects)


def test_pymap_wrong_password_is_explained(tmp_path, imap_server):
    lines = []
    ctx = make_context(tmp_path, accounts=[_pymap_account(imap_server)])
    ctx.secrets.passwords["acc-1"] = "falsch" + "es"
    ctx.log = lines.append
    assert collect(ctx) == []
    assert any("Postfach" in line and ("Anmeldung" in line or "Fehler" in line) for line in lines)


def test_pymap_end_to_end_collect_with_pdf(tmp_path, imap_server):
    pdf = b"%PDF-1.4\n% erfundene Testrechnung PYMAP-4\n%%EOF\n"
    imap_server.append(build_mail(subject="Rechnung PYMAP-4", attachments=[("rechnung.pdf", pdf, "application/pdf")],
                                  message_id="<pymap-4@shop.example.com>"))
    ctx = make_context(tmp_path, accounts=[_pymap_account(imap_server)],
                       profiles=[make_profile(subject_filter="PYMAP-4", sender_filter="")])
    belege = collect(ctx)
    assert [b.kind for b in belege] == ["anhang"]
    assert open(belege[0].path, "rb").read() == pdf
