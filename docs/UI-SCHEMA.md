# ThreadDesk-UI-Schema / ThreadDesk UI schema

Dieses Dokument beschreibt den technischen Vertrag der ThreadDesk-Oberfläche. Die Family-Referenz ist Agent Authority gemäß Big Plan `7fb455b083f7:cd7aae5362cd` und `7fb455b083f7:eb87628ca009`, mit geprüftem Quellenverweis `dc7564478949:3f91e047ba0b`. ThreadDesk-spezifische Entscheidungen liegen in `8b7f304ee839:ee1ce825f9fd`. Der [UI-Plan von August 2026](UI.md) bleibt als historische Grundlage erhalten.

## Rahmen und Navigation / Shell and navigation

| Bereich | Bestehende Implementierung | Verantwortung |
| --- | --- | --- |
| Fenster | [Tauri-Host](../packaging/tauri/src-tauri/src/main.rs) mit einer WebView zum lokalen ThreadDeskServer | Betriebssystem-Fensterbedienung, geprüfter Wechsel zu einer Family-App mit Katalogkennung |
| Gemeinsamer Kopf | [`base.html`](../src/threaddesk/ui/templates/base.html) und [Family-Adapter](../src/threaddesk/ui/static/threaddesk-product-header.js) | Wortmarke, Build-Hinweis, fünf Produktziele, DE/EN |
| Produktnavigation | `base.html`, zweite Kopfzeile | Threads, Suche, Projekte, Wissenspool, Daten, Karte und Papierkorb. Aktuelle Seite per `aria-current` |
| Schreibtisch | [`workspace.html`](../src/threaddesk/ui/templates/partials/workspace.html) und [`thread_detail.html`](../src/threaddesk/ui/templates/partials/thread_detail.html) | Links Threads, Gate und Raum. In der Mitte ausgewählter Thread, aktueller Stand, Whiteboard-Verlauf und Notizen. Rechts aufklappbare Dateien, Zwischenstände, Prompt, Hausmeister, Beziehungen und Übergabepaket |
| Wissensgraph | [`map.html`](../src/threaddesk/ui/templates/map.html) | Eigene Fachwerkzeuge für Suche, Filter und Kamera. Ein separater Graph-Inspektor für Auswahl und Dateien; Linksspalte des Schreibtischs ist hier nicht eingebunden |

Die WebView zeigt denselben oberen Rahmen wie der eigenständige lokale Browser. Produktwechsel und Seitennavigation haben unterschiedliche Aufgaben. Lokale Kontextaktionen wie Grafikfilter oder „Whiteboard schließen“ bleiben an ihrem jeweiligen Arbeitsobjekt. Im beobachteten Schreibtisch führen zwei Links zur selben Route `/whiteboards`. Der Browser zeigt fehlende Produktziele ausdrücklich an. Ein Start- oder Fenstersignal bestätigt für sich keinen Dienststatus.

## Rollen und Bedienelemente / Controls and state

- Die beiden festen Schreibtischspalten bieten „Showbox links“ und „Showbox rechts“. Threads und Werkzeuge bleiben die Standardansichten. Beide Seiten nutzen dieselben [Wiedergabe-Assets](../src/threaddesk/ui/static/showbox.mjs) im Browser und im Tauri-WebView. Jede Showbox lässt sich in den Einstellungen ausblenden. Die reguläre Ansicht erscheint dann wieder ohne Registerzeile. Pfeiltasten sowie Pos1 und Ende wechseln die jeweils sichtbaren Register. Kampagnenwahl, ZIP-Import und Cache liegen getrennt pro Seite im Browserprofil. Der paketierte Mac verwendet seinen bestehenden stabilen Profilport. Für eine Installation ohne Showbox kann der Betreiber `THREADDESK_SHOWBOX_BASE_URL` leer setzen.

