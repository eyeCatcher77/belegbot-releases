# BelegBot im Microsoft Store (MSIX)

Stand 0.20.0: vorbereitet, nicht eingereicht. Ein installiertes Paket hat noch niemand ausprobiert. Deshalb steht bei jedem Punkt, wie sicher er ist:

- **belegt**: steht so in der Dokumentation von Microsoft
- **nur vermutet**: aus der Dokumentation abgeleitet oder dort nicht beschrieben
- **erst am installierten Paket prüfbar**: muss vor einer Einreichung getestet werden

## Ergebnis der Untersuchung

| Thema | Ergebnis | Sicherheit | Quelle |
|---|---|---|---|
| Einstellungen unter `%APPDATA%`, `%LOCALAPPDATA%` | Neue Dateien landen in einem eigenen Bereich des Pakets und sind nur für das Paket sichtbar. Vorhandene Dateien liest und ändert das Paket am normalen Ort. | belegt, aber eine zweite Seite widerspricht: erst am installierten Paket prüfbar | [1], [2], [3] |
| Entfernen des Pakets | Windows löscht den eigenen Bereich. Ein eigenes Programm läuft dabei nicht, Kennwörter bleiben deshalb in der Anmeldeinformationsverwaltung. | Löschen belegt, Kennwörter nur vermutet | [1] |
| Registrierung | Einträge unter `HKCU` landen in einer eigenen Kopie. Ein Run-Eintrag hätte deshalb keine Wirkung. | belegt; die Folge für den Run-Eintrag ist nur vermutet | [1] |
| Anmeldeinformationsverwaltung | Keine Aussage gefunden. | nur vermutet, dass sie normal arbeitet | – |
| „Mit Windows starten“ | Startaufgabe im Manifest, ab Windows 10 1709. BelegBot muss einmal von Hand gestartet worden sein. Schaltet der Nutzer sie in Windows aus, kann nur er sie wieder einschalten. Argumente sind nicht beschrieben, daher die eigene EXE. | belegt | [4], [5] |
| Aufgabenplanung | Der Programmpfad enthält die Version und wechselt mit jedem Update. Der Hintergrundlauf ist deshalb ausgeblendet. | nur vermutet | – |
| Microsoft Edge für PDFs | Kindprozesse laufen in der Regel außerhalb der Paketumgebung. Ob Edge dann die Arbeitsdateien unter `%LOCALAPPDATA%\BelegBot` sieht, steht dort nicht. | erst am installierten Paket prüfbar (`belegbot.exe --selbsttest-pdf`) | [6] |
| Eigene Kindprozesse (PDF-Auswertung, Signaturprüfung) | Gleiche Frage wie bei Edge. | erst am installierten Paket prüfbar | [6] |
| Einzelinstanz, Laufsperre, Symbol neben der Uhr, Benachrichtigungen | Keine Einschränkung gefunden. | nur vermutet | – |
| Programmordner | Schreiben ist verboten. BelegBot schreibt dort nicht. | belegt | [1] |
| `runFullTrust` | Für klassische Programme nötig und im Store erlaubt, muss beim Einreichen begründet werden. | belegt | [7], [8] |
| Signatur | Der Store signiert selbst. Ein eigenes Zertifikat ist dafür nicht nötig. | belegt | [9] |
| Version | Vier Teile, der letzte ist 0, der erste darf nicht 0 sein: mindestens `1.0.0`. | belegt | [10] |
| Datenschutzerklärung | Pflicht, als Internetadresse. | belegt | [11], Punkt 10.5.1 |
| Testzugang | Die Prüfer brauchen einen Weg, das Programm zu testen, z. B. ein Test-Postfach. | belegt | [11], Punkt 10.3.1 |
| Spendenknopf | Spenden nur über die Bezahlschnittstelle von Microsoft oder einen sicheren anderen Bezahldienst, Angabe beim Einreichen. | nur vermutet, dass der Link zu PayPal genügt | [11], Punkt 10.8 |
| Name DATEV | Kein Eindruck einer Verbindung, nicht als Suchbegriff. Abhängigkeit am Anfang der Beschreibung nennen. | belegt | [11], Punkte 10.1, 10.2.4, 11.2 |

## Was die Store-Fassung anders macht

Erkannt wird sie nur in `belegbot/paket.py` über `GetCurrentPackageFullName`. Ohne Paketidentität bleibt alles wie in der Installer-Fassung.

- Keine Update-Suche, kein Hinweis, kein Download. In den Einstellungen steht „Updates für BelegBot kommen über den Microsoft Store.“
- „Mit Windows starten“ über die Startaufgabe. Sie ruft `BelegBot-Autostart.exe` auf, eine Kopie von `BelegBot.exe`. Ist die Einstellung in BelegBot aus, endet sie sofort.
- Kein Hintergrundlauf über die Aufgabenplanung. Der Abruf im Infobereich bleibt.
- Liegt die Installer-Fassung unter `%LOCALAPPDATA%\Programs\BelegBot`, startet die Store-Fassung nicht und ruft nichts ab.

## Umstieg vom Installer: noch offen

**Risiko: doppelt gesendete Rechnungen.** BelegBot schreibt seine Dateien neu und benennt sie dann um. Nach einem Umstieg könnten Einstellungen und Versandprotokoll deshalb im eigenen Bereich des Pakets weiterlaufen, während die alten Dateien stehen bleiben. Wer danach zum Installer zurückkehrt, arbeitet mit dem alten Versandprotokoll weiter (nur vermutet). Vorschlag vor der Veröffentlichung: ein eigener Datenordner für die Store-Fassung, dazu ein Knopf „Alles löschen“, der auch die Kennwörter entfernt. Nicht erkannt wird ein kopierter Programmordner ohne Installer.

