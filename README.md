<!-- readme-header-v1: Kopf nach ThreadDesk docs/contracts/readme-header-v1.md. Nicht von Hand umgestalten; scripts/readme_header.py apply/check verwenden. -->

<!-- README-LANGUAGES -->
<p align="center"><strong>English</strong> &nbsp;|&nbsp; <a href="README.de.md">Deutsch</a></p>

<p align="center">
  <img src="assets/readme/normalized/ThreadDesk-large.svg" alt="ThreadDesk" width="256" height="256">
</p>

<p align="center">
  <a href="https://github.com/landjunge/KiraBridge#readme" title="KiraBridge"><img src="assets/readme/normalized/KiraBridge-small.svg" alt="KiraBridge" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/4AllPass#readme" title="4AllPass"><img src="assets/readme/normalized/4AllPass-small.svg" alt="4AllPass" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/TollGate#readme" title="TollGate"><img src="assets/readme/normalized/TollGate-small.svg" alt="TollGate" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/AgentAuthority#readme" title="Agent Authority"><img src="assets/readme/normalized/Agent-Authority-small.svg" alt="Agent Authority" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/BlockDesign#readme" title="BlockDesign"><img src="assets/readme/normalized/BlockDesign-small.svg" alt="BlockDesign" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/KirOS#readme" title="KirOS"><img src="assets/readme/normalized/KirOS-small.svg" alt="KirOS" width="48" height="48"></a>
</p>

<!-- README-MEDIA:START -->
## Screenshots

Screenshots from the running macOS application and earlier backend web views. Image previews open the full-size originals.

_ThreadDesk 0.2.2 · native workspace screenshot (28 December 2026) with isolated synthetic demo data. The other three previews are earlier backend web views (26 December), awaiting native replacements._

<p align="center">
  <a href="assets/readme/media/threaddesk-01-workspace-native-20261228.png" title="Workspace"><img src="assets/readme/media/threaddesk-01-workspace-native-20261228.png" alt="Workspace" width="220"></a>
  <a href="assets/readme/media/threaddesk-02-graph-webdemo.png" title="Graph"><img src="assets/readme/media/threaddesk-02-graph-webdemo.png" alt="Graph" width="220"></a>
  <a href="assets/readme/media/threaddesk-03-knowledge-webdemo.png" title="Knowledge"><img src="assets/readme/media/threaddesk-03-knowledge-webdemo.png" alt="Knowledge" width="220"></a>
  <a href="assets/readme/media/threaddesk-04-data-webdemo.png" title="Backup and restore"><img src="assets/readme/media/threaddesk-04-data-webdemo.png" alt="Backup and restore" width="220"></a>
</p>

<!-- README-MEDIA:END -->


<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="brand/wordmark.svg"><img src="brand/wordmark-light.svg" alt="ThreadDesk" width="384"></picture></p>

<!-- AUTO-DOWNLOADS:START -->
<p align="center">
  <img src="assets/readme/download-macos-apple-silicon.svg" alt="macOS Apple Silicon: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <a href="https://github.com/landjunge/ThreadDesk/releases/download/v0.2.0/ThreadDesk-0.2.0-macOS-Intel.dmg" title="ThreadDesk-0.2.0-macOS-Intel.dmg herunterladen / download"><img src="assets/readme/download-macos-intel.svg" alt="Download macOS Intel 0.2.0" width="190" height="52"></a>
  &nbsp;
  <img src="assets/readme/download-windows.svg" alt="Windows: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <img src="assets/readme/download-linux-desktop.svg" alt="Linux Desktop: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <img src="assets/readme/download-debian-server.svg" alt="Debian Server: In Vorbereitung / Coming soon" width="190" height="52">
</p>
<!-- AUTO-DOWNLOADS:END -->

<!-- family-discovery-v1 -->
## Start here

**Keep a project's decisions and progress where the next person or AI can find them.**

