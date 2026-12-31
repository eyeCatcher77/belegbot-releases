# Datenschutzerklärung für BelegBot

Stand: 31.12.2026 (Version 0.20.2)

## Wer hinter BelegBot steht

BelegBot ist ein kostenloses Programm unter der MIT-Lizenz. Herausgeber: „BelegBot“.

Kontakt: belegbot@mail.de (nur für Datenschutzfragen, kein Support)

Diese Adresse ist kein technischer Support. Fragen zur Bedienung oder zu Fehlern werden dort nicht beantwortet.

Wenn Sie an belegbot@mail.de schreiben, werden Ihre Adresse und Ihre Nachricht nur zur Beantwortung verwendet und danach gelöscht.

## Das Wichtigste

- BelegBot läuft nur auf Ihrem Rechner.
- Der Entwickler erhält keine Daten von Ihnen. Es gibt kein Konto, keinen Server und keine Telemetrie. Nutzerdaten werden nicht an den Entwickler weitergegeben.

## Was BelegBot verarbeitet und wozu

BelegBot liest die Mails in den Postfächern, die Sie einrichten. Es erkennt Rechnungen, wandelt sie bei Bedarf in ein PDF um und sendet sie an die Zieladressen, die Sie eintragen: die Upload-Mail-Adresse von DATEV und, wenn gewünscht, Ihr E-Rechnungspostfach.

Verarbeitet werden dabei Absender, Betreff, Datum, Text und Anhänge der Mails. Verantwortlich für diese Verarbeitung ist das Unternehmen, das BelegBot einsetzt.

BelegBot durchsucht das ganze verbundene Postfach. Verbinden Sie deshalb bitte kein privates Postfach, sonst können auch private Rechnungen gesendet werden. Am besten nehmen Sie ein eigenes Postfach nur für Rechnungen.

## Verbindungen ins Internet

- **Ihr Mail-Anbieter:** Mails abrufen (IMAP) und Belege senden (SMTP). Die Zugangsdaten gehen nur an diese Server.
- **DATEV:** erhält die gesendeten Belege per Mail über Ihren Mail-Anbieter. Was danach mit den Belegen geschieht, regeln DATEV und der Vertrag Ihres Unternehmens mit DATEV.
- **Ihr DNS-Server:** Für die Echtheitsprüfung einer Rechnungsmail fragt BelegBot den öffentlichen Schlüssel des Absenders ab. Übermittelt werden nur die Domain des Absenders und der Name des Schlüssels.
- **GitHub:** Einmal am Tag fragt BelegBot nach der neuesten Version. GitHub sieht dabei Ihre IP-Adresse, den Zeitpunkt und die Programmkennung „BelegBot“. Abschalten: Einstellungen, Reiter „Betrieb“, „Einmal am Tag nach Updates suchen“. Klicken Sie auf „Herunterladen und installieren“, fragt BelegBot noch einmal nach und lädt dann die neueste Version von dort. In der Fassung aus dem Microsoft Store entfällt diese Verbindung. Die Anleitung mit Bildern liegt bei GitHub (GitHub Pages). Wenn Sie sie im Browser öffnen, sieht GitHub Ihre IP-Adresse.
- **Microsoft Store:** nur wenn Sie BelegBot von dort installiert haben. Installation und Updates übernimmt Windows; dafür gilt die Datenschutzerklärung von Microsoft. BelegBot selbst sendet nichts dorthin.
- **Thunderbird-Verzeichnis (Mozilla):** nur wenn Sie „Eigene Domain online suchen“ anklicken. Übermittelt wird nur die Domain Ihrer Mailadresse.
- **Hilfeseiten der Mail-Anbieter, Registrierung zum E-Rechnungspostfach bei DATEV und PayPal:** nur in Ihrem Browser und nur, wenn Sie den Link oder den Spendenknopf anklicken.

**Microsoft Edge** erzeugt auf Ihrem Rechner die PDFs, ohne sichtbares Fenster und mit einem leeren Profil, das danach gelöscht wird. BelegBot startet Edge so, dass es keine Internetadresse auflösen kann. Bilder oder Zählpixel aus Mails werden deshalb nicht nachgeladen, und auch die eigenen Abfragen von Edge kommen nicht nach außen.

## Was auf Ihrem Rechner gespeichert wird

| Was | Wo | Wie lange |
|---|---|---|
| Kennwörter der Postfächer, Zieladressen | Windows-Anmeldeinformationsverwaltung | bis Sie sie löschen |
| Einstellungen (Firmen, Postfächer, Absender) | `%APPDATA%\BelegBot` | bis Sie sie löschen |
| Versandprotokoll: Absender, Betreff, Datum, Dateiname, gekürzte Zieladresse. Es verhindert, dass ein Beleg doppelt gesendet wird. | `%APPDATA%\BelegBot` | bis Sie es löschen |
| Letzter Abruf, offene Hinweise, Stand der Update-Suche | `%APPDATA%\BelegBot` | wird laufend überschrieben |
| Protokolldatei für die Fehlersuche, auch mit Dateinamen. Mailadressen sind meist gekürzt; der Name Ihres Postfachs, oft Ihre eigene Mailadresse, kann vollständig darin stehen. | `%APPDATA%\BelegBot` | bis Sie sie löschen |
| Gesendete und im Probelauf vorbereitete Belege als Datei | `%LOCALAPPDATA%\BelegBot\ausgang` | 90 Tage, danach beim nächsten Abruf gelöscht |
| Arbeitsdateien beim Prüfen und Umwandeln | `%TEMP%` und `%LOCALAPPDATA%\BelegBot\edge` | sofort nach Gebrauch gelöscht; Reste nach einem Absturz beim nächsten Start, sobald sie älter als eine Stunde sind |
| Heruntergeladenes Update | `%TEMP%` | bis zum nächsten Start, sobald es älter als eine Stunde ist |

Dazu kommen, wenn Sie es einschalten, ein Eintrag „Mit Windows starten“ und eine Aufgabe in der Windows-Aufgabenplanung. Beide enthalten nur den Aufruf des Programms.

In der Fassung aus dem Microsoft Store gibt es diesen Eintrag und diese Aufgabe nicht; „Mit Windows starten“ gehört dort zum Paket. Neue Dateien aus `%APPDATA%` und `%LOCALAPPDATA%` legt Windows in einem eigenen Bereich für das Paket ab.

Ihre Mails bleiben im Postfach. BelegBot löscht dort nichts.

## Löschen

Bei der Deinstallation fragt BelegBot, ob die Einstellungen bleiben sollen. Wenn Sie die Einstellungen löschen, entfernt BelegBot auch das Versandprotokoll, die gespeicherten Belege, alle eigenen Kennwörter und die Zieladressen. Bereits gesendete Belege in DATEV und Mails in Ihrem Postfach bleiben davon unberührt.

Die Fassung aus dem Microsoft Store kann beim Deinstallieren nicht nachfragen. Windows entfernt dann die Dateien im eigenen Bereich des Pakets. Kennwörter und Zieladressen bleiben in der Windows-Anmeldeinformationsverwaltung stehen, bis Sie sie dort löschen: Systemsteuerung, „Anmeldeinformationsverwaltung“, „Windows-Anmeldeinformationen“, Einträge mit „BelegBot“.

## Software anderer Hersteller

BelegBot enthält freie Software anderer Hersteller. Die Lizenzen nennt „Über BelegBot“, die vollständigen Texte stehen in der Datei NOTICE und im Ordner `_internal\lizenzen`.
