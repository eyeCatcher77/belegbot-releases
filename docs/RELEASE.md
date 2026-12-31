# Eine Version veröffentlichen

Alle Schritte macht ein Mensch von Hand. Die Skripte bauen, prüfen und unterschreiben nur; sie laden nichts hoch und legen kein Repository an.

BelegBot sucht neue Versionen unter dieser festen Adresse:

`https://github.com/eyeCatcher77/belegbot-releases/releases/latest/download/version.json`

Seit 0.18.0 nimmt BelegBot ein Update nur an, wenn es mit einem deiner beiden Schlüssel unterschrieben ist. Seit 0.19.1 sind beide öffentlichen Schlüssel eingetragen und die Suche ist eingerichtet.

Alle Befehle gehören in ein normales PowerShell-Fenster (Startmenü, „PowerShell“). Sie nennen den vollen Pfad und funktionieren deshalb aus jedem Ordner. `C:\Projekte\BelegBot` und `C:\Schluessel` sind Beispiele: durch die eigenen Ordner ersetzen.

## Einmalig: Konto und Programme

1. **Release-Repository anlegen.** Auf GitHub „New repository“, Name `belegbot-releases`, öffentlich, mit README. Es enthält den Quelltext und die Releases; wie der Quelltext dorthin kommt, steht in [VEROEFFENTLICHUNG.md](VEROEFFENTLICHUNG.md). Ein privates Repository funktioniert nicht, weil BelegBot sich nirgends anmeldet.
2. **Konto schützen.** Zwei-Faktor-Anmeldung muss an sein. Wer das Repository übernimmt, kann zwar kein falsches Update mehr verteilen, aber echte Updates zurückhalten und den Installer für neue Nutzer austauschen.
3. **Inno Setup installieren** (6.3 oder neuer): `winget install JRSoftware.InnoSetup`

## Einmalig: die beiden Schlüssel

Es gibt zwei Schlüssel, einen Hauptschlüssel und einen Ersatzschlüssel. Jeder allein genügt zum Unterschreiben. Du brauchst zwei verschiedene Kennwörter mit mindestens 12 Zeichen und einen Ort zum Aufbewahren. Dafür gibt es zwei gleichwertige Wege: KeePassXC oder zwei USB-Sticks (Schritt 4).

1. **Hauptschlüssel erzeugen.** Im Beispiel entsteht die Datei im Ordner `C:\Schluessel`; den Ordner vorher im Explorer anlegen. Wer USB-Sticks nimmt, steckt den ersten ein und schreibt statt des Ordners dessen Buchstaben, zum Beispiel `E:\haupt.belegbotkey`.

   ```powershell
   C:\Projekte\BelegBot\.venv\Scripts\python.exe C:\Projekte\BelegBot\scripts\update_schluessel.py erzeugen --datei C:\Schluessel\haupt.belegbotkey
   ```

   Das Kennwort wird zweimal abgefragt. Beim Tippen ist nichts zu sehen, das ist richtig so. Der Vorgang dauert ein paar Sekunden und braucht etwa 1 GB freien Arbeitsspeicher.
2. **Öffentlichen Schlüssel notieren.** Am Ende steht „Öffentlicher Schlüssel“ und darunter eine Zeile mit 64 Zeichen. Nur diese Zeile darf weitergegeben werden.
3. **Ersatzschlüssel erzeugen.** Mit einem anderen Kennwort (bei USB-Sticks den ersten abziehen und den zweiten einstecken):

   ```powershell
   C:\Projekte\BelegBot\.venv\Scripts\python.exe C:\Projekte\BelegBot\scripts\update_schluessel.py erzeugen --datei C:\Schluessel\ersatz.belegbotkey
   ```

   Auch hier die Zeile mit 64 Zeichen notieren.
