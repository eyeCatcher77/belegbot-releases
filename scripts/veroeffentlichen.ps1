<#
.SYNOPSIS
  Uebertraegt den geprueften Stand als einen einzigen Commit in einen lokalen Klon des oeffentlichen Repos
  oder in ein neues, leeres lokales Repo.

.DESCRIPTION
  Siehe docs\VEROEFFENTLICHUNG.md. Das Skript klont nicht, pusht nicht und legt kein Repo bei GitHub an; am Ende
  nennt es die Befehle dafuer. Die Historie des privaten Repos bleibt unveraendert und kommt nie ins Ziel: Uebertragen
  werden nur die versionierten Dateien des gewaehlten Commits.

  -Klon ORDNER   vorhandener, sauberer Klon des oeffentlichen Repos: Sein Inhalt wird durch den Export ersetzt.
  -Ziel ORDNER   neuer oder leerer Ordner: neues Repo mit einem ersten Commit, mit -NurExport nur die Dateien.

  Geprueft wird genau dieser Export, bevor ein Repo entsteht oder der Klon sich aendert: mit dem Leak-Gate und der
  Inventarliste (scripts\freigabeliste.txt) aus dem aktuellen Arbeitsstand. Die Sperrliste ist Pflicht: -Sperrliste,
  sonst die Umgebungsvariable LEAK_DENY, sonst .leak-deny.local im Repo. Fehlt sie oder ist sie leer, bricht das
  Skript ab.

  Diese Datei bleibt reines ASCII: Windows PowerShell 5.1 liest Umlaute ohne BOM falsch.

.EXAMPLE
  .\scripts\veroeffentlichen.ps1 -Klon C:\Projekte\belegbot-releases -Commit HEAD

.EXAMPLE
  .\scripts\veroeffentlichen.ps1 -Ziel C:\Temp\BelegBot-Export -NurExport
#>
[CmdletBinding(DefaultParameterSetName = "Neu")]
param(
    [Parameter(Mandatory = $true, ParameterSetName = "Neu")][string]$Ziel,
    [Parameter(ParameterSetName = "Neu")][switch]$NurExport,
    [Parameter(Mandatory = $true, ParameterSetName = "Klon")][string]$Klon,
    [string]$Commit = "HEAD",
    [string]$Nachricht = "",
    [string]$Sperrliste = ""
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$inKlon = $PSCmdlet.ParameterSetName -eq "Klon"

function Invoke-Checked([string]$Was, [scriptblock]$Befehl) {
    & $Befehl
    if ($LASTEXITCODE -ne 0) { throw "$Was ist fehlgeschlagen (Exit $LASTEXITCODE)." }
}

function Resolve-Werkzeug([string]$Name) {
    $fund = Get-Command -Name "$Name.exe" -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $fund -or -not [System.IO.Path]::IsPathRooted($fund.Source)) { throw "$Name wurde nicht gefunden." }
    return $fund.Source
}

function Resolve-Ordner([string]$Pfad) {
    return $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Pfad).TrimEnd("\", "/")
}

# Werkzeuge einmal aufloesen und zeigen; danach nur noch der volle Pfad
$git = Resolve-Werkzeug "git"
$python = Join-Path $repo ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) { $python = Resolve-Werkzeug "python" }
Write-Output "Werkzeug git: $git"
Write-Output "Werkzeug python: $python"

# 1. Arbeitsstand sauber, keine private Mailadresse als Autor (sie waere im oeffentlichen Commit fuer immer lesbar)
$offen = & $git -C $repo status --porcelain --untracked-files=no
if ($LASTEXITCODE -ne 0) { throw "git status ist fehlgeschlagen." }
if ($offen) { throw "Der Arbeitsstand ist nicht sauber. Erst committen oder verwerfen." }
$autorName = & $git -C $repo config user.name
$autorMail = & $git -C $repo config user.email
if ($autorMail -notmatch '@users\.noreply\.github\.com$') {
    throw "Autor-Adresse ist keine GitHub-noreply-Adresse. Erst setzen: git config user.email <id>+<konto>@users.noreply.github.com"
}
$stand = & $git -C $repo rev-parse --verify --quiet "$Commit^{commit}"
if ($LASTEXITCODE -ne 0 -or $stand -notmatch '^[0-9a-f]{40,64}$') { throw "Commit $Commit nicht gefunden." }

