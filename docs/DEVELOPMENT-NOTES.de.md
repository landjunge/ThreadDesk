# ThreadDesk: Entwicklungsnotizen

[English](DEVELOPMENT-NOTES.md) · [Zurück zur README](../README.de.md)

Technische Details, die bis zum 31. Dezember 2026 in der README standen, unverändert hierher verschoben. Sie beschreiben den Quellcode. Ein veröffentlichtes Paket kann abweichen.

## Funktionen

Im Quellstand bieten die Showboxen neben den Kampagnen die Reiter Filme (jede Minute eine zufällige Demo: allgemeine und eigene der App), Hilfe, News und Extras. Veröffentlichte Installer enthalten das noch nicht.
- **KiraBridge-Referenzen nachschlagen.** „Aktueller Stand“ zeigt auf Mac, Web und Server höchstens zwei Kennungen aus der angezeigten Aufgabe und dem letzten fachlichen Beitrag. Frühere Kennungen bleiben im Whiteboard-Verlauf. Ein Whiteboard-Eintrag kann in `metadata.work_id` eine Kennung aus `tw-` und 32 kleinen Hexadezimalzeichen mitführen. Bei einer offenen lokalen Aufgabe bleiben importierte Beiträge im Verlauf und ändern weder deren Referenz noch den nächsten Schritt. Offene Sync-Konflikte werden gezählt. Bei einem Whiteboard-Konflikt bleibt die Zuordnung offen. Aufgaben, Versuche und Sync-Operationen behalten eigene Kennungen. Die Referenz erteilt keine Rechte und löst weder Auftrag noch Weckruf, Zahlung oder Freigabe aus. Neue Sync-Vorgänge lassen ungültige alte Auftragskennungen aus der Vergleichsbasis weg. Ungültige offene Anfragen bleiben für den Abgleich unverändert gespeichert und werden nicht erneut gesendet.
- **Threads für KiraBridge sammeln (in Entwicklung).** Markiere Threads mit K1, K2 oder K3, um sie und ihre Whiteboards in der passenden KiraBridge-Sammlung zu finden. [Oberflächenbeschreibung](UI-SCHEMA.md)

