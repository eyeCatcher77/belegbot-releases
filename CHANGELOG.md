# Versionshinweise

## 0.20.2 – 2026-12-31 (Stufe 3e, Mausrad, neueste Version beim Update, Knopf „Weiter“)

**Beim Scrollen verstellt das Mausrad keine Einstellungen mehr.**

### Berichtigt
- Mausrad: Stand die Maus beim Scrollen über einem Auswahl-, Zahlen- oder Datumsfeld, änderte sich dessen Wert ohne Klick. In „Einstellungen“ → „Betrieb“ wurde das sofort gespeichert. Jetzt rollt überall nur noch die Seite weiter. Die aufgeklappte Liste einer Auswahl lässt sich weiter mit dem Rad blättern, die Tastatur wirkt wie bisher.
- Einrichtungs-Assistent, auch bei „Weitere Firma hinzufügen“: Nach einem Mausklick auf „Weiter“ konnte der Knopf weiß statt blau sein, und die Eingabetaste löste ihn nicht mehr aus.

### Geändert
- „Herunterladen und installieren“ sieht zuerst nach, ob es inzwischen eine noch neuere Version gibt, und lädt dann diese. Der Hinweis in der Übersicht konnte bis zu 24 Stunden alt sein. Ist gerade keine Suche möglich, lädt BelegBot die angezeigte Version. Unterschrift, Prüfsumme und Größe werden geprüft wie bisher.
- `DATENSCHUTZ.md` nennt die Nachfrage beim Klick und die Anleitung bei GitHub Pages.

## 0.20.1 – 2026-12-31 (Stufe 3d, Anleitung mit Bildern, fester Download-Link)

**Auf der Projektseite gibt es jetzt eine Anleitung mit Bildern zum Durchklicken.** An der Bedienung von BelegBot ändert sich nichts.

### Neu
- Anleitung unter https://eyecatcher77.github.io/belegbot-releases/: installieren, einrichten, aktualisieren, reparieren und entfernen. Die Quelle liegt in `anleitung/`, `docs/index.html` ist das Ergebnis von `anleitung/bauen.py`.
- Startseite und Anleitung verlinken fest auf den neuesten Installer, ohne Versionsnummer im Link.
- `DATENSCHUTZ.md` sagt, was mit E-Mails an die Kontaktadresse geschieht.

### Intern
- `scripts/release-paket.ps1` legt neben dem Installer eine gleiche Kopie `BelegBot-Setup-win64.exe` ab. `scripts/update_schluessel.py` bricht ab, wenn sie fehlt oder anders ist, und nennt sie im Befehl zum Hochladen. Die Update-Suche nutzt weiter den Namen mit Version.
- `.gitattributes`: Git wandelt die Zeilenenden von `docs/index.html` nicht um, damit die Prüfsumme in der Freigabeliste passt.
- Die Programmbilder der Anleitung und ein Bild der Startseite sind neu, alle mit denselben Musterdaten.

## 0.20.0 – 2026-12-30 (Stufen 3a bis 3c, Microsoft Store vorbereitet, Quelltext öffentlich)

**BelegBot lässt sich jetzt als Paket für den Microsoft Store zusammenstellen.** Im Store ist es noch nicht, und an der Installer-Fassung ändert sich nichts.

**Der Quelltext von BelegBot steht jetzt unter https://github.com/eyeCatcher77/belegbot-releases**, neben den fertigen Programmen und den Updates.

### Neu
- Startseite (`README.md`) mit Bildern und einem kurzen Einstieg. Die ausführliche Beschreibung steht in `docs/TECHNIK.md`, jetzt mit dem Abschnitt „Selbst bauen“.
- BelegBot erkennt an einer Stelle (`belegbot/paket.py`), ob es als Paket aus dem Store läuft. Nur dann:
  - keine eigene Update-Suche, kein Hinweis und kein Download des Installers; in den Einstellungen steht „Updates für BelegBot kommen über den Microsoft Store.“
  - „Mit Windows starten“ läuft über die Startaufgabe des Pakets (`BelegBot-Autostart.exe`) statt über die Registrierung
  - kein Hintergrundlauf über die Windows-Aufgabenplanung; der Abruf im Infobereich bleibt
  - ist die Installer-Fassung noch installiert, startet die Store-Fassung nicht und erklärt warum, damit keine Rechnung doppelt gesendet wird
- `packaging/msix/AppxManifest.xml` und `scripts/msix-paket.ps1`: Paketordner aus dem fertigen Bau zusammenstellen und das Manifest von Windows prüfen lassen. Gepackt wird nur mit einem angegebenen `makeappx.exe`.
- `docs/STORE.md`: Untersuchung mit Quellen, Test ohne eigenes Zertifikat, Weg zurück und offene Punkte.

### Berichtigt
- „Was ist neu?“ und der Update-Hinweis nennen neben den festgelegten Absendern jetzt auch die mitgelieferten Vorlagen für bekannte Anbieter. Auch der Eintrag zu 0.19.3 ist angepasst.
- `DATENSCHUTZ.md` beschreibt zusätzlich die Store-Fassung.
- `NOTICE` nennt die Adresse des Quelltexts.

### Intern
- `scripts/veroeffentlichen.ps1` überträgt den geprüften Stand als einen Commit in einen lokalen Klon (`-Klon`) oder schreibt nur die Dateien (`-NurExport`). Gepusht wird weiter von Hand.
- Sätze in `neuerungen.json` dürfen bis zu 180 statt 160 Zeichen lang sein.
- Dependabot macht keine Update-Vorschläge mehr. Bekannte Lücken in den Paketen meldet pip-audit in der CI.

## 0.19.3 – 2026-12-30 (Stufe 2z, Warnung bei der eigenen Firmen-Domain, Angabe zum Quelltext)

**BelegBot warnt jetzt, bevor Sie Ihre eigene Firmen-Domain als Absender freigeben.** Bestehende Einträge senden unverändert weiter.

### Neu
- **Eigene Firmen-Domain:** Beim Anlernen im Probelauf und in der Absender-Übersicht, bei „Absender hinzufügen …“ und beim Bearbeiten erscheint ein Hinweis, wenn die Domain eines Ihrer Postfächer als Ganzes freigegeben würde. Vorausgewählt ist „Nur diese Adresse“, die ganze Domain bleibt nach ausdrücklicher Wahl möglich. Gilt für die Postfächer aller Firmen, auch für Unterdomains; bei Mail-Anbietern geht wie bisher nur die volle Adresse.
- **Reiter „Absender“:** Vorhandene Einträge mit eigener Firmen-Domain tragen denselben Hinweis und lassen sich mit „Auf Adresse ändern …“ auf einzelne Adressen begrenzen. Von selbst ändert BelegBot nichts.
- **README:** Tipp zur automatischen Weiterleitung beim Umzug auf ein neues Postfach.

### Berichtigt
- `NOTICE` behauptete, der vollständige Quelltext sei im Repository enthalten. Richtig ist: Der Quelltext von BelegBot ist derzeit nicht öffentlich. Die Rechte an Qt und PySide6 sind unverändert; die mitgelieferten Versionen stehen jetzt dabei.
- `DATENSCHUTZ.md` nennt BelegBot ein kostenloses Programm unter der MIT-Lizenz statt ein Open-Source-Programm.
- Einstellungen in einem schmalen Fenster: Der Link „Bearbeiten“ auf den Kacheln ist nicht mehr abgeschnitten. „Auf Adresse ändern …“ steht jetzt direkt unter seinem Hinweis.

### Intern
- „Was ist neu?“ beginnt mit 0.19.3; 0.19.2 wurde nicht veröffentlicht.

## 0.19.2 – 2026-12-30 (Stufe 2y, kein privates Postfach, „Keine offizielle DATEV-Software“)

**BelegBot warnt jetzt davor, ein privates Postfach zu verbinden.** Bestehende Einrichtungen laufen unverändert weiter.

### Neu
- **Warnkasten „Bitte kein privates Postfach verbinden.“** über dem Adressfeld im Assistenten, bei „Weitere Firma“ und in den Einstellungen beim Anlegen und Bearbeiten eines Postfachs. Empfohlen wird ein eigenes Postfach nur für Rechnungen.
- **Häkchen im Assistenten:** „Mir ist bewusst, dass ich nur betrieblich genutzte E-Mail-Konten verwenden soll.“ Es gilt für jede Adresse gleich und wird einmal je Einrichtung gesetzt. Ohne Häkchen bleibt „Weiter“ gesperrt. „Weitere Firma“ fragt nur, wenn es noch nie gesetzt wurde. Abruf, Versand und Einstellungen hängen nicht daran.
- **Grund neben „Weiter“:** Ist der Knopf auf den Seiten „Willkommen“ oder „Postfach“ gesperrt, steht daneben, was noch fehlt.
- **Herkunft:** „Keine offizielle DATEV-Software. BelegBot ist ein privates Hobbyprojekt, kostenlos und ohne Gewähr.“ auf der ersten Seite des Assistenten, in „Über BelegBot“ und oben im README. Haftungshinweis und Markenhinweis sind unverändert.

### Intern
- „Was ist neu?“ beginnt mit 0.19.2; 0.19.1 wurde nicht veröffentlicht.

## 0.19.1 – 2026-12-29 (Stufe 2x, Update-Suche eingerichtet, erste Fassung zum Veröffentlichen)

**BelegBot sucht jetzt einmal am Tag nach Updates und nimmt nur an, was der Herausgeber unterschrieben hat.** Abschalten: Einstellungen → „Betrieb“ → „Einmal am Tag nach Updates suchen“.

### Neu
- **Update-Suche eingerichtet:** Die beiden öffentlichen Prüfschlüssel (Haupt- und Ersatzschlüssel) sind eingebaut. Bis 0.19.0 war die Suche deshalb aus.
- **„Was ist neu?“** beginnt mit 0.19.1, der erste Satz ist genauer: Weitergeleitet werden Rechnungen von Absendern, die Sie festgelegt haben. 0.19.0 war nur ein Testpaket.

### Intern
- `docs/RELEASE.md` beschreibt KeePassXC als gleichwertigen Weg zum Aufbewahren der Schlüssel; alle Befehle nennen volle Pfade.
- Tests sperren jeden Abruf außerhalb des eigenen Rechners, auch aus Hintergrund-Threads. Der Rauchtest schaltet die Update-Suche aus, leitet sie zusätzlich ins Leere und fällt durch, wenn doch gesucht wird.

## 0.19.0 – 2026-12-29 (Stufe 2w, „Was ist neu?“ für Nutzer, noch kein Release)

**BelegBot erklärt Neuerungen jetzt selbst, in kurzen Sätzen und ohne Internet.**

