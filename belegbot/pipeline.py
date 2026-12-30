"""Sammeln → Aufbereiten → Probelauf/Bestätigung → Senden → Protokoll."""

from __future__ import annotations

import email
import email.parser
import logging
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from belegbot import datev_sperre
from belegbot import models as m
from belegbot.belegtyp import belegtyp_for, is_valid_target, target_for
from belegbot.firma import resolve_firma
from belegbot.ruecklaeufer import Ruecklaeufer, bounce_profile, erkennen as erkenne_ruecklaeufer
from belegbot.config import MAX_ATTACHMENT_BYTES
from belegbot.convert import IMAGE, LEGACY, PDF, XML, convert_attachment, get_attachment_conversion_type
from belegbot.erechnung import PdfInfo, invoice_key
from belegbot import belegart, dkimpruefung, mailanbieter, sprachen
from belegbot.belegart import Einordnung
from belegbot.erkennung import (
    Library, absender_lesen, absender_passt, domain_of, is_invoice_like, load_library, profil_domains, sender_address,
    template_profiles,
)
from belegbot.ledger import GESENDET, IN_ARBEIT, Ledger, ledger_key
from belegbot.mail.filters import check_message_filters, is_excluded, subject_matches
from belegbot import stichtag
from belegbot.mail.imap_fetch import fetch_headers, fetch_messages
from belegbot.mail.parse import body_as_html, body_text_for_filters, embed_cid_images, iter_attachments, message_id
from belegbot.mail.smtp_send import send_beleg
from belegbot.pdfpruefung import ZuAufwendig, pdf_pruefen
from belegbot.render.base import PdfRenderer, build_document
from belegbot.secret_store import SecretStore
from belegbot.util import (
    anzahl,
    calculate_hash, decode_mail_header, mask_address, message_id_hash, parse_mail_date, sender_label,
    speaking_filename, speaking_subject,
)

logger = logging.getLogger(__name__)
MIN_BODY_CHARS = 40
MAX_ANHAENGE = 50                          # je Mail (2d)
MAX_HTML_ZEICHEN = 20_000_000
NICHT_PRUEFBAR = "PDF nicht sicher prüfbar, bitte manuell hochladen"
PROBELAUF_FIRMA_OFFEN = "Probelauf für diese Firma noch nicht bestätigt – wird noch nicht gesendet"


@dataclass
class RunContext:
    conf: m.Config
    secrets: SecretStore
    renderer: PdfRenderer
    ledger: Ledger
    outbox: Path
    log: Callable[[str], None] = logger.info
    should_stop: Callable[[], bool] = lambda: False
    fetch: Callable = fetch_messages
    send: Callable = send_beleg
    fetch_suggestions: Optional[Callable] = None   # None = Vorschläge über IMAP (fetch_suggestion_headers)
    library: Optional[Library] = None              # None = mitgelieferte Vorlagen-Bibliothek
    fetch_bounces: Optional[Callable] = None       # None = Rückläufer über IMAP (fetch_bounce_messages)
    only_firma: str = ""                           # "Nur Firma X jetzt abrufen"
    ohne_offene_probelaeufe: bool = False          # Tray-Takt: Postfächer von Firmen mit offenem Probelauf auslassen
    errors: List[Tuple[str, str]] = field(default_factory=list)          # (Firma-ID oder "", Klartext)
    ruecklaeufer: List[Ruecklaeufer] = field(default_factory=list)
    ziele: Optional[List[str]] = None              # eigene Zieladressen, einmal je Lauf gelesen (eigene_ziele)

    def get_library(self) -> Library:
        if self.library is None:
            self.library = load_library()
        return self.library


def zieladressen(conf: m.Config, secrets: SecretStore) -> List[str]:
    """Alle eigenen Zieladressen (Upload Mail je Firma und Belegtyp, E-Rechnungspostfächer)."""
    ziele = [secrets.target_address(f.id, b.id) for f in conf.firmen for b in conf.belegtypen]
    return [z for z in ziele + [secrets.erechnung_address(f.id) for f in conf.firmen] if z]


def eigene_ziele(ctx: RunContext) -> List[str]:
    """``zieladressen``, einmal je Lauf gelesen: Mails an oder von ihnen werden nie gesendet (DATEV-Sperre)."""
    if ctx.ziele is None:
        ctx.ziele = zieladressen(ctx.conf, ctx.secrets)
    return ctx.ziele


def fetch_suggestion_headers(account, password, settings, words, log=logger.info, should_stop=lambda: False):
    """Auffangnetz: Kopfzeilen rechnungsähnlicher Mails (nur lesen)."""
    profile = m.InvoiceProfile(id="", name="Vorschläge", account_id=account.id, subject_filter=",".join(words))
    gefunden = fetch_headers(account, password, settings, profile=profile, limit=settings.max_emails_per_run,
                             log=log, should_stop=should_stop)
    return [h for h in gefunden if is_invoice_like(h.subject, words) or not sprachen.nur_teilwort(h.subject)]


def fetch_bounce_messages(account, password, settings, log=logger.info, should_stop=lambda: False):
    """Rückläufer (Mailer-Daemon/Postmaster) im Postfach, nur lesen."""
    for _profile, raw in fetch_messages(account, password, [bounce_profile(account.id)], settings,
                                        log=log, should_stop=should_stop):
        yield raw