# 2. Sperrliste: ausdruecklich uebergeben, nie stillschweigend ohne
$listenArgumente = @()
if (-not $Sperrliste -and -not $env:LEAK_DENY) { $Sperrliste = Join-Path $repo ".leak-deny.local" }
if ($Sperrliste) {
    $Sperrliste = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Sperrliste)
    if (-not (Test-Path -LiteralPath $Sperrliste -PathType Leaf)) {
        throw "Sperrliste fehlt: $Sperrliste. Ohne sie wird nichts veroeffentlicht."
    }
    $listenArgumente = @("--sperrliste", $Sperrliste)
}

# 3. Ziel pruefen: ein sauberer Klon auf dem Stand von GitHub, sonst ein neuer oder leerer Ordner
if ($inKlon) {
    $Ziel = Resolve-Ordner $Klon
    if (-not (Test-Path -LiteralPath (Join-Path $Ziel ".git"))) { throw "$Ziel ist kein eigenes Git-Repo." }
    $wurzel = & $git -C $Ziel rev-parse --show-toplevel
    $eigeneWurzel = & $git -C $repo rev-parse --show-toplevel
    $adresse = & $git -C $Ziel config --get remote.origin.url
    $eigeneAdresse = & $git -C $repo config --get remote.origin.url
    if ($wurzel -eq $eigeneWurzel -or ($eigeneAdresse -and $adresse -eq $eigeneAdresse)) {
        throw "Das Ziel ist das private Repo selbst, nicht der Klon des oeffentlichen."
    }
    $zweig = & $git -C $Ziel symbolic-ref --quiet --short HEAD
    if ($LASTEXITCODE -ne 0 -or -not $zweig) { throw "Im Klon $Ziel ist kein Branch ausgecheckt." }
    $offen = & $git -C $Ziel status --porcelain
    if ($LASTEXITCODE -ne 0) { throw "git status im Klon ist fehlgeschlagen." }
    if ($offen) { throw "Der Klon ist nicht sauber: $offen" }
    $basis = & $git -C $Ziel rev-parse --verify --quiet HEAD
    $fern = & $git -C $Ziel rev-parse --verify --quiet "refs/remotes/origin/$zweig"
    if (-not $basis -or $basis -ne $fern) {
        throw "Der Klon ist nicht auf dem Stand von origin/$zweig. Erst angleichen, dann neu starten."
    }
} else {
    $Ziel = Resolve-Ordner $Ziel
    if (Test-Path -LiteralPath $Ziel) {
        if (Get-ChildItem -Force -LiteralPath $Ziel) { throw "Der Zielordner $Ziel ist nicht leer." }
    } else {
        [System.IO.Directory]::CreateDirectory($Ziel) | Out-Null
    }
}

