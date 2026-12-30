"""Paketordner für MSIX aus einem fertigen Bau zusammenstellen und prüfen (Stufe 3a). Aufruf über msix-paket.ps1.

Kopiert den Bau, setzt die Werte in ``packaging/msix/AppxManifest.xml`` ein, erzeugt die Logos aus dem Programmsymbol
und lässt Windows das Manifest lesen. Packt, signiert, lädt und registriert nichts.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import uuid
import xml.etree.ElementTree as ET  # nur das eigene, eben erzeugte Manifest  # nosec B405
from pathlib import Path
from xml.sax.saxutils import escape  # nur Schreiben, kein Parser  # nosec B406

ROOT = Path(__file__).resolve().parents[1]
VORLAGE = ROOT / "packaging" / "msix" / "AppxManifest.xml"
SYMBOL = ROOT / "assets" / "belegbot.png"
MANIFEST = "AppxManifest.xml"
AUTOSTART = "BelegBot-Autostart.exe"
FLIESS = "{http://schemas.microsoft.com/appx/manifest/foundation/windows10}"


class PaketFehler(Exception):
    """Text für die Anzeige."""


def manifest(name: str, herausgeber: str, herausgeber_anzeige: str, anzeigename: str, version: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9.-]{3,50}", name):
        raise PaketFehler("Paketname ungültig: 3 bis 50 Zeichen, nur Buchstaben, Ziffern, Punkt und Bindestrich")
    if not herausgeber.startswith("CN="):
        raise PaketFehler("Herausgeber ungültig: Er beginnt mit CN= und steht so im Partner Center")
    if not re.fullmatch(r"[0-9]{1,5}(\.[0-9]{1,5}){2}", version):
        raise PaketFehler(f"Version ungültig: {version}")
    text = VORLAGE.read_text(encoding="utf-8")
    for feld, wert in {"NAME": name, "HERAUSGEBER": herausgeber, "HERAUSGEBER_ANZEIGE": herausgeber_anzeige,
                       "ANZEIGENAME": anzeigename, "VERSION": f"{version}.0"}.items():
        if not wert.strip():
            raise PaketFehler(f"Angabe fehlt: {feld}")
        text = text.replace("{{" + feld + "}}", escape(wert, {'"': "&quot;"}))
    return text


def logos(ziel: Path) -> None:
    """Grundgrößen, dazu die Varianten für hohe Auflösung und Taskleiste (wirken erst mit einer resources.pri)."""
    from PIL import Image
    ziel.mkdir()
    with Image.open(SYMBOL) as quelle:
        symbol = quelle.convert("RGBA")

    def bild(name: str, breite: int, hoehe: int, anteil: float = 1.0) -> None:
        kante = round(min(breite, hoehe) * anteil)
        flaeche = Image.new("RGBA", (breite, hoehe), (0, 0, 0, 0))
        klein = symbol.resize((kante, kante), Image.Resampling.LANCZOS)
        flaeche.paste(klein, ((breite - kante) // 2, (hoehe - kante) // 2))
        flaeche.save(ziel / f"{name}.png")

    for name, breite, hoehe, anteil in (("StoreLogo", 50, 50, 1.0), ("Square44x44Logo", 44, 44, 1.0),
                                        ("Square150x150Logo", 150, 150, 0.66), ("Wide310x150Logo", 310, 150, 0.66)):
        bild(name, breite, hoehe, anteil)
        bild(f"{name}.scale-200", breite * 2, hoehe * 2, anteil)
    for kante in (16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 72, 80, 96, 256):
        for form in ("", "_altform-unplated", "_altform-lightunplated"):
            bild(f"Square44x44Logo.targetsize-{kante}{form}", kante, kante)


def windows_fehler(datei: Path) -> str:
    """Windows das Manifest lesen lassen (``IAppxFactory.CreateManifestReader``): "" = angenommen, sonst der Fehlercode."""
    import ctypes

    def guid(text: str):
        return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)

    def methode(objekt, nummer: int, *typen):
        tabelle = ctypes.cast(objekt, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *typen)(tabelle[nummer])

    ole32, shlwapi = ctypes.WinDLL("ole32"), ctypes.WinDLL("shlwapi")
    shlwapi.SHCreateStreamOnFileEx.argtypes = [ctypes.c_wchar_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_int,
                                               ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    fabrik, strom, leser = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    begonnen = ole32.CoInitializeEx(None, 2) >= 0
    try:
        ergebnis = ole32.CoCreateInstance(guid("5842a140-ff9f-4166-8f5c-62f5b7b0c781"), None, 1,
                                          guid("beb94909-e451-438b-b5a7-d79e767b75d8"), ctypes.byref(fabrik))
        if ergebnis >= 0:
            ergebnis = shlwapi.SHCreateStreamOnFileEx(str(datei), 0x20, 0, 0, None, ctypes.byref(strom))    # nur lesen
        if ergebnis >= 0:
            ergebnis = methode(fabrik, 5, ctypes.c_void_p, ctypes.c_void_p)(fabrik, strom, ctypes.byref(leser))
        return "" if ergebnis >= 0 else f"0x{ergebnis & 0xFFFFFFFF:08X}"
    finally:
        for objekt in (leser, strom, fabrik):
            if objekt.value:
                methode(objekt, 2)(objekt)                   # Release
        if begonnen:
            ole32.CoUninitialize()


def pruefen(ordner: Path, version: str) -> None:
    datei = ordner / MANIFEST
    text = datei.read_text(encoding="utf-8")
    if "{{" in text:
        raise PaketFehler("Im Manifest steht noch ein Platzhalter")
    wurzel = ET.fromstring(text)  # eigene Datei, siehe oben  # nosec B314
    if wurzel.find(f"{FLIESS}Identity").get("Version") != f"{version}.0":
        raise PaketFehler("Version im Manifest passt nicht zum Bau")
    genannt = re.findall(r'(?:"|>)(Assets\\[^"<]+|[^"<>\\]+\.exe)(?="|<)', text)
    noetig = [n for n in genannt if n != "belegbot.exe"]     # der Name für die Eingabeaufforderung, keine Datei
    for name in (*noetig, "_internal", "LICENSE", "NOTICE"):
        if not (ordner / name).exists():
            raise PaketFehler(f"Im Paketordner fehlt {name}")
    fehler = windows_fehler(datei)
    if fehler:
        raise PaketFehler(f"Windows nimmt das Manifest nicht an ({fehler})")


def bauen(build: Path, ziel: Path, version: str, **werte: str) -> None:
    text = manifest(version=version, **werte)                # erst alle Angaben prüfen, dann schreiben
    if ziel.exists():
        if any(ziel.iterdir()) and not (ziel / MANIFEST).is_file():
            raise PaketFehler(f"Der Ordner gehört nicht zu diesem Skript und bleibt unberührt: {ziel}")
        shutil.rmtree(ziel)
    shutil.copytree(build, ziel)
    (ziel / MANIFEST).write_text(text, encoding="utf-8")
    shutil.copy2(ziel / "BelegBot.exe", ziel / AUTOSTART)
    for name in ("LICENSE", "NOTICE"):
        shutil.copy2(ROOT / name, ziel / name)
    logos(ziel / "Assets")
    pruefen(ziel, version)


def main() -> int:
    parser = argparse.ArgumentParser(description="Paketordner für MSIX bauen und prüfen")
    for name in ("build", "ziel"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    for name in ("version", "name", "herausgeber", "herausgeber-anzeige", "anzeigename"):
        parser.add_argument(f"--{name}", required=True)
    werte = vars(parser.parse_args())
    try:
        bauen(**werte)
    except (PaketFehler, OSError, ET.ParseError) as exc:
        print(f"FEHLER: {exc}")
        return 1
    ordner = werte["ziel"]
    dateien = [p for p in ordner.rglob("*") if p.is_file()]
    print(f"Paketordner geprüft: {ordner}")
    print(f"  {len(dateien)} Dateien, {sum(p.stat().st_size for p in dateien) / 1_000_000:.1f} MB, Version {werte['version']}.0")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
