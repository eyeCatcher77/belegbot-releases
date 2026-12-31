<#
.SYNOPSIS
  Baut aus einem fertigen PyInstaller-Ordner den Installer und schreibt angaben.json. Unterschreibt und laedt nichts hoch.

.DESCRIPTION
  1. prueft den Build-Ordner und dass seine Version zu belegbot\config.py passt,
  2. ruft Inno Setup (ISCC.exe) mit installer\belegbot.iss auf,
  3. berechnet SHA-256 und Groesse, schreibt angaben.json und liest sie mit derselben Pruefung wie BelegBot zurueck,
  4. legt daneben eine gleiche Kopie BelegBot-Setup-win64.exe ab. Auf diesen Namen ohne Version zeigen Startseite und
     Anleitung; die Update-Suche nutzt weiter den Namen mit Version,
  5. nennt den Befehl zum Unterschreiben. Erst scripts\update_schluessel.py macht daraus version.json und nennt danach
     den Befehl zum Hochladen. Ausgefuehrt wird beides nur von Hand, siehe docs\RELEASE.md.

  Der Installer wird nur erzeugt, nie gestartet. Ohne Inno Setup endet das Skript mit Exit 2 und nennt den Befehl
  zum Installieren. Diese Datei bleibt reines ASCII: Windows PowerShell 5.1 liest Umlaute ohne BOM falsch.

  Steht in DATENSCHUTZ.md noch der Platzhalter [DATENSCHUTZ-KONTAKT] oder ist in belegbot\config.py kein Schluessel
  fuer Updates eingetragen (UPDATE_SCHLUESSEL), bricht das Skript ab, ebenso ohne Eintrag fuer diese Version in
  belegbot\data\neuerungen.json ("Was ist neu?"). Nur mit -Testpaket baut es trotzdem. Ein Testpaket enthaelt
  TESTPAKET.txt und laesst sich nicht unterschreiben.

.EXAMPLE
  .\scripts\release-paket.ps1
  .\scripts\release-paket.ps1 -Build build\dist-2o\BelegBot -Ausgabe build\release-0.14.0
#>
[CmdletBinding()]
param(
    [string]$Build = "",        # Ordner mit BelegBot.exe, Vorgabe dist\BelegBot
    [string]$Ausgabe = "",      # Vorgabe build\release-<Version>
    [string]$Hinweis = "",      # kurzer Text im Update-Hinweis, Vorgabe: erster Satz aus belegbot\data\neuerungen.json
    [string]$Version = "",      # Vorgabe: die EXE wird gefragt
    [string]$Iscc = "",         # Vorgabe: uebliche Orte von Inno Setup 6
    [string]$Python = "",       # Vorgabe: .venv
    [switch]$Testpaket          # nur zum Ausprobieren: Platzhalter und fehlende Schluessel erlaubt, nicht veroeffentlichen
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$zielRepo = "eyeCatcher77/belegbot-releases"     # steht auch in belegbot\update.py und scripts\update_schluessel.py

function Resolve-Voll([string]$Pfad) {
    return $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Pfad).TrimEnd("\", "/")
}

# 1. Build und Version
if (-not $Build) { $Build = Join-Path $repo "dist\BelegBot" }
$Build = Resolve-Voll $Build
$exe = Join-Path $Build "BelegBot.exe"
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw "BelegBot.exe nicht gefunden: $exe" }
if (-not (Test-Path -LiteralPath (Join-Path $Build "_internal\lizenzen") -PathType Container)) {
    throw "Lizenztexte fehlen im Build: _internal\lizenzen"
}
# Fehlt die Datei ganz, bricht Inno Setup ab (belegbot.iss nimmt sie aus dem Build)
$datenschutz = Join-Path $Build "_internal\DATENSCHUTZ.md"
if (-not $Testpaket -and (Test-Path -LiteralPath $datenschutz) -and
    (Select-String -LiteralPath $datenschutz -SimpleMatch "[DATENSCHUTZ-KONTAKT]" -Quiet)) {
    throw "In DATENSCHUTZ.md steht noch der Platzhalter [DATENSCHUTZ-KONTAKT]. Bitte die Adresse eintragen und neu bauen."
}
if (-not $Python) { $Python = Join-Path $repo ".venv\Scripts\python.exe" }
$zeile = Select-String -LiteralPath (Join-Path $repo "belegbot\config.py") -Pattern '^VERSION = "([0-9.]+)"' |
    Select-Object -First 1
