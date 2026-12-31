# Sicherheit

## Sicherheitslücken melden

Bitte melden Sie Sicherheitslücken **nicht als öffentliches Issue**. Nutzen Sie stattdessen auf GitHub die Funktion **„Report a vulnerability“** im Reiter „Security“ dieses Repositorys (Private Vulnerability Reporting). Die Meldung ist dann nur für Sie und den Betreuer sichtbar.

Hilfreich sind: betroffene Version (`BelegBot.exe --version`), Schritte zum Nachstellen, erwartetes und tatsächliches Verhalten. Bitte keine echten Zugangsdaten, Mails oder Rechnungen mitschicken, nur erfundene Beispiele.

## Was als Sicherheitsproblem gilt

Zum Beispiel:

- Zugangsdaten (Postfach-Kennwörter, Zieladressen) oder der Kennwort-Hash des Einrichtungsbereichs lassen sich von anderen Programmen oder Personen auslesen, als vorgesehen.
- BelegBot versendet fremde Mails oder Mails an andere Adressen als die eingerichteten Zieladressen.
- Inhalte aus Mails (HTML, Anhänge, PDF, XML) werden ausgeführt oder laden fremde Inhalte nach.
- Die Zertifikatsprüfung oder die Echtheitsprüfung (DKIM) lässt sich umgehen.
- Eine präparierte Mail oder Datei bringt BelegBot dazu, Dateien außerhalb seiner Ordner zu schreiben.

Kein Sicherheitsproblem im Sinne dieser Seite sind z. B. falsch erkannte Rechnungen oder fehlende Funktionen; dafür gerne ein normales Issue.

## Wie BelegBot sich schützt (Stand 0.18.0)

- **Absender:** Automatisch gesendet wird nur, wenn genau eine Absenderadresse zu einer im Profil genannten Domain gehört und die Mail eine gültige DKIM-Signatur dieser Domain trägt. BelegBot rechnet die Signatur selbst nach (`dkimpy`, feste Version mit Prüfsumme). Das Prüfergebnis des Mailanbieters (`Authentication-Results`) ist kein Vertrauensanker mehr. Strenger als der Standard gilt: `From` und `Subject` müssen signiert und eindeutig sein, kein `l=`, nur `rsa-sha256` (ab 1024 Bit) und `ed25519-sha256`, keine Testschlüssel (`t=y`), höchstens 40 MB je Mail. Die Prüfung läuft in einem eigenen Prozess, der nach 10 Sekunden beendet wird. Absturz, Zeitüberschreitung und jeder DNS-Fehler gelten als nicht bestanden. Solche Mails sind nur Vorschläge; von Hand gesendet werden sie erst nach einer Rückfrage je Beleg, mit Eintrag im Protokoll.
- **DNS:** Für die Prüfung fragt BelegBot beim in Windows eingestellten DNS-Server nur den TXT-Eintrag `<Selektor>._domainkey.<Domain>` ab, und nur, wenn die Signatur zum Absender passt. Der DNS-Server und der Betreiber der Domain können daran erkennen, dass eine Mail dieses Absenders geprüft wird. Die Antwort ist nicht durch DNSSEC gesichert: Wer das DNS dieses PCs fälschen kann, kann auch die Prüfung täuschen.
- **Ziel:** Empfänger ist immer nur die eingerichtete Zieladresse aus der Windows-Anmeldeinformationsverwaltung, nie eine Angabe aus der Mail oder aus der Vorlagen-Datei.
- **Mail-HTML:** Nur erlaubte Elemente, Attribute und CSS-Angaben kommen ins PDF. Zusätzlich sperren eine Content-Security-Policy und der Aufruf von Edge jeden Netzzugriff.
- **Anhänge:** Grenzen für Größe, Anzahl, entpackte Menge, Tabellenzellen und Bildpunkte; XML mit DTD wird abgelehnt; Dateinamen werden bereinigt. Anhänge werden nie ausgeführt. Jede PDF liest ein eigener Prozess, der nach 20 Sekunden beendet wird; gesendet wird sie von selbst nur, wenn ihr Text eindeutig eine Rechnung zeigt (kein Schutz vor gefälschten Rechnungen, dafür steht die Echtheitsprüfung). Vor dem ersten Öffnen einer fremden PDF erscheint ein Hinweis.
- **Programme:** Edge wird nur aus „Program Files“ gestartet; die Umgebungsvariable `BELEGBOT_EDGE` gilt im gebauten Programm nur im Testbetrieb.
- **Postfach:** nur lesender Zugriff, TLS ab 1.2 mit fester Zertifikatsprüfung, kein Anmelden ohne Verschlüsselung.
- **Updates:** Einmal am Tag (abschaltbar) und beim Klick auf „Herunterladen und installieren“ ruft BelegBot eine feste HTTPS-Adresse bei GitHub ab. Zertifikatsprüfung ist immer an, Weiterleitungen gehen nur zu `github.com`, `release-assets.githubusercontent.com` und `objects.githubusercontent.com`. Die Antwort ist auf 16 KB und 30 Sekunden begrenzt, jedes Feld wird geprüft und nur als Text angezeigt. Der Installer (höchstens 300 MB) startet nur nach Klick, passender Größe und SHA-256 und einer Rückfrage; die Prüfsumme wird direkt vor dem Start noch einmal gerechnet. Seit 0.18.0 müssen die Angaben mit einem fest eingebauten Schlüssel unterschrieben sein (Ed25519); geprüft wird vor dem Lesen, vor der Anzeige, vor dem Laden und direkt vor dem Start. Seit 0.19.1 sind zwei Schlüssel eingebaut; ohne Schlüssel, wie in 0.18.0 und 0.19.0, sucht BelegBot nicht. Wer das Release-Repository übernimmt, kann damit kein fremdes Update verteilen, aber Updates zurückhalten und den Installer für die erste Installation austauschen. Gegen Letzteres hilft erst eine Codesignatur.
- **Geheimnisse:** Kennwörter und volle Zieladressen stehen nie in Einstellungen, Protokoll oder Befehlszeilen.

Grenzen: Wer bereits Programme unter demselben Windows-Benutzer ausführen kann, kann auch auf die Daten von BelegBot zugreifen. Das Kennwort des Einrichtungsbereichs schützt vor versehentlichen Änderungen, nicht vor einem solchen Angreifer. Eine echt signierte Mail eines angelernten Absenders gilt als echt, auch wenn dessen Konto missbraucht oder eine frühere echte Mail unverändert erneut zugestellt wird. Nicht signierte Kopfzeilen wie `Content-Type` kann ein Angreifer an einer echten Mail ändern, den Text nicht. Der eigene Prozess begrenzt Laufzeit und Abstürze, ist aber keine Sandbox.

## Reaktionszeit

BelegBot ist ein freiwilliges Projekt. Meldungen werden gelesen und nach Möglichkeit behoben, aber **ohne zugesagte Reaktionszeit**.

## Unterstützte Versionen

Sicherheitskorrekturen gibt es nur für die jeweils neueste Version.