@dataclass
class RunReport:
    belege: List[m.Beleg] = field(default_factory=list)
    dry_run: bool = True
    errors: List[str] = field(default_factory=list)

    def count(self, status: str) -> int:
        return sum(1 for b in self.belege if b.status == status)

    @property
    def manual(self) -> List[m.Beleg]:
        return [b for b in self.belege if b.status == m.MANUELL]


def _new_beleg(account, profile, belegtyp_id, sender, subject, date, mid_hash, kind, **kw) -> m.Beleg:
    return m.Beleg(id=uuid.uuid4().hex, account_id=account.id, profile_id=profile.id, profile_name=profile.name,
                   belegtyp_id=belegtyp_id, sender=sender[:120], subject=subject[:200], date=date,
                   message_id_hash=mid_hash, content_hash=kw.pop("content_hash", ""), kind=kind, **kw)


def _echtheit(profile: m.InvoiceProfile, raw: bytes, adresse: str, eindeutig: bool) -> Tuple[bool, str]:
    """(echt, Grund). Nur echte Mails vom Absender des Profils werden automatisch gesendet, sonst Vorschlag."""
    passt = absender_passt(profile.sender_filter, adresse)
    if not eindeutig:
        return False, "Absender nicht eindeutig angegeben"
    if passt is False:
        return False, "Absender-Adresse gehört nicht zu diesem Profil"
    if mailanbieter.nur_als_adresse(profile.sender_filter, adresse):      # auch Altbestand und Vorlagen (2u)
        return False, (f"{domain_of(adresse)} ist ein Mail-Anbieter, dort kann jeder eine Adresse haben: automatisch "
                       "gesendet wird nur, wenn die volle Mailadresse angelernt ist")
    if not profile.dkim_pflicht:                    # ohne Prüfung nie automatisch (2d-1)
        return False, "Echtheitsprüfung im Profil abgeschaltet: wird nur vorgeschlagen"
    if passt is None:
        return False, "Profil ohne Absender-Domain: bitte im Profil die Domain des Absenders eintragen"
    return dkimpruefung.pruefe(raw, domain_of(adresse), profil_domains(profile.sender_filter))


def _schon_gesendet(ctx: RunContext, beleg: m.Beleg) -> bool:
    entry = ctx.ledger.find(ledger_key(beleg.kind, beleg.message_id_hash, beleg.content_hash))
    return entry is not None and entry.status == GESENDET


