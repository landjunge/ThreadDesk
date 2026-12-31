<!-- readme-header-v1: Kopf nach ThreadDesk docs/contracts/readme-header-v1.md. Nicht von Hand umgestalten; scripts/readme_header.py apply/check verwenden. -->

<!-- README-LANGUAGES -->
<p align="center"><a href="README.md">English</a> &nbsp;|&nbsp; <strong>Deutsch</strong></p>

<p align="center">
  <img src="assets/readme/normalized/ThreadDesk-large.svg" alt="ThreadDesk" width="256" height="256">
</p>

<p align="center">
  <a href="https://github.com/landjunge/KiraBridge/blob/main/README.de.md" title="KiraBridge"><img src="assets/readme/normalized/KiraBridge-small.svg" alt="KiraBridge" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/4AllPass/blob/main/README.de.md" title="4AllPass"><img src="assets/readme/normalized/4AllPass-small.svg" alt="4AllPass" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/TollGate/blob/main/README.de.md" title="TollGate"><img src="assets/readme/normalized/TollGate-small.svg" alt="TollGate" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/AgentAuthority/blob/master/README.de.md" title="Agent Authority"><img src="assets/readme/normalized/Agent-Authority-small.svg" alt="Agent Authority" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/BlockDesign/blob/main/README.de.md" title="BlockDesign"><img src="assets/readme/normalized/BlockDesign-small.svg" alt="BlockDesign" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/KirOS/blob/main/README.de.md" title="KirOS"><img src="assets/readme/normalized/KirOS-small.svg" alt="KirOS" width="48" height="48"></a>
</p>

<!-- README-MEDIA:START -->
<!-- README-MEDIA:END -->


<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="brand/wordmark.svg"><img src="brand/wordmark-light.svg" alt="ThreadDesk" width="384"></picture></p>

<!-- AUTO-DOWNLOADS:START -->
<p align="center">
  <a href="https://github.com/landjunge/ThreadDesk/releases/download/v0.2.2/ThreadDesk-0.2.2-macOS-AppleSilicon.pkg" title="ThreadDesk-0.2.2-macOS-AppleSilicon.pkg herunterladen / download"><img src="assets/readme/download-macos-apple-silicon.svg" alt="Download macOS Apple Silicon 0.2.2 · PKG" width="190" height="52"></a>
  &nbsp;
  <a href="https://github.com/landjunge/ThreadDesk/releases/download/v0.2.2/ThreadDesk-0.2.2-macOS-Intel.pkg" title="ThreadDesk-0.2.2-macOS-Intel.pkg herunterladen / download"><img src="assets/readme/download-macos-intel.svg" alt="Download macOS Intel 0.2.2 · PKG" width="190" height="52"></a>
  &nbsp;
  <img src="assets/readme/download-windows.svg" alt="Windows: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <img src="assets/readme/download-linux-desktop.svg" alt="Linux Desktop: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <a href="https://github.com/landjunge/ThreadDesk/releases/download/v0.2.2/ThreadDesk-0.2.2-Linux-Server.tar.gz" title="ThreadDesk-0.2.2-Linux-Server.tar.gz herunterladen / download"><img src="assets/readme/download-debian-server.svg" alt="Download Debian Server 0.2.2" width="190" height="52"></a>
</p>
<!-- AUTO-DOWNLOADS:END -->

<!-- family-discovery-v1 -->
## Einstieg

**ThreadDesk ist das lokale Projektgedächtnis für dich und deine KI-Werkzeuge.** Jedes Projekt hat einen Thread mit Notizen, Entscheidungen, Dateien, offenen Fragen und dem nächsten Schritt. Ist ein Gespräch beendet, kannst du oder eine andere KI dort weitermachen, ohne alte Chats zu durchsuchen.

Wenn du Notion kennst, kennst du den Ausgangspunkt: ein Ort für Notizen, Dateien und Projekte. Deine Daten bleiben auf deinem Rechner. Der Abgleich mit einem Server ist freiwillig.

