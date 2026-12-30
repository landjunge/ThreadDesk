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

## Folgeprobe für 004 auf Basis von 1a248ac und KB 26de1283

Nur isolierter Prüfstand. Keine automatische Aktivierung und keine Änderung
der installierten Startumgebungen. Die folgenden Grenzen gelten auch bei
bestandener Paarprobe.

### Erstaktivierung

1. Pro Host alle Startwege und Prozesse einschließlich alter MCP-Kinder,
   Direktzugriffe, Timer, Importe, lokaler Profile und Dienstkonten ermitteln.
   Nur künftig gestartete Schreiber an die jeweilige Domäne binden. Bestehende
   Sitzungen weiterlaufen lassen. Ein Supervisor muss die vollständige Menge,
   Startidentitäten, bestätigte Bindung und lückenlose Startgeneration liefern.
   Census ist die Schnittstelle zu dieser Beobachtung. Die Probe kontrolliert
   ihre eigenen Kindprozesse. Sie inventarisiert keine Produktivsysteme.
2. Solange ein alter Schreiber lebt, keinen Schnitt zulassen. Der PID-Test sendet
   Signal 0. Unklare Rechte, ersetzte Prozesse, PID-Wiederverwendung und fehlende
   Bindungen konservativ behandeln. Kein Beenden, Einfrieren oder Umlenken
   laufender Aufträge. Alte Prozesse regulär auslaufen lassen, laufende Aufträge
   und Journale abgleichen. Ein endlos lebender Altprozess kann nicht durch
   eine neue Umgebungsvariable nachträglich zur Teilnahme gezwungen werden.
   Ohne belegte Übergabe bleibt der Schnitt offen.
3. Neue Generation und Rollen vor, unter und am Ende der Exklusivnahme prüfen.
   Ein unabhängiger lokaler Python-Prozess hält allein die Sperre. EOF, Fehler
   oder die monotone Frist geben sie frei. Der Halter wartet auf genau ein
   Abschlussbyte. Ein verspäteter oder abgebrochener Schnitt kann keine gültige
   Arbeitskopie liefern. Test mit ausführbarem Python ab 3.11. Ein gepackter
   GUI-Launcher ist kein Ersatz für diesen Interpreter.

### Sicherung und Rückweg

* Beide Seiten bestätigen dieselbe frische Fenster-ID. Erst nach beidseitigem
  held mit stage beginnen. Nur wenn beide staged melden, finish senden. Keine
  Arbeitskopie freigeben, bevor beide released vorliegen. Bei Verlust einer
  Seite alle Teilstände verwerfen. Ein fehlender Abschluss wird nie wiederholt.
* Nur ein separater Kopierprozess ohne eigene offene SQLite-Schreibverbindungen
  darf den echten Bestand lesen. Private neue Stagingziele getrennt von Quellen,
  keine Symlinkverfolgung, Zugang nur für den Betreiber. Rohdaten, WAL, SHM,
  Journale und Prüfsummen zusammenhalten. Zeitüberschreitung macht den Stand
  ungültig. Der Test belegt keine Laufzeitgarantie für große Profile.
* Die Rohkopie bleibt unverändert. SHA-256 und Inventar in eine separate
  Arbeitskopie prüfen. Nur dort den temporären WAL-Index neu aufbauen,
  SQLite-Checkpoint, Journalmodus und Integrität prüfen. Server-Backup und
  Restore ausschließlich auf der getrennten Arbeitskopie und in neue Ziele.
  Die Lebenszyklussperre am Original bleibt bestehen. Mac-Profile einzeln
  exportieren und in leere, isolierte Wurzeln restaurieren. Rohkopie ergänzend
  erhalten, da der portable Export absichtlich nicht alle Laufzeitdaten enthält.
  Linktexte bleiben inert. Die 44 externen Referenzen unterliegen dem bisherigen
  separaten Manifest. Keine implizite Sicherung ihrer externen Zielverzeichnisse.
* Vor einer echten Veröffentlichung dauerhaft gesicherte und geschützte
  Belege beider Seiten, freie Kapazität, alle Referenzen sowie fachlichen
  Readback belegen. Die Probe publiziert keine Archive. Bei Fehler Original
  weiterverwenden, wartende Aufträge anhand der IDs kontrollieren und nur
  eigene ungültige Testziele entfernen. Keine Rücksicherung über Bestand.
  Vor Rücknahme der Bindung Sicherungsaufträge deaktivieren und das aktuelle
  Fenster auslaufen lassen. Gemischte Generationen sperren nur neue Sicherungen.