def process_message(ctx: RunContext, account: m.MailAccount, profile: m.InvoiceProfile, raw: bytes) -> List[m.Beleg]:
    """Eine Mail → Belege (je PDF einer) plus Hinweise (manuell, Beigabe, Fehler)."""
    msg = email.message_from_bytes(raw)
    sender, adresse, eindeutig = absender_lesen(msg)
    subject = decode_mail_header(msg.get("Subject", ""))
    gesperrt = datev_sperre.grund(msg, eigene_ziele(ctx))
    if gesperrt:                    # fest: vor allen Profilen, Filtern und Ausnahmen (Schleife über DUo-Bestätigungen)
        ctx.log(f"Nie gesendet ({profile.name}): {gesperrt}")
        return [_new_beleg(account, profile, m.DEFAULT_BELEGTYP_ID, sender, subject,
                           parse_mail_date(msg.get("Date", "")), message_id_hash(message_id(msg)), "datev",
                           status=m.DATEV, selected=False, detail=gesperrt)]
    text = body_text_for_filters(msg)
    reason = check_message_filters(profile, subject, text)
    if reason:
        ctx.log(f"Übersprungen ({profile.name}): {reason}")
        return []
    if not subject_matches(profile, subject):
        return []
    if profile.vorlage_id and not absender_passt(profile.sender_filter, adresse):
        ctx.log(f"Übersprungen ({profile.name}): Absender-Domain passt nicht zur Vorlage")
        return []

    date = parse_mail_date(msg.get("Date", ""))
    mid_hash = message_id_hash(message_id(msg))
    firma_id, firma_reason = resolve_firma(ctx.conf, account, profile, msg, subject, text, mid_hash, adresse)
    if ctx.only_firma and firma_id != ctx.only_firma:
        return []
    if _vor_stichtag(ctx, firma_id, stichtag.eingang(raw, msg.get("Date", ""))):
        ctx.log(f"Übersprungen ({profile.name}): vor dem Stichtag eingegangen")
        return []
    label = sender_label(profile.name, sender)
    belegtyp = belegtyp_for(profile, ctx.conf)
    belegtyp_id = belegtyp.id if belegtyp else (profile.belegtyp_id or m.DEFAULT_BELEGTYP_ID)
    send_subject = speaking_subject(label, date, subject)
    result: List[m.Beleg] = []
    data_by_id: Dict[str, bytes] = {}
    infos: Dict[str, PdfInfo] = {}
    arten: Dict[str, Einordnung] = {}
    eigene: Dict[str, m.ListenEintrag] = {}        # Treffer der eigenen Listen
    abgebrochen = False
    sendable_index = 0

    def base(kind, **kw):
        return _new_beleg(account, profile, belegtyp_id, sender, subject, date, mid_hash, kind,
                          send_subject=send_subject, firma_id=firma_id or "", **kw)

    def pruefe(name: str, daten: bytes) -> Optional[PdfInfo]:
        nonlocal abgebrochen
        if abgebrochen:                      # eine genügt: die übrigen PDFs der Mail kosten kein Zeitlimit mehr
            return None
        try:
            return pdf_pruefen(daten)
        except ZuAufwendig as exc:
            ctx.log(f"{name}: PDF-Prüfung abgebrochen ({exc}), bitte manuell hochladen")
            abgebrochen = True
            return None

    def ordne_ein(beleg: m.Beleg, art: Einordnung, name: str) -> None:
        """Eigene Listen vor der festen Regel; was keine Rechnung ist, wird zur Beigabe."""
        arten[beleg.id], beleg.titel = art, art.titel
        eintrag = belegart.listen_treffer(ctx.conf.listen, firma_id, name, art)
        if eintrag:
            eigene[beleg.id], beleg.stichwort_eigen = eintrag, eintrag.begriff
        if art.art == belegart.KEINE:
            beleg.stichwort_fest = art.titel
        if eintrag and eintrag.liste == m.LISTE_NIE:
            _mark([beleg], m.BEIGABE, f"„{eintrag.begriff}“ steht auf Ihrer Liste „Nie senden“")
        elif art.art == belegart.KEINE and not eintrag:
            _mark([beleg], m.BEIGABE, art.grund)

    alle_anhaenge = iter_attachments(msg)
    anhaenge = [(att, kind) for att in alle_anhaenge
                if (kind := get_attachment_conversion_type(att.filename, att.content_type)) is not None]
    hat_xml = any(kind == XML for _att, kind in anhaenge)
    if len(anhaenge) > MAX_ANHAENGE:
        result.append(base("anhang", status=m.FEHLER, selected=False,
                           detail=f"{len(anhaenge)} Anhänge in einer Mail, aufbereitet werden höchstens {MAX_ANHAENGE}; "
                                  "bitte den Rest manuell hochladen"))
    for att, kind in anhaenge[:MAX_ANHAENGE]:
        content_hash = calculate_hash(att.data)
        if kind in (XML, LEGACY):
            beleg = base("xml" if kind == XML else "altformat", source_name=att.filename,
                         content_hash=content_hash, status=m.MANUELL, selected=False,
                         detail=m.STATUS_TEXT[m.MANUELL])
            # Ohne Text bleibt der Dateiname; eine XML beurteilen die E-Rechnungs-Regeln
            ordne_ein(beleg, Einordnung(belegart.RECHNUNG) if kind == XML else belegart.einordnen("", att.filename),
                      att.filename)
            if beleg.status != m.BEIGABE:
                data_by_id[beleg.id] = att.data
            result.append(beleg)
            continue
        if len(att.data) > MAX_ATTACHMENT_BYTES:
            result.append(base("anhang", source_name=att.filename, content_hash=content_hash, status=m.FEHLER,
                               selected=False, detail="größer als 20 MB, bitte manuell hochladen"))
            continue
        beleg = base("anhang" if kind == PDF else "umgewandelt", source_name=att.filename, content_hash=content_hash)
        out = ctx.outbox / beleg.id / "anhang.pdf"
        out.parent.mkdir(parents=True, exist_ok=True)
        ok, detail = convert_attachment(att.data, att.filename, out, ctx.renderer, att.content_type)
        if ok:
            beleg.path = str(out)
        else:
            beleg.status, beleg.selected, beleg.detail = m.FEHLER, False, detail
        if kind == PDF:
            data_by_id[beleg.id] = att.data
        result.append(beleg)
        if ok and not hat_xml and _schon_gesendet(ctx, beleg):     # jeder Takt findet sie wieder: nicht neu auswerten
            arten[beleg.id] = Einordnung(belegart.RECHNUNG)
            continue
        info = pruefe(att.filename, att.data if kind == PDF else out.read_bytes()) if ok and kind != IMAGE else PdfInfo()
        art = belegart.einordnen(info.text if info else "", att.filename)
        if info and info.embedded is not None:                     # ZUGFeRD/Factur-X ist eine Rechnung
            art = (Einordnung(belegart.UNKLAR, belegart.MAHN_HINWEISE, belegart.MAHNUNG)
                   if art.titel == belegart.MAHNUNG else Einordnung(belegart.RECHNUNG))
        if info:
            infos[beleg.id] = info
        else:
            _mark([beleg], m.MANUELL, NICHT_PRUEFBAR)
        ordne_ein(beleg, art, att.filename)

    if any(arten[b.id].art == belegart.RECHNUNG and b.status == m.NEU for b in result if b.id in arten):
        for beleg in result:                  # neben einer eindeutigen Rechnung: Anhänge ganz ohne Rechnungsangaben
            art = arten.get(beleg.id)
            if beleg.status == m.NEU and art and art.art == belegart.UNKLAR and art.lesbar and not art.merkmale \
                    and beleg.id not in eigene:
                _mark([beleg], m.BEIGABE, belegart.BEIGELEGT)
    mahnmail = any(art.titel == belegart.MAHNUNG for art in arten.values()) or belegart.mahnungsmail(body_as_html(msg), subject)
    if mahnmail:                              # Rechnungen darin sind Kopien: höchstens Vorschlag (2q)
        for beleg in result:
            if beleg.id in arten and arten[beleg.id].art == belegart.RECHNUNG and beleg.status != m.BEIGABE:
                arten[beleg.id] = Einordnung(belegart.UNKLAR, belegart.MAHN_KOPIE)
    for beleg in result:
        if beleg.kind not in ("anhang", "umgewandelt") or beleg.id not in arten:
            continue
        if beleg.status == m.BEIGABE:
            zusatz = Path(beleg.source_name).stem
        else:
            sendable_index += 1
            zusatz = "" if sendable_index == 1 else str(sendable_index)
        beleg.filename = speaking_filename(label, date, zusatz)
        if beleg.path:
            beleg.path = str(Path(beleg.path).replace(ctx.outbox / beleg.id / beleg.filename))

    apply_erechnung_rules(ctx, firma_id, result, data_by_id, label, date, infos, abgebrochen)
    _nur_vorschlagen(result, arten, eigene)

    rechnung_gesperrt = any(e.liste == m.LISTE_NIE and arten[i].art == belegart.RECHNUNG for i, e in eigene.items())
    if all(b.status == m.BEIGABE for b in result) and not rechnung_gesperrt:     # sonst ginge der Mailtext als Ersatz
        html = body_as_html(msg)
        if len(html) > MAX_HTML_ZEICHEN:
            result.append(base("mailtext", content_hash=calculate_hash(html.encode("utf-8", "replace")), status=m.FEHLER,
                               selected=False, detail="Mailtext zu groß zum Umwandeln, bitte manuell hochladen"))
        elif len(" ".join(text.split())) >= MIN_BODY_CHARS:
            art = belegart.einordnen_mail(html, subject, bool(alle_anhaenge))
            if result and art.art == belegart.UNKLAR and not art.merkmale:     # „anbei die Unterlagen“
                art = Einordnung(belegart.KEINE, "Mailtext ohne Rechnungsangaben")
            if mahnmail and art.art == belegart.RECHNUNG:
                art = Einordnung(belegart.UNKLAR, belegart.MAHN_KOPIE)
            html = embed_cid_images(html, msg)
            content_hash = calculate_hash(html.encode("utf-8", "replace"))
            filename = speaking_filename(label, date, "" if sendable_index == 0 else str(sendable_index + 1))
            beleg = base("mailtext", content_hash=content_hash, filename=filename)
            out = ctx.outbox / beleg.id / filename
            render = ctx.renderer.render(build_document(html, {"sender": sender, "subject": subject, "date": date}), out)
            if render.ok:
                beleg.path = str(out)
            else:
                beleg.status, beleg.selected, beleg.detail = m.FEHLER, False, render.detail
            if not _schon_gesendet(ctx, beleg):
                ordne_ein(beleg, art, subject)
                _nur_vorschlagen([beleg], arten, eigene)
            result.append(beleg)
    # Erst hier: Was schon gesendet ist (jeder Takt findet es wieder), braucht keine Prüfung und keine DNS-Abfrage mehr
    offen = [b for b in result if b.status in (m.NEU, m.VORSCHLAG) and not _schon_gesendet(ctx, b)]
    authentic, auth_reason = _echtheit(profile, raw, adresse, eindeutig) if offen else (True, "")
    for beleg in result:                           # „Doch senden“ fragt nach, solange die Echtheit nicht belegt ist
        if beleg.status == m.BEIGABE and not (offen and authentic):
            beleg.unbestaetigt = True
    if not authentic:
        for beleg in offen:
            beleg.unbestaetigt = True
            if beleg.status == m.NEU:
                beleg.status, beleg.selected, beleg.detail = m.VORSCHLAG, False, auth_reason
            elif beleg.inhalt_unklar:
                beleg.detail = f"{beleg.detail}; {auth_reason}"
        ctx.log(f"Vorschlag statt Versand ({profile.name}): {auth_reason}")
    if firma_id is None and result:
        for beleg in result:
            if beleg.status == m.NEU:
                beleg.detail = firma_reason
        ctx.log(f"{firma_reason} ({profile.name}, {date})")
    return result