If you know Notion, the starting point is familiar: one place for notes, files and projects. ThreadDesk is built around what happens after a conversation ends. In a project thread you can keep the original idea, decisions, open questions and the next step together, so no one has to reconstruct the work from old chats.

ThreadDesk can be used on its own. In the Family it keeps the shared context, [KirOS](https://github.com/landjunge/KirOS) coordinates the CLI sessions, and [KiraBridge](https://github.com/landjunge/KiraBridge) provides the voice and text connection. A planned helper will keep related threads organized. Today you can use the project workspace and try the published Intel Mac installer; the automated cleanup is still in development.

[KiraBridge Family overview](https://github.com/landjunge/KiraBridge#the-kirabridge-family)

**Contribute:** [See open tasks and report issues](https://github.com/landjunge/ThreadDesk/issues).

**Good first issues:** [Create a first local thread](https://github.com/landjunge/ThreadDesk/issues/178) · [Separate local setup from sync](https://github.com/landjunge/ThreadDesk/issues/179).

## For users

**ThreadDesk is local project memory for AI-assisted work.** Keep decisions, files and current progress together. When you return to a project, the thread shows where to pick up, even after the original chat has ended.

## Features

In development source, the Showboxes add Films (a random demo every minute: general ones and the app's own), Help, News and Extras next to campaigns. Published installers do not include this yet.

The graph overview adjusts to the space available when the inspector opens. The 3D view uses the selected interface language.

- **Organize project work.** Keep notes, decisions and whiteboard entries in threads. The thread head shows what applies, the latest result evidence and the next open step, each linked to its original entry with its real date; missing evidence is stated and newer entries are flagged as "changed since" without replacing anything. Follow relationships in the activity graph and restore accidentally removed threads from the trash.
- **Look up KiraBridge references.** Current state on Mac, web and server shows up to two IDs from the displayed task and latest relevant entry. Earlier IDs stay in the whiteboard history. A whiteboard entry can carry `metadata.work_id` in the form `tw-` followed by 32 lowercase hexadecimal digits. While a local task is open, imported entries stay in history and cannot change its reference or next step. The view counts unresolved sync conflicts and leaves the assignment ambiguous during a whiteboard conflict. Tasks, attempts and sync operations retain separate IDs. The reference grants no access and triggers no job, wake, payment or approval. New sync operations omit invalid legacy work references from the checkpoint base. An invalid pending request stays unchanged for reconciliation and is not sent again.
- **Collect threads for KiraBridge (in development).** Mark threads with K1, K2 or K3 to find them and their whiteboards in the matching KiraBridge collection. [Interface guide](docs/UI-SCHEMA.md)
- **Find files and knowledge.** Import complete files from folders, selections or ZIP archives. The local index records file names, origin and excerpts from supported text formats.
- **Search project context.** Unified MCP search combines thread fields and whiteboard entries in one bounded response and reports coverage limitations.
- **Hand work over.** The CLI and MCP share the same project context. ThreadDesk records handoffs, questions and returns. KiraBridge or another configured client executes work under its own permissions.
- **Back up data.** Portable backups include project state and library copies. Files linked outside the workspace are excluded.
- **Review profiles separately.** The [offline check](docs/SERVER-SYNC.md#getrennte-profilprüfung) verifies HTTPS and legacy loopback bindings on separate copies. It contacts no server and grants no access.

**GitHub, KirOS and sync in development** · These changes describe the source code. The released download may differ.

- **Window controls.** Show or hide either sidebar at the top right. On Mac, the controls share the title bar with the window buttons. In the Mac app, the magnet in the middle links Family windows. Search, Map, language and Help are in the main workspace.

- **Check GitHub status** (`682e29e`). Use `github.bind` to link each of the six product threads to its designated repository for KiraBridge, ThreadDesk, KirOS, 4AllPass, TollGate or Agent Authority. Opening a linked thread shows the local branch, full commit SHA and, for a unique match, the pull request and check results. This requires a matching local checkout and GitHub access through `gh`. The comparison is read-only and sends no thread content. It distinguishes push, merge and installation status and leaves missing or conflicting evidence unresolved.
- **Track KirOS work.** Compare the outgoing sync ID from `worker.context` with the exact peer thread and check both context hashes. Route writes to one owner. `worker.event` records assignments, change receipts, checkpoints and results in its whiteboard. `worker.status` shows their history. ThreadDesk does not launch a worker or resend messages.
- **KirOS housekeeping** (`f2d362a`). ThreadDesk no longer uses Ollama or offers local model selection, execution or queuing. The handoff remains pending because ThreadDesk cannot yet send jobs to the central KirOS service.
- **Server sync**. The development version syncs up to 8 MiB of project metadata per document when both peers are updated. The project page reports a missing or blank access token on opening and on each status refresh, even in manual mode. This check needs no contact with the sync server. The warning clears on the next refresh after the token is restored. The page separates device activity from local confirmation. It flags a changed local thread revision without claiming a fresh server check. Review current server values before resolving conflicts. Automatic sync pauses on unconfirmed metadata writes. A separately approved one-time sync covers a single project binding.

**After reconnecting.** In this development version, compare the work reference in Current state with the original whiteboard entry. When two tasks have the same title, use the reference to distinguish them. Resolve a reported conflict before relying on the assignment. Syncing an entry leaves execution with KiraBridge.

## Downloads

**Private test builds:** An installed development build may be newer than the public downloads. Private packages are not public releases.

| Status | Availability |
| --- | --- |
| **Released** | The buttons above show available installers by platform. [Releases and checksums](https://github.com/landjunge/ThreadDesk/releases) |
| **Development source** | The 3D graph now follows the selected language. Small groups use a compact overview so connected nodes stay within reach when zooming. Work on search, the family app bar and project workflows continues in source. New graph-view title drafts are retained in the same local browser profile and workspace until submitted. While a sync is running, Desktop Configure reports that the binding is busy and leaves the saved settings intact. The optional left and right Showboxes share one player between the browser and the Mac app. The technical documentation describes the scope and limits. |
| **Graph in development** | Select a node in 2D or 3D to highlight its neighbors. In 3D, drag to rotate and hold Alt while dragging to pan. Click a file in the inspector to preview it. The folder icon shows the stored library copy in the file manager. |
| **In preparation** | Shared server and voice workflows depend on configured peers and their permissions. |

The historical [0.1.1rc1 release](https://github.com/landjunge/ThreadDesk/releases/tag/v0.1.1rc1) documents its checksums and build metadata.

## Installation

**SwiftUI preview for Intel Macs running macOS 13 or later.** The [separate development build](docs/UI-SCHEMA.md) brings the KiraBridge header, workspace, search and map into a native window. Toggle either sidebar at the top right. Drag either divider to resize both sidebars equally. On the desk, open “Showbox” on the left for the story or on the right for films. Each side works independently. A green magnet indicates linked windows. Open “Karte 2D / 3D” to switch between the flat map, 3D view and list. Drag to rotate the 3D map or hold Option and drag to pan. Project planning, server sync, the library, backups and Showbox open directly in SwiftUI. The published DMG does not yet include this preview.

Open “Kontext” in a thread to review changes, sources, backlinks and task plans. “Daten” shows server connections and lets you choose the workspace for the next launch. The [deployment check](docs/DEPLOYMENT-CHECK.md) compares your checkout, GitHub, installed app and server. The project map shows tasks, decisions and dependencies. A question mark flags unverified suggestions. Choose “Alle Quellen” for the document map.

1. Download the DMG from the official release and compare the SHA-256 checksum. On an Intel Mac running macOS 11 or later, open the DMG and drag `ThreadDesk.app` to **Applications**. The app includes its local server.
2. If macOS blocks the ad-hoc-signed app on first launch, choose **System Settings → Privacy & Security → Open Anyway** for this app. [Apple instructions](https://support.apple.com/en-us/102445)
3. Create a thread and add a note or import files. Back up your workspace before replacing the app. In the development version, new Mac installations use `~/Documents/KiraBridge Family/ThreadDesk/` for working files and `~/Library/Application Support/KiraBridge Family/ThreadDesk/` for internal data. Existing `~/.threaddesk` workspaces and configured `THREADDESK_HOME` paths stay in place.

## Documentation

In development, desktop sync records the previous file before replacement. Reopen the same project with its original checkpoint to recover an interrupted replacement. A broken binding no longer stops unrelated projects.

- [0.2.0 release notes](docs/RELEASE-NOTES-0.2.0.md#english)
- [Library and backup](docs/contracts/library-backup-v1.md) · [Local search](docs/LOCAL-SEARCH.md)
- [MCP interface](docs/MCP.md) · [Server and sync](docs/SERVER-SYNC.md)
- [Interface and implementation scope](docs/UI-SCHEMA.md)
- [Historical CLI and project notes (November 2026)](docs/README-REFERENCE-20261130.md#für-entwickler) · [Earlier README](docs/README-REFERENCE-20261130.md)

Project sync keeps temporary board notes local. Corrections follow the original entry and its predecessor. Unlinking a shared relative path keeps the file on disk.

ThreadDesk is part of the Netzwerkpunkt tool family. KiraBridge connects the products through separately configured voice and computer-control workflows.

## Deutsch

### Für Nutzer

**ThreadDesk ist das lokale Projektgedächtnis für deine KI-Arbeit.** Halte fest, was entschieden ist, welche Dateien dazugehören und wo es weitergeht. Beim Wiedereinstieg findest du den Arbeitsstand im Thread, auch wenn das ursprüngliche Gespräch längst beendet ist.

### Funktionen

Die Graphübersicht passt sich beim Öffnen des Inspektors an den verfügbaren Platz an. Die 3D-Ansicht verwendet die gewählte Sprache.

- **Projekte organisieren.** Ordne Notizen, Entscheidungen und Whiteboard-Einträge Threads zu. Der Threadkopf zeigt, was gilt, den letzten Ergebnisbeleg und den nächsten offenen Schritt, jeweils mit Link zum Originaleintrag und echtem Datum; fehlender Nachweis wird benannt, neuere Einträge erscheinen als „Seitdem geändert“, ohne etwas zu ersetzen. Verfolge Zusammenhänge im Aktivitätsgraphen und stelle versehentlich entfernte Threads aus dem Papierkorb wieder her.
- **KiraBridge-Referenzen nachschlagen.** „Aktueller Stand“ zeigt auf Mac, Web und Server höchstens zwei Kennungen aus der angezeigten Aufgabe und dem letzten fachlichen Beitrag. Frühere Kennungen bleiben im Whiteboard-Verlauf. Ein Whiteboard-Eintrag kann in `metadata.work_id` eine Kennung aus `tw-` und 32 kleinen Hexadezimalzeichen mitführen. Bei einer offenen lokalen Aufgabe bleiben importierte Beiträge im Verlauf und ändern weder deren Referenz noch den nächsten Schritt. Offene Sync-Konflikte werden gezählt. Bei einem Whiteboard-Konflikt bleibt die Zuordnung offen. Aufgaben, Versuche und Sync-Operationen behalten eigene Kennungen. Die Referenz erteilt keine Rechte und löst weder Auftrag noch Weckruf, Zahlung oder Freigabe aus. Neue Sync-Vorgänge lassen ungültige alte Auftragskennungen aus der Vergleichsbasis weg. Ungültige offene Anfragen bleiben für den Abgleich unverändert gespeichert und werden nicht erneut gesendet.
- **Threads für KiraBridge sammeln (in Entwicklung).** Markiere Threads mit K1, K2 oder K3, um sie und ihre Whiteboards in der passenden KiraBridge-Sammlung zu finden. [Oberflächenbeschreibung](docs/UI-SCHEMA.md)
- **Dateien und Wissen finden.** Importiere vollständige Dateien aus Ordnern, Auswahlen oder ZIPs in die lokale Bibliothek. Der Index erfasst Dateinamen, Herkunft und Textauszüge aus unterstützten Textformaten.
- **Projektkontext durchsuchen.** Die einheitliche MCP-Suche bündelt Thread-Felder und Whiteboard-Einträge in einer begrenzten Antwort und weist Abdeckungslücken aus.
- **Arbeitsstände übergeben.** CLI und MCP greifen auf denselben Projektkontext zu. ThreadDesk dokumentiert Übergaben, Rückfragen und Rückgaben. KiraBridge oder ein anderer eingerichteter Client führt die Arbeit mit eigenen Berechtigungen aus.
- **Daten sichern.** Die portable Backup-Funktion sichert Projektstände und Bibliothekskopien. Externe Dateiverweise außerhalb des Arbeitsbereichs sind nicht Teil der Sicherung.
- **Profile getrennt prüfen.** Die [Offline-Prüfung](docs/SERVER-SYNC.md#getrennte-profilprüfung) vergleicht HTTPS-Bindungen und lokale Altbindungen auf getrennten Kopien. Sie verbindet sich mit keinem Server und erteilt keine Zugriffsrechte.

**GitHub, KirOS und Synchronisierung im Entwicklungsstand** · Diese Angaben gelten für den Quellcode. Der veröffentlichte Download kann abweichen.

- **Fenster bedienen.** Oben rechts blendest du die Seitenleisten ein oder aus. Auf dem Mac sitzen die Schalter in der Titelleiste neben den Fensterknöpfen. Der Magnet in der Mitte verbindet die Fenster der Familie. Suche, Karte, Sprache und Hilfe findest du im Hauptbereich.

- **GitHub-Stand prüfen** (`682e29e`). Die sechs Produktthreads für KiraBridge, ThreadDesk, KirOS, 4AllPass, TollGate und Agent Authority lassen sich mit `github.bind` fest ihrem jeweiligen Repository zuordnen. Beim Öffnen zeigt ThreadDesk den lokalen Branch, den vollständigen Commit und bei eindeutigem Treffer den Pull Request mit Prüfergebnis. Der Abgleich erfordert einen passenden lokalen Checkout und GitHub-Zugriff über `gh`. Er liest nur, sendet keine Thread-Inhalte und unterscheidet Push, Merge und Installation. Fehlende oder widersprüchliche Nachweise bleiben offen.
- **KirOS-Hausmeister** (`f2d362a`). ThreadDesk verwendet Ollama nicht mehr. Die lokale Modellauswahl, Ausführung und Warteschlange entfallen. Der Thread zeigt „Übergabe offen“, weil ThreadDesk noch keine Aufträge an den zentralen KirOS-Dienst senden kann.
- **Server-Synchronisierung**. Der Entwicklungsstand synchronisiert bis zu 8 MiB Projektmetadaten pro Dokument, wenn beide Seiten aktualisiert sind. Fehlt der Zugangsschlüssel oder enthält er nur Leerraum, zeigt die Projektseite das sofort und bei jeder Statusabfrage an. Dazu ist auch bei manueller Synchronisierung kein Serverkontakt nötig. Nach der Korrektur verschwindet die Warnung beim nächsten Statusabruf. Die Seite trennt Geräteaktivität und lokale Bestätigung. Sie kennzeichnet eine geänderte lokale Threadrevision. Der aktuelle Serverstand bleibt bis zur erneuten Prüfung offen. Prüfe bei Konflikten zuerst die aktuellen Serverwerte. Bleibt die Speicherung von Metadaten unbestätigt, hält die Automatik an. Der separat freigegebene Einmalabgleich gilt für genau eine Projektbindung.

**Nach dem Wiederverbinden.** Vergleiche in diesem Entwicklungsstand die Auftragskennung unter „Aktueller Stand“ mit dem ursprünglichen Whiteboard-Eintrag. So kannst du gleichnamige Aufgaben unterscheiden. Kläre angezeigte Konflikte, bevor du dich auf die Zuordnung verlässt. Die Ausführung bleibt auch nach dem Abgleich bei KiraBridge.

### Downloads

**Private Testpakete:** Installierte Entwicklungsstände können aktueller sein als die öffentlichen Downloads. Private Pakete sind keine öffentlichen Releases.

| Stand | Verfügbarkeit |
| --- | --- |
| **Veröffentlicht** | Der veröffentlichte Installer ist für Intel-Macs. [Releases und Prüfsummen](https://github.com/landjunge/ThreadDesk/releases) |
| **Entwicklungsstand** | Der 3D-Graph übernimmt die gewählte Sprache. Kleine Gruppen erscheinen kompakt, damit verbundene Knoten beim Zoomen erreichbar bleiben. Der Quellcode entwickelt unter anderem Suche, Familienleiste und Projektabläufe weiter. Titelentwürfe neuer Graphansichten bleiben bis zum Absenden im selben lokalen Browserprofil und Arbeitsbereich erhalten. Während eines Abgleichs meldet die Desktop-Konfiguration die belegte Bindung und behält die gespeicherten Einstellungen bei. Die optionalen Showboxen links und rechts verwenden im Browser und in der Mac-App dieselbe Wiedergabe. Details und Grenzen stehen in der technischen Dokumentation. |
| **Graph im Quellcode** | Wähle in 2D oder 3D einen Knoten aus, um seine Nachbarn hervorzuheben. In 3D drehst du die Ansicht durch Ziehen und verschiebst sie mit Alt und Ziehen. Ein Klick auf eine Datei im Inspektor öffnet die Vorschau. Das Ordnersymbol zeigt die Bibliothekskopie im Dateimanager. |
| **In Vorbereitung** | Gemeinsame Server- und Sprachabläufe hängen vom eingerichteten Gegenstück und dessen Freigaben ab. |

Im Quellstand bieten die Showboxen neben den Kampagnen die Reiter Filme (jede Minute eine zufällige Demo: allgemeine und eigene der App), Hilfe, News und Extras. Veröffentlichte Installer enthalten das noch nicht.

Das historische [0.1.1rc1-Release](https://github.com/landjunge/ThreadDesk/releases/tag/v0.1.1rc1) dokumentiert seine Prüfsummen und Build-Metadaten.

### Installation

**SwiftUI-Vorschau für Intel-Macs ab macOS 13.** Der [separate Entwicklungsbuild](docs/UI-SCHEMA.md) bringt den KiraBridge-Header, den Schreibtisch, die Suche und die Karte in ein natives Fenster. Oben rechts blendest du die Seitenleisten einzeln aus. Ziehe an einer Trennlinie, um beide Seitenleisten gleich breit einzustellen. Auf dem Schreibtisch öffnet „Showbox“ links die Story und rechts die Filme. Beide Seiten lassen sich unabhängig bedienen. Ein grüner Magnet verbindet die Fenster. Unter „Karte 2D / 3D“ wechselst du zwischen Fläche, räumlicher Ansicht und Liste. Ziehen dreht die 3D-Karte, ⌥ und Ziehen verschiebt sie. Projektplanung, Server-Abgleich, Bibliothek, Sicherungen und Showbox öffnen sich direkt in SwiftUI. Die Vorschau ist im veröffentlichten DMG noch nicht enthalten.

1. Lade das DMG aus dem offiziellen Release und vergleiche die SHA-256-Prüfsumme. Öffne es auf einem Intel-Mac ab macOS 11 und ziehe `ThreadDesk.app` nach **Programme**. Die App bringt ihren lokalen Server mit.
2. Wenn macOS die ad-hoc signierte App beim ersten Öffnen blockiert, wähle für diese App unter **Systemeinstellungen → Datenschutz & Sicherheit → Dennoch öffnen**. [Apple-Anleitung](https://support.apple.com/en-us/102445)
3. Lege einen Thread an und speichere eine Notiz oder importiere Dateien. Sichere vor dem Ersetzen der App deinen Arbeitsbereich. Im Entwicklungsstand verwenden neue Mac-Installationen `~/Documents/KiraBridge Family/ThreadDesk/` für Arbeitsdateien und `~/Library/Application Support/KiraBridge Family/ThreadDesk/` für interne Daten. Bestehende Arbeitsbereiche in `~/.threaddesk` und konfigurierte Pfade in `THREADDESK_HOME` bleiben erhalten.

### Dokumentation

Im Entwicklungsstand protokolliert die Desktop-Synchronisation die Vorgängerdatei vor dem Austausch. Öffne das Projekt nach einer Unterbrechung mit seinem ursprünglichen Synchronisationsstand erneut. Eine defekte Bindung hält andere Projekte nicht mehr auf.

- [Release-Notizen 0.2.0](docs/RELEASE-NOTES-0.2.0.md)
- [Bibliothek und Backup](docs/contracts/library-backup-v1.md) · [Lokale Suche](docs/LOCAL-SEARCH.md)
- [MCP-Schnittstelle](docs/MCP.md) · [Server und Synchronisation](docs/SERVER-SYNC.md)
- [Oberfläche und Funktionsgrenzen](docs/UI-SCHEMA.md)
- [Historische CLI- und Projekthinweise (November 2026)](docs/README-REFERENCE-20261130.md#für-entwickler) · [Frühere README-Fassung](docs/README-REFERENCE-20261130.md)

Befristete Boardnotizen bleiben lokal. Korrekturen folgen dem Original und ihrem Vorgänger. Beim Lösen einer geteilten relativen Referenz bleibt die Datei auf dem Datenträger.

ThreadDesk gehört zur Netzwerkpunkt-Werkzeugfamilie. KiraBridge verbindet die Werkzeuge über gesondert eingerichtete Sprach- und Steuerungsabläufe.

## License / Lizenz

**Netzwerkpunkt Personal Use License 1.0 — custom source-available terms.**

Private, non-business use is free, including installation, private modifications and private self-hosting. Internal business or professional use, resale and paid services require prior written permission or a separate license from the rightsholder. No general redistribution permission is granted.

See the [full German license and English translation](LICENSE); the German text governs. This is not a standard open-source license and has not undergone legal review. Historical license grants, including earlier MIT rights, remain intact. Existing downloads and older releases may retain their original terms; this change does not retroactively relicense them.

**Netzwerkpunkt Personal Use License 1.0 — individuelle Source-available-Lizenz.**

Private, nicht geschäftliche Nutzung ist kostenlos erlaubt, einschließlich Installation, eigener privater Anpassungen und privatem Self-Hosting. Interner Firmeneinsatz, berufliche Nutzung, Weiterverkauf und kostenpflichtige Dienste benötigen eine vorherige schriftliche Erlaubnis beziehungsweise gesonderte Lizenz des Rechteinhabers. Es gibt keine allgemeine Weiterverteilungserlaubnis.

Maßgeblich ist die [vollständige Lizenz auf Deutsch mit englischer Übersetzung](LICENSE). Dies ist keine Open-Source-Standardlizenz; eine anwaltliche Prüfung wurde nicht durchgeführt. Bereits eingeräumte Rechte historischer Fassungen, einschließlich früherer MIT-Rechte, bleiben erhalten. Vorhandene Downloads und ältere Releases können noch unter ihren damaligen Bedingungen stehen; diese Änderung schreibt ihre Lizenz nicht rückwirkend um.
