"""Datenmodelle und Konfiguration (übernommen und angepasst)."""

from __future__ import annotations

import json

from belegbot import config as cfg
from belegbot.models import DEFAULT_BELEGTYP_ID, Config, InvoiceProfile, MailAccount
from belegbot.store import load_config, save_config


def test_mail_account_roundtrip():
    acc = MailAccount(id="test1", name="Test", email="user@example.com", imap_host="imap.example.com",
                      imap_port=993, smtp_host="smtp.example.com", smtp_port=587, smtp_security="starttls")
    acc2 = MailAccount.from_dict(acc.to_dict())
    assert acc2 == acc


def test_mail_account_defaults():
    acc = MailAccount(id="x", name="X")
    assert acc.imap_port == 993 and acc.smtp_port == 465 and acc.smtp_security == "ssl"


def test_invoice_profile_roundtrip_and_default_belegtyp():
    p = InvoiceProfile(id="p1", name="Shop", account_id="a1", sender_filter="shop", subject_filter="Rechnung")
    p2 = InvoiceProfile.from_dict(p.to_dict())
    assert p2 == p and p2.belegtyp_id == DEFAULT_BELEGTYP_ID


def test_from_dict_ignores_unknown_keys():
    acc = MailAccount.from_dict({"id": "a", "name": "A", "use_gmail_api": True, "host": "alt"})
    assert acc.id == "a" and not hasattr(acc, "use_gmail_api")


def test_from_dict_uses_defaults_for_missing_keys():
    acc = MailAccount.from_dict({"id": "a", "name": "A"})
    assert acc.imap_port == 993 and acc.email == ""


def test_load_config_survives_corrupt_entries(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"accounts": [{"id": "a", "name": "A"}, {"kaputt": 1}, "text"],
                                "profiles": [None, {"id": "p", "name": "P", "account_id": "a"}],
                                "settings": "keine Liste"}), encoding="utf-8")
    conf = load_config(path)
    assert [a.id for a in conf.accounts] == ["a"]
    assert [p.id for p in conf.profiles] == ["p"]
    assert conf.settings.first_run_done is False


def test_load_config_survives_invalid_json(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{ kein json", encoding="utf-8")
    assert load_config(path).accounts == []


def test_save_and_load_roundtrip_without_secrets(tmp_path):
    conf = Config(accounts=[MailAccount(id="a", name="A", email="user@example.com")])
    conf.settings.first_run_done = True
    path = save_config(conf, tmp_path / "config.json")
    text = path.read_text(encoding="utf-8")
    assert "password" not in text.lower() and "kennwort" not in text.lower()
    loaded = load_config(path)
    assert loaded.accounts == conf.accounts and loaded.settings.first_run_done
    assert [b.id for b in loaded.belegtypen] == ["rechnungseingang", "rechnungsausgang"]


def test_paths_follow_belegbot_home(tmp_path, monkeypatch):
    monkeypatch.setenv("BELEGBOT_HOME", str(tmp_path))
    assert cfg.config_file() == tmp_path / "roaming" / "config.json"
    assert cfg.outbox_dir() == tmp_path / "local" / "ausgang"


def test_default_paths_use_appdata(monkeypatch, tmp_path):
    monkeypatch.delenv("BELEGBOT_HOME", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert cfg.app_data_dir() == tmp_path / "Roaming" / "BelegBot"
    assert cfg.edge_profile_root() == tmp_path / "Local" / "BelegBot" / "edge"
