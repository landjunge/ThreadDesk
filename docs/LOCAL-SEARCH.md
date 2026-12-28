# Optionale lokale Inhaltssuche / optional local content search

Die optionale Threadfeldsuche ist standardmäßig ausgeschaltet. Sie erfasst ausschließlich den
aktuellen Titel, die Beschreibung und `context.notes` eines Threads im bereits
ausgewählten lokalen Workspace. Dateien, Prompts, Agentenzustand, Snapshots und
historische Notizen werden nicht durchsucht. Keine zusätzliche Abhängigkeit.

```sh
td search --status
td search --enable
td search --rebuild --batches 1000 --status
td search 'nächste Schritte' --limit 20
td search 'nächste Schritte' --project project-id --all --pages 3
td search --disable
```

Ausgabe ist JSON, bei mehreren Seiten JSONL. Ein Treffer nennt Thread-ID,
Threadrevision, Originalfeld, Zeichenposition und höchstens 240 Zeichen Plaintext
als Ausschnitt. Plaintext muss bei späterer HTML-Darstellung escaped werden.
`SearchService.resolve(hit)` liest das Originalfeld erneut, prüft aktuelle
Berechtigung, Revision und Projektionsdigest und lehnt veraltete Ziele ab. Der
Digest ist ein Änderungsindikator, kein Identitäts- oder Herkunftsnachweis.

Die kleine Python-API liegt in `threaddesk.services.search`: `SearchService`
mit `status`, `set_enabled`, `rebuild_batch`, `search`, `resolve`, `close`.
`SearchService(store)` ohne passende Authority lehnt ab. Der lokale CLI-Einstieg
übergibt ausdrücklich `LocalFileOwnerPolicy` für den ausgewählten Workspace.
Sie vertraut dem lokalen Bediener und dessen Dateizugriff; auf POSIX muss die
Workspace-Wurzel zusätzlich dem aktuellen UID gehören. Das ist keine Anmeldung,
keine SID-Prüfung auf Windows und keine Team-, Room-, LAN- oder Modulberechtigung.
Die lokale Desktop-Suche und das lokale MCP-stdio verwenden dieselbe Freigabe.
Die Owner-Kommandos bleiben auf CLI und lokal beschränkt. Ein Projektfilter erteilt
keine Rechte. Ein künftiger Authority-Adapter muss `authorize(workspace)`, eine
bei Rechteänderung wechselnde `generation()` und `can_read_current(document)`
bereitstellen. Jeder Treffer und der Seitenabschluss prüfen die Policy frisch;
fehlende/fehlerhafte Authority verwirft die Antwort. Teamrechte bleiben E06.