if (-not $zeile) { throw "Version in belegbot\config.py nicht gefunden." }
$erwartet = $zeile.Matches[0].Groups[1].Value
$schluesselText = $null
if (-not $Version) {
    # Eigener Datenordner: Ohne ihn schriebe die EXE ihr Protokoll nach %APPDATA%\BelegBot und raeumte dort auf
    $home0 = $env:BELEGBOT_HOME
    $tmpHome = Join-Path ([System.IO.Path]::GetTempPath()) ("belegbot-release-" + [guid]::NewGuid().ToString("N"))
    [System.IO.Directory]::CreateDirectory($tmpHome) | Out-Null
    try {
        $env:BELEGBOT_HOME = $tmpHome
        $ausgabeText = & $exe --version | Out-String
        if (-not $Testpaket) { $schluesselText = & $exe --version --json | Out-String }
    } finally {
        $env:BELEGBOT_HOME = $home0          # $null entfernt die Variable wieder
        Remove-Item -LiteralPath $tmpHome -Recurse -Force -ErrorAction SilentlyContinue
    }
    if ($ausgabeText -notmatch 'BelegBot ([0-9]+\.[0-9]+\.[0-9]+)') { throw "Version der EXE nicht lesbar." }
    $Version = $Matches[1]
}
if ($Version -ne $erwartet) { throw "Der Build hat Version $Version, belegbot\config.py nennt $erwartet. Bitte neu bauen." }

# 2. Inno Setup finden (wird nie installiert)
if (-not $Iscc) {
    $orte = @((Join-Path $env:LOCALAPPDATA "Programs"), ${env:ProgramFiles(x86)}, $env:ProgramFiles) |
        Where-Object { $_ } | ForEach-Object { Join-Path $_ "Inno Setup 6\ISCC.exe" }
    $Iscc = $orte | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
}
if (-not $Iscc -or -not (Test-Path -LiteralPath $Iscc -PathType Leaf)) {
    Write-Output "Inno Setup (ISCC.exe) fehlt. Bitte einmal installieren und dieses Skript danach erneut starten:"
    Write-Output "  winget install JRSoftware.InnoSetup"
    exit 2
}

# Ohne eingetragene Schluessel sucht BelegBot nie nach Updates; so eine Version nicht aus Versehen veroeffentlichen
$zaehlen = "import sys; sys.path.insert(0, sys.argv[1]); from belegbot import update; " +
    "sys.exit(0 if update.eingerichtet() else 3)"
& $Python -I -B -c $zaehlen $repo
$schluesselCode = $LASTEXITCODE
if ($schluesselCode -notin @(0, 3)) { throw "Die Schluessel in belegbot\config.py lassen sich nicht pruefen." }
if ($schluesselCode -eq 3 -and -not $Testpaket) {
    throw "In belegbot\config.py fehlt der Schluessel fuer Updates (UPDATE_SCHLUESSEL). Anleitung: docs\RELEASE.md. Nur zum Ausprobieren: -Testpaket"
}
# Schluessel eingetragen, aber nicht neu gebaut: Diese Version faende nie wieder ein Update
if ($null -ne $schluesselText) {
    $imBau = @([regex]::Matches($schluesselText, '"([0-9a-f]{64})"') | ForEach-Object { $_.Groups[1].Value }) -join ","
    $vergleich = "import sys; sys.path.insert(0, sys.argv[1]); from belegbot import config; " +
        "sys.exit(0 if 'bau:' + ','.join(config.UPDATE_SCHLUESSEL) == sys.argv[2] else 3)"
    & $Python -I -B -c $vergleich $repo "bau:$imBau"
    if ($LASTEXITCODE -ne 0) {
        throw "Im Build stehen andere Schluessel fuer Updates als in belegbot\config.py. Bitte neu bauen."
    }
}

# "Was ist neu?": Eintrag fuer diese Version, im Bau dieselbe Datei; sein erster Satz ist der kurze Update-Hinweis (2w)
$lesen = "import json, sys; sys.path.insert(0, sys.argv[1]); from belegbot import neuerungen; " +
    "print(json.dumps({'satz': neuerungen.erster_satz(sys.argv[2])}))"      # ASCII, unabhaengig von der Codepage