### Neu
- **„Was ist neu?“** in „Über BelegBot“ zeigt alle Versionen für Nutzer, die neueste oben. Die Liste beginnt mit 0.19.0.
- **Hinweis nach einem Update:** Einmal steht oben in der Übersicht „BelegBot wurde auf Version … aktualisiert.“ mit „Was ist neu?“ und „Schließen“. Nach einem Klick ist er dauerhaft weg. Bei neuer Einrichtung, Reparatur oder älterer Version erscheint er nicht; ein Fehler oder ein wartendes Update geht vor.

### Intern
- Die Texte stehen in `belegbot/data/neuerungen.json` (je Version Nummer, Datum, zwei bis fünf Sätze) und werden nur als reiner Text gezeigt. Eine fehlende oder beschädigte Datei ergibt einen Satz im Fenster und hält den Start nicht auf.
- Neues Feld `gesehene_version` in den Einstellungen.
- `scripts/release-paket.ps1` verlangt ohne `-Testpaket` einen Eintrag für die Version und dieselbe Datei im Bau. Ohne `-Hinweis` nimmt es den ersten Satz des Eintrags.

## 0.18.0 – 2026-12-29 (Stufe 2v, unterschriebene Updates, Installer repariert beschädigte Installationen, noch kein Release)

**BelegBot nimmt Updates nur noch an, wenn sie vom Herausgeber unterschrieben sind.** Wer nur die Download-Seite übernimmt, kann damit kein fremdes Programm mehr als Update verteilen.

### Sicherheit
- **Unterschrift für Updates (Ed25519):** `version.json` trägt jetzt eine Unterschrift. BelegBot prüft sie mit fest eingebauten Schlüsseln, bevor es den Inhalt liest, und noch einmal vor der Anzeige, vor dem Laden und direkt vor dem Start des Installers. Fehlt sie oder passt sie nicht, wird nichts geladen und nichts gestartet.
- **Ohne eingebauten Schlüssel ist die Update-Suche aus.** Das gilt für diese Version: BelegBot fragt nicht im Netz nach, und die Einstellungen sagen das.
- Zwischen der letzten Prüfung und dem Start ist der geladene Installer gesperrt, sodass ihn kein anderes Programm austauschen kann.
- Das frühere Format von `version.json` ohne Unterschrift gilt nicht mehr. Es war nie veröffentlicht.

### Neu
- **Reparieren:** Das Setup erkennt eine vorhandene Installation und bietet je nach Version „Installieren“, „Aktualisieren“ oder „Reparieren“ an. Eine ältere Version über einer neueren installiert es nur nach Rückfrage.

### Geändert
- **Installation und Deinstallation** laufen auch durch, wenn das vorhandene BelegBot beschädigt ist und nicht mehr startet. Läuft BelegBot noch oder sendet es gerade, warten sie weiterhin und unterbrechen nichts.
- **Das Symbol auf dem Desktop** ist bei einer Neuinstallation vorausgewählt. Beim Aktualisieren und Reparieren bleibt die frühere Wahl.
- **Der Hintergrundlauf** kommt nach Deinstallation und Neuinstallation von selbst zurück, wenn er eingeschaltet war und die Einstellungen behalten wurden. Ausschalten in BelegBot gilt dauerhaft.
- `BelegBot.exe --beenden` meldet Exit 10, wenn BelegBot weiterläuft oder sendet (bisher 1).

### Intern
- `scripts/update_schluessel.py` erzeugt Schlüssel mit Kennwortschutz, unterschreibt ein Release und prüft es. Anleitung in `docs/RELEASE.md`.
- `scripts/release-paket.ps1` schreibt `angaben.json` statt `version.json`, verlangt eingetragene Schlüssel, vergleicht sie mit denen im Bau (`--version --json`) und nennt als nächsten Schritt das Unterschreiben. Mit `-Testpaket` baut es ohne Schlüssel, ein solches Paket lässt sich nicht unterschreiben.
- Leak-Gate und `.gitignore` erkennen Schlüsseldateien. Der Rauchtest hat den neuen Fall „aufgabe“.

## 0.17.0 – 2026-12-28 (Stufe 2u, Mail-Anbieter nur als Adresse, Probelauf mit mehr Platz für die Liste, noch kein Release)

**Absender bei Mail-Anbietern wie GMX, WEB.DE oder Gmail gelten nur noch mit voller Mailadresse.** Dort kann jeder eine Adresse haben, ein Eintrag für die ganze Domain hätte auch Rechnungen von Fremden durchgelassen.

### Sicherheit
- **Anlernen:** Domains von Mail-Anbietern nimmt BelegBot an keiner Stelle mehr an, weder im Probelauf noch in der Absender-Übersicht, unter „Absender hinzufügen …“ oder beim Bearbeiten. Vorgeschlagen wird die volle Adresse.
- **Vorhandene Einträge** mit einer solchen Domain bleiben unverändert, führen aber nur noch zu Vorschlägen. Der Reiter „Absender“ nennt sie und bietet „Auf Adresse ändern …“ an.
- **„Nie senden“** sperrt bei Mail-Anbietern nur diese Adresse, bei anderen Domains wie bisher den Absender. Ältere Einträge auf der Ausnahmeliste, die einen ganzen Anbieter sperren, machen dessen Mails zu Vorschlägen.
- Betroffen sind auch die mitgelieferten Vorlagen für Vodafone und O2, weil Kunden dort Postfächer unter derselben Domain haben: Diese Rechnungen sind Vorschläge, bis die volle Adresse angelernt ist.

### Geändert
- **Anlernen bei Firmen-Domains** zeigt, dass der Eintrag für alle Adressen der Domain gilt, und bietet „Nur diese Adresse“ an.
- **Schon gesendete Rechnungen** erscheinen im Probelauf weiter als gesendet, auch wenn der Absender nicht mehr angelernt ist. Sie werden kein zweites Mal gesendet.
- **Probelauf:** Die Liste bekommt den Platz. Erklärungen stehen hinter „Hinweise anzeigen“, die Knöpfe in einer Reihe, wenn die Breite reicht. Der Hinweis zu Rechnungen im Mailtext erscheint nur, wenn eine solche Rechnung dabei ist.
- **Ohne neue Rechnungen** steht im Probelauf nicht mehr immer der Satz zur neuen Einrichtung, sondern was zutrifft.
- **Beim Öffnen ist die erste Zeile markiert**, der Grund darunter gehört immer zur markierten Zeile. Im dunklen Schema ist die Markierung etwas heller.
- **Gesperrte Knöpfe** im Probelauf nennen den Grund im Tooltip und für Screenreader.

### Intern
- `scripts/release-paket.ps1` startet die EXE für die Versionsprüfung mit eigenem Datenordner und fasst den echten nicht mehr an.

## 0.16.1 – 2026-12-28 (Stufe 2t-1, befristete Ausnahme in der Paketprüfung, noch kein Release)

**Am Programm ändert sich nichts.** Die Paketprüfung meldet eine Lücke in Pillow, die BelegBot nicht betrifft und für die es noch kein Update gibt.

### Intern
- **Ausnahme für CVE-2026-137940** in `.pip-audit-ignore.txt`: Pillow bis 13.0.0 kann bei Division oder Modulo in `PIL.ImageMath` abstürzen. BelegBot nutzt nur `Image` und `ImageOps`; ein Test stellt sicher, dass `ImageMath` nicht dazukommt.
- Die Ausnahme ist befristet: Steht in `requirements-lock.txt` eine neuere Pillow-Version als 13.0.0, schlägt ein Test fehl, bis der Eintrag gelöscht ist.
- Jede Ausnahme braucht jetzt eine gültige Kennung, eine Begründung und den Hinweis, wann sie gelöscht wird. Vorher musste die Liste leer sein.

## 0.16.0 – 2026-12-28 (Stufe 2t, Absender in den Einstellungen, Probelauf geordnet, Mail-PDF ohne leere Seite, noch kein Release)

**Rechnungsabsender lassen sich jetzt in den Einstellungen anlernen, ohne auf die erste Mail zu warten.**

### Neu
- **Reiter „Absender“** (bisher „Profile“) in den Einstellungen: alle angelernten Absender je Firma, auch die aus dem Probelauf. „Absender hinzufügen …“ nimmt eine Mailadresse oder Domain. `datev.de` und eigene Zieladressen sind gesperrt, die Echtheitsprüfung gilt wie bisher. „Entfernen“ fragt vorher nach.
- **Hinweis im Probelauf**, warum Rechnungen neuer Absender noch fehlen können.
- **Markenhinweis** zu DATEV unter „Über BelegBot“ und in der README.

### Geändert
- **Probelauf:** Die Knöpfe stehen in zwei Gruppen, „Dieses Dokument“ und „Dieser Absender“. „Nicht senden“ sperrt nur das Dokument, „Nie senden“ den Absender eines Vorschlags ohne Dokument. Was gesperrt wird, ist gleich geblieben.
- **Spalte „Datei / Anhang“** zeigt den Dateinamen aus der Mail, bei Rechnungen im Text „Mailtext“. Der Name beim Senden steht im Tooltip.
- **Reiter „Firmen“:** ein Knopf „Firma hinzufügen …“ statt zwei; „Bearbeiten“ steht nur noch an der Firma. „Jetzt senden“ ist in den Einstellungen nicht mehr blau, dafür gibt es unten rechts „Schließen“.

### Behoben
- **PDF aus Mailtext:** Bei weitergeleiteten Outlook-Mails stand der Kopfkasten allein auf Seite 1, und lange Zeilen waren am Rand abgeschnitten. Jetzt beginnt der Inhalt direkt unter dem Kopfkasten, und lange Zeilen brechen um. PDF-Anhänge bleiben unverändert.

### Intern
- Der Stichtag-Test scheitert nicht mehr, wenn er über Mitternacht läuft.

## 0.15.3 – 2026-12-22 (Stufe 2s, Nachweise nie senden, Hinweis zum E-Rechnungspostfach, noch kein Release)

**Stundenzettel, Aufmaße und andere Nachweise gehen nicht mehr an DATEV.** Sie erscheinen im Probelauf als Beigabe mit Grund.

### Neu
- **Nachweise und Versandpapiere** gelten als „keine Rechnung“, zum Beispiel Leistungsnachweis, Stundenzettel, Regiebericht, Aufmaß, Abnahmeprotokoll, Packliste und Versandbestätigung, auf Englisch Timesheet und Shipping Confirmation. Die ganze Liste steht in der README. Rechnungen, die einen Nachweis nur erwähnen oder ab Seite 2 enthalten, werden weiter gesendet.
- **Hinweis zum E-Rechnungspostfach** im Assistenten (Schritt „Zieladressen“) und im Firmendialog: wozu es dient, dass Upload Mail reine XML-Rechnungen nicht annimmt, und ein Link zur Registrierung bei DATEV. Der Link öffnet nur auf Klick den Browser.

### Geändert
- **Datenschutzerklärung:** Die Kontaktadresse ist eingetragen, nur für Datenschutzfragen, kein Support. Der neue Link zu DATEV steht unter „Verbindungen ins Internet“.