def _erechnung_target(ctx: RunContext, firma_id: Optional[str]) -> Optional[str]:
    firma = ctx.conf.firma(firma_id or "")
    if firma is None or not firma.erechnung_aktiv:
        return None
    address = ctx.secrets.erechnung_address(firma.id)
    return address.strip() if address and is_valid_target(address) else None


def _erechnung_possible(ctx: RunContext, firma_id: Optional[str]) -> bool:
    """Firma offen: XML vorbereiten, wenn irgendeine Firma ein E-Rechnungspostfach hat (Ziel folgt der Auswahl)."""
    if firma_id:
        return _erechnung_target(ctx, firma_id) is not None
    return any(_erechnung_target(ctx, f.id) for f in ctx.conf.firmen)


def _mark(belege, status: str, detail: str) -> None:
    for beleg in belege:
        beleg.status, beleg.selected, beleg.detail = status, False, detail


def _nur_vorschlagen(belege: List[m.Beleg], arten: Dict[str, Einordnung], eigene: Dict[str, m.ListenEintrag]) -> None:
    """Nicht eindeutig eine Rechnung oder auf der eigenen Liste: höchstens Vorschlag, nie automatisch (2l)."""
    for beleg in belege:
        art, eintrag = arten.get(beleg.id), eigene.get(beleg.id)
        if beleg.status not in (m.NEU, m.VORSCHLAG) or art is None or (art.art == belegart.RECHNUNG and not eintrag):
            continue
        beleg.inhalt_unklar = True
        if beleg.status == m.NEU:
            liste = f"„{eintrag.begriff}“ steht auf Ihrer Liste „Nur vorschlagen“" if eintrag else ""
            _mark([beleg], m.VORSCHLAG, "; ".join(t for t in (liste, art.grund) if t))
    # Die XML derselben Rechnung ist kein Umweg an der eigenen Liste vorbei
    if any(e.liste == m.LISTE_NIE and arten[i].art == belegart.RECHNUNG for i, e in eigene.items()) or any(
            b.status == m.PDF_ZUR_XML and b.id in eigene for b in belege):
        for xml in belege:
            if xml.kind == "xml" and xml.status == m.NEU:
                xml.inhalt_unklar = True
                _mark([xml], m.VORSCHLAG, "gehört zu einem Dokument auf Ihrer eigenen Liste")


