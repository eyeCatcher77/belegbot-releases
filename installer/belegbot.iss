; BelegBot-Installer (Inno Setup ab 6.3), Stufe 2o, 2r, 2v. Nur ueber scripts\release-paket.ps1 bauen.
; Installation je Benutzer ohne Administratorrechte. Einstellungen und Kennwoerter bleiben beim Update erhalten; die
; Deinstallation fragt danach. Diese Datei bleibt reines ASCII, Umlaute in Texten stehen als Zeichencode (#228 usw.).

#ifndef Version
  #error "Version fehlt: bitte scripts\release-paket.ps1 benutzen"
#endif
#ifndef Quelle
  #error "Quelle fehlt: bitte scripts\release-paket.ps1 benutzen"
#endif
#ifndef Ausgabe
  #error "Ausgabe fehlt: bitte scripts\release-paket.ps1 benutzen"
#endif
#define Repo SourcePath + ".."
#define RunKey "Software\Microsoft\Windows\CurrentVersion\Run"
; Als Konstante, weil das Leak-Gate Funktion und DLL-Name mit At-Zeichen sonst fuer eine Mailadresse haelt
#define Kernel32 "kernel32.dll"
#define User32 "user32.dll"
#define Shell32 "shell32.dll"

[Setup]
AppId={{B5E1B0B4-3C0E-4B53-9D1A-6E2F0C8A7D14}
AppName=BelegBot
AppVersion={#Version}
AppVerName=BelegBot {#Version}
AppPublisher=BelegBot
DefaultDirName={localappdata}\Programs\BelegBot
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#Ausgabe}
OutputBaseFilename=BelegBot-Setup-{#Version}
SetupIconFile={#Repo}\assets\belegbot.ico
UninstallDisplayIcon={app}\BelegBot.exe
UninstallDisplayName=BelegBot
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
; BelegBot beendet sich selbst (siehe PrepareToInstall); Windows bittet hoechstens uebrig gebliebene Prozesse
CloseApplications=yes
RestartApplications=no
UsePreviousTasks=yes

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
; Neu: vorausgewaehlt. Beim Aktualisieren und Reparieren gilt die fruehere Wahl (UsePreviousTasks), auch still.
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[InstallDelete]
; Bibliotheken der Vorversion, sonst blieben entfallene Dateien liegen (enthaelt keine Nutzerdaten)
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#Quelle}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Repo}\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Repo}\NOTICE"; DestDir: "{app}"; Flags: ignoreversion
; aus dem Build, damit dieselbe Fassung wie im Programm beiliegt; fehlt sie dort, bricht Inno Setup ab
Source: "{#Quelle}\_internal\DATENSCHUTZ.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\BelegBot"; Filename: "{app}\BelegBot.exe"
Name: "{autodesktop}\BelegBot"; Filename: "{app}\BelegBot.exe"; Tasks: desktopicon

[Registry]
; "Mit Windows starten" entscheidet BelegBot selbst. Ein vorhandener Eintrag zeigt danach auf den neuen Ort,
; die Deinstallation entfernt ihn.
Root: HKCU; Subkey: "{#RunKey}"; ValueType: none; ValueName: "BelegBot"; Flags: uninsdeletevalue
Root: HKCU; Subkey: "{#RunKey}"; ValueType: string; ValueName: "BelegBot"; ValueData: """{app}\BelegBot.exe"" --tray"; Check: AutostartVorhanden

[Run]
Filename: "{app}\BelegBot.exe"; Description: "{cm:LaunchProgram,BelegBot}"; Flags: nowait postinstall skipifsilent
; Update aus BelegBot heraus (still): wieder so starten, wie es vorher lief
Filename: "{app}\BelegBot.exe"; Parameters: "--tray"; Flags: nowait; Check: NeustartIst('tray')
Filename: "{app}\BelegBot.exe"; Flags: nowait; Check: NeustartIst('fenster')

[UninstallRun]
; Hintergrundlauf: die Aufgabe wuerde sonst weiter ein fehlendes Programm aufrufen
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /TN ""BelegBot Abruf"" /F"; Flags: runhidden; RunOnceId: "BelegBotAbruf"

[Code]
const
  { Exit-Code von "BelegBot.exe --beenden" (belegbot\ui\tray.py). Bis 0.17 stand 1 dafuer, auch fuer einen Absturz. }
  LAEUFT_NOCH = 10;
  UNINSTALL_KEY = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{B5E1B0B4-3C0E-4B53-9D1A-6E2F0C8A7D14}_is1';
  SEE_MASK_NOCLOSEPROCESS = $40;
  SEE_MASK_FLAG_NO_UI = $400;
  WAIT_TIMEOUT = $102;
  GENERIC_WRITE = $40000000;
  OPEN_EXISTING = 3;
  ERROR_SHARING_VIOLATION = 32;

type
  TLage = (lgNeu, lgAktualisieren, lgReparieren, lgAelter);
  { Setup ist ein 32-Bit-Programm }
  TShellExecuteInfo = record
    cbSize: DWORD;
    fMask: Cardinal;
    Wnd: HWND;
    lpVerb: String;
    lpFile: String;
    lpParameters: String;
    lpDirectory: String;
    nShow: Integer;
    hInstApp: THandle;
    lpIDList: DWORD;
    lpClass: String;
    hkeyClass: THandle;
    dwHotKey: DWORD;
    hMonitor: THandle;
    hProcess: THandle;
  end;

function ShellExecuteEx(var Info: TShellExecuteInfo): BOOL;
  external 'ShellExecuteExW@{#Shell32} stdcall';
function WaitForSingleObject(Handle: THandle; Millisekunden: DWORD): DWORD;
  external 'WaitForSingleObject@{#Kernel32} stdcall';
function GetExitCodeProcess(Prozess: THandle; var Code: DWORD): BOOL;
  external 'GetExitCodeProcess@{#Kernel32} stdcall';
function GetProcessId(Prozess: THandle): DWORD;
  external 'GetProcessId@{#Kernel32} stdcall';
function TerminateProcess(Prozess: THandle; Code: DWORD): BOOL;
  external 'TerminateProcess@{#Kernel32} stdcall';
function CloseHandle(Handle: THandle): BOOL;
  external 'CloseHandle@{#Kernel32} stdcall';
function CreateFile(Name: String; Zugriff, Freigabe, Sicherheit, Art, Merkmale: DWORD; Vorlage: THandle): Integer;
  external 'CreateFileW@{#Kernel32} stdcall';
function FindWindowEx(Eltern, Nach: HWND; Klasse, Titel: DWORD): HWND;
  external 'FindWindowExW@{#User32} stdcall';
function GetWindowThreadProcessId(Fenster: HWND; var Prozess: DWORD): DWORD;
  external 'GetWindowThreadProcessId@{#User32} stdcall';
function IsWindowVisible(Fenster: HWND): BOOL;
  external 'IsWindowVisible@{#User32} stdcall';

var
  Lage: TLage;
  VorhandeneVersion: String;

function AutostartVorhanden: Boolean;
begin
  Result := RegValueExists(HKEY_CURRENT_USER, '{#RunKey}', 'BelegBot');
end;

function NeustartIst(Art: String): Boolean;
begin
  Result := ExpandConstant('{param:NEUSTART|}') = Art;
end;

{ ---------- Neu, Aktualisieren, Reparieren ---------- }
{ Vergleicht mit dem Eintrag der vorhandenen Installation. Ohne lesbare Version gilt sie als aelter. }
procedure LageErmitteln;
var
  Alt, Neu: Int64;
begin
  Lage := lgNeu;
  VorhandeneVersion := '';
  if not RegKeyExists(HKEY_CURRENT_USER, UNINSTALL_KEY) then
    Exit;
  Lage := lgAktualisieren;
  if RegQueryStringValue(HKEY_CURRENT_USER, UNINSTALL_KEY, 'DisplayVersion', VorhandeneVersion)
      and StrToVersion(VorhandeneVersion, Alt) and StrToVersion('{#Version}', Neu) then
  begin
    if ComparePackedVersion(Alt, Neu) = 0 then
      Lage := lgReparieren
    else if ComparePackedVersion(Alt, Neu) > 0 then
      Lage := lgAelter;
  end;
end;

{ Aeltere Version ueber eine neuere: nur nach Rueckfrage (Vorgabe "Nein"), ohne Fenster nie. }
function InitializeSetup: Boolean;
begin
  Result := True;
  LageErmitteln;
  if Lage <> lgAelter then
    Exit;
  Result := False;
  if WizardSilent then
    Log('Abbruch: Version ' + VorhandeneVersion + ' ist neuer als {#Version}')
  else
    Result := MsgBox('Auf diesem Rechner ist schon die neuere Version ' + VorhandeneVersion + ' von BelegBot '
      + 'installiert. Dieses Setup enth'#228'lt die '#228'ltere Version {#Version}.' + #13#10 + #13#10
      + 'M'#246'chten Sie wirklich die '#228'ltere Version installieren?',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpReady then
    case Lage of
      lgAktualisieren:
        begin
          WizardForm.NextButton.Caption := '&Aktualisieren';
          WizardForm.PageNameLabel.Caption := 'Bereit zum Aktualisieren';
          WizardForm.PageDescriptionLabel.Caption := 'BelegBot wird auf Version {#Version} aktualisiert.';
          WizardForm.ReadyLabel.Caption := 'BelegBot ist auf diesem Rechner schon installiert. Klicken Sie auf '
            + '"Aktualisieren", um zu beginnen.';
        end;
      lgReparieren:
        begin
          WizardForm.NextButton.Caption := '&Reparieren';
          WizardForm.PageNameLabel.Caption := 'Bereit zum Reparieren';
          WizardForm.PageDescriptionLabel.Caption := 'BelegBot {#Version} wird noch einmal installiert.';
          WizardForm.ReadyLabel.Caption := 'BelegBot {#Version} ist auf diesem Rechner schon installiert. Klicken Sie auf '
            + '"Reparieren", um zu beginnen.';
        end;
    end
  else if CurPageID = wpInstalling then
    case Lage of
      lgAktualisieren:
        begin
          WizardForm.PageNameLabel.Caption := 'BelegBot wird aktualisiert';
          WizardForm.PageDescriptionLabel.Caption := 'Bitte warten Sie einen Augenblick.';
        end;
      lgReparieren:
        begin
          WizardForm.PageNameLabel.Caption := 'BelegBot wird repariert';
          WizardForm.PageDescriptionLabel.Caption := 'Bitte warten Sie einen Augenblick.';
        end;
    end
  else if CurPageID = wpFinished then
    case Lage of
      lgAktualisieren:
        begin
          WizardForm.FinishedHeadingLabel.Caption := 'BelegBot ist aktualisiert';
          WizardForm.FinishedLabel.Caption := 'BelegBot {#Version} ist jetzt installiert.';
        end;
      lgReparieren:
        begin
          WizardForm.FinishedHeadingLabel.Caption := 'BelegBot ist repariert';
          WizardForm.FinishedLabel.Caption := 'Die Programmdateien von BelegBot {#Version} sind erneuert.';
        end;
    end;
end;

{ Kasten auf der Seite "Bereit": sagt vorher, was bleibt. Zeilen von Hand umbrochen, der Kasten bricht nicht um. }
function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo, MemoComponentsInfo,
  MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result := '';
  if (Lage = lgAktualisieren) or (Lage = lgReparieren) then
    Result := 'Die Programmdateien werden erneuert.' + NewLine
      + 'Einstellungen, Kennw'#246'rter und Versandprotokoll bleiben.' + NewLine + NewLine;
  Result := Result + MemoTasksInfo;
end;

{ ---------- Laufendes BelegBot ---------- }
{ Ein sichtbares Fenster dieses Prozesses. --beenden und das Aufraeumen zeigen nie eines; ein beschaedigtes Programm
  bleibt dagegen mit einem Fehlerfenster stehen (gemessen: nach 0,2 bis 0,8 Sekunden, ohne Ende). }
function HatFenster(Prozess: DWORD): Boolean;
var
  Fenster: HWND;
  Besitzer: DWORD;
begin
  Result := False;
  Fenster := FindWindowEx(0, 0, 0, 0);
  while (Fenster <> 0) and not Result do
  begin
    Besitzer := 0;
    GetWindowThreadProcessId(Fenster, Besitzer);
    if Besitzer = Prozess then
      if IsWindowVisible(Fenster) then
        Result := True;
    Fenster := FindWindowEx(0, Fenster, 0, 0);
  end;
end;

{ Ruft BelegBot.exe auf. True mit Exit-Code, wenn es von selbst endet. False, wenn es sich nicht starten laesst, ein
  Fehlerfenster zeigt oder die Frist ablaeuft; dann wird genau dieser eine, hier gestartete Aufruf beendet. }
function ProgrammAufrufen(Parameter: String; Sekunden: Integer; var Code: Integer): Boolean;
var
  Info: TShellExecuteInfo;
  Rest: Integer;
  Ausgang, Prozess: DWORD;
  Laeuft: Boolean;
begin
  Result := False;
  Code := -1;
  if not FileExists(ExpandConstant('{app}\BelegBot.exe')) then
    Exit;
  Info.cbSize := SizeOf(Info);
  Info.fMask := SEE_MASK_NOCLOSEPROCESS or SEE_MASK_FLAG_NO_UI;
  Info.Wnd := 0;
  Info.lpVerb := 'open';
  Info.lpFile := ExpandConstant('{app}\BelegBot.exe');
  Info.lpParameters := Parameter;
  Info.lpDirectory := ExpandConstant('{app}');
  Info.nShow := SW_HIDE;
  if not ShellExecuteEx(Info) then
    Exit;
  if Info.hProcess = 0 then
    Exit;
  Prozess := GetProcessId(Info.hProcess);
  Rest := Sekunden * 10;
  Laeuft := WaitForSingleObject(Info.hProcess, 100) = WAIT_TIMEOUT;
  while Laeuft and (Rest > 0) and not HatFenster(Prozess) do
  begin
    Rest := Rest - 1;
    Laeuft := WaitForSingleObject(Info.hProcess, 100) = WAIT_TIMEOUT;
  end;
  if Laeuft then
  begin
    Log('BelegBot.exe ' + Parameter + ': Fehlerfenster oder keine Antwort, dieser Aufruf wird beendet');
    TerminateProcess(Info.hProcess, 1);
    WaitForSingleObject(Info.hProcess, 5000);
  end
  else if GetExitCodeProcess(Info.hProcess, Ausgang) then
  begin
    Code := Ausgang;
    Result := True;
    Log('BelegBot.exe ' + Parameter + ': Exit-Code ' + IntToStr(Code));
  end;
  CloseHandle(Info.hProcess);
end;

{ Windows laesst die EXE eines laufenden Programms nicht zum Schreiben oeffnen. Das gilt fuer jede Version, auch fuer
  den Hintergrundlauf, und braucht kein heiles Programm. Geschrieben wird nichts. }
function ProgrammLaeuft: Boolean;
var
  Datei: Integer;
begin
  Datei := CreateFile(ExpandConstant('{app}\BelegBot.exe'), GENERIC_WRITE, 7, 0, OPEN_EXISTING, 0, 0);
  Result := (Datei = -1) and (DLLGetLastError = ERROR_SHARING_VIOLATION);
  if Datei <> -1 then
    CloseHandle(Datei);
end;

{ Bittet ein laufendes BelegBot, sich zu beenden, und wartet. Ein laufender Versand wird nie unterbrochen. Ist das
  Programm beschaedigt oder meldet eine Version bis 0.17 Exit 1, zaehlt nur, ob BelegBot.exe wirklich laeuft. }
function BelegBotBlockiert: Boolean;
var
  Code, Versuch: Integer;
begin
  Result := False;
  if ProgrammAufrufen('--beenden', 45, Code) then
  begin
    if Code = 0 then
      Exit;
    if Code = LAEUFT_NOCH then
    begin
      Result := True;
      Exit;
    end;
  end;
  Versuch := 0;
  while ProgrammLaeuft and (Versuch < 20) do
  begin
    Sleep(250);
    Versuch := Versuch + 1;
  end;
  Result := ProgrammLaeuft;
end;

function HinweisLaeuftNoch: String;
begin
  Result := 'BelegBot l'#228'uft noch oder sendet gerade Belege. Bitte beenden Sie BelegBot (Rechtsklick auf das '
    + 'Symbol unten rechts, "Beenden"), schlie'#223'en Sie offene Fehlerfenster von BelegBot und versuchen Sie es '
    + 'dann noch einmal.';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if BelegBotBlockiert then
    Result := HinweisLaeuftNoch;
end;

function InitializeUninstall: Boolean;
begin
  Result := not BelegBotBlockiert;
  if not Result and not UninstallSilent then
    MsgBox(HinweisLaeuftNoch, mbError, MB_OK);
end;

{ Vorgabe ist "Ja" = behalten; ohne Fenster wird nie gefragt und nie etwas entfernt. Laeuft vor dem Loeschen der
  Programmdateien, weil BelegBot.exe seine Kennwoerter und Zieladressen selbst aus der
  Windows-Anmeldeinformationsverwaltung entfernt (nur die eigenen Eintraege). }
procedure EinstellungenLoeschen;
var
  Code: Integer;
begin
  if UninstallSilent then
    Exit;
  if MsgBox('Sollen Ihre Einstellungen und das Versandprotokoll auf diesem Rechner bleiben?' + #13#10 + #13#10
      + 'Ja (empfohlen): Nach einer neuen Installation geht es dort weiter, wo Sie aufgeh'#246'rt haben. '
      + 'Gespeicherte Kennw'#246'rter bleiben erhalten.' + #13#10 + #13#10
      + 'Nein: Einstellungen und Versandprotokoll werden gel'#246'scht. '
      + 'Gespeicherte Kennw'#246'rter werden ebenfalls gel'#246'scht. Danach wei'#223' BelegBot nicht mehr, '
      + 'welche Belege schon gesendet wurden.',
      mbConfirmation, MB_YESNO) = IDNO then
  begin
    if not ProgrammAufrufen('--deinstallieren-aufraeumen', 60, Code) or (Code <> 0) then
      MsgBox('Die gespeicherten Kennw'#246'rter konnten nicht vollst'#228'ndig gel'#246'scht werden. Bitte entfernen Sie '
        + 'die Eintr'#228'ge mit "BelegBot" im Namen selbst: Systemsteuerung, Anmeldeinformationsverwaltung, '
        + 'Windows-Anmeldeinformationen.', mbError, MB_OK);
    DelTree(ExpandConstant('{userappdata}\BelegBot'), True, True, True);
    DelTree(ExpandConstant('{localappdata}\BelegBot'), True, True, True);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    EinstellungenLoeschen;
end;
