# ThreadDesk Server & Sync

Dieser Entwicklungsstand ergänzt ThreadDesk um einen getrennten Browser-Server
und einen lokalen Sync-Client. Der Server verwendet den gemeinsamen
ThreadDesk-Kern für Projekt-Threads und Whiteboards. Er benötigt keinen Mac und
keine laufende KiraBridge. Der vorhandene Desktop-Server und dessen lokale
Zugriffsregeln bleiben getrennt.

Die Projektansicht enthält eine Bibliothekssuche für bereits gespeicherte
Bibliothekskopien. `GET /api/projects/{id}/library` liefert deren Liste oder mit
`query` einen Suchausschnitt; `limit` und `offset` begrenzen die Seite.
Suchseiten liefern `total: null`; ein begrenzter zusätzlicher Trefferabruf
bestimmt `next_offset`, ohne einen unbekannten Gesamtumfang vorzutäuschen.
Der Suchoffset reicht wie beim bestehenden Such-Owner von 0 bis 10000.
`GET /api/projects/{id}/library/{record_id}` und die bestehende MCP-Adresse
`/library/files/{record_id}` liefern nach Integritätsprüfung einen Download.
Beide Wege verlangen dieselbe gültige Benutzeranmeldung wie die Projekt-API.
Die Dateizuordnung muss zum angemeldeten Benutzer und zum ausgewählten Projekt
gehören. HTML und andere aktive Formate werden ausschließlich als Anhänge mit
`application/octet-stream` ausgeliefert. Lokale Originale und Papierkorbinhalte
werden darüber nicht geöffnet; es wird keine Desktop-Oberfläche gemountet.

Desktop-Anbindung, Linux-Installation, zertifikatsgeprüftes TLS und vollständige
Wiederherstellung sind im isolierten Abnahmelauf geprüft. Der Linux-Nachweis
verwendet ein frisch gebautes Linux/amd64-Image; der Browsernachweis umfasst
die echte Desktop-Bedienung und den automatischen Abgleich. Das ist keine
Installation auf einem öffentlichen Produktionsserver. Quellstände, Grenzen
und Prüfbelege stehen im [Folgebericht](evidence/codex3-server-sync-followup-20261024/STATUS.md).

## Installation mit Docker und HTTPS

Voraussetzungen: vollständiger Quellcheckout dieses Branches, Docker mit Compose,
eine auf den Server zeigende Domain und erreichbare Ports 80/443. Wählen Sie
eine eigene Domain ohne URL-Pfad. Die Beispiele werden im Repository ausgeführt:

```sh
export THREADDESK_DOMAIN=server.example.org
docker compose -f packaging/server/compose.yaml build
docker compose -f packaging/server/compose.yaml run --rm app init --data-dir /data --user alice
docker compose -f packaging/server/compose.yaml up -d
```

Der Initialisierungsbefehl zeigt das zufällige Zugangstoken einmal an. Bewahren
Sie es privat auf, etwa in einem Passwortmanager. Die Serverkonfiguration enthält
nur seinen Hash. Der Browser benötigt das Token zum Anmelden; danach verwendet
er eine Sitzung. Für weitere Nutzer denselben Initialisierungsbefehl mit einem
anderen Nutzernamen ausführen. Jeder Nutzer erhält einen eigenen Datenbereich.
Dateien, Projektkennungen und Transferkennungen erlauben keinen Wechsel in einen
anderen Nutzerbereich.

Für weitere Nutzer zuerst den App-Dienst anhalten, dann initialisieren und
starten. Der Lebenszyklusschutz verweigert Änderungen während des Betriebs:

```sh
docker compose -f packaging/server/compose.yaml stop app
docker compose -f packaging/server/compose.yaml run --rm --no-deps app init --data-dir /data --user bob
docker compose -f packaging/server/compose.yaml up -d app
```

Caddy stellt HTTPS bereit. Der App-Port wird durch die Compose-Datei nicht am
Host veröffentlicht. Zertifikate und App-Daten liegen in getrennten dauerhaften
Volumes. Der App-Container läuft ohne Root-Rechte und erhält seine Zugangsdaten
erst bei der Initialisierung; sie werden nicht ins Image eingebaut.

Die mitgelieferte Caddy-Konfiguration begrenzt Anfragen passend zur Anwendung:
96 MiB für Projekt-Manifeste, 4 MiB für Metadaten-Abgleich und Konfliktauflösung
und 512 KiB für übrige Anfragen. Die größeren Endpunkte erlauben keine größeren
Dateiblöcke; deren Grenze bleibt bei 256 KiB dekodierten Bytes.