$antwort = & $Python -I -B -c $lesen $repo $Version | Out-String
if ($LASTEXITCODE -ne 0) { throw "belegbot\data\neuerungen.json fehlt oder ist nicht gueltig (Meldung oben)." }
$satz = ($antwort | ConvertFrom-Json).satz
if (-not $Testpaket) {
    if (-not $satz) {
        throw "In belegbot\data\neuerungen.json fehlt der Eintrag fuer Version $Version. Anleitung: docs\RELEASE.md. Nur zum Ausprobieren: -Testpaket"
    }
    $texteImBau = Join-Path $Build "_internal\belegbot\data\neuerungen.json"
    if (-not (Test-Path -LiteralPath $texteImBau -PathType Leaf) -or [System.IO.File]::ReadAllText($texteImBau) -cne
        [System.IO.File]::ReadAllText((Join-Path $repo "belegbot\data\neuerungen.json"))) {
        throw "neuerungen.json fehlt im Build oder ist dort anders als in belegbot\data. Bitte neu bauen."
    }
}
if (-not $Hinweis) { $Hinweis = $satz }

# 3. Installer erzeugen (nicht starten)
if (-not $Ausgabe) { $Ausgabe = Join-Path $repo "build\release-$Version" }
$Ausgabe = Resolve-Voll $Ausgabe
[System.IO.Directory]::CreateDirectory($Ausgabe) | Out-Null
$name = "BelegBot-Setup-$Version.exe"
$installer = Join-Path $Ausgabe $name
$kopie = Join-Path $Ausgabe "BelegBot-Setup-win64.exe"      # steht auch in scripts\update_schluessel.py
$json = Join-Path $Ausgabe "angaben.json"
$marke = Join-Path $Ausgabe "TESTPAKET.txt"
foreach ($alt in @($installer, $kopie, $json, $marke, (Join-Path $Ausgabe "version.json"))) { if (Test-Path -LiteralPath $alt) { Remove-Item -LiteralPath $alt -Force } }
& $Iscc "/DVersion=$Version" "/DQuelle=$Build" "/DAusgabe=$Ausgabe" (Join-Path $repo "installer\belegbot.iss")
if ($LASTEXITCODE -ne 0) { throw "Inno Setup ist fehlgeschlagen (Exit $LASTEXITCODE)." }
if (-not (Test-Path -LiteralPath $installer -PathType Leaf)) { throw "Installer fehlt: $installer" }

# 4. Pruefsumme, angaben.json (noch ohne Unterschrift), Gegenprobe mit der Pruefung aus belegbot\update.py
$strom = [System.IO.File]::OpenRead($installer)
$sha = [System.Security.Cryptography.SHA256]::Create()
try {
    $summe = ([System.BitConverter]::ToString($sha.ComputeHash($strom)) -replace "-", "").ToLowerInvariant()
    $groesse = $strom.Length
} finally {
    $strom.Dispose()
    $sha.Dispose()
}
$inhalt = [ordered]@{
    version       = $Version
    datum         = (Get-Date).ToString("yyyy-MM-dd", [System.Globalization.CultureInfo]::InvariantCulture)
    installer_url = "https://github.com/$zielRepo/releases/download/v$Version/$name"
    sha256        = $summe
    groesse       = $groesse
    hinweis       = $Hinweis
} | ConvertTo-Json
[System.IO.File]::WriteAllText($json, $inhalt, (New-Object System.Text.UTF8Encoding($false)))
$pruefung = "import sys; sys.path.insert(0, sys.argv[1]); from belegbot import update; " +
    "update.angaben_lesen(open(sys.argv[2], 'rb').read())"
& $Python -I -B -c $pruefung $repo $json
if ($LASTEXITCODE -ne 0) {
    Remove-Item -LiteralPath $json -Force
    throw "angaben.json besteht die Pruefung von BelegBot nicht und wurde geloescht."
}

# 5. Gleiche Datei unter festem Namen, fuer den Download-Link ohne Version; geprueft wird sie in update_schluessel.py
Copy-Item -LiteralPath $installer -Destination $kopie

Write-Output ""
Write-Output "Fertig: $installer"
Write-Output "        $kopie (gleiche Datei)"
Write-Output "        $json"
Write-Output "SHA-256 $summe, $groesse Bytes"
Write-Output ""
if ($Testpaket) {
    $text = "TESTPAKET: nur zum Ausprobieren, nicht veroeffentlichen."
    [System.IO.File]::WriteAllText($marke, "$text`r`n")
    Write-Output $text
    exit 0
}
Write-Output "Noch nicht unterschrieben, so nimmt BelegBot das Update nicht an. Naechster Schritt (Anleitung: docs\RELEASE.md),"
Write-Output "E:\haupt.belegbotkey durch den Ort der Schluesseldatei ersetzen:"
Write-Output "  & '$(Join-Path $repo ".venv\Scripts\python.exe")' '$(Join-Path $repo "scripts\update_schluessel.py")' unterschreiben --schluessel 'E:\haupt.belegbotkey' '$Ausgabe'"
exit 0
