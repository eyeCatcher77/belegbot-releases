# Den Quelltext veröffentlichen

Entwickelt wird in einem privaten Repository. Öffentlich ist `eyeCatcher77/belegbot-releases`: Dort liegen der Quelltext, die fertigen Programme und die Updates. Je Version kommt der geprüfte Stand als **ein** Commit dorthin, ohne die Historie der Entwicklung. Das Release derselben Version zeigt danach auf genau diesen Commit.

Das Skript `scripts\veroeffentlichen.ps1` klont nicht, pusht nicht und legt nichts bei GitHub an. Es bereitet den Commit lokal vor und nennt den Befehl zum Pushen. Was gepusht ist, lässt sich nicht zuverlässig zurückholen.

In den Beispielen liegt das Projekt in `C:\Projekte\BelegBot` und der Klon des öffentlichen Repositorys in `C:\Projekte\belegbot-releases`.

**Nie direkt im öffentlichen Repository ändern.** Solche Änderungen gehen beim nächsten Export verloren, weil er den ganzen Inhalt ersetzt. Ist es doch passiert, zuerst jede Änderung ins private Repository übernehmen und erst danach übertragen.

## Vorher prüfen

| # | Prüfung | Befehl oder Ort | erwartet |
|---|---------|--------------|----------|
| 1 | Arbeitsstand sauber, auf dem gewünschten Commit | `git status -sb` | keine Änderungen |
| 2 | Leak-Gate über alle Dateien und Commit-Nachrichten | `python scripts\leak_gate.py --all --messages` | `0 Treffer` |
| 3 | Sperrliste mit Namen, die nie erscheinen dürfen | `.leak-deny.local` (Vorlage: `.leak-deny.local.example`) oder `LEAK_DENY` | vorhanden, sonst bricht das Skript ab |
| 4 | Bilder und andere nicht lesbare Dateien | `scripts\freigabeliste.txt`: jede nur nach dem Ansehen mit Prüfsumme eintragen | nichts Unbekanntes |
| 5 | Tests grün, nichts übersprungen | `$env:QT_QPA_PLATFORM='offscreen'; python -m pytest -q -rs` | `N passed`, kein `skipped` |
| 6 | Autor im Commit | `git config user.name`, `git config user.email` | der gewünschte Name; Adresse endet auf `@users.noreply.github.com` (prüft das Skript) |

## Übertragen in das öffentliche Repository

1. Einmalig klonen:

   ```powershell
   git clone https://github.com/eyeCatcher77/belegbot-releases.git C:\Projekte\belegbot-releases
   ```

   Bei jeder weiteren Version stattdessen `git -C C:\Projekte\belegbot-releases pull --ff-only`.
2. Commit vorbereiten:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File C:\Projekte\BelegBot\scripts\veroeffentlichen.ps1 -Klon C:\Projekte\belegbot-releases -Commit HEAD
   ```
3. Ansehen, was neu, geändert und entfernt ist. Das Skript zeigt die Liste und nennt den Befehl. Der Commit ersetzt den ganzen Inhalt des Klons: Was dort zusätzlich lag, wird entfernt. Steht in der Liste ein `D` oder `M`, das niemand erwartet, wurde wahrscheinlich dort direkt geändert: nicht pushen, sondern zuerst ins private Repository übernehmen.
4. Den ausgegebenen Befehl `git -C … push origin main` ausführen.
5. Sofort danach das Release auf diesen Commit setzen: [RELEASE.md](RELEASE.md), „Je Version“, Schritt 9. Bis dahin geht der Download-Link auf Startseite und Anleitung nur, wenn das vorige Release schon `BelegBot-Setup-win64.exe` enthält.

Gefällt der Commit nicht und ist er noch nicht gepusht, den Ordner des Klons löschen und neu klonen.

## Was das Skript tut

1. Es nennt die vollen Pfade von git und Python und prüft, dass der Arbeitsstand sauber und die Autor-Adresse eine noreply-Adresse ist.
2. Es prüft das Ziel: ein eigenes Git-Repository, nicht das private, sauber und auf dem Stand von `origin`.
3. Es verlangt eine Sperrliste (`-Sperrliste DATEI`, sonst `LEAK_DENY`, sonst `.leak-deny.local`) und bricht ab, wenn sie fehlt oder leer ist.
4. Es exportiert genau die versionierten Dateien des gewählten Commits (`git archive`) und prüft diesen Export samt Dateinamen, Commit-Nachricht und Autorname mit dem Leak-Gate und der Inventarliste aus dem **aktuellen** Arbeitsstand. Bei einem Fund bleibt der Klon unverändert.
5. Erst dann ersetzt es den Inhalt des Klons, erstellt einen Commit und vergleicht ihn mit dem Quell-Commit.

Meldet das Leak-Gate `SPERRE <Datei>: steht nicht auf der Freigabeliste`, gehört die Datei entweder nicht ins Repository, oder sie wird nach dem Ansehen in `scripts\freigabeliste.txt` ergänzt.

## Andere Ziele

```powershell
# nur die Dateien, ohne Git-Repository, zum Ansehen und Testen
.\scripts\veroeffentlichen.ps1 -Ziel C:\Temp\BelegBot-Export -NurExport

# ein neues, leeres lokales Repository mit einem ersten Commit
.\scripts\veroeffentlichen.ps1 -Ziel C:\Temp\BelegBot-neu
```

## Was nicht übertragen wird

- die Historie der Entwicklung (alte Commits, Commit-Nachrichten, Branches)
- alles, was nicht versioniert ist: `.leak-deny.local`, `.venv`, `dist`, `build`

## Im öffentlichen Repository

Die Workflows laufen dort ohne Geheimnisse. Ohne das Secret `LEAK_DENY` prüft das Leak-Gate alles außer der Sperrliste und gibt eine Warnung aus. Änderungen aus Pull Requests kommen zuerst in das private Repository und mit der nächsten Version zurück, weil der nächste Commit den ganzen Inhalt ersetzt.