Das interne Compose-Netz verwendet `172.30.87.0/24`. Nur aus diesem konfigurierten
Proxy-Netz akzeptiert die App weitergereichte Angaben zum HTTPS-Transport.
Falls das Subnetz mit einem vorhandenen Netz kollidiert, ändern Sie sowohl
`networks.backend.ipam.config.subnet` als auch `--trusted-proxy` zusammen.
Verwenden Sie keine globale Proxy-Freigabe wie `*`.

## Installation in einem Benutzerverzeichnis

Mit Python 3.11 oder neuer und dessen venv-Unterstützung:

```sh
sh packaging/server/install.sh "$HOME/.local/share/threaddesk-server" https://server.example.org
"$HOME/.local/share/threaddesk-server/venv/bin/threaddesk-server" init --data-dir "$HOME/.local/share/threaddesk-server/data" --user alice
```

Das Skript installiert die Anwendung und ihre Server-Abhängigkeiten in eine
eigene virtuelle Umgebung. Ein bestehendes Installationsziel mit venv wird nicht
überschrieben. Es ändert keine globale Python-Installation und startet keinen
Dienst. Prüfen Sie die erzeugte Datei
`~/.local/share/threaddesk-server/threaddesk-server.service`, bevor Sie sie nach
`~/.config/systemd/user/` kopieren und mit `systemctl --user` aktivieren.
Der Dienst bindet ausschließlich `127.0.0.1:8766`. Ein HTTPS-Reverse-Proxy muss
auf diesen Port zeigen und die konfigurierte öffentliche Origin bedienen.
Die mitgelieferte Caddy-Vorlage verwendet für Docker `app:8766`; bei einer
Installation auf dem Host ersetzen Sie dies durch `127.0.0.1:8766`.
Standardmäßig vertraut die App nur dem Proxy auf `127.0.0.1`.

Für eine zeitlich begrenzte lokale Entwicklungsprüfung kann der Server explizit
mit `--allow-http-loopback` und Loopback-Adresse gestartet werden. Das ist keine
Konfiguration für entfernte Browser oder einen öffentlichen Server.

## Projekte und „Auch offline“

Im Desktop den bestehenden Thread öffnen und **Server und Abgleich** wählen.
Server-Adresse, Zugangsschlüssel und lokalen Projektordner eintragen. Ohne
Server-Projektkennung wird ein wiederauffindbarer Eintrag automatisch angelegt;
Wiederholungen nach einer unterbrochenen Antwort erzeugen keinen neuen Eintrag.
Eine bestehende Kennung verbindet beide vorhandenen Stände unter Konfliktschutz.

**Auch offline** stellt geprüfte Kopien bereit. Der automatische Abgleich läuft
während ThreadDesk geöffnet ist und versucht es nach Verbindungsunterbrechung
erneut. **Jetzt abgleichen** ist zusätzlich verfügbar. Notizen, Beschreibung,
Titel, Status, Prompts, zugehörige Projekt-/Aufgabenknoten und Whiteboards gehen
in beide Richtungen. Historische Whiteboard-Einträge bleiben unveränderlich;
die Replikation startet keine Agenten oder Aufgaben.

Zugangsschlüssel liegen ausschließlich im privaten Unterordner
`server-sync-private` des ausgewählten Desktop-Arbeitsbereichs, mit privaten
Dateirechten. Sie werden weder als Thread-Metadaten noch an einen anderen Server
übertragen. Eine neue Server-Adresse benötigt einen neuen expliziten Schlüssel.

Erstellen Sie nach der Anmeldung ein Projekt. Ohne „Auch offline“ speichert der
Server Projektstruktur, Metadaten und Whiteboard, jedoch keine neu übertragenen
Dateiinhalte. Aktivieren Sie die Option gezielt für Projekte, deren Dateien auch
bei ausgeschaltetem Hauptrechner verfügbar sein sollen.

Der lokale Client benötigt eine Projektkennung und einen ausdrücklich gewählten
Projektordner. Er erfasst dessen Dateien erneut bei jedem Abgleich und erkennt
dadurch auch später hinzugefügte Dateien. Ein Zugangstoken gehört in eine private
Datei außerhalb des Projektordners:

```sh
chmod 600 "$HOME/.config/threaddesk-sync.token"
threaddesk-sync --url https://server.example.org --token-file "$HOME/.config/threaddesk-sync.token" --project PROJEKTKENNUNG --root /absoluter/projektordner
```