def apply_erechnung_rules(ctx: RunContext, firma_id: Optional[str], result: List[m.Beleg], data: Dict[str, bytes],
                          label: str, date: str, infos: Dict[str, PdfInfo], abgebrochen: bool) -> None:
    """PDF und XML in einer Mail. PDFs bleiben byte-gleich; aus XML wird nie eine PDF."""
    xmls = [b for b in result if b.kind == "xml" and b.id in data]
    keys = {b.id: invoice_key(data[b.id]) for b in xmls}
    invoice_xmls = [b for b in xmls if keys[b.id]]
    pdfs = [b for b in result if b.kind == "anhang" and b.status == m.NEU and b.id in data]
    if abgebrochen:                                 # eine nicht prüfbare PDF: aus dieser Mail geht keine von selbst
        _mark(invoice_xmls + pdfs, m.MANUELL, NICHT_PRUEFBAR)
        return
    if not invoice_xmls:
        return   # keine lesbare Rechnungs-XML: bleibt „bitte manuell hochladen“
    einvoice_pdfs = [b for b in pdfs if infos[b.id].is_einvoice]

    if einvoice_pdfs:
        embedded = {invoice_key(infos[b.id].embedded) for b in einvoice_pdfs} - {None}
        for xml in invoice_xmls:
            if keys[xml.id] in embedded:
                _mark([xml], m.IN_PDF, m.STATUS_TEXT[m.IN_PDF])
            else:
                _mark([xml] + einvoice_pdfs, m.VORSCHLAG, "zwei verschiedene Rechnungen? XML weicht von der PDF ab")
        for pdf in einvoice_pdfs:
            if pdf.status == m.NEU:
                pdf.detail = f"ZUGFeRD {infos[pdf.id].profile}".strip() + ", XML ist in der PDF enthalten"
                ctx.log(f"{pdf.source_name}: XML ist in der PDF enthalten, nur die PDF wird gesendet")
        return

    if len(invoice_xmls) > 1 or len(pdfs) > 1:
        _mark(invoice_xmls + pdfs, m.VORSCHLAG, "mehrere Rechnungen und XML in einer Mail – bitte prüfen")
        return
    for pdf in pdfs:   # Galaxus-Fall bzw. MINIMUM/BASIC WL: die XML ist die E-Rechnung
        profile = infos[pdf.id].profile
        _mark([pdf], m.PDF_ZUR_XML, m.STATUS_TEXT[m.PDF_ZUR_XML] + (f" (ZUGFeRD {profile})" if profile else ""))
        ctx.log(f"{pdf.source_name}: PDF nicht gesendet, die E-Rechnung ist die XML")
    xml = invoice_xmls[0]
    if not _erechnung_possible(ctx, firma_id):
        xml.detail = "XRechnung – bitte über Upload online oder E-Rechnungsplattform einreichen"
        return
    xml.filename = speaking_filename(label, date)[:-4] + ".xml"
    out = ctx.outbox / xml.id / xml.filename
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data[xml.id])   # byte-gleich
    xml.path, xml.status, xml.selected = str(out), m.NEU, True
    xml.detail = "an das E-Rechnungspostfach"


def classify(ctx: RunContext, beleg: m.Beleg, seen: Dict[str, str]) -> None:
    beleg.key = ledger_key(beleg.kind, beleg.message_id_hash, beleg.content_hash)
    if beleg.status in (m.MANUELL, m.FEHLER, m.BEIGABE, m.IN_PDF, m.PDF_ZUR_XML, m.DATEV):
        return
    if is_excluded(beleg.key, beleg.message_id_hash, ctx.conf.excluded_keys(), sender=beleg.sender):
        beleg.status, beleg.selected = m.AUSGESCHLOSSEN, False
        return
    # Hierher kommt eine gesperrte Domain nur als alter Eintrag für einen ganzen Mail-Anbieter (2u): Er sperrt nicht mehr
    # alle Adressen dort, aber was er bisher zurückhielt, geht auch nicht von selbst hinaus
    domain = domain_of(sender_address(beleg.sender))
    if beleg.status == m.NEU and f"absender:{domain}" in ctx.conf.excluded_keys():
        _mark([beleg], m.VORSCHLAG, f"alter Eintrag „{domain}“ auf der Ausnahmeliste: gilt bei Mail-Anbietern nur noch als "
                                    "Vorschlag, bitte unter Einstellungen › Ausnahmen löschen")
    vorschlag = beleg.status == m.VORSCHLAG
    if not vorschlag and beleg.key in seen:
        beleg.status, beleg.selected = m.DUBLETTE, False
        beleg.detail = "in diesem Lauf schon gefunden (anderes Postfach oder Ordner)"
        return
    if not vorschlag:
        seen[beleg.key] = beleg.id
    entry = ctx.ledger.find(beleg.key)
    if entry and entry.status == GESENDET:
        beleg.status, beleg.selected = m.DUBLETTE, False
        beleg.detail = f"gesendet am {entry.finished[:10]}"
    elif entry and entry.status == IN_ARBEIT:
        beleg.status, beleg.selected = m.UNKLAR, False
        beleg.detail = m.STATUS_TEXT[m.UNKLAR]
    elif vorschlag:
        return
    elif not beleg.firma_id:
        beleg.status, beleg.selected = m.FIRMA_OFFEN, False
        beleg.detail = beleg.detail or m.STATUS_TEXT[m.FIRMA_OFFEN]
    elif target_of(ctx, beleg) is None:
        beleg.status, beleg.selected = m.OHNE_ZIEL, False
        beleg.detail = m.STATUS_TEXT[m.OHNE_ZIEL]


