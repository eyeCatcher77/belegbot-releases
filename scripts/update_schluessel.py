"""Schlüssel für Updates erzeugen und Releases unterschreiben (Stufe 2v). Nur für den Herausgeber, nie im Programm.

  .venv\\Scripts\\python scripts\\update_schluessel.py erzeugen --datei E:\\haupt.belegbotkey
  .venv\\Scripts\\python scripts\\update_schluessel.py unterschreiben --schluessel E:\\haupt.belegbotkey ORDNER
  .venv\\Scripts\\python scripts\\update_schluessel.py pruefen ORDNER

Der private Schlüssel steht nur verschlüsselt in der Datei (Argon2id und SecretBox aus PyNaCl). Das Kennwort wird nur
verdeckt abgefragt, nie als Argument angenommen und nie ausgegeben. Anleitung Schritt für Schritt: docs/RELEASE.md
"""

from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import json
import os
import sys
import unicodedata
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nacl.exceptions import CryptoError
from nacl.pwhash import argon2id
from nacl.secret import SecretBox
from nacl.signing import SigningKey
from nacl.utils import random as zufall

from belegbot import config as cfg
from belegbot import update

KENNUNG, ENDUNG = "BELEGBOT-UPDATE-SCHLUESSEL-V1", ".belegbotkey"     # beides kennt auch scripts/leak_gate.py
MINDESTLAENGE = 12
OPSLIMIT, MEMLIMIT = argon2id.OPSLIMIT_SENSITIVE, argon2id.MEMLIMIT_SENSITIVE      # 1 GB Speicher, einige Sekunden
OPSLIMIT_MIN, MEMLIMIT_MIN = argon2id.OPSLIMIT_MIN, argon2id.MEMLIMIT_MIN
OPSLIMIT_MAX, MEMLIMIT_MAX = 20, 4 * 1024**3                          # eine veränderte Datei soll den PC nicht lahmlegen
ZIEL_REPO = "eyeCatcher77/belegbot-releases"
ANGABEN, VERSIONSDATEI, TESTPAKET = "angaben.json", "version.json", "TESTPAKET.txt"
KOPIE = "BelegBot-Setup-win64.exe"          # gleicher Installer für den festen Download-Link, nicht für die Update-Suche


class Abbruch(Exception):
    """Der Text ist für die Anzeige gedacht."""


def _b64(daten: bytes) -> str:
    return base64.b64encode(daten).decode("ascii")