Mit `--watch --interval 10` versucht der Client den Abgleich regelmäßig erneut,
auch nach einem Verbindungsabbruch. `threaddesk-sync` wird mit den
Server-Abhängigkeiten installiert und kann auf Linux oder macOS laufen.

Der Server zeigt den Sync-Status, fehlende Dateien, benötigte Bytes und Konflikte
an. „Bereit“ setzt einen vollständigen gemeldeten Dateibestand ohne offene
Abhängigkeiten und vollständig übertragene, hashgeprüfte Inhalte voraus.
Ein aktivierter Schalter allein ist kein vollständiger Offline-Stand. Ist der
Hauptrechner ausgeschaltet, stehen nur bereits bestätigte Dateien zur Verfügung;
neue dortige Änderungen können erst nach Wiederverbindung erscheinen.

Die Erkennung erfasst den ganzen Projektbaum bei jedem Durchlauf sowie die
ausdrücklich im lokalen Thread zugeordneten Dateien und Ordner. Weitere erlaubte
Abhängigkeitsordner können im Desktop eingetragen werden. Externe Dateien
bekommen stabile logische Namen unter `_external/`; Änderungen gehen auf den
ursprünglich freigegebenen lokalen Pfad zurück, ohne doppelte Kopie im Hauptbaum.
Die Freigabe einer einzelnen Datei erlaubt keinen Zugriff auf ihre Nachbarn.
Entfernte Quellenfreigaben werden vor jedem Durchlauf erneut geprüft.
Die private Freigabeliste bleibt ausdrücklich von replizierten Dateiverweisen
getrennt. Lokales Hinzufügen/Entfernen im geschützten Desktop-Formular aktualisiert
diese Liste; importierte Metadaten tun das nie. Ältere Verbindungen ohne eigene
Freigabeliste übernehmen keine unbekannten Quellen automatisch. Normale Pfade
bleiben wörtlich, einschließlich Prozentzeichen; nur ausdrückliche `file:`-URIs
werden dekodiert. Beim Wechsel des Projektordners bleibt die Metadatenverbindung
erhalten, während ein eigener Datei-Checkpoint für den neuen Ort angelegt wird.
Für dieselbe Verbindung aus Server und Projekt bleibt auch die Gerätekennung
der Bestandsmeldung erhalten. Der neue Ordner meldet dadurch unter derselben
Kennung; der Wechsel erzeugt keinen zusätzlichen veralteten Gerätestand.

In den neuen Datei-Checkpoint werden ausschließlich geprüfte Datensätze bereits
bestätigter gemeinsamer Versionen übernommen. Der alte Checkpoint muss zu genau
der gespeicherten Verbindung gehören und privat lesbar sein. Unfertige Transfers,
Quellzuordnungen und zusätzliche Dateirechte werden nicht übernommen; bestehende
Checkpoints werden nicht zurückgesetzt. Quellen benötigen weiterhin eine aktuelle
lokale Freigabe. Ohne bekannte gemeinsame Version oder bei Änderungen auf beiden
Seiten bleiben abweichende Fassungen als Konflikt erhalten, statt still eine
Seite zu ersetzen.

Unterstützte statische Verweise umfassen Markdown/HTML/CSS, Python-Importe und
literale Dateiöffnungen, JavaScript-/TypeScript-Importe sowie Asset-Manifeste.
Neue Dateien innerhalb freigegebener Ordner werden automatisch erfasst.
Serververweise können niemals zusätzliche lokale Leserechte erzeugen.
Symlinks, fehlende Quellen und nicht auflösbare dynamische Abhängigkeiten
verhindern eine Bereitschaftsbestätigung. Laufzeitgenerierte Namen und fremde
Dienste lassen sich durch statische Analyse nicht vollständig beweisen; sie
müssen als Quellen verfügbar gemacht oder ausdrücklich geklärt werden.
Projektcode wird dafür nicht ausgeführt. `.env`, private Schlüssel, private
Sync-Konfiguration und VCS-Interna werden nicht übertragen; normale Quellmodule
wie `secrets.py` sind keine Schlüsselcontainer allein aufgrund ihres Namens.

## Versionen, Konflikte und Speicher

Änderungen gehen in beide Richtungen. Der Sync verwendet die zuletzt gemeinsame
Version als Grundlage. Haben beide Seiten dieselbe Datei verändert, bleiben
beide Fassungen erhalten; ein Konflikt muss sichtbar aufgelöst werden. Die
Auswahl einer Fassung ist an den aktuellen Konfliktstand gebunden, damit eine
zwischenzeitlich neu entstandene Version nicht still überschrieben wird.

