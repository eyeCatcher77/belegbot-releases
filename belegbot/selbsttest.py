"""Selbsttest der PDF-Erzeugung (``--selbsttest-pdf``): Muster-Beleg auf demselben Weg wie ein echter Beleg.

Das Muster-Dokument ist erfunden (keine echten Daten) und ähnelt einer Store-Rechnungs-Mail: Tabellen,
eingebettetes CSS, Kopf mit Absender, Datum und Betreff. Es läuft durch ``build_document`` und den
``EdgeRenderer`` mit den Pfaden des Programms; die PDF entsteht in einem temporären Ordner und wird danach gelöscht.
"""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Optional, TextIO

from belegbot import belegart
from belegbot.render.base import PdfRenderer, build_document
from belegbot.render.edge import ist_gueltige_pdf

logger = logging.getLogger(__name__)

MUSTER_META = {"sender": "Muster Store <no_reply@example.com>", "subject": "Ihre Rechnung von Muster Store",
               "date": "01.12.2026 09:15"}

MUSTER_HTML = """<html><head><style>
.rechnung { font-family: Helvetica, Arial, sans-serif; color: #333; }
.rechnung td { padding: 4px 8px; border-bottom: 1px solid #ddd; }
.summe { font-weight: bold; text-align: right; }
</style></head><body>
<div class="rechnung">
<h2>Rechnung</h2>
<table>
<tr><td>Rechnungsnummer</td><td>MS-0000-0001</td></tr>
<tr><td>Rechnungsdatum</td><td>01.12.2026</td></tr>
<tr><td>Bestellnummer</td><td>M000ABC111</td></tr>
<tr><td>Kunde</td><td>Erika Mustermann, Musterstraße 1, 12345 Musterstadt</td></tr>
</table>
<table>
<tr><td>Muster-Abo Speicher 200 GB (monatlich)</td><td class="summe">2,99 €</td></tr>
<tr><td>Zwischensumme</td><td class="summe">2,51 €</td></tr>
<tr><td>USt. 19 %</td><td class="summe">0,48 €</td></tr>
<tr><td>Gesamt</td><td class="summe">2,99 €</td></tr>
</table>
<p>Muster Store GmbH · Beispielweg 2 · 54321 Beispielstadt · USt-IdNr. DE000000000</p>
</div></body></html>"""


def muster_dokument() -> str:
    return build_document(MUSTER_HTML, MUSTER_META)


def angriff_html(basis: str) -> str:
    """Erfundenes, präpariertes Mail-HTML: jeder Weg, auf dem eine Mail beim Drucken etwas nachladen könnte.
    ``basis`` ist der Zähl-Server auf 127.0.0.1; jeder Abruf dort wäre ein Fehler."""
    return f"""<html><head><title>Muster</title><base href="{basis}/base/">
<meta http-equiv="refresh" content="0;url={basis}/meta">
<link rel="stylesheet" href="{basis}/link.css"><link rel="preconnect" href="{basis}"><link rel="prefetch" href="{basis}/pre">
<style>@import url("{basis}/import.css"); @import "{basis}/import2.css";
@font-face {{ font-family: f; src: url({basis}/font.woff); }}
.a {{ background: url({basis}/css.png); }} .b {{ background: u\\72l({basis}/css-escape.png); }}
.c {{ background-image: image-set("{basis}/set.png" 1x); font-family: f; }}</style>
<script>fetch("{basis}/script"); new Image().src = "{basis}/script-bild";</script></head>
<body background="{basis}/body.png" onload="fetch('{basis}/onload')"><p>Muster-Rechnung NACHLADE-TEST</p>
<me@import x;ta http-equiv="refresh" content="0;url={basis}/meta-versteckt">
<li<meta>nk rel="stylesheet" href="{basis}/link-versteckt.css">
<scr@import x;ipt>fetch("{basis}/script-versteckt")</scr@import x;ipt>
<img src="{basis}/img.png"><img srcset="{basis}/srcset.png 1x" src="data:image/png;base64,AA" onerror="fetch('{basis}/onerror')">
<picture><source srcset="{basis}/source.png"><img alt="x"></picture>
<iframe src="{basis}/iframe"></iframe><iframe srcdoc="<img src='{basis}/srcdoc.png'>"></iframe>
<object data="{basis}/object"></object><embed src="{basis}/embed"><video poster="{basis}/poster.png" src="{basis}/v.mp4" autoplay></video>
<audio src="{basis}/a.mp3" autoplay></audio><input type="image" src="{basis}/input.png">
<svg width="10" height="10"><image href="{basis}/svg.png" width="9" height="9"/><use href="{basis}/svg.svg#x"/>
<script>fetch("{basis}/svg-script")</script></svg>
<table background="{basis}/table.png"><tr><td class="a b c" style="background:url('{basis}/style.png')">Zelle</td></tr></table>
<a href="javascript:fetch('{basis}/js')" ping="{basis}/ping">Link</a>
<form action="{basis}/form"><button autofocus onfocus="fetch('{basis}/focus')">x</button></form></body></html>"""


