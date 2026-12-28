# ThreadDesk-Stände vergleichen

Das Skript vergleicht den öffentlich sichtbaren GitHub-Stand, registrierte
Git-Arbeitskopien und das installierte Mac-Bundle. Der Server bleibt bis zur
ausdrücklichen Auswahl von `--server` ausgenommen. Das Skript benötigt Python
und Git. Für die Serverabfrage kommt der lokale SSH-Client hinzu.

```sh
python3 scripts/compare_deployments.py --current-only
python3 scripts/compare_deployments.py --offline --current-only --json
python3 scripts/compare_deployments.py --server --json
```

Ohne `--current-only` werden alle durch `git worktree list` bekannten
Arbeitskopien dieses Repositorys berücksichtigt. Die Arbeitskopie des Skripts
steht zuerst und liefert den lokalen Vergleichscommit. `--offline` lässt alle
Netzwerkabfragen aus und ist mit `--server` unvereinbar. Ohne `--json` erscheint
ein deutschsprachiger Bericht.

## Belege und Grenzen

* **GitHub.** Ein öffentlicher `git ls-remote --heads` liest `main` und die
  bestätigten Tracking-Branches von `landjunge/ThreadDesk`. Eine Zuordnung
  erfordert den konfigurierten Remote und Merge-Ref des jeweiligen Branches
  sowie die passende GitHub-URL. Fetch, Anmeldung und Credential-Helper
  entfallen. Entfernte oder unerreichbare Branches werden als unbekannt
  ausgewiesen. Für einen abgetrennten HEAD gibt es keinen Tracking-Branch.
* **Arbeitskopie.** Der Bericht nennt Pfad, Branch, HEAD und den Status lokaler
  Änderungen einschließlich unversionierter, nicht ignorierter Dateien.
  `dirty=true` bedeutet, dass der Commit den lokalen Stand allein nicht
  beschreibt. Dateinamen und Inhalte der Änderungen erscheinen nicht im Bericht.
  Git arbeitet ohne optionale Indexaktualisierungen. Ein Wechsel des HEAD
  während der Prüfung markiert den Befund als unsicher.
* **Mac.** Aus `/Applications/ThreadDesk.app/Contents/Info.plist` werden die
  Bundle-Kennung, Produktversion und `ThreadDeskSourceCommit` geprüft. Eine
  gleiche Versionsnummer reicht für eine Übereinstimmung der Commits nicht
  aus. Die Angabe belegt weder die laufende Instanz noch eine Signaturprüfung.
* **Server.** Nur `--server` verwendet den festen SSH-Alias `netcup-daniel`.
  Der Hostschlüssel muss bereits bekannt sein. Batch-Modus und strenge
  Hostprüfung sind aktiv, Weiterleitungen und Änderungen an den bekannten
  Hostschlüsseln sind ausgeschaltet. Auf dem Ziel liest das Skript ausschließlich
  den Link `/home/daniel/.local/share/threaddesk-server-20261107/current`,
  dann `current/INSTALLED-COMMIT` und nochmals den Link. Wechselnde Linkziele,
  fehlende Kennungen und Verbindungsfehler bleiben ungeklärt. Der Beleg
  beschreibt das ausgewählte Release. Eine Prozessprüfung findet nicht statt.

Jeder Vergleich enthält `reference`, den Zielcommit `target`, den Status
`same`, `different` oder `unknown` und die Begründung `evidence`. Wenn beide
Commits lokal vorliegen, zählt `git rev-list --left-right --count` die nur
auf jeweils einer Seite erreichbaren Commits. Die Zählung gilt für die lokal
verfügbare Historie. Aus einer abweichenden Commit-ID folgt weder ein
fehlgeschlagenes Deployment noch die Absicht, einen Branch auszurollen.

`affected_projects` nennt bei einer Abweichung ausschließlich ThreadDesk,
belegt durch Repository, Bundle-Kennung beziehungsweise festes Serverziel.
Der Vergleich liest keine ThreadDesk-Arbeitsdaten, Projekte, Tokens oder
privaten Konfigurationen aus der Anwendung. Eine Zuordnung zu einzelnen
Kundenprojekten oder anderen Apps wäre damit unbelegt. Der Bericht enthält
lokale Pfade und Branchnamen und sollte vor externer Weitergabe geprüft werden.

| Exitcode | Bedeutung |
| --- | --- |
| 0 | Alle angeforderten Vergleiche ohne festgestellte Abweichung |
| 1 | Mindestens eine Abweichung oder lokale Änderung |
| 2 | Mindestens ein angeforderter Nachweis fehlt oder die Argumente sind ungültig |

Bei unvollständiger Prüfung bleibt `differences` unabhängig von `incomplete`
auswertbar. Es gibt keine automatische Synchronisierung, Überschreibung,
Installation oder Änderung am Server.
