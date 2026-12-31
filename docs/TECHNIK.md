# BelegBot: Technik und Einzelheiten

**Keine offizielle DATEV-Software. BelegBot ist ein privates Hobbyprojekt, kostenlos und ohne Gewähr.**

BelegBot sendet Rechnungs-Mails automatisch an die Upload-Mail-Adresse von DATEV Unternehmen online (DUo). Rechnungen, die nur als Text in der Mail stehen (z. B. Abo-Rechnungen), wandelt er vorher in ein PDF um.

Stand 0.20.2, Änderungen in [CHANGELOG.md](../CHANGELOG.md). Der kurze Einstieg mit Download steht auf der [Startseite](../README.md).

## Welches Postfach?

**Bitte kein privates Postfach verbinden.** Sonst können auch private Rechnungen bei Ihrer Steuerkanzlei landen. Am besten nehmen Sie ein eigenes Postfach nur für Rechnungen, zum Beispiel rechnung@, rechnungen@ oder invoice@ Ihrer Firma.

BelegBot durchsucht das ganze verbundene Postfach und kann private Einkäufe nicht von betrieblichen unterscheiden. Der Hinweis steht deshalb überall, wo Sie ein Postfach anlegen oder dessen Adresse ändern (seit 0.19.2). Im Assistenten bestätigen Sie außerdem einmal: „Mir ist bewusst, dass ich nur betrieblich genutzte E-Mail-Konten verwenden soll.“ Das gilt für jede Adresse gleich; BelegBot prüft den Anbieter nicht. Wer BelegBot schon vorher eingerichtet hat, muss nichts tun.

**Umzug auf ein neues Postfach:** Kommen Rechnungen noch beim alten Anbieter an, richten Sie dort für den Übergang eine automatische Weiterleitung ein, ohne Fußzeile und ohne Zusatz im Betreff. Verändert der Anbieter die Mail, passt die Signatur des Absenders nicht mehr, und BelegBot schlägt die Rechnung nur vor. Leiten Sie einzelne Mails nicht von Hand weiter: Dann steht Ihre Adresse als Absender darin, und ohne Rechnungswort im Betreff findet BelegBot die Mail gar nicht. Das ist bisher nur mit Testmails geprüft.

## Erste Einrichtung: der Assistent

Solange die Einrichtung nicht abgeschlossen ist, startet BelegBot mit einem Assistenten statt mit der Übersicht: große Schrift, je Seite „Zurück“ und „Weiter“, ganz mit der Tastatur bedienbar (Eingabetaste = Weiter, Esc = Abbrechen, Alt + unterstrichener Buchstabe). Links steht die Liste der Schritte (erledigte mit Häkchen; ein Klick springt zu bereits besuchten Schritten zurück), rechts der aktuelle Schritt mit den Beschriftungen über den Feldern. Die Schritte:

1. **Willkommen**: was BelegBot tut, der Hinweis „Keine offizielle DATEV-Software“ und der Haftungshinweis; „Weiter“ erst mit Häkchen „Ich habe den Hinweis gelesen“.
2. **Kennwort**: Einrichtung mit Kennwort schützen, ja oder nein.
3. **Firma**: Name der Firma (Pflicht).
4. **Postfach**: Mailadresse und App-Passwort; die Server werden aus der Adresse erkannt (sonst „Server von Hand eintragen …“). Unter dem Kennwortfeld der Hinweis, wenn möglich ein App-Passwort zu verwenden. „Weiter“ erst nach erfolgreichem Verbindungstest und seit 0.19.2 mit dem Häkchen zu betrieblich genutzten E-Mail-Konten (siehe [Welches Postfach?](#welches-postfach)). Was noch fehlt, steht neben „Weiter“.
5. **Zieladressen**: Upload-Mail-Adresse je Belegtyp (Pflicht: Rechnungseingang), optional das E-Rechnungspostfach. Gehört eine Zieladresse nicht zur Domain `uploadmail.datev.de`, warnt BelegBot („Das ist keine DATEV-Upload-Mail-Adresse. Bitte die Adresse aus DATEV Unternehmen online, Belegtyp → Zieladresse, kopieren.“) und speichert sie erst nach „Trotzdem speichern“ (seit 0.9.0; kein Verbot, für Testumgebungen).
6. **Absender**: Vorlagen für bekannte Anbieter (Vorgabe: an) und die Absender-Übersicht zum Anlernen.
7. **Probelauf**: oben zuerst die Frage „Ab wann sollen Rechnungen gesendet werden?“ (seit 0.7.0, siehe [Stichtag](#stichtag-ab-wann-senden)), dann gefundene Belege mit Vorschau; gesendet wird erst nach Bestätigung. Danach ist die Einrichtung abgeschlossen, auch ohne Versand: Findet der Probelauf nichts, erscheint „Es wurden derzeit keine Rechnungs-Mails gefunden. Das ist bei einem neuen Postfach normal; BelegBot sucht künftig automatisch weiter.“ mit dem Knopf „Trotzdem abschließen“; ebenso, wenn Sie alle Treffer abwählen. Nicht gesendete Treffer kommen dabei auf die Ausnahmeliste und werden später nicht nachgeschickt (siehe „So arbeitet BelegBot“, Punkt 4). Einstellungen, die bisher an diesem Schritt hingen, steigen hier ein und können so abschließen.
8. **Betrieb**: seit 0.10.0 zuerst „Im Infobereich weiterlaufen, mit Windows starten“ (Standard), darunter als Zusatz „Hintergrundlauf alle N Stunden“ über die Windows-Aufgabenplanung (für neue Einrichtungen aus; „Nur nötig, wenn BelegBot nicht dauerhaft im Infobereich laufen soll.“). Bestehende Installationen behalten ihre Einstellung. (Die bis 0.7 vorhandenen Felder für die Bezeichnung des Empfängers und einen Kontakt bei Fehlern gibt es seit 0.8.0 nicht mehr; gespeicherte Werte bleiben unbenutzt in den Einstellungen.)

„Zurück“ geht seit 0.8.0 auch nach einem Wiedereinstieg mitten im Assistenten (z. B. an Schritt 7) einen Schritt zurück, nur nicht in Schritt 1 und nicht, während ein Abruf läuft. Der Stand des Probelaufs bleibt dabei erhalten.
9. **Fertig**: kurze Zusammenfassung, danach die Übersicht.

Abbrechen geht jederzeit; jeder Schritt ist beim „Weiter“ gespeichert, und beim nächsten Start geht es an der ersten offenen Stelle weiter. Seit 0.10.0 gehen „Weiter“ und „Zurück“ immer genau einen Schritt; vorhandene Angaben (Postfach, Zieladressen) stehen als „✓ Gespeichert: … [Ändern]“ und werden mit „Weiter“ bestätigt, erledigte Schritte sind in der Liste links anklickbar. Übersprungen wird nur beim Wiedereinstieg bis zum Start-Schritt. Einstellungen aus 0.3.x steigen beim ersten offenen Schritt ein (z. B. direkt beim Probelauf, oder beim Haftungshinweis, wenn er noch nicht bestätigt ist). Ändert sich der Wortlaut des Haftungshinweises, bittet BelegBot beim nächsten Öffnen der Einrichtung (bzw. im Assistenten) einmal neu um Bestätigung; die übrige Einrichtung bleibt erhalten, die Übersicht zeigt dafür kein eigenes Fenster. Der Assistent ist nur für den ersten Durchgang; danach ist jeder Schritt einzeln im Einrichtungsbereich änderbar. Weitere Firmen legen Sie mit dem Knopf „Weitere Firma hinzufügen …“ an (siehe [Firmen](#firmen)).

### Stichtag: ab wann senden?

Je Firma gilt ein Stichtag (seit 0.7.0). Rechnungs-Mails, die **vor** diesem Tag im Postfach eingegangen sind, sendet BelegBot nie, zeigt sie nicht im Probelauf und führt sie nicht als Vorschlag – für „Jetzt senden“, „Nur diese Firma abrufen“, den Takt im Infobereich, den Hintergrundlauf, den Probelauf und „Weitere Firma“. So kommen nach der Einrichtung nicht rückwirkend massenhaft Rechnungen, die schon in DATEV sind.

- Abfrage im Assistenten (Schritt 7, oben auf der Probelauf-Seite) und bei „Weitere Firma“ (Schritt 5): „Ab heute“ (Vorgabe), „Ab Anfang dieses Monats“, „Ab Anfang des vorigen Monats“ oder „Ab Datum …“ (nicht in der Zukunft, höchstens 12 Monate zurück). Darunter: „Ältere Rechnungen sendet BelegBot nicht – auch nicht später. So entstehen in DATEV keine doppelten Belege, wenn Sie ältere Rechnungen schon selbst hochgeladen haben.“
- Maßgeblich ist der Eingang beim Mailserver (IMAP INTERNALDATE), ab 00:00 Uhr Ortszeit am Stichtag; liefert der Server es nicht, das Datum im Mail-Kopf. Ohne lesbares Datum wird nicht gesendet. Gesucht wird ab dem späteren von Stichtag und Suchfenster (rund 3 Monate).
- Einrichtungsbereich, Reiter „Firmen“: Die Liste nennt „sendet ab TT.MM.JJJJ“, „Bearbeiten“ zeigt dieselbe Auswahl. Wird der Stichtag nach vorn verlegt (früheres Datum), fragt BelegBot: „Rechnungen ab dem <Datum> können dann gesendet werden, auch wenn sie schon in DATEV sind. Fortfahren?“ Danach hat die Firma wieder „Probelauf offen“, bis der Probelauf bestätigt ist. Nach hinten (späteres Datum) ohne Rückfrage.
- Mails, die keiner Firma eindeutig zugeordnet sind, gelten erst ab dem spätesten Stichtag aller Firmen.
- Übersicht: Jede Firmenkachel trägt seit 0.9.0 eine Kurzzeile, z. B. „Ab 01.12.2026 · Eingang und Ausgang an DATEV“ (nur aktive Belegtypen; fehlt eine Zieladresse: „Ausgang: keine Adresse“), und den Link „Bearbeiten“ (siehe [Zwei Bereiche](#zwei-bereiche)). Die Probelauf-Vorschau beginnt mit „Gezeigt werden Rechnungen ab dem TT.MM.JJJJ. Rechnungen, die schon in DATEV sind, bitte abwählen.“
- Aktualisierung von 0.6.x oder älter: Firmen ohne Stichtag bekommen beim ersten Start das Datum ihres ersten gesendeten Belegs laut Versandprotokoll, sonst den Tag des ersten Starts von 0.7.0. Durch die Umstellung wird nichts rückwirkend gesendet.

## Zwei Bereiche

- **Übersicht**: ein Fenster ohne Menüs (Aussehen seit 0.5.0 nach den Designvorlagen). Oben die Kopfzeile mit „BelegBot“, dem Satz „Sendet Ihre Rechnungs-Mails automatisch an DATEV Unternehmen online.“, dem Umschalter Hell/Dunkel (Sonne/Mond, seit 0.6.0) und dem Knopf „Einstellungen“. Darunter ein großes Statusfeld für den Gesamtzustand, immer mit Symbol und Text, nie nur über die Farbe:
  - ✓ grün „Alles in Ordnung“, nur nach einem Abruf ohne offenen Fehler,
  - ◇ orange „Noch kein Abruf“ bzw. „Eine Firma wartet auf den Probelauf“,
  - ! rot „Der letzte Abruf ist abgebrochen“ bzw. „Abruf fehlgeschlagen“,
  - ○ grau „Noch nicht eingerichtet – bitte über „Einstellungen“ (Zahnrad oben rechts) einrichten.“, solange die Einrichtung offen ist (dann ohne Firmen und Zähler; „Jetzt senden“ gesperrt mit Erklärung).

  Im Statusfeld stehen der letzte Abruf und der nächste automatische Abruf: „nächster Abruf gegen …“ aus dem Takt im Infobereich, wenn BelegBot dort läuft, sonst aus dem Hintergrundlauf; ist beides aus, „Kein automatischer Abruf eingestellt“ (bei offenem Probelauf aller Firmen ohne diesen Teil; solange die Einstellungen offen sind, „automatischer Abruf pausiert, solange die Einstellungen offen sind“), rechts der Knopf „Jetzt senden“. Darunter „Ihre Firmen“ mit dem Monat und je Firma eine Kachel (Zweierraster; eine einzelne Firma über die volle Breite; bei vielen Firmen scrollt der Bereich): Name, Etikett „Aktiv“, „Probelauf offen“, „Fehler“ oder „Noch kein Abruf“, die Zahl der in diesem Monat übermittelten Belege („Belege diesen Monat an DATEV übermittelt“) und eine Zeile mit den Postfächern. Bei offenem Probelauf öffnet der Link „Probelauf jetzt starten“ den Probelauf dieser Firma (mit Kennwortabfrage, falls festgelegt). Darunter „Weitere Firma hinzufügen“, bei Bedarf der Hinweis „… bitte selbst in DATEV hochladen“ (siehe [Betrieb](#betrieb-infobereich-hintergrundlauf-und-rückläufer)) und unten „Über BelegBot (F1)“ und die Version. Bedienbar mit der Tastatur; alle Bedienelemente haben Namen für Bildschirmleser.
  Bei einem Fehler wird das Statusfeld rot: zuerst der Titel, darunter der Grund in Klartext, genau einmal; abgesetzt „Was tun?“ mit einem konkreten Schritt je Fehlerart (siehe [Wenn ein Abruf fehlschlägt](#wenn-ein-abruf-fehlschlägt)). Nach einem Abruf mit Fehler erscheint nie „Fertig. Es gab nichts Neues.“ Der Hauptknopf heißt dann „Erneut versuchen“. Technische Einzelheiten stehen nur im Protokoll und aufklappbar unter „Details anzeigen“, Mailadressen darin gekürzt. Der nächste vollständige Abruf löscht die Meldung wieder.
  **Farbschema** (Reiter „Betrieb“, Gruppe „Darstellung“): „Wie Windows“ (Vorgabe, folgt dem hellen oder dunklen Modus von Windows, auch beim Umschalten während BelegBot läuft), „Hell“ oder „Dunkel“. Der Wechsel gilt sofort für alle Fenster, ohne Neustart. Beide Schemata sind vollständig (Felder, Kästchen, Menüs, Tabellen, Meldungen) und erreichen mindestens 4,5:1 Kontrast für Text und 3:1 für Ränder und große Zahlen. Einstellungen ohne dieses Feld (bis 0.4.4) gelten als „Wie Windows“.
- **Einrichtungsbereich**: über den Knopf **„Einstellungen“** (Zahnrad, oben rechts in der Übersicht) oder das Tastenkürzel **Strg+Umschalt+E**. Vor abgeschlossener Einrichtung führen beide in den Assistenten. Das Kennwort ist freiwillig (Assistent, Schritt 2) und lässt sich im Reiter „Betrieb“ später festlegen, ändern oder entfernen; ohne Kennwort öffnen Knopf und Tastenkürzel die Einrichtung direkt. Seit 0.9.0 schützt ein gesetztes Kennwort nur noch Technisches: den Einrichtungsbereich mit Postfächern, Servern und Zugangsdaten, „Firma löschen“, Betriebs- und Programmeinstellungen und die Ausnahmeliste, dazu „Weitere Firma hinzufügen“ (legt auch ein Postfach an). Die Firmenangaben (Stichtag, Zieladressen, Vorlagen, E-Rechnungspostfach, seit 0.12.0 auch die eigenen Stichwörter) gehören dem Unternehmer: „Bearbeiten“ auf der Firmenkachel öffnet den Firmendialog direkt, ohne Kennwort. Gespeicherte Adressen stehen dort als „✓ Gespeichert: a1b2c3d4-…001@…“ (gekürzt) mit „Ändern“; erst „Ändern“ zeigt ein leeres Feld. Gehört eine gespeicherte Zieladresse nicht zur Domain `uploadmail.datev.de`, nennt die Kachel einen Hinweis. Gespeichert wird nur ein Hash mit Salz (PBKDF2-SHA256), nie das Kennwort selbst. Einen Generalschlüssel gibt es nicht.

### Wenn ein Abruf fehlschlägt

BelegBot ist ein kostenloses Werkzeug ohne Support. Deshalb nennt das rote Feld unter „Was tun?“ zu jedem Fehler den nächsten Schritt selbst:

| Grund im roten Feld | Was tun? |
|---|---|
| „Keine Verbindung zum Postfach-Server. Häufig sperrt das Netzwerk den Zugang (z. B. Gäste-WLAN, Firmen-Firewall oder VPN). Ihre Einstellungen wurden nicht verändert.“ | „Nichts tun – BelegBot versucht es um HH:MM Uhr von selbst noch einmal. Klappt es dann nicht: später oder in einem anderen Netz „Erneut versuchen“ wählen.“ (nach 5 Minuten, einmal; ist dieser Versuch vorbei, nur noch „Später oder in einem anderen Netz …“) |
| „Keine Internetverbindung oder Server nicht gefunden.“ | Internetverbindung prüfen, dann „Erneut versuchen“. Auch hier ein neuer Versuch nach 5 Minuten. |
| „Anmeldung abgelehnt …“ oder „kein Kennwort gespeichert“ | „Einstellungen“ → Reiter „Postfächer“ → Postfach bearbeiten, Passwort (oft ein App-Passwort) neu eintragen, „Verbindung testen“. |
| „Der IMAP-Zugriff ist … nicht freigeschaltet“ | Im Webmailer des Anbieters IMAP einschalten, dann „Erneut versuchen“. Seit 0.10.0 steht beim Fehler ein „💡 Tipp für <Anbieter>: …“ mit dem Weg und der Hilfeseite des Anbieters. |
| Zertifikat, Port/Verschlüsselung, Zeitüberschreitung im Test, Serverfehler | „Einstellungen“ → „Postfächer“ → „Verbindung testen“; dort steht, was nicht passt. Nur dieser Test nennt Serveradresse, Port und Verschlüsselung, weil sich dort die Einstellungen gerade ändern. |
| Zieladresse fehlt | „Einstellungen“ → „Firmen“: fehlende Zieladresse eintragen. |
| Rechnung keiner Firma eindeutig zugeordnet | „Einstellungen“ → Probelauf: dort die Firma zuordnen. |
| DATEV hat einen Beleg abgewiesen / Beleg nicht aufbereitet | Beleg selbst in DATEV Unternehmen online hochladen; die Original-Mail bleibt im Postfach. |
| Der letzte Abruf ist abgebrochen | „Erneut versuchen“; bricht er wieder ab, BelegBot beenden und neu starten. Einzelheiten unter „Details anzeigen“ und im Protokoll. |

Der automatische neue Versuch kommt nur bei Netzfehlern, nur im laufenden Programm (Fenster oder Infobereich) und genau einmal; scheitert er, gilt wieder der normale Takt. Er löst keine zusätzliche Benachrichtigung aus. Ein eigener Klick auf „Erneut versuchen“ ersetzt ihn.

### Kennwort vergessen

Das Kennwort lässt sich nicht wiederherstellen, nur löschen. Dazu im Programmordner eine Eingabeaufforderung öffnen und

```
BelegBot.exe --einrichtung-kennwort-zuruecksetzen
```

ausführen. Alle Einstellungen, Postfächer und Zieladressen bleiben erhalten; beim nächsten Start fragt der Assistent (Schritt 2) erneut, ob die Einrichtung mit Kennwort geschützt werden soll. Das geht nur am Rechner selbst und mit dem Windows-Konto, unter dem BelegBot eingerichtet ist (die Einstellungen liegen in dessen Benutzerprofil).

## Firmen

Oberste Ebene ist die Firma (Vorgabe: eine Firma „Firma 1“). Jede Firma hat eigene Zieladressen je Belegtyp, eine eigene Vorlagenauswahl und optional ein eigenes E-Rechnungspostfach. Ein Postfach gehört fest zu einer Firma oder wird von mehreren Firmen gemeinsam genutzt. Bei gemeinsamen Postfächern ordnet BelegBot eine Mail in dieser Reihenfolge zu:

1. gemerkte Antwort für genau diese Mail,
2. Firmenregel im Suchprofil (Wörter in Betreff oder Mailtext, z. B. Firmenname oder Kundennummer),
3. Empfängeradresse bzw. Alias (je Postfach einstellbar),
4. gemerkte Antwort für den Absender,
5. feste Firma des Postfachs, oder die einzige Firma.

### Weitere Firma hinzufügen

Der Knopf „Weitere Firma hinzufügen“ in der Übersicht unter den Firmen (mit Kennwortabfrage, falls festgelegt) oder „Firma hinzufügen …“ im Reiter „Firmen“ der Einrichtung startet einen kurzen Assistenten nur für die neue Firma. Er nutzt dieselben Seiten und Prüfungen wie der Haupt-Assistent:

1. Name der Firma,
2. Postfach: neu einrichten (automatische Erkennung, Verbindungstest) oder ein vorhandenes Postfach mitbenutzen, dann mit einer eigenen Empfängeradresse für die neue Firma. Alle anderen Mails des Postfachs bleiben bei ihrer bisherigen Firma. Ein schon eingerichtetes Postfach wird nicht ein zweites Mal angelegt.
3. Zieladressen aus DATEV Unternehmen online (Rechnungseingang Pflicht),
4. Vorlagen,
5. Probelauf nur für diese Firma (mit Ausnahmeliste und Hinweis wie im Haupt-Assistenten),
6. Zusammenfassung.

Bis zum bestätigten Probelauf bleibt alles im Speicher; Abbrechen legt nichts an, auch keine Zugangsdaten. Eine Firma sendet erst nach einem bestätigten Probelauf. Bis dahin zeigt die Übersicht für sie das Etikett „Probelauf offen“ mit dem Link „Probelauf jetzt starten“, und der Hintergrundlauf hält ihre Belege zurück.

Ist die Zuordnung nicht eindeutig, wird **nicht gesendet**: Die Mail erscheint im Probelauf mit „Firma zuordnen …“ (nur für solche Zeilen bedienbar, bei nur einer Firma nicht zu sehen); die Antwort wird gemerkt (für diese Mail oder für alle Mails des Absenders). Der Schutz vor Doppelversand gilt über alle Firmen hinweg.

Beim ersten Start von 0.3.0 werden die Einstellungen aus 0.2.0 verlustfrei in „Firma 1“ übernommen. Vorher legt BelegBot eine Sicherung der alten Datei an (`config.vor-0.3.0-<Zeitstempel>.json` im selben Ordner).

## Betrieb: Infobereich, Hintergrundlauf und Rückläufer

**Infobereich (seit 0.6.0).** Mit „Im Infobereich (unten rechts) weiterlaufen“ (Reiter „Betrieb“; im Assistenten, Schritt 8, seit 0.10.0 „Im Infobereich weiterlaufen, mit Windows starten“; Vorgabe an) läuft BelegBot nach dem Schließen des Fensters als Symbol neben der Uhr weiter. Beim ersten Mal erscheint einmal die Benachrichtigung „BelegBot läuft im Infobereich weiter. Rechtsklick auf das Symbol für weitere Möglichkeiten.“ Ist die Einstellung aus, beendet Schließen das Programm wie bisher. Seit 0.8.0 schickt auch der Minimieren-Strich das Fenster in den Infobereich, wenn er eingeschaltet ist; sonst wird normal minimiert.

**Einstellungen schließen sich nach 15 Minuten ohne Eingabe (seit 0.8.0).** Solange die Einstellungen offen sind, ruht der Takt (sonst könnte ein Abruf mitten in eine Änderung fallen). Damit er nicht die ganze Nacht ruht, schließt sich das Fenster nach 15 Minuten ohne Tastatur-, Maus- oder Radeingabe selbst; nicht gespeicherte Eingaben werden verworfen (Eintrag im Protokoll). Läuft gerade ein Abruf oder ist ein Dialog offen, wartet es weitere 15 Minuten.

- Das Symbol trägt einen Statuspunkt: grün = alles in Ordnung, orange = Probelauf offen oder Hinweis (z. B. E-Rechnungen zum Selbsthochladen), rot = Fehler, grau = nicht eingerichtet. Tooltip und Menü nennen den Status in Worten, z. B. „BelegBot – Alles in Ordnung · letzter Abruf 09:05 Uhr · nächster Abruf gegen 09:35 Uhr“.
- Rechtsklick-Menü: „Übersicht öffnen“ (auch Doppel- oder Linksklick), „Jetzt senden“, „Einstellungen …“, „Beenden“. „Beenden“ beendet nur das Programm im Infobereich; ein eingeschalteter Hintergrundlauf (Windows-Aufgabe) läuft weiter.
- „Abruf tagsüber alle 15 / 30 / 60 Minuten“ (Vorgabe 30): solange BelegBot im Infobereich läuft, ruft es in diesem Takt ab wie „Jetzt senden“, ohne Fenster. Kein Takt-Abruf, solange der Einrichtungsbereich, der Assistent oder ein anderes Dialogfenster offen ist (Statusfeld und Tooltip zeigen dann „Abruf pausiert“), vor dem ersten bestätigten Probelauf und nicht für Postfächer einer Firma mit offenem Probelauf. Probelauf-Sperre, Ausnahmeliste, Dublettenschutz und DKIM-Prüfung gelten für jeden Abruf.
- Benachrichtigung bei jedem neuen Fehler; bei gesendeten Belegen nur, wenn „Bei gesendeten Belegen benachrichtigen“ eingeschaltet ist (Vorgabe aus).
- „Mit Windows starten“ (nur sichtbar, wenn der Infobereich eingeschaltet ist; Vorgabe an): Eintrag „BelegBot“ unter `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` mit `BelegBot.exe --tray`, nur für den aktuellen Benutzer, keine Administratorrechte. Beim Anmelden erscheint nur das Symbol, kein Fenster. Aus (oder Infobereich aus) entfernt den Eintrag. Nach einer Aktualisierung von 0.5.x oder älter (Einstellungen ohne dieses Feld) trägt BelegBot sich nicht still ein, sondern fragt beim ersten Start einmal: „BelegBot kann mit Windows starten und unten rechts im Infobereich weiterlaufen. So werden neue Rechnungen tagsüber zeitnah weitergeleitet.“ („Ja, mit Windows starten“ / „Nein“); die Antwort wird gespeichert. Wer 0.6.0 schon gestartet hat (Eintrag vorhanden), wird nicht gefragt. Die EXE gleicht den Eintrag bei jedem Start ab (z. B. nach dem Verschieben des Ordners). Mit gesetztem `BELEGBOT_HOME` (Tests, portabler Betrieb) schreibt BelegBot nie in die Registrierung, sondern in `autostart.json` im Datenordner; seit 0.10.0 auch die Hintergrund-Aufgabe in `aufgabe.json` statt in die Windows-Aufgabenplanung, und Kennwörter und Zieladressen liegen in einem eigenen Namensraum des Anmeldeinformationsspeichers („BelegBot-test-<Kennung des Datenordners>“).
- Ein zweiter Start (z. B. Doppelklick auf die EXE), während BelegBot läuft, öffnet die Übersicht des laufenden Programms statt eines zweiten.

**Hintergrundlauf.** Im Einrichtungsbereich (Reiter „Betrieb“, im Assistenten Schritt 8 als Zusatzoption) lässt sich zusätzlich ein Hintergrundlauf über die Windows-Aufgabenplanung ein- und ausschalten (Aufgabe „BelegBot Abruf“, alle 1–23 Stunden, nur für den angemeldeten Benutzer, ohne Administratorrechte). Er ruft `BelegBot.exe --run --hintergrund` auf, auch wenn BelegBot nicht im Infobereich läuft, und bleibt so der zuverlässige Rückfall; der Probelauf muss vorher einmal bestätigt sein. Seit 0.18.0 merkt sich BelegBot die Einstellung: Fehlt die Aufgabe, zum Beispiel nach einer Neuinstallation, richtet es sie beim nächsten Start wieder ein. Dauerhaft ausschalten lässt sie sich deshalb nur in BelegBot, nicht in der Aufgabenplanung. Eine Windows-Benachrichtigung erscheint nur bei einem neuen Fehler.

**Nie zwei Abrufe gleichzeitig.** Takt im Infobereich, „Jetzt senden“, Einrichtungsbereich und Hintergrundlauf teilen sich eine Sperre (`lauf.lock` im Datenordner, mit Prozess-ID, Zeitstempel und Auslöser). Wer sie nicht bekommt, überspringt diesen Lauf still mit einem Eintrag im Protokoll, statt zu warten. Verwaiste Sperren (Prozess beendet oder 30 Minuten ohne Lebenszeichen) werden aufgeräumt. Der Dublettenschutz bleibt die letzte Sicherung.

**Bitte manuell in DATEV hochladen.** Rechnungen, die BelegBot nicht selbst senden kann (z. B. reine E-Rechnungen als XML-Datei), stehen im Reiter „Protokoll“ als Tabelle (Datum, Absender, Betreff, Grund). Mit „Erledigt“ verschwinden markierte Einträge dauerhaft. In der Übersicht erscheint nur dann ein oranges Feld „N E-Rechnungen bitte selbst in DATEV hochladen“ mit „Anzeigen“ (nur lesen, ohne Kennwort), wenn mindestens ein Eintrag vorliegt.

Rückläufer von DATEV (z. B. „sender address not authorized“ oder „keinen gültigen Anhang“) erkennt BelegBot im Postfach und zeigt die betroffene Firma rot, mit Grund, bis der Rückläufer im Einrichtungsbereich als erledigt markiert ist. Die Erkennungsmuster sind als „ungeprüft“ gekennzeichnet, solange keine echte Rückmeldung von DATEV vorliegt.

## Installation und Updates

**Installer (seit 0.14.0).** `BelegBot-Setup-<Version>.exe` installiert BelegBot nur für den angemeldeten Benutzer nach `%LOCALAPPDATA%\Programs\BelegBot`, ohne Administratorrechte, mit Eintrag im Startmenü und auf Wunsch einem Symbol auf dem Desktop (seit 0.18.0 bei einer Neuinstallation vorausgewählt). Einstellungen und Kennwörter liegen an anderer Stelle und bleiben beim Update erhalten. Die Deinstallation fragt, ob Einstellungen und Versandprotokoll bleiben sollen (Vorgabe: ja). Bei „Nein“ löscht sie seit 0.15.2 auch alle Kennwörter und Zieladressen von BelegBot aus der Windows-Anmeldeinformationsverwaltung. Eine stille Deinstallation löscht nichts davon. Der Installer ist noch nicht signiert; Windows kann deshalb vor dem ersten Start warnen.

**Reparieren (seit 0.18.0).** Startet BelegBot nicht mehr, denselben Installer noch einmal ausführen. Er erkennt die vorhandene Installation und bietet „Reparieren“ an, bei einer neueren Version „Aktualisieren“. Die Programmdateien werden erneuert; Einstellungen, Kennwörter und Versandprotokoll bleiben. Eine ältere Version über einer neueren installiert er nur nach Rückfrage. Läuft BelegBot noch oder sendet es gerade, bittet der Installer, es zuerst zu beenden.

**Update-Hinweis (seit 0.14.0).** Eingerichtet ist die Suche seit 0.19.1. BelegBot sieht einmal am Tag nach, ob es eine neue Version gibt, nie während eines Abrufs oder Versands. Gibt es eine, steht oben in der Übersicht „Version X ist verfügbar“ mit „Herunterladen und installieren“ und „Später“; auch das Menü im Infobereich zeigt es. „Später“ blendet den Hinweis bis zur nächsten neuen Version aus. Klappt die Suche nicht, steht das nur im Protokoll.

- Installiert wird nie von selbst: BelegBot lädt den Installer erst auf Klick, seit 0.20.2 nach einem erneuten Blick auf die neueste Version, prüft Größe und Prüfsumme (SHA-256) und fragt dann „BelegBot wird beendet und die neue Version installiert. Fortfahren?“. Passt die Prüfsumme nicht, wird die Datei gelöscht und nicht gestartet. Nach dem Update startet BelegBot wieder so, wie es vorher lief.
- Abschalten: Einstellungen → Reiter „Betrieb“ → „Einmal am Tag nach Updates suchen“. „Jetzt nach Updates suchen“ daneben sucht sofort.
- Seit 0.18.0 nimmt BelegBot ein Update nur an, wenn es mit einem fest eingebauten Schlüssel des Herausgebers unterschrieben ist. Wer nur die Veröffentlichungsseite übernimmt, kann damit kein fremdes Programm als Update verteilen, aber echte Updates zurückhalten. Die erste Installation von Hand schützt diese Unterschrift nicht.

**Was ist neu? (seit 0.19.0).** Unter „Über BelegBot“ zeigt „Was ist neu?“ die Neuerungen je Version, ohne Internet. Nach einem Update steht einmal oben in der Übersicht „BelegBot wurde auf Version … aktualisiert.“ mit „Was ist neu?“ und „Schließen“; ein Klick auf eines von beiden blendet den Hinweis dauerhaft aus. Ein Fehler oder ein wartendes Update geht vor. Bei einer neuen Einrichtung, einer Reparatur oder einer älteren Version erscheint er nicht. Die Texte stehen in `belegbot/data/neuerungen.json`, dieselbe Datei kann die Webseite lesen.

**Microsoft Store (seit 0.20.0 vorbereitet, noch nicht im Store).** Dasselbe Programm erkennt, ob es als Paket aus dem Store läuft. Dann gilt: Updates kommen über den Store, BelegBot sucht nicht selbst und lädt keinen Installer. „Mit Windows starten“ läuft über die Startaufgabe des Pakets statt über die Registrierung; Windows hat dafür zusätzlich einen eigenen Schalter unter „Apps“, „Autostart“. Den Hintergrundlauf über die Windows-Aufgabenplanung gibt es dort nicht, der Abruf im Infobereich bleibt. Ist die Installer-Fassung noch installiert, startet die Store-Fassung nicht, damit nichts doppelt gesendet wird. In der Installer-Fassung ändert sich nichts. Stand der Prüfung und offene Punkte: [docs/STORE.md](STORE.md).

**Umstieg von einem kopierten Programmordner.** BelegBot zuerst beenden (Rechtsklick auf das Symbol unten rechts, „Beenden“), dann installieren und den alten Ordner löschen. „Mit Windows starten“ zeigt danach auf den neuen Ort. Ist der Hintergrundlauf eingeschaltet, bitte in den Einstellungen im Reiter „Betrieb“ einmal neu übernehmen, sonst ruft die Windows-Aufgabe weiter den alten Ordner auf.

## Voraussetzungen

- Windows 10/11 mit Microsoft Edge
- DATEV Unternehmen online mit eingerichtetem Upload Mail und bestätigter Absenderadresse

## So arbeitet BelegBot

1. Postfach anlegen: Mailadresse eingeben, die Server werden für bekannte Anbieter vorbelegt: Gmail, GMX, WEB.DE, T-Online, iCloud, Yahoo, Posteo, Mailbox.org, freenet, Strato, IONOS (Serverdaten seit 0.10.0 nach den offiziellen Hilfeseiten geprüft). Für eigene Domains gibt es den Knopf „Eigene Domain online suchen“ (Thunderbird-Datenbank, übermittelt nur die Domain). „Verbindung testen“ prüft Lesen und Senden, ohne eine Mail zu schicken; scheitert die Anmeldung, erscheint ein „💡 Tipp für <Anbieter>: …“ mit Link zur Hilfeseite des Anbieters (seit 0.10.0).
   - **ALL-INKL** (seit 0.10.0): unter „Server von Hand eintragen …“ den Anbieter „ALL-INKL“ wählen und nur den KAS-Login eintragen (steht im KAS-Kundenbereich); Server `<KAS-Login>.kasserver.com`, IMAP 993 SSL, SMTP 465 SSL (Ausweich 587 STARTTLS). Ihr Webhosting-Paket muss IMAP unterstützen (einige ältere Pakete nicht).
   - **Outlook.com, Hotmail, Live und Microsoft 365 werden nicht unterstützt** (seit 0.10.0): Microsoft erlaubt Programmen wie BelegBot keine Anmeldung mit Passwort mehr. BelegBot versucht keine Anmeldung und zeigt: „Outlook.com und Microsoft 365 erlauben Programmen wie BelegBot keine Anmeldung mit Passwort mehr. Bitte lassen Sie die Rechnungs-Mails an ein anderes Postfach weiterleiten (z. B. GMX, WEB.DE, Ihr Webhosting-Postfach).“ Eine vorhandene Einstellung mit Outlook lädt weiter und zeigt denselben Hinweis.
2. Firma einrichten: je Belegtyp die Zieladresse aus DATEV (Upload Mail, Zieladressen für Belegtypen) eintragen. Vorgabe ist „Rechnungseingang“.
3. Rechnungsabsender erkennen, in drei Ebenen:
   - Vorlagen: eine mitgelieferte Bibliothek bekannter Rechnungsabsender (`belegbot/data/vorlagen.json`, Absender-Domain und Betreffwörter). Je Postfach an- oder abwählbar, Vorgabe: alle an. Werte ohne Quelle sind als „ungeprüft“ gekennzeichnet.
   - Angelernte Absender (Suchprofile mit Absender, Betreff, Ausschlusswörtern): Seit 0.16.0 stehen sie in den Einstellungen im Reiter „Absender“, sortiert nach Firma, auch die im Probelauf angelernten. „Absender hinzufügen …“ nimmt eine Mailadresse oder Domain, ohne auf die erste Mail zu warten; `datev.de` und eigene Zieladressen sind gesperrt, die Echtheitsprüfung gilt weiter. „Entfernen“ fragt vorher nach. Anlernen geht auch über die „Absender-Übersicht“: Sie zeigt die Absender des Postfachs nach Domain, bei Mail-Anbietern nach Adresse (nur Kopfzeilen, Vorgabe 90 Tage), und hebt Rechnungsähnliches hervor. „Profil testen“ zeigt die Treffer eines Profils im Zeitraum.
   - **Adresse oder Domain (seit 0.17.0):** Eine Firmen-Domain wie `lieferant.example` gilt für alle Adressen dieser Firma; beim Anlernen lässt sich stattdessen „Nur diese Adresse“ wählen. Bei Mail-Anbietern wie GMX, WEB.DE, Gmail oder T-Online geht nur die volle Mailadresse. Dort kann jeder ein Postfach anlegen, und die Signatur des Anbieters belegt nur, dass die Mail über ihn verschickt wurde, nicht von wem. Ein Eintrag für die ganze Domain ließe also auch Rechnungen von Fremden durch. Ältere Einträge dieser Art bleiben stehen, führen aber nur zu Vorschlägen; der Reiter „Absender“ nennt sie und bietet „Auf Adresse ändern …“ an. „Nie senden“ sperrt bei Mail-Anbietern ebenfalls nur die eine Adresse.
   - **Eigene Firmen-Domain (seit 0.19.3):** Gehört die Domain zu einem Ihrer eingerichteten Postfächer, egal bei welcher Firma, warnt BelegBot: „Das ist Ihre eigene Firmen-Domain. Damit sind alle Kolleginnen und Kollegen als Absender freigegeben. Leitet jemand eine private Rechnung weiter, kann sie automatisch an DATEV gehen.“ Vorausgewählt ist „Nur diese Adresse“; die ganze Domain gilt erst, wenn Sie das ausdrücklich wählen. Das gilt auch für Unterdomains, auf jedem Weg, auf dem Sie einen Absender festlegen. Ältere Einträge senden unverändert weiter; der Reiter „Absender“ zeigt dort denselben Hinweis und „Auf Adresse ändern …“.
   - Auffangnetz „Vorschläge“: rechnungsähnliche Mails ohne Profiltreffer werden nie automatisch gesendet, sondern nur im Probelauf vorgeschlagen (unter „Dieser Absender“: „Als Rechnungsabsender anlernen“ oder „Nie senden“).
   - **DATEV-Sperre (seit 0.9.0, fest):** Mails, deren Absender (From, Reply-To, Return-Path, Sender) oder DKIM-Domain `datev.de` oder eine Subdomain ist, und Mails an oder von einer eigenen Zieladresse werden nie gesendet, nie vorgeschlagen und nie angelernt. Sonst ginge jede Upload-Bestätigung von DATEV Unternehmen online wieder an DATEV (Schleife). Im Probelauf erscheinen sie grau als „DATEV-Mitteilung“. Weder Profile noch „Immer senden“/„Anlernen“ noch die Ausnahmeliste heben das auf; der Versuch endet mit der Meldung „Mitteilungen von DATEV und Mails an oder von Ihren DATEV-Upload-Adressen sendet BelegBot nie, sonst würde jede Bestätigung von DATEV wieder an DATEV gehen (Schleife). Das lässt sich nicht abschalten.“
   **Echtheitsprüfung (DKIM, seit 0.11.2 durch BelegBot selbst).** Automatisch gesendet wird ein Profiltreffer nur, wenn die Mail eine gültige digitale Signatur der Absender-Domain trägt. BelegBot prüft sie auf diesem PC und fragt dafür im DNS den öffentlichen Schlüssel des Absenders ab (`<Selektor>._domainkey.<Domain>`, sonst nichts). Was der Mailanbieter in `Authentication-Results` schreibt, zählt nicht mehr, weil ein Absender es fälschen könnte. Die Signatur muss von der Absender-Domain, einer Ober- oder Unterdomain stammen (oder von einer Domain, die das Profil nennt) und die ganze Mail samt Absender und Betreff abdecken. Die Absenderadresse muss außerdem zu einer im Profil genannten Domain oder vollen Adresse gehören; Profile ohne Absender oder nur mit freiem Text (z. B. „Shop“) führen nur zu Vorschlägen.
   **Alles andere ist ein Vorschlag:** Mails ohne oder mit ungültiger Signatur, Profile mit abgeschalteter Prüfung, und auch echte Mails, wenn das DNS nicht antwortet, die Signatur abgelaufen ist oder der Absender seinen Schlüssel inzwischen gewechselt hat (kommt bei älteren Mails vor). Weitergeleitete Mails verlieren ihre Signatur oft ebenfalls. Vorschläge lassen sich im Probelauf einzeln anhaken und senden; bei nicht bestätigtem Absender fragt BelegBot je Beleg einmal: „Dieser Absender ist nicht bestätigt. Trotzdem an DATEV senden?“ Die Freigabe steht im Protokoll. Rechnungsähnliche Mails ohne Profil (Auffangnetz) haben noch kein PDF; dort zuerst „Als Rechnungsabsender anlernen“ und erneut abrufen.
4. Probelauf: BelegBot zeigt jeden gefundenen Beleg einzeln mit Häkchen und PDF-Vorschau. Gesendet wird nur, was angehakt ist. Der erste Lauf ist immer ein Probelauf. Was in der Vorschau zu sehen war und beim Senden (oder bei „Ohne Senden bestätigen“) nicht gesendet wird, kommt als einzelner Beleg auf die Ausnahmeliste („im Probelauf nicht gesendet“) und wird später nicht nachgeschickt; vorher nennt ein Hinweis die Anzahl („Fortfahren“ oder „Zurück zur Vorschau“). Der Absender bleibt angelernt, neue Mails von ihm werden normal gesendet. Wer einen solchen Beleg doch senden möchte, entfernt ihn unter Einrichtung → Ausnahmen; der nächste Lauf sendet ihn dann. Seit 0.10.0 heißt der Hauptknopf ohne Haken in jedem Aufruf (Assistent, Weitere Firma, Einstellungen) „Ohne Senden bestätigen“ und ist aktiv; auch dann werden die nicht gesendeten Belege eingetragen. Gibt es nichts zu senden, heißt der Knopf „Fertig“, und ein Satz sagt, warum: bei einer neuen Einrichtung „Noch keine Rechnungen gefunden – das ist bei einer neuen Einrichtung normal.“, später zum Beispiel „Keine neuen Rechnungen. Alles Gefundene ist schon gesendet, ausgenommen oder nur ein Vorschlag.“ (seit 0.17.0). Im Assistenten bleibt „Weiter“ danach frei; DATEV-Zeilen sperren „Vorschau“, „Anlernen“, „Nicht senden“, „Nie senden“ und „Von der Ausnahmeliste nehmen“ sichtbar. Wird die Vorschau nur geschlossen, wird nichts eingetragen. Kontextmenü-Einträge, die in der markierten Zeile nichts bewirken würden, sind gesperrt. Seit 0.9.0 ist die Statusspalte kurz („Neu“, „Vorschlag“, „Ausnahme“, „Gesendet“, „DATEV-Mitteilung“, „Fehler“ …); die lange Erklärung steht im Tooltip und für die markierte Zeile unter der Tabelle. Für Zeilen „Ausnahme“ nimmt „Von der Ausnahmeliste nehmen“ den Eintrag (Beleg, Mail oder Absender) von der Liste; der nächste Abruf prüft die Mail wieder. Vor dem ersten Öffnen einer PDF, die unverändert aus einer Mail stammt, fragt BelegBot seit 0.11.1 nach: „Diese PDF stammt aus einer E-Mail. Öffnen Sie sie nur, wenn Sie dem Absender vertrauen.“ (einmal je Programmlauf, mit „Nicht mehr anzeigen“ dauerhaft aus). Seit 0.16.0 sind die Knöpfe geteilt: „Dieses Dokument“ (Vorschau, „Nicht senden“, Dokumentart, von der Ausnahmeliste nehmen) und „Dieser Absender“ (anlernen, „Nie senden“). „Nicht senden“ setzt nur das Dokument auf die Ausnahmeliste; „Nie senden“ gilt für Vorschläge ohne Dokument und sperrt den Absender. Die Spalte „Datei / Anhang“ zeigt den Namen aus der Mail („Mailtext“, wenn die Rechnung im Text steht), der Name beim Senden steht im Tooltip. Seit 0.17.0 ist beim Öffnen die erste Zeile markiert, gesperrte Knöpfe nennen ihren Grund im Tooltip, und Erklärungen sowie die Liste „bitte manuell hochladen“ stehen hinter „Hinweise anzeigen“.

Je PDF geht eine eigene Mail mit genau einem Anhang an die Zieladresse; Absender ist das Postfach selbst. Betreff und Dateiname sind sprechend (z. B. `Apple_2026-12-03.pdf`). Alte Office-Formate landen in der Liste „bitte manuell hochladen“.

### Was gesendet wird: nur Rechnungen

Seit 0.12.0 liest BelegBot den Text jedes PDF-Anhangs (die ersten drei Seiten, auf diesem PC) und ordnet ihn ein. Der Dateiname ist nur ein Zusatzsignal.

| Einordnung | Beispiele | Was geschieht |
|---|---|---|
| Rechnung | Rechnung, Gutschrift, Rechnungskorrektur, Quittung, Invoice, Receipt; ZUGFeRD-/Factur-X-PDF | wird gesendet, wenn auch die Echtheitsprüfung bestanden ist |
| Keine Rechnung | Auftrags- und Bestellbestätigung, Angebot, Kostenvoranschlag, Lieferschein, Vertrag (auch Mietvertrag), AGB, Widerruf, Datenschutz, Leistungsbeschreibung, Preisliste, Datenblatt, Newsletter; seit 0.15.1 auch Mahnung, Zahlungserinnerung, Zahlungsavis, Kontoauszug; seit 0.15.3 auch Nachweise und Versandpapiere (siehe unten) | „Beigabe“, grau im Probelauf mit Grund, wird nicht gesendet |
| Unklar | Scan ohne Text, Schreiben ohne eindeutigen Titel, Rechnungskopie in einer Mahnungs-Mail | Vorschlag; gesendet erst nach Haken und Rückfrage im Probelauf |

Liegt einer Mail eine eindeutige Rechnung bei, gelten lesbare Anhänge ganz ohne Rechnungsangaben als Beigabe. Mehrere Rechnungen in einer Mail werden einzeln gesendet. Steht die Rechnung im Mailtext, gilt dieselbe Einordnung; eine Bestellbestätigung im Mailtext wird nicht gesendet. Die Einordnung kann sich irren; bitte sehen Sie Vorschläge und Beigaben im Probelauf durch.

**Mahnungen (seit 0.15.1).** Eine Mahnung ist keine Rechnung und wird nie automatisch gesendet, in keiner der 14 Sprachen. BelegBot erkennt sie am Titel („2. Mahnung“, „Zahlungserinnerung“, „Payment Reminder“) oder an Sätzen wie „Die Rechnung ist seit 14 Tagen überfällig“. Übliche Zahlungsbedingungen auf Rechnungen („zahlbar bis“, „fällig am“, „Bei Verzug berechnen wir Mahngebühren“) zählen nicht dazu. Liegt einer Mahnungs-Mail eine Rechnung bei, wird diese nur vorgeschlagen („Rechnungskopie zu einer Mahnung – evtl. schon in DATEV“): Meist ist sie schon gebucht, und BelegBot kann das nicht prüfen. Wer Mahnungen als Vorschlag sehen möchte, trägt „Mahnung“ unter „Nur vorschlagen“ ein; das gilt dann für alle Mahnungen, auch für fremdsprachige.

**Nachweise und Versandpapiere (seit 0.15.3).** Diese Belege werden nie automatisch gesendet: Leistungs-, Stunden-, Arbeits-, Arbeitszeit- und Tätigkeitsnachweis, Stundenzettel, Stundenaufstellung, Stundenbericht, Tätigkeits-, Regie-, Bautages-, Montage- und Servicebericht, Rapport, Aufmaß, Abnahmeprotokoll, Packliste, Packzettel, Versandbestätigung, Versandmitteilung, Rücksendeschein, Retourenschein; auf Englisch Timesheet, Packing Slip, Packing List, Shipping Confirmation und Delivery Note. Eine Rechnung bleibt eine Rechnung, wenn sie einen solchen Nachweis nur erwähnt („laut Aufmaß vom …“) oder ab Seite 2 als Anlage enthält. Nennt ein Nachweis selbst eine Rechnungsnummer, kann er statt als Beigabe als Vorschlag erscheinen. Dasselbe gilt für eine Rechnung, deren Dateiname nur den Nachweis nennt („Stundenzettel_Dezember.pdf“).

**Sprachen.** BelegBot erkennt Rechnungen auf Deutsch und Englisch, seit 0.15.0 auch auf Französisch, Italienisch, Spanisch, Niederländisch, Polnisch, Portugiesisch, Dänisch, Schwedisch, Norwegisch, Tschechisch, Türkisch und Ungarisch. Es gelten dieselben Regeln: Der Titel auf Seite 1 entscheidet, Angaben wie Rechnungsnummer, Betrag und Steuer stützen ihn. Pro-forma- und Vorausrechnungen, Angebote, Auftragsbestätigungen und Lieferscheine werden in keiner dieser Sprachen automatisch gesendet. In den zwölf neuen Sprachen ist BelegBot vorsichtiger: Ohne Titel bleibt ein Dokument ein Vorschlag, und eine Rechnung im Mailtext wird nur mit Steuerangabe und ohne weiteren Anhang gesendet. Ausländische Rechnungen gehen wie inländische an DATEV Unternehmen online; die steuerliche Würdigung übernimmt die Buchhaltung.

**Eigene Stichwörter.** Zwei Listen ergänzen die feste Regel, jeweils für alle Firmen oder nur eine: „Nie senden“ und „Nur vorschlagen“ (z. B. „Mietvertrag“, wenn Verträge als Vorschlag erscheinen sollen). Gesucht wird im Dateinamen und im Titel des Dokuments. Eigene Listen gehen vor der festen Regel, „Nie senden“ geht vor „Nur vorschlagen“. Kein Eintrag führt dazu, dass etwas automatisch gesendet wird; DATEV-Sperre und Echtheitsprüfung gelten weiter. Pflege ohne Kennwort: „Bearbeiten“ auf der Firmenkachel, „Eigene Stichwörter …“; außerdem in den Einstellungen im Reiter „Ausnahmen“. Im Probelauf lernt der Knopf „Dokumentart“ (oder das Kontextmenü) ein Stichwort aus der markierten Zeile an; an einer Beigabe gibt es dort auch „Doch senden“ (einmalig) und „Dieses Stichwort nicht mehr ausschließen“ (künftig Vorschlag). Stichwörter, die bis 0.11 in der Konfigurationsdatei standen, erscheinen unter „Nie senden“.

E-Rechnungen im Anhang: ZUGFeRD-/Factur-X-PDFs werden erkannt (eingebettete XML, Profil aus den Metadaten; MINIMUM und BASIC WL gelten nicht als E-Rechnung) und unverändert, byte-gleich gesendet. Gleiche Rechnung heißt: Rechnungsnummer, Datum und Bruttobetrag stimmen überein. Das E-Rechnungspostfach ist für E-Rechnungen da, die nur als XML-Datei kommen (z. B. XRechnung): **Upload Mail nimmt solche Dateien nicht an.** Wer noch keines hat, kann sich bei DATEV [registrieren](https://e-rechnungsplattform.apps.datev.de/register); nötig sind ein DATEV-Konto und einmalig die Identifizierung des Unternehmers mit Ausweis, Registrierung und Empfang sind kostenfrei. Assistent und Firmendialog zeigen seit 0.15.3 denselben Hinweis. Je Firma lässt sich optional ein E-Rechnungspostfach eintragen (Vorgabe: aus; das Feld ist leer und zeigt nur einen grauen Platzhalter; Adresse nur in der Windows-Anmeldeinformationsverwaltung, gekürzt angezeigt). Beim Speichern prüft BelegBot die Adresse: gültige Form, nicht unter `uploadmail.datev.de`, nicht gleich einer Zieladresse für Belegtypen. „Test-XRechnung senden“ schickt eine selbst erzeugte Muster-XRechnung mit erfundenen Daten dorthin. Reine XML-Rechnungen gehen dann einzeln dorthin; liegt dieselbe Rechnung zusätzlich als PDF bei, wird das PDF nicht gesendet. Ohne E-Rechnungspostfach bleiben XML-Rechnungen in der Liste „bitte manuell hochladen“. Aus einer XML erzeugt BelegBot nie ein PDF. Ein eigener Prozess wertet die PDFs aus (seit 0.11.1, seit 0.12.0 jede PDF), höchstens 20 Sekunden lang und mit höchstens 20 MB entpackten Daten je Datenstrom; wird eine Grenze überschritten, stehen alle PDFs und XML-Rechnungen dieser Mail unter „bitte manuell hochladen“.

Verbindungen zu Mailservern prüfen das Serverzertifikat immer, über den Zertifikatsspeicher von Windows (Rückfall: mitgelieferte certifi-Liste). Es gibt keine Option, die Prüfung abzuschalten. Fehler werden im Klartext unterschieden: Zertifikat nicht vertrauenswürdig, Name passt nicht, Port oder Verschlüsselungsart falsch, Zeitüberschreitung.

Postfächer werden nur gelesen (keine Mail wird als gelesen markiert, verschoben oder gelöscht). Ein Versandprotokoll verhindert Doppelversand über alle Postfächer hinweg. „Nicht senden“ setzt einen Beleg auf die Ausnahmeliste.

Kennwörter und Zieladressen liegen nur in der Windows-Anmeldeinformationsverwaltung; Oberfläche und Protokoll zeigen Zieladressen gekürzt. Seit 0.9.0 schreibt auch ein Abruf aus dem Fenster oder dem Infobereich seine Zeilen ins Protokoll `%APPDATA%\BelegBot\belegbot.log` (Beginn, jede Zeile des Laufs, Ende mit Zahlen je Status; Mailadressen gekürzt); bis 0.8.1 taten das nur Kommandozeile und Hintergrundlauf.

## Kommandozeile

```
BelegBot.exe --version
BelegBot.exe --dry-run [--json]   Abrufen ohne Senden
BelegBot.exe --run [--json]       Abrufen und senden (erst nach bestätigtem Probelauf)
BelegBot.exe --list-accounts | --list-profiles
BelegBot.exe --run --hintergrund  wie --run, Windows-Benachrichtigung nur bei neuem Fehler
BelegBot.exe --einrichtung-kennwort-zuruecksetzen
BelegBot.exe --selbsttest-pdf     PDF-Erzeugung mit erfundenem Muster-Beleg prüfen (Exit 0 nur bei gültiger PDF)
BelegBot.exe --selbsttest-nachladen  präparierten Muster-Beleg gegen einen Zähl-Server auf 127.0.0.1 drucken (Exit 0 nur bei 0 Abrufen)
BelegBot.exe --selbsttest-dkim    Echtheitsprüfung mit eingebauten Muster-Mails prüfen, ohne DNS-Abfrage (Exit 0 nur, wenn echte bestehen und veränderte nicht)
BelegBot.exe --selbsttest-update  Update-Suche und Download gegen einen Muster-Server auf 127.0.0.1 prüfen (startet nie eine Installation)
BelegBot.exe --beenden            laufendes BelegBot beenden, für den Installer (Exit 10, wenn es weiterläuft, z. B. während eines Versands)
BelegBot.exe --deinstallieren-aufraeumen  löscht ohne Rückfrage alle Kennwörter und Zieladressen von BelegBot, für die Deinstallation (Exit 1, wenn etwas übrig bleibt)
```

Rückgabewerte bei `--run`: 0 alles gesendet, 1 Fehler oder Abweisung, 2 erster Lauf (Probelauf in der Oberfläche nötig), 3 ein anderer Abruf läuft gerade.

## Grenzen (ohne Gewähr)

- Ohne Gewähr und ohne Support.
- Der Nutzer ist für die Auswahl der gesendeten Mails verantwortlich.
- Original-Mails nicht löschen: Steht die Rechnung im Mailtext, ist die Mail selbst aufzubewahren (GoBD).
- Bekannte Lücke: Microsoft 365 / Exchange Online mit Pflicht zur Anmeldung per OAuth wird in Version 1 nicht unterstützt (nur IMAP/SMTP mit Kennwort oder App-Passwort).
- Nur Windows. Der Hintergrundlauf läuft nur, solange der Benutzer angemeldet ist.
- Die Erkennung von DATEV-Rückläufern beruht auf ungeprüften Mustern.

## Haftung

BelegBot ist kostenlos und wird ohne Gewähr bereitgestellt. Bitte prüfen Sie selbst, welche Belege an DATEV Unternehmen online übermittelt werden, und bewahren Sie die Original-E-Mails auf. BelegBot ersetzt keine Steuer- oder Rechtsberatung. Für Schäden durch unsachgemäße Nutzung, eine fehlerhafte eigene Einrichtung oder eigene Änderungen am Programm wird keine Haftung übernommen. Im Übrigen besteht eine Haftung nur im gesetzlich vorgeschriebenen Umfang, insbesondere bei Vorsatz und grober Fahrlässigkeit.

Der Hinweis erscheint auch im Dialog „Über BelegBot“ und wird bei der ersten Einrichtung einmal per Häkchen bestätigt.

## Sicherheit

Sicherheitslücken bitte nicht als öffentliches Issue melden, sondern vertraulich wie in [SECURITY.md](../SECURITY.md) beschrieben.

## Datenschutz

Die vollständige Datenschutzerklärung steht in [DATENSCHUTZ.md](../DATENSCHUTZ.md): alle Verbindungen, alle Speicherorte und wie lange Daten dort bleiben. BelegBot zeigt sie auch unter „Über BelegBot“ und im ersten Schritt des Assistenten an, ohne Internet. Kurz gefasst:

BelegBot läuft nur auf dem eigenen Rechner. Er liest die eingerichteten Postfächer und sendet Belege nur an die eingetragenen Zieladressen (DATEV Upload Mail bzw. E-Rechnungspostfach). Es gibt keinen eigenen Server, keine Telemetrie und keine Weitergabe an Dritte. Dazu kommen drei weitere Verbindungen:

- **Echtheitsprüfung** (seit 0.11.2): fragt beim eingestellten DNS-Server den Signaturschlüssel des Rechnungsabsenders ab; übermittelt werden nur dessen Domain und der Name des Schlüssels.
- **Suche nach Servereinstellungen** („Eigene Domain online suchen“, nur auf Klick): übermittelt nur die Domain.
- **Update-Suche** (seit 0.14.0): ruft höchstens einmal am Tag eine kleine Datei mit der neuesten Versionsnummer bei GitHub ab (`github.com/eyeCatcher77/belegbot-releases`). Das ist eine normale HTTPS-Anfrage mit der Programmkennung „BelegBot“, ohne Versionsnummer, Kennung des Rechners oder Angaben zu Ihnen; GitHub sieht wie bei jedem Aufruf Ihre IP-Adresse und den Zeitpunkt. Erst wenn Sie „Herunterladen und installieren“ wählen, ruft BelegBot diese Datei noch einmal ab und lädt den Installer der neuesten Version von dort. Abschalten: Einstellungen → Reiter „Betrieb“ → „Einmal am Tag nach Updates suchen“.

Kennwörter und Zieladressen liegen in der Windows-Anmeldeinformationsverwaltung; Einstellungen, Versandprotokoll und Zustand liegen als Dateien im Benutzerprofil (`%APPDATA%\BelegBot`) und enthalten keine Kennwörter.

Hinweis zu Anbieter-Portalen: Manche Rechnungen gibt es nur im Kundenportal eines Anbieters (z. B. Apple unter reportaproblem.apple.com). BelegBot meldet sich dort nicht an; solche Rechnungen bitte selbst herunterladen und hochladen.

## Warum es BelegBot gibt

Ich erlebe immer wieder, dass Unternehmerinnen und Unternehmer mit ihren Belegen allein gelassen werden: Rechnungen kommen per Mail, manche ohne PDF, und am Monatsende fehlt die Hälfte. BelegBot soll diese Arbeit abnehmen – kostenlos und ohne Abo.

Wenn BelegBot Ihnen hilft, freue ich mich über einen Kaffee. Die Spende ist freiwillig und schaltet nichts frei.

– Stefan

[Kaffee spendieren (PayPal)](https://www.paypal.com/paypalme/StefanDiller)

## Selbst bauen

Nötig sind Windows 10 oder 11, Python 3.12, Git und Microsoft Edge. In PowerShell:

```powershell
git clone https://github.com/eyeCatcher77/belegbot-releases.git
cd belegbot-releases
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install --require-hashes -r requirements-lock.txt
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\pyinstaller belegbot.spec --noconfirm
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\rauchtest.ps1
```

Das fertige Programm liegt danach in `dist\BelegBot`. Es ist nicht signiert. Wer es zusammen mit einem anderen BelegBot auf demselben Rechner ausprobiert, setzt vorher `BELEGBOT_HOME` auf einen eigenen Ordner; sonst nutzen beide dieselben Einstellungen. Ein selbst gebautes BelegBot nimmt weiter nur Updates an, die der Herausgeber unterschrieben hat.

## Bauen im Einzelnen

`.github/workflows/build.yml` baut bei einem Tag `v*` oder per Hand (workflow_dispatch) den PyInstaller-Ordner und lädt ihn als Artefakt hoch. Es wird nichts signiert und kein Release veröffentlicht. Wie der Quelltext und eine Version veröffentlicht werden, steht in [docs/VEROEFFENTLICHUNG.md](VEROEFFENTLICHUNG.md).

Lokal: `.venv\Scripts\pyinstaller belegbot.spec --noconfirm` baut nach `dist\BelegBot`. Läuft BelegBot noch aus diesem Ordner (auch im Infobereich), bricht der Bau gleich am Anfang mit „Abbruch vor dem Bauen: BelegBot läuft noch aus … Es wurde nichts gelöscht.“ ab, statt den Ordner halb gelöscht zurückzulassen. Dann BelegBot beenden oder mit `--distpath <anderer Ordner>` bauen.

Nach jedem Bau den Rauchtest ausführen: `.\scripts\rauchtest.ps1` (oder `-Exe build\dist-2h1\BelegBot\BelegBot.exe` für einen anderen Ordner). Er startet die gebaute EXE ohne Konsole wie die Aufgabenplanung, mit temporären Datenordnern und offscreen, mit `--version`, `--run --hintergrund` (leer und mit Muster-Einstellungen), `--tray`, ohne Argumente im dunklen Farbschema und mit `--selbsttest-pdf` (Fall „pdf“: ein erfundener Muster-Beleg geht durch Edge; erwartet Exit 0 und seit 0.11.1 die Protokollzeile „Selbsttest PDF-Auswertung im eigenen Prozess bestanden“, die erst nach einer gültigen PDF kommt) und seit 0.11.0 mit `--selbsttest-nachladen` (Fall „nachladen“: erwartet „Nachlade-Test bestanden: 0 Abrufe“) und seit 0.11.2 mit `--selbsttest-dkim` (Fall „dkim“: erwartet „Selbsttest DKIM bestanden“) und seit 0.14.0 mit `--selbsttest-update` (Fall „update“: erwartet „Selbsttest Update bestanden“, nur gegen 127.0.0.1, seit 0.18.0 auch mit falscher und fehlender Unterschrift) und seit 0.18.0 mit einer fehlenden Hintergrund-Aufgabe (Fall „aufgabe“: sie muss im Testordner wieder da sein); „tray“ und „oberflaeche-dunkel“ müssen seit 0.9.0 die Protokollzeile „BelegBot x.y.z gestartet (Infobereich)“ bzw. „(Fenster)“ schreiben, beendet jeden gestarteten Prozess selbst und meldet je Fall Exit-Code, Absturz (Zeitlimit, „Unerwarteter Fehler“ oder Traceback im Protokoll) und die letzten Protokollzeilen. Er schreibt nicht in die Registrierung und ändert die Aufgabenplanung nicht; Voraussetzung ist die Entwicklungsumgebung `.venv`.

Installer und Versionsangaben (`angaben.json`) baut `.\scripts\release-paket.ps1` aus dem fertigen Ordner (benötigt Inno Setup 6.3 oder neuer); `scripts\update_schluessel.py` unterschreibt sie. Solange in `DATENSCHUTZ.md` der Platzhalter `[DATENSCHUTZ-KONTAKT]` steht oder in `belegbot\config.py` kein Schlüssel für Updates eingetragen ist, bricht das Skript ab, ebenso ohne Eintrag für die Version in `belegbot\data\neuerungen.json`; nur mit `-Testpaket` baut es trotzdem, zum Ausprobieren. Das Skript lädt nichts hoch; Ablauf einer Veröffentlichung: [docs/RELEASE.md](RELEASE.md).

Den Paketordner für den Microsoft Store stellt `.\scripts\msix-paket.ps1` aus demselben Bau zusammen und lässt Windows das Manifest prüfen. Gepackt wird nur mit `-MakeAppx <Pfad zu makeappx.exe>`; ohne die Angabe endet das Skript mit Exit 2 und sagt das. Es lädt, installiert, registriert und signiert nichts. Anleitung: [docs/STORE.md](STORE.md).

Fehlt im gebauten Ordner eine Programmdatei (z. B. `_internal\belegbot\data\vorlagen.json` oder ein Symbol unter `assets`) oder ist sie nicht lesbar, zeigt BelegBot beim Start „Die Programmdateien von BelegBot sind unvollständig. Bitte installieren Sie BelegBot neu.“ und ändert nichts an Einstellungen oder gespeicherten Daten. Andere unerwartete Fehler zeigen eine verständliche Meldung statt des Python-Fensters; Einzelheiten stehen im Protokoll.

## Entwicklung

```
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
git config core.hooksPath .githooks
$env:QT_QPA_PLATFORM="offscreen"; .venv\Scripts\python -m pytest -q
.venv\Scripts\pyinstaller belegbot.spec --noconfirm
```

`requirements-lock.txt` legt Versionen und Prüfsummen von allem fest, was ins Programm gelangt; CI und Bau installieren zuerst daraus (`pip install --require-hashes -r requirements-lock.txt`). Nach einem Update in `requirements.txt` neu erzeugen: in einer frischen `.venv` `pip install --dry-run --ignore-installed --report bericht.json -r requirements.txt pyinstaller` ausführen und je Paket Version und `sha256` aus `bericht.json` übernehmen. `dkimpy`, `dnspython` und `pynacl` sind auch in `requirements.txt` fest; nach einem Wechsel zeigen `tests/test_stufe2d1a.py` und `--selbsttest-dkim`, ob die Schranken noch greifen. `dkimpy` gibt es nur als Quellpaket; pip baut es beim Installieren. GitHub Actions sind auf Commits festgelegt. Bekannte Lücken in den Paketen meldet pip-audit in der CI.

Tests laufen nur gegen lokale Testserver auf 127.0.0.1 (aiosmtpd, pymap). Das Leak-Gate (`scripts/leak_gate.py`) prüft vor jedem Commit auf echte Mailadressen, IBAN, Kennwörter und Zieladressen. Zusätzlich sperrt es Wörter aus einer Sperrliste im Klartext: lokal aus `.leak-deny.local` (per `.gitignore` ausgeschlossen, Vorlage `.leak-deny.local.example`), in der CI aus dem GitHub-Secret `LEAK_DENY`. Fehlt beides, warnt das Gate deutlich, bricht aber nicht ab. Dateien, die kein UTF-8-Text sind, gelten als Treffer; Bilder werden übersprungen und einzeln genannt. Die Zeilenmarke für erfundene Testwerte gilt nur unter `tests/` und nie für die Sperrliste. Vor einer Veröffentlichung ist die Sperrliste Pflicht, und jede Datei muss auf der Inventarliste `scripts/freigabeliste.txt` stehen (Bilder mit Prüfsumme).

Für Tests lenkt die Umgebungsvariable `BELEGBOT_EDGE` auf eine andere Edge-Datei (absoluter lokaler Pfad). Das gebaute Programm beachtet sie nur zusammen mit `BELEGBOT_HOME` und vermerkt sonst im Protokoll, dass es sie ignoriert.

## Herkunft und Lizenz

MIT-Lizenz, siehe [LICENSE](../LICENSE). BelegBot beruht auf UniversalInvoiceMail von Lukas Geiger, siehe [NOTICE](../NOTICE).

DATEV ist eine Marke der DATEV eG. BelegBot ist kein Produkt der DATEV eG.

Das gebaute Programm enthält PySide6 und Qt 6 unter der [LGPL 3](https://www.gnu.org/licenses/lgpl-3.0.html), unverändert und als eigene, austauschbare Dateien im Ordner `_internal\PySide6`. Quelltexte, Hinweise zum Austausch und die Lizenzen der übrigen Pakete stehen in [NOTICE](../NOTICE), die Lizenztexte im Programmordner unter `_internal\lizenzen` (seit 0.15.2 auch LGPL 3 und GPL 3 im vollen Wortlaut). Wer das gebaute Programm weitergibt, muss diese Hinweise und die Texte von LGPL 3 und GPL 3 mitgeben.