## Paketordner bauen

Im Projektordner, nach dem Bau (siehe [TECHNIK.md](TECHNIK.md#selbst-bauen)):

```powershell
.\scripts\msix-paket.ps1 -Build dist\BelegBot -Ausgabe build\msix
```

Danach liegt der geprüfte Ordner in `build\msix\paket`. Das Skript endet mit Exit 2, weil `makeappx.exe` fehlt. Es kommt mit dem Windows SDK. Ist es vorhanden:

```powershell
.\scripts\msix-paket.ps1 -Build dist\BelegBot -Ausgabe build\msix -MakeAppx "<voller Pfad>\makeappx.exe"
```

Paketname und Herausgeber sind Testwerte. Für den Store kommen sie aus dem Partner Center („View app identity details“): `-Name`, `-Herausgeber`, `-HerausgeberAnzeige`. Die Logos in weiteren Größen für die Taskleiste wirken erst mit einer `resources.pri` aus `makepri.exe`; die fehlt noch.

## Ausprobieren ohne Zertifikat

Nur auf einem Testrechner mit Windows 11 oder in einer virtuellen Maschine, nie neben einem BelegBot mit echten Postfächern. Microsoft beschreibt das für Pakete ohne Signatur, wenn der Herausgeber eine besondere Kennung enthält; die Vorgabe des Skripts enthält sie [12]. Mit den Werten für den Store geht es nicht.

1. PowerShell als Administrator öffnen.
2. Installieren:

   ```powershell
   Add-AppxPackage -Path "C:\Test\BelegBot-0.20.0.0-x64.msix" -AllowUnsigned
   ```

3. BelegBot im Startmenü einmal öffnen, dann die Prüfliste unten.
4. Zurück:

   ```powershell
   Get-AppxPackage BelegBot.Testpaket | Remove-AppxPackage
   ```

5. In der Systemsteuerung unter „Anmeldeinformationsverwaltung“ die Einträge mit „BelegBot“ löschen.

Ob dafür der Entwicklermodus nötig ist, sagt die Dokumentation nicht (nur vermutet: nein).

## Prüfliste am installierten Paket

- [ ] `belegbot.exe --selbsttest-pdf` in einer Eingabeaufforderung endet mit Exit 0. Sonst sieht Edge die Arbeitsdateien nicht; dann braucht die Store-Fassung einen Arbeitsordner außerhalb von `AppData`.
- [ ] `belegbot.exe --selbsttest-dkim` endet mit Exit 0
- [ ] Einstellungen → „Betrieb“ zeigt den Satz zum Microsoft Store und keinen Hintergrundlauf
- [ ] Wo liegen die Dateien? Erwartet unter `%LOCALAPPDATA%\Packages\<Paket>\LocalCache`
- [ ] Kennwort speichern, BelegBot beenden, neu starten: Das Postfach ist noch verbunden
- [ ] Abmelden und wieder anmelden: Das Symbol erscheint ohne Fenster. Mit ausgeschaltetem „Mit Windows starten“ erscheint es nicht
- [ ] Doppelklick auf das Symbol und ein zweiter Start öffnen dasselbe Fenster
- [ ] Mit vorhandener Installer-Fassung: Es kommt nur die Meldung, kein Fenster, kein Abruf
- [ ] Paket entfernen: Der eigene Bereich ist weg, die Einträge in der Anmeldeinformationsverwaltung sind noch da
- [ ] Windows App Certification Kit ohne Fehler

## Einreichen

Vorher nötig: Prüfliste bestanden, Umstieg entschieden, Version mindestens 1.0.0, Datenschutzerklärung unter einer Internetadresse, Test-Postfach für die Prüfer, Spendenknopf geklärt.

Vorschlag für die Begründung zu `runFullTrust` (Englisch, weil das Formular so gelesen wird):

> BelegBot is a classic Windows desktop application (Python/Qt). It needs runFullTrust to run as a desktop process, to start Microsoft Edge locally for converting e-mail text to PDF, to store mailbox passwords in Windows Credential Manager and to show an icon in the notification area. It does not require administrator rights.

Anfang der Beschreibung im Store:

> BelegBot sendet Rechnungs-Mails automatisch an DATEV Unternehmen online. Voraussetzung: ein eigener Zugang zu DATEV Unternehmen online mit Upload-Mail-Adresse und Microsoft Edge. Keine offizielle DATEV-Software.

## Quellen

Alle unter learn.microsoft.com, abgerufen am 30.12.2026:

1. [Understanding how packaged desktop apps run](https://learn.microsoft.com/en-us/windows/msix/desktop/desktop-to-uwp-behind-the-scenes)
2. [Prepare to package a desktop application](https://learn.microsoft.com/en-us/windows/msix/desktop/desktop-to-uwp-prepare)
3. [MSIX containerization overview](https://learn.microsoft.com/en-us/windows/msix/msix-containerization-overview)
4. [StartupTask](https://learn.microsoft.com/en-us/uwp/api/windows.applicationmodel.startuptask)
5. [uap5:StartupTask](https://learn.microsoft.com/en-us/uwp/schemas/appxpackage/uapmanifestschema/element-uap5-startuptask)
6. [UpdateProcThreadAttribute](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-updateprocthreadattribute)
7. [App capability declarations](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/app-capability-declarations)
8. [Manage submission options](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/manage-submission-options)
9. [Signing overview](https://learn.microsoft.com/en-us/windows/msix/package/signing-package-overview)
10. [App package requirements](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/app-package-requirements)
11. [Microsoft Store Policies 7.20](https://learn.microsoft.com/en-us/windows/apps/publish/store-policies)
12. [Create an unsigned MSIX package](https://learn.microsoft.com/en-us/windows/msix/package/unsigned-package)