### Reproduktion

Mit leerem HOME, TMPDIR und THREADDESK_HOME sowie PYTHONPATH zum TD-src
tests/test_maintenance_cut.py über pytest ohne Cache auf beiden Hosts prüfen.
Für die Paarprobe je einen eigenen Prozess mit binären ungepufferten Pipes
und separatem temporären HOME, TMPDIR und beiden src-Verzeichnissen starten.
Mac verwendet tests/maintenance_cut_endpoint.py first, Debian denselben
Test mit second über den bereits geprüften privaten SSH-Transport. Kein -O,
keine Portöffnung. tests/maintenance_cut_driver.py enthält rehearse(mac, debian)
für beide Popen-Handles. Die zweite Phase schließt absichtlich nur den
Steuereingang des Debian-Testprozesses. Nach der lokalen Frist muss auch der
Mac den Stand verwerfen. Beide Prozesse müssen clean melden und regulär enden.

## Vorabkopie und Startgenerationen (Rev275)

Das Verfahren gilt nur für die isolierte Einzelabnahme. Die Produktionsstarter
bleiben unverändert. Kein Eingriff in laufende Agenten.

1. Pro Host einen privaten lokalen Domänenordner und ein neues Verzeichnis
   für Starter außerhalb aller Profile reservieren. In maintenance_launch.build
   die kontrollierte Laufzeit, den Arbeitsbereich und die vollständige Liste
   profiles übergeben. Auf dem Mac sind dies Altprofil und Operator getrennt,
   auf Debian das Serververzeichnis mit dem zugeordneten Core darunter.
   Keine zusätzlichen externen Ordner einschließen. Den bekannten
   bigplan-loop-Starter als launch_chain und sein entferntes Ziel als retired
   angeben. Bei Rückkehr des Ziels oder geändertem Starter abbrechen.
2. Die erzeugten td-, bigplan-report- und bigplan-delegate-Starter verwenden
   eine festgelegte Python-Umgebung. Registrierung und Abmeldung unter
   geteilter Sperre erhöhen die lokale Startgeneration. Die eigentlichen
   Schreibabschnitte benötigen weiterhin die geprüften TD- und KB-Teilnehmer.
   Eine verwaiste Registrierung sperrt neue Sicherungen bis zur getrennten
   Klärung. Keine automatische Löschung. Der Dienst-Supervisor muss für jede
   Beobachtung seine aktuelle Generation und vollständige Prozessliste
   liefern. observe prüft zusätzlich die Startzeit des Kernels, die
   CLI-Generation, Programmdateien und die Identität der Profilwurzeln.
   Ein statischer Test-Census genügt ausschließlich für synthetische Prozesse.
   Ungedeckte Direktaufrufe, Altprozesse oder fehlende Startbelege schließen
   eine produktive Freigabe aus. Die Registrierung entdeckt keine beliebigen
   fremden Schreiber.
3. Pro Profil eine Precopy in einem separaten Wegwerfprozess öffnen und
   prepare vor dem Fenster ausführen. Platz für Vorlauf, vollständiges Delta,
   abgetrennte Kopie und spätere Archive vorhalten. Bei Dateirennen im
   Vorlauf die Probe verwerfen. Der Vorlauf allein ist keine Sicherung.
4. Über einen gemeinsamen einmaligen Vorgang beide lokalen Fenster erwerben.
   Erst nach beiden held-Belegen finish für alle Profile ausführen. Je Datei
   den Inhalt erneut hashen, auch bei gleicher Länge und Zeit. Ausschließlich
   das Schlussinventar zählt. Beim Fehlen eines staged-Belegs kein finish
   an die Endpunkte senden. Nach beiden released-Belegen erst im verify-Schritt
   materialize und working_copy auf neuen privaten Zielen aufrufen. Der
   lokale Cut bestätigt allein keine gemeinsame Freigabe. Bei jedem Fehler
   beide Teilstände einschließlich unvollständiger privater Ziele verwerfen.
   Externe Linkziele bleiben außerhalb der Kopie. Weder alte Daten überlagern
   noch im Live-Profil eine SQLite-Wiederherstellung ausführen.