4. **Getrennt aufbewahren.** Einen der beiden Wege wählen:

   **Weg A: KeePassXC.** Die Schlüsseldatei liegt als Anhang im selben Eintrag wie ihr Kennwort.
   - Dafür zwei getrennte Datenbanken anlegen, eine für den Hauptschlüssel und eine für den Ersatzschlüssel, mit zwei verschiedenen Hauptkennwörtern. Wer die Datenbank öffnen kann, hat Schlüssel und Kennwort zusammen; ihr Hauptkennwort muss deshalb lang sein.
   - Je Datenbank einen Eintrag anlegen: das Kennwort des Schlüssels ins Kennwortfeld, die Datei `.belegbotkey` als Anhang hinzufügen, speichern.
   - Eine Kopie der zweiten Datenbank (Ersatzschlüssel) außerhalb des Rechners aufbewahren, zum Beispiel auf einem USB-Stick im Schließfach. Ihr Hauptkennwort muss auch dann erreichbar sein, wenn der Rechner weg ist.
   - Prüfen, ob es klappt: Datenbank schließen, wieder öffnen, den Anhang in einen anderen Ordner speichern und mit der ursprünglichen Datei vergleichen. Erst danach alle Schlüsseldateien außerhalb von KeePassXC löschen, im Explorer mit Umschalt+Entf, damit sie nicht im Papierkorb bleiben.

   **Weg B: zwei USB-Sticks.** Auf jedem Stick liegt ein Schlüssel. Den zweiten Stick an einen anderen Ort legen, zum Beispiel in ein Schließfach. Die Kennwörter gehören in den Passwort-Manager, nicht auf den Stick und nicht auf einen Zettel daneben.
5. **Beide öffentlichen Schlüssel eintragen.** Die zwei Zeilen in `belegbot\config.py` eintragen. Dort steht danach:

   ```python
   UPDATE_SCHLUESSEL: tuple = (
       "64 Zeichen des Hauptschlüssels",
       "64 Zeichen des Ersatzschlüssels",
   )
   ```

   Danach selbst nachsehen, dass dort genau deine zwei Zeilen stehen und keine weitere. Die Schlüssel wirken erst nach einem neuen Bau; `release-paket.ps1` prüft das und bricht sonst ab.

Die Dateien mit der Endung `.belegbotkey` nie in den Projektordner, einzeln in eine Cloud oder in eine Mail legen und nie an andere oder an einen KI-Dienst geben. Dasselbe gilt für die Kennwörter.

## Vor der ersten öffentlichen Version

- Beide Schlüssel sind seit 0.19.1 eingetragen. Fehlen sie, bricht `release-paket.ps1` ab. Eine Version ohne Schlüssel würde später nie ein Update finden.
- Die Kontaktadresse steht seit 0.15.3 in `DATENSCHUTZ.md`. Enthält der Bau noch den Platzhalter `[DATENSCHUTZ-KONTAKT]`, bricht `release-paket.ps1` ab.
- Die Lizenztexte liegen vollständig in `_internal\lizenzen`, seit 0.15.2 auch LGPL 3 und GPL 3 für Qt/PySide6.
- Der Installer selbst hat keine Codesignatur von Windows. Windows zeigt beim ersten Start wahrscheinlich „Der Computer wurde durch Windows geschützt“. Die Unterschrift aus diesem Dokument prüft nur BelegBot, nicht Windows.

## Je Version

Im Beispiel ist `0.20.1` die neue Version.

1. Version in `belegbot/config.py` **und** `pyproject.toml` erhöhen, CHANGELOG ergänzen. In `belegbot\data\neuerungen.json` ganz oben einen Eintrag für die neue Version einfügen; ihn sehen die Nutzer unter „Was ist neu?“:

   ```json
   {
     "version": "0.20.1",
     "datum": "2026-12-31",
     "saetze": [
       "Der erste Satz ist zugleich der kurze Text im Update-Hinweis.",
       "Zwei bis fünf kurze Sätze für Laien, je höchstens 180 Zeichen, ohne HTML und ohne Links."
     ]
   },
   ```

   Sehen Fenster jetzt anders aus, auch die Anleitung erneuern (Abschnitt „Anleitung aktualisieren“). Danach Tests laufen lassen und committen. Fehlt der Eintrag, bricht `release-paket.ps1` ab.
