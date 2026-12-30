# ThreadDesk-UI-Schema / ThreadDesk UI schema

Dieses Dokument beschreibt den technischen Vertrag der ThreadDesk-Oberfläche. Die Family-Referenz ist Agent Authority gemäß Big Plan `7fb455b083f7:cd7aae5362cd` und `7fb455b083f7:eb87628ca009`, mit geprüftem Quellenverweis `dc7564478949:3f91e047ba0b`. ThreadDesk-spezifische Entscheidungen liegen in `8b7f304ee839:ee1ce825f9fd`. Der [UI-Plan von August 2026](UI.md) bleibt als historische Grundlage erhalten.

## Rahmen und Navigation / Shell and navigation

| Bereich | Bestehende Implementierung | Verantwortung |
| --- | --- | --- |
| Fenster | [Tauri-Host](../packaging/tauri/src-tauri/src/main.rs) mit einer WebView zum lokalen ThreadDeskServer | Betriebssystem-Fensterbedienung, geprüfter Wechsel zu einer Family-App mit Katalogkennung |
| Gemeinsamer Kopf | [`base.html`](../src/threaddesk/ui/templates/base.html) und [Family-Adapter](../src/threaddesk/ui/static/threaddesk-product-header.js) | Wortmarke, fünf Produktziele aus dem gepinnten Baustein plus KirOS-Symbol und Sechs-Namen-Reihe ([`threaddesk-family-row.js`](../src/threaddesk/ui/static/threaddesk-family-row.js), Design d08b73529010, #810; Kopfblock 100 pt wie KiraBridge) |
| Arbeitsleiste | `base.html`, unter dem gemeinsamen Kopf | Threads, Suche, Projekte, Wissenspool, Daten, Karte und Papierkorb. Aktuelle Seite per `aria-current` |
| Schreibtisch | [`workspace.html`](../src/threaddesk/ui/templates/partials/workspace.html) und [`thread_detail.html`](../src/threaddesk/ui/templates/partials/thread_detail.html) | Links Threads, Gate und Raum. In der Mitte ausgewählter Thread, aktueller Stand, Whiteboard-Verlauf und Notizen. Im Kopf zeigt der Stand drei belegte Zeilen mit Links `#wb-<Eintrag>` zu den Originaleinträgen und „Zuletzt bestätigt“ mit tatsächlichem Datum und Quelle. „Was gilt“ ist nur eine nicht ausdrücklich ersetzte Entscheidung mit Bezug zum Arbeitsstand. Bei mehreren oder ausschließlich ersetzten Beschlüssen steht die offene Kennzeichnung mit allen Belegen. Die Ergebniszeile heißt „Letzter Ergebnisbeleg“ und trägt erst bei ausdrücklichem Abschlussstatus des Eintrags (`done`, `completed`, `verified`; „angenommen“ oder „zugestellt“ allein genügen nicht) den Titel „Nachweislich erledigt“. Ein späteres Problem, ein nicht abgeschlossener Status oder gelistete `open_issues` kennzeichnen sie als nicht erledigt. „Nächster offener Schritt“ ist der letzte `next_step`. Fehlt ein Beleg, steht „Kein Nachweis vorhanden“. Gibt es seitdem neuere verwandte Einträge jeder Art, auch Notizen, nennt die Zeile „Seitdem geändert“ mit Anzahl und Link zum neuesten. Das ist nur ein Hinweis auf jüngere Aktivität: Er ersetzt keinen Beschluss, belegt keinen Abschluss und setzt keinen nächsten Schritt. „Neuer“ folgt der Reihenfolge von Speicher und Anzeige (`created_at`, dann `ordinal`); ein später erfasster, älter datierter Eintrag ist nicht neuer, und bei gleichem Datum beweisen fehlende oder 0 gesetzte Ordnungszahlen nichts. Ein Ersetzungsverweis führt nur dann lokal zum Eintrag, wenn er eindeutig auflösbar ist (Eintrags-ID, eindeutiger `external_key` oder Ordnungsnummer mit ausdrücklichem `reference_thread_id` dieses Threads). Eine bloße Ordnungsnummer kann zu einem anderen Board gehören und wird nie still lokal verlinkt; die betroffenen Zeilen nennen den Verweis als unbestätigt und verlinken den Eintrag, der ihn trägt. Freitext wird nie ausgewertet. Eine feste Altersgrenze gibt es nicht ([`thread_head.py`](../src/threaddesk/services/thread_head.py)) Rechts aufklappbare Dateien, Zwischenstände, Prompt, KirOS-Hausmeister (Übergabestatus), Beziehungen und Übergabepaket |
| Wissensgraph | [`map.html`](../src/threaddesk/ui/templates/map.html) | Eigene Fachwerkzeuge für Suche, Filter und Kamera. Ein separater Graph-Inspektor für Auswahl und Dateien; Linksspalte des Schreibtischs ist hier nicht eingebunden |

Die WebView zeigt denselben oberen Rahmen wie der eigenständige lokale Browser. Produktwechsel und Seitennavigation haben unterschiedliche Aufgaben. Lokale Kontextaktionen wie Grafikfilter oder „Whiteboard schließen“ bleiben an ihrem jeweiligen Arbeitsobjekt. Im beobachteten Schreibtisch führen zwei Links zur selben Route `/whiteboards`. Der Browser zeigt fehlende Produktziele ausdrücklich an. Ein Start- oder Fenstersignal bestätigt für sich keinen Dienststatus.

## KiraBridge-Referenzen / KiraBridge references

Im aufklappbaren „Aktuellen Stand“ zeigen Mac-WebView und lokaler Browser
die Kennungen als kopierbaren Text unter „KiraBridge-Referenzen“.
Die Serveransicht zeigt sie über den Einträgen des gewählten Whiteboards.
Beim Projektwechsel verschwindet die bisherige Liste sofort. Keine Aktion
oder Verknüpfung ist an die Kennung gebunden.

`whiteboard.stand`, der lokale Stand und das authentifizierte Server-Whiteboard
verwenden dieselben Einträge des jeweiligen Threads. `metadata.work_id` hat
das Format `tw-[0-9a-f]{32}`. Der frühe Schlüssel `bridge_work_id` bleibt lesbar.
Beide Schlüssel müssen bei gemeinsamer Angabe übereinstimmen. Fehlen Referenzen,
entfallen Anzeige und Zusatzfelder. Als Quellen dienen ausschließlich der
Beleg für die angezeigte Aufgabe und der letzte fachliche Beitrag. Nennt der
Beitrag ausdrücklich eine andere lokale Aufgabe, entfällt seine Referenz.
Bei offener lokaler Aufgabe zählen nur lokale Beiträge. Ein später datierter
Import bleibt im Verlauf, auch bei gleichem Titel oder `original_task_id`.
Eine neue Aufgabe ohne Beleg übernimmt keine Kennung aus dem Verlauf.
`work_ids` enthält so höchstens zwei verschiedene Kennungen in sortierter
Reihenfolge. Die Webansicht verwirft längere Listen älterer Server vollständig.
`work_id` ist bei einer Kennung deren Wert, bei mehreren oder bei einem offenen
Whiteboard-Konflikt `null`. Ungültige historische Referenzen bleiben im lokalen
Original erhalten. Der Export lässt beide widersprüchlichen Felder aus.

`metadata_conflict_count` zählt nur belegte, ungelöste Konflikte des Threads
im jeweiligen Sync-Journal. Die Standansicht zeigt die Anzahl ohne alternative
Inhalte. Fehlt der Zähler, ist damit kein erfolgreicher Abgleich belegt.
Einträge mit fremder Thread- oder Projektbindung bleiben in der Historie.
Importierte Whiteboard-Einträge setzen keine lokale Aufgabe, Zuständigkeit
oder nächste Aktion. Ein Aufgabenwechsel beendet die Suche nach älteren
Schritten. Bei überlappenden Web-Abfragen gilt nur die jüngste Anfrage
der aktuellen Projektauswahl.

Offline-Nachweise finden sich in `tests/test_server_sync_work_reference.py`,
`tests/test_whiteboard.py`, `tests/test_server_sync_api.py` und
`tests/test_server_sync_browser_races.py`.

## Rollen und Bedienelemente / Controls and state

- Die beiden festen Schreibtischspalten bieten „Showbox links“ und „Showbox rechts“. Threads und Werkzeuge bleiben die Standardansichten. Beide Seiten nutzen dieselben [Wiedergabe-Assets](../src/threaddesk/ui/static/showbox.mjs) im Browser und im Tauri-WebView. Jede Showbox lässt sich in den Einstellungen ausblenden. Die reguläre Ansicht erscheint dann wieder ohne Registerzeile. Pfeiltasten sowie Pos1 und Ende wechseln die jeweils sichtbaren Register. Kampagnenwahl, ZIP-Import und Cache liegen getrennt pro Seite im Browserprofil. Der paketierte Mac verwendet seinen bestehenden stabilen Profilport. Für eine Installation ohne Showbox kann der Betreiber `THREADDESK_SHOWBOX_BASE_URL` leer setzen.

- In jeder Showbox liegen fünf Reiter. „Programm“ zeigt die Kampagnen. „Filme“ zeigt jede Minute eine zufällige Demo, allgemeine und solche zu ThreadDesk; Pause, zurück und weiter liegen darunter, reduzierte Bewegung hält den Wechsel an. „Hilfe“ enthält eine durchsuchbare Liste und die getrennt einschaltbare Aktivhilfe, die auf gezeigte oder fokussierte Bedienelemente reagiert und mit Esc oder beim Verlassen des Reiters endet. „News“ zeigt datierte Meldungen mit Quelle. „Extras“ enthält Uhr, eigene MP3 und Wetter auf Knopfdruck. Kampagnen werden nur bei offenem Programm oder bedienten Kampagnen-Einstellungen abgerufen. Pfeiltasten wechseln die Reiter. Das Mac-Fenster öffnet nur Quellen unter `github.com/landjunge` im Standardbrowser. Quelle der Module ist KirasShowbox.

- Die gemeinsame [NetzwerkPunkt-Bedienbasis](../src/threaddesk/ui/static/networkpunkt.css) verwendet Systemschrift mit 12, 14, 16 und 24 CSS-Pixeln und Abstände von 4, 8, 12, 16, 24 und 32 Pixeln. Bedienelemente mit einer Zeile sind 40 Pixel hoch. Die fünf Family-Ziele haben 44 × 44 Pixel. Standardaktionen, primäre Aktionen und Statusauswahlen teilen Maße und Fokusdarstellung. Ihre jeweilige Semantik bleibt bei Navigation oder Umbau erhalten.
- Navigationslinks zeigen den aktuellen Ort mit `aria-current`. Statuschips und umschaltbare Graphaktionen kennzeichnen ihren Zustand mit `aria-pressed`. Aufklappbare Bereiche verwenden beschriftete `details`-Elemente. Der Graph-Inspektor verwendet `aria-expanded` und die Tabs „Auswahl“ und „Dateien“. Fokus und Bedienung bleiben auch bei ausgeblendeter Scrollbar sichtbar beziehungsweise per Tastatur zugänglich. Die Tastenhilfe bindet den Fokus und gibt ihn beim Schließen an den Auslöser zurück.
- [Gate](../src/threaddesk/ui/templates/partials/gate.html) zeigt Ausführungs- und Übergabezähler, Tagesgrenzen und Abkühlzeit. [Raum](../src/threaddesk/ui/templates/partials/room.html) zeigt Verbindung, Abgleich und vorhandene Raumrollen. Ein Raum mit Leserechten macht neue Einträge privat. Die Teiloption im [Whiteboard](../src/threaddesk/ui/templates/partials/whiteboard.html) bleibt dann deaktiviert. Ein Gate-Zähler, eine Raumrolle und eine bestätigte Graph-Aktivität beantworten unterschiedliche Fragen.
- Der Sprachenkatalog steuert Deutsch und Englisch sowie Klartext und Fachsprache. Zustandsanzeigen brauchen aussagekräftigen Text zusätzlich zur Farbe. Der rohe Threadstatus `idea` in der deutschen Ansicht ist ein beobachteter Ist-Fall. Eine von der Oberfläche angezeigte Rückgabe, eine ausdrückliche Ergebnisentscheidung und die Abnahme des gesamten Auftrags bleiben getrennte Zustände. Eine unklare Schreibantwort behält ihren sichtbaren Status bis zur Klärung der ursprünglichen Anfrage.

- Während ein Datei- oder Metadatenabgleich die Projektbindung belegt, weist die Desktop-Synchronisierung das Speichern der Konfiguration sofort mit HTTP 409 ab. Der lesbare Bindungsstatus bleibt verfügbar.
- Die internen KiraBridge-Sammlungsmarkierungen bleiben als Arbeitsbereichsmetadaten erhalten. Sie erscheinen nicht als K1/K2/K3-Schaltflächen im Threadkopf oder als Markierungen in der Whiteboard-Liste. Die bestehenden revisionsgebundenen Schnittstellen, Raumrollen und Dateifreigaben bleiben unverändert.

Die lesenden Befehle `family.workspace.list` und `family.links.list` verwenden den
vorhandenen autorisierten Befehlsdienst für den exakten Arbeitsbereich. Sie liefern
seitenweise Markierungen und direkte, im Arbeitsbereich lesbare Beziehungen.
Die Projektion enthält Thread-, Graph- und Bibliotheksidentitäten, Titel,
Status und fachliche Beziehungen. Bibliotheksdateien bleiben bei ihren Originalen.
Lokale Rohpfade, Inhalte und Zugangsdaten sind aus der Projektion ausgeschlossen.
Die Abhängigkeitsansicht kann Thread-, Graph- und Bibliotheksknoten aufklappen.
Dateistatus und Revision folgen dem aktuellen Bibliotheksdatensatz. Jede
Sammlungs- und Abhängigkeitsliste liefert einen Snapshot-Fingerabdruck.
Folgeabrufe können diesen mitgeben und melden bei inzwischen geänderten
Ergebnissen einen Revisionskonflikt. Der Client kann die Liste neu laden.

Die lokale Originalansicht akzeptiert die gebundene Navigation
`/?workspace_id=<workspace_id>&thread=<thread_id>&view=thread`. Für ein
Whiteboard öffnet `view=notes#notes` denselben Thread am Notizabschnitt.
Sobald `workspace_id` oder `view` gesetzt ist, muss jeder der drei Parameter
genau einmal vorkommen. ThreadDesk prüft den aktiven Arbeitsbereich und löst
die kanonische Thread-ID direkt auf. Ungültige Eingaben ergeben HTTP 400, ein
abweichender Arbeitsbereich HTTP 409 und ein fehlendes oder archiviertes Ziel
HTTP 404. `view=notes` verlangt ein vorhandenes Whiteboard. Fehler zeigen keine
Ersatzansicht. Die lokale Zugriffskontrolle für die Originalansicht bleibt
maßgeblich. Verweise nur mit `thread` behalten das bisherige Verhalten.
[Testnachweis](../tests/test_family_collections.py)

Im erfolgreich gerenderten Original trägt `main#main` die Attribute
`data-original-workspace-id`, `data-original-thread-id` und
`data-original-view`. Bei einem normalen Arbeitsbereichswechsel fällt der
Marker mit dem ersetzten Inhalt weg. Der Marker dient der Prüfung im aktuellen
Dokument des Empfängers. Ein HTTP 200 allein bestätigt keine Anzeige in der
WebView. [Browser-Test](../tests/test_family_collections_browser.py)

## Fenstergrößen und Family-Abnahme / Window sizes and family acceptance

Tauri öffnet regulär mit 1360 × 780 Punkten und erlaubt mindestens 940 × 640 Punkte. Im Browser verwendet [`five-tool-host.css`](../src/threaddesk/ui/static/five-tool-host.css) bis 1100 CSS-Pixel kompaktere feste Spalten. Bis 760 CSS-Pixel umbrechen die Kopfzeilen. Tauri-Fensterpunkte und Browser-CSS-Pixel sind getrennte Prüfeinheiten.

| Geprüfter Browser-Viewport | Schreibtisch links / Mitte / rechts | Inspektor im Graphen |
| --- | --- | --- |
| 940 × 640 | 292 / 356 / 292 px | 320 px |
| 1360 × 780 | 292 / 776 / 292 px | 400 px |

Die Werte sind aus einem synthetischen Arbeitsbereich in Chromium gemessen, ohne horizontales Scrollen des Dokuments. Die Höhe und Breite des eigentlichen Inhalts ergeben sich aus Einrückung, Kopfzeile und Abständen. Der gemeinsame Kopf ist 100 CSS-Pixel hoch. Seine sechs 44-Pixel-Symbole beginnen 12 Pixel unter dem oberen Rand. Die 680 Pixel breite Namenszeile beginnt bei 68 Pixeln. Die Karte hat zusätzlich eine eigene Fachtoolbar.

Bei neuen macOS-Installationen schlägt die Bibliothek für den ersten Ordnerimport `~/Documents/KiraBridge Family/ThreadDesk/` vor. Der Import erfordert weiterhin eine ausdrückliche Aktion. Interne Daten liegen unter `~/Library/Application Support/KiraBridge Family/ThreadDesk/`. Der bestehende Standard `~/.threaddesk` und explizite Einstellungen bleiben erhalten. Nachweis in `tests/test_family_workspace_paths.py`.

In der 2D-Karte rücken verbundene Knoten bei der ersten Anordnung zusammen. Gespeicherte Positionen bleiben erhalten. Im SVG werden direkte Verbindungen beim Zeigen hervorgehoben. Der GPU-Modus priorisiert die Beschriftung der Nachbarn einer Auswahl. Die 3D-Karte zeigt anklickbare Beschriftungen. Ziehen dreht, Alt und Ziehen verschiebt. Bei fokussierter Zeichenfläche drehen Pfeiltasten die Ansicht, Plus und Minus zoomen, Pos1 passt das Netz ein und Escape löst die Auswahl. Enter im Suchfeld wählt den ersten Treffer.

Beide Inspektoren öffnen Dateien per Klick im Vorschaufenster. Das Ordnersymbol zeigt die geprüfte Bibliothekskopie im Dateimanager. Der technische Dateiname entspricht der Prüfsumme. Linux öffnet den Ordner. Das Fenster lässt sich vergrößern und mit Escape schließen. Bei Text springt Enter zum nächsten Treffer und Umschalt+Enter zurück. CSV und TSV bieten Tabellen- und Textansicht. Office und PDF zeigen verfügbaren extrahierten Text, Archive unterstützte Inhaltslisten. Nicht lesbare Formate zeigen Dateiinformationen. Prüfungen in `tests/test_graph_files_browser.py::test_graph_preview_table_search_and_3d_access`, `tests/test_library_reveal.py`, `tests/test_graph_workspace_browser.py`, `tests/test_graph_gpu_browser.py` und `tests/test_map3d_browser.py`.

Beim Anlegen einer ungespeicherten Graphansicht bleibt der bearbeitete Titel beim Neuladen im selben Browserprofil, Arbeitsbereich und Graphdokument erhalten. Das Textfeld speichert lokal bis zum Absenden. Bei einem bestätigten Revision- oder Kapazitätskonflikt vor dem Schreiben kann derselbe Titel erhalten bleiben. Bei unklarer Rückgabe wird der abgesendete Titel nicht automatisch wiederhergestellt oder erneut gesendet. Diese Funktion veröffentlicht keine Ansicht und speichert keine Eingaben aus anderen Grapheditoren.

Der Family-Standard sieht unabhängig ein- und ausblendbare sowie in der Breite verstellbare Seitenleisten mit Bedienung über die Titelleiste vor. ThreadDesk hat derzeit feste Schreibtischspalten und einen anderen, eigenständig umschaltbaren Graph-Inspektor. Bei einer Änderung des gemeinsamen Rahmens im Browser und im gepackten Desktop prüfen, ob Navigation und Arbeitsbereich eindeutig bleiben, beide Seitenleisten einzeln per Maus und Tastatur funktionieren und Fokus, ausgewählter Thread, Whiteboard-Entwurf und Graph-Auswahl beim Wechsel erhalten bleiben. Schmale und breite Fenster in DE/EN prüfen, mit leeren, geladenen und fehlerhaften Ansichten. Den ausführlichen Family-Bildvergleich bei gleicher Fenstergröße auf die angegebene Agent-Authority-Referenz beziehen. Die Fachabläufe anhand der vorhandenen ThreadDesk-Fixtures abnehmen.

## Prüfungen / Verification

Die vorhandenen Browser-Tests laufen gegen eine Quelle mit synthetischen Arbeitsbereichen. Browser und Extras im bestehenden Entwicklungsverfahren bereitstellen.

```sh
python -m pip install -e '.[dev,ui,browser]'
python -m playwright install chromium
python -m pytest -q tests/test_family_design_browser.py \
  tests/test_design_browser.py::test_hidden_scrollbars_keep_keyboard_access_and_dialog_focus
```

Bei einem vorhandenen System-Chromium kann `THREADDESK_CHROMIUM` auf dessen ausführbare Datei zeigen. Der erste Befehlssatz deckt den Family-Header, DE/EN, 940/1358 Pixel, Tastaturfokus und das Beibehalten eines synthetischen Entwurfs bei simuliertem nativen Wechsel ab. Die [Coverage-Matrix](usability/COVERAGE.md) ordnet die vorhandenen Prüfungen den Abläufen zu.

Der [Showbox-Browsertest](../tests/test_showbox_right_browser.py) prüft beide Seiten, Tastaturbedienung und Ausblenden, automatische Veröffentlichung und Rücksprung, den letzten gültigen Stand bei Ausfall und fehlerhaftem Paket sowie ZIP-Importe mit und ohne Komprimierung. Er prüft auch den Filmwechsel nach einer Minute, die Filmauswahl für ThreadDesk und die Abrufpause außerhalb des Programms. Eine während des Imports gewählte automatische Kampagne bleibt anschließend aktiv. Der Abruf beginnt nur für die geöffnete Showbox oder die Seite, deren Kampagnen-Einstellungen gerade bedient werden.

```sh
python -m pytest -q tests/test_showbox_right_browser.py
```

Für „ThreadDesk Arbeiten“ #206 zeigt der Abschnitt „KirOS-Hausmeister“ im ausgewählten Thread die offene Übergabe an. In diesem Stand kann ThreadDesk keine Aufträge an den zentralen Dienst senden. Es gibt keine lokale Modellauswahl, Ausführung oder Warteschlange. Der Browser sendet keine Eingabeaktivität an einen Hausmeister.

Gezielt betroffene Workflows lassen sich mit folgenden vorhandenen Fixtures prüfen:

```sh
python -m pytest -q \
  tests/test_desk_browser.py::test_user_sees_unavailable_kiros_handoff \
  tests/test_desk_browser.py::test_user_keeps_notes_and_snapshot_across_restart \
  tests/test_graph_workspace_browser.py::test_inspector_file_action_and_resize_preserve_workspace_and_camera \
  tests/test_room_browser.py::test_team_room_real_browser
```

Am 29.11.2026 bestanden die fünf Family-Fälle und der Fokusfall auf Quellstand `abb8fa5`. Das tatsächlich laufende Tauri-Intel-Paket 0.2.0 meldete `bfb03ca`, Build `20261118T212702Z`. Die für dieses Schema geprüften Templates und UI-Dateien stimmten bytegenau überein. Eine weitere lokale App mit derselben Versionsnummer enthielt `fc0bef9`, Build `20261109T074628Z`. Diese Angaben belegen die geprüften Varianten. Eine native Abnahme erfasst zusätzlich den exakten Paket- und Quellpin, prüft die tatsächlichen Fenstermaße und hält UI-Evidenz ohne private Arbeitsinhalte fest.

Family-Entscheidung 09.12.2026 (Arbeitsplan `7bb627e45ec3`, Gesamt-ID `d08b73529010`, #811): Die Schreibtisch-Seitenspalten haben in allen Apps dieselbe feste Breite von 292 Punkten (`--family-side-width`), kein Ziehen. Die früheren gestaffelten Breiten (232/264 px, 208/232 px, 180 px) entfallen.

## Magnet mode (shared family window frame)

Work plan `7bb627e45ec3`, design `d08b73529010`. The packaged ThreadDesk app follows the protocol of
KiraBridge `docs/UI-SCHEMA.md` ("Native window geometry and Magnet mode"): one shared outer window
frame in `…/KiraBridge Family/Window Magnet/state.json` (v1, AppKit points with the origin at the
lower left), writers serialized by a flock on `state.lock`, atomic replace. Implemented in
`packaging/tauri/src-tauri/src/magnet.rs`: join at start (adopt the frame when family peers run),
publish own moves after a 33 ms settle while focused, follow foreign changes (250 ms), ignore
minimized/full-screen windows and frames on vanished monitors, raise to at least 820×640 outer.
The green toggle in the top-right corner exists only in the packaged app (`magnetState` and
`magnetToggle` are native-owned commands for the owned local main window). Default: on.
Verified by Rust tests of the store, coordinates and concurrency; the on-screen behaviour of the
window moves is accepted by the owner, not by these tests.

## GitHub im Produktthread · ThreadDesk Arbeiten #209

Im Kopf der sechs Produktthreads lädt [die Statusanzeige](../src/threaddesk/ui/templates/partials/github.html)
beim Öffnen und erneuten Auswählen über `GET /partials/github/{thread_id}` den aktuellen Stand.
Die ID bestimmt das erlaubte Repository und das lokale Hauptarbeitsverzeichnis.
Big Plan hat keine Zuordnung. Der lokale Befehl `github.bind` speichert ausschließlich die
freigegebene Kombination aus `id` und `repository` in `context.extra.github_repository`
mit Schreibrecht, Operationskennung und erwarteter Revision. Bestehende Abweichungen bleiben erhalten.
`github.status` benötigt Leserecht. Fehlt die Bindung, weicht der Remote ab oder fehlt der
lokale Branch, bleibt die Zuordnung offen. Die Ansicht überträgt keinen Threadtext an GitHub.

Lokaler Branch und vollständiger Commit stehen getrennt von Push, PR-Link, Prüfungen,
Merge und Installation. Nur ein eindeutiger PR mit passendem Kopf-Repo, Branch und SHA
erhält einen Link. Fehlende Nachweise bleiben ungeklärt. Nur der paketierte ThreadDesk-Server
am Installationspfad kann seinen eigenen sauberen Build mit dem lokalen Commit vergleichen.
Der Quellbetrieb und die anderen Produkte liefern keinen Installationsnachweis.

Prüfung mit [Thread- und Speicherfällen](../tests/test_family_github.py) und
[GitHub-Lesefällen](../tests/test_github_read.py). Im sichtbaren Testfenster per Maus
ThreadDesk auswählen, per Eingabetaste zum widersprüchlich belegten KirOS-Thread wechseln
und ThreadDesk erneut öffnen. Die zweite Abfrage muss wieder denselben Stand zeigen,
solange sich der GitHub-Stand und der lokale Checkout nicht ändern.

### Graphansichten und gespeicherte Auswahl

Die 2D-Karte ordnet kleine Gruppen und einzelne große Komponenten von der
Mitte aus an. Projekte und ihre direkten Nachbarn erhalten die zentralen
Plätze. Bestehende Koordinaten bleiben erhalten. Die Ansichtssteuerung
behält ihren eigenen Bereich für Filter, Speichern und Laden.

Der Link zur 3D-Ansicht und die Texte von Filtern, Ladefehlern und Inspektor
folgen der gewählten Sprache. Die Werte der Filter bleiben sprachunabhängig.
Der 2D-Link führt zurück zur Karte. Die Beschriftungen der Gruppen,
die Überschrift im 3D-Inspektor und der GitHub-Status nutzen die vorhandenen
Schriftgrößen der Oberfläche.

Prüfungen in `test_graph_view_control_browser.py`, `test_graph_workspace_browser.py`,
`test_pr95_graph_active_center_review_fix.py`, `test_pr95_saved_view_filters_review_fix.py`,
`test_i18n.py`, `test_map3d_browser.py` und `test_ui_assets.py`.

## Server-Synchronisierung / Server sync

Bei einer bestehenden Projektbindung haben fehlende, leere oder nur aus Leerraum bestehende Zugangsschlüssel Vorrang vor gespeicherten Erfolgsanzeigen. Beim Öffnen und bei der lokalen Statusabfrage alle fünf Sekunden erscheint `disconnected` mit `sync_credentials_missing` und einem Hinweis zur Eingabe. Das gilt auch bei ausgeschalteter Automatik. Der Papierkorb behält den Zustand `blocked`. Die Prüfung startet keinen Abgleich und kontaktiert keinen Sync-Server.

Ein einziges Fehlerfeld (`#desktop-sync-error`, `role="alert"`) zeigt den übersetzten Hinweis. Der Fehlercode steht in `data-error`. Gleiche Meldungen lösen keine erneute Aktualisierung aus. Hinweise und fehlende Dateien werden in einer gemeinsamen Liste ersetzt. Nach Wiederherstellung des Zugangs entfällt die Warnung beim nächsten Abruf. Ein gespeicherter Zugangsfehler wird dann als `pending` angezeigt, bis ein neuer Status vorliegt.

On opening and every five seconds, the project page checks the local binding for a missing, empty or whitespace-only token. This overrides cached success even in manual mode. The state is `disconnected` with `sync_credentials_missing` unless the project is in the trash, where it stays `blocked`. Reading the status never starts a sync or contacts the sync server. One alert displays the error and updates only when its text changes. Each refresh replaces the list of issues and missing files. Restoring access clears the warning on refresh. A cached missing-token error then becomes `pending` until a new result arrives.

Prüfnachweise / Verification

- `tests/test_server_sync_desktop.py::test_missing_access_visible_without_sync`
- `tests/test_server_sync_desktop.py::test_missing_sync_access_is_reported_before_transport`
- `tests/test_server_sync_browser_races.py::test_status_poll_replaces_one_alert_and_clears_stale_errors`

### Konflikte und Einmalabgleich / Conflicts and one-time sync

Die Statusanzeige vergleicht die aktuelle Threadrevision mit der beim Metadatenabgleich belegten lokalen Revision. Eine Abweichung setzt die Anzeige auf ausstehend. Ältere Belege ohne Revision bleiben ungeprüft. Ein späterer lokaler Änderungszeitpunkt kann hier nur warnen. Auch dieselbe Threadrevision belegt keinen aktuellen Gleichstand mit dem Server. Der Vergleich öffnet keine Replikadatenbank und liest keine Whiteboard-Historie.

The status view compares the current local thread revision to the one recorded during metadata sync. Changes are pending. Older receipts without a revision remain unverified. A later local edit time can only warn of changes. Matching revisions do not establish current server parity. The comparison opens no replica database and scans no board history.

Die Projektseite zeigt getrennt, ob die Automatik läuft, wann das letzte Gerätemanifest eintraf und wann dieser Mac den Metadatenabgleich bestätigt hat. Der Einmalmodus bindet eine unabhängige Freigabe an genau eine Projektkonfiguration und sperrt manuelle Änderungen an der Sync-Konfiguration. Andere Projekte bleiben ausgeschlossen. Nach dem Durchlauf meldet die Ansicht Erfolg nur bei lokal bestätigten Metadaten ohne offene Konflikte oder fehlende Dateien.

Vor einer Konfliktentscheidung liest die App den Serverwert erneut. Eine veraltete Auswahl führt zu HTTP 409. Überschreiten die Notizen 1.000.000 Zeichen oder das Metadatendokument 8 MiB UTF-8, hält die Automatik mit HTTP 413 an. Bei unbestätigter Speicherung erfolgt auch nach einem Neustart keine automatische Wiederholung. Eine TLS-Störung vor dem Versand und ein fehlender Speicherbeleg nach dem Versand haben getrennte Meldungen.

The project page distinguishes the automatic worker, the latest device manifest and locally confirmed metadata. One-time sync consumes a separate approval for one binding, excludes other projects and disables manual sync changes. Success requires local confirmation without conflicts or missing files.

Conflict choices require a fresh server read. Stale choices return HTTP 409. Notes above 1,000,000 characters or a document above 8 MiB UTF-8 pause automatic sync with HTTP 413. Background sync does not resend an unconfirmed write after restart. The UI distinguishes a TLS failure before dispatch from missing confirmation after dispatch.

- `tests/test_single_binding_start.py`
- `tests/test_sync_status_ui.py`
- `tests/test_remote_conflict_review.py`
- `tests/test_server_sync_metadata.py`

## ThreadDesk – Fenster und Arbeitsbereich

Im Mac-Fenster sitzt der Magnet allein mittig. Rechts liegen Einstellungen und beide Spaltenschalter. Die Paketversion steht direkt unter ThreadDesk (11 px, linksbündig). Der Tooltip erhält die Build-Angaben. Geometrieprüfung in test_family_version_below_wordmark. Die Browserfassung behält ihre eigene Leiste. Die beiden Spalten sind 292 Punkte breit. Unter 1256 Punkten klappt die rechte Spalte vorübergehend ein, sofern die linke offen ist. Unter 963 Punkten bleibt die Mitte allein sichtbar. Die automatische Anpassung verändert die gespeicherte Wahl nicht. Die Mindestgröße des Fensters beträgt 820 × 640 Punkte.
Der Mac übernimmt aus KiraBridge `a3060fb0` die Maße für Schaltflächen (28 pt), Eingabefelder (25 pt), Registerzeilen (34 pt) und Ecken (5 pt). Der aktive Produktname, der gewählte Thread und das aktive Register tragen auf der dunklen Arbeitsfläche den violetten Rahmen `#b49af4` aus `FamilyWorkArea.threaddesk`, eine getönte Fläche und halbfette Schrift. Die beiden Showboxen merken ihre Registerwahl separat. Eingeklappte Spalten entladen ihren Player. Eine Magnetänderung in einem anderen Familienfenster aktualisiert die Anzeige über den lokalen Host. Der isolierte Test `test_mac_shell_panel_fit_players_and_magnet` prüft das Zusammenspiel mit simuliertem Host.
Auf dem Mac liegen die Bedienelemente in derselben Zeile wie die drei nativen
Fensterknöpfe. Der freie Platz dient zum Ziehen und Doppelklicken. Die Build-Angabe
beginnt rechts der Fensterknöpfe. Eine zweite Titelleiste entfällt. Der gemeinsame Kopf zeigt Wortmarke und Produktnavigation.
Die Arbeitsleiste sitzt im Hauptbereich zwischen den Seitenleisten. Threads, Suche, Projekte, Wissen, Daten, Karte
und Papierkorb öffnen dieselben Ansichten wie zuvor. DE/EN, Sprachstil und Hilfe bleiben
per Maus und Tastatur erreichbar. Auf dem Mac öffnet das Zahnrad oben rechts die Einstellungen für Sprachstil und Showboxen. Bis 820 px Fensterhöhe lässt die Karte weniger Leerraum zwischen
den Zeilen. Im Browser verwenden nur die sechs Produktnamen die 5 px Ecken der nativen Vorlage.
Die Wortmarke nutzt 28 px, die Namen die Metaschrift mit 12 px.

Symbol und Name verwenden in der Mac-App denselben Wechselauftrag. Bei laufendem Wechsel
zum selben Ziel teilen sie dessen Ergebnis. Wenn die Bestätigung ausbleibt, meldet ThreadDesk
den unklaren Wechsel direkt unter der Produktnavigation. Innerhalb dieser Ansicht löst eine zweite
Anwahl des betroffenen Ziels keinen weiteren Start aus.
Die Maße stammen aus `FamilyLayout` und `ProductHeaderView` von KiraBridge/KirOS
(`cbd0f3a8`). Der Browsertest prüft die Positionen und erlaubten Bedienelemente bei 940
und 1358 Pixeln Breite in beiden Sprachen.

Der GitHub-Check „Family header and window controls“ vergleicht zusätzlich jedes Symbol
und jeden Namensbutton mit der [nativen Referenz](../tests/fixtures/kirabridge-cbd0f3a8-header.png).
Quelle ist die installierte KiraBridge RC89 `cbd0f3a8` mit der integrierten Aufnahmefunktion
(`--size 940x760 --scenario empty --language de`, dunkel, 2×, Ausschnitt ab Bildzeile 1).
Die Referenz wird nur bei einer ausdrücklich genehmigten Designänderung ersetzt.
Der Mac-Fensterwechsel wird separat in den installierten Apps geprüft.

## Farben für Objekte und Beziehungen

Listen, SVG, Sigma und 3D nutzen [family-colors.js](../src/threaddesk/ui/static/family-colors.js).
Explizite sechsstellige Hex-Farben und die bestehenden Akteurfarben haben Vorrang. Die fünf CLI-Farben stammen aus KiraBridge FamilySidebar. Ansonsten wählt FNV-1a mit 32 Bit über UTF-8 für `agent:<id>`, `thread:<id>` oder `project:<id>` einen von acht Farbtönen. Die ID behält ihre genaue Schreibweise. Verbindungen verwenden die eigene Farbe, dann die Quelle, danach das Ziel. Die Aktivitäts- und Statusfilter im 2D-Graph behalten ihre fachliche Farbskala. Die Farbdarstellung schreibt keine Objektdaten.

## Fundstellen und Leseposition

Die Suche öffnet bei „Boardtitel #Nummer“ nur ein eindeutiges aktives Ziel direkt.
Bei mehreren passenden Einträgen bleibt die Auswahl sichtbar. Die Nummer ist
die gespeicherte Ordnungsnummer im Board. Beim Öffnen erhält der Eintrag
Fokus und wird in den sichtbaren Bereich gescrollt. Eine fehlende Ziel-ID
führt zu einer Fehlermeldung. Die Suche meldet unvollständige Ergebnisse auch
bei null Treffern. Innerhalb einer Seite mit bis zu 50 Treffern priorisiert sie
verlinkte Ziele und Beschlüsse. Sprachliche Hinweise zu Ersetzungen oder
Verweisen bestätigen keine Gültigkeit. Die chronologische Sortierung bleibt
verfügbar. Tests in `tests/test_ui_search_jump.py` und
`tests/test_ui_search_jump_browser.py`.

## Nativer Mac-Client in SwiftUI

Der [SwiftUI-Client](../packaging/swiftui/Sources/App.swift) ist ein eigener
Mac-Build ab macOS 13. Der bisherige Tauri-Build bleibt als Rückfallmöglichkeit
und für die anderen Plattformen erhalten. Beide Mac-Clients verwenden dieselbe
Bundle-ID, die lokale Instanzsperre, die von KiraBridge bestätigte Kontozuordnung
und den vorhandenen ThreadDeskServer. Ein Wechsel benötigt keine Datenmigration.

- Der 100 pt hohe [Family-Kopf](../packaging/swiftui/Sources/FamilyHeader.swift)
  enthält Wortmarke und Paketversion, sechs gleich große Icons und die
  Produktnamen. Ein Klick übergibt den Fensterwechsel an KiraBridge. Orange
  weist auf ein verfügbares kompatibles Release hin. Der Fenstermagnet sitzt
  mittig in der macOS-Werkzeugleiste. Grün zeigt gekoppelte Fenster an,
  Grau einen ausgeschalteten oder nicht verfügbaren Magneten. Das Zahnrad
  öffnet das Menü für Server-Sync und die Sichtbarkeit beider Showbox-Reiter. Daneben lassen sich die beiden Seitenleisten auf
  dem Schreibtisch unabhängig voneinander ein- und ausblenden. Die Seitenleisten
  teilen eine gespeicherte Breite (anfangs 292 pt). Ziehen an einer der beiden
  Trennlinien verändert beide Seiten gemeinsam. Bei Platzmangel verringert sich
  die Breite symmetrisch, damit die Mitte mindestens 390 pt behält. Die Kürzel der drei alten Sammlungen
  erscheinen in keiner der beiden Kopfzeilen.
- „Lokal“ steht für den lokalen Dienst. „Server“ prüft bei automatischer
  Synchronisation des ausgewählten Threads die Erreichbarkeit des konfigurierten
  HTTPS-Hosts ohne Zugangsdaten. Grau steht für unbekannt. Die Anzeige sagt
  nichts über die Anmeldung oder den letzten erfolgreichen Datenabgleich aus.
- Die Arbeitsleiste öffnet Threads, Suche, Projekte, Wissenspool, Daten, Karte
  oder Papierkorb. Links wechseln Threadliste und Entwürfe. Der mittlere Bereich
  zeigt Beiträge mit den jüngsten zuerst. ⌘N öffnet die Anlage, ⌘↩ trägt ein.
  Rechts liegen Stand mit Belegen, Notizen, Dateien und Zwischenstände.
  Entwürfe bleiben im Speicher je Thread bis zum Profilwechsel oder App-Ende.
- Unter „Daten“ zeigt die [Profilwahl](../packaging/swiftui/Sources/ThreadReview.swift)
  den aktiven Arbeitsbereich. „Beim nächsten Start“ wechselt zwischen lokalem
  Profil und KiraBridge. Die Daten bleiben getrennt. Das [Backend](../packaging/swiftui/Sources/Backend.swift)
  prüft den Pfad `~/.local/share/threaddesk/kirabridge-operator`. Der Profilordner
  muss dem ausführenden Benutzer gehören, ohne symbolische Links erreichbar
  sein und darf keine Rechte für Gruppe oder andere haben. Auch `threads`
  muss ein echtes Verzeichnis desselben Benutzers sein. Fehlt es, ist es
  eine Datei, ein symbolischer Link oder gehört es einem anderen Benutzer,
  ist das KiraBridge-Profil nicht verfügbar.
  Dann bleibt die Profilwahl im lokalen Profil ausgeblendet. Ist KiraBridge
  bereits ausgewählt, bleibt die Auswahl sichtbar und die Option „KiraBridge“
  ist deaktiviert. Der Serverstart für dieses Profil bricht mit einem Hinweis
  auf die lokale Wahl ab. Es gibt keinen automatischen Profilwechsel.
  Der native Test [`test_operator_requires_real_profile_directory`](../native_tests/test_family_readiness.py)
  prüft das echte Verzeichnis und die Ablehnung eines symbolischen Links.
- Die [Karte](../packaging/swiftui/Sources/GraphView.swift) verwendet den
  Graphdienst für Filter, Zoom, Verschieben, Nachbarschaften und Threadwechsel.
  „Karte 2D / 3D“ öffnet die Auswahl 2D, [3D](../packaging/swiftui/Sources/Graph3D.swift)
  und Liste. Die Ansichten teilen Daten, Filter und Auswahl. Ziehen dreht die
  räumliche Ansicht, ⌥ und Ziehen verschiebt sie. Bei überlappenden Kugeln
  trifft der Klick den vordersten Knoten.
  Die Suche nutzt die bestehende Indizierung und die Seitennavigation über
  GET /api/desktop/search. Schreibzugriffe laufen über den bestehenden
  Befehlsdienst mit Arbeitsbereich, Revision und Vorgangskennung.
- [Native Fachansichten](../packaging/swiftui/Sources/NativeTools.swift)
  ersetzen die bisherige WebKit-Einbettung. „Bearbeiten“ öffnet die
  Thread-Stammdaten, „Werkzeuge“ beginnt mit Dateiverweisen. Weitere
  Register bieten Zwischenstände, Whiteboard-Korrekturen, Prompts,
  lokale Übergabepakete, Räume und Gate. Die Beitragsoptionen erlauben
  Autor und nächsten Schritt. Die Freigabe für einen ausgewählten Raum
  gilt nur für den nächsten Beitrag. Vor dem Schreiben werden Raum und
  Rolle erneut gelesen.
- [Projektplanung und Wissenspool](../packaging/swiftui/Sources/ProjectTools.swift)
  verwenden die Befehle für Vorschau, Projektstart, Planrevisionen,
  Knotenstatus und Beziehungen. Der Papierkorb bestätigt die
  Wiederherstellung durch erneutes Lesen des Eintrags.
- [Daten](../packaging/swiftui/Sources/DataTools.swift) bietet Sicherung,
  Wiederherstellung, Profile und [Bibliotheksimport](../packaging/swiftui/Sources/LibraryTools.swift).
  Die Dateiauswahl läuft über macOS. Der lokale Dienst stellt Katalog,
  Bibliotheksbefehle und Raumstatus als JSON bereit. Der
  [Server-Abgleich](../packaging/swiftui/Sources/ServerSync.swift)
  verwendet weiterhin die bestehenden Sitzungs- und Konfliktprüfungen.
- Die [Showbox](../packaging/swiftui/Sources/Showbox.swift) sitzt auf dem
  Schreibtisch in beiden Seitenleisten. Links startet sie mit Story, rechts mit
  Filmen. Die Auswahl zwischen Arbeitsansicht und Showbox wird je Seite separat
  gespeichert. Beim Ausblenden wird der jeweilige Player entfernt. Der Knopf
  in der Fußleiste öffnet die große Ansicht mit Story, Programm, Filmen,
  Hilfe, News und Extras. Die lokalen
  Zeichenprogramme verwenden JavaScriptCore und Core Graphics.
  AVKit spielt gewählte Medien. Die native Oberfläche ist deutsch.
  Der bisherige Browser-Client bleibt separat verfügbar.

Auf einem Intel-Mac mit den Desktop-Abhängigkeiten und PyInstaller in einer
aktiven Python-Umgebung erzeugt `packaging/swiftui/build.sh "$HOME/td-build-$(date +%s)" --test`
aus einem sauberen Checkout ein lokal signiertes App-Paket. Die Prüfungen in
[Tests](../packaging/swiftui/Tests/) verwenden eigene temporäre Verzeichnisse,
prüfen Header, Backend, Graph, Daten, Sync, Showbox und den Schreibtisch in zwei Fensterbreiten.
[Suchtests](../tests/test_ui_search.py) prüfen Treffer und Papierkorbausschluss.
Der Build ändert weder die installierte App noch die Verteilung von Releases.

### Kontext, Suche und Synchronisation

Im Thread öffnet „Kontext“ die belegten Änderungen, Querverweise, Hinweise
auf Widersprüche und mögliche Dubletten. Aus Text gewonnene Vorschläge
sind keine bestätigten Beschlüsse. Die Historie beginnt mit der Erfassung
und enthält höchstens 64 Änderungen je Thread. Unbekannte Autoren bleiben
unbekannt. Workflow-Entwürfe, Agentenvorschläge und Abnahmen bleiben lokal.
Eine Vorlage übergibt keinen Auftrag automatisch an KirOS.

Die Suche gruppiert Fundstellen nach Thread. Bei unvollständiger Abdeckung
bleibt der Hinweis sichtbar. Die Fortsetzung verwendet dieselben Filter.
Die Websuche auf Debian umfasst nur die Projekte des angemeldeten Kontos.
Sie schließt temporäre Whiteboard-Beiträge aus.

Unter „Daten“ wählt der Besitzer das Profil für den nächsten Start.
KiraBridge und das lokale Profil behalten ihre Ordner und Zugangsdaten.
Der Serverstatus verwendet authentifizierte Abfragen über gespeicherte
automatische HTTPS-Bindungen. Ein unbekannter Build bleibt überprüfbar.
Für den [Standvergleich](DEPLOYMENT-CHECK.md) ist kein Datenabgleich nötig.

### Projektkarte

„Projekte“ zeigt echte Projektknoten und unterscheidet davon die aus
übergeordneten Threads gebildeten Projektbereiche. „Bereiche“ fokussiert
einen davon. „Aktueller Thread“ berücksichtigt zusätzlich dessen aktuelle
Whiteboard-Hinweise. Ein Fragezeichen kennzeichnet ungeprüfte Textstellen.
Die Auswahl zeigt Quelle, Revision und gerichtete Beziehungen. Über
„Thread öffnen“ gelangt man zum Ursprung. Die Karte schreibt keine Knoten,
Entscheidungen oder Dateiaktivitäten. „Alle Quellen“ verwendet weiterhin
die vollständige Dokumentenkarte mit ihren Dateifiltern.

### KirOS-Aufträge im Whiteboard

Die bestehenden Whiteboard-Einträge zeigen Aufgaben, Fortschritt, Rückfragen,
Probleme und Ergebnisse von KirOS. Die Befehle `worker.context`, `worker.event`
und `worker.status` verwenden dieselben Daten. Die Richtung der Spiegelbindung
ist lokal → Server. Der Client prüft die Ziel-ID und den Kontext-Hash auf
beiden autorisierten Geräten und wählt vor dem ersten Schreiben einen
gemeinsamen Eigentümer. Die Revisionen dürfen sich unterscheiden.

Die Zuweisung hält die ursprüngliche Revision fest. Empfang und Übernahme
einer Änderung sind getrennte Ereignisse. Eine Verifizierung verweist auf
ein Ergebnis und einen externen Beleg. Das Whiteboard dokumentiert die
Meldung, die Prüfung des Belegs erfolgt im aufrufenden System. Eine neue
Generation benötigt ein bestätigtes Ende durch Abbruch oder Fehler und den
letzten Zwischenstand, ersatzweise die Endmeldung. Auf dem Spiegel bleiben
die importierten Meldungen schreibgeschützt für die Worker-Befehle.

Prüfnachweis für beide Speicherarten in `tests/test_worker_commands.py`.

## Profilweite Sync-Pause / Profile-wide sync pause

In der Server-Synchronisation zeigt die lokale Webansicht bzw. SwiftUI den Zustand
des gesamten gewählten Profils. „Pausieren“ sperrt neue Durchläufe. Bei
`draining` laufen bereits zugelassene Vorgänge aus. Erst `paused` bestätigt die
Ruhe der teilnehmenden Sync-Prozesse. „Fortsetzen“ gilt nur für die angezeigte
Pause. Bei unbekanntem Status neu laden und die Bindung prüfen.

The local status API returns `profile_sync` with a profile fingerprint, state
and, during a pause, its generation ID. Owner controls use the existing protected
POST with `profile`, action `pause_profile` or `resume_profile`, and the latter
requires `pause_id`. Stale requests fail closed. Refresh status after any uncertain
result. A resume allows future scheduled passes without submitting a sync request.
Single-use workers have no manual controls. See [maintenance](maintenance-rehearsal.md).