def _active_belegtyp(ctx: RunContext, belegtyp_id: str) -> Optional[m.Belegtyp]:
    belegtyp = ctx.conf.belegtyp(belegtyp_id)
    return belegtyp if belegtyp and belegtyp.active else None


def target_of(ctx: RunContext, beleg: m.Beleg) -> Optional[str]:
    """XML → E-Rechnungspostfach der Firma; alles andere → Zieladresse des Belegtyps der Firma."""
    if beleg.kind == "xml":
        return _erechnung_target(ctx, beleg.firma_id)
    return target_for(_active_belegtyp(ctx, beleg.belegtyp_id), ctx.secrets, beleg.firma_id)


def _vor_stichtag(ctx: RunContext, firma_id: str, eingang) -> bool:
    """Ohne eindeutige Firma gilt der späteste Stichtag aller Firmen (nie zu früh senden)."""
    tag = stichtag.von_firma(ctx.conf, firma_id) if firma_id and ctx.conf.firma(firma_id) \
        else stichtag.fuer_unklar(ctx.conf)
    return stichtag.vor_stichtag(eingang, tag)


def _mid_of(raw: bytes) -> str:
    return message_id_hash(message_id(email.parser.BytesHeaderParser().parsebytes(raw)))


def _nicht_lesbar(ctx: RunContext, account, profile, raw: bytes, exc: Exception) -> m.Beleg:
    """Eine Mail, an der die Aufbereitung scheitert, wird als Fehler gezeigt und stoppt das Postfach nicht (2d)."""
    sender, subject, mid_hash = "", "", ""
    try:
        kopf = email.parser.BytesHeaderParser().parsebytes(raw)
        sender, subject = absender_lesen(kopf)[0], decode_mail_header(kopf.get("Subject", ""))
        mid_hash = message_id_hash(message_id(kopf))
    except Exception:  # noqa: BLE001 – dann ohne Angaben
        logger.info("Kopfzeilen der fehlerhaften Mail nicht lesbar")
    ctx.log(f"Mail nicht lesbar ({profile.name}): {type(exc).__name__}, übersprungen")
    return _new_beleg(account, profile, profile.belegtyp_id or m.DEFAULT_BELEGTYP_ID, sender, subject, "", mid_hash,
                      "mailtext", status=m.FEHLER, selected=False, firma_id=account.firma_id,
                      detail="Mail ist beschädigt oder nicht lesbar, bitte manuell prüfen")


