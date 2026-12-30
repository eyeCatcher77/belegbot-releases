# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller, onedir: pyinstaller belegbot.spec --noconfirm  →  dist/BelegBot/BelegBot.exe"""

import sys
from importlib.metadata import distribution
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

project_root = Path(SPECPATH).resolve()

# Läuft BelegBot noch aus dem Zielordner, vor dem Löschen abbrechen (kein halb gelöschtes dist\BelegBot).
sys.path.insert(0, str(project_root / "scripts"))
from build_guard import pruefe_ziel  # noqa: E402

pruefe_ziel(Path(DISTPATH) / "BelegBot")

# Lizenztexte der mitgelieferten Pakete nach _internal\lizenzen (MIT, BSD und MPL verlangen den Hinweis bei Weitergabe).
# PySide6/Qt: das Paket selbst enthält keinen LGPL-Text, daher LGPL 3 und GPL 3 (gnu.org) aus dem Ordner lizenzen.
lizenzen = [(str(project_root / name), "lizenzen/BelegBot") for name in ("LICENSE", "NOTICE")]
lizenzen += [(str(project_root / "lizenzen" / "Qt-PySide6" / name), "lizenzen/Qt-PySide6")
             for name in ("LGPL-3.0.txt", "GPL-3.0.txt")]
for paket in ("keyring", "pillow", "openpyxl", "et_xmlfile", "python-docx", "lxml", "typing_extensions", "truststore",
              "certifi", "pypdf", "jaraco.classes", "jaraco.functools", "jaraco.context", "more-itertools",
              "pywin32-ctypes", "pyinstaller", "dkimpy", "dnspython", "pynacl", "cffi", "pycparser"):
    dist = distribution(paket)
    texte = [f for f in dist.files if f.name.upper().startswith(("LICEN", "COPYING"))]
    if not texte:
        raise SystemExit(f"Kein Lizenztext gefunden: {paket}")
    lizenzen += [(str(dist.locate_file(f)), f"lizenzen/{paket}") for f in texte]
lizenzen.append((str(Path(sys.base_prefix) / "LICENSE.txt"), "lizenzen/Python"))

a = Analysis(
    [str(project_root / "belegbot" / "__main__.py")],
    pathex=[str(project_root)],
    binaries=[],
    datas=[(str(project_root / "assets"), "assets"), (str(project_root / "DATENSCHUTZ.md"), "."),
           (str(project_root / "belegbot" / "data"), "belegbot/data")] + lizenzen + collect_data_files("certifi"),
    hiddenimports=(collect_submodules("keyring.backends") + collect_submodules("belegbot")
                   + collect_submodules("truststore") + ["certifi", "_cffi_backend"]
                   + collect_submodules("dns.rdtypes")),        # lädt dnspython erst beim Lesen einer Antwort
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # httpx … anyio: freiwillige Zusätze von dnspython (DNS über HTTPS), nur zufällig in der Entwicklungsumgebung
    excludes=["pytest", "tkinter", "aiosmtpd", "pymap", "httpx", "httpcore", "h2", "aioquic", "trio", "anyio"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="BelegBot",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[str(project_root / "assets" / "belegbot.ico")],
)

coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, upx_exclude=[], name="BelegBot")