### Intern
- Das Leak-Gate lässt genau diese Kontaktadresse zu. Die Platzhalter-Sperre in `release-paket.ps1` bleibt.

## 0.15.2 – 2026-12-21 (Stufe 2r, Deinstallation und Datenschutzerklärung, noch kein Release)

**Wer bei der Deinstallation die Einstellungen löscht, löscht jetzt auch die Kennwörter.** Bisher blieben Kennwörter und Zieladressen immer in der Windows-Anmeldeinformationsverwaltung liegen.

### Neu
- **Datenschutzerklärung** (`DATENSCHUTZ.md`): Verbindungen, Speicherorte, Aufbewahrung und Löschen. Zu lesen unter „Über BelegBot“ und im ersten Schritt des Assistenten, ohne Internet.
- **Lizenztexte** LGPL 3 und GPL 3 für Qt und PySide6 liegen vollständig im Programmordner (`_internal\lizenzen\Qt-PySide6`).

### Geändert
- **Deinstallation:** Bei „Nein“ werden neben Einstellungen und Versandprotokoll auch alle Einträge von BelegBot in der Windows-Anmeldeinformationsverwaltung gelöscht. Bei „Ja“ und bei stiller Deinstallation bleibt alles.
- Der Installer nennt als Herausgeber „BelegBot“.

### Intern
- Neuer Aufruf `--deinstallieren-aufraeumen` für den Installer. Mit `BELEGBOT_HOME` löscht er nur im Testnamensraum.
- `release-paket.ps1` bricht ab, solange in `DATENSCHUTZ.md` der Platzhalter für die Kontaktadresse steht. `-Testpaket` erlaubt ein Paket zum Ausprobieren.

## 0.15.1 – 2026-12-19 (Stufe 2q, Mahnungen nie senden, noch kein Release)

**Mahnungen, Zahlungsavise und Kontoauszüge sendet BelegBot nie mehr von selbst.** Bisher waren sie Vorschläge, und eine Mahnung ohne erkanntes Mahnwort konnte als Rechnung durchgehen.

### Geändert
- **Mahnungen und Zahlungserinnerungen** sind in allen 14 Sprachen Beigaben mit dem Grund „Mahnung – keine Rechnung“. Dasselbe gilt für Zahlungsavise und Kontoauszüge auf Deutsch und Englisch.
- **Mahnungen ohne Mahnwort** erkennt BelegBot an Aussagen wie „seit dem 15.11. überfällig“, „noch keinen Zahlungseingang“ oder „14 days overdue“. Zahlungsbedingungen auf normalen Rechnungen („zahlbar bis“, „fällig am“, „ohne Mahnung in Verzug“) ändern nichts.
- **Rechnungen in einer Mahnungs-Mail** werden nur vorgeschlagen: „Rechnungskopie zu einer Mahnung – evtl. schon in DATEV“. Das gilt auch für E-Rechnungen.
- Nennt eine Rechnung mit klarem Titel nebenbei einen Rückstand, wird sie vorgeschlagen: „Rechnungstitel, aber Hinweise auf eine Mahnung“.
- „Doch senden (einmalig)“ bleibt möglich. Ein eigener Eintrag „Mahnung“ unter „Nur vorschlagen“ macht alle Mahnungen wieder zu Vorschlägen.

### Intern
- `pyproject.toml` nennt wieder dieselbe Version wie das Programm (stand noch auf 0.14.0).

## 0.15.0 – 2026-12-19 (Stufe 2p, Rechnungen in weiteren Sprachen, noch kein Release)

**BelegBot erkennt Rechnungen jetzt auch in zwölf weiteren Sprachen:** Französisch, Italienisch, Spanisch, Niederländisch, Polnisch, Portugiesisch, Dänisch, Schwedisch, Norwegisch, Tschechisch, Türkisch und Ungarisch. Die Regeln für Deutsch und Englisch bleiben gleich; neu ist nur, dass auch dort Titel und Dateinamen wie „Offerte“ als Angebot gelten.

### Neu
- **Rechnungen und Gutschriften** in diesen Sprachen werden gesendet, wenn Titel und Rechnungsangaben zusammenpassen und die Echtheitsprüfung bestanden ist. Ohne Titel oder mit zu wenigen Angaben bleiben sie ein Vorschlag.
- **Pro-forma- und Vorausrechnungen** (z. B. „Facture pro forma“, „Zálohová faktura“, „Díjbekérő“), Angebote, Auftragsbestätigungen, Bestellungen und Lieferscheine sind Beigaben. Der Grund nennt die deutsche Bezeichnung und den Titel aus dem Dokument, z. B. „Angebot („Preventivo“) – keine Rechnung“.
- **Vorschläge** finden auch Mails mit einem Rechnungswort dieser Sprachen im Betreff, nur als ganzes Wort.
- **Rechnungen im Mailtext** werden in diesen Sprachen nur mit Steuerangabe und ohne weiteren Anhang gesendet, sonst vorgeschlagen.

### Intern
- Alle Wortlisten der neuen Sprachen stehen in `belegbot/sprachen.py`. BelegBot lädt dafür nichts aus dem Internet.
- Die Betreffsuche im Postfach fragt viele Wörter in Gruppen zu höchstens zehn ab.

## 0.14.0 – 2026-12-19 (Stufe 2o, Update-Hinweis und Installer, noch kein Release)

**BelegBot sagt Bescheid, wenn es eine neue Version gibt.** Installiert wird nur, wenn Sie zustimmen.

### Neu
- **Update-Hinweis** oben in der Übersicht und im Menü des Infobereichs: „Version X ist verfügbar“ mit „Herunterladen und installieren“ und „Später“. Gesucht wird höchstens einmal am Tag, nie während eines Abrufs oder Versands. Abschaltbar in den Einstellungen im Reiter „Betrieb“; dort auch „Jetzt nach Updates suchen“.
- **Neu: eine Internetverbindung zu GitHub** für diese Suche. Übermittelt wird nichts außer der normalen Anfrage (siehe README, Datenschutz).
- **Installer** für den angemeldeten Benutzer, ohne Administratorrechte. Einstellungen und Kennwörter bleiben bei Update und Deinstallation erhalten.
- `BelegBot.exe --selbsttest-update` und neunter Fall im Rauchtest; `BelegBot.exe --beenden` für den Installer.

### Sicherheit
- Nur HTTPS mit Zertifikatsprüfung, Weiterleitungen nur zu drei festen GitHub-Adressen, Grenzen für Größe und Zeit. Der Installer startet nur bei passender Größe und Prüfsumme (SHA-256), sonst wird er gelöscht. Vor einem übernommenen Release-Repository schützt die Prüfsumme nicht.

### Behoben
- Temporäre Ordner mit Mailinhalten blieben manchmal liegen, weil Edge sie beim Löschen noch kurz offen hielt. BelegBot versucht es jetzt mehrfach und holt den Rest beim nächsten Beleg oder Programmstart nach.

### Intern
- `scripts/release-paket.ps1` baut Installer und `version.json`, lädt nichts hoch; Ablauf in `docs/RELEASE.md`.

## 0.13.0 – 2026-12-18 (Stufe 2n, ein Design für alle Fenster, noch kein Release)

**Einstellungen, Probelauf und alle Dialoge sehen jetzt aus wie das Hauptfenster**, hell und dunkel. Funktionen, Abläufe und Haftungshinweis sind unverändert.

### Geändert
- **Einstellungen** mit Kopf (Symbol, Titel, „Probelauf“, „Jetzt senden“) und Fuß wie im Hauptfenster; Meldungen stehen im Fuß. Die Reiter bleiben, jetzt flach mit blauer Markierung. Firmen, Postfächer, Profile und Belegtypen erscheinen als Kacheln mit „Bearbeiten“.
- **Die Menüleiste „Datei / Hilfe“ entfällt.** Alle Einträge stehen hinter „…“ oben rechts, „Über BelegBot“ zusätzlich im Fuß. Die Tastenkürzel gelten weiter.
- Je Seite ist höchstens ein Knopf blau. „Löschen“ ist zurückhaltend mit roter Schrift; die Rückfrage davor bleibt, ihre Knöpfe heißen jetzt „Ja“ und „Nein“ statt „Yes“ und „No“.
- Besser lesbar: Fokusrahmen im dunklen Schema (7,7:1 statt 2,98:1) und Platzhaltertexte in Eingabefeldern.
- Postfach-, Profil- und Firmendialog scrollen auf kleinen Bildschirmen; Meldungen stehen immer sichtbar über den Knöpfen.

### Intern
- Farben, Schriftgrößen, Eckenradien und Stilregeln stehen nur noch in `belegbot/ui/theme.py`; ein Test findet feste Werte in anderen Fenstern.

## 0.12.1 – 2026-12-18 (Stufe 2m, Warum es BelegBot gibt, noch kein Release)

### Neu
- **Absatz „Warum es BelegBot gibt“** im Dialog „Über BelegBot“ und im README, dazu der Knopf „Kaffee spendieren (PayPal)“. Die Spende ist freiwillig und schaltet nichts frei. Der Knopf öffnet die PayPal-Seite im Browser; BelegBot ruft sie nie selbst ab. Beim Start, im Einrichtungs-Assistenten und im Infobereich erscheint kein Hinweis. Der Haftungshinweis ist unverändert.

### Behoben
- „Über BelegBot“ schnitt lange Texte ab. Das Fenster öffnet jetzt so hoch wie sein Inhalt; auf kleinen Bildschirmen scrollt es.

## 0.12.0 – 2026-12-17 (Stufe 2l, nur Rechnungen, noch kein Release)

**An DATEV gehen nur noch Rechnungen und rechnungsgleiche Belege** (Gutschrift, Rechnungskorrektur, Quittung). Bisher entschied allein der Dateiname, was als Beigabe galt; Verträge, Auftragsbestätigungen oder AGB unter neutralem Namen gingen deshalb mit.

### Neu
- **BelegBot liest den Text jedes PDF-Anhangs** und ordnet ihn ein (deutsch und englisch): Rechnung → wie bisher; keine Rechnung (Auftrags- und Bestellbestätigung, Angebot, Kostenvoranschlag, Lieferschein, Vertrag, AGB, Widerruf, Datenschutz, Leistungsbeschreibung, Preisliste, Datenblatt, Newsletter) → „Beigabe“, nicht gesendet, mit Grund; unklar (z. B. Scan ohne Text) → Vorschlag. ZUGFeRD-/Factur-X-PDFs gelten immer als Rechnung. Für Rechnungen im Mailtext gilt dieselbe Einordnung.
- **Eigene Stichwörter „Nie senden“ und „Nur vorschlagen“**, für alle Firmen oder eine Firma. Pflege ohne Kennwort über „Bearbeiten“ auf der Firmenkachel und in den Einstellungen im Reiter „Ausnahmen“. Eigene Listen gehen vor der festen Regel, „Nie senden“ vor „Nur vorschlagen“. Kein Eintrag führt zu automatischem Senden; DATEV-Sperre und Echtheitsprüfung bleiben unberührt.
- **Knopf „Dokumentart“ im Probelauf** (auch im Kontextmenü): „Solche Dokumente künftig nie senden …“, „Solche Dokumente künftig nur vorschlagen …“, bei Beigaben „Doch senden“ (einmalig) und „Dieses Stichwort nicht mehr ausschließen“.
- Rückfrage vor dem Senden eines Vorschlags, der nicht eindeutig eine Rechnung ist: „Dieses Dokument ist nicht eindeutig eine Rechnung. Trotzdem an DATEV senden?“