SQLite verwendet die vorhandene FTS5-Tabelle mit einer wegwerfbaren Projektion
und optionaler Metadatentabelle; Schema-Version und kanonische Threadform bleiben
gleich. Expliziter Aufbau bereinigt und befüllt höchstens 500 Datensätze und
8 MiB Quelltext pro Batch. Kanonische Store-Saves, Rename, Archive/Unarchive,
Snapshot-Restore und Delete aktualisieren die Projektion im bestehenden Commit.
Ein Veröffentlichungsmarker und Quellgeneration verhindern `ready` bei
fehlendem Index, fehlgeschlagener Aktualisierung oder zwischenzeitlichem Save
während des Aufbaus. `ready` bezieht sich auf diesen verwalteten Store-Vertrag;
direkte SQL-Manipulation ist kein unterstützter Schreibervertrag. Indexfehler
führen zur begrenzten kanonischen Ersatzsuche. Ein isolierter Indexfehler darf
einen gültigen Save nicht scheitern lassen; ein echter Engine-Rollback der
gesamten Transaktion muss weiterhin als fehlgeschlagener Save gemeldet werden.
Ein neuer expliziter Rebuild reconciliert den vollständigen verwalteten Bestand.
Zusätzlich beobachtet die dauerhaft getrennte read-only-Verbindung mittels
[SQLite `data_version`](https://www.sqlite.org/pragma.html#pragma_data_version)
fremde Commits während einer Seite/Fortsetzung, auch wenn ein optionaler
Epoch-Write fehlschlägt. Der Vergleich gilt nur auf derselben Verbindung im
laufenden Prozess; er ist keine persistente/global vergleichbare Generation
oder Snapshotgarantie. Jeder Workspace-DB-Commit darf konservativ invalidieren.
Der Seitenabschluss bindet zusätzlich aktuellen Quellmodus und Enabled-Stand.

Die JSON-Threadfeldsuche besitzt **keinen** persistenten Inhaltsindex. Der Modus
`bounded_scan` liest aktuelle Quellen über die vorhandenen gebundenen
No-follow-Leser, ohne `get_thread`/`list_threads` und ohne Legacy-Anker zu
schreiben. `--rebuild` beginnt hier nur eine neue Beobachtungs-/Cursorgeneration.
Atomare Store-Schreibvorgänge ändern den Verzeichnisstand; fremde Inplace- und
Mehrprozessschreiber ermöglichen keine vollständige Snapshotgarantie.
JSON-Antworten tragen deshalb immer `json_external_writers_unverified`,
`complete=false` und `truncated=true`, auch nach Ende der beobachteten Aufzählung.
Der Ausschnitt stammt immer aus dem gerade gelesenen Originalfeld.

Pro Aufruf gelten: 1–100 Treffer, höchstens 500 Kandidaten und 8 MiB Quellen
einschließlich konservativer Reservierung fehlgeschlagener Reads, höchstens
1 MiB je Thread plus 16 KiB Revisionsanker. Das zusätzliche Zeitbudget von
100 ms wird zwischen Reads und per SQLite-Progresshandler geprüft; ein einzelner
Datei-/Betriebssystemaufruf ist dadurch nicht hart zeitlich präemptierbar.
Queries enthalten 1–16 wörtliche Begriffe, höchstens 512 UTF-8-Bytes, keine
Steuerzeichen. FTS erhält gebundene, quotierte Literale; Operatoren werden nicht
übernommen. FTS-Token-AND plus Prüfung des aktuellen Feldes und der Ersatzmodus
mit case-insensitivem Substring-AND sind ausdrücklich verschiedene Semantiken.
Die Threadfeldsuche liefert das erste passende Feld pro Thread. Bei mehreren
Feldern hat der Titel Vorrang. Die kombinierte Suche sortiert zusätzlich je Seite.

Fortsetzungen von `SearchService.search` sind einmalig, pro Serviceprozess, höchstens fünf Minuten gültig
und auf 128 aktive Iteratoren begrenzt. Query, Limit, Projekt-/Archivfilter,
Quell-/Indexgeneration, Policy und Serviceinstanz binden den Cursor. Neustart,
Rechtewechsel, Deaktivierung und Rebuild invalidieren ihn. Der CLI-Prozess
verwendet `--pages` für echte Fortsetzungen im selben Aufruf; ein ausgegebener
Cursor kann nach Prozessende nicht wiederbelebt werden. `next_cursor=null`
bedeutet beobachtetes Aufzählungsende, keine globale JSON-Vollständigkeit.
Budget-/Quellfehler erscheinen in `reasons`; Teilantworten sind kein Ready-Beleg.

Quellprüfung: [E08.1-Evidenz](evidence/e08-local-search-20261020/STATUS.md).
Der getrennte optionale Bridge-Dateiindex, echte Projekt-/Teamrechte und eine
Produkt- oder Paketfreigabe bleiben außerhalb dieses lokalen Schnitts.

English: disabled by default, trusted local file-access scope only. Explicitly
enable/rebuild; bounded current-content search and honest scan-only fallback.
No transport authorization or complete JSON snapshot is claimed. Cursors expire
with the live process; use `--pages` within one CLI invocation.


## Kombinierte Desktop- und MCP-Suche

`search_all` im lokalen MCP-stdio und `/api/desktop/search` im geschützten
Desktop verwenden den ausgewählten Store. Die Threadfelder setzen weiter die
lokale Freigabe voraus. Einträge sind die sichtbaren Whiteboard-Beiträge mit
ihrer ursprünglichen ID und Nummer. Korrekturen aktualisieren den angezeigten
Text. Eintragsindex-Zeilen für Titel, Beschreibung und Notizen erscheinen hier
nicht nochmals als Whiteboard-Treffer. Die Suche erteilt keine Teamrechte und
steht einem MCP-Client mit eingeschränkten Scopes nicht zur Verfügung.

```json
{"query":"Freigabe","project_id":"bridge","agent":"Ada","priority":"high","status":"active","since":"2026-12-01","until":"2026-12-31","limit":20}
```

Der Desktop verwendet `q` für `query` und akzeptiert `thread` für `thread_id`.
Alle Filter werden gemeinsam angewandt. Projekt, Status, Priorität und
Archivzustand gelten für den Thread. `project_id` stammt aus
`context.extra.organization`. `agent` und `priority` lesen gleichnamige
explizite Werte dort oder in `context.extra`. Bei Beiträgen gilt stattdessen
der tatsächliche Autor für den Agentenfilter. Eine fehlende Priorität erfüllt
keinen Prioritätsfilter. `since` und `until` sind inklusive und beziehen sich auf
das Änderungsdatum des Threads bzw. Erstellungsdatum des Beitrags.
ISO-Daten ohne Uhrzeit umfassen den ganzen UTC-Tag. Zeitstempel ohne Zone
gelten als UTC. `include_archived` ist standardmäßig ausgeschaltet.

* `groups` enthält je Thread und Seite den bestplatzierten Treffer und
  `match_count`. `hits` erhält die einzelnen Belege für bestehende Clients.
  Der Desktop liefert diese zusätzlich in `threads` und `entries`.
* Die genaue Thread-ID und exakte Titel stehen vor sonstigen Titeltreffern.
  `sort=priority` hebt Entscheidungen hervor. `newest` und `relevance`
  betreffen die vorliegende Trefferseite. Ein exakter ID-Treffer oder ein
  exakter Titel nach einem großen Scan kann vor der Eintragssuche erscheinen.
  In diesem Fall steht deren Modus auf `pending`.
* Bei `more_available=true` denselben Aufruf mit `cursor` aus `next_cursor`
  fortsetzen. Dies ist ein eigener, transportierbarer Suchstand. Bei
  `cursor_expired` oder `generation_changed` die Suche neu starten.
  Der Desktop liefert zusätzlich den Link `more`. Bei Zusammenführung mehrerer
  Seiten nach `thread_id` gruppieren. Einträge behalten ihre eigene ID.
* `coverage.scanned_threads` und `thread_scan_exhausted` trennen den Fortschritt
  vom Nachweis einer vollständigen Momentaufnahme. `sources`, `reasons` und
  `complete` zeigen unabhängige Lücken an. Bei JSON bleibt die Ungewissheit
  externer Schreiber auch am beobachteten Ende sichtbar.
* JSON prüft neue und geänderte Threaddateien zuerst. Der separate, abgeleitete
  Whiteboard-Index nutzt FTS5-Trigramme. Begriffe unter drei Zeichen werden
  am Original geprüft, wenn mindestens ein längerer Suchbegriff vorhanden ist.
  Sonst steht `query_too_short` in den Gründen. Im Modus `rebuilding` werden
  veraltete Indexzeilen ausgeblendet und neue oder geänderte Boards zusätzlich
  direkt geprüft. Solange `sources.entries.provisional` gesetzt ist, setzt die
  Fortsetzung den Indexaufbau fort und kann vorläufige Einträge erneut liefern.
  Diese anhand der Thread- und Eintrags-ID ersetzen.
* SQLite verwendet die vorhandene Threadprojektion und liest Beiträge direkt
  aus `whiteboard_entries`. Eine JSON-Kopie ist dafür unnötig. Die Suche liest
  pro Eintragsfenster höchstens 500 Boards mit zusammen 8 MiB Eintragstext und
  maximal 1 MiB je Eintrag. Ein übergroßes Board erhält einen ausdrücklichen
  Teilstatus, damit keine unvollständige Korrekturkette als aktuell erscheint.
