"""Kommandozeile: --version, --list-*, --run, --dry-run (übernommen und angepasst)."""

from __future__ import annotations

import io
import json
import subprocess
import sys

from belegbot import cli
from belegbot.config import VERSION
from belegbot.mail.smtp_send import SendResult
from belegbot.models import Config, InvoiceProfile, MailAccount
from belegbot.store import save_config
from tests.conftest import fetch_from, make_context
from tests.mailservers import build_mail
from tests.pdf_hilfe import rechnung_pdf

PDF = rechnung_pdf("C-1")


def _config(tmp_path):
    conf = Config(accounts=[MailAccount(id="a1", name="Arbeits-Mail", email="user@example.com",
                                        imap_host="imap.example.com", smtp_host="smtp.example.com")],
                  profiles=[InvoiceProfile(id="p1", name="Amazon", account_id="a1"),
                            InvoiceProfile(id="p2", name="Telekom", account_id="a1", enabled=False)])
    return save_config(conf, tmp_path / "config.json")


def _run(argv, factory=None):
    out = io.StringIO()
    kwargs = {"context_factory": factory} if factory else {}
    return cli.run_cli(argv, out=out, **kwargs), out.getvalue()


def test_has_cli_action():
    assert not cli.has_cli_action([])
    assert not cli.has_cli_action(["--unknown", "val"])
    for action in ("--version", "--list-profiles", "--list-accounts", "--run", "--dry-run"):
        assert cli.has_cli_action([action])


def test_version_action():
    code, out = _run(["--version"])
    assert code == 0 and out.strip() == f"BelegBot {VERSION}"


def test_list_profiles_text_and_json(tmp_path):
    path = _config(tmp_path)
    code, out = _run(["--list-profiles", "--config", str(path)])
    assert code == 0 and "[x] Amazon" in out and "[ ] Telekom" in out
    code, out = _run(["--list-profiles", "--json", "--config", str(path)])
    assert [p["name"] for p in json.loads(out)] == ["Amazon", "Telekom"]


def test_list_accounts_json_contains_no_secrets(tmp_path):
    code, out = _run(["--list-accounts", "--json", "--config", str(_config(tmp_path))])
    data = json.loads(out)
    assert code == 0 and data[0]["name"] == "Arbeits-Mail"
    assert set(data[0]) == {"id", "name", "imap", "smtp"}


def _factory(tmp_path, calls, first_run_done=True):
    def factory(conf, log):
        ctx = make_context(tmp_path, fetch=fetch_from({"acc-1": [build_mail(attachments=[("r.pdf", PDF, "application/pdf")])]}),
                           first_run_done=first_run_done)

        def send(*a):
            calls.append(a)
            return SendResult("gesendet", 250, "")

        ctx.send = send
        return ctx
    return factory


def test_dry_run_prints_and_sends_nothing(tmp_path):
    calls = []
    code, out = _run(["--dry-run", "--json", "--config", str(_config(tmp_path))], _factory(tmp_path, calls))
    data = json.loads(out)
    assert code == 0 and data["dry_run"] and data["belege"][0]["status"] == "neu" and calls == []


def test_run_on_first_run_refuses_to_send(tmp_path):
    calls = []
    code, out = _run(["--run", "--config", str(_config(tmp_path))], _factory(tmp_path, calls, first_run_done=False))
    assert code == 2 and "Probelauf" in out and calls == []


def test_run_sends_after_confirmed_first_run(tmp_path):
    calls = []
    code, out = _run(["--run", "--config", str(_config(tmp_path))], _factory(tmp_path, calls))
    assert code == 0 and len(calls) == 1 and "1 gesendet" in out


def test_module_entry_point_prints_version():
    result = subprocess.run([sys.executable, "-m", "belegbot", "--version"], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0 and result.stdout.strip() == f"BelegBot {VERSION}"