Ein abgebrochener Transfer wird anhand seines gespeicherten Fortschritts
fortgesetzt. Erst die abschließende Größen- und SHA-256-Prüfung veröffentlicht
eine Version. Wiederholte Bestätigungen erzeugen keine zusätzliche Version.
Versionshistorie und Konfliktkopien benötigen zusätzlichen Speicher. V1 begrenzt
eine Datei auf 64 MiB, einen Transferblock auf 256 KiB und gespeicherte Inhalte
einschließlich Transferreservierungen auf 1 GiB pro Nutzer.

Das ist eine Inhaltsquote. SQLite-Seiten, Journal, Metadaten und lokale
Sicherungskopien benötigen zusätzlichen freien Plattenplatz. Unfertige
Übertragungen lassen sich im Browser abbrechen; dabei werden ausschließlich
unveröffentlichte Teilblöcke und ihre Reservierung freigegeben. Fertige Versionen
bleiben erhalten. Ändert sich eine lokale Datei während eines Teiltransfers,
klärt der Client erst dessen gespeicherten Zustand und beginnt danach neu.
Wird ein Teiltransfer serverseitig ausdrücklich abgebrochen, verwendet der Client
nach bestätigtem Abbruch eine dauerhaft gespeicherte neue Transferkennung.
Unklare Antworten behalten ihre Kennung; Wiederanlauf erzeugt keine doppelten
fertigen Versionen. Auch der Browser speichert die neue Kennung vor dem nächsten
Startversuch in seiner Sitzung. Pro Upload-Aktion erfolgen höchstens zwei
Startversuche; ein erneut bestätigter Abbruch beendet die Aktion mit einer
verständlichen Fehlermeldung. Ein Timeout gilt niemals als bestätigter Abbruch.
Für größere Bestände unterstützt der Manifest-Endpunkt bis
zu 20000 Dateien mit einer eigenen begrenzten Anfragengröße von 96 MiB. Die
Grenzen der Datei-Transferblöcke werden dadurch nicht angehoben.

Verdrängte lokale Dateien und zusätzliche Konfliktfassungen liegen im
jeweiligen Quellordner unter `.threaddesk-sync-conflicts/`. Neben jeder Kopie beschreibt
eine private JSON-Datei Originalpfad, Hash und bekannte Version. Dateien dort
nicht ungeprüft entfernen. Die Browser-Auswahl einer Fassung überschreibt keine
noch abweichende lokale Datei; diese muss anschließend bewusst abgeglichen
werden. Veraltete Gerätemeldungen können den Status deshalb bis zum nächsten
erfolgreichen Abgleich auf „geblockt“ halten.

Das Ausschalten von „Auch offline“ verhindert neue Dateiübertragungen. Es löscht
keine bereits gespeicherten Fassungen und niemals Originaldateien auf dem
Hauptrechner. Auch verschwundene Dateien lösen keine automatische Löschkaskade
aus. Eine spätere explizite Speicherbereinigung muss separat entworfen und
freigegeben werden; V1 hat keine automatische Versionslöschung.

## Betrieb und Sicherung

Der Datenordner muss dauerhaft und nur für den Dienstnutzer zugänglich bleiben.
Nach dem Anhalten des Servers eine vollständige Kalt-Sicherung erzeugen:

```sh
threaddesk-server backup --data-dir /privater/server-datenordner --output /privater/sicherungsordner/server.tar
threaddesk-server restore --archive /privater/sicherungsordner/server.tar --data-dir /privater/neuer-server-datenordner
```

Das Ausgabearchiv muss neu sein und außerhalb des Datenordners liegen. Auch der
Restore-Zielordner darf noch nicht existieren; bestehende Daten werden niemals
zusammengeführt oder überschrieben. Für Docker dieselben CLI-Befehle mit dem
angehaltenen Datenvolume in einem Wartungscontainer und einem privaten,
beschreibbaren Sicherungsziel ausführen. Das Quellvolume behalten.

Die Sicherung enthält Zugangskonfiguration, Threads, Notizen-Momentaufnahmen,
Aufgaben, Whiteboards, Dateiversionen, Konfliktjournal, Transferblöcke und Receipts.
Dateihashes, SQLite-Struktur, Versionen und Teiltransfergrenzen werden geprüft.
Restore prüft zuerst vollständig in einem privaten Zwischenordner und
veröffentlicht erst danach das neue Ziel. Ein laufender Server hält eine
Lebenszyklussperre; Backup und zusätzliche Serverstarts werden dann abgewiesen.
ASGI ohne aktivierten Lebenszyklus darf keine API-Anfragen bedienen.