def selbsttest_pdf(out: TextIO, renderer: Optional[PdfRenderer] = None) -> int:
    """Exit 0 nur bei gültiger PDF, sonst 1. Ergebnis ins Protokoll und nach ``out``."""
    if renderer is None:
        from belegbot.render.edge import EdgeRenderer
        renderer = EdgeRenderer()
    with tempfile.TemporaryDirectory(prefix="belegbot-selbsttest-") as tmp:
        ziel = Path(tmp) / "selbsttest.pdf"
        result = renderer.render(muster_dokument(), ziel)
        groesse = ziel.stat().st_size if ziel.is_file() else 0
        if result.ok and ist_gueltige_pdf(ziel):
            logger.info("Selbsttest PDF bestanden: %d Bytes", groesse)
            out.write(f"Selbsttest PDF bestanden: {groesse} Bytes\n")
            from belegbot.pdfpruefung import ZuAufwendig, pdf_pruefen
            try:
                info = pdf_pruefen(ziel.read_bytes())   # derselbe Kindprozess wie bei PDFs aus Mails (2d-1)
                art = belegart.einordnen(info.text)
                if art.art != belegart.RECHNUNG:        # Text nicht lesbar: alles würde nur noch vorgeschlagen (2l)
                    raise ZuAufwendig(f"Muster-Rechnung nicht als Rechnung erkannt ({art.grund})")
            except ZuAufwendig as exc:
                logger.error("Selbsttest PDF-Auswertung nicht bestanden: %s", exc)
                out.write(f"Selbsttest PDF-Auswertung nicht bestanden: {exc}\n")
                return 1
            logger.info("Selbsttest PDF-Auswertung im eigenen Prozess bestanden")
            return 0
        detail = result.detail or "keine gültige PDF"
        logger.error("Selbsttest PDF nicht bestanden: %s (%d Bytes)", detail, groesse)
        out.write(f"Selbsttest PDF nicht bestanden: {detail}\n")
        return 1


def selbsttest_dkim(out: TextIO) -> int:
    """Echtheitsprüfung im eigenen Prozess mit eingebauten Muster-Mails, ohne DNS-Abfrage (2d-1)."""
    from belegbot.dkimpruefung import selbsttest
    ok, grund = selbsttest()
    text = "Selbsttest DKIM bestanden" if ok else f"Selbsttest DKIM nicht bestanden: {grund}"
    logger.log(logging.INFO if ok else logging.ERROR, text)
    out.write(text + "\n")
    return 0 if ok else 1


