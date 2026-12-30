<#
.SYNOPSIS
  Rauchtest fuer das GEBAUTE BelegBot (Fenster-Build ohne Konsole) - nach jedem Bau ausfuehren.

.DESCRIPTION
  Ruft die gebaute EXE so auf wie die Windows-Aufgabenplanung bzw. der Autostart: ohne Konsole
  (Start ueber pythonw, daher sind sys.stdout/sys.stderr im Programm None) und mit temporaeren Datenordnern
  (BELEGBOT_HOME, APPDATA und LOCALAPPDATA in einem neuen Ordner unter %TEMP%).

  Faelle: --version; --run --hintergrund ohne Einstellungen; --run --hintergrund mit Muster-Einstellungen;
  --tray; Start ohne Argumente im dunklen Farbschema; --selbsttest-pdf (Muster-Beleg durch Edge, erwartet Exit 0
  und die Protokollzeile "Selbsttest PDF-Auswertung im eigenen Prozess bestanden", die erst nach der gueltigen PDF
  kommt, seit 0.11.1); --selbsttest-nachladen (praeparierter Muster-Beleg
  gegen einen Zaehl-Server auf 127.0.0.1, erwartet "Nachlade-Test bestanden: 0 Abrufe", seit 0.11.0);
  --selbsttest-dkim (Echtheitspruefung im eigenen Prozess mit eingebauten Muster-Mails, ohne DNS-Abfrage, erwartet
  "Selbsttest DKIM bestanden", seit 0.11.2); --selbsttest-update (Update-Suche und Download gegen einen Muster-Server
  mit unterschriebener Muster-version.json auf 127.0.0.1, startet nie eine Installation, seit 0.14.0; seit 0.18.0
  auch fremde und fehlende Unterschrift); --tray mit gemerktem Hintergrundlauf (Fall "aufgabe", seit 0.18.0: die
  fehlende Aufgabe kommt zurueck, mit BELEGBOT_HOME nur als Datei aufgabe.json). Qt laeuft
  offscreen: kein Fenster und keine Benachrichtigung auf dem Desktop.

  Sicherheit: keine Registrierung (mit BELEGBOT_HOME schreibt BelegBot den Autostart in eine Datei, Autostart
  ist in den Muster-Einstellungen aus), keine Aenderung an der Aufgabenplanung (nur die Abfrage
  "schtasks /Query", die BelegBot beim Start selbst macht), keine echten Postfaecher (Muster-Postfach ohne
  Kennwort auf 127.0.0.1). Jeder gestartete BelegBot-Prozess wird von diesem Skript beendet, der Temp-Ordner
  am Ende geloescht. Keine Suche nach Updates im Internet (seit 0.19.1 sind die Schluessel eingetragen): In den
  Muster-Einstellungen ist sie aus, HTTPS_PROXY zeigt auf einen toten Anschluss, und ein Fall mit Suche (update.json im
  Datenordner oder Protokollzeile) gilt als nicht bestanden.

  Seit Stufe 2j muessen "tray" und "oberflaeche-dunkel" ins Protokoll schreiben ("BelegBot x.y.z gestartet ...";
  bis 0.8.1 schrieb der Fensterweg keine Zeilen des Abrufs).

  Je Fall geprueft: Exit-Code bzw. "laeuft noch" (Tray und Oberflaeche), kein Haengen (Zeitlimit; ein
  Absturzfenster wuerde den Prozess anhalten), kein "Unerwarteter Fehler" und kein "Traceback" im Protokoll.
  Exit-Code des Skripts: 0 = alle Faelle bestanden, 1 = mindestens ein Fall nicht bestanden.

.EXAMPLE
  .\scripts\rauchtest.ps1
  .\scripts\rauchtest.ps1 -Exe build\dist-2h1\BelegBot\BelegBot.exe