2. BelegBot beenden, falls es aus `dist` läuft, und bauen:

   ```powershell
   C:\Projekte\BelegBot\.venv\Scripts\pyinstaller.exe C:\Projekte\BelegBot\belegbot.spec --noconfirm --distpath C:\Projekte\BelegBot\dist --workpath C:\Projekte\BelegBot\build
   ```
3. Rauchtest, er muss `RAUCHTEST BESTANDEN` melden:

   ```powershell
   C:\Projekte\BelegBot\scripts\rauchtest.ps1
   ```
4. Paket bauen:

   ```powershell
   C:\Projekte\BelegBot\scripts\release-paket.ps1
   ```

   Als kurzen Update-Hinweis nimmt das Skript den ersten Satz aus `neuerungen.json`. Für einen anderen Text `-Hinweis "Kurzer Satz, was neu ist."` ergänzen.

   Ergebnis in `C:\Projekte\BelegBot\build\release-0.20.1`: `BelegBot-Setup-0.20.1.exe`, `BelegBot-Setup-win64.exe` und `angaben.json`. Die beiden Installer sind Byte für Byte gleich: Die Update-Suche nutzt den Namen mit Version, Startseite und Anleitung verlinken fest auf `BelegBot-Setup-win64.exe`. Für einen anderen Build-Ordner `-Build C:\Projekte\BelegBot\build\dist-3d\BelegBot` ergänzen. Nur zum Ausprobieren gibt es `-Testpaket`; ein Testpaket lässt sich nicht unterschreiben und darf nicht veröffentlicht werden.
5. Installer auf einem Testrechner von Hand ausführen (Liste unten).
6. **Unterschreiben.** Zuerst den Hauptschlüssel bereitlegen. KeePassXC: Datenbank öffnen und den Anhang als `C:\Schluessel\haupt.belegbotkey` speichern. USB-Stick: einstecken und im Befehl `E:\haupt.belegbotkey` schreiben.

   ```powershell
   C:\Projekte\BelegBot\.venv\Scripts\python.exe C:\Projekte\BelegBot\scripts\update_schluessel.py unterschreiben --schluessel C:\Schluessel\haupt.belegbotkey C:\Projekte\BelegBot\build\release-0.20.1
   ```

   Das Skript zeigt Version, Datei und SHA-256 und rechnet die Prüfsumme beider Installer selbst nach. Fehlt `BelegBot-Setup-win64.exe` oder ist sie anders, bricht es ab. Stimmt alles, das Kennwort eingeben. Danach liegt `version.json` im Ordner. Zum Schluss die gespeicherte Schlüsseldatei mit Umschalt+Entf wieder löschen und die Datenbank sperren, oder den Stick abziehen.
7. **Prüfen.** Es muss „In Ordnung“ erscheinen:

   ```powershell
   C:\Projekte\BelegBot\.venv\Scripts\python.exe C:\Projekte\BelegBot\scripts\update_schluessel.py pruefen C:\Projekte\BelegBot\build\release-0.20.1
   ```
8. **Quelltext zuerst.** Den Stand, aus dem das Paket gebaut ist, wie in [VEROEFFENTLICHUNG.md](VEROEFFENTLICHUNG.md) beschrieben als einen Commit in das öffentliche Repository bringen und pushen. Danach dort keinen weiteren Commit vor dem Release: Der Tag soll genau auf diesen Commit zeigen. **Nach dem Push sofort mit Schritt 9 weitermachen:** Der Download-Link auf Startseite und Anleitung geht erst, wenn ein Release mit `BelegBot-Setup-win64.exe` veröffentlicht ist. Ein Release ohne diese Datei macht ihn kaputt.
9. **Hochladen.** Den Befehl `gh release create …`, den das Unterschreiben am Ende ausgegeben hat, prüfen und ausführen. Alternativ auf GitHub „Draft a new release“: Tag `v0.20.1`, `BelegBot-Setup-0.20.1.exe`, `BelegBot-Setup-win64.exe` und `version.json` anhängen (nicht `angaben.json`), „Set as the latest release“ angehakt, nicht „pre-release“. Dem Befehl `--target <voller Commit-Hash>` anhängen, im Browser unter „Target“ den Commit wählen; der Hash kommt aus `git -C C:\Projekte\belegbot-releases rev-parse HEAD`.
10. Adresse oben im Browser öffnen: Es muss die neue `version.json` kommen. Danach auf der Startseite „BelegBot für Windows herunterladen“ anklicken: Der Download muss starten.