5. Tests wie oben mit tests/test_maintenance_precopy.py und
   tests/test_maintenance_cut.py starten. Für den Mac-Test KB_PYTHON auf
   den geprüften KiraBridge-Interpreter setzen. tests/maintenance_scale.py
   separat im leeren Test-HOME ausführen. Das Skript wählt synthetische
   Größen nach Betriebssystem, erzwingt zuerst einen Fristverlust und prüft
   anschließend in einem eigenen Fenster die abgetrennten Inhalte. Die
   gekoppelte kleinere Probe prüft zusätzlich Archiv und fachlichen Restore.
   Die Frist bleibt bei höchstens 30 Sekunden, unabhängig von Messwerten.

## Installierte Einstiegspunkte im Abnahmekandidaten

Das Modul `threaddesk.storage.maintenance_install` trennt das Lesen der
bestehenden Starter von der Vorbereitung der neuen Starter. Es schreibt
keine Dateien in die Installation und startet keine dort gefundenen Programme.

* `inventory(local)` liest unter der lokalen Installationswurzel den
  öffentlichen td-Starter, die direkten td-Starter jeder KirOS-Umgebung,
  deren Python-Einstiege und kiros-direct.pth, Report-Starter und
  Report-Skripte, ältere Report-Kopien und Delegate-Einstiege. Der Loop
  bleibt inaktiv. Eine unbekannte Variante oder das Wiedererscheinen
  seines entfernten Skripts verhindert die Sicherungsfreigabe.
* `candidate(local, destination, domain, workspace, profiles=..., delegate=...)`
  benötigt einen leeren, separaten Sperrordner und ein neues privates Ziel.
  Die geprüften TD- und KB-Quellen sowie deren Python-Umgebungen müssen
  danach an festen Pfaden verbleiben. Der Betreiber legt die Profilbindung
  und für Bigplan zusätzlich KB-Quelle, Interpreter, Laufzeitdatei und
  Matrix-ID fest. Niemals Testparameter für ein echtes Konto verwenden.
  Unter `image` liegen die relativen Einstiegspfade, unter `bound` die
  gemeinsamen Starter. Beide gehören zur selben Generation. Die Adapter
  sind Einstiegspunkte und kein Ersatz für allgemeine Python-Bibliotheken.
* `check(local, prepared, supervisor, staged=True)` prüft nur das Abbild
  gegen den unveränderten Ausgangsbestand. Für eine spätere separate
  Einzelabnahme gilt ausschließlich `check(local, prepared, supervisor)`
  ohne Testflag mit frischer Dienstbeobachtung vor und während des
  Fensters. Die Prüfung erwartet dann an allen erfassten Pfaden die
  erzeugten Programme. Gemischte Generationen, weitere Starter oder
  fehlende Programme verhindern die Freigabe. Die Probe simuliert diesen
  Wechsel ausschließlich in einem temporären Verzeichnis.
* Vor einer echten Aktivierung ursprüngliche Starter samt Rechten und
  Paketzuordnung sichern. Den Bestand nur im abgestimmten Installationsfenster
  wechseln. Keine gemeinsam genutzten fremden Pakete ungeprüft überschreiben.
  Bei Abweichung die Sicherung aussetzen, die bisherigen Pakete vollständig
  wiederherstellen und die ursprüngliche Inventarliste prüfen. Der Supervisor
  muss auch unabhängige Python-Importe, persönliche Entwicklungsumgebungen
  und alte Prozesse berücksichtigen. Aus einem Verzeichnisscan allein
  folgt keine lückenlose Prozesskontrolle.

Die eigenständige Probe `python -B tests/test_maintenance_install.py LOCAL`
verwendet ein leeres HOME, TMPDIR und THREADDESK_HOME sowie PYTHONPATH zum
geprüften TD-src. LOCAL ist die absolute bestehende Installationswurzel.
Bei Bigplan zusätzlich TD_KB_TEST_SOURCE und KB_PYTHON für die geprüfte
Gegenstelle angeben. Die Probe setzt eine ungültige synthetische Laufzeit
ein und prüft beim Delegate die Ablehnung vor einem Modellstart.

