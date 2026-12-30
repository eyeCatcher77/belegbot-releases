![BelegBot: Rechnungen aus dem Postfach automatisch an DATEV Unternehmen online. Keine offizielle DATEV-Software, ein privates Hobbyprojekt.](belegbot-github.png)

# BelegBot

BelegBot sucht in Ihrem Rechnungspostfach nach Rechnungen und sendet sie an DATEV Unternehmen online. Steht eine Rechnung nur als Text in der E-Mail, macht BelegBot vorher ein PDF daraus.

**Keine offizielle DATEV-Software.** BelegBot ist ein privates Hobbyprojekt, kostenlos und ohne Gewähr.

## Herunterladen

**[Neueste Version herunterladen](https://github.com/eyeCatcher77/belegbot-releases/releases/latest)**: Klicken Sie dort unter „Assets“ auf die Datei, die mit `BelegBot-Setup` beginnt.

Beim ersten Start zeigt Windows möglicherweise „Der Computer wurde durch Windows geschützt“. Das liegt daran, dass der Installer kein kostenpflichtiges Zertifikat hat. Laden Sie BelegBot nur von dieser Seite herunter.

## Das brauchen Sie

- einen PC mit Windows 10 oder 11 (64 Bit)
- DATEV Unternehmen online mit eingerichtetem „Upload Mail“
- ein E-Mail-Postfach mit IMAP-Zugang. Postfächer von Outlook.com und Microsoft 365 werden nicht unterstützt.

## Welches Postfach?

**Bitte kein privates Postfach verbinden.** Sonst können auch private Rechnungen bei Ihrer Steuerkanzlei landen. Am besten nehmen Sie ein eigenes Postfach nur für Rechnungen, zum Beispiel rechnung@, rechnungen@ oder invoice@ Ihrer Firma.

## So arbeitet BelegBot

1. Ein Assistent führt Sie durch die Einrichtung.
2. Im Probelauf sehen Sie, welche Rechnungen BelegBot gefunden hat. Gesendet wird erst, wenn Sie zustimmen.
3. Danach sieht BelegBot auf Wunsch regelmäßig nach neuen Rechnungen. Automatisch gesendet wird nur, was von einem Absender kommt, den Sie festgelegt haben, und dessen Echtheit sich prüfen lässt.

Mahnungen, Lieferscheine, Angebote und Ähnliches sendet BelegBot nicht. Ihre E-Mails bleiben unverändert im Postfach.

## Updates

BelegBot sucht einmal am Tag hier nach einer neuen Version. Das lässt sich abschalten. Installiert wird nur, wenn Sie zustimmen und das Update eine gültige Unterschrift des Entwicklers trägt.

## Fehler gefunden oder eine Idee?

Schreiben Sie es gern unter [Issues](https://github.com/eyeCatcher77/belegbot-releases/issues). Dafür brauchen Sie ein kostenloses GitHub-Konto.

**Dort kann jeder mitlesen.** Bitte keine Rechnungen, E-Mail-Adressen, Upload-Adressen, Passwörter oder Kundennamen eintragen, auch nicht auf Bildern.

BelegBot entsteht in der Freizeit. Es gibt keinen Anspruch auf Support, und eine Antwort kann dauern.

## Haftung

BelegBot ist kostenlos und wird ohne Gewähr bereitgestellt. Bitte prüfen Sie selbst, welche Belege an DATEV Unternehmen online übermittelt werden, und bewahren Sie die Original-E-Mails auf. BelegBot ersetzt keine Steuer- oder Rechtsberatung. Für Schäden durch unsachgemäße Nutzung, eine fehlerhafte eigene Einrichtung oder eigene Änderungen am Programm wird keine Haftung übernommen. Im Übrigen besteht eine Haftung nur im gesetzlich vorgeschriebenen Umfang, insbesondere bei Vorsatz und grober Fahrlässigkeit.

## Lizenz und Datenschutz

MIT-Lizenz, siehe [LICENSE](LICENSE). BelegBot beruht auf UniversalInvoiceMail von Lukas Geiger. Hinweise zu den mitgelieferten Paketen stehen in [NOTICE](NOTICE), die Datenschutzerklärung in [DATENSCHUTZ.md](DATENSCHUTZ.md). In diesem Repository liegen nur die fertigen Programme, nicht der Quelltext.

DATEV ist eine Marke der DATEV eG. BelegBot ist kein Produkt der DATEV eG.
