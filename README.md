![BelegBot: Rechnungen aus dem Postfach automatisch an DATEV Unternehmen online. Keine offizielle DATEV-Software, ein privates Hobbyprojekt.](belegbot-github.png)

# BelegBot

BelegBot sucht in Ihrem Rechnungspostfach nach Rechnungen und sendet sie an DATEV Unternehmen online. Steht eine Rechnung nur als Text in der E-Mail, macht BelegBot vorher ein PDF daraus.

**Keine offizielle DATEV-Software.** BelegBot ist ein privates Hobbyprojekt, kostenlos und ohne Gewähr.

### [⬇ BelegBot 0.20.0 für Windows herunterladen](https://github.com/eyeCatcher77/belegbot-releases/releases/download/v0.20.0/BelegBot-Setup-0.20.0.exe)

Installer für Windows 10 und 11 (64 Bit), 48 MB. Der Download startet sofort. [Alle Versionen](https://github.com/eyeCatcher77/belegbot-releases/releases)

### [📖 Anleitung mit Bildern öffnen](https://eyecatcher77.github.io/belegbot-releases/)

Zum Durchklicken: installieren, einrichten, aktualisieren und entfernen.

![Ablauf in drei Stationen: Die Rechnung kommt im Rechnungspostfach an. BelegBot findet und prüft sie auf Ihrem PC und macht aus reinem Mailtext ein PDF. Jedes PDF geht als eigene E-Mail an Ihre Upload-Adresse bei DATEV Unternehmen online.](bilder/ablauf.png)

BelegBot läuft auf Ihrem PC und sendet über Ihr eigenes Postfach. Ihre E-Mails bleiben unverändert im Postfach.

## Was wird gesendet?

![Entscheidungsweg mit drei Fragen. Erstens: Ist es eine Rechnung? Bei Nein wird nicht gesendet, bei Unklar gibt es nur einen Vorschlag. Zweitens: Ist der Absender freigegeben? Bei Nein nur ein Vorschlag. Drittens: Ist die E-Mail wirklich von ihm? Wenn nicht sicher, nur ein Vorschlag. Dreimal Ja: Die Rechnung wird automatisch gesendet.](bilder/entscheidung.png)

Für bekannte Anbieter bringt BelegBot Vorlagen mit. Sie sind anfangs eingeschaltet und lassen sich abwählen. Alle anderen Absender geben Sie selbst frei.

| Dokument | Was passiert |
|---|---|
| Rechnung oder Gutschrift als PDF, auch ZUGFeRD | wird gesendet |
| Rechnung nur im Text der E-Mail | wird als PDF gesendet |
| Scan ohne lesbaren Text | nur ein Vorschlag |
| Mahnung, Angebot, Auftragsbestätigung, Lieferschein, Vertrag | wird nicht gesendet |
| E-Rechnung nur als XML-Datei, z. B. XRechnung | geht an Ihr E-Rechnungspostfach, wenn Sie eines eingetragen haben. Sonst laden Sie sie selbst hoch. |

„Wird gesendet“ gilt, wenn auch die Fragen 2 und 3 mit Ja beantwortet sind. BelegBot kann sich irren. Sehen Sie deshalb den Probelauf durch.

## Welches Postfach?

**Bitte kein privates Postfach verbinden.** Sonst können auch private Rechnungen bei Ihrer Steuerkanzlei landen. Am besten nehmen Sie ein eigenes Postfach nur für Rechnungen, zum Beispiel rechnung@, rechnungen@ oder invoice@ Ihrer Firma.

## Einrichtung

![Vier Schritte: Installieren, Einrichten, Probelauf ansehen, Laufen lassen.](bilder/start.png)

Ein Assistent führt Sie durch die Einrichtung. Jeden Schritt zeigt die [Anleitung mit Bildern](https://eyecatcher77.github.io/belegbot-releases/#schritt-6).

![Der Assistent beim Schritt „Postfach“, mit dem Hinweis, kein privates Postfach zu verbinden. Die Adresse im Bild ist erfunden.](bilder/assistent-postfach.png)

Im ersten Probelauf sehen Sie, was BelegBot gefunden hat. Gesendet wird nur, was Sie anhaken:

![Der Probelauf mit einer Liste gefundener Belege zum Anhaken. Alle Angaben im Bild sind erfunden.](bilder/probelauf.png)

Sie legen auch fest, ab welchem Tag Rechnungen gesendet werden. Ältere bleiben unberührt, damit in DATEV nichts doppelt ankommt.

Alle Einzelheiten zu Einstellungen, Betrieb und Fehlermeldungen stehen in [Technik und Einzelheiten](docs/TECHNIK.md).

## Das brauchen Sie

- einen PC mit Windows 10 oder 11 (64 Bit) und Microsoft Edge
- DATEV Unternehmen online mit eingerichtetem „Upload Mail“ und freigeschalteter Absenderadresse
- ein E-Mail-Postfach mit IMAP-Zugang. Postfächer von Outlook.com und Microsoft 365 werden nicht unterstützt.

## Warnung von Windows

Beim ersten Start zeigt Windows möglicherweise „Der Computer wurde durch Windows geschützt“. Das liegt daran, dass der Installer kein kostenpflichtiges Zertifikat hat. Laden Sie BelegBot nur von dieser Seite herunter.

## Updates

BelegBot sucht einmal am Tag hier nach einer neuen Version. Das lässt sich abschalten. Installiert wird nur, wenn Sie zustimmen und das Update eine gültige Unterschrift des Entwicklers trägt.

## Fehler gefunden oder eine Idee?

Schreiben Sie es gern unter [Issues](https://github.com/eyeCatcher77/belegbot-releases/issues). Dafür brauchen Sie ein kostenloses GitHub-Konto.

**Dort kann jeder mitlesen.** Bitte keine Rechnungen, E-Mail-Adressen, Upload-Adressen, Passwörter oder Kundennamen eintragen, auch nicht auf Bildern.

Eine Sicherheitslücke bitte nicht dort melden, sondern vertraulich, wie in [SECURITY.md](SECURITY.md) beschrieben.

BelegBot entsteht in der Freizeit. Es gibt keinen Anspruch auf Support, und eine Antwort kann dauern.

## Haftung

BelegBot ist kostenlos und wird ohne Gewähr bereitgestellt. Bitte prüfen Sie selbst, welche Belege an DATEV Unternehmen online übermittelt werden, und bewahren Sie die Original-E-Mails auf. BelegBot ersetzt keine Steuer- oder Rechtsberatung. Für Schäden durch unsachgemäße Nutzung, eine fehlerhafte eigene Einrichtung oder eigene Änderungen am Programm wird keine Haftung übernommen. Im Übrigen besteht eine Haftung nur im gesetzlich vorgeschriebenen Umfang, insbesondere bei Vorsatz und grober Fahrlässigkeit.

## Quelltext, Lizenz und Datenschutz

Der Quelltext, die fertigen Programme und die Updates liegen in diesem Repository. Wie Sie BelegBot selbst bauen, steht in [Technik und Einzelheiten](docs/TECHNIK.md#selbst-bauen).

MIT-Lizenz, siehe [LICENSE](LICENSE). BelegBot beruht auf UniversalInvoiceMail von Lukas Geiger. Hinweise zu den mitgelieferten Paketen stehen in [NOTICE](NOTICE), die Datenschutzerklärung in [DATENSCHUTZ.md](DATENSCHUTZ.md).

DATEV ist eine Marke der DATEV eG. BelegBot ist kein Produkt der DATEV eG.