def _kennwort(frage: str) -> str:
    """Nur verdeckt: Kann die Konsole die Eingabe nicht verbergen, wird abgebrochen statt sichtbar gefragt."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return unicodedata.normalize("NFC", getpass.getpass(frage))
        except (getpass.GetPassWarning, EOFError):
            raise Abbruch("Das Kennwort lässt sich hier nicht verdeckt eingeben. Bitte in einem normalen "
                          "PowerShell-Fenster starten.") from None


def _ableiten(kennwort: str, salz: bytes, opslimit: int, memlimit: int) -> SecretBox:
    try:
        return SecretBox(argon2id.kdf(SecretBox.KEY_SIZE, kennwort.encode("utf-8"), salz, opslimit, memlimit))
    except (RuntimeError, MemoryError):
        raise Abbruch("Zu wenig freier Arbeitsspeicher (nötig ist etwa 1 GB). Bitte andere Programme schließen.") from None


# ---------- Schlüsseldatei ----------
def _ziel_pruefen(pfad: Path) -> Path:
    if pfad.suffix != ENDUNG:
        raise Abbruch(f"Der Dateiname muss auf {ENDUNG} enden.")
    pfad = pfad.resolve()
    if not pfad.parent.is_dir():
        raise Abbruch(f"Den Ordner gibt es nicht: {pfad.parent}")
    for ordner in pfad.parents:
        if ordner == ROOT or (ordner / ".git").exists():
            raise Abbruch(f"Der Schlüssel darf nicht in einem Projektordner liegen ({ordner}). Bitte einen USB-Stick nehmen.")
    if pfad.exists():
        raise Abbruch(f"Die Datei gibt es schon, sie wird nie überschrieben: {pfad}")
    return pfad


def _datei_lesen(pfad: Path) -> dict:
    """Felder prüfen, noch ohne Kennwort."""
    kaputt = Abbruch(f"Das ist keine gültige Schlüsseldatei: {pfad}")
    kopf, _, rest = pfad.read_bytes()[:10_000].partition(b"\n")
    if kopf.strip() != KENNUNG.encode("ascii"):
        raise kaputt
    try:
        daten = json.loads(rest)
        werte = {k: base64.b64decode(daten[k], validate=True) for k in ("salz", "geheim")}
        werte["oeffentlich"] = str(daten["oeffentlich"])
        werte["opslimit"], werte["memlimit"] = daten["opslimit"], daten["memlimit"]
        if not (daten["ableitung"] == "argon2id" and len(werte["salz"]) == argon2id.SALTBYTES
                and type(werte["opslimit"]) is int and OPSLIMIT_MIN <= werte["opslimit"] <= OPSLIMIT_MAX
                and type(werte["memlimit"]) is int and MEMLIMIT_MIN <= werte["memlimit"] <= MEMLIMIT_MAX):
            raise ValueError
    except (ValueError, KeyError, TypeError, RecursionError):
        raise kaputt from None
    return werte


def entsperren(pfad: Path, kennwort: str) -> SigningKey:
    werte = _datei_lesen(pfad)
    try:
        schluessel = SigningKey(_ableiten(kennwort, werte["salz"], werte["opslimit"], werte["memlimit"])
                                .decrypt(werte["geheim"]))
    except (CryptoError, ValueError, TypeError):
        raise Abbruch("Das Kennwort ist falsch oder die Schlüsseldatei ist beschädigt.") from None
    if bytes(schluessel.verify_key).hex() != werte["oeffentlich"]:
        raise Abbruch("Die Schlüsseldatei wurde verändert: Der öffentliche Teil passt nicht zum privaten.")
    return schluessel


def erzeugen(datei: str) -> None:
    pfad = _ziel_pruefen(Path(datei))
    kennwort = _kennwort(f"Neues Kennwort für diesen Schlüssel (mindestens {MINDESTLAENGE} Zeichen): ")
    if len(kennwort) < MINDESTLAENGE:
        raise Abbruch(f"Das Kennwort ist zu kurz, nötig sind mindestens {MINDESTLAENGE} Zeichen.")
    if _kennwort("Kennwort wiederholen: ") != kennwort:
        raise Abbruch("Die beiden Kennwörter sind verschieden. Es wurde nichts angelegt.")
    schluessel, salz = SigningKey.generate(), zufall(argon2id.SALTBYTES)
    oeffentlich = bytes(schluessel.verify_key).hex()
    geheim = bytes(_ableiten(kennwort, salz, OPSLIMIT, MEMLIMIT).encrypt(bytes(schluessel)))
    inhalt = {"hinweis": "Privater Schlüssel für BelegBot-Updates. Nicht weitergeben, nicht ins Internet stellen.",
              "oeffentlich": oeffentlich, "ableitung": "argon2id", "opslimit": OPSLIMIT, "memlimit": MEMLIMIT,
              "salz": _b64(salz), "geheim": _b64(geheim)}
    with open(pfad, "x", encoding="ascii", newline="\n") as ziel:                  # „x“: nie überschreiben
        try:
            ziel.write(f"{KENNUNG}\n{json.dumps(inhalt, indent=1)}\n")
            ziel.flush()
            os.fsync(ziel.fileno())
        except OSError:
            ziel.close()
            pfad.unlink(missing_ok=True)
            raise
    entsperren(pfad, kennwort)                                                     # vom Datenträger zurücklesen
    print(f"Schlüsseldatei angelegt und geprüft: {pfad}")
    print("Öffentlicher Schlüssel (nur dieser darf weitergegeben werden):")
    print(f"  {oeffentlich}")


# ---------- Release-Ordner ----------
def _quelle() -> update.Quelle:
    """Dieselbe Prüfung wie im Programm, mit den Schlüsseln aus belegbot/config.py."""
    return update.Quelle(schluessel=cfg.UPDATE_SCHLUESSEL)


def _installer_pruefen(ordner: Path, angebot: update.Angebot) -> Path:
    """Name, Adresse, Größe und selbst gerechnete Prüfsumme müssen zu den Angaben passen, die Kopie zum Installer."""
    name = f"BelegBot-Setup-{angebot.version}.exe"
    if angebot.installer_url != f"{_quelle().installer_anfang}v{angebot.version}/{name}":
        raise Abbruch(f"Die Download-Adresse passt nicht zu Version {angebot.version}: {angebot.installer_url}")
    installer = ordner / name
    if not installer.is_file():
        raise Abbruch(f"Der Installer fehlt: {installer}")
    with open(installer, "rb") as datei:
        summe = hashlib.file_digest(datei, "sha256").hexdigest()
    if summe != angebot.sha256 or installer.stat().st_size != angebot.groesse:
        raise Abbruch(f"Der Installer passt nicht zu den Angaben (SHA-256 {summe}). Bitte das Paket neu bauen.")
    kopie = ordner / KOPIE
    if not kopie.is_file():
        raise Abbruch(f"Die Kopie für den festen Download-Link fehlt: {kopie}. Bitte das Paket neu bauen.")
    with open(kopie, "rb") as datei:
        if hashlib.file_digest(datei, "sha256").hexdigest() != angebot.sha256:
            raise Abbruch(f"{KOPIE} ist nicht gleich {name}. Bitte das Paket neu bauen.")
    return installer


def pruefen(ordner: Path) -> tuple:
    """Fertigen Release-Ordner prüfen: Unterschrift wie in BelegBot, dann der Installer."""
    if (ordner / TESTPAKET).exists():
        raise Abbruch("Das ist ein Testpaket. Es darf nicht unterschrieben oder veröffentlicht werden.")
    if not (ordner / VERSIONSDATEI).is_file():
        raise Abbruch(f"{VERSIONSDATEI} fehlt, das Paket ist noch nicht unterschrieben: {ordner}")
    angebot = update.angebot_lesen((ordner / VERSIONSDATEI).read_bytes(), _quelle())
    return angebot, _installer_pruefen(ordner, angebot)


def unterschreiben(datei: str, ordner: Path) -> None:
    ordner, pfad = ordner.resolve(), Path(datei)
    ziel = ordner / VERSIONSDATEI
    if (ordner / TESTPAKET).exists():
        raise Abbruch("Das ist ein Testpaket. Es darf nicht unterschrieben oder veröffentlicht werden.")
    if ziel.exists():
        raise Abbruch(f"Das Paket ist schon unterschrieben: {ziel}. Zum Wiederholen diese Datei vorher löschen.")
    if not (ordner / ANGABEN).is_file():
        raise Abbruch(f"{ANGABEN} fehlt. Bitte zuerst scripts\\release-paket.ps1 ausführen: {ordner}")
    roh = (ordner / ANGABEN).read_bytes()
    angebot = update.angaben_lesen(roh, _quelle())
    installer = _installer_pruefen(ordner, angebot)
    if _datei_lesen(pfad)["oeffentlich"] not in cfg.UPDATE_SCHLUESSEL:
        raise Abbruch("Der öffentliche Teil dieses Schlüssels steht nicht in belegbot\\config.py (UPDATE_SCHLUESSEL). "
                      "BelegBot würde das Update ablehnen.")
    print("Das wird unterschrieben:")
    for was, wert in (("Version", angebot.version), ("Datum", angebot.datum), ("Datei", installer),
                      ("SHA-256", angebot.sha256), ("Größe", f"{angebot.groesse} Bytes"), ("Hinweis", angebot.hinweis or "–")):
        print(f"  {was + ':':<9}{wert}")
    schluessel = entsperren(pfad, _kennwort("Stimmt alles? Dann bitte das Kennwort des Schlüssels eingeben: "))
    fertig = json.dumps({"angaben": _b64(roh), "unterschrift": _b64(schluessel.sign(update.KONTEXT + roh).signature)},
                        indent=1).encode("ascii") + b"\n"
    update.angebot_lesen(fertig, _quelle())                                        # erst prüfen, dann schreiben
    with open(ziel, "xb") as aus:
        aus.write(fertig)
    try:
        pruefen(ordner)
    except (Abbruch, update.UpdateFehler, OSError):
        ziel.unlink(missing_ok=True)
        raise
    print("Unterschrieben und wie in BelegBot geprüft: " + str(ziel))
    print("Nicht ausgeführt - von Hand hochladen (Anleitung: docs\\RELEASE.md):")
    v = angebot.version
    print(f"  gh release create v{v} '{installer}' '{ordner / KOPIE}' '{ziel}' --repo {ZIEL_REPO} --title 'BelegBot {v}' "
          f"--notes 'BelegBot {v}' --latest")


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    befehle = parser.add_subparsers(dest="befehl", required=True)
    neu = befehle.add_parser("erzeugen", help="neuen Schlüssel anlegen (überschreibt nie)")
    neu.add_argument("--datei", required=True, help=f"neue Datei mit der Endung {ENDUNG}, z. B. auf einem USB-Stick")
    zeichnen = befehle.add_parser("unterschreiben", help="Release-Ordner unterschreiben")
    zeichnen.add_argument("--schluessel", required=True, help=f"Schlüsseldatei ({ENDUNG})")
    zeichnen.add_argument("ordner", type=Path, help="Ordner von scripts\\release-paket.ps1")
    probe = befehle.add_parser("pruefen", help="fertigen Release-Ordner prüfen")
    probe.add_argument("ordner", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.befehl == "erzeugen":
            erzeugen(args.datei)
        elif args.befehl == "unterschreiben":
            unterschreiben(args.schluessel, args.ordner)
        else:
            angebot, installer = pruefen(args.ordner.resolve())
            print(f"In Ordnung: Version {angebot.version}, gültig unterschrieben, Installer passt ({installer.name}).")
    except update.UnterschriftFehler as exc:
        print(f"Abbruch: Die Unterschrift ist ungültig ({exc.grund}).")
        return 1
    except (Abbruch, update.UpdateFehler, OSError) as exc:
        print(f"Abbruch: {exc}")
        return 1
    except KeyboardInterrupt:
        print("Abgebrochen.")
        return 1
    return 0


if __name__ == "__main__":
    for kanal in (sys.stdout, sys.stderr):
        kanal.reconfigure(errors="replace")
    sys.exit(main())