### Geändert
- Beigaben stehen im Probelauf grau mit kurzem Status „Beigabe“; der Grund steht im Tooltip und unter der Tabelle.
- Scans ohne Text werden nicht mehr automatisch gesendet, sondern vorgeschlagen.
- Jede PDF wird im eigenen Prozess mit den bisherigen Grenzen ausgewertet (bisher nur PDFs mit beiliegender XML). Ist eine nicht prüfbar, gehen alle PDFs dieser Mail auf „bitte manuell hochladen“.
- Die bisherige Stichwortliste aus der Konfigurationsdatei steht jetzt unter „Nie senden“; die alten Werte bleiben in der Datei erhalten.

## 0.11.2 – 2026-12-16 (Stufe 2d-1, eigene Echtheitsprüfung, noch kein Release)

**BelegBot sendet wieder automatisch**, aber nur Mails, deren digitale Signatur er selbst geprüft hat.

### Sicherheit
- **DKIM-Signaturen prüft BelegBot selbst** (Paket `dkimpy` 1.1.8, fest mit Prüfsumme). Das Prüfergebnis des Mailanbieters (`Authentication-Results`) zählt nicht mehr. Signatur der Absender-Domain, Absender und Betreff signiert, ganze Mail abgedeckt, nur SHA-256, RSA ab 1024 Bit, keine Testschlüssel, höchstens 40 MB. Eigener Prozess mit 10 Sekunden Zeitlimit; jeder Fehler heißt „nicht bestätigt“.
- **Neu: DNS-Abfragen.** Für die Prüfung fragt BelegBot den öffentlichen Schlüssel des Absenders ab (`<Selektor>._domainkey.<Domain>`), sonst nichts.

### Neu
- **Vorschläge lassen sich im Probelauf anhaken und senden.** Ist der Absender nicht bestätigt, fragt BelegBot je Beleg einmal: „Dieser Absender ist nicht bestätigt. Trotzdem an DATEV senden?“ Die Freigabe steht im Protokoll und im Versandprotokoll. „Alle auswählen“ lässt Vorschläge aus. Vorschläge ohne eindeutige Firma lassen sich zuordnen. DATEV-Mitteilungen bleiben gesperrt.
- `BelegBot.exe --selbsttest-dkim` und achter Fall im Rauchtest.

### Geändert
- „Profil testen“ zeigt „signiert, Prüfung beim Abruf“ oder „keine Signatur, nur Vorschlag“: Aus den Kopfzeilen allein lässt sich die Echtheit nicht beurteilen.
- Von Hand gesendete Vorschläge erscheinen beim nächsten Abruf als „Gesendet“ statt erneut als Vorschlag.

## 0.11.1 – 2026-12-15 (Stufe 2d-1, Funde der unabhängigen Prüfung, noch kein Release)

**Zwischenstand: Diese Version sendet nichts automatisch, alle Treffer sind nur Vorschläge** (siehe erster Punkt).

### Sicherheit
- **Prüfergebnis des Mailanbieters wird nicht mehr aus dem Postfach gelernt.** Wer genug Mails schickte, konnte bestimmen, welcher Kennung BelegBot vertraut, und danach gefälschte Rechnungen automatisch senden lassen. Es zählt nur noch eine Kennung, die der Anbieter selbst dokumentiert. Für Gmail, GMX und WEB.DE fand sich keine solche Quelle; sie sind aus der Liste genommen.
- **Ohne Echtheitsprüfung nie automatisch.** Profile mit abgeschalteter Prüfung führen nur noch zu Vorschlägen; der Profildialog sagt das beim Abschalten. „Profil testen“ zeigt dasselbe Urteil wie der Abruf.
- **PDFs mit beiliegender XML werden in einem eigenen Prozess ausgewertet**, höchstens 20 Sekunden und mit Grenzen für entpackte Daten. Wird eine Grenze überschritten, heißt es „bitte manuell hochladen“.
- **`BELEGBOT_EDGE`** wirkt im gebauten Programm nur noch zusammen mit `BELEGBOT_HOME` und nur mit absolutem, lokalem Pfad. Ein Edge-Eintrag aus der Registrierung zählt nur unter „Program Files“.
- **Veröffentlichung:** Das Skript prüft genau den Export, bevor das neue Repo entsteht, mit dem aktuellen Leak-Gate. Ohne Sperrliste bricht es ab. Jede Datei muss auf der Inventarliste `scripts/freigabeliste.txt` stehen, Bilder mit Prüfsumme. Der Zielpfad wird nie mehr als Programmtext ausgeführt, und das Skript läuft auch in Windows PowerShell 5.1.
- **Leak-Gate:** Dateien mit NUL-Byte oder ohne gültiges UTF-8 sowie PDF, ZIP und Office-Dateien gelten als Treffer. Übersprungene Bilder werden genannt. Die Zeilenmarke gilt nur unter `tests/` und nie für die Sperrliste. Sperrlisten mit BOM oder in UTF-16 werden richtig gelesen.

### Neu
- Hinweis vor dem ersten Öffnen einer PDF aus einer fremden Mail, mit „Nicht mehr anzeigen“.

## 0.11.0 – 2026-12-15 (Stufe 2d, Sicherheitsprüfung, noch kein Release)

### Sicherheit
- **Absender echt prüfen.** Die Suche im Postfach findet auch Teiltext; eine fremde, selbst signierte Mail mit „shop.example.com“ im Namen konnte deshalb ein eigenes Profil treffen. Jetzt muss die Adresse zur Domain (oder vollen Adresse) des Profils gehören. Mehrere Absender, eingeschleuster Text im Prüfergebnis und Prüfergebnisse, die der Anbieter nicht selbst setzt, gelten als nicht bestätigt.
- **Mail-HTML neu bereinigt.** Statt verbotene Teile zu entfernen, übernimmt BelegBot nur noch erlaubte Elemente, Attribute und CSS. Edge bekommt zusätzlich jeden Netzzugriff gesperrt und hält das Zeitlimit jetzt auch bei hängenden Kindprozessen ein.
- **Text aus Mails in der Oberfläche** (Betreff, Absender, Dateiname) wird nie mehr als HTML gedeutet. Vorher konnte ein präparierter Betreff ein Bild von einem fremden Server laden.
- **Präparierte Anhänge:** Grenzen für entpackte Größe, Tabellenzellen, Bildpunkte, Anzahl der Anhänge und Mailgröße; XML mit DTD wird abgelehnt, auch in Office-Dateien; nur übliche Bildformate; Dateien ohne PDF-Kopf gehen nicht als PDF hinaus.
- **Eine kaputte Mail hält das Postfach nicht mehr auf.** Sie wird einzeln als Fehler gemeldet, alle anderen laufen weiter. Sehr lange, präparierte Texte bremsen den Abruf nicht mehr aus.
- Steuerzeichen und unsichtbare Richtungszeichen werden aus Betreff, Namen und Dateinamen entfernt.
- `schtasks` wird mit vollem Pfad gestartet, TLS mindestens 1.2, beschädigte Einstellungs-, Zustands- und Protokolldateien führen nie zum Absturz und nie zum Versand.
- Der Ausgangsordner wird auch im Fensterbetrieb aufgeräumt; nicht gesendete Dateien bleiben nach einem Lauf nicht liegen.

### Neu
- `BelegBot.exe --selbsttest-nachladen`: druckt einen präparierten Muster-Beleg gegen einen Zähl-Server auf diesem PC, Exit 0 nur bei 0 Abrufen. Siebter Fall im Rauchtest.
- `requirements-lock.txt` mit Versionen und Prüfsummen, GitHub Actions auf Commits festgelegt, bandit in der CI.
- Lizenzhinweise für Qt/PySide6 (LGPL 3) und die übrigen Pakete in NOTICE, README und „Über BelegBot“; Lizenztexte im Programmordner.

### Geändert
- Profile ohne Absender oder nur mit freiem Text führen nur noch zu Vorschlägen. In Postfächern mit weniger als fünf Mails gilt das auch für andere Profile, außer bei Gmail, GMX und WEB.DE.
- Tipp für GMX nach der offiziellen Hilfeseite.

## 0.10.0 – 2026-12-14 (Stufe 2k, noch kein Release)

### Behoben
- **Assistent springt nicht mehr.** „Weiter“ ging zum ersten offenen Schritt statt zum nächsten (ein liegen gebliebener Eintrag im Anmeldeinformationsspeicher ließ z. B. „Zieladressen“ überspringen), „Zurück“ folgte dem Sitzungsverlauf. Jetzt gehen „Weiter“ und „Zurück“ immer genau einen Schritt. Vorhandene Angaben (Postfach, Zieladressen) stehen als „✓ Gespeichert: … [Ändern]“ und werden mit „Weiter“ bewusst bestätigt; erledigte Schritte sind in der Liste links anklickbar. Übersprungen wird nur beim Wiedereinstieg bis zum Start-Schritt.
- **Keine alten Geheimnisse in neuen Einrichtungen.** Firmen- und Postfach-Kennungen sind je Anlage eindeutig (statt fest „firma-1“); bestehende Einstellungsdateien behalten ihre Kennungen. Mit `BELEGBOT_HOME` (Testmodus) nutzt BelegBot einen eigenen Namensraum im Anmeldeinformationsspeicher („BelegBot-test-<Kennung des Datenordners>“) und schreibt die Hintergrund-Aufgabe in `aufgabe.json` im Datenordner statt in die Windows-Aufgabenplanung.
- **Probelauf ohne Sackgasse.** Ohne Haken heißt der Hauptknopf in jedem Aufruf (Assistent, Weitere Firma, Einstellungen) „Ohne Senden bestätigen“ und ist aktiv. Gibt es nichts zu senden, zeigt der Probelauf „Noch keine Rechnungen gefunden – das ist bei einer neuen Einrichtung normal.“ und den Knopf „Fertig“.
- **Knöpfe abgeschnitten im echten Windows.** Die Breite kam aus der normalen Schrift, der Standardknopf ist aber fett. Jeder Knopf hat jetzt mindestens die Breite des fetten Textes plus 24 px (skaliert mit).
- **Absender-Übersicht im Dunkelmodus unlesbar** (hellgelber Grund, hellgraue Schrift). Hervorhebungsfarben gelten jetzt je Farbschema mit Kontrast mindestens 4,5:1.