- **Projekte organisieren.** Ordne Notizen, Entscheidungen und Whiteboard-Einträge Threads zu. Verfolge Zusammenhänge im Aktivitätsgraphen und stelle versehentlich entfernte Threads aus dem Papierkorb wieder her.
- **Dateien und Wissen finden.** Importiere vollständige Dateien aus Ordnern, Auswahlen oder ZIPs in die lokale Bibliothek. Der Index erfasst Dateinamen, Herkunft und Textauszüge aus unterstützten Textformaten.
- **Arbeitsstände übergeben.** CLI und MCP greifen auf denselben Projektkontext zu. ThreadDesk dokumentiert Übergaben, Rückfragen und Rückgaben. KiraBridge oder ein anderer eingerichteter Client führt die Arbeit mit eigenen Berechtigungen aus.
- **Daten sichern.** Die portable Backup-Funktion sichert Projektstände und Bibliothekskopien. Externe Dateiverweise außerhalb des Arbeitsbereichs sind nicht Teil der Sicherung.
- **Profile getrennt prüfen.** Die [Offline-Prüfung](SERVER-SYNC.md#getrennte-profilprüfung) vergleicht HTTPS-Bindungen und lokale Altbindungen auf getrennten Kopien. Sie verbindet sich mit keinem Server und erteilt keine Zugriffsrechte.

**GitHub, KirOS und Synchronisierung im Entwicklungsstand** · Diese Angaben gelten für den Quellcode. Der veröffentlichte Download kann abweichen.

- **Fenster bedienen.** Oben rechts blendest du die Seitenleisten ein oder aus. Der Magnet in der Mitte verbindet in der Mac-App die Fenster der Familie. Suche, Karte, Sprache und Hilfe findest du direkt unter den App-Namen.

- **GitHub-Stand prüfen** (`682e29e`). Die sechs Produktthreads für KiraBridge, ThreadDesk, KirOS, 4AllPass, TollGate und Agent Authority lassen sich mit `github.bind` fest ihrem jeweiligen Repository zuordnen. Beim Öffnen zeigt ThreadDesk den lokalen Branch, den vollständigen Commit und bei eindeutigem Treffer den Pull Request mit Prüfergebnis. Der Abgleich erfordert einen passenden lokalen Checkout und GitHub-Zugriff über `gh`. Er liest nur, sendet keine Thread-Inhalte und unterscheidet Push, Merge und Installation. Fehlende oder widersprüchliche Nachweise bleiben offen.
- **KirOS-Hausmeister** (`f2d362a`). ThreadDesk verwendet Ollama nicht mehr. Die lokale Modellauswahl, Ausführung und Warteschlange entfallen. Der Thread zeigt „Übergabe offen“, weil ThreadDesk noch keine Aufträge an den zentralen KirOS-Dienst senden kann.
- **Profil pausieren.** Unter Server-Synchronisierung kannst du den Abgleich für das ganze Profil pausieren und fortsetzen. Laufende Vorgänge schließen zuerst ab. Die Pause bleibt nach einem Neustart bestehen. Auf macOS und Debian zeigt [`td sync-control status`](maintenance-rehearsal.md) den Zustand des lokalen Profils.
- **Server-Synchronisierung**. Der Entwicklungsstand synchronisiert bis zu 8 MiB Projektmetadaten pro Dokument, wenn beide Seiten aktualisiert sind. Fehlt der Zugangsschlüssel oder enthält er nur Leerraum, zeigt die Projektseite das sofort und bei jeder Statusabfrage an. Dazu ist auch bei manueller Synchronisierung kein Serverkontakt nötig. Nach der Korrektur verschwindet die Warnung beim nächsten Statusabruf. Die Seite trennt Geräteaktivität und lokale Bestätigung. Sie kennzeichnet eine geänderte lokale Threadrevision. Der aktuelle Serverstand bleibt bis zur erneuten Prüfung offen. Prüfe bei Konflikten zuerst die aktuellen Serverwerte. Bleibt die Speicherung von Metadaten unbestätigt, hält die Automatik an. Der separat freigegebene Einmalabgleich gilt für genau eine Projektbindung.

**Nach dem Wiederverbinden.** Vergleiche in diesem Entwicklungsstand die Auftragskennung unter „Aktueller Stand“ mit dem ursprünglichen Whiteboard-Eintrag. So kannst du gleichnamige Aufgaben unterscheiden. Kläre angezeigte Konflikte, bevor du dich auf die Zuordnung verlässt. Die Ausführung bleibt auch nach dem Abgleich bei KiraBridge.

## Downloads

**Private Testpakete:** Installierte Entwicklungsstände können aktueller sein als die öffentlichen Downloads. Private Pakete sind keine öffentlichen Releases.

| Stand | Verfügbarkeit |
| --- | --- |
| **Veröffentlicht** | Die Schaltflächen oben zeigen verfügbare Installer je Plattform. [Releases und Prüfsummen](https://github.com/landjunge/ThreadDesk/releases) |
| **Entwicklungsstand** | Der 3D-Graph übernimmt die gewählte Sprache. Kleine Gruppen erscheinen kompakt, damit verbundene Knoten beim Zoomen erreichbar bleiben. Der Quellcode entwickelt unter anderem Suche, Familienleiste und Projektabläufe weiter. Titelentwürfe neuer Graphansichten bleiben bis zum Absenden im selben lokalen Browserprofil und Arbeitsbereich erhalten. Während eines Abgleichs meldet die Desktop-Konfiguration die belegte Bindung und behält die gespeicherten Einstellungen bei. Details und Grenzen stehen in der technischen Dokumentation. |
| **Graph im Quellcode** | Wähle in 2D oder 3D einen Knoten aus, um seine Nachbarn hervorzuheben. In 3D drehst du die Ansicht durch Ziehen und verschiebst sie mit Alt und Ziehen. Ein Klick auf eine Datei im Inspektor öffnet die Vorschau. Das Ordnersymbol zeigt die Bibliothekskopie im Dateimanager. |
| **In Vorbereitung** | Gemeinsame Server- und Sprachabläufe hängen vom eingerichteten Gegenstück und dessen Freigaben ab. |

Das historische [0.1.1rc1-Release](https://github.com/landjunge/ThreadDesk/releases/tag/v0.1.1rc1) dokumentiert seine Prüfsummen und Build-Metadaten.

## Installation

**SwiftUI ab macOS 13.** Der [native Client](UI-SCHEMA.md) bringt den KiraBridge-Header, den Schreibtisch, die Suche und die Karte in ein natives Fenster. Oben rechts blendest du die Seitenleisten einzeln aus. Ziehe an einer Trennlinie, um beide Seitenleisten gleich breit einzustellen. Auf dem Schreibtisch öffnet „Showbox“ links die Story und rechts die Filme. Beide Seiten lassen sich unabhängig bedienen. Ein grüner Magnet verbindet die Fenster. Unter „Karte 2D / 3D“ wechselst du zwischen Fläche, räumlicher Ansicht und Liste. Ziehen dreht die 3D-Karte, ⌥ und Ziehen verschiebt sie. Projektplanung, Server-Abgleich, Bibliothek, Sicherungen und Showbox öffnen sich direkt in SwiftUI.

Öffne „Kontext“ im Thread für Änderungen, Quellen, Rückverweise und Aufgabenplanung. Unter „Daten“ siehst du die Serverbindungen und wählst das Profil für den nächsten Start. Der [Standvergleich](DEPLOYMENT-CHECK.md) zeigt Unterschiede zwischen Arbeitskopie, GitHub, App und Server. Die Projektkarte zeigt Aufgaben, Entscheidungen und Abhängigkeiten. „?“ kennzeichnet ungeprüfte Hinweise. Mit „Alle Quellen“ kehrst du zur Dokumentenkarte zurück.

Wähle oben den Download für deinen Mac und prüfe die SHA-256-Summe. Beende ThreadDesk vor dem Update.

Wenn macOS die ad-hoc signierte App beim ersten Öffnen blockiert, wähle für diese App unter **Systemeinstellungen → Datenschutz & Sicherheit → Dennoch öffnen**. [Apple-Anleitung](https://support.apple.com/en-us/102445)
Lege einen Thread an und speichere eine Notiz oder importiere Dateien. Sichere vor dem Ersetzen der App deinen Arbeitsbereich. Im Entwicklungsstand verwenden neue Mac-Installationen `~/Documents/KiraBridge Family/ThreadDesk/` für Arbeitsdateien und `~/Library/Application Support/KiraBridge Family/ThreadDesk/` für interne Daten. Bestehende Arbeitsbereiche in `~/.threaddesk` und konfigurierte Pfade in `THREADDESK_HOME` bleiben erhalten.

## Dokumentation

- [Release-Notizen 0.2.0](RELEASE-NOTES-0.2.0.md)
- [Bibliothek und Backup](contracts/library-backup-v1.md) · [Lokale Suche](LOCAL-SEARCH.md)
- [MCP-Schnittstelle](MCP.md) · [Server und Synchronisation](SERVER-SYNC.md)
- [Oberfläche und Funktionsgrenzen](UI-SCHEMA.md)
- [Historische CLI- und Projekthinweise (November 2026)](README-REFERENCE-20261130.md#für-entwickler) · [Frühere README-Fassung](README-REFERENCE-20261130.md)

ThreadDesk gehört zur Netzwerkpunkt-Werkzeugfamilie. KiraBridge verbindet die Werkzeuge über gesondert eingerichtete Sprach- und Steuerungsabläufe.
