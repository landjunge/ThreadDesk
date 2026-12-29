# Kurzes Sicherungsfenster – isolierter Versuch

Keine Installationsfreigabe. Die Sperre ist kooperativ und lokal. Ein erfolgreicher
Exklusivzugriff beweist allein weder die Teilnahme aller Prozesse noch die
Konsistenz einer Datenbank. Ohne THREADDESK_MAINTENANCE_DOMAIN bleibt der
bestehende Betrieb unverändert. Kein zweiter Server, kein globaler Freeze.

## Reproduktion mit synthetischen Profilen

Aus dem Testzweig mit der Python-Testumgebung des Projekts auf einem lokalen
POSIX-Dateisystem ausführen. TD_KB_TEST_SOURCE muss auf das src-Verzeichnis
eines geprüften, unveränderten KiraBridge-Checkouts zeigen. Referenz
534751eb987084f52d7107959bc4747e2a69e151. Ein übersprungener Bridge-Test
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
   Umgebung der MCP-Kinder muss den Wert erhalten. Im Versuch ist der Adapter
   ausschließlich im Testprozess aktiv. Keine dynamische Änderung am laufenden
   Dienst. Direkte Store-Nutzer, externe Quellen und weitere Automatik müssen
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
   Der Test simuliert zwei Domänen lokal. Netzwerkprotokoll und Wächter fehlen.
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
