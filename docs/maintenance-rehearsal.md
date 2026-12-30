# Kurzes Sicherungsfenster – isolierter Versuch

Keine Installationsfreigabe. Die Sperre ist kooperativ und lokal. Ein erfolgreicher
Exklusivzugriff beweist allein weder die Teilnahme aller Prozesse noch die
Konsistenz einer Datenbank. Ohne THREADDESK_MAINTENANCE_DOMAIN bleibt der
bestehende Betrieb unverändert. Kein zweiter Server, kein globaler Freeze.

## Reproduktion mit synthetischen Profilen

Aus dem Testzweig mit der Python-Testumgebung des Projekts auf einem lokalen
POSIX-Dateisystem ausführen. TD_KB_TEST_SOURCE muss auf das src-Verzeichnis
des zugehörigen KiraBridge-Zweigs test/kb-td-maintenance-001-1230 zeigen
(26de1283fda4fd2ee65d38888a35fec1f3430e75). Ein übersprungener Bridge-Test
zählt als fehlender Nachweis.

```sh
python -IB - <<'PY'
import os, subprocess, sys, tempfile
from pathlib import Path
with tempfile.TemporaryDirectory() as h:
    env = dict(HOME=h, TMPDIR=h, PATH=os.environ['PATH'],
               THREADDESK_HOME=h+'/fixture', PYTHONPATH=str(Path.cwd()/'src'),
               TD_KB_TEST_SOURCE=str(Path(os.environ['TD_KB_TEST_SOURCE']).resolve(strict=True)),
               PYTHONDONTWRITEBYTECODE='1')
    sys.exit(subprocess.call([sys.executable, '-B', '-m', 'pytest', '-q',
                              '-p', 'no:cacheprovider', 'tests/test_maintenance_window.py'], env=env))
PY
```

## Voraussetzungen für eine spätere Freigabe durch 004

1. Pro Rechner eine unveränderliche private lokale Verzeichnisidentität außerhalb
   der Sicherungswurzeln festlegen (gleiche UID, 0700, keine Symlinks). Mit
   storage.maintenance.binding den erwarteten Wert für alle dortigen Schreiber
   festlegen. Prozessbaum, Version, Arbeitswurzel und Geräte-/Inode-Bindung jedes
   Teilnehmers separat belegen. Bei fehlender Bindung, unterschiedlichen UIDs,
   neuen Prozessen oder nicht erfassten Direktzugriffen abbrechen.
2. Beide MCP-Peers samt Bibliothek, Desktop/HTTP, Sync, CLI, Timer, Handoff und
   KiraBridge-Direktzugriffe erfassen. Der externe Bridge-Vertrag erfordert
   participant() um **den gesamten** append_whiteboard-Aufruf ab vor der ersten
   Verzeichnisanlage bis einschließlich _touch_thread. Auch die neu konstruierte
   Umgebung der MCP-Kinder muss den Wert erhalten. Die Testzweige enthalten
   diese Anbindung inklusive Prüfung der MCP-Initialisierung. Laufende Programme
   wurden nicht geändert. Direkte Store-Nutzer, externe Quellen und weitere Automatik müssen
   entweder teilnehmen oder nachweislich inaktiv bzw. gesondert eingefroren sein.
3. Neue Aufträge für die betroffenen Pfade kurz zurückhalten. Begonnene Vorgänge
   einschließlich ausgelagerter Arbeit, Uploads, Transaktionen, Journale und
   Sync-Bestätigungen vollständig abgleichen. Keine Prozessstarts, Profilwechsel,
   offenen Wiederanläufe oder ungeklärten Teilschreibvorgänge. Geteilte Sperren
   lassen parallele Schreiber zu und reparieren keine vorherige Inkonsistenz.
4. Erst mit separat geprüftem, zeitlich begrenztem Koordinator je Host lokal
   capture(identity) versuchen. Betriebssystemseitig exklusiv und ohne Warten.
   Gemeinsame Fenster-ID, kurze feste lokale Ablaufzeit unter den Client-Timeouts,
   unabhängiger Wächter. Nur nach beidseitiger Bestätigung innerhalb derselben
   Haltedauer einen unveränderlichen Snapshot je Seite erstellen. Bei Belegung,
   Verbindungsabbruch, Prozesswechsel, Zeitüberschreitung oder Ereignislücke alle
   Halter freigeben und Teilstände verwerfen. Kein automatischer Neuversuch.
   Die Zwei-Rechner-Probe nutzt ausschließlich Testdaten. Ein produktiver
   Koordinator mit unabhängigem Wächter ist nicht Teil dieser Probe.