Dateien eines Releases nachträglich nicht austauschen, sonst passt die Prüfsumme nicht mehr. Bei einem Fehler eine neue Version veröffentlichen.

## Anleitung aktualisieren

Die Anleitung mit Bildern liegt als Quelle in `anleitung` (`index.html` und der Ordner `img`). `docs\index.html` ist das fertige Ergebnis mit eingebetteten Bildern, GitHub Pages zeigt diese Datei. Sie nie von Hand ändern.

1. Texte in `anleitung\index.html` ändern, Bilder in `anleitung\img` unter demselben Namen und in derselben Größe ersetzen. Nur Musterdaten zeigen, nie den Bildschirm eines echten Arbeitsplatzes.
2. Hat sich in einem Bild ein Knopf verschoben, die Stellen `hs` („Hier klicken“) und `m` (Rahmen) des Schritts anpassen. Es sind Prozentwerte: `l` und `t` für links und oben, `w` und `h` für Breite und Höhe.
3. Ergebnis bauen:

   ```powershell
   C:\Projekte\BelegBot\.venv\Scripts\python.exe C:\Projekte\BelegBot\anleitung\bauen.py C:\Projekte\BelegBot\docs\index.html
   ```
4. `docs\index.html` im Browser öffnen und jeden geänderten Schritt ansehen.
5. In `scripts\freigabeliste.txt` die Prüfsumme von `docs\index.html` und von jedem ersetzten Bild eintragen, klein geschrieben:

   ```powershell
   (Get-FileHash C:\Projekte\BelegBot\docs\index.html).Hash.ToLower()
   ```

Die Tests bauen die Anleitung neu und vergleichen sie mit `docs\index.html`. Die Zeile `docs/index.html -text` in `.gitattributes` muss bleiben, sonst ändert Git unter Windows die Zeilenenden und die Prüfsumme passt nicht mehr.

## Wenn ein Schlüssel verloren geht

**Ein Schlüssel verloren** (Datenbank oder Stick defekt oder Kennwort vergessen): Es ist nichts passiert, der andere genügt.

1. Mit `erzeugen` einen neuen Schlüssel anlegen und wie oben aufbewahren.
2. In `belegbot\config.py` den verlorenen öffentlichen Schlüssel durch den neuen ersetzen.
3. Diese Version mit dem verbliebenen Schlüssel unterschreiben und veröffentlichen. Wer sie installiert hat, nimmt danach beide an.

Mit dem neuen Schlüssel erst unterschreiben, wenn die Nutzer diese Version haben. Ältere Versionen kennen ihn nicht.

**Beide Schlüssel verloren:** Installierte Versionen nehmen kein Update mehr an. Zwei neue Schlüssel erzeugen, eintragen, eine neue Version veröffentlichen und die Nutzer bitten, sie einmal von Hand zu installieren. Einstellungen und Kennwörter bleiben dabei erhalten.

## Wenn ein Schlüssel gestohlen wird

Ein Dieb braucht drei Dinge: die Schlüsseldatei, ihr Kennwort und Zugang zum GitHub-Konto. Bei KeePassXC stehen die ersten beiden zusammen in einer Datenbank; ist sie samt Hauptkennwort in fremden Händen, gilt der Schlüssel als gestohlen. Trotzdem sofort handeln:

1. GitHub-Konto sichern: Kennwort ändern, unter „Settings“ → „Sessions“ fremde Geräte abmelden, Zugriffstoken löschen, die letzten Releases ansehen.
2. Mit `erzeugen` einen neuen Schlüssel anlegen.
3. In `belegbot\config.py` den gestohlenen öffentlichen Schlüssel durch den neuen ersetzen.
4. Diese Version mit dem **nicht** gestohlenen Schlüssel unterschreiben und rasch veröffentlichen.
5. Die Nutzer informieren. Wer noch die alte Version hat, vertraut dem gestohlenen Schlüssel weiter, bis das Update installiert ist.

Sind beide gestohlen, wie bei „Beide Schlüssel verloren“ vorgehen und die Nutzer ausdrücklich warnen, kein Update aus der alten Version heraus zu installieren.

## Format von `version.json`

Die Datei ist ein Umschlag mit genau zwei Feldern:

```json
{
 "angaben": "Base64 der unveränderten Bytes von angaben.json",
 "unterschrift": "Base64 der Ed25519-Unterschrift, 64 Bytes"
}
```

Unterschrieben sind die Zeile `BelegBot-Update-v1` mit Zeilenumbruch und direkt danach die Bytes von `angaben.json`. BelegBot prüft zuerst die Unterschrift und liest erst danach die Angaben:

```json
{
  "version": "0.20.1",
  "datum": "2026-12-31",
  "installer_url": "https://github.com/eyeCatcher77/belegbot-releases/releases/download/v0.20.1/BelegBot-Setup-0.20.1.exe",
  "sha256": "64 Zeichen, 0-9 und a-f",
  "groesse": 123456789,
  "hinweis": "Kurzer Satz, was neu ist."
}
```

Alle Felder sind Pflicht; `hinweis` darf leer sein und wird nach 500 Zeichen gekürzt. `version.json` ist höchstens 16 KB groß, der Installer höchstens 300 MB. Unbekannte Felder in den Angaben werden ignoriert, doppelte Felder machen die Datei ungültig.

## Update ausprobieren (0.20.1 → 0.20.2)

Auf einem Testrechner oder in einem Test-Benutzerkonto, nicht auf dem Arbeitsplatz mit echten Postfächern:

1. 0.20.1 wie oben veröffentlichen und auf dem Testrechner installieren.
2. Version auf 0.20.2 setzen, bauen, Paket erzeugen, unterschreiben, veröffentlichen.
3. Auf dem Testrechner: Einstellungen → „Betrieb“ → „Jetzt nach Updates suchen“. Danach muss die Übersicht „Version 0.20.2 ist verfügbar“ zeigen.
4. „Herunterladen und installieren“, Rückfrage bejahen. BelegBot endet, der Installer läuft, BelegBot 0.20.2 startet wieder.

Prüfliste:

- [ ] Installation ohne Administrator-Rückfrage, Startmenü-Eintrag vorhanden, Desktop-Symbol bei Neuinstallation vorausgewählt
- [ ] Gleiche Version noch einmal ausführen: Das Setup bietet „Reparieren“ an
- [ ] Einstellungen, Postfächer und Kennwörter nach dem Update unverändert
- [ ] Lief BelegBot nur im Infobereich, startet es auch wieder dort
- [ ] „Mit Windows starten“ zeigt auf `%LOCALAPPDATA%\Programs\BelegBot`
- [ ] War der Hintergrundlauf an, ist die Aufgabe „BelegBot Abruf“ nach Deinstallation („Ja“), Neuinstallation und dem ersten Start wieder da
- [ ] „Später“ blendet den Hinweis aus, auch nach einem Neustart
- [ ] Deinstallation mit „Ja“: Einstellungen bleiben; mit „Nein“: Einstellungen, Versandprotokoll und alle BelegBot-Einträge der Windows-Anmeldeinformationsverwaltung sind weg (`cmdkey /list | findstr BelegBot` zeigt nichts)