### Neu
- Tipp-Kasten bei fehlgeschlagenem Verbindungstest (Anmeldung/Zugriff): „💡 Tipp für <Anbieter>: …“ mit Schritten und Link zur offiziellen Hilfeseite (GMX, WEB.DE, Gmail, iCloud, Yahoo, T-Online, Posteo; sonst der allgemeine Satz „Bitte prüfen Sie in der Hilfe Ihres Anbieters, ob der Zugriff für E-Mail-Programme (IMAP/SMTP) erlaubt ist.“ mit Link). Derselbe Tipp steht im Fehlerfeld der Übersicht, wenn ein Abruf mit Anmeldefehler scheitert.
- ALL-INKL unter „Server von Hand eintragen“: nur der KAS-Login wird eingegeben, Server `<KAS-Login>.kasserver.com`, IMAP 993 SSL, SMTP 465 SSL (Ausweich 587 STARTTLS), Hinweis „Ihr Webhosting-Paket muss IMAP unterstützen (einige ältere Pakete nicht).“ Keine Domain-Erkennung.
- Outlook.com, Hotmail, Live und Microsoft 365 als „nicht unterstützt“: kein Anmeldeversuch mit Passwort; Assistent und Testknopf zeigen „Outlook.com und Microsoft 365 erlauben Programmen wie BelegBot keine Anmeldung mit Passwort mehr. Bitte lassen Sie die Rechnungs-Mails an ein anderes Postfach weiterleiten (z. B. GMX, WEB.DE, Ihr Webhosting-Postfach).“ Eine vorhandene Einstellung mit Outlook lädt weiter und zeigt denselben Hinweis.

### Geändert
- Probelauf-Seite im Assistenten: statt „Trotzdem abschließen“ und gesperrtem „Weiter“ der Text „Noch keine Rechnungen gefunden – das ist bei einer neuen Einrichtung normal. Ab jetzt prüft BelegBot Ihr Postfach regelmäßig und sendet neue Rechnungen automatisch an DATEV.“ und „Weiter“ frei. Den Satz zu Ausnahmen gibt es nur, wenn Zeilen abgewählt wurden.
- DATEV-Zeilen: in der Absender-Übersicht grau mit „DATEV-Mitteilung – wird nie gesendet“, nie als rechnungsähnlich hervorgehoben; im Probelauf sind „Vorschau“, „Anlernen“, „Nie senden“ und „Von der Ausnahmeliste nehmen“ sichtbar gesperrt; der Status bleibt „DATEV-Mitteilung“; die Erklärung steht einmal („DATEV-Mitteilung – wird nie gesendet.“).
- Absender-Übersicht: Spaltenköpfe („Absender-Domain“, „Rechnungsähnlich“) immer ganz sichtbar.
- Schritt „Fertig“: je Belegtyp eine Zeile mit gekürzter Zieladresse („Rechnungseingang → ✓ a1b2c3d4-…001@…“, „Rechnungsausgang → – keine Adresse –“); fremde Adressen mit derselben Warnung wie auf der Kachel. „Kennwort für die Einrichtung“ heißt „Kennwort für Postfach-Einstellungen“.
- Schritt „Betrieb“: „Im Infobereich weiterlaufen, mit Windows starten“ zuerst und als Standard; „Hintergrundlauf alle N Stunden“ (Windows-Aufgabenplanung) ist eine Zusatzoption, für neue Einrichtungen aus („Nur nötig, wenn BelegBot nicht dauerhaft im Infobereich laufen soll.“). Bestehende Installationen bleiben unverändert.
- Serverdaten nach den offiziellen Hilfeseiten geprüft: Gmail sendet über `smtp.gmail.com` Port 587 STARTTLS (vorher 465 SSL). Die grauen Dauerhinweise unter der Serverzeile („Bei GMX muss …“) sind entfallen.

## 0.9.0 – 2026-12-14 (Stufe 2j, noch kein Release)

### Behoben
- **Schleife über DATEV-Mails verhindert (fest, nicht abschaltbar).** DATEV Unternehmen online bestätigt jeden Upload per Mail; BelegBot schlug eine solche Mail im Probelauf als „rechnungsähnlich“ vor, mit „Immer senden“ wäre eine Schleife entstanden. Mails, deren Absender (From, Reply-To, Return-Path, Sender) oder DKIM-Domain `datev.de` oder eine Subdomain davon ist, und Mails an oder von einer eigenen Zieladresse (Upload Mail, E-Rechnungspostfach) werden nie gesendet, nie vorgeschlagen und nie angelernt. Im Probelauf erscheinen sie grau als „DATEV-Mitteilung“ („DATEV-Mitteilung – wird nie gesendet“). Profile, „Immer senden“/„Als Rechnungsabsender anlernen“ (Probelauf, Absender-Übersicht, Profildialog) und die Ausnahmeliste heben das nicht auf; der Versuch endet mit „Mitteilungen von DATEV und Mails an oder von Ihren DATEV-Upload-Adressen sendet BelegBot nie, sonst würde jede Bestätigung von DATEV wieder an DATEV gehen (Schleife). Das lässt sich nicht abschalten.“ Zusätzlich prüft der Versand selbst den Absender noch einmal.
- **Protokoll aus dem Fenster.** Ein Abruf über „Jetzt senden“, den Takt im Infobereich oder den Einrichtungsbereich schrieb keine Zeile des Laufs in `belegbot.log`: Die Zeilen gingen nur an die Oberfläche; nur Kommandozeile und Hintergrundlauf schrieben sie ins Protokoll. Jetzt schreibt jeder Abruf „Abruf gestartet (…)“, jede Zeile des Laufs (Mailadressen gekürzt) und „Abruf beendet (…): <Anzahl je Status>“; jeder Start der Oberfläche schreibt „BelegBot 0.9.0 gestartet (Fenster)“ bzw. „(Infobereich)“.

### Neu
- Firmenkachel: Kurzzeile, z. B. „Ab 01.12.2026 · Eingang und Ausgang an DATEV“ (nur aktive Belegtypen; ohne Ziel „Ausgang: keine Adresse“), und Link „Bearbeiten“, der den Firmendialog **ohne Kennwort** öffnet. Ein gesetztes Kennwort schützt nur noch Technisches (Einstellungen mit Postfächern/Servern/Zugangsdaten, Firma löschen, Betriebs- und Programmeinstellungen, Ausnahmeliste; „Weitere Firma hinzufügen“, weil es ein Postfach anlegt).
- Warnung bei Zieladressen, die nicht zur Domain `uploadmail.datev.de` gehören: „Das ist keine DATEV-Upload-Mail-Adresse. Bitte die Adresse aus DATEV Unternehmen online, Belegtyp → Zieladresse, kopieren.“ – im Firmendialog und im Assistenten; Speichern erst nach „Trotzdem speichern“; im Betrieb ein Hinweis auf der Firmenkachel („⚠ Eine Zieladresse ist keine DATEV-Upload-Mail-Adresse. Bitte unter „Bearbeiten“ prüfen.“). Kein hartes Verbot (Testumgebungen).
- Probelauf: „Von der Ausnahmeliste nehmen“ für Zeilen „Ausnahme“ (Knopf und Kontextmenü).
- Rauchtest: „tray“ und „oberflaeche-dunkel“ verlangen die Protokollzeile „BelegBot x.y.z gestartet …“.

### Geändert
- Firmendialog: gespeicherte Adressen als Zeile „✓ Gespeichert: a1b2c3d4-…001@…“ (gekürzt) mit Knopf „Ändern“ statt grauem, abgeschnittenem Platzhalter; erst „Ändern“ zeigt das leere Eingabefeld (leer lassen = unverändert).
- Probelauf-Tabelle: Status kurz („Neu“, „Vorschlag“, „Ausnahme“, „Gesendet“, „DATEV-Mitteilung“, „Fehler“ …), die lange Erklärung als Tooltip und für die markierte Zeile unter der Tabelle; Status, Absender, Datei, Belegtyp und Postfach sind in der Breite begrenzt (voller Text im Tooltip), damit der Absender ohne Querscrollen lesbar bleibt.
- Die Kachel nennt „sendet Rechnungen ab …“ nicht mehr eigens; das steht jetzt immer in der Kurzzeile („Ab …“).

## 0.8.1 – 2026-12-14 (Stufe 2i-1, noch kein Release)

### Behoben (vorbeugend)
- PDF-Erzeugung: Im Probelauf eines gebauten 0.8.0 meldeten zwei Belege „Edge lieferte kein PDF (Exit 0)“ ohne jede Edge-Ausgabe. Der Fehler ließ sich danach weder beim Entwickler (40 Läufe mit dem gebauten Programm) noch beim Anwender wieder auslösen; eine Ursache ist nicht belegt. BelegBot wartet jetzt nach dem Ende von Edge auf die fertige, gültige PDF (Anfang `%PDF-`, Ende `%%EOF`, bis zum Zeitlimit von 60 s) und löscht die HTML-Datei erst danach. Beendet sich Edge mit Exit 0 ohne PDF und ohne jede Ausgabe, folgt genau ein neuer Versuch mit neuem Profilordner; scheitert auch er: „Edge hat sich zweimal ohne Ausgabe beendet und kein PDF erzeugt (Exit 0). Edge einmal öffnen und schließen, dann erneut versuchen.“ Jeder Fehlschlag schreibt Exit-Code, stdout und stderr von Edge ins Protokoll.

### Neu
- `BelegBot.exe --selbsttest-pdf`: schickt einen erfundenen Muster-Beleg auf demselben Weg wie einen echten Beleg durch Edge, schreibt „Selbsttest PDF bestanden: <n> Bytes“ ins Protokoll, Exit 0 nur bei gültiger PDF; die PDF wird danach gelöscht.
- Rauchtest: sechster Fall „pdf“ (`--selbsttest-pdf`, erwartet Exit 0 und die Protokollzeile mit Dateigröße).

### Geändert
- Hauptknopf der Übersicht „Jetzt abrufen“ → „Jetzt senden“, ebenso im Menü des Infobereichs und im Einrichtungsbereich (Knopf, Menü, Taste F5). „Erneut versuchen“ im Fehlerfall bleibt.
- Kopfzeile ohne doppeltes „BelegBot“: „Sendet Ihre Rechnungs-Mails automatisch an DATEV Unternehmen online.“
- „Was tun?“ ohne Verweis auf die Anleitung. Netzfehler: Der Grund nennt nur die Ursache („… Ihre Einstellungen wurden nicht verändert.“), „Was tun?“ nur die Schritte („Nichts tun – BelegBot versucht es um HH:MM Uhr von selbst noch einmal. Klappt es dann nicht: später oder in einem anderen Netz „Erneut versuchen“ wählen.“); die eigene Zeile „Nächster Versuch um …“ im Statusfeld entfällt (der Tooltip nennt die Uhrzeit weiter).