def collect(ctx: RunContext) -> List[m.Beleg]:
    """Alle Postfächer abrufen und Belege aufbereiten. Sendet nichts."""
    belege: List[m.Beleg] = []
    seen: Dict[str, str] = {}
    library = ctx.get_library()
    matched_mids: set = set()
    suggestions: List[m.Beleg] = []
    for account in ctx.conf.accounts:
        if ctx.should_stop():
            break
        if ctx.only_firma and account.firma_id not in ("", ctx.only_firma) \
                and ctx.only_firma not in account.empfaenger_firmen.values():
            continue
        if ctx.ohne_offene_probelaeufe and account.firma_id and getattr(
                ctx.conf.firma(account.firma_id), "probelauf_offen", False):
            continue                     # gemeinsame Postfächer bleiben; freigegeben() hält deren Belege zurück
        profiles = [p for p in ctx.conf.profiles if p.account_id == account.id and p.enabled]
        profiles += _template_profiles(ctx, account, library)
        if not profiles:
            continue
        password = ctx.secrets.password(account.id)
        if not password:
            ctx.log(f"Postfach „{account.name}“: kein Kennwort gespeichert")
            ctx.errors.append((account.firma_id, f"Postfach „{account.name}“: kein Kennwort gespeichert"))
            continue
        ctx.log(f"Postfach „{account.name}“ wird gelesen …")
        settings = stichtag.such_settings(ctx.conf.settings, stichtag.fuer_postfach(ctx.conf, account))
        try:
            for profile, raw in ctx.fetch(account, password, profiles, settings,
                                          log=ctx.log, should_stop=ctx.should_stop):
                try:
                    matched_mids.add(_mid_of(raw))
                    neue = process_message(ctx, account, profile, raw)
                except Exception as exc:  # noqa: BLE001 – eine Mail darf das Postfach nicht stoppen (2d)
                    neue = [_nicht_lesbar(ctx, account, profile, raw, exc)]
                for beleg in neue:
                    classify(ctx, beleg, seen)
                    belege.append(beleg)
            fetch_suggestions = ctx.fetch_suggestions or fetch_suggestion_headers
            for header in fetch_suggestions(account, password, settings, library.rechnungswoerter,
                                            log=ctx.log, should_stop=ctx.should_stop):
                if not _vor_stichtag(ctx, account.firma_id, getattr(header, "eingang", None)
                                     or stichtag.kopfdatum_aus_tag(header.date)):
                    suggestions.append(_suggestion(account, header, eigene_ziele(ctx)))
            fetch_bounces = ctx.fetch_bounces or fetch_bounce_messages
            for raw in fetch_bounces(account, password, ctx.conf.settings, log=ctx.log, should_stop=ctx.should_stop):
                try:
                    _add_bounce(ctx, account, raw)
                except Exception as exc:  # noqa: BLE001 – siehe oben
                    ctx.log(f"Rückläufer nicht lesbar ({type(exc).__name__}), übersprungen")
        except Exception as exc:  # noqa: BLE001 – ein Postfach darf die anderen nicht stoppen
            from belegbot.mail.autodetect import explain_error, ist_zugriffsfehler, tipp_klartext
            grund = explain_error(exc, account.provider)
            if ist_zugriffsfehler(grund):            # derselbe Tipp wie beim Testknopf (2k)
                grund = f"{grund} {tipp_klartext(account.provider)}"
            text = f"Postfach „{account.name}“: {grund}"
            ctx.log(text)
            ctx.errors.append((account.firma_id, text))
    excluded = ctx.conf.excluded_keys()
    for beleg in suggestions:   # Auffangnetz: nur, was kein Profil getroffen hat; nie senden
        mid = beleg.message_id_hash
        if mid and mid not in matched_mids and not is_excluded(beleg.key, mid, excluded, sender=beleg.sender):
            matched_mids.add(mid)
            _frueherer_versand(ctx, beleg)
            belege.append(beleg)
    ctx.log(f"{anzahl(sum(1 for b in belege if b.status == m.NEU), 'Beleg', 'Belege')} bereit, "
            f"{anzahl(sum(1 for b in belege if b.status == m.VORSCHLAG), 'Vorschlag', 'Vorschläge')}, "
            f"{len(belege)} insgesamt")
    return belege


def _template_profiles(ctx: RunContext, account: m.MailAccount, library: Library) -> List[m.InvoiceProfile]:
    """Vorlagen des Postfachs ohne die, die das Postfach oder seine Firma abgewählt hat."""
    firma = ctx.conf.firma(account.firma_id)
    off = set(firma.vorlagen_aus) if firma else set()
    return [p for p in template_profiles(account, library) if p.vorlage_id not in off]


def _add_bounce(ctx: RunContext, account: m.MailAccount, raw: bytes) -> None:
    """Rückläufer von DATEV der Firma zuordnen: über die Zieladresse im Text, sonst über das Postfach."""
    found = erkenne_ruecklaeufer(raw)
    if found is None or any(r.mid_hash == found.mid_hash for r in ctx.ruecklaeufer):
        return
    targets = {(ctx.secrets.target_address(f.id, b.id) or "").strip().lower(): f.id
               for f in ctx.conf.firmen for b in ctx.conf.belegtypen}
    firmen = {targets[a] for a in found.ziel_adressen if a in targets}
    found.firma_id = next(iter(firmen)) if len(firmen) == 1 else account.firma_id
    found.ziel_adressen = []   # nie im Klartext speichern
    ctx.ruecklaeufer.append(found)
    ctx.log(f"Rückläufer von DATEV erkannt ({found.datum}): {found.grund}")


def _suggestion(account: m.MailAccount, header, ziele: List[str]) -> m.Beleg:
    kopf = getattr(header, "kopf", None)
    gesperrt = datev_sperre.grund(kopf, ziele) if kopf is not None else datev_sperre.grund_absender(header.sender)
    return m.Beleg(id=uuid.uuid4().hex, account_id=account.id, profile_id="", profile_name="Vorschlag",
                   belegtyp_id=m.DEFAULT_BELEGTYP_ID, sender=header.sender[:120], subject=header.subject[:200],
                   date=header.date, message_id_hash=header.message_id_hash, content_hash="",
                   kind="datev" if gesperrt else "vorschlag", status=m.DATEV if gesperrt else m.VORSCHLAG,
                   selected=False, key=ledger_key("vorschlag", header.message_id_hash, ""),
                   detail=gesperrt or "rechnungsähnlich, aber Absender nicht angelernt – „Als Rechnungsabsender "
                                       "anlernen“ holt das nach")


def _frueherer_versand(ctx: RunContext, beleg: m.Beleg) -> None:
    """„Schon gesendet“ bleibt sichtbar, auch wenn der Absender nicht (mehr) angelernt ist (2u). Hier liegen nur die
    Kopfzeilen vor, daher zählt die Mail; beim Senden entscheidet weiter der Schlüssel des einzelnen Belegs."""
    entry = ctx.ledger.zur_mail(beleg.message_id_hash) if beleg.status == m.VORSCHLAG else None
    if entry is not None and entry.status == GESENDET:
        _mark([beleg], m.DUBLETTE, f"aus dieser Mail gesendet am {entry.finished[:10]}")
    elif entry is not None:
        _mark([beleg], m.UNKLAR, m.STATUS_TEXT[m.UNKLAR])