## Profilpause und Gesamtsicherung / Profile pause and joint capture

Auf macOS und Debian je lokalem Desktop-Profil den absoluten, realen Pfad
verwenden. Vorherigen Zustand und Pausen-ID getrennt im geschützten Journal
festhalten. Bestehende Pausen gehören ihrem ursprünglichen Betreiber.

```sh
td sync-control status --workspace "$PROFILE"
td sync-control pause --workspace "$PROFILE"
td sync-control status --workspace "$PROFILE"
# Erst nach koordinierter Rückgabe, nur für die selbst angelegte Pause
td sync-control resume --workspace "$PROFILE" --expected "$PAUSE_ID"
td sync-control status --workspace "$PROFILE"
```

Der Marker in server-sync-private bleibt bei Prozesswechsel erhalten. Bei
`draining` nur Status abfragen. Fehler, unklare Identität oder ein kopiertes
Verzeichnis mit neuer Inode verhindern die Freigabe. Weder Marker löschen
noch Profile neu konfigurieren. Die Pause betrifft die teilnehmenden
Sync-Clients. Server-API, lokale Bearbeitung, Altprozesse und externe Schreiber
brauchen eine eigene bestätigte Grenze. Ausstehende unklare Sendungen anhand
vorhandener Belege klären, niemals zur Probe erneut senden.

1. Vor dem Fenster je Host Starter, Generationen, Altprozesse, reale Wurzeln,
   Zugriffsrechte, freie Kapazität, unabhängigen Schlüsselzugriff und Wiederanlauf
   bestätigen. Nach dem letzten Disconnect 60 Sekunden ununterbrochene Stabilität
   von DB, WAL, SHM, Suchindex, Begleitdateien und Schreiberbestand nachweisen.
   Die Beobachtung ergänzt die kooperative Sperre. Nur bestätigte Schreiber zulassen.
2. Im geschützten verschlüsselten Staging mit Modus 0700 ein neues ProfileCut
   mit dem vollständigen aktiven Profil, expliziten Begleitwurzeln, separatem
   Suchindex, separater WAL-Datenbank, ACL-/xattr-Leser und bestätigter Pausen-ID
   anlegen. Nur lokale, eigene, linkfreie Bäume. Altprofil und externe Ziele
   getrennt mit eigener Zuordnung behandeln. Der Aufrufer prüft Verschlüsselung,
   vollständige Wurzelliste und Mount. Der Helfer erteilt keine Betriebsfreigabe.
3. Im registrierten window bis 30 Sekunden stage(cut) aufrufen. Die kurze
   SQLite-Schreibreservierung bindet den Lesestand. Nur nach bestätigtem
   Fensteraustritt detach() und verify() ausführen. Auf der isolierten Rückprobe
   zusätzlich Index samt WAL, fachliche Zuordnung, ausstehende Vorgänge und
   Berechtigungen prüfen. Nie die normalisierte SQLite-Kopie mit alten WAL-/SHM-
   Dateien kombinieren. Die extrahierte Probe niemals als Live-Profil starten.
4. Vor Freigabe im zweiten bestätigten Fenster check_origin(cut) ausführen.
   Beide Hostjournale, statische Teilmengen und unabhängige Schreiberüberwachung
   müssen bis zur Übergabe unverändert passen. Bei neuer Generation, Zeitablauf,
   fehlender Datei, Aktivität oder Prüffehler abbrechen. Keine Installation oder
   automatische Rückkopie. Nur zuvor aktive Dienste koordiniert wiederherstellen.
   Vorhandene Pausen beibehalten. Eigene Pause mit exakter ID freigeben, Status,
   Generationen und ausbleibende doppelte Übertragung prüfen.

On each host record the initial state, wait for a confirmed drain and independently
establish writer quiescence. Stage inside the bounded maintenance window, detach
the pinned SQLite snapshot and verify on private encrypted scratch. Check restored
application state there. Revalidate origins and both journals before handoff.
On uncertainty discard the candidate, preserve previous backups and return only
the services and sync state changed by this operation. Never retry pending sends.
The synthetic harness in tests/profile_cut_scale.py accepts a fresh empty base,
private encrypted scratch and a platform-specific metadata reader.