Grenzen: 4 GiB Sicherungsinhalt, 100000 Einträge und 16 MiB Manifest; ein
überschrittener Umfang wird abgewiesen, nie still gekürzt. Ausreichender freier
Platz für Archiv und vollständige Prüf-/Restore-Kopie wird vorab geprüft.
### Aktualisierung und Rückweg bei vorhandenen Daten

Die Erstinstallation oben braucht ein neues Ziel. Sie darf kein zweites
Datenverzeichnis neben einer verwalteten Installation anlegen. Bei der
verwalteten Variante zeigt `current` relativ auf `releases/<Git-Commit>`.
Der Dienst und die Bridge behalten ihre vorhandenen Pfade unter `current/venv`
und verwenden weiterhin dasselbe `data` mit `users/<Konto>/core` und
`users/<Konto>/sync`. Die Paketablage unter `/opt` allein belegt keinen
aktiven Stand.

Erst nach einer geprüften kalten Sicherung und Wiederherstellung in ein
neues Ziel den bisherigen Link, die Unit samt Overrides, Interpreter und
Datenpfad festhalten. `sh packaging/server/install.sh --stage-release "$BASE"`
bereitet aus einem sauberen Git-Checkout ausschließlich einen neuen
Releaseordner vor. BASE bezeichnet die bestehende private Installation.
Das Skript wechselt keinen Link und startet keinen Dienst. Nach einem Fehler
einen unvollständigen Ordner ohne Abschlussmarker nicht aktivieren.

Den Wechsel erst im vereinbarten Leerlauf vornehmen. Bei gestoppten Schreibern
den geprüften relativen Link atomar austauschen. Nach Start Dienstprozess,
Bridge-Kind, Nutzerkonto, Kernprofil und Projektindex prüfen. Bei Abweichung
neue Schreibvorgänge sichern, angehalten zum protokollierten Link zurückkehren
und die Datenverträglichkeit erneut prüfen. Eine ältere Sicherung nur in ein
separates Ziel wiederherstellen und neuere Beiträge getrennt erhalten.

### Getrennte Profilprüfung

Nur ruhende, isolierte Kopien verwenden. Die Zuordnung unabhängig nachprüfen.
Eine private JSON-Datei enthält `origin`, `account_id` und `routes`.
Jede Zeile in `routes` ist ein Array aus Profilname (`operator` oder `local`),
lokaler Thread-ID, Serverprojekt-ID, config_id und ursprünglichem absolutem
Dateistamm. Keine Tokens eintragen. Projekttitel können abweichen.

Für getrennte Altbindungen zusätzlich `legacy_origin` angeben. Beispielsweise
bleibt `origin` auf `https://test.invalid` und `legacy_origin` ist
`http://127.0.0.1:18446`. Die Adresse mit dem exakt geprüften Port gilt nur
für das Profil `local` ohne Token. Beide Gruppen müssen dann vorhanden sein.
Ohne das Zusatzfeld gilt die bisherige gemeinsame HTTPS-Adresse. Die Prüfung
stellt keine Verbindung her und ändert weder Adressen noch Zugriffsrechte.
`verified.json` enthält unter `groups` für jedes Profil Anzahl, Art und
eine eigene Prüfsumme über Konto, Profil, Adresse und zugehörige Zeilen.
`legacy_loopback_unconfirmed` bestätigt nur den lokalen Bestand. Ob ein
Zugriff zulässig ist, bleibt für beide Gruppen gesondert zu klären.

```sh
PYTHONPATH=src python3 -m threaddesk.storage.profile_review \
  --operator "$COPY/operator" --local "$COPY/local" \
  --account "$COPY/data/users/$ACCOUNT" --mapping "$COPY/assignment.json" \
  --output "$NEW_OUTPUT"
```

Alle Pfade müssen absolut und frei von Symlinks sein. Ein frisches Ausgabeziel
außerhalb der Profile wählen. Die Prüfung erwartet JSON und eine abgeschlossene
SQLite-Kopie ohne offenes Journal. Sie vergleicht Zuordnungen, exportiert drei
getrennte Archive und vergleicht nach isolierter Wiederherstellung jedes
Thread- und Whiteboard-Dokument bytegenau. Die temporäre `.append.lock` bleibt
ausgenommen. Nur ein vollständiger Durchlauf erzeugt `verified.json`.
Die Prüfsumme der Zuordnung bindet den Nachweis an die geprüfte Eingabe.
Ungebundene Projekte bleiben separat. Die Prüfung führt keine Inhalte zusammen.