def send_selected(ctx: RunContext, belege: List[m.Beleg]) -> List[m.Beleg]:
    """Sendet die ausgewählten Belege; jede Sendung wird vorher als „in Arbeit“ protokolliert."""
    for beleg in belege:
        if ctx.should_stop():
            break
        if not (beleg.selected and beleg.sendable):
            continue
        if datev_sperre.grund_absender(beleg.sender):      # letzte Sicherung vor dem Versand
            beleg.status, beleg.selected, beleg.detail = m.DATEV, False, datev_sperre.GRUND
            ctx.log(f"Nie gesendet: {datev_sperre.GRUND}")
            continue
        if beleg.nur_von_hand and not beleg.von_hand:      # Vorschläge nie ohne Freigabe im Probelauf (2d-1)
            ctx.log(f"Nicht gesendet, nicht von Hand freigegeben: {beleg.filename}")
            continue
        entry = ctx.ledger.find(beleg.key)
        if entry and entry.status == GESENDET:
            beleg.status, beleg.detail = m.DUBLETTE, f"gesendet am {entry.finished[:10]}"
            continue
        if entry and entry.status == IN_ARBEIT:
            if beleg.status != m.UNKLAR:
                continue
            ctx.ledger.resolve_unclear(beleg.key, m.FEHLER)
        account = ctx.conf.account(beleg.account_id)
        target = target_of(ctx, beleg)
        password = ctx.secrets.password(beleg.account_id) if account else None
        if account is None or not password or target is None:
            beleg.status, beleg.detail = m.OHNE_ZIEL if target is None else m.FEHLER, "Postfach oder Zieladresse fehlt"
            continue
        if beleg.nur_von_hand:
            zusatz = ", Absender nicht bestätigt" if beleg.unbestaetigt else ""
            beleg.detail = f"von Hand freigegeben{zusatz}" + (f" ({beleg.detail})" if beleg.detail else "")
            ctx.log(f"{beleg.filename}: {beleg.detail}")
        led = ctx.ledger.begin(beleg.key, message_id_hash=beleg.message_id_hash, content_hash=beleg.content_hash,
                               account_id=account.id, belegtyp_id=beleg.belegtyp_id, firma_id=beleg.firma_id,
                               target=mask_address(target),
                               sender=beleg.sender[:80], subject=beleg.subject[:100], date=beleg.date,
                               filename=beleg.filename)
        result = ctx.send(account, password, target, Path(beleg.path), beleg.filename, beleg.send_subject)
        note = beleg.detail if result.status == m.GESENDET and beleg.detail != m.STATUS_TEXT.get(beleg.status) else ""
        ctx.ledger.finish(led, result.status, result.code, result.detail or note)
        beleg.status, beleg.detail = result.status, result.detail
        ctx.log(f"{beleg.filename} → {mask_address(target)}: {m.STATUS_TEXT.get(result.status, result.status)}"
                + (f" ({result.detail})" if result.detail else ""))
    return belege


def run(ctx: RunContext, dry_run: bool = False) -> RunReport:
    """Ein Lauf. Solange der erste Probelauf nicht bestätigt ist, wird nie gesendet."""
    belege = collect(ctx)
    must_dry = dry_run or not ctx.conf.settings.first_run_done
    if not must_dry:
        send_selected(ctx, freigegeben(ctx.conf, belege))
    _raeume_auf(ctx, belege)
    return RunReport(belege=belege, dry_run=must_dry)


def _raeume_auf(ctx: RunContext, belege: List[m.Beleg]) -> None:
    """Aufbereitete Dateien nicht gesendeter Belege löschen (2d): Sie entstehen bei jedem Abruf neu und füllten sonst
    die Platte. Die Originale bleiben im Postfach; gesendete PDFs bleiben bis ``keep_outbox_days``."""
    for beleg in belege:
        if beleg.path and beleg.status != m.GESENDET:
            shutil.rmtree(ctx.outbox / beleg.id, ignore_errors=True)
            beleg.path = ""


def freigegeben(conf: m.Config, belege: List[m.Beleg]) -> List[m.Beleg]:
    """Probelauf vor dem ersten Senden je Firma: Belege neuer Firmen abwählen und mit Hinweis zurückhalten."""
    offen = {f.id for f in conf.firmen if f.probelauf_offen}
    for beleg in belege:
        if beleg.firma_id in offen and beleg.status == m.NEU:
            beleg.selected, beleg.detail = False, PROBELAUF_FIRMA_OFFEN
    return [b for b in belege if b.firma_id not in offen]


def cleanup_outbox(outbox: Path, keep_days: int, now: Optional[float] = None) -> int:
    """Löscht Ausgangsordner älter als ``keep_days``. Gibt die Anzahl gelöschter Ordner zurück."""
    if not outbox.is_dir() or keep_days <= 0:
        return 0
    limit = (now or time.time()) - keep_days * 86400
    removed = 0
    for child in outbox.iterdir():
        if child.is_dir() and child.stat().st_mtime < limit:
            shutil.rmtree(child, ignore_errors=True)
            removed += 1
    return removed