## 0.8.0 – 2026-12-14 (Stufe 2i, noch kein Release)

### Geändert
- **Ein fester Satz zum Ziel**: „BelegBot sendet Ihre Rechnungs-Mails automatisch an DATEV Unternehmen online.“ (Übersicht, Einrichtungsbereich, „Über BelegBot“); Kacheln „Belege diesen Monat an DATEV übermittelt“. Die Felder „Bezeichnung Ihrer Beratung“ und „Kontakt bei Fehlern“ sind aus Assistent (Schritt 8), Einrichtungsbereich und allen Anzeigen entfernt; gespeicherte Werte bleiben unverändert in der Einstellungsdatei, werden aber nicht mehr gelesen. Grauer Zustand: „Noch nicht eingerichtet – bitte über „Einstellungen“ (Zahnrad oben rechts) einrichten.“; Meldung bei unerwartetem Fehler ohne Kontakt.
- **Fehlerfeld**: Überschrift „Abruf fehlgeschlagen“; „Was tun?“ nennt einen konkreten Schritt je Fehlerart und verweist auf den neuen README-Abschnitt „Wenn ein Abruf fehlschlägt“. Nach einem Abruf mit Fehler erscheint nicht mehr „Fertig. Es gab nichts Neues.“
- Netzfehler im laufenden Betrieb (Verbindung abgelehnt, Zeitüberschreitung, Netz nicht erreichbar) melden „Keine Verbindung zum Postfach-Server. Häufig sperrt das Netzwerk den Zugang …“, ein nicht auflösbarer Servername „Keine Internetverbindung oder Server nicht gefunden.“ Der Hinweis auf Port und Verschlüsselung steht nur noch beim Testknopf der Einrichtung.
- Minimieren schickt das Fenster in den Infobereich, wenn „Im Infobereich weiterlaufen“ an ist; sonst normales Minimieren.
- „Zurück“ im Assistenten geht auch nach einem Wiedereinstieg (z. B. an Schritt 7) einen Schritt zurück; der Stand des Probelaufs bleibt erhalten.

### Neu
- Bei Netzfehlern genau ein automatischer neuer Versuch nach 5 Minuten („Nächster Versuch um HH:MM Uhr.“ im Statusfeld und Tooltip), ohne zusätzliche Benachrichtigung; danach gilt wieder der normale Takt.
- Die Einstellungen schließen sich nach 15 Minuten ohne Eingabe selbst (nicht gespeicherte Eingaben werden verworfen, Eintrag im Protokoll), damit der Takt im Infobereich nicht die ganze Nacht ruht. Solange sie offen sind, zeigen Statusfeld und Tooltip „Abruf pausiert“.

### Behoben
- Knöpfe schnitten im Fokus Buchstaben ab (Rand 1 px → 2 px bei gleicher Breite): Rand jetzt in jedem Zustand 2 px, Innenabstand 1 px kleiner; Test für alle Knopfarten und Zustände bei 100, 125 und 150 %.
- Lange Meldungen in der Statuszeile des Einrichtungsbereichs wurden abgeschnitten; sie brechen jetzt um.

## 0.7.1 – 2026-12-14 (Stufe 2h-1, noch kein Release)

### Behoben
- Fehlerfenster „In BelegBot ist ein unerwarteter Fehler aufgetreten …“ beim Umschalten des Farbschemas und nach einem Abruf: Die Abfrage der Aufgabenplanung (`schtasks`) lieferte im gebauten Programm keine Ausgabe (`None`), weil die deutsche Ausgabe (OEM-Codepage, z. B. „ü“) im Lesethread mit der Windows-Codepage scheiterte. Ausgaben von `schtasks` werden jetzt als Bytes gelesen und mit der OEM-Codepage dekodiert, fehlende Ausgaben gelten als leer, ein Startfehler wird gemeldet statt geworfen; scheitert die Abfrage trotzdem, zeigt die Übersicht „kein Hintergrundlauf“ und schreibt einen Protokolleintrag.
- Absturzfenster „Unhandled exception in script … 'NoneType' object has no attribute 'write'“ nach jedem geplanten Hintergrundlauf: Das Programm ohne Konsole hat keine Standardausgabe; Ausgaben der Kommandozeile (`--run`, `--version`, `--json`, Meldungen) gehen dann ins Protokoll. Jeder unerwartete Fehler im Kommandozeilen- und Hintergrundweg wird aufgefangen: Protokolleintrag, beim Hintergrundlauf eine Windows-Benachrichtigung („Der letzte Abruf ist mit einem Fehler abgebrochen …“), Exit-Code 1, nie ein Fenster.
- Aufrufe von `schtasks` und Edge laufen ohne Eingabekanal (`stdin` = DEVNULL); Edge-Ausgaben werden als UTF-8 mit Ersatzzeichen gelesen.

### Neu
- `scripts\rauchtest.ps1`: Rauchtest für das gebaute Programm nach jedem Bau (ohne Konsole, temporäre Datenordner, offscreen; `--version`, `--run --hintergrund`, `--tray`, Start im dunklen Farbschema).

## 0.7.0 – 2026-12-13 (Stufe 2h, noch kein Release)

### Neu
- **Stichtag je Firma** („Ab wann sollen Rechnungen gesendet werden?“, gespeichert als JJJJ-MM-TT): Mails, die vor dem Stichtag (00:00 Uhr Ortszeit) eingegangen sind, werden nie gesendet, nie im Probelauf gezeigt und nicht als Vorschlag geführt – in allen Abrufarten. Maßgeblich ist IMAP INTERNALDATE, sonst das Datum im Mail-Kopf; die IMAP-Suche beginnt beim späteren von Stichtag und Suchfenster, danach wird exakt gefiltert. Mails ohne eindeutige Firma gelten ab dem spätesten Stichtag.
- Abfrage im Assistenten oben auf der Probelauf-Seite (Schritt 7) und bei „Weitere Firma“: „Ab heute“ (Vorgabe), „Ab Anfang dieses Monats“, „Ab Anfang des vorigen Monats“, „Ab Datum …“ (nicht in der Zukunft, höchstens 12 Monate zurück), mit Erklärsatz.
- Einrichtungsbereich, Reiter „Firmen“: Stichtag in der Liste und beim Bearbeiten; früheres Datum nur nach Rückfrage, danach wieder „Probelauf offen“.
- Probelauf-Vorschau: Hinweiszeile „Gezeigt werden Rechnungen ab dem … Rechnungen, die schon in DATEV sind, bitte abwählen.“; Firmenkachel: „sendet Rechnungen ab …“, solange in diesem Monat nichts gesendet wurde.
- Einmalige Rückfrage „Mit Windows starten“ nach einer Aktualisierung (Einstellungen ohne Autostart-Feld und ohne vorhandenen Eintrag) statt stillem Eintrag.

### Geändert
- „Nächster Abruf“ in Statusfeld und Tooltip kommt aus dem Takt im Infobereich, wenn BelegBot dort läuft, sonst aus der Aufgabenplanung; ist beides aus: „Kein automatischer Abruf eingestellt“. Bei offenem Probelauf aller Firmen kein „nächster Abruf“.
- Bestehende Installationen: Stichtag je Firma = erster gesendeter Beleg laut Versandprotokoll, sonst der Tag des ersten Starts von 0.7.0; nichts wird dadurch rückwirkend gesendet.
- Datumsfelder sind im hellen und dunklen Schema gestaltet wie die übrigen Eingabefelder.

## 0.6.0 – 2026-12-13 (Stufe 2g, noch kein Release)

### Neu
- **Infobereich (Tray)**: Einstellung „Im Infobereich (unten rechts) weiterlaufen“ im Reiter „Betrieb“ (Gruppe „Infobereich (unten rechts)“) und im Assistenten, Schritt 8; Vorgabe an, auch für ältere Einstellungsdateien. Dann schließt das Fenster nur, BelegBot läuft als Symbol weiter (beim ersten Mal einmalige Windows-Benachrichtigung „BelegBot läuft im Infobereich weiter. Rechtsklick auf das Symbol für weitere Möglichkeiten.“). Ist sie aus, beendet Schließen wie bisher.
- Tray-Symbol: Beleg-Symbol mit Statuspunkt (grün = alles in Ordnung, orange = Probelauf offen oder Hinweis, rot = Fehler, grau = nicht eingerichtet). Tooltip „BelegBot – <Status in Worten> · letzter Abruf <Uhrzeit>“; das Menü nennt den Status ebenfalls in Worten.
- Rechtsklick-Menü: „Übersicht öffnen“ (fett, auch Doppel- oder Linksklick), „Jetzt abrufen“, „Einstellungen …“, „Beenden“. „Beenden“ beendet nur das Tray-Programm; die Windows-Aufgabe läuft weiter.
- Abruf tagsüber alle 15, 30 oder 60 Minuten (Vorgabe 30), solange BelegBot im Infobereich läuft, für alle eingerichteten und freigegebenen Firmen. Nicht während Einrichtungsbereich, Assistent oder ein anderes Dialogfenster offen ist, nicht vor dem ersten bestätigten Probelauf und nicht für Postfächer von Firmen mit offenem Probelauf. Probelauf-Sperre, Ausnahmeliste, Dublettenschutz und DKIM-Prüfung gelten unverändert.
- Benachrichtigung bei einem neuen Fehler (wie der Hintergrundlauf); optional „Bei gesendeten Belegen benachrichtigen“ (Vorgabe aus).
- „Mit Windows starten“ (nur bei eingeschaltetem Infobereich sichtbar, Vorgabe an): Eintrag „BelegBot“ unter `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` mit `"…\BelegBot.exe" --tray`, nur für den aktuellen Benutzer, ohne Administratorrechte. Ausschalten (oder Infobereich aus) entfernt den Eintrag. Der Start mit Windows öffnet kein Fenster, nur das Symbol.
- Nur ein BelegBot je Benutzer: Ein zweiter Start (z. B. Doppelklick auf die EXE) öffnet die Übersicht des laufenden Programms.
- Umschalter Hell/Dunkel (Sonne/Mond) in der Kopfzeile der Übersicht, links neben „Einstellungen“, ohne Kennwort. Speichert „Hell“ bzw. „Dunkel“; von „Wie Windows“ aus wechselt er auf das Gegenteil des angezeigten Schemas.
- Hinweis „N E-Rechnungen bitte selbst in DATEV hochladen“ in der Übersicht (oranges Feld, nur bei mindestens einem Eintrag) mit Knopf „Anzeigen“ (Liste nur lesen, ohne Kennwort).