Portable Archive ersetzen weder die kalte Serversicherung noch die separate
geschützte Sicherung der lokalen Bindungen, Zugangsdaten, Checkpoints und
externen Dateien. Vor einem Wechsel auch Historien, Bibliotheksdateien,
Konflikte und Freigaben mit den Quellinventaren abgleichen.

### Mac

Die SwiftUI-App gehört nach `/Applications/ThreadDesk.app`. Das gewählte
Operatorprofil muss dem Benutzer gehören und einen echten Ordner `threads`
besitzen. Lokales Profil, Operatorprofil und Verzeichnis der Fensterinstanz
bleiben getrennt. Einstellungen einschließlich der Auswahl des Arbeitsbereichs
bei einem Bundle-Wechsel erhalten.

`python3 scripts/mac_bundle_plan.py --inspect` erfasst die installierte Identität.
Für den lesenden Vergleich den absoluten Kandidatenpfad, erwarteten vollen
Commit und bei bestehender Installation `--previous datei.json` mit der
zuvor erfassten Identität angeben. Beim Rückweg die inzwischen aktive Identität
als previous und die ursprüngliche Identität als `--rollback original.json`
angeben. Signatur und Paket separat prüfen. Der Vergleich ersetzt kein Bundle.
Nach jedem Wechsel Pfad und Hash der tatsächlich geladenen GUI und Serverdatei,
Profilwahl sowie bekannte Thread-IDs mit der Bridge abgleichen. Alte Kopien
erst nach erfolgreichem Rückwegtest bewerten.

Metadatenkonflikte sind sowohl im Desktop als auch im Server-Browser auflösbar.
Jede Auswahl ist an den gelesenen Stand gebunden und erhält vorherige Fassungen
in Momentaufnahmen und Journal. Eine dauerhafte Arbeitsbereichsidentität
verhindert doppelte Aufgaben oder Whiteboard-Einträge nach einem Restore in
einen anderen Ordner. Metadatendokumente sind auf 1 MiB begrenzt; größere Stände
werden mit einem eindeutigen Fehler abgewiesen, nicht abgeschnitten. Der
Datei-CLI kann ohne Desktop verwendet werden; die vorhandenen Desktop-Threads
werden durch die eingerichtete Desktop-Verbindung abgeglichen.

Schnittstellen und technische Grenzen:
[server-sync-v1.md](contracts/server-sync-v1.md).

Die Dateimeldung `browser-server` ist eine reservierte aktuelle Sicht auf den
Serverbestand. Sie hält keine veraltete Browserfassung gegen spätere
Desktop-Änderungen fest. Meldungen echter Offline-Geräte und ihre offenen
Anforderungen bleiben bestehen. Bei Dateikonflikten merkt sich der Desktop die
bereits erfolgreich gespeicherte eigene Fassung; eine spätere ausdrückliche
Browser-Auswahl wird übernommen, sofern lokal inzwischen nichts Neues geändert
wurde. Die verdrängte lokale Fassung bleibt als Wiederherstellungskopie erhalten.

Wird eine Datei während einer unterbrochenen Übertragung zurückgesetzt oder
entfernt, klärt der Client zuerst den gespeicherten Transferzustand. Erst ein
bestätigter Abschluss oder Abbruch erlaubt das Entfernen des Checkpoints.
Unklare Antworten behalten Kennung und Wiederanlaufzustand. Bereits veröffentlichte
Versionen werden dabei nicht abgebrochen oder gelöscht.

Bei einem Projektordnerwechsel bleiben offene alte Transferkennungen getrennt
als Aufräumreferenzen erhalten, bis der Server Abschluss oder Abbruch bestätigt.
Der alte Checkpoint wird nicht verändert und nicht für den neuen Ordner
weiterverwendet. Während ein Abgleich läuft, wird der Ordnerwechsel mit einem
Hinweis zum erneuten Versuch abgewiesen. Vorhandene normale Dateirechte, etwa
das Ausführungsbit eines Skripts, bleiben bei Remote-Updates erhalten; besondere
Berechtigungsbits werden nicht übernommen. Neue Dateien bleiben zunächst privat.