ThreadDesk funktioniert allein. In der KiraBridge Family merkt es sich den Arbeitsstand, [KirOS](https://github.com/landjunge/KirOS/blob/main/README.de.md) koordiniert die KI-Sitzungen und über [KiraBridge](https://github.com/landjunge/KiraBridge/blob/main/README.de.md) bedienst du es per Sprache oder Text. [Übersicht der Family](https://github.com/landjunge/KiraBridge-Family#readme)

## Funktionen

- **Projekte in Threads festhalten.** Sammle Notizen, Entscheidungen und Whiteboard-Einträge. Oben im Thread steht, was gilt, was zuletzt herauskam und was als Nächstes offen ist.
- **Wiederfinden.** Durchsuche Threads, Whiteboards und deine Dateibibliothek. Die Suche erfasst Dateinamen, Herkunft und Text aus unterstützten Formaten.
- **Zusammenhänge sehen.** Eine Karte in 2D oder 3D zeigt, wie Aufgaben, Entscheidungen und Dateien zusammenhängen.
- **Dateien sammeln.** Importiere Ordner, einzelne Dateien oder ZIP-Archive in die lokale Bibliothek.
- **Arbeit übergeben.** KI-Werkzeuge lesen denselben Projektstand über MCP oder die Kommandozeile. ThreadDesk hält Übergaben, Rückfragen und Ergebnisse fest. Ausgeführt wird die Arbeit in KiraBridge oder einem anderen Werkzeug, das du eingerichtet hast.
- **Sichern und wiederherstellen.** Eine portable Sicherung enthält Projektstände und Bibliothekskopien. Dateien, die nur von außerhalb verknüpft sind, gehören nicht dazu. Entfernte Threads holst du aus dem Papierkorb zurück.
- **Abgleichen, wenn du willst.** Verbinde deinen eigenen Server und pausiere den Abgleich jederzeit für ein ganzes Profil.

**Noch in Entwicklung:** das automatische Aufräumen zusammengehöriger Threads über KirOS. ThreadDesk kann dorthin noch keine Aufträge senden.

## Downloads

Die Schaltflächen oben führen zu den aktuellen Paketen: macOS für Apple Silicon und Intel sowie ein Archiv für Linux-Server. Windows und Linux Desktop sind in Vorbereitung. Die aktuellen Pakete sind Vorabversionen. [Alle Releases und Prüfsummen](https://github.com/landjunge/ThreadDesk/releases)

## Installation

Du brauchst macOS 13 oder neuer.

1. Lade das Paket für deinen Mac und vergleiche die SHA-256-Prüfsumme mit der Release-Seite.
2. Bei einem Update: Sichere deinen Arbeitsbereich und beende ThreadDesk.
3. Öffne das Paket:

<!-- MAC-INSTALL:START -->
- **macOS Apple Silicon** — Öffne das PKG und folge dem Installationsprogramm. Es installiert ThreadDesk in **Programme**.
- **macOS Intel** — Öffne das PKG und folge dem Installationsprogramm. Es installiert ThreadDesk in **Programme**.
<!-- MAC-INSTALL:END -->

4. Blockiert macOS den ersten Start, wähle für ThreadDesk **Systemeinstellungen → Datenschutz & Sicherheit → Dennoch öffnen**. Die App ist nicht von Apple notarisiert. [Apple-Anleitung](https://support.apple.com/en-us/102445)
5. Lege deinen ersten Thread an und schreibe eine Notiz oder importiere Dateien.

Neue Installationen legen Arbeitsdateien in `~/Documents/KiraBridge Family/ThreadDesk/` und interne Daten in `~/Library/Application Support/KiraBridge Family/ThreadDesk/` ab. Ein vorhandener Arbeitsbereich in `~/.threaddesk` oder `THREADDESK_HOME` bleibt, wo er ist.

Für den Server lies zuerst [Server und Synchronisation](docs/SERVER-SYNC.md).

## Dokumentation

- [Oberfläche](docs/UI-SCHEMA.md) · [Lokale Suche](docs/LOCAL-SEARCH.md) · [Bibliothek und Backup](docs/contracts/library-backup-v1.md)
- [MCP-Schnittstelle](docs/MCP.md) · [Server und Synchronisation](docs/SERVER-SYNC.md)
- [Entwicklungsnotizen](docs/DEVELOPMENT-NOTES.de.md): Details zu Abgleich, GitHub-Stand, KirOS und Karte
- [Release-Notizen 0.2.0](docs/RELEASE-NOTES-0.2.0.md) · [Frühere README-Fassung](docs/README-REFERENCE-20261130.md)

**Mitmachen:** [Offene Aufgaben und Fehler](https://github.com/landjunge/ThreadDesk/issues) · Für den Anfang: [Ersten lokalen Thread anlegen](https://github.com/landjunge/ThreadDesk/issues/178), [Lokale Nutzung von Sync trennen](https://github.com/landjunge/ThreadDesk/issues/179)

## Lizenz

**Netzwerkpunkt Personal Use License 1.0 — individuelle Source-available-Lizenz.**

Private, nicht geschäftliche Nutzung ist kostenlos erlaubt, einschließlich Installation, eigener privater Anpassungen und privatem Self-Hosting. Interner Firmeneinsatz, berufliche Nutzung, Weiterverkauf und kostenpflichtige Dienste benötigen eine vorherige schriftliche Erlaubnis beziehungsweise gesonderte Lizenz des Rechteinhabers. Es gibt keine allgemeine Weiterverteilungserlaubnis.

Maßgeblich ist die [vollständige Lizenz auf Deutsch mit englischer Übersetzung](LICENSE). Dies ist keine Open-Source-Standardlizenz; eine anwaltliche Prüfung wurde nicht durchgeführt. Bereits eingeräumte Rechte historischer Fassungen, einschließlich früherer MIT-Rechte, bleiben erhalten. Vorhandene Downloads und ältere Releases können noch unter ihren damaligen Bedingungen stehen; diese Änderung schreibt ihre Lizenz nicht rückwirkend um.
