<#
.SYNOPSIS
  Baut aus einem fertigen PyInstaller-Ordner den Paketordner fuer MSIX (Microsoft Store) und prueft ihn.

.DESCRIPTION
  1. prueft den Build-Ordner und dass seine Version zu belegbot\config.py passt,
  2. stellt mit scripts\msix_paket.py den Ordner <Ausgabe>\paket zusammen: Programm, BelegBot-Autostart.exe, Manifest
     aus packaging\msix\AppxManifest.xml, Logos aus dem Programmsymbol,
  3. laesst Windows das Manifest lesen,
  4. packt nur, wenn -MakeAppx auf ein vorhandenes makeappx.exe zeigt. Ohne diese Angabe endet das Skript mit Exit 2.

  Das Skript laedt nichts herunter und installiert, registriert und signiert nichts. Paketname und Herausgeber sind
  Testwerte; die echten vergibt das Partner Center. Anleitung: docs\STORE.md. Diese Datei bleibt reines ASCII.

.EXAMPLE
  .\scripts\msix-paket.ps1 -Build build\dist-3a\BelegBot -Ausgabe build\msix-3a
#>
[CmdletBinding()]
param(
    [string]$Build = "",        # Ordner mit BelegBot.exe, Vorgabe dist\BelegBot
    [string]$Ausgabe = "",      # Vorgabe build\msix-<Version>
    [string]$Name = "BelegBot.Testpaket",
    # Diese OID verlangt Windows fuer Pakete ohne Signatur. Fuer den Store durch den Wert aus dem Partner Center ersetzen
    [string]$Herausgeber = "CN=BelegBot Testpaket, OID.2.25.311729368913984317654407730594956997722=1",
    [string]$HerausgeberAnzeige = "BelegBot",
    [string]$Anzeigename = "BelegBot",
    [string]$MakeAppx = "",     # voller Pfad zu makeappx.exe, sonst wird nicht gepackt
    [string]$Version = "",      # Vorgabe: die EXE wird gefragt
    [string]$Python = ""        # Vorgabe: .venv
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot

function Resolve-Voll([string]$Pfad) {
    return $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Pfad).TrimEnd("\", "/")
}

if (-not $Build) { $Build = Join-Path $repo "dist\BelegBot" }
$Build = Resolve-Voll $Build
$exe = Join-Path $Build "BelegBot.exe"
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw "BelegBot.exe nicht gefunden: $exe" }
if ($MakeAppx) {
    $MakeAppx = Resolve-Voll $MakeAppx
    if (-not (Test-Path -LiteralPath $MakeAppx -PathType Leaf)) { throw "makeappx.exe nicht gefunden: $MakeAppx" }
}
if (-not $Python) { $Python = Join-Path $repo ".venv\Scripts\python.exe" }
$zeile = Select-String -LiteralPath (Join-Path $repo "belegbot\config.py") -Pattern '^VERSION = "([0-9.]+)"' |
    Select-Object -First 1
if (-not $zeile) { throw "Version in belegbot\config.py nicht gefunden." }
$erwartet = $zeile.Matches[0].Groups[1].Value
if (-not $Version) {
    # Eigener Datenordner: Ohne ihn schriebe die EXE ihr Protokoll in die echten Einstellungen
    $home0 = $env:BELEGBOT_HOME
    $tmpHome = Join-Path ([System.IO.Path]::GetTempPath()) ("belegbot-msix-" + [guid]::NewGuid().ToString("N"))
    [System.IO.Directory]::CreateDirectory($tmpHome) | Out-Null
    try {
        $env:BELEGBOT_HOME = $tmpHome
        $ausgabeText = & $exe --version | Out-String
    } finally {
        $env:BELEGBOT_HOME = $home0
        Remove-Item -LiteralPath $tmpHome -Recurse -Force -ErrorAction SilentlyContinue
    }
    if ($ausgabeText -notmatch 'BelegBot ([0-9]+\.[0-9]+\.[0-9]+)') { throw "Version der EXE nicht lesbar." }
    $Version = $Matches[1]
}
if ($Version -ne $erwartet) { throw "Der Build hat Version $Version, belegbot\config.py nennt $erwartet. Bitte neu bauen." }

if (-not $Ausgabe) { $Ausgabe = Join-Path $repo "build\msix-$Version" }
$Ausgabe = Resolve-Voll $Ausgabe
[System.IO.Directory]::CreateDirectory($Ausgabe) | Out-Null
$ordner = Join-Path $Ausgabe "paket"
& $Python -B (Join-Path $PSScriptRoot "msix_paket.py") --build $Build --ziel $ordner --version $Version --name $Name `
    --herausgeber $Herausgeber --herausgeber-anzeige $HerausgeberAnzeige --anzeigename $Anzeigename
if ($LASTEXITCODE -ne 0) { throw "Der Paketordner ist nicht in Ordnung (Meldung oben)." }

if ($Version.StartsWith("0.")) {
    Write-Output "Hinweis: Der Microsoft Store nimmt keine Version an, die mit 0 beginnt. Zum Einreichen mindestens 1.0.0."
}
if (-not $MakeAppx) {
    Write-Output "Der Ordner ist fertig, aber nicht gepackt: Dafuer fehlt makeappx.exe aus dem Windows SDK."
    Write-Output "Ist es vorhanden, dieses Skript noch einmal mit -MakeAppx <voller Pfad> starten. Anleitung: docs\STORE.md"
    exit 2
}
$paket = Join-Path $Ausgabe "BelegBot-$Version.0-x64.msix"
& $MakeAppx pack /o /h SHA256 /d $ordner /p $paket
if ($LASTEXITCODE -ne 0) { throw "makeappx.exe ist fehlgeschlagen (Exit $LASTEXITCODE)." }
if (-not (Test-Path -LiteralPath $paket -PathType Leaf)) { throw "Paket fehlt: $paket" }
Write-Output "Fertig, nicht signiert und nicht installiert: $paket"
exit 0
