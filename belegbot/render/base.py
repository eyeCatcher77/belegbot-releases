"""Renderer-Schnittstelle und Aufbereitung des Mail-HTML.

Die Pipeline kennt nur ``PdfRenderer``. Für eine spätere Mac-Version kommt ein weiterer
Renderer dazu, ohne dass sich die Pipeline ändert.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from html import escape, unescape
from pathlib import Path
from typing import List, Optional, Protocol, Tuple

# Keine Fremdabrufe (Tracking-Pixel, externe Bilder, Schriften), kein JavaScript.
CSP = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:"


@dataclass
class RenderResult:
    ok: bool
    path: Optional[Path] = None
    detail: str = ""


class PdfRenderer(Protocol):
    def render(self, html: str, out_path: Path) -> RenderResult:
        """Rendert ein vollständiges HTML-Dokument nach ``out_path`` (PDF)."""


# Erlaubnisliste (2d): Nur diese Elemente und Attribute kommen in das Dokument für Edge, jedes neu geschrieben. Eine
# Verbotsliste ließ sich umgehen, weil das Entfernen eines Teils ein neues Element ergab (<me@import x;ta …>).
_ERLAUBT = set("""a abbr address article aside b bdi bdo big blockquote br caption center cite code col colgroup dd del
    dfn dir div dl dt em figcaption figure font footer h1 h2 h3 h4 h5 h6 header hr i img ins kbd li main mark menu nav ol p
    pre q s samp section small span strike strong sub sup table tbody td tfoot th thead time tr tt u ul var wbr""".split())
_OHNE_ENDE = {"br", "col", "hr", "img", "wbr"}
_ATTRIBUTE = set("""align alt bgcolor border cellpadding cellspacing class clear color cols colspan dir face height hspace
    id lang noshade reversed rowspan rows rules size span start type valign value vspace width""".split())
_ROHTEXT = {"style", "script", "title", "iframe", "noscript", "noframes", "noembed"}      # Inhalt ist kein HTML
_MIT_INHALT_WEG = {"svg", "math", "object", "applet", "template", "video", "audio", "canvas", "frameset"}

_NAME_RE = re.compile(r"[a-zA-Z][^\s/>]*")
_KOMMENTAR_ENDE_RE = re.compile(r"--!?>")
_ATTR_NAME_RE = re.compile(r"[^\s/>][^\s/>=]*")
_LINK_RE = re.compile(r"(?:https?://|mailto:|tel:)", re.IGNORECASE)
_BILDDATEN = r"data:image/(?:png|jpe?g|gif|bmp|webp);base64,[A-Za-z0-9+/=]*"
_BILD_RE = re.compile(_BILDDATEN, re.IGNORECASE)
_CSS_BILD_RE = re.compile(rf"url\(\s*[\"']?{_BILDDATEN}[\"']?\s*\)", re.IGNORECASE)
_CSS_QUELLE_RE = re.compile(r"(?:url|src|image|image-set|cross-fade|element|paint|expression)\s*\([^)]*\)?", re.IGNORECASE)
_CSS_IMPORT_RE = re.compile(r"@import[^;]*;?", re.IGNORECASE)
# Seitenvorgaben der Mail (2t): Outlook setzt den Inhalt mit „page: WordSection1“ auf eine eigene Seite, dann stünde
# auf Seite 1 nur der Kopfkasten. Selektoren wie „.page:hover“ bleiben. Nur Umbrüche, nie Inhalt.
_CSS_SEITE_RE = re.compile(r"@page[^{};@]*(?:\{(?:[^{}]|\{[^{}]*\})*\}?)?;?", re.IGNORECASE)
_CSS_UMBRUCH_RE = re.compile(r"(?<![\w.#-])(?:page|(?:-webkit-column-|page-)?break-(?:before|after|inside))\s*:[^;{}]*;?",
                             re.IGNORECASE)
# Zeilen, die nie umbrechen, ragen im Druck über den Seitenrand und sind dort abgeschnitten
_CSS_ZEILE_RE = re.compile(r"(?<![\w.#-])(white-space|text-wrap(?:-mode)?)\s*:\s*(nowrap|pre)(?![\w-])", re.IGNORECASE)
_CSS_MASKE_RE = re.compile(r"\\([0-9a-fA-F]{1,6})\s?")


def _css_zeichen(treffer: re.Match) -> str:
    nummer = int(treffer.group(1), 16)
    return chr(nummer) if 32 <= nummer < 0xD800 or 0xE000 <= nummer < 0x110000 else ""


def _css(text: str) -> str:
    """CSS ohne alles, was etwas nachladen kann, und ohne Seitenvorgaben der Mail. Eingebettete Bilder (``data:``) bleiben. Lässt sich ein Text nicht
    in wenigen Durchgängen säubern (absichtlich verschachtelt), entfällt er ganz."""
    css = _CSS_MASKE_RE.sub(_css_zeichen, text).replace("\\", "").replace("<", "")     # u\72l( ist url(
    teile, i = [], 0
    while True:                                              # Kommentare zuerst: ur/**/l(
        anfang = css.find("/*", i)
        teile.append(css[i:] if anfang < 0 else css[i:anfang])
        ende = css.find("*/", anfang + 2) if anfang >= 0 else -1
        if ende < 0:
            break
        i = ende + 2
    css = "".join(teile)
    for _ in range(5):
        neu = _CSS_QUELLE_RE.sub(lambda t: t.group() if _CSS_BILD_RE.fullmatch(t.group()) else "none", css)
        neu = _CSS_IMPORT_RE.sub("", neu)
        neu = _CSS_UMBRUCH_RE.sub("", _CSS_SEITE_RE.sub("", neu))
        neu = _CSS_ZEILE_RE.sub(lambda t: f"{t[1]}: " + ("pre-wrap" if t[2].lower() == "pre" else
                                                         "wrap" if t[1].lower().startswith("text") else "normal"), neu)
        if neu == css:
            return css
        css = neu
    return ""


def _lies_attribute(html: str, i: int) -> Tuple[List[Tuple[str, str]], int, bool]:
    """Attribute ab Position ``i`` bis hinter das „>“: (Paare, neue Position, endet mit „/>“). Jedes Zeichen wird nur
    einmal gelesen; ohne schließendes Anführungszeichen gilt der Rest wie im Browser als Teil des Elements."""
    paare: List[Tuple[str, str]] = []
    n, selbst = len(html), False
    while i < n:
        c = html[i]
        if c == ">":
            return paare, i + 1, selbst
        if c == "/" or c.isspace():
            selbst = c == "/" or (selbst and c.isspace())
            i += 1
            continue
        selbst = False
        treffer = _ATTR_NAME_RE.match(html, i)
        name, i, wert = treffer.group().lower(), treffer.end(), ""
        k = i
        while k < n and html[k].isspace():
            k += 1
        if k < n and html[k] == "=":
            k += 1
            while k < n and html[k].isspace():
                k += 1
            if html[k:k + 1] in ('"', "'"):
                ende = html.find(html[k], k + 1)
                if ende < 0:
                    return paare, n, False
                wert, i = html[k + 1:ende], ende + 1
            else:
                i = k
                while i < n and html[i] != ">" and not html[i].isspace():
                    i += 1
                wert = html[k:i]
        else:
            i = k
        if len(paare) < 100:
            paare.append((name, wert))
    return paare, n, selbst


def _schreibe_attribute(element: str, paare: List[Tuple[str, str]]) -> str:
    fertig: dict = {}
    for name, roh in paare:
        if name in fertig:
            continue
        try:
            wert = unescape(roh)
        except ValueError:                                   # Zeichennummer mit Tausenden Ziffern
            continue
        if name == "style":
            wert = _css(wert)
        elif name == "href" and element == "a":
            wert = wert.strip()
            if not _LINK_RE.match(wert):
                continue
        elif name == "src" and element == "img":
            wert = re.sub(r"\s+", "", wert)
            if not _BILD_RE.fullmatch(wert):
                continue
        elif name not in _ATTRIBUTE:
            continue
        fertig[name] = f' {name}="{escape(wert)}"'
    return "".join(fertig.values())


def _bereinige(html: str) -> Tuple[List[str], str]:
    """(Stilblöcke, Inhalt) aus fremdem Mail-HTML. Liest einmal von vorn nach hinten und schreibt nur Erlaubtes neu;
    jedes „<“ im Ergebnis stammt von hier."""
    html = re.sub("[\x00-\x08\x0b\x0c\x0e-\x1f​-‍﻿]", "", html or "")
    stile: List[str] = []
    raus: List[str] = []
    i, n = 0, len(html)
    while i < n:
        j = html.find("<", i)
        if j < 0:
            raus.append(html[i:])
            break
        raus.append(html[i:j])
        if html.startswith("<!--", j):                       # auch Conditional Comments
            ende = _KOMMENTAR_ENDE_RE.search(html, j + 2)
            if not ende:
                break
            i = ende.end()
            continue
        zeichen = html[j + 1:j + 2]
        schliesst = zeichen == "/"
        treffer = _NAME_RE.match(html, j + 2 if schliesst else j + 1)
        if not treffer:
            if zeichen in ("!", "?", "/"):
                ende = html.find(">", j)
                if ende < 0:
                    break
                i = ende + 1
            else:
                raus.append("&lt;")
                i = j + 1
            continue
        name = treffer.group().lower()
        paare, i, selbst = _lies_attribute(html, treffer.end())
        if schliesst:
            if name in _ERLAUBT and name not in _OHNE_ENDE:
                raus.append(f"</{name}>")
        elif name in _ROHTEXT:
            ende = re.compile(rf"</{name}(?=[\s/>])", re.IGNORECASE).search(html, i)
            inhalt = html[i:ende.start() if ende else n]
            i = ende.start() if ende else n
            css = _css(inhalt) if name == "style" else ""
            if css.strip():
                medium = re.sub(r"[^\w\s(),:.-]", "", dict(paare).get("media", ""))
                stile.append(f'<style media="{medium}">{css}</style>' if medium else f"<style>{css}</style>")
        elif name in _MIT_INHALT_WEG:
            if not selbst:
                i = _ende_von(html, i, name)
        elif name in _ERLAUBT:
            raus.append(f"<{name}{_schreibe_attribute(name, paare)}>")
    return stile, "".join(raus)


def _ende_von(html: str, i: int, name: str) -> int:
    """Position des passenden Endes eines Elements, das samt Inhalt entfällt (auch verschachtelt)."""
    tiefe = 1
    for treffer in re.compile(rf"<(/?){name}(?=[\s/>])", re.IGNORECASE).finditer(html, i):
        tiefe += -1 if treffer.group(1) else 1
        if tiefe == 0:
            return treffer.start()
    return len(html)


def sanitize_mail_html(html_content: str) -> str:
    """Mail-HTML für den Druck: nur Layout, Text, eingebettete Bilder und gewöhnliche Links, nichts Nachladbares."""
    stile, inhalt = _bereinige(html_content)
    return "".join(stile) + inhalt


_BASE_CSS = """
@page { size: A4; margin: 1.5cm; }
body { font-family: Arial, Helvetica, sans-serif; font-size: 11pt; line-height: 1.4;
       overflow-wrap: anywhere; }