### Geändert
- Gemeinsame Sperre für Tray-Takt, „Jetzt abrufen“, Einrichtungsbereich und geplanten Lauf: Sperrdatei `lauf.lock` im Datenordner mit Prozess-ID, Zeitstempel und Auslöser. Wer sie nicht bekommt, überspringt den Lauf still mit Protokolleintrag. Verwaiste Sperren (Prozess beendet oder 30 Minuten ohne Lebenszeichen) werden aufgeräumt.
- Liste „Bitte manuell in DATEV hochladen“ im Einrichtungsbereich jetzt im Reiter „Protokoll“ als Tabelle (Datum, Absender, Betreff, Grund) ohne Eingaberahmen, mit Erklärsatz und Knopf „Erledigt“. Erledigte Einträge kommen auch bei späteren Abrufen nicht wieder; welche Mails dort landen, ist unverändert. Ältere Zustandsdateien bleiben lesbar.
- Mengen in ganzen Wörtern statt „Beleg(e)“: „keine Belege“, „1 Beleg“, „3 Belege“ (ebenso Rechnung, Zieladresse, Profil, Ausnahme, Zeile, Stunde).

## 0.5.0 – 2026-12-13 (Stufe 2f, noch kein Release)

### Neu
- Neues Aussehen nach den Designvorlagen, in Qt umgesetzt. Übersicht mit Kopfzeile (Beleg-Symbol, „BelegBot“, „Sendet Ihre Rechnungs-Mails automatisch an …“, Knopf „Einstellungen“), großem Statusfeld (grün, orange, rot oder grau, mit Symbol, Titel, letztem und – bei eingeschaltetem Hintergrundlauf – nächstem Abruf und „Jetzt abrufen“), Firmen als Kacheln im Zweierraster mit Etikett (Aktiv, Probelauf offen, Fehler, Noch kein Abruf) und Monatszahl, gestrichelter Kachel „Weitere Firma hinzufügen“ und Fußzeile „Über BelegBot (F1)“ mit Version.
- Link „Probelauf jetzt starten“ auf der Kachel einer Firma mit offenem Probelauf: öffnet die Einstellungen (mit Kennwort, falls festgelegt) und den Probelauf nur dieser Firma.
- Fehlerzustand: Grund zuerst und genau einmal, darunter abgesetzt „Was tun?“ mit dem Kontakt bei Fehlern; Hauptknopf „Erneut versuchen“; „Details anzeigen“ klappt die technischen Einzelheiten auf. Die doppelte Zeile unter dem Knopf entfällt.
- Assistent (Haupt-Assistent und „Weitere Firma“) mit Schrittliste links (erledigt mit Häkchen, aktueller Schritt hervorgehoben, Klick springt zu bereits besuchten Schritten zurück), Beschriftungen über den Feldern und Fußleiste mit „Abbrechen“, „Zurück“, „Weiter“. Bei hoher Windows-Skalierung scrollt der Inhalt.
- Hinweis unter dem Kennwortfeld im Postfach-Schritt: „Verwenden Sie wenn möglich ein App-Passwort Ihres Mailanbieters statt Ihres normalen Kennworts. Es lässt sich jederzeit einzeln widerrufen.“
- Farbschema „Wie Windows“ (Vorgabe), „Hell“, „Dunkel“ im Reiter „Betrieb“ (Gruppe „Darstellung“). Wechsel ohne Neustart; „Wie Windows“ folgt auch einem Umschalten von Windows zur Laufzeit. Neues Feld `farbschema` in den Einstellungen; fehlt es (bis 0.4.4), gilt „Wie Windows“.
- Alle Farben an einer Stelle (`belegbot/ui/theme.py`), zwei vollständige Paletten samt Stylesheet für Felder, Kästchen, Menüs, Tooltips, Tabellen, Auswahl, Bildlaufleisten und Meldungen. Einige Farbtöne der Vorlagen leicht angepasst, damit Ränder und große Zahlen mindestens 3:1 erreichen.

### Geändert
- Sichtbare Texte sagen einheitlich „Übersicht“ (z. B. „Mit „Fertig“ öffnet sich die Übersicht.“).
- Neue Programmdateien `assets/beleg.svg`, `assets/pfeil_hoch.svg`, `assets/pfeil_runter.svg` (werden beim Start mitgeprüft).

## 0.4.4 – 2026-12-13 (Stufe 2e-4, noch kein Release)

### Neu
- Knopf „Einstellungen“ mit Zahnrad (kleine SVG im Paket unter `assets/`) oben rechts in der Übersicht. Er öffnet den Einrichtungsbereich wie Strg+Umschalt+E (bleibt erhalten): mit Kennwortabfrage, falls festgelegt, sonst direkt; vor abgeschlossener Einrichtung führt er in den Assistenten.
- „Weitere Firma hinzufügen …“ in der Übersicht (unter den Firmen) und im Reiter „Firmen“: kurzer Assistent nur für die neue Firma (Name, Postfach neu oder vorhandenes mit eigener Empfängeradresse mitbenutzen, Zieladressen, Vorlagen, Probelauf nur für diese Firma, Zusammenfassung). Er verwendet dieselben Seiten und Prüfungen wie der Haupt-Assistent. Bis zum bestätigten Probelauf bleibt alles im Speicher; Abbrechen legt nichts an.
- Probelauf vor dem ersten Senden je Firma: Neue Firmen (Assistent oder „Neu“ im Reiter „Firmen“) senden erst nach einem bestätigten Probelauf. Bis dahin zeigt die Übersicht „◇ Noch nicht aktiv – der Probelauf für diese Firma steht noch aus“, und Hintergrundlauf und „Jetzt abrufen“ halten ihre Belege zurück. Neues Feld `probelauf_offen` je Firma; fehlt es (Einstellungen bis 0.4.3), gilt der Probelauf als bestätigt.
- Programmdateien werden beim Start geprüft (`vorlagen.json`, Symbole unter `assets`). Fehlt etwas oder ist es nicht lesbar: „Die Programmdateien von BelegBot sind unvollständig. Bitte installieren Sie BelegBot neu.“ mit Kontakt bei Fehlern statt Absturz; Einstellungen bleiben unverändert.
- Letzter Auffang für unerwartete Fehler (`sys.excepthook` und Start der Oberfläche): verständliche Meldung statt des Python-Fensters, Einzelheiten ins Protokoll (Mailadressen gekürzt).
- Bauen: Läuft BelegBot noch aus dem Zielordner, bricht `belegbot.spec` vor dem Löschen mit klarer Meldung ab (`scripts/build_guard.py`).

### Behoben
- Ein mit Fehler abgebrochener Abruf ließ die Ampel grün („Alles in Ordnung“) und zeigte den Ausnahmetext (z. B. „[Errno 2] … vorlagen.json“) als Meldung. Jetzt: rote Ampel mit Klartext „Der letzte Abruf ist mit einem Fehler abgebrochen. Neue Rechnungen wurden dabei nicht oder nicht vollständig gesendet.“ und Kontakt. Technische Einzelheiten nur im Protokoll und unter „Details anzeigen“. Gilt auch für den Hintergrundlauf (Benachrichtigung mit demselben Klartext). Ein gerade laufender anderer Abruf zählt nicht als Fehler.

### Geändert
- Texte, die nur das Tastenkürzel nannten, nennen jetzt auch den Knopf „Einstellungen“ (Kennwortseite und Ende des Assistenten, „Kennwort entfernen“, `--einrichtung-kennwort-zuruecksetzen`). Der Satz zu weiteren Firmen (Ende des Assistenten, Reiter „Firmen“) verweist auf „Weitere Firma hinzufügen“.

## 0.4.3 – 2026-12-13 (Stufe 2e-3, noch kein Release)

### Behoben
- Häkchen-Kästchen waren bei dunklem Windows-Farbschema komplett schwarz, auch angehakt. Ursache: Fusion übernahm die dunkle Palette von Windows (Kästchenfüllung = Rolle „Base“, dunkel), das Stylesheet setzte aber dunkle Schrift, und das Kästchen war nur in der Größe gestaltet.

### Geändert
- BelegBot sieht unabhängig vom Windows-Farbschema immer gleich (hell) aus: vollständige helle Palette für alle Rollen und Gruppen (aktiv, inaktiv, gesperrt) und, ab Qt 6.8, das helle Farbschema. Gilt für Übersicht, Assistent, Einrichtungsbereich und alle Dialoge.
- Kästchen und Optionsfelder überall gestaltet (auch Häkchen in Tabellen): weiß mit grauem Rand (Kontrast 3,45:1), angehakt dunkelblau mit weißem Häkchen bzw. Punkt (8,39:1), gesperrt hellgrau mit gestricheltem Rand, Tastaturfokus mit dunklem Rand. Häkchen und Punkt liegen als kleine SVG im Paket (`assets/`), nichts kommt aus dem Netz.
- Kontextmenüs, Tooltips, aufgeklappte Auswahllisten und die Menüleiste sind fest hell; markierte Zeilen sind dunkelblau mit weißer Schrift statt der Windows-Akzentfarbe.
- Hinweis in der Einzahl: „1 Beleg aus dem Probelauf wird nicht gesendet. BelegBot schickt ihn auch später nicht nach. Sie können ihn unter Einrichtung → Ausnahmen wieder freigeben.“
- Probelauf im Einrichtungsbereich wie im Assistenten: Auch eine ohne Auswahl bestätigte Vorschau (Knopf „Ohne Senden bestätigen“) trägt die nicht gesendeten Belege auf die Ausnahmeliste ein, mit demselben Hinweis; nur Schließen oder Abbrechen trägt nichts ein.
- Mehrere Firmen auffindbar: Satz in der Zusammenfassung des Assistenten und Erklärtext im Reiter „Firmen“.
- „Firma zuordnen …“ ist nur bei einer nicht eindeutigen Zeile bedienbar (sonst gesperrt mit Hinweis), bei nur einer Firma gar nicht zu sehen. Auch die übrigen Kontextmenü-Einträge sind gesperrt, wenn sie in der markierten Zeile nichts bewirken würden.
## 0.4.2 – 2026-12-13 (Stufe 2e-2, noch kein Release)

### Geändert
- Im Probelauf nicht gesendete Belege werden nicht nachgeschickt: Wird die Vorschau mit „Senden“ oder „Trotzdem abschließen“ abgeschlossen (im Assistenten und im Probelauf des Einrichtungsbereichs), kommen alle angezeigten, sendefähigen, aber nicht gesendeten Belege einzeln auf die Ausnahmeliste (Beschriftung „im Probelauf nicht gesendet“, derselbe Schlüssel wie „Nie senden“, nicht der Absender). Vorschläge, Beigaben, Dubletten und Ähnliches werden nicht eingetragen, vorhandene Einträge nicht doppelt.
- Vorher ein Hinweis mit Anzahl („… werden nicht gesendet. BelegBot schickt sie auch später nicht nach. Sie können sie unter Einrichtung → Ausnahmen wieder freigeben.“) mit „Fortfahren“ und „Zurück zur Vorschau“; bei 0 betroffenen Belegen kein Hinweis. Nur geschlossene Vorschau trägt nichts ein.
- Hinweistext in Schritt 7 an das neue Verhalten angepasst.
## 0.4.1 – 2026-12-13 (Stufe 2e-1, noch kein Release)