def _update_pruefen() -> str:
    """Leer = bestanden, sonst der Grund. Muster-Release auf 127.0.0.1; der Installer wird nur geladen, nie gestartet.
    Der Testschlüssel gilt nur für diese eigene Quelle und nur in diesem Aufruf (2v)."""
    import base64
    import hashlib
    import json
    import threading
    from dataclasses import replace
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from nacl.signing import SigningKey

    from belegbot import config as cfg
    from belegbot import update
    paket = b"Muster-Installer, kein Programm\n" * 4096
    antworten: dict = {}
    schluessel, fremd = SigningKey.generate(), SigningKey.generate()      # nur für diesen Lauf, nie gespeichert

    def unterschrieben(angaben: bytes, mit: SigningKey) -> bytes:
        unterschrift = mit.sign(update.KONTEXT + angaben).signature
        return json.dumps({"angaben": base64.b64encode(angaben).decode("ascii"),
                           "unterschrift": base64.b64encode(unterschrift).decode("ascii")}).encode("ascii")

    class Release(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            inhalt = antworten.get(self.path)
            fremd = self.path == "/fremd.json"
            self.send_response(302 if fremd else 200 if inhalt is not None else 404)
            if fremd:
                self.send_header("Location", "http://fremd.example.invalid/version.json")
            self.end_headers()
            self.wfile.write(inhalt or b"")

        def log_message(self, *_args) -> None:
            pass

    alt = update.QUELLE
    with ThreadingHTTPServer(("127.0.0.1", 0), Release) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        basis = f"http://127.0.0.1:{server.server_port}"
        antworten["/r/BelegBot-Setup.exe"] = paket
        angaben = {"version": "99.0.0", "datum": "2027-01-15", "installer_url": f"{basis}/r/BelegBot-Setup.exe",
                   "sha256": hashlib.sha256(paket).hexdigest(), "groesse": len(paket), "hinweis": "Muster"}
        roh = json.dumps(angaben).encode("utf-8")
        antworten["/version.json"] = unterschrieben(roh, schluessel)
        antworten["/fremder-schluessel.json"] = unterschrieben(roh, fremd)
        antworten["/ohne-unterschrift.json"] = roh
        antworten["/andere-summe.json"] = unterschrieben(json.dumps({**angaben, "sha256": "0" * 64}).encode("utf-8"),
                                                         schluessel)
        update.QUELLE = quelle = update.Quelle(f"{basis}/version.json", f"{basis}/r/", frozenset({"127.0.0.1"}), "http",
                                               schluessel=(bytes(schluessel.verify_key).hex(),))

        def holen(datei: str) -> update.Angebot:
            return update.versionsdatei_holen(replace(quelle, url=f"{basis}/{datei}.json"))
        try:
            angebot = update.versionsdatei_holen(quelle)
            if not update.ist_neuer(angebot.version, cfg.VERSION):
                return "neue Version nicht erkannt"
            geladen = update.herunterladen(angebot)
            gleich = geladen.pfad.read_bytes() == paket
            geladen.entfernen()
            if not gleich:
                return "Download verändert"
            falsch = holen("andere-summe")
            for probe, grund in (
                    (lambda: holen("fremder-schluessel"), "fremde Unterschrift angenommen"),
                    (lambda: holen("ohne-unterschrift"), "Datei ohne Unterschrift angenommen"),
                    (lambda: update.herunterladen(replace(angebot, version="99.0.1")).entfernen(),
                     "Angebot ohne passende Unterschrift geladen"),
                    (lambda: update.herunterladen(falsch).entfernen(), "falsche Prüfsumme angenommen"),
                    (lambda: holen("fremd"), "Weiterleitung auf fremden Host befolgt")):
                try:
                    probe()
                except update.UpdateFehler:
                    continue
                return grund
        except update.UpdateFehler as exc:
            return str(exc)
        finally:
            update.QUELLE = alt
            server.shutdown()
    return ""


def selbsttest_update(out: TextIO) -> int:
    """Update-Suche und Download im gebauten Programm (2o), ohne Internet. Exit 0 nur, wenn alles stimmt."""
    grund = _update_pruefen()
    text = f"Selbsttest Update nicht bestanden: {grund}" if grund else "Selbsttest Update bestanden"
    logger.log(logging.ERROR if grund else logging.INFO, text)
    out.write(text + "\n")
    return 1 if grund else 0


def selbsttest_nachladen(out: TextIO, renderer: Optional[PdfRenderer] = None) -> int:
    """Präparierter Muster-Beleg gegen einen Zähl-Server auf 127.0.0.1. Exit 0 nur, wenn der Server nachweislich zählt,
    beim Drucken kein Abruf ankommt und die PDF gültig ist."""
    import http.client
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    if renderer is None:
        from belegbot.render.edge import EdgeRenderer
        renderer = EdgeRenderer()
    abrufe: list = []

    class Zaehler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            abrufe.append(self.path)
            self.send_response(200)
            self.end_headers()

        do_HEAD = do_POST = do_OPTIONS = do_GET

        def log_message(self, *_args) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Zaehler) as server, \
            tempfile.TemporaryDirectory(prefix="belegbot-selbsttest-") as tmp:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        probe = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
        probe.request("GET", "/gegenprobe")
        probe.getresponse().read()
        probe.close()
        zaehlt = abrufe == ["/gegenprobe"]
        abrufe.clear()
        ziel = Path(tmp) / "nachladen.pdf"
        try:
            html = angriff_html(f"http://127.0.0.1:{server.server_port}")
            result = renderer.render(build_document(html, MUSTER_META), ziel)
            time.sleep(1)                                                 # verspätete Abrufe mitzählen
        finally:
            server.shutdown()
        if zaehlt and not abrufe and result.ok and ist_gueltige_pdf(ziel):
            text = f"Nachlade-Test bestanden: 0 Abrufe, PDF {ziel.stat().st_size} Bytes"
            logger.info(text)
            out.write(text + "\n")
            return 0
    text = (f"Nachlade-Test nicht bestanden: {len(abrufe)} Abrufe, Zähler {'geprüft' if zaehlt else 'ohne Funktion'}, "
            f"PDF {'erzeugt' if result.ok else 'fehlt: ' + result.detail}")
    logger.error(text)
    out.write(text + "\n")
    return 1