$ablage = Join-Path ([System.IO.Path]::GetTempPath()) ("belegbot-export-" + [guid]::NewGuid())
[System.IO.Directory]::CreateDirectory($ablage) | Out-Null
$begonnen = $false
try {
    # 4. Nur versionierte Dateien des Commits exportieren, Byte fuer Byte wie im Commit
    $archiv = Join-Path $ablage "export.zip"
    Invoke-Checked "git archive" { & $git -C $repo -c core.autocrlf=false archive --format=zip -o $archiv $stand }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $export = $Ziel
    if ($inKlon) { $export = Join-Path $ablage "export" }
    [System.IO.Compression.ZipFile]::ExtractToDirectory($archiv, $export)

    # 5. Version als Text lesen: kein Code aus dem Export ausfuehren, den Zielpfad nie in Quelltext einsetzen
    if (-not $Nachricht) {
        $zeile = Select-String -LiteralPath (Join-Path $export "belegbot\config.py") -Pattern '^VERSION = "([0-9.]+)"' |
            Select-Object -First 1
        if (-not $zeile) { throw "Version in belegbot\config.py nicht gefunden." }
        $Nachricht = "BelegBot " + $zeile.Matches[0].Groups[1].Value
    }
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    $nachrichtDatei = Join-Path $ablage "nachricht.txt"
    $autorDatei = Join-Path $ablage "autor.txt"
    [System.IO.File]::WriteAllText($nachrichtDatei, $Nachricht, $utf8)
    [System.IO.File]::WriteAllText($autorDatei, $autorName, $utf8)

    # 6. Genau diesen Export, die Commit-Nachricht und den Autornamen pruefen, mit dem Scanner des Arbeitsstands
    Invoke-Checked "Leak-Gate (Export)" {
        & $python -I -B (Join-Path $repo "scripts\leak_gate.py") --veroeffentlichung $export @listenArgumente `
            $nachrichtDatei $autorDatei
    }

    if ($NurExport) {
        Write-Output ""
        Write-Output "Fertig: geprueft und nach $Ziel geschrieben, nur Dateien, kein Repo."
        return
    }

    # 7. Neues Repo anlegen, oder im Klon alle bisherigen Dateien durch den Export ersetzen
    if ($inKlon) {
        $begonnen = $true
        Invoke-Checked "git rm" { & $git -C $Ziel rm -r --quiet --ignore-unmatch -- . }
        foreach ($eintrag in Get-ChildItem -Force -LiteralPath $export) {
            Copy-Item -LiteralPath $eintrag.FullName -Destination $Ziel -Recurse -Force
        }
    } else {
        Invoke-Checked "git init" { & $git -C $Ziel init --quiet -b main }
    }
    Invoke-Checked "git add" { & $git -C $Ziel -c core.autocrlf=false add -A }
    # Unter Windows geht das Ausfuehrungsbit beim Entpacken verloren
    foreach ($eintrag in & $git -C $repo -c core.quotepath=false ls-tree -r $stand) {
        if ($eintrag -match '^100755 blob [0-9a-f]+\t(.+)$') {
            $datei = $Matches[1]
            Invoke-Checked "git update-index" { & $git -C $Ziel update-index --chmod=+x -- $datei }
        }
    }

    # 8. Was gleich committet wird, ist genau der gepruefte Stand: gleiche Namen, gleicher Inhalt, nichts dazu
    $soll = & $git -C $repo rev-parse "$stand^{tree}"
    $ist = & $git -C $Ziel write-tree
    if ($LASTEXITCODE -ne 0 -or $soll -ne $ist) { throw "Ziel und gepruefter Export unterscheiden sich, kein Commit." }
    if ($inKlon) {
        $bisher = & $git -C $Ziel rev-parse "HEAD^{tree}"
        if ($ist -eq $bisher) { throw "Der Klon hat schon genau diesen Stand, kein Commit." }
        Write-Output ""
        Write-Output "Aenderungen gegenueber dem bisherigen Stand (A neu, M geaendert, D entfernt):"
        & $git -C $Ziel -c core.quotepath=false diff --cached --no-renames --name-status
    }
    Invoke-Checked "git commit" {
        & $git -C $Ziel -c "user.name=$autorName" -c "user.email=$autorMail" commit --quiet -F $nachrichtDatei
    }
    $begonnen = $false
} finally {
    Remove-Item -LiteralPath $ablage -Recurse -Force -ErrorAction SilentlyContinue
    if ($begonnen -and (& $git -C $Ziel status --porcelain)) {
        Write-Output "Der Klon ist schon veraendert, aber nichts ist committet. Am einfachsten loeschen und neu klonen."
    }
}

# 9. Nach dem Commit ist nichts uebrig: nichts ausgelassen, nichts nachtraeglich geaendert
if ($inKlon) { $rest = & $git -C $Ziel status --porcelain } else { $rest = & $git -C $Ziel status --porcelain --ignored }
if ($LASTEXITCODE -ne 0 -or $rest) { throw "Commit und gepruefter Export unterscheiden sich: $rest" }

$pfad = "'" + $Ziel.Replace("'", "''") + "'"
Write-Output ""
Write-Output "Fertig: $Ziel hat genau einen neuen Commit ($Nachricht)."
& $git -C $Ziel log --oneline -n 3
Write-Output ""
Write-Output "Nicht ausgefuehrt - nur nach Freigabe von Hand:"
if ($inKlon) {
    Write-Output "  git -C $pfad show --stat HEAD"
    Write-Output "  git -C $pfad push origin $zweig"
} else {
    Write-Output "  Set-Location -LiteralPath $pfad"
    Write-Output '  gh repo create <konto>/BelegBot --public --source . --remote origin'
    Write-Output '  git push -u origin main'
}