5. Metadateninventar und Schreibereignisse beiderseits vergleichen. Altprofil
   und Operator getrennt erhalten, externe Verweise gemäß separatem Manifest.
   Vollständiges Debian-Datenverzeichnis einschließlich SQLite-Nebenfiles
   berücksichtigen. Niemals .server.lock umgehen. Die Testkopie eines kleinen
   synthetischen Verzeichnisses ist kein Verfahren für laufende Echtdaten.
   Ohne validierten Snapshot bleibt das offizielle Offlineverfahren erforderlich.
6. Beide Sperren sofort nach dem Snapshot lösen. Wartende Arbeit anhand ihrer
   IDs und Belege abgleichen, keine unklare Operation erneut einreichen.
   Archivierung, offizielle Backup-Prüfung und Restore in neue isolierte Ziele
   außerhalb des Fensters. Vorher-/Nachher-Stand, referenzierte Dateien und
   Linkidentitäten prüfen. Erst nach vollständigem Nachweis weiterarbeiten.

## Einzelabnahme der KiraBridge-Anbindung

* Gleiche Bindung je Host an die Testprozesse von KiraBridge, ThreadDesk und
  die lokalen Hilfsbefehle geben. Der Wert gehört in die Startumgebung. Keine
  Pfadangaben von Aufrufern übernehmen. Mac und Debian verwenden unterschiedliche
  lokale Verzeichnisse. Ohne Konfiguration bleibt der Betrieb unverändert.
* Der direkte KB-Schreiber umschließt Verzeichniserstellung, Append und Touch.
  Der lokale Zugriff für das Routing schützt auch die Store-Konstruktion und
  jedes spätere Lesen mit möglicher Reparatur. Im KB-Startpfad vor dem MCP-Timeout
  warten. Die Capability threaddesk.maintenance.v1 enthält nur den SHA-256-Wert
  der Bindung. Abweichende oder fehlende Bestätigung bei aktivierter Teilnahme
  auch für bestehende Verbindungen als Konflikt behandeln. Der Vergleich prüft
  die Konfiguration, er ersetzt keinen Prozess- oder Versionsnachweis.
* Den KB-Test tests/test_td_maintenance_peer.py direkt mit der KB-Python-Umgebung,
  einem leeren temporären HOME, TEST_TD_PYTHON als absolutem TD-Interpreter,
  TEST_TD_SRC als absolutem TD-src und PYTHONPATH aus KB-src und TD-src starten.
  Beide Tests müssen ohne Skip enden. Es werden nur eigene stdio-Kinder gestartet.
* Desktopstart ab JsonStore und Portreservierung bis zur Übergabe des Listeners,
  danach ASGI-Bootstrap samt Bibliothek und Sync prüfen. Beim Debian-Server die
  Verzeichnisrechte vor Erstellung der App sowie .server.lock beim Lifespan-Start
  kontrollieren. Die laufende Instanz behält ihre Lebenszyklussperre. Nur die
  temporäre Teilnahme am Start endet. Backup und Restore außerhalb von capture()
  ausführen, sie nehmen ebenfalls als Schreiber teil.
* Zwei-Rechner-Probe mit tests/maintenance_pair_fixture.py in je einem frischen
  temporären Verzeichnis und beiden src-Verzeichnissen im PYTHONPATH. Je Prozess
  mit eigenem stdin/stdout und Argument first (Mac) oder second (Debian) starten.
  Nach ready auf beiden Seiten zuerst an Mac first senden, first held abwarten,
  an Debian busy senden, busy abwarten. Dann je Zeile an beide senden und beide
  Antworten abwarten. Reihenfolge abort → released, hold → held empty,
  check → still empty, release → one cleaned. Fünf Sekunden Frist pro Eingabe,
  beide Exitcodes müssen null sein. Bei EOF, fehlender Antwort oder Abweichung
  verwerfen. Es werden weder Kontodaten noch Profile zwischen Hosts übertragen.