img { max-width: 100%; height: auto; }
table { max-width: 100%; }
pre { white-space: pre-wrap; }
.belegbot-kopf { break-after: avoid; background: #4a5568; color: #fff; padding: 12px 15px; margin-bottom: 18px;
                 font-family: Arial, sans-serif; }
.belegbot-kopf .datum { font-size: 9pt; color: #e2e8f0; }
.belegbot-kopf .betreff { font-size: 13pt; font-weight: bold; margin: 4px 0; }
.belegbot-kopf .von { font-size: 10pt; color: #edf2f7; }
"""
# Steht hinter den Stilen der Mail: Nichts wird breiter als die Seite, lange Wörter brechen um (2t).
_SEITE_CSS = """
body, body * { overflow-wrap: anywhere !important; }
table, div, p, pre, center, blockquote, section { max-width: 100% !important; min-width: 0 !important; }
"""


def mail_header_html(meta: dict) -> str:
    return (
        '<div class="belegbot-kopf">'
        f'<div class="datum">{escape(meta.get("date", ""))}</div>'
        f'<div class="betreff">{escape(meta.get("subject", "") or "Kein Betreff")}</div>'
        f'<div class="von">Von: {escape(meta.get("sender", "") or "Unbekannt")}</div>'
        "</div>"
    )


def build_document(body_html: str, meta: Optional[dict] = None) -> str:
    """Vollständiges HTML-Dokument mit CSP, Grund-CSS und Mail-Kopf (Absender, Datum, Betreff)."""
    stile, inner = _bereinige(body_html)
    styles = "".join(stile)
    header = mail_header_html(meta) if meta else ""
    return (
        "<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\">"
        f"<meta http-equiv=\"Content-Security-Policy\" content=\"{CSP}\">"
        f"<style>{_BASE_CSS}</style>{styles}<style>{_SEITE_CSS}</style></head>\n<body>{header}{inner}</body></html>"
    )