- Die gemeinsame [NetzwerkPunkt-Bedienbasis](../src/threaddesk/ui/static/networkpunkt.css) verwendet Systemschrift mit 12, 14, 16 und 24 CSS-Pixeln und Abstände von 4, 8, 12, 16, 24 und 32 Pixeln. Bedienelemente mit einer Zeile sind 40 Pixel hoch. Die fünf Family-Ziele haben 44 × 44 Pixel. Standardaktionen, primäre Aktionen und Statusauswahlen teilen Maße und Fokusdarstellung. Ihre jeweilige Semantik bleibt bei Navigation oder Umbau erhalten.
- Navigationslinks zeigen den aktuellen Ort mit `aria-current`. Statuschips und umschaltbare Graphaktionen kennzeichnen ihren Zustand mit `aria-pressed`. Aufklappbare Bereiche verwenden beschriftete `details`-Elemente. Der Graph-Inspektor verwendet `aria-expanded` und die Tabs „Auswahl“ und „Dateien“. Fokus und Bedienung bleiben auch bei ausgeblendeter Scrollbar sichtbar beziehungsweise per Tastatur zugänglich. Die Tastenhilfe bindet den Fokus und gibt ihn beim Schließen an den Auslöser zurück.
- [Gate](../src/threaddesk/ui/templates/partials/gate.html) zeigt Ausführungs- und Übergabezähler, Tagesgrenzen und Abkühlzeit. [Raum](../src/threaddesk/ui/templates/partials/room.html) zeigt Verbindung, Abgleich und vorhandene Raumrollen. Ein Raum mit Leserechten macht neue Einträge privat. Die Teiloption im [Whiteboard](../src/threaddesk/ui/templates/partials/whiteboard.html) bleibt dann deaktiviert. Ein Gate-Zähler, eine Raumrolle und eine bestätigte Graph-Aktivität beantworten unterschiedliche Fragen.
- Der Sprachenkatalog steuert Deutsch und Englisch sowie Klartext und Fachsprache. Zustandsanzeigen brauchen aussagekräftigen Text zusätzlich zur Farbe. Der rohe Threadstatus `idea` in der deutschen Ansicht ist ein beobachteter Ist-Fall. Eine von der Oberfläche angezeigte Rückgabe, eine ausdrückliche Ergebnisentscheidung und die Abnahme des gesamten Auftrags bleiben getrennte Zustände. Eine unklare Schreibantwort behält ihren sichtbaren Status bis zur Klärung der ursprünglichen Anfrage.

- Während ein Datei- oder Metadatenabgleich die Projektbindung belegt, weist die Desktop-Synchronisierung das Speichern der Konfiguration sofort mit HTTP 409 ab. Der lesbare Bindungsstatus bleibt verfügbar.
- Die KiraBridge-Sammlungen K1, K2 und K3 lassen sich im Kopf des aktiven Threads unabhängig umschalten. `aria-pressed` kennzeichnet die Auswahl. Die Whiteboard-Liste zeigt die Markierungen desselben Threads. Die Auswahl ist Arbeitsbereichsmetadatum und verwendet den vorhandenen revisionsgebundenen Thread-Schreibweg. Raumrollen und Dateifreigaben bleiben davon unabhängig.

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

## Fenstergrößen und Family-Abnahme / Window sizes and family acceptance

Tauri öffnet regulär mit 1360 × 780 Punkten und erlaubt mindestens 940 × 640 Punkte. Im Browser verwendet [`five-tool-host.css`](../src/threaddesk/ui/static/five-tool-host.css) bis 1100 CSS-Pixel kompaktere feste Spalten. Bis 760 CSS-Pixel umbrechen die Kopfzeilen. Tauri-Fensterpunkte und Browser-CSS-Pixel sind getrennte Prüfeinheiten.

| Geprüfter Browser-Viewport | Schreibtisch links / Mitte / rechts | Inspektor im Graphen |
| --- | --- | --- |
| 940 × 640 | 208 / 464 / 232 px | 320 px |
| 1360 × 780 | 232 / 816 / 264 px | 400 px |

Die Werte sind aus einem synthetischen Arbeitsbereich in Chromium gemessen, ohne horizontales Scrollen des Dokuments. Die Höhe und Breite des eigentlichen Inhalts ergeben sich aus Einrückung, Kopfzeile und Abständen. Der Schreibtischkopf misst in beiden Breiten 101 CSS-Pixel, einschließlich der 40-Pixel-Produktnavigation. Die Karte hat zusätzlich eine eigene Fachtoolbar.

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

Gezielt betroffene Workflows lassen sich mit folgenden vorhandenen Fixtures prüfen:

```sh
python -m pytest -q \
  tests/test_desk_browser.py::test_user_keeps_notes_and_snapshot_across_restart \
  tests/test_graph_workspace_browser.py::test_inspector_file_action_and_resize_preserve_workspace_and_camera \
  tests/test_room_browser.py::test_team_room_real_browser
```

Am 29.11.2026 bestanden die fünf Family-Fälle und der Fokusfall auf Quellstand `abb8fa5`. Das tatsächlich laufende Tauri-Intel-Paket 0.2.0 meldete `bfb03ca`, Build `20261118T212702Z`. Die für dieses Schema geprüften Templates und UI-Dateien stimmten bytegenau überein. Eine weitere lokale App mit derselben Versionsnummer enthielt `fc0bef9`, Build `20261109T074628Z`. Diese Angaben belegen die geprüften Varianten. Eine native Abnahme erfasst zusätzlich den exakten Paket- und Quellpin, prüft die tatsächlichen Fenstermaße und hält UI-Evidenz ohne private Arbeitsinhalte fest.