### Geändert
- Probelauf im Assistenten ohne Sackgasse: Die Einrichtung ist abgeschlossen, sobald der Probelauf gelaufen und bestätigt ist, auch ohne Treffer oder ohne Versand. Bei 0 Treffern erscheint „Es wurden derzeit keine Rechnungs-Mails gefunden. Das ist bei einem neuen Postfach normal; BelegBot sucht künftig automatisch weiter.“ mit „Trotzdem abschließen“; danach geht es mit Schritt 8 weiter. Einstellungen, die an Schritt 7 hingen, können so abschließen.
- Gesperrte Knöpfe sehen deutlich anders aus (hell, graue Schrift, gestrichelter Rand), auch „Jetzt abrufen“; Kontrast gesperrt ≥ 3:1, aktiv ≥ 4,5:1, per Test geprüft.
- „Zurück“ ist in Schritt 1 des Assistenten nie bedienbar.
- Neuer Haftungshinweis im README, im Über-Dialog und in Schritt 1. Mit der Bestätigung wird eine Kennung der Fassung gespeichert (haftung_fassung, SHA-256); weicht sie ab, auch bei Einstellungen aus 0.3.x und 0.4.0, wird beim nächsten Öffnen der Einrichtung einmal neu bestätigt. Die Übersicht zeigt dafür kein Fenster.

### Entfernt
- Der nicht mehr aufgerufene eigene Haftungsdialog (HaftungDialog) und sein Test.
## 0.4.0 – 2026-12-13 (Stufe 2e, noch kein Release)

### Neu
- Einrichtungs-Assistent für den ersten Durchgang: neun Schritte (Willkommen mit Haftungshinweis, Kennwort, Firma, Postfach mit Verbindungstest, Zieladressen, Absender, Probelauf, Betrieb, Fertig), große Schrift, „Zurück“/„Weiter“, ganz per Tastatur, Namen für Bildschirmleser. Startet anstelle der Übersicht, solange die Einrichtung offen ist; Abbrechen speichert den Stand, der nächste Start beginnt an der ersten offenen Stelle. Einstellungen aus 0.3.x steigen beim ersten offenen Schritt ein.
- Kennwort für den Einrichtungsbereich freiwillig; im Reiter „Betrieb“ nachträglich festlegen, ändern oder entfernen. Ohne Kennwort öffnet Strg+Umschalt+E die Einrichtung direkt.
- Einstellung „Bezeichnung Ihrer Beratung“ mit Beispielen und Live-Vorschau, im Assistenten und im Reiter „Betrieb“. Alle Sätze in Übersicht, Einrichtungsbereich, Über-Dialog und Portal-Hinweis verwenden sie, immer nach „an“ oder „für“.
- Ampel der Übersicht mit vier Zuständen, je mit Symbol und Text: grau „Noch nicht eingerichtet – bitte wenden Sie sich an …“, blau „Noch kein Abruf“, grün „Alles in Ordnung“ (nur nach Abruf ohne offenen Fehler), rot „Bitte prüfen lassen“.

### Geändert
- „Jetzt abrufen“ ist erst nach abgeschlossener Einrichtung aktiv, vorher ausgegraut mit Erklärung darunter.
- Links mit fester Farbe (#1D4E89, unterstrichen), auch im besuchten Zustand; vorher konnte die Systemfarbe (z. B. Rosa) schlecht lesbar sein. Kontrast von Link- und Ampelfarben ≥ 4,5:1, per Test geprüft.
- Fehlermeldung der Übersicht: „Bitte wenden Sie sich an …“, darunter der Kontakt.
- Der Haftungshinweis wird bei der ersten Einrichtung im Assistenten bestätigt (Schritt 1) statt in einem eigenen Dialog nach dem Kennwort.

## 0.3.1 – 2026-12-12 (Stufe 2c-1, noch kein Release)

### Neu
- Haftungshinweis (fester Wortlaut, eine Konstante in `belegbot/config.py`) im README (Abschnitt „Haftung“), im Dialog „Über BelegBot“ und einmalig vor dem Einrichtungsbereich: Weiter erst mit Häkchen „Ich habe den Hinweis gelesen“, Zeitpunkt in den Einstellungen (`haftung_bestaetigt`). Einstellungen aus 0.3.0 werden beim nächsten Öffnen des Einrichtungsbereichs einmal gefragt.
- „Über BelegBot“ auch aus der Übersicht erreichbar (Link unten im Fenster und F1), ohne zusätzlichen Knopf und ohne Fenster beim Start.
- `SECURITY.md`: Sicherheitslücken vertraulich über GitHubs „Report a vulnerability“ melden, ohne zugesagte Reaktionszeit.
- Paketprüfung mit `pip-audit` gegen `requirements.txt` in `ci.yml` und `build.yml` (`scripts/pip_audit_check.py`); Ausnahmen nur in `.pip-audit-ignore.txt` mit Begründung je Eintrag (anfangs leer).
- `.github/dependabot.yml`: wöchentliche Vorschläge für pip und GitHub Actions, höchstens 5 offen.

## 0.3.0 – 2026-12-11 (Stufe 2b, noch kein Release)

### Neu
- Ebene „Firma“: eigene Zieladressen je Belegtyp, Vorlagenauswahl und optionales E-Rechnungspostfach je Firma; Postfach fest einer Firma zugeordnet oder gemeinsam genutzt, mit Empfänger-/Alias-Zuordnung; Firmenregel im Suchprofil. Nicht eindeutige Mails werden nicht gesendet, sondern im Probelauf zur Auswahl gestellt („Firma zuordnen …“); die Antwort wird je Mail oder je Absender gemerkt. Dublettenschutz bleibt firmenübergreifend.
- Übernahme der Einstellungen aus 0.2.0 in „Firma 1“ beim ersten Start, mit Sicherung der alten Datei (`config.vor-0.3.0-<Zeitstempel>.json`); Zieladressen und E-Rechnungspostfach werden im Anmeldeinformationsspeicher übernommen.
- Übersicht als Startfenster: große Schrift, keine Menüs, Ampel und Monatszähler je Firma, letzter Abruf, „Jetzt abrufen“, Liste „bitte manuell hochladen“, Fehler in klaren Worten mit Kontakt; Namen für Bildschirmleser.
- Einrichtungsbereich nur über Strg+Umschalt+E, geschützt durch ein Kennwort (nur Hash mit Salz, PBKDF2-SHA256). Zurücksetzen über `--einrichtung-kennwort-zuruecksetzen`.
- Reiter „Betrieb“: Kontakt, Hintergrundlauf über die Windows-Aufgabenplanung (je Benutzer, ohne Administratorrechte), Rückläuferliste, Kennwort ändern.
- `--hintergrund`: Windows-Benachrichtigung nur bei neuem Fehler; Laufsperre gegen gleichzeitige Abrufe (Rückgabewert 3).
- Rückläufer von DATEV werden im Postfach erkannt und als rote Ampel mit Grund gezeigt; Muster als „ungeprüft“ gekennzeichnet.
- E-Rechnungspostfach: grauer Platzhalter statt vorbelegter Adresse, Plausibilitätsprüfung beim Speichern, Knopf „Test-XRechnung senden“ mit erfundener Muster-XRechnung, Hinweis zu Anbieter-Portalen.
- Build-Workflow `.github/workflows/build.yml` (Tag `v*` oder per Hand, Artefakt, ohne Signatur und Release).
- Vorbereitung der Veröffentlichung: `docs/VEROEFFENTLICHUNG.md` und `scripts/veroeffentlichen.ps1` (nicht ausgeführt).

### Geändert
- Ruhiges, kontrastreiches Erscheinungsbild für Übersicht und Einrichtungsbereich.
- Belegtypen haben keine Zieladresse mehr; die Adresse gehört zur Firma.
- Konfiguration: Schema 2 (`firmen`, `zuordnungen`, `einrichtung_hash`, `hintergrund_stunden`).

## 0.2.0 – 2026-12-11 (Stufe 2a, noch kein Release)

### Neu
- Erkennung in drei Ebenen: Vorlagen-Bibliothek als Datei (`belegbot/data/vorlagen.json`, je Wert mit Quelle oder „ungeprüft“), je Postfach an- oder abwählbar (Vorgabe: alle an); eigene Suchprofile; Auffangnetz „Vorschläge“ für rechnungsähnliche Mails ohne Profiltreffer. Vorschläge werden nie automatisch gesendet.
- Echtheitsprüfung: Ein Profiltreffer zählt nur bei `dkim=pass` für die Absender-Domain im obersten `Authentication-Results`-Kopf; sonst wird die Mail nur vorgeschlagen. Je Profil abschaltbar („Echtheit prüfen (DKIM)“).
- Absender-Übersicht je Postfach: nur Kopfzeilen, Zeitraum einstellbar (Vorgabe 90 Tage), nach Domain gruppiert mit Anzahl und Beispiel-Betreffs, Rechnungsähnliches hervorgehoben. „Als Rechnungsabsender anlernen“ und „Nie senden“ per Knopf und Rechtsklick, ebenso in der Probelauf-Vorschau.
- „Profil testen“ zeigt die Treffer eines Profils im Zeitraum, mit Echtheitsprüfung.
- E-Rechnungen im Anhang: ZUGFeRD-/Factur-X-Erkennung (eingebettete XML, Profil aus XMP; MINIMUM und BASIC WL sind keine E-Rechnung); Abgleich gleicher Rechnungen über Nummer, Datum und Bruttobetrag; optionales E-Rechnungspostfach je Postfach (Vorgabe aus, Adresse nur im Windows-Anmeldeinformationsspeicher). XML geht einzeln und byte-gleich dorthin; liegt dieselbe Rechnung als PDF bei, wird das PDF nicht gesendet.

### Geändert
- Zertifikate: IMAP, SMTP und die Online-Suche nach Servereinstellungen prüfen über den Windows-Zertifikatsspeicher (truststore), Rückfall auf certifi. Die Prüfung lässt sich nicht abschalten.
- Verschlüsselungsfehler werden im Klartext unterschieden (Zertifikat nicht vertrauenswürdig, Name passt nicht, Port oder Verschlüsselungsart falsch, Zeitüberschreitung) statt einer pauschalen Meldung.
- Leak-Gate: Die Sperrliste steht nicht mehr als Hashes im Code, sondern im Klartext in `.leak-deny.local` (nicht versioniert) bzw. im CI-Secret `LEAK_DENY`. Fehlt beides, warnt das Gate, bricht aber nicht ab.
- Die festen Profil-Vorlagen im Code (`PROFILE_TEMPLATES`) sind durch die Bibliothek ersetzt.

### Abhängigkeiten
- Neu im Programm: truststore, certifi, pypdf.