#>
param(
    [string]$Exe = "dist\BelegBot\BelegBot.exe",
    [int]$Zeitlimit = 90,     # Sekunden fuer Aufrufe, die von selbst enden muessen
    [int]$Laufzeit = 10       # Sekunden, die Tray und Oberflaeche laufen, bevor das Skript sie beendet
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$exePfad = if ([IO.Path]::IsPathRooted($Exe)) { $Exe } else { Join-Path $repo $Exe }
if (-not (Test-Path $exePfad)) { throw "EXE nicht gefunden: $exePfad" }
$python = Join-Path $repo ".venv\Scripts\python.exe"
$pythonw = Join-Path $repo ".venv\Scripts\pythonw.exe"
foreach ($p in @($python, $pythonw)) { if (-not (Test-Path $p)) { throw "Fehlt: $p (Entwicklungsumgebung, siehe docs\TECHNIK.md)" } }

$wurzel = Join-Path $env:TEMP ("belegbot-rauchtest-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $wurzel | Out-Null

# Startet die EXE ohne Konsole: pythonw hat keine Konsole, die EXE erbt also keine und kann keine anhaengen.
$starter = @'
import pathlib, subprocess, sys
ergebnis, frist, *befehl = sys.argv[1:]
proc = subprocess.Popen(befehl)
try:
    code = proc.wait(float(frist))
    text = f"{proc.pid} {code}"
except subprocess.TimeoutExpired:
    text = f"{proc.pid} laeuft"
pathlib.Path(ergebnis).write_text(text, encoding="ascii")
'@
$starterPfad = Join-Path $wurzel "starter.py"
Set-Content -Path $starterPfad -Value $starter -Encoding utf8

# Muster-Einstellungen: eingerichtet, dunkles Farbschema, Infobereich an, Autostart aus, ein Postfach ohne Kennwort.
$muster = @'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[2])
from belegbot import config as cfg, models as m
from belegbot.store import save_config
c = m.Config()
s = c.settings
s.first_run_done = True
s.haftung_bestaetigt = "2026-01-01T00:00:00"
s.haftung_fassung = cfg.HAFTUNG_FASSUNG
s.schutz_aus = True
s.assistent_erledigt = ["firma", "absender", "betrieb"]
s.farbschema = "dunkel"
s.tray = True
s.autostart = False
s.update_suchen = False
s.hintergrund = "an"
c.firmen[0].stichtag = "2026-01-01"
c.accounts = [m.MailAccount(id="rauchtest-konto", name="Muster", email="muster@example.com",
                            imap_host="127.0.0.1", imap_port=9, smtp_host="127.0.0.1", smtp_port=9,
                            smtp_security="none", firma_id=c.firmen[0].id)]
save_config(c, Path(sys.argv[1]))
'@
$musterPfad = Join-Path $wurzel "muster.py"
Set-Content -Path $musterPfad -Value $muster -Encoding utf8

$umgebung = "BELEGBOT_HOME", "APPDATA", "LOCALAPPDATA", "QT_QPA_PLATFORM", "QT_QPA_FONTDIR", "HTTPS_PROXY", "NO_PROXY"

function Invoke-Fall([string]$name, [string[]]$argumente, [bool]$mitMuster, [bool]$dauerlauf, [string]$logPflicht = "") {
    $ordner = Join-Path $wurzel $name
    $roaming = Join-Path $ordner "roaming"
    New-Item -ItemType Directory -Path $roaming -Force | Out-Null
    if ($mitMuster) {
        & $python $musterPfad (Join-Path $roaming "config.json") $repo
        if ($LASTEXITCODE -ne 0) { throw "Muster-Einstellungen nicht erzeugt" }
    }
    $alt = @{}
    foreach ($k in $umgebung) { $alt[$k] = [Environment]::GetEnvironmentVariable($k, "Process") }
    $ergebnisDatei = Join-Path $wurzel "$name.ergebnis"
    $frist = if ($dauerlauf) { $Laufzeit } else { $Zeitlimit }
    try {
        $env:BELEGBOT_HOME = $ordner
        $env:APPDATA = $roaming
        $env:LOCALAPPDATA = Join-Path $ordner "local"
        $env:QT_QPA_PLATFORM = "offscreen"
        $env:QT_QPA_FONTDIR = Join-Path $env:WINDIR "Fonts"
        $env:HTTPS_PROXY = "http://127.0.0.1:9"     # dort antwortet niemand: BelegBot kaeme nicht ins Internet
        $env:NO_PROXY = $null
        $liste = @("`"$starterPfad`"", "`"$ergebnisDatei`"", "$frist", "`"$exePfad`"") + $argumente
        $p = Start-Process -FilePath $pythonw -ArgumentList $liste -PassThru
        if (-not $p.WaitForExit(($frist + 30) * 1000)) { $p.Kill(); throw "Starter haengt" }
    } finally {
        foreach ($k in $umgebung) { [Environment]::SetEnvironmentVariable($k, $alt[$k], "Process") }
    }
    $pidText, $ausgang = (Get-Content $ergebnisDatei -Raw).Trim() -split " "
    $fenster = ""
    if ($ausgang -eq "laeuft") {
        $proc = Get-Process -Id ([int]$pidText) -ErrorAction SilentlyContinue
        if ($proc) { $fenster = $proc.MainWindowTitle; Stop-Process -Id $proc.Id -Force; $proc.WaitForExit(10000) | Out-Null }
    }
    $logDatei = Join-Path $roaming "belegbot.log"
    $log = if (Test-Path $logDatei) { @(Get-Content $logDatei -Encoding utf8) } else { @() }
    $absturz = @($log | Where-Object { $_ -match "Unerwarteter Fehler|Traceback" })
    $erwartet = if ($dauerlauf) { $ausgang -eq "laeuft" } else { $ausgang -ne "laeuft" }
    if ($logPflicht) {  # Pflichtzeile im Protokoll; Aufrufe, die von selbst enden, zusaetzlich mit Exit 0
        $zeile = @($log | Where-Object { $_ -match $logPflicht }).Count -gt 0
        $erwartet = $erwartet -and $zeile -and ($dauerlauf -or $ausgang -eq "0")
    }
    # Jede Suche schreibt update.json, bevor sie die Adresse aufruft (belegbot\update.py, suchen)
    $gesucht = (Test-Path (Join-Path $roaming "update.json")) -or @($log | Where-Object { $_ -match "Suche nach Updates" }).Count -gt 0
    $ok = $erwartet -and $absturz.Count -eq 0 -and $fenster -notmatch "exception|Fehler" -and -not $gesucht
    [pscustomobject]@{
        Fall = $name
        Aufruf = ("BelegBot.exe " + ($argumente -join " ")).Trim()
        Ergebnis = if ($ausgang -eq "laeuft") { "lief nach $Laufzeit s noch, vom Skript beendet" } else { "Exit $ausgang" }
        Absturz = if ($absturz.Count) { "JA: " + $absturz[0] } else { "nein" }
        UpdateSuche = if ($gesucht) { "JA (nicht erlaubt)" } else { "keine" }
        Protokoll = (@($log | Where-Object { $_ -match " (INFO|WARNING|ERROR) " } | Select-Object -Last 3) -join " | ")
        Bestanden = $ok
    }
}

$ergebnisse = @()
try {
    $ergebnisse += Invoke-Fall "version" @("--version") $false $false
    $ergebnisse += Invoke-Fall "hintergrund-leer" @("--run", "--hintergrund") $false $false
    $ergebnisse += Invoke-Fall "hintergrund-muster" @("--run", "--hintergrund") $true $false
    $ergebnisse += Invoke-Fall "tray" @("--tray") $true $true "BelegBot \d+\.\d+\.\d+ gestartet \(Infobereich\)"
    $ergebnisse += Invoke-Fall "oberflaeche-dunkel" @() $true $true "BelegBot \d+\.\d+\.\d+ gestartet \(Fenster\)"
    $ergebnisse += Invoke-Fall "pdf" @("--selbsttest-pdf") $false $false "Selbsttest PDF-Auswertung im eigenen Prozess bestanden"
    $ergebnisse += Invoke-Fall "nachladen" @("--selbsttest-nachladen") $false $false "Nachlade-Test bestanden: 0 Abrufe"
    $ergebnisse += Invoke-Fall "dkim" @("--selbsttest-dkim") $false $false "Selbsttest DKIM bestanden"
    $ergebnisse += Invoke-Fall "update" @("--selbsttest-update") $false $false "Selbsttest Update bestanden"
    $ergebnisse += Invoke-Fall "aufgabe" @("--tray") $true $true "Hintergrundlauf: fehlende Aufgabe wieder eingerichtet"
} finally {
    Remove-Item -Recurse -Force $wurzel -ErrorAction SilentlyContinue
}
$ergebnisse | Format-List | Out-String -Width 400 | Write-Output
$fehl = @($ergebnisse | Where-Object { -not $_.Bestanden })
if ($fehl.Count) { Write-Output "RAUCHTEST NICHT BESTANDEN: $($fehl.Fall -join ', ')"; exit 1 }
Write-Output "RAUCHTEST BESTANDEN ($($ergebnisse.Count) Faelle)"
exit 0
