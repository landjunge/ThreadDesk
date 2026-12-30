"""Zweisprachigkeit DE/EN.

Alle Netzwerkpunkt-Werkzeuge sind zweisprachig. Nachruesten ist teuer, also
gehoert jeder sichtbare Text von Anfang an in diesen Katalog und nie direkt
ins Template.

Regeln:
- Schluessel sind stabil, Texte nicht. Ein Schluessel fehlt lieber laut, als
  dass eine Sprache still auf die andere zurueckfaellt.
- Eigennamen werden nicht uebersetzt: ThreadDesk, Gnom-Hub-V1, Grok, Codex,
  Snapshot, Thread, Handoff.
- Der Test tests/test_i18n.py haelt fest, dass beide Sprachen vollstaendig
  sind und dass kein Template deutschen Text hart verdrahtet.
"""

from __future__ import annotations

from threaddesk.core.graph_i18n import GRAPH_STRINGS
from threaddesk.core.library_i18n import FILE_STRINGS
from threaddesk.core.trash_i18n import TRASH_STRINGS
from threaddesk.core.project_memory_i18n import PROJECT_MEMORY_STRINGS

LANGUAGES = ("de", "en")
DEFAULT_LANGUAGE = "de"

LANGUAGE_NAMES = {"de": "Deutsch", "en": "English"}

# Zwei Sprachebenen, unabhaengig von DE/EN. Klartext ist der Normalfall,
# Fachsprache ist zuschaltbar — nie umgekehrt. Wer die Fachwoerter kennt,
# schaltet sie ein; wer sie nicht kennt, wird nicht damit ueberfahren.
# Vorbild ist 4AllPass (frontend/src/lib/copy-mode.ts).
PLAIN = "plain"
EXPERT = "expert"
REGISTERS = (PLAIN, EXPERT)
DEFAULT_REGISTER = PLAIN
# Ein Fachtext haengt als eigener Eintrag am selben Schluessel. Das Trennzeichen
# ist bewusst kein Punkt: sonst waere "register.expert" die Fachfassung von
# "register" statt ein eigener Schluessel.
EXPERT_SUFFIX = "#expert"

CATALOG: dict[str, dict[str, str]] = {
    "github.loading": {"de": "GitHub wird geprüft …", "en": "Checking GitHub …"},
    "github.missing": {"de": "Offen – keine Zuordnung", "en": "Unresolved – no match"},
    "github.conflict": {"de": "Zuordnung offen – Repository oder Git-Remote passt nicht. Kein GitHub-Abruf.", "en": "Unresolved – repository or Git remote mismatch. GitHub was not queried."},
    "github.unavailable": {"de": "Offen – lokales Repository oder Arbeitsbranch nicht verfügbar", "en": "Unresolved – local repository or working branch unavailable"},
    "github.local": {"de": "Lokaler Branch", "en": "Local branch"},
    "github.commit": {"de": "Lokaler Commit", "en": "Local commit"},
    "github.pr": {"de": "PR", "en": "Pull request"},
    "github.checks": {"de": "Prüfungen", "en": "Checks"},
    "github.pushed": {"de": "Gepusht", "en": "Pushed"},
    "github.merge": {"de": "Gemergt", "en": "Merged"},
    "github.installed": {"de": "Installiert", "en": "Installed"},
    "github.yes": {"de": "ja", "en": "yes"},
    "github.no": {"de": "nein", "en": "no"},
    "github.unknown": {"de": "ungeklärt", "en": "unknown"},
    "github.ambiguous": {"de": "mehrdeutig", "en": "ambiguous"},
    "github.diverged": {"de": "abweichender Stand", "en": "different revision"},
    "github.via_pr": {"de": "über PR belegt", "en": "verified via PR"},
    "github.open": {"de": "offen", "en": "open"},
    "github.closed": {"de": "geschlossen", "en": "closed"},
    "github.merged": {"de": "gemergt", "en": "merged"},
    "github.success": {"de": "bestanden", "en": "passed"},
    "github.pending": {"de": "ausstehend", "en": "pending"},
    "github.failure": {"de": "fehlgeschlagen", "en": "failed"},
    "sync.title": {"de":"Server und Abgleich", "en":"Server and sync"},
    "sync.remote.title": {"de": "Serverkonflikte bei Metadaten", "en": "Server metadata conflicts"},
    "sync.remote.reload": {"de": "Projektstatus nicht bestätigt. Ansicht vor der Auswahl neu laden.", "en": "Project status unconfirmed. Reload before choosing."},
    "sync.remote.review": {"de": "Serverstand prüfen", "en": "Check server now"},
    "sync.remote.cached": {"de": "Beim letzten Abgleich gemeldet:", "en": "Reported at last sync:"},
    "sync.remote.checked": {"de": "Vor dem Speichern wird das Feld erneut geprüft.", "en": "The field will be checked again before saving."},
    "sync.remote.as_of": {"de": "Geprüft am", "en": "Checked at"},
    "sync.remote.open": {"de": "Offen:", "en": "Open:"},
    "sync.remote.field": {"de": "Feld:", "en": "Field:"},
    "sync.remote.actual": {"de": "Aktueller Serverwert weicht ab. Die Auswahl ersetzt diesen Wert.", "en": "The current server value differs. Your choice will replace it."},
    "sync.remote.current": {"de": "Gespeichert beim Konflikt", "en": "Saved at conflict"},
    "sync.remote.incoming": {"de": "Eingehende Fassung", "en": "Incoming version"},
    "sync.remote.choose_current": {"de": "Gespeicherte Fassung wählen", "en": "Choose saved version"},
    "sync.remote.choose_incoming": {"de": "Eingehende Fassung wählen", "en": "Choose incoming version"},
    "sync.remote.readonly": {"de": "Diese Fassung kann hier nicht übernommen werden.", "en": "This version cannot be applied here."},
    "sync.remote.resolved": {"de": "Auswahl auf dem Server bestätigt. Lokalen Stand beim nächsten Abgleich prüfen.", "en": "Server confirmed your choice. Verify the local copy at the next sync."},
    "sync.remote.stale": {"de": "Konflikt oder Feld geändert (409). Serverstand erneut prüfen und neu entscheiden.", "en": "Conflict or field changed (409). Check again before choosing."},
    "sync.remote.binding": {"de": "Projektbindung geändert oder nicht bereit. Ansicht aktualisieren.", "en": "Project binding changed or unavailable. Refresh this page."},
    "sync.remote.missing": {"de": "Projektzugang fehlt.", "en": "Project credentials missing."},
    "sync.remote.busy": {"de": "Abgleich läuft. Danach Serverstand erneut prüfen.", "en": "Sync in progress. Check again afterwards."},
    "sync.remote.denied": {"de": "Serverzugriff abgelehnt (HTTP 401). Projektzugang prüfen.", "en": "Server access denied (HTTP 401). Check project access."},
    "sync.remote.failed": {"de": "Serveranfrage abgewiesen. Serverstand erneut prüfen.", "en": "Server request rejected. Check server again."},
    "sync.remote.metadata_notes_too_large": {
        "de": "Die Notizen überschreiten die Desktop-Grenze von 1.000.000 Zeichen. Keine Änderungen gesendet oder Inhalte gekürzt.",
        "en": "Notes exceed the desktop limit of 1,000,000 characters. No changes were sent or content truncated."},
    "sync.remote.metadata_too_large": {
        "de": "Das Metadatendokument überschreitet die Desktop-Grenze von 8 MiB (UTF-8). Keine Änderungen gesendet oder Inhalte gekürzt.",
        "en": "The metadata document exceeds the desktop limit of 8 MiB (UTF-8). No changes were sent or content truncated."},
    "sync.remote.tls_before_send": {
        "de": "TLS-Verbindung fehlgeschlagen. Keine Konfliktentscheidung gesendet. Bitte Serveradresse und Zertifikat prüfen.",
        "en": "TLS connection failed. No conflict decision was sent. Check the server address and certificate."},
    "sync.remote.unknown": {"de": "Ergebnis unbestätigt. Vor weiterer Auswahl Serverstand erneut prüfen.", "en": "Result unconfirmed. Check server again before choosing."},
    "sync.local_conflicts": {"de":"Lokale Metadatenkonflikte", "en":"Local metadata conflicts"},
    "sync.use_incoming": {"de":"Eingehende Fassung verwenden", "en":"Use incoming version"},
    "sync.use_saved": {"de":"Gespeicherte lokale Fassung verwenden", "en":"Use saved local version"},
    "sync.back": {"de":"Zum Projekt", "en":"Back to project"},
    "sync.intro": {"de":"Verbinde diesen Thread samt Notizen, Aufgaben und Whiteboard mit deinem Server. Neue Projektdateien werden bei jedem Abgleich erkannt.", "en":"Connect this thread, notes, tasks and whiteboard to your server. New project files are detected on every sync."},
    "sync.status": {"de":"Abgleichstatus", "en":"Sync status"},
    "sync.refresh": {"de":"Ansicht aktualisieren", "en":"Refresh view"},
    "sync.offline": {"de":"Auch offline", "en":"Available offline too"},
    "sync.apply": {"de":"Option anwenden", "en":"Apply option"},
    "sync.now": {"de":"Jetzt abgleichen", "en":"Sync now"},
    "sync.configure": {"de":"Verbindung und Projektdateien", "en":"Connection and project files"},
    "sync.url": {"de":"Server-Adresse (HTTPS)", "en":"Server address (HTTPS)"},
    "sync.token": {"de":"Zugangsschlüssel (leer lassen, um den bisherigen zu behalten)", "en":"Access token (leave empty to retain the current one)"},
    "sync.root": {"de":"Projektordner auf diesem Rechner", "en":"Project directory on this computer"},
    "sync.project_id": {"de":"Bestehende Server-Projektkennung (optional)", "en":"Existing server project ID (optional)"},
    "sync.binding_hint": {"de":"Ohne Kennung wird derselbe Server-Projekteintrag wiederauffindbar angelegt. Vorhandene lokale Dateiverweise sind ausdrückliche Quellenfreigaben; Serververweise können diese Rechte nicht erweitern.", "en":"Without an ID, the same server project is created recoverably. Existing local file references explicitly authorize those sources; server references cannot expand that authority."},
    "sync.approved_roots": {"de":"Weitere freigegebene Abhängigkeitsordner (ein Pfad je Zeile)", "en":"Additional approved dependency directories (one path per line)"},
    "sync.owner_references": {"de":"Von dir freigegebene zusätzliche Dateiverweise (ein Pfad je Zeile)", "en":"Additional file references authorized by you (one path per line)"},
    "sync.owner_hint": {"de":"Nur diese gespeicherten Freigaben und ausdrücklich hinzugefügte lokale Dateien erweitern den Projektordner. Übertragene Metadaten erteilen keine Leserechte.", "en":"Only these saved grants and explicitly added local files extend the project directory. Replicated metadata never grants read access."},
    "sync.profile": {"de":"Serverabgleich für das gesamte Profil", "en":"Server sync for the entire profile"},
    "sync.pause": {"de":"Profil pausieren", "en":"Pause profile sync"},
    "sync.resume": {"de":"Abgleich fortsetzen", "en":"Resume sync"},
    "sync.profile.running": {"de":"Freigegeben", "en":"Enabled"},
    "sync.profile.draining": {"de":"Laufende Vorgänge werden abgeschlossen", "en":"Finishing current operations"},
    "sync.profile.paused": {"de":"Pausiert bis zur Freigabe", "en":"Paused until resumed"},
    "sync.profile.unknown": {"de":"Pausenstatus nicht bestätigt", "en":"Pause status unconfirmed"},
    "sync.automatic": {"de":"Während ThreadDesk läuft automatisch abgleichen", "en":"Sync automatically while ThreadDesk is running"},
    "sync.save": {"de":"Verbinden und abgleichen", "en":"Connect and sync"},
    "sync.preserve": {"de":"Originale und frühere Versionen bleiben erhalten. Fehlende oder nicht sicher erkennbare Abhängigkeiten verhindern eine Bereitschaftsbestätigung. Zugangsdaten werden privat auf diesem Rechner gespeichert.", "en":"Originals and previous versions are retained. Missing or unresolved dependencies prevent a ready status. Credentials are stored privately on this computer."},
    "sync.state.unconfigured": {"de":"Noch nicht verbunden", "en":"Not connected yet"},
    "sync.state.pending": {"de":"Abgleich steht aus", "en":"Sync pending"},
    "sync.state.syncing": {"de":"Abgleich läuft", "en":"Sync in progress"},
    "sync.state.metadata_blocked": {"de":"Abgleich angehalten", "en":"Sync paused"},
    "original.binding": {"de": "Für das Original sind genau ein Arbeitsbereich, ein Thread und eine Ansicht erforderlich.", "en": "Exact original requires one workspace, thread and view."},
    "original.invalid": {"de": "Der Verweis auf das Original ist ungültig.", "en": "Invalid exact original binding."},
    "original.changed": {"de": "Der ThreadDesk-Arbeitsbereich hat sich geändert.", "en": "ThreadDesk workspace changed."},
    "original.missing": {"de": "Das Original ist in ThreadDesk nicht verfügbar.", "en": "ThreadDesk original is unavailable."},
    "sync.worker.metadata_notes_too_large": {
        "de":"413 – Die Notizen überschreiten 1.000.000 Zeichen. Es wurde nichts gekürzt.",
        "en":"413 – Notes exceed 1,000,000 characters. Nothing was truncated."},
    "sync.worker.metadata_too_large": {
        "de":"413 – Die Metadaten überschreiten 8 MiB (UTF-8). Es wurde nichts gekürzt.",
        "en":"413 – Metadata exceeds 8 MiB (UTF-8). Nothing was truncated."},
    "sync.worker.sync_too_large": {
        "de":"413 – Der Server hat die Anfrage wegen ihrer Größe abgelehnt.",
        "en":"413 – The server rejected the oversized request."},
    "sync.worker.metadata_unconfirmed": {
        "de":"Speicherung unbestätigt. Kein automatischer Neuversand. Bitte zuerst den Serverstand prüfen.",
        "en":"Save unconfirmed. Automatic resending stopped. Check server state first."},
    "sync.state.metadata_only": {"de":"Nur Struktur und Metadaten", "en":"Structure and metadata only"},
    "sync.state.blocked": {"de":"Dateien oder Abhängigkeiten fehlen", "en":"Files or dependencies missing"},
    "sync.state.ready": {"de":"Gemeldeter Projektbestand geprüft und offline bereit", "en":"Declared project inventory verified and available offline"},
    "sync.state.conflict": {"de":"Versionskonflikt – beide Fassungen bleiben erhalten", "en":"Version conflict — both copies are retained"},
    "sync.state.once_success": {"de":"Einmalabgleich erfolgreich. Metadaten bestätigt, Automatik beendet.", "en":"One-time sync succeeded. Metadata confirmed, automatic sync stopped."},
    "sync.state.once_running": {"de":"Einmalabgleich läuft.", "en":"One-time sync in progress."},
    "sync.state.once_stopped": {"de":"Einmalabgleich ohne Bestätigung beendet.", "en":"One-time sync ended without confirmation."},
    "sync.state.once_excluded": {"de":"Dieses Projekt ist vom Einmalabgleich ausgeschlossen.", "en":"This project is excluded from one-time sync."},
    "sync.worker_missing": {"de":"Automatischer Abgleich läuft in dieser App nicht.", "en":"Automatic sync is not running in this app."},
    "sync.missing_token": {"de":"Zugangsschlüssel fehlt. Bitte für dieses Projekt eintragen.", "en":"Access token missing. Enter a token for this project."},
    "sync.denied": {"de":"Sync abgelehnt (HTTP 401). Projektzugang prüfen.", "en":"Sync denied (HTTP 401). Check project access."},
    "sync.status_denied": {"de":"Statusabruf abgelehnt (HTTP 401).", "en":"Status request denied (HTTP 401)."},
    "sync.manifest_time": {"de":"Neuestes Gerätemanifest", "en":"Latest device manifest"},
    "sync.compare.changed": {"de":"Lokale Änderungen seit dem gespeicherten Abgleich. Der aktuelle Serverstand ist unbekannt.", "en":"Local changes since the saved sync. The current server state is unknown."},
    "sync.compare.same": {"de":"Lokale Threadrevision wie beim letzten Abgleich. Der Server wurde nicht erneut geprüft.", "en":"Same local thread revision as at last sync. The server has not been checked again."},
    "sync.compare.unknown": {"de":"Der gespeicherte Abgleich belegt die aktuelle Threadrevision nicht.", "en":"The saved sync does not confirm the current thread revision."},
    "sync.confirmed_time": {"de":"Lokal bestätigter Metadatenabgleich", "en":"Locally confirmed metadata sync"},
    "sync.state.disconnected": {"de":"Keine bestätigte Verbindung; beim nächsten Abgleich erneut versuchen", "en":"No confirmed connection; retry on the next sync"},
    "knowledge.provenance": {"de": "Referenz: {source} · Knotenrevision {revision}", "en": "Reference: {source} · node revision {revision}"},
    "knowledge.source_unverified": {"de": "Quellenangabe nicht extern verifiziert", "en": "Source reference not externally verified"},
    "knowledge.question_record": {"de": "Gespeicherte Frage", "en": "Recorded question"},
    "return.review.unverified": {"de": "Geliefert · noch ungeprüft", "en": "Delivered · not reviewed yet"},
    "return.review.accepted": {"de": "Ergebnis ausdrücklich angenommen", "en": "Result explicitly accepted"},
    "return.review.rejected": {"de": "Ergebnis ausdrücklich abgelehnt", "en": "Result explicitly rejected"},
    "return.review.rework": {"de": "Nacharbeit ausdrücklich angefordert", "en": "Rework explicitly requested"},
    "return.review.unknown": {"de": "Ergebnisentscheidung nicht nachgewiesen", "en": "Result decision not established"},
    "return.scope": {"de": "Lieferung und Entscheidung sind getrennt. Ein Agentendurchgang nimmt den Gesamtauftrag nicht automatisch ab.", "en": "Delivery and decision are separate. An agent turn does not automatically accept the overall assignment."},
    "return.outcome_unknown": {"de": "Ausgang unklar · vorhandene Belege zuerst lesen, nicht automatisch neu starten.", "en": "Outcome unknown · inspect existing evidence first; do not restart automatically."},
    "browser.unsaved": {"de": "Geänderter Text ist noch nicht gespeichert.", "en": "Edited text has not been saved yet."},
    "browser.saving": {"de": "Anfrage gesendet · Speicherbestätigung steht noch aus.", "en": "Request sent · storage confirmation is still pending."},
    "browser.save_uncertain": {"de": "Keine verlässliche Speicherbestätigung. Texte nicht als gespeichert behandeln. Bestehenden Stand zuerst lesen; nicht automatisch erneut senden.", "en": "No reliable storage confirmation. Do not treat edits as saved. Read existing state first; do not resend automatically."},
    "ui.edit_thread": {"de": "Thread bearbeiten", "en": "Edit thread"},
    "ui.tools_hint": {"de": "Dateien, Sicherungen und Übergaben bei Bedarf öffnen.", "en": "Open files, snapshots and handoffs when needed."},
    "ui.capture": {"de": "Fortschritt festhalten", "en": "Record progress"},
    "ui.capture_hint": {"de": "Was hat sich geändert, was kommt als Nächstes?", "en": "What changed, and what comes next?"},
    "ui.next_empty": {"de": "Noch offen. Halte unten deinen nächsten Schritt fest.", "en": "Still open. Record your next step below."},
    "ui.activity": {"de": "Bisheriger Verlauf", "en": "Previous activity"},
    "ui.tools": {"de": "Werkzeuge zum Thread", "en": "Thread tools"},
    "showbox.tools": {"de": "Werkzeuge", "en": "Tools"},
    "showbox.left": {"de": "Showbox links", "en": "Showbox left"},
    "showbox.right": {"de": "Showbox rechts", "en": "Showbox right"},
    "showbox.show_left": {"de": "Showbox links anzeigen", "en": "Show Showbox left"},
    "showbox.show_right": {"de": "Showbox rechts anzeigen", "en": "Show Showbox right"},
    "showbox.import": {"de": "Kampagne als ZIP importieren", "en": "Import campaign ZIP"},
    "showbox.campaign_left": {"de": "Kampagne für Showbox links", "en": "Showbox left campaign"},
    "showbox.campaign_right": {"de": "Kampagne für Showbox rechts", "en": "Showbox right campaign"},
    "showbox.automatic": {"de": "Automatisch vom Server", "en": "Automatic from server"},
    "showbox.import_error": {"de": "Kampagne konnte nicht übernommen werden. Prüfe das ZIP-Paket und versuche es erneut.", "en": "The campaign could not be saved. Check the ZIP package and try again."},
    "data.profiles": {"de": "Wiederhergestellte Arbeitsbereiche", "en": "Restored workspaces"},
    "data.open_profile": {"de": "Arbeitsbereich öffnen", "en": "Open workspace"},
    "data.nav": {"de": "Daten", "en": "Data"},
    "data.title": {"de": "Sicherung und Wiederherstellung", "en": "Backup and restore"},
    "data.intro": {"de": "Eine Sicherung enthält deine Threads, Zwischenstände, Wissenskarte, Whiteboards und lokal gespeicherten Übergaben. Verlinkte Dateien außerhalb von ThreadDesk bleiben an ihrem bisherigen Ort.", "en": "A backup contains your threads, snapshots, knowledge map, whiteboards and locally stored handoffs. Linked files outside ThreadDesk stay in their original location."},
    "data.download": {"de": "Sicherung herunterladen", "en": "Download backup"},
    "data.file": {"de": "ThreadDesk-Sicherung auswählen", "en": "Choose a ThreadDesk backup"},
    "data.confirm": {"de": "Diese Sicherung als eigenen Arbeitsbereich öffnen. Meine bisherigen Daten bleiben erhalten.", "en": "Open this backup as a separate workspace. Keep my existing data."},
    "data.restore": {"de": "Sicherung öffnen", "en": "Open backup"},
    "data.active": {"de": "Du arbeitest in einer wiederhergestellten Sicherung. Änderungen bleiben in diesem Arbeitsbereich gespeichert, auch nach einem Neustart.", "en": "You are working in a restored backup. Changes stay in this workspace, including after restarting."},
    "data.original": {"de": "Zum bisherigen Arbeitsbereich", "en": "Return to original workspace"},
    "data.private": {"de": "Die Sicherung enthält auch private Inhalte und Raum-Zugangsdaten. Bewahre sie an einem sicheren Ort auf.", "en": "The backup includes private content and room credentials. Keep it in a safe place."},
    "data.backup_error": {"de": "Die Sicherung konnte nicht erstellt werden. Beende laufende Änderungen und versuche es erneut. Prüfe außerdem den freien Speicherplatz.", "en": "The backup could not be created. Finish pending changes and try again. Also check available disk space."},
    "data.restore_error": {"de": "Die Sicherung konnte nicht geöffnet werden. Wähle eine vollständige ThreadDesk-Sicherung und bestätige das Öffnen. Deine bisherigen Daten bleiben erhalten.", "en": "The backup could not be opened. Choose a complete ThreadDesk backup and confirm opening it. Your existing data is preserved."},
    # --- Grundgeruest ---
    "app.tagline": {
        "de": "Kontext halten · nichts ausführen",
        "en": "Keep context · execute nothing",
    },
    "app.local_note": {
        "de": "Lokal · nichts ausführen",
        "en": "Local · executes nothing",
    },
    "nav.label": {"de": "Ansichten", "en": "Views"},
    "nav.threads": {"de": "Threads", "en": "Threads"},
    "nav.search": {"de": "Suche", "en": "Search"},
    "nav.knowledge": {"de": "Wissenspool", "en": "Knowledge"},
    "nav.map": {"de": "Karte", "en": "Map"},
    "search.title": {"de": "Suche", "en": "Search"},
    "search.linked": {"de": "Verlinktes Ziel", "en": "Linked target"},
    "search.ref_hint": {"de": "Möglicher Verweis", "en": "Possible reference"},
    "search.old_hint": {"de": "Möglicherweise ersetzt", "en": "Possibly superseded"},
    "search.priority": {"de": "Verlinkte Ziele und Entscheidungen je Seite zuerst", "en": "Linked targets and decisions first on each page"},
    "search.choose": {"de": "Mehrere passende Einträge. Bitte auswählen.", "en": "Several entries match. Choose one."},
    "search.missing": {"de": "Kein Eintrag mit diesem Titel und dieser Nummer in den aktiven Threads.", "en": "No entry with this title and number in active threads."},
    "search.partial": {"de": "Teilergebnis. Weitere Seiten oder Lücken im Suchindex sind möglich, auch bei null Treffern.", "en": "Partial results. More pages or index gaps are possible, even with no matches."},
    "search.complete": {"de": "Einträge und Threads vollständig durchsucht.", "en": "Entries and threads fully searched."},
    "search.query": {"de": "Suchbegriff", "en": "Search text"},
    "search.submit": {"de": "Suchen", "en": "Search"},
    "search.thread": {"de": "Thread", "en": "Thread"},
    "search.sort": {"de": "Reihenfolge", "en": "Order"},
    "search.newest": {"de": "Neueste zuerst", "en": "Newest first"},
    "search.relevance": {"de": "Relevanz", "en": "Relevance"},
    "search.entries": {"de": "Einträge", "en": "Entries"},
    "search.threads": {"de": "Threads", "en": "Threads"},
    "search.more": {"de": "Mehr zeigen", "en": "Show more"},
    "search.rebuilding": {"de": "Index wird aufgebaut", "en": "The index is being built"},
    "search.field.title": {"de": "Titel", "en": "Title"},
    "search.field.description": {"de": "Beschreibung", "en": "Description"},
    "search.field.notes": {"de": "Notiz", "en": "Note"},
    "nav.language": {"de": "Sprache", "en": "Language"},
    "nav.register": {"de": "Sprachebene", "en": "Wording"},
    "register.plain": {"de": "Klartext", "en": "Plain"},
    "register.expert": {"de": "Fachsprache", "en": "Expert"},
    "register.plain.hint": {
        "de": "Kurze Sätze, keine Fachwörter. So startet ThreadDesk.",
        "en": "Short sentences, no jargon. This is how ThreadDesk starts.",
    },
    "register.expert.hint": {
        "de": "Die Fachbegriffe, wenn du sie kennst.",
        "en": "The technical terms, if you know them.",
    },
    # --- Hilfe ---
    "help.open": {"de": "Tasten", "en": "Keys"},
    "help.title": {"de": "Tastatur", "en": "Keyboard"},
    "help.close": {"de": "Schließen", "en": "Close"},
    "help.new_thread": {"de": "Neuer Thread", "en": "New thread"},
    "help.next_prev": {
        "de": "Nächster / vorheriger Thread",
        "en": "Next / previous thread",
    },
    "help.pick_thread": {"de": "Thread wählen", "en": "Pick thread"},
    "help.snapshot_field": {"de": "Snapshot-Feld", "en": "Snapshot field"},
    "help.microphone": {"de": "Mikrofon an / aus", "en": "Microphone on / off"},
    "help.key_ctrl": {"de": "Strg", "en": "Ctrl"},
    "help.save_form": {"de": "Formular speichern", "en": "Save form"},
    "help.this_help": {"de": "Diese Hilfe", "en": "This help"},
    "help.escape": {"de": "Schließen", "en": "Close"},
    "help.no_agent": {
        "de": "Keine Taste startet einen Agenten.",
        "en": "No key starts an agent.",
    },
    # --- Karte ---
    "map.eyebrow": {
        "de": "Projektgedächtnis · Landkarte",
        "en": "Project memory · map",
    },
    "map3d.open": {"de": "3D-Ansicht", "en": "3D view"},
    "map3d.title": {"de": "3D-Graph", "en": "3D graph"},
    "map3d.summary": {"de": "{nodes} Knoten · {relations} Verbindungen", "en": "{nodes} nodes · {relations} connections"},
    "map3d.error": {"de": "Graph konnte nicht geladen werden.", "en": "Could not load graph."},
    "map3d.overview": {"de": "Übersicht", "en": "Overview"},
    "map3d.name": {"de": "Graph · 3D", "en": "3D graph"},
    "map3d.controls": {"de": "Steuerung", "en": "Controls"},
    "map3d.flat": {"de": "2D-Ansicht", "en": "2D view"},
    "map3d.hint": {"de": "Ziehen · Mausrad · Doppelklick", "en": "Drag · Scroll · Double-click"},
    "map3d.filters": {"de": "Filter", "en": "Filters"},
    "map3d.search": {"de": "Suche", "en": "Search"},
    "map3d.placeholder": {"de": "Titel …", "en": "Title …"},
    "map3d.all": {"de": "alle", "en": "all"},
    "map3d.clear": {"de": "Filter aufheben", "en": "Clear filters"},
    "map3d.details": {"de": "Details", "en": "Node details"},
    "map3d.none": {"de": "Keine Auswahl", "en": "No selection"},
    "map3d.close": {"de": "Schließen", "en": "Close"},
    "map3d.source": {"de": "Quelle", "en": "Source"},
    "map3d.note": {"de": "Klick auf einen Knoten zeigt Details.", "en": "Select a node for details."},
    "map3d.local": {"de": "lokal", "en": "local"},
    "kind.resource": {"de": "Ressource", "en": "Resource"},
    "kind.capability": {"de": "Fähigkeit", "en": "Capability"},
    "kind.budget": {"de": "Kostenrahmen", "en": "Budget"},
    "kind.incident": {"de": "Vorfall", "en": "Incident"},
    "map.title": {"de": "Zusammenhänge", "en": "Connections"},
    "map.summary_hint": {
        "de": "Die Karte liest ausschließlich den Wissensgraphen.",
        "en": "The map reads the knowledge graph and nothing else.",
    },
    "map.controls": {"de": "Kartensteuerung", "en": "Map controls"},
    "map.effects_on": {"de": "Effekte an", "en": "Effects on"},
    "map.effects_off": {"de": "Effekte aus", "en": "Effects off"},
    "map.zoom_out": {"de": "Herauszoomen", "en": "Zoom out"},
    "map.zoom_in": {"de": "Hineinzoomen", "en": "Zoom in"},
    "map.fit": {"de": "Einpassen", "en": "Fit"},
    "map.stage_label": {"de": "Wissenslandkarte", "en": "Knowledge map"},
    "map.svg_title": {
        "de": "ThreadDesk Wissenslandkarte",
        "en": "ThreadDesk knowledge map",
    },
    "map.svg_desc": {
        "de": (
            "Knoten und ihre gerichteten Beziehungen. Form zeigt den Typ, Farbe "
            "den Zustand. Mit Mausrad zoomen, durch Ziehen verschieben, Knoten "
            "lassen sich versetzen."
        ),
        "en": (
            "Nodes and their directed relations. Shape shows the type, colour the "
            "state. Zoom with the wheel, drag to pan, nodes can be moved."
        ),
    },
    "map.empty": {
        "de": "Noch keine Knoten vorhanden.",
        "en": "No nodes yet.",
    },
    "map.error": {
        "de": "Karte konnte nicht geladen werden.",
        "en": "The map could not be loaded.",
    },
    "map.legend": {"de": "Legende", "en": "Legend"},
    "map.legend_circle": {
        "de": "Projekt · Person · System",
        "en": "Project · person · system",
    },
    "map.legend_rect": {"de": "Aufgabe", "en": "Task"},
    "map.legend_doc": {
        "de": "Entscheidung · Wissen · Ergebnis",
        "en": "Decision · knowledge · result",
    },
    "map.legend_hex": {
        "de": "Werkzeug · Quelle · Ablauf",
        "en": "Tool · source · workflow",
    },
    "map.legend_good": {"de": "bestätigt", "en": "confirmed"},
    "map.legend_wait": {"de": "wartet", "en": "waiting"},
    "map.legend_fresh": {"de": "ungeprüft", "en": "unverified"},
    "map.legend_risk": {"de": "blockiert", "en": "blocked"},
    "map.selection": {"de": "Auswahl", "en": "Selection"},
    "map.no_selection": {"de": "Kein Knoten gewählt", "en": "No node selected"},
    "map.pick_hint": {
        "de": "Klicke einen Knoten an oder wähle ihn mit der Tastatur. Shift sammelt mehrere.",
        "en": "Click a node or pick it with the keyboard. Shift collects several.",
    },
    "map.nodes_relations": {
        "de": "{nodes} Knoten · {relations} Verbindungen",
        "en": "{nodes} nodes · {relations} relations",
    },
    "map.no_details": {"de": "Keine Details", "en": "No details"},
    "map.field_kind": {"de": "Typ", "en": "Type"},
    "map.field_status": {"de": "Status", "en": "Status"},
    "map.field_source": {"de": "Herkunft", "en": "Origin"},
    "map.field_visibility": {"de": "Sichtbarkeit", "en": "Visibility"},
    "map.field_revision": {"de": "Revision", "en": "Revision"},
    "map.open_thread": {"de": "Im Thread zeigen", "en": "Show in thread"},
    "map.legend_ai": {"de": "KI, helle Kontur", "en": "AI, light outline"},
    "desk.links": {"de": "Verknüpfte Knoten", "en": "Linked nodes"},
    "desk.links_empty": {
        "de": "Keine Knoten mit diesem Thread.",
        "en": "No nodes linked to this thread.",
    },
    "desk.open_map": {"de": "In der Karte zeigen", "en": "Show on the map"},
    "hausmeister.title": {"de": "KirOS-Hausmeister", "en": "KirOS Housekeeper"},
    "hausmeister.handoff_unavailable": {
        "de": "Übergabe offen. ThreadDesk kann derzeit keine Aufträge an KirOS übergeben.",
        "en": "Handoff unavailable. ThreadDesk cannot currently send jobs to KirOS.",
    },
    "room.title": {"de": "Raum", "en": "Room"},
    "room.instance": {"de": "Diese Installation", "en": "This installation"},
    "room.name": {"de": "Name des Raums", "en": "Room name"},
    "room.create": {"de": "Raum anlegen", "en": "Create room"},
    "room.choose": {"de": "Raum wählen", "en": "Choose room"},
    "room.none": {"de": "Kein Raum gewählt", "en": "No room selected"},
    "room.invite": {"de": "Einladung erzeugen", "en": "Create invitation"},
    "room.invite_role": {"de": "Rolle für die Einladung", "en": "Role for the invitation"},
    "room.code": {"de": "Einladungscode", "en": "Invitation code"},
    "room.peer": {"de": "Adresse der Gegenstelle", "en": "Address of the other side"},
    "room.join": {"de": "Koppeln", "en": "Pair"},
    "room.sync": {"de": "Synchronisieren", "en": "Synchronize"},
    "room.members": {"de": "Mitglieder", "en": "Members"},
    "room.share_entry": {"de": "Eintrag und Thread-Titel für den Raum freigeben", "en": "Share entry and thread title with the room"},
    "room.local_only": {"de": "Nur lesen – neue Einträge bleiben privat", "en": "Read only – new entries stay private"},
    "room.last": {"de": "Letzter Sync", "en": "Last sync"},
    "room.never": {"de": "Noch kein Sync", "en": "No sync yet"},
    "room.created": {"de": "Raum angelegt", "en": "Room created"},
    "room.invited": {"de": "Einladungscode: {code}", "en": "Invitation code: {code}"},
    "room.paired": {"de": "Gekoppelt", "en": "Paired"},
    "room.synced": {"de": "Austausch fertig", "en": "Exchange finished"},
    "room.failed": {"de": "Sync nicht ausgeführt", "en": "Sync did not run"},
    "room.state.not_connected": {"de": "Nicht verbunden", "en": "Not connected"},
    "room.state.connected": {"de": "Verbunden", "en": "Connected"},
    "room.state.synced": {"de": "Synchronisiert", "en": "Synchronized"},
    "room.state.changes": {"de": "Änderungen vorhanden", "en": "Changes waiting"},
    "room.state.conflict_kept": {"de": "Konflikt erhalten", "en": "Conflict kept"},
    "room.state.peer_down": {"de": "Gegenstelle nicht erreichbar", "en": "Other side is not reachable"},
    "room.role.owner": {"de": "Leitung", "en": "Owner"},
    "room.role.member": {"de": "Mitglied", "en": "Member"},
    "room.role.read_only": {"de": "Nur lesen", "en": "Read only"},
    # --- Wissenspool ---
    "knowledge.eyebrow": {
        "de": "Projektgedächtnis · Listenansicht",
        "en": "Project memory · list view",
    },
    "knowledge.title": {"de": "Wissenspool", "en": "Knowledge"},
    "knowledge.lead": {
        "de": "Knoten enthalten Wissen. Linien erklären den Zusammenhang.",
        "en": "Nodes hold knowledge. Lines explain how it connects.",
    },
    "knowledge.graph_json": {"de": "Graph-JSON", "en": "Graph JSON"},
    "knowledge.kind": {"de": "Typ", "en": "Type"},
    "knowledge.status": {"de": "Status", "en": "Status"},
    "knowledge.all": {"de": "Alle", "en": "All"},
    "knowledge.filter": {"de": "Filtern", "en": "Filter"},
    "knowledge.reset": {"de": "Zurücksetzen", "en": "Reset"},
    "knowledge.new_node": {"de": "Neuer Knoten", "en": "New node"},
    "knowledge.node_title": {"de": "Titel", "en": "Title"},
    "knowledge.node_title_hint": {
        "de": "Was soll gemerkt werden?",
        "en": "What should be remembered?",
    },
    "knowledge.details": {"de": "Details", "en": "Details"},
    "knowledge.details_hint": {
        "de": "Kurze, bestätigte Beschreibung",
        "en": "Short, confirmed description",
    },
    "knowledge.save_node": {"de": "Knoten speichern", "en": "Save node"},
    "knowledge.new_relation": {"de": "Verbindung anlegen", "en": "Add relation"},
    "knowledge.from": {"de": "Von", "en": "From"},
    "knowledge.relation": {"de": "Verbindung", "en": "Relation"},
    "knowledge.to": {"de": "Zu", "en": "To"},
    "knowledge.save_relation": {"de": "Linie speichern", "en": "Save line"},
    "knowledge.need_two": {
        "de": "Für eine Verbindung werden mindestens zwei Knoten benötigt.",
        "en": "A relation needs at least two nodes.",
    },
    "knowledge.nodes": {"de": "Knoten", "en": "Nodes"},
    "knowledge.relations": {"de": "Verbindungen", "en": "Relations"},
    "knowledge.no_details": {"de": "Keine Details", "en": "No details"},
    "knowledge.next_status_for": {
        "de": "Nächster Status für {title}",
        "en": "Next status for {title}",
    },
    "knowledge.apply": {"de": "Übernehmen", "en": "Apply"},
    "knowledge.empty_nodes": {
        "de": "Noch keine Knoten. Der erste Knoten kann ein Projekt sein.",
        "en": "No nodes yet. The first one can be a project.",
    },
    "knowledge.empty_relations": {
        "de": "Noch keine Verbindungen.",
        "en": "No relations yet.",
    },
    # --- Arbeitsflaeche ---
    "ui.saving": {"de": "Speichere…", "en": "Saving…"},
    "ui.error": {"de": "Das hat nicht funktioniert. Bitte Eingabe prüfen.", "en": "That did not work. Please check your input."},
    "ui.mutation_conflict": {"de": "Zwischenzeitlich geändert. Dein Entwurf bleibt erhalten und wurde nicht gespeichert. Lade den aktuellen Stand und vergleiche beide Fassungen.", "en": "Changed in the meantime. Your draft is retained and was not saved. Load the current version and compare both copies."},
    "ui.mutation_precondition": {"de": "Diese Ansicht ist veraltet. Dein Entwurf bleibt erhalten. Lade den aktuellen Stand vor dem Speichern.", "en": "This view is out of date. Your draft is retained. Load the current version before saving."},
    "ui.mutation_failed": {"de": "Änderung abgelehnt. Dein Entwurf bleibt erhalten. Bitte Eingabe prüfen.", "en": "Change rejected. Your draft is retained. Please check your input."},
    "ui.mutation_legacy_delete": {"de": "Alte dauerhafte Löschung gesperrt. trash.move verwenden; endgültiges Löschen erfordert den Vorschau- und Bestätigungsvertrag von trash.purge.", "en": "Legacy permanent deletion is disabled. Use trash.move; permanent deletion requires the preview and confirmation contract of trash.purge."},
    "ui.opened_instead": {
        "de": "Stattdessen ist ein Board mit Einträgen geöffnet. Gemerkter Thread:",
        "en": "A board with entries is open instead. Remembered thread:",
    },
    "ui.created": {"de": "Angelegt: {title}", "en": "Created: {title}"},
    "ui.note_saved": {"de": "Notiz gespeichert", "en": "Note saved"},
    "ui.whiteboard_saved": {"de": "Beitrag angehängt", "en": "Entry appended"},
    "ui.description_saved": {"de": "Beschreibung gespeichert", "en": "Description saved"},
    "ui.status_saved": {"de": "Status: {status}", "en": "Status: {status}"},
    "ui.snapshot_saved": {"de": "Snapshot {id}", "en": "Snapshot {id}"},
    "ui.renamed": {"de": "Umbenannt: {title}", "en": "Renamed: {title}"},
    "ui.file_added": {"de": "Datei: {path}", "en": "File: {path}"},
    "ui.file_removed": {"de": "Pfad entfernt", "en": "Path removed"},
    "ui.prompt_saved": {"de": "Prompt gespeichert", "en": "Prompt saved"},
    "ui.prompt_preview": {"de": "Prompt-Vorschau", "en": "Prompt preview"},
    "ui.archived": {"de": "Archiviert: {title}", "en": "Archived: {title}"},
    "ui.handoff_written": {"de": "Handoff geschrieben · nicht gesendet", "en": "Handoff written · not sent"},
    "ui.gnom_written": {"de": "Gnom-Paket geschrieben · nicht gestartet", "en": "Gnom packet written · not started"},
    "ui.grok_written": {"de": "Grok-Paket geschrieben · nicht gestartet", "en": "Grok packet written · not started"},
    "ui.snapshot_loaded": {"de": "Geladen: {id}", "en": "Loaded: {id}"},
    "ui.gate_closed": {"de": "Schranke geschlossen", "en": "Gate closed"},
    "ui.gate_opened": {"de": "Schranke geöffnet", "en": "Gate opened"},
    "migration.eyebrow": {"de": "Sichere Übernahme", "en": "Safe migration"},
    "migration.title": {"de": "Migrationszentrum", "en": "Migration center"},
    "migration.intro": {"de": "Prüfe ein Bundle, bevor etwas übernommen wird.", "en": "Review a bundle before anything is imported."},
    "migration.file": {"de": "Bundle-Datei", "en": "Bundle file"},
    "migration.dry_run": {"de": "Vorschau", "en": "Dry run"},
    "migration.select_hint": {"de": "Noch keine Datei ausgewählt.", "en": "No file selected yet."},
    "migration.confirm": {"de": "Import bestätigen", "en": "Confirm import"},
    "migration.run_dry_run": {"de": "Vorschau prüfen", "en": "Run preview"},
    "migration.recover": {"de": "Wiederherstellungs-Kopie erstellen", "en": "Create recovery copy"},
    "migration.conflicts": {"de": "Konflikte entscheiden", "en": "Resolve conflicts"},
    "migration.conflicts_hint": {
        "de": "Jeder Konflikt braucht deine ausdrückliche Entscheidung.",
        "en": "Each conflict requires your explicit decision.",
    },
    "browser.migration.choose_bundle": {"de": "Bitte eine .tdbundle-Datei auswählen.", "en": "Please choose a .tdbundle file."},
    "browser.migration.checking": {"de": "Prüfe Bundle…", "en": "Checking bundle…"},
    "browser.migration.blocked": {"de": "Prüfung blockiert: {blockers}", "en": "Preview blocked: {blockers}"},
    "browser.migration.ready": {"de": "Prüfung fertig · {hash}", "en": "Preview ready · {hash}"},
    "browser.migration.failed": {"de": "Prüfung nicht möglich: {reason}", "en": "Preview failed: {reason}"},
    "browser.migration.importing": {"de": "Importiere bestätigtes Bundle…", "en": "Importing confirmed bundle…"},
    "browser.migration.imported": {"de": "Import fertig · Batch {batch}", "en": "Import complete · batch {batch}"},
    "browser.migration.uncertain": {"de": "Ausgang unklar · sicher erneut prüfen: {batch}", "en": "Outcome uncertain · safely check again: {batch}"},
    "browser.migration.recovered": {"de": "Wiederherstellungs-Kopie erstellt: {path}", "en": "Recovery copy created: {path}"},
    "browser.migration.conflict": {
        "de": "Lokal und in Notion geändert: {title}",
        "en": "Changed locally and in Notion: {title}",
    },
    "browser.migration.keep_local": {"de": "Lokalen Stand behalten", "en": "Keep local version"},
    "browser.migration.take_source": {"de": "Notion-Stand übernehmen", "en": "Use Notion version"},
    "browser.migration.local_version": {"de": "ThreadDesk-Stand", "en": "ThreadDesk version"},
    "browser.migration.source_version": {"de": "Notion-Vorschlag", "en": "Notion proposal"},
    "browser.migration.field_title": {"de": "Titel", "en": "Title"},
    "browser.migration.field_status": {"de": "Status", "en": "Status"},
    "browser.migration.field_content": {"de": "Inhalt", "en": "Content"},
    "browser.migration.missing_target": {
        "de": "Der bisherige ThreadDesk-Eintrag fehlt.",
        "en": "The previous ThreadDesk entry is missing.",
    },
    "browser.migration.conflicts_left": {
        "de": "Noch {count} Konflikt(e) entscheiden.",
        "en": "Resolve {count} more conflict(s).",
    },
    "browser.migration.conflicts_resolved": {
        "de": "Alle Konflikte entschieden · {hash}",
        "en": "All conflicts resolved · {hash}",
    },
    # --- Browser-JavaScript ---
    "browser.copied": {"de": "Kopiert", "en": "Copied"},
    "browser.request_failed": {"de": "Anfrage fehlgeschlagen", "en": "Request failed"},
    "browser.mic_unavailable": {"de": "Dieser Browser hat keine Spracheingabe.", "en": "This browser has no speech input."},
    "browser.mic_insecure": {"de": "Mikrofon braucht einen sicheren Kontext.", "en": "The microphone needs a secure context."},
    "browser.mic_denied": {"de": "Mikrofon nicht erlaubt.", "en": "Microphone permission denied."},
    "browser.speech_error": {"de": "Spracheingabe: {error}", "en": "Speech input: {error}"},
    # --- Migration: Klartext und Fachsprache ---
    "import.title": {"de": "Daten übernehmen", "en": "Bring in data"},
    "import.title#expert": {"de": "Import", "en": "Import"},
    "import.preview": {"de": "Änderungen vorher ansehen", "en": "Preview changes first"},
    "import.preview#expert": {"de": "Dry-run und Diff", "en": "Dry run and diff"},
    "import.batch": {"de": "Übernahmevorgang", "en": "Import operation"},
    "import.batch#expert": {"de": "Import-Batch", "en": "Import batch"},
    "import.source_key": {"de": "Kennung aus der Quelle", "en": "ID from the source"},
    "import.source_key#expert": {"de": "Quellschlüssel", "en": "Source key"},
    "import.mapping": {"de": "Zuordnungsregel", "en": "Assignment rule"},
    "import.mapping#expert": {"de": "Mapping-Regel", "en": "Mapping rule"},
    # --- Dateien ---
    "files.title": {"de": "Dateien", "en": "Files"},
    "files.hint": {
        "de": "Nur Pfade merken. Kein Upload, kein Öffnen.",
        "en": "Paths only. No upload, no opening.",
    },
    "files.confirm_remove": {"de": "Pfad entfernen?", "en": "Remove path?"},
    "files.remove": {"de": "Weg", "en": "Remove"},
    "files.empty": {"de": "Keine Dateipfade.", "en": "No file paths."},
    "files.add": {"de": "Hinzufügen", "en": "Add"},
    "files.library_link": {"de": "Vollständige Dateien importieren", "en": "Import complete files"},
    "library.title": {"de": "Bibliothek importieren", "en": "Import a library"},
    "library.intro": {
        "de": "ThreadDesk liest einen Ordner, ausgewählte Dateien oder ein ZIP nur und speichert eigene Kopien. Die Originale bleiben an ihrem Ort.",
        "en": "ThreadDesk only reads a folder, selected files, or a ZIP, then stores its own copies. The originals stay where they are.",
    },
    "library.no_api": {
        "de": "ChatGPT stellt dieser App keine Bibliotheks-API bereit. Lege einen Export oder die Dateien selbst hier ab.",
        "en": "ChatGPT does not give this app a library API. Provide an export or the files themselves.",
    },
    "library.folder": {"de": "Ordner auf diesem Mac", "en": "Folder on this Mac"},
    "library.folder_submit": {"de": "Ordner importieren", "en": "Import folder"},
    "library.files": {"de": "Dateien auswählen", "en": "Choose files"},
    "library.files_submit": {"de": "Dateien importieren", "en": "Import files"},
    "library.package": {"de": "ZIP-Export entpacken", "en": "Unpack a ZIP export"},
    "library.package_submit": {"de": "ZIP importieren", "en": "Import ZIP"},
    "library.resume": {"de": "Unterbrochenen Import fortsetzen", "en": "Resume an interrupted import"},
    "library.stored": {"de": "Gespeichert", "en": "Stored"},
    "library.failed": {"de": "Fehlerhaft", "en": "Failed"},
    "library.pending": {"de": "Ausstehend", "en": "Pending"},
    "library.outstanding": {"de": "Noch nicht übernommen", "en": "Not imported yet"},
    "library.empty": {"de": "Noch keine Datei gespeichert.", "en": "No file stored yet."},
    "library.column_file": {"de": "Datei", "en": "File"},
    "library.column_format": {"de": "Art", "en": "Format"},
    "library.column_size": {"de": "Größe", "en": "Size"},
    "library.column_project": {"de": "Projekt", "en": "Project"},
    "library.column_integrity": {"de": "Integrität", "en": "Integrity"},
    "library.column_origin": {"de": "Herkunft", "en": "Origin"},
    "library.verified": {"de": "Prüfsumme stimmt", "en": "Checksum matches"},
    "library.integrity_failed": {"de": "Prüfsumme fehlt", "en": "Checksum missing"},
    "library.complete": {"de": "Dieser Stand ist vollständig.", "en": "This batch is complete."},
    "library.incomplete": {"de": "Es fehlen noch Dateien oder es gibt Fehler.", "en": "Some files are missing or failed."},
    "library.summary": {
        "de": "Neu {stored} · bekannt {duplicate} · Fehler {failed}",
        "en": "New {stored} · already stored {duplicate} · failed {failed}",
    },
    "library.open": {"de": "Öffnen", "en": "Open"},
    "library.thread_heading": {"de": "Übernommene Dateien", "en": "Imported files"},
    "library.error.source_missing": {"de": "Der Ordner ist nicht da.", "en": "That folder is not there."},
    "library.error.source_not_directory": {"de": "Das ist kein Ordner.", "en": "That is not a folder."},
    "library.error.source_too_broad": {"de": "Der ganze Benutzerordner oder das Laufwerk ist zu weit.", "en": "The whole home folder or drive is too broad."},
    "library.error.source_blocked": {"de": "Dieser Ort ist gesperrt.", "en": "That location is blocked."},
    "library.error.source_is_store": {"de": "Der ThreadDesk-Speicher wird nicht in sich selbst importiert.", "en": "The ThreadDesk store is not imported into itself."},
    "library.error.no_source": {"de": "Es gibt noch keinen Ordner zum Fortsetzen.", "en": "There is no folder to resume yet."},
    "library.error.unsafe_path": {"de": "Ein Pfad ist unsicher und wurde nicht übernommen.", "en": "An unsafe path was not imported."},
    "library.error.integrity": {"de": "Die gespeicherte Datei besteht die Prüfung nicht.", "en": "The stored file failed its check."},
    "library.error.zip_invalid": {"de": "Das ZIP lässt sich nicht lesen.", "en": "The ZIP cannot be read."},
    "library.error.zip_encrypted": {"de": "Verschlüsselte ZIP-Einträge werden nicht übernommen.", "en": "Encrypted ZIP entries are not imported."},
    "library.error.zip_too_many": {"de": "Das ZIP enthält zu viele Dateien.", "en": "The ZIP contains too many files."},
    "library.error.zip_too_large": {"de": "Das ZIP ist entpackt zu groß.", "en": "The unpacked ZIP is too large."},
    "library.error.file_too_large": {"de": "Eine Datei überschreitet die Größengrenze.", "en": "A file exceeds the size limit."},
    "library.error.too_many_files": {"de": "Es sind zu viele Dateien.", "en": "There are too many files."},
    "library.command": {"de": "Auftrag", "en": "Command"},
    "library.command_submit": {"de": "Ausführen", "en": "Run"},
    "library.speak": {"de": "Sprechen", "en": "Speak"},
    "library.speech_unavailable": {
        "de": "Dieser Browser hat keine Spracherkennung. Der Auftrag kann getippt werden.",
        "en": "This browser has no speech recognition. Type the command instead.",
    },
    "library.speech_insecure": {
        "de": "Spracherkennung braucht einen sicheren lokalen Kontext.",
        "en": "Speech recognition needs a secure local context.",
    },
    "library.speech_denied": {
        "de": "Das Mikrofon ist nicht freigegeben.",
        "en": "The microphone is not allowed.",
    },
    "library.speech_silent": {
        "de": "Es war nichts zu hören.",
        "en": "Nothing was heard.",
    },
    "library.command_help": {
        "de": "Beispiele: finde Plan · öffne note.md · ordne note.md zu 4AllPass",
        "en": "Examples: find plan · open note.md · organize note.md into 4AllPass",
    },
    "library.command_error.empty": {"de": "Der Auftrag ist leer.", "en": "The command is empty."},
    "library.command_error.not_found": {"de": "Keine passende Datei im Index.", "en": "No matching file in the index."},
    "library.command_error.thread_missing": {"de": "Dieser Thread ist nicht da.", "en": "That thread is not there."},
    "library.command_error.unknown_command": {
        "de": "Der Auftrag ist unbekannt. Erlaubt sind finde, öffne und ordne.",
        "en": "That command is unknown. find, open, and organize are allowed.",
    },
    "library.index_ready": {"de": "Index bereit · {documents}", "en": "Index ready · {documents}"},
    "library.index_missing": {"de": "Index fehlt noch.", "en": "The index is not built yet."},
    "library.index_failed": {"de": "Index unvollständig · {failed}", "en": "Index incomplete · {failed}"},
    "library.limits": {
        "de": "Grenze: {files} Dateien, {file_mib} MiB je Datei, {batch_gib} GiB je Lauf.",
        "en": "Limit: {files} files, {file_mib} MiB each, {batch_gib} GiB per run.",
    },
    # --- Gate ---
    # Im Klartext heisst das Ding auf Deutsch Schranke — sonst stuende in der
    # Ueberschrift "Gate" und im Satz darunter "Schranke".
    "gate.title": {"de": "Schranke", "en": "Gate"},
    "gate.title#expert": {"de": "Gate", "en": "Gate"},
    "gate.frozen": {"de": "zu", "en": "closed"},
    "gate.frozen#expert": {"de": "frozen", "en": "frozen"},
    "gate.open": {"de": "offen", "en": "open"},
    "gate.execute_today": {"de": "Heute losgeschickt", "en": "Sent off today"},
    "gate.execute_today#expert": {"de": "Execute heute", "en": "Execute today"},
    "gate.handoff_today": {"de": "Heute übergeben", "en": "Handed over today"},
    "gate.handoff_today#expert": {"de": "Handoff heute", "en": "Handoff today"},
    "gate.cooldown": {"de": "Wartezeit", "en": "Wait time"},
    "gate.cooldown#expert": {"de": "Cooldown", "en": "Cooldown"},
    "gate.confirm_freeze": {
        "de": "Schranke schließen? Dann schreibt ThreadDesk keine Übergabe-Dateien mehr.",
        "en": "Close the gate? ThreadDesk then writes no more handover files.",
    },
    "gate.confirm_freeze#expert": {
        "de": "Gate einfrieren? Execute- und Handoff-Pakete werden blockiert.",
        "en": "Freeze the gate? Execute and handoff packets will be blocked.",
    },
    "gate.thaw": {"de": "Öffnen", "en": "Open"},
    "gate.thaw#expert": {"de": "Auftauen", "en": "Thaw"},
    "gate.freeze": {"de": "Schließen", "en": "Close"},
    "gate.freeze#expert": {"de": "Einfrieren", "en": "Freeze"},
    "gate.hint": {
        "de": "Die Schranke verhindert nur, dass Dateien geschrieben werden. "
              "Sie startet nie etwas.",
        "en": "The gate only stops files from being written. It never starts "
              "anything.",
    },
    "gate.hint#expert": {
        "de": "Sperrt nur Pakete. Startet nichts.",
        "en": "Blocks packets only. Starts nothing.",
    },
    # --- Notizen ---
    "notes.title": {"de": "Notizen", "en": "Notes"},
    "notes.hint": {
        "de": "Mikrofon schreibt nur Text hierher. Startet Grok nicht.",
        "en": "The microphone only writes text here. It does not start Grok.",
    },
    "notes.placeholder": {
        "de": "Kontext, Stand, nächster Schritt",
        "en": "Context, state, next step",
    },
    "notes.append": {
        "de": "Anhängen statt ersetzen",
        "en": "Append instead of replacing",
    },
    "notes.shortcut_hint": {
        "de": "Strg+Enter speichert · m = Mikrofon",
        "en": "Ctrl+Enter saves · m = microphone",
    },
    "notes.mic": {"de": "Mikrofon", "en": "Microphone"},
    "notes.mic_stop": {"de": "Stopp", "en": "Stop"},
    "notes.save": {"de": "Notiz speichern", "en": "Save note"},
    'board.boards': {"de": 'Whiteboard-Übersicht', "en": 'Whiteboards'},
    'board.shared_thread': {"de": 'Ein Whiteboard gehört zu einem Thread. Name, Archiv und Papierkorb gelten gemeinsam.', "en": 'A whiteboard belongs to one thread. Name, archive and trash apply to both.'},
    'board.create': {"de": 'Whiteboard erstellen', "en": 'Create whiteboard'},
    'board.open': {"de": 'Whiteboard öffnen', "en": 'Open whiteboard'},
    'board.close': {"de": 'Whiteboard schließen', "en": 'Close whiteboard'},
    'board.unarchive': {"de": 'Aus Archiv wiederherstellen', "en": 'Restore from archive'},
    'board.state.open': {"de": 'Whiteboard offen', "en": 'Whiteboard open'},
    'board.state.closed': {"de": 'Whiteboard geschlossen', "en": 'Whiteboard closed'},
    'board.state.archived': {"de": 'Whiteboard archiviert', "en": 'Whiteboard archived'},
    'board.edit': {"de": 'Beitrag bearbeiten', "en": 'Edit contribution'},
    'board.corrected': {"de": 'Bearbeitet – ursprünglichen Beitrag anzeigen', "en": 'Edited — show original contribution'},
    "whiteboard.sync_conflicts": {"de": "Offene Sync-Konflikte", "en": "Unresolved sync conflicts"},
    "whiteboard.work_refs": {"de": "KiraBridge-Referenzen", "en": "KiraBridge references"},
    "whiteboard.stand": {"de": "Aktueller Stand", "en": "Current state"},
    "whiteboard.status": {"de": "Status", "en": "State"},
    "whiteboard.open_task": {"de": "Offene Aufgabe", "en": "Open task"},
    "whiteboard.actor": {"de": "Wer", "en": "Who"},
    "whiteboard.last": {"de": "Letzter Stand", "en": "Latest update"},
    "whiteboard.next": {"de": "Nächster Schritt", "en": "Next step"},
    "whiteboard.none": {"de": "keiner", "en": "none"},
    "head.title": {"de": "Arbeitsstand", "en": "Working state"},
    "head.applies": {"de": "Was gilt", "en": "What applies"},
    "head.done": {"de": "Nachweislich erledigt", "en": "Verifiably done"},
    "head.result": {"de": "Letzter Ergebnisbeleg", "en": "Latest result evidence"},
    "head.next": {"de": "Nächster offener Schritt", "en": "Next open step"},
    "head.confirmed": {"de": "Zuletzt bestätigt", "en": "Last confirmed"},
    "head.unconfirmed": {"de": "nie bestätigt", "en": "never confirmed"},
    "head.newest": {"de": "Neuester Eintrag", "en": "Newest entry"},
    "head.state.missing": {"de": "Kein Nachweis vorhanden", "en": "No evidence on record"},
    "head.state.ambiguous": {"de": "Gültige Grundlage nicht eindeutig belegt: {count} Beschlüsse ohne ausdrückliche Ersetzung", "en": "Valid basis not clearly evidenced: {count} decisions without explicit replacement"},
    "head.state.replaced": {"de": "Ausdrücklich ersetzt, keine gültige Grundlage belegt", "en": "Explicitly replaced, no valid basis on record"},
    "head.state.contradicted_problem": {"de": "Nicht als erledigt belegt: danach wurde ein Problem gemeldet", "en": "Not evidenced as done: a problem was reported afterwards"},
    "head.state.contradicted_status": {"de": "Nicht als erledigt belegt: Status des Ergebnisses ist nicht abgeschlossen", "en": "Not evidenced as done: the result's status is not finished"},
    "head.state.changed": {"de": "Seitdem geändert · neuere Einträge: {count} (nur Hinweis auf jüngere Aktivität)", "en": "Changed since · newer entries: {count} (hint of newer activity only)"},
    "head.state.unverified": {"de": "Verweis nicht eindeutig auflösbar, Gültigkeit unbestätigt: {count}", "en": "Reference not unambiguously resolvable, validity unconfirmed: {count}"},
    "whiteboard.title": {"de": "Verlauf", "en": "History"},
    "whiteboard.empty": {"de": "Noch kein Beitrag.", "en": "No entries yet."},
    "whiteboard.actor.human": {"de": "Mensch", "en": "Human"},
    "whiteboard.ai_mark": {"de": "KI", "en": "AI"},
    "whiteboard.entry_label": {"de": "Art", "en": "Kind"},
    "whiteboard.placeholder": {"de": "Was ist neu?", "en": "What is new?"},
    "whiteboard.next_placeholder": {
        "de": "Nächster Schritt, falls bekannt",
        "en": "Next step, if known",
    },
    "whiteboard.append": {"de": "Anhängen", "en": "Append"},
    "whiteboard.entry.note": {"de": "Notiz", "en": "Note"},
    "whiteboard.entry.task": {"de": "Aufgabe", "en": "Task"},
    "whiteboard.entry.claimed": {"de": "Übernommen", "en": "Claimed"},
    "whiteboard.entry.progress": {"de": "Fortschritt", "en": "Progress"},
    "whiteboard.entry.result": {"de": "Ergebnis", "en": "Result"},
    "whiteboard.entry.decision": {"de": "Entscheidung", "en": "Decision"},
    "whiteboard.entry.problem": {"de": "Problem", "en": "Issue"},
    "whiteboard.entry.question": {"de": "Frage", "en": "Question"},
    "whiteboard.entry.system": {"de": "Hinweis", "en": "Notice"},
    # --- Paket ---
    "packet.title": {"de": "Übergabe", "en": "Handover"},
    "packet.title#expert": {"de": "Paket", "en": "Packet"},
    "packet.hint": {
        "de": "Legt eine Datei an, die du einem Werkzeug weitergeben kannst. "
              "ThreadDesk startet nichts davon selbst.",
        "en": "Creates a file you can hand to another tool. ThreadDesk starts "
              "none of them itself.",
    },
    "packet.hint#expert": {
        "de": "Schreibt Dateien. Startet Grok und gnom-hub-v1 nicht.",
        "en": "Writes files. Does not start Grok or gnom-hub-v1.",
    },
    "packet.write_handoff": {
        "de": "Übergabe-Datei schreiben", "en": "Write handover file",
    },
    "packet.write_handoff#expert": {
        "de": "Handoff schreiben", "en": "Write handoff",
    },
    "packet.gnom": {"de": "Gnom-Brainstorm", "en": "Gnom brainstorm"},
    "packet.grok": {"de": "Grok-Brainstorm", "en": "Grok brainstorm"},
    "packet.not_executed": {"de": "nicht ausgeführt", "en": "not executed"},
    "packet.copy_command": {"de": "Befehl kopieren", "en": "Copy command"},
    "packet.copy_prompt": {"de": "Prompt kopieren", "en": "Copy prompt"},
    # --- Prompt ---
    "prompt.title": {"de": "Prompt", "en": "Prompt"},
    "prompt.hint": {
        "de": "Der fertige Text zum Kopieren. ThreadDesk schickt ihn nirgendwo hin.",
        "en": "The finished text, ready to copy. ThreadDesk sends it nowhere.",
    },
    "prompt.hint#expert": {
        "de": "Nur Vorschau. Startet Grok und Gnom nicht.",
        "en": "Preview only. Does not start Grok or Gnom.",
    },
    "prompt.target": {"de": "Ziel", "en": "Target"},
    "prompt.variant": {"de": "Variante", "en": "Variant"},
    "prompt.save_in_thread": {"de": "Im Thread speichern", "en": "Save in thread"},
    "prompt.preview": {"de": "Vorschau", "en": "Preview"},
    "prompt.copy": {"de": "Prompt kopieren", "en": "Copy prompt"},
    "prompt.saved": {"de": "Gespeichert:", "en": "Saved:"},
    # --- Snapshots ---
    "snapshots.title": {"de": "Zwischenstände", "en": "Saved states"},
    "snapshots.title#expert": {"de": "Snapshots", "en": "Snapshots"},
    "snapshots.hint": {
        "de": "Friert die Notizen von jetzt ein. Du kannst sie später "
              "zurückholen.",
        "en": "Freezes the notes as they are now. You can bring them back later.",
    },
    "snapshots.hint#expert": {
        "de": "Legt eine Kopie der Notizen ab, ladbar per Snapshot-ID.",
        "en": "Stores a copy of the notes, loadable by snapshot id.",
    },
    "snapshots.current": {"de": "Aktuell:", "en": "Current:"},
    "snapshots.none": {"de": "keiner", "en": "none"},
    "snapshots.label_placeholder": {"de": "Label (optional)", "en": "Label (optional)"},
    "snapshots.save": {"de": "Speichern", "en": "Save"},
    "snapshots.unnamed": {"de": "(ohne Label)", "en": "(unnamed)"},
    "snapshots.confirm_restore": {
        "de": "Zwischenstand zurückholen? Was jetzt in den Notizen steht, "
              "geht dabei verloren.",
        "en": "Bring this state back? Whatever is in the notes now will be lost.",
    },
    "snapshots.confirm_restore#expert": {
        "de": "Snapshot laden? Aktuelle Notizen werden überschrieben.",
        "en": "Load snapshot? Current notes will be overwritten.",
    },
    "snapshots.load": {"de": "Laden", "en": "Load"},
    # --- Aktiver Thread ---
    "detail.active_thread": {"de": "Aktiver Thread", "en": "Active thread"},
    "detail.family_collections": {"de": "KiraBridge-Sammlungen", "en": "KiraBridge collections"},
    "ui.family_mark_saved": {"de": "KiraBridge-Markierung gespeichert.", "en": "KiraBridge mark saved."},
    "detail.rename": {"de": "Umbenennen", "en": "Rename"},
    "detail.ok": {"de": "OK", "en": "OK"},
    "detail.confirm_archive": {
        "de": "Thread archivieren? Er verschwindet aus der Liste.",
        "en": "Archive thread? It disappears from the list.",
    },
    "detail.archive": {"de": "Archivieren", "en": "Archive"},
    "detail.status": {"de": "Status", "en": "Status"},
    "detail.description": {"de": "Beschreibung", "en": "Description"},
    "detail.description_placeholder": {"de": "Worum geht es?", "en": "What is it about?"},
    "detail.save": {"de": "Speichern", "en": "Save"},
    "detail.no_thread": {"de": "Kein aktiver Thread", "en": "No active thread"},
    "detail.pick": {"de": "Wähle links einen Thread", "en": "Pick a thread on the left"},
    "detail.or_new": {
        "de": "Oder lege einen mit Neu an. Taste n.",
        "en": "Or create one with New. Key n.",
    },
    # --- Threadliste ---
    "list.title": {"de": "Threads", "en": "Threads"},
    "list.new": {"de": "Neu", "en": "New"},
    "list.title_label": {"de": "Titel", "en": "Title"},
    "list.new_thread_placeholder": {"de": "Neuer Thread", "en": "New thread"},
    "list.description": {"de": "Beschreibung", "en": "Description"},
    "list.create": {"de": "Anlegen", "en": "Create"},
    "list.empty": {
        "de": "Keine Threads. Lege oben einen an.",
        "en": "No threads. Create one above.",
    },
    # --- Knotenarten (Auswahlmenues) ---
    "kind.whiteboard": {"de": "Whiteboard", "en": "Whiteboard"},
    "kind.project": {
        "de": "Projekt",
        "en": "Project",
    },
    "kind.decision": {
        "de": "Entscheidung",
        "en": "Decision",
    },
    "kind.task": {
        "de": "Aufgabe",
        "en": "Task",
    },
    "kind.result": {
        "de": "Ergebnis",
        "en": "Result",
    },
    "kind.person": {
        "de": "Person",
        "en": "Person",
    },
    "kind.agent": {
        "de": "Agent",
        "en": "Agent",
    },
    "kind.document": {
        "de": "Dokument",
        "en": "Document",
    },
    "kind.tool": {
        "de": "Werkzeug",
        "en": "Tool",
    },
    "kind.source": {
        "de": "Quelle",
        "en": "Source",
    },
    "kind.workflow": {
        "de": "Ablauf",
        "en": "Workflow",
    },
    # --- Knotenzustände (Auswahlmenues) ---
    "status.idea": {
        "de": "Idee",
        "en": "Idea",
    },
    "status.candidate": {
        "de": "Kandidat",
        "en": "Candidate",
    },
    "status.proposed": {
        "de": "Vorgeschlagen",
        "en": "Proposed",
    },
    "status.confirmed": {
        "de": "Bestätigt",
        "en": "Confirmed",
    },
    "status.active": {
        "de": "Aktiv",
        "en": "Active",
    },
    "status.ready": {
        "de": "Bereit",
        "en": "Ready",
    },
    "status.assigned": {
        "de": "Zugewiesen",
        "en": "Assigned",
    },
    "status.in_progress": {
        "de": "In Arbeit",
        "en": "In progress",
    },
    "status.waiting": {
        "de": "Wartet",
        "en": "Waiting",
    },
    "status.blocked": {
        "de": "Blockiert",
        "en": "Blocked",
    },
    "status.delivered": {
        "de": "Geliefert",
        "en": "Delivered",
    },
    "status.review": {
        "de": "Prüfung",
        "en": "Review",
    },
    "status.unverified": {
        "de": "Ungeprüft",
        "en": "Unverified",
    },
    "status.verified": {
        "de": "Geprüft",
        "en": "Verified",
    },
    "status.accepted": {
        "de": "Angenommen",
        "en": "Accepted",
    },
    "status.rejected": {
        "de": "Abgelehnt",
        "en": "Rejected",
    },
    "status.rework": {
        "de": "Nacharbeit",
        "en": "Rework",
    },
    "status.superseded": {
        "de": "Ersetzt",
        "en": "Superseded",
    },
    "status.done": {
        "de": "Fertig",
        "en": "Done",
    },
    "status.paused": {
        "de": "Pausiert",
        "en": "Paused",
    },
    "status.archived": {
        "de": "Archiviert",
        "en": "Archived",
    },
    # --- Beziehungsarten (Auswahlmenues) ---
    "relation.contains": {
        "de": "enthält",
        "en": "contains",
    },
    "relation.depends_on": {
        "de": "hängt ab von",
        "en": "depends on",
    },
    "relation.assigned_to": {
        "de": "zugewiesen an",
        "en": "assigned to",
    },
    "relation.produced": {
        "de": "erzeugte",
        "en": "produced",
    },
    "relation.supports": {
        "de": "stützt",
        "en": "supports",
    },
    "relation.references": {
        "de": "verweist auf",
        "en": "references",
    },
    "relation.blocks": {
        "de": "blockiert",
        "en": "blocks",
    },
    "relation.follows": {
        "de": "folgt auf",
        "en": "follows",
    },
    "relation.related_to": {
        "de": "verwandt mit",
        "en": "related to",
    },
    # --- Prompt-Ziele (Auswahlmenues) ---
    "prompt.target.gnom": {
        "de": "Gnom-Hub-V1",
        "en": "Gnom-Hub-V1",
    },
    "prompt.target.grok": {
        "de": "Grok",
        "en": "Grok",
    },
    "prompt.target.generic": {
        "de": "Allgemein",
        "en": "Generic",
    },
    # --- Prompt-Varianten (Auswahlmenues) ---
    "prompt.variant.detailed": {
        "de": "Ausführlich",
        "en": "Detailed",
    },
    "prompt.variant.short": {
        "de": "Kurz",
        "en": "Short",
    },
    "prompt.variant.steps": {
        "de": "Schritte",
        "en": "Steps",
    },
    "prompt.variant.agent": {
        "de": "Agent",
        "en": "Agent",
    },
    # --- Kommandozeile: Ausgaben ---
    "cli.description": {
        "de": "ThreadDesk — Kontext halten, nichts ausführen.",
        "en": "ThreadDesk — keep context, execute nothing.",
    },
    "cli.error": {"de": "fehler: {message}", "en": "error: {message}"},
    "cli.field.description": {"de": "beschreibung: {value}", "en": "description: {value}"},
    "cli.field.status": {
        "de": "status: {status}  snap: {snapshot}",
        "en": "status: {status}  snap: {snapshot}",
    },
    "cli.section.files": {"de": "--- dateien ---", "en": "--- files ---"},
    "cli.section.notes": {"de": "--- notizen ---", "en": "--- notes ---"},
    "cli.notes.empty": {"de": "(leer)", "en": "(empty)"},
    "cli.thread.created": {
        "de": "angelegt und aktiv: {id}  {title}",
        "en": "created and active: {id}  {title}",
    },
    "cli.thread.none": {"de": "keine threads", "en": "no threads"},
    "cli.thread.active": {"de": "aktiv: {id}  {title}", "en": "active: {id}  {title}"},
    "cli.thread.no_active": {"de": "kein aktiver thread", "en": "no active thread"},
    "cli.thread.renamed": {
        "de": "umbenannt: {id}  {title}",
        "en": "renamed: {id}  {title}",
    },
    "cli.thread.archived": {"de": "archiviert: {id}", "en": "archived: {id}"},
    "cli.thread.unarchived": {
        "de": "wieder offen (paused): {id}",
        "en": "reopened (paused): {id}",
    },
    "cli.thread.deleted": {"de": "gelöscht: {id}", "en": "deleted: {id}"},
    "cli.thread.delete_guard": {
        "de": "löschen nur mit --yes (vorher td archive)",
        "en": "delete requires --yes (run td archive first)",
    },
    "cli.note.saved": {"de": "notiz gesetzt: {id}", "en": "note saved: {id}"},
    "cli.description.saved": {
        "de": "beschreibung gesetzt: {id}",
        "en": "description saved: {id}",
    },
    "cli.status.saved": {"de": "status {status}: {id}", "en": "status {status}: {id}"},
    "cli.files.none": {"de": "keine dateien", "en": "no files"},
    "cli.files.added": {"de": "datei: {path}  ({id})", "en": "file: {path}  ({id})"},
    "cli.files.removed": {
        "de": "entfernt: {path}  ({id})",
        "en": "removed: {path}  ({id})",
    },
    "cli.snap.saved": {
        "de": "zwischenstand gespeichert: {id}  {label}",
        "en": "state saved: {id}  {label}",
    },
    "cli.snap.saved#expert": {
        "de": "snapshot: {id}  {label}", "en": "snapshot: {id}  {label}",
    },
    "cli.snap.no_label": {"de": "(ohne name)", "en": "(no name)"},
    "cli.snap.no_label#expert": {"de": "(ohne label)", "en": "(no label)"},
    "cli.snap.none": {
        "de": "keine zwischenstände", "en": "no saved states",
    },
    "cli.snap.none#expert": {"de": "keine snapshots", "en": "no snapshots"},
    "cli.snap.restored": {
        "de": "zurückgeholt: {id}  stand={snapshot}",
        "en": "brought back: {id}  state={snapshot}",
    },
    "cli.snap.restored#expert": {
        "de": "wiederhergestellt: {id}  snap={snapshot}",
        "en": "restored: {id}  snap={snapshot}",
    },
    "cli.prompt.none": {
        "de": "kein text im thread gespeichert",
        "en": "no text stored in the thread",
    },
    "cli.prompt.none#expert": {
        "de": "keine gespeicherten prompts",
        "en": "no stored prompts",
    },
    "cli.prompt.stored": {
        "de": "--- im thread gespeichert ---",
        "en": "--- stored in thread ---",
    },
    "cli.packet.grok": {
        "de": "datei geschrieben: {path}  (grok wurde nicht gestartet)",
        "en": "file written: {path}  (grok was not started)",
    },
    "cli.packet.grok#expert": {
        "de": "paket: {path}  (grok nicht gestartet)",
        "en": "packet: {path}  (grok not started)",
    },
    "cli.packet.gnom": {
        "de": "datei geschrieben: {path}  (gnom wurde nicht gestartet, "
              "nichts gesendet)",
        "en": "file written: {path}  (gnom was not started, nothing sent)",
    },
    "cli.packet.gnom#expert": {
        "de": "paket: {path}  (gnom nicht gestartet, nichts gesendet)",
        "en": "packet: {path}  (gnom not started, nothing sent)",
    },
    "cli.gate.frozen": {
        "de": "geschlossen: {frozen}  tag: {day}",
        "en": "closed: {frozen}  day: {day}",
    },
    "cli.gate.frozen#expert": {
        "de": "frozen: {frozen}  tag: {day}",
        "en": "frozen: {frozen}  day: {day}",
    },
    "cli.gate.yes": {"de": "ja", "en": "yes"},
    "cli.gate.no": {"de": "nein", "en": "no"},
    "cli.gate.execute_today": {
        "de": "heute losgeschickt: {used}/{limit}  pro thread: {per_thread}",
        "en": "sent off today: {used}/{limit}  per thread: {per_thread}",
    },
    "cli.gate.execute_today#expert": {
        "de": "execute heute: {used}/{limit}  pro thread: {per_thread}",
        "en": "execute today: {used}/{limit}  per thread: {per_thread}",
    },
    "cli.gate.handoff_today": {
        "de": "heute übergeben: {used}/{limit}  pro thread: {per_thread}",
        "en": "handed over today: {used}/{limit}  per thread: {per_thread}",
    },
    "cli.gate.handoff_today#expert": {
        "de": "handoff heute: {used}/{limit}  pro thread: {per_thread}",
        "en": "handoff today: {used}/{limit}  per thread: {per_thread}",
    },
    "cli.gate.cooldown": {
        "de": "wartezeit: {seconds}s", "en": "wait time: {seconds}s",
    },
    "cli.gate.cooldown#expert": {
        "de": "cooldown: {seconds}s", "en": "cooldown: {seconds}s",
    },
    "cli.gate.last": {
        "de": "zuletzt: {action}  {thread}  {at}",
        "en": "last: {action}  {thread}  {at}",
    },
    "cli.gate.allow": {"de": "ok  {action}", "en": "ok  {action}"},
    "cli.gate.block": {
        "de": "gestoppt  {action}", "en": "stopped  {action}",
    },
    "cli.gate.block#expert": {
        "de": "block  {action}", "en": "block  {action}",
    },
    "cli.gate.remaining": {
        "de": "übrig  thread={thread}  tag={day}",
        "en": "left  thread={thread}  day={day}",
    },
    "cli.gate.remaining#expert": {
        "de": "rest thread={thread}  tag={day}",
        "en": "remaining thread={thread}  day={day}",
    },
    "cli.dash.html": {"de": "html: {path}", "en": "html: {path}"},
    "cli.dash.opened": {
        "de": "browser geöffnet (keine Agenten)",
        "en": "browser opened (no agents)",
    },
    "cli.serve.missing": {
        "de": "fehlende Abhängigkeit: pip install -e \".[ui]\"",
        "en": "missing dependency: pip install -e \".[ui]\"",
    },
    "cli.serve.running": {
        "de": "ThreadDesk UI  http://{host}:{port}  (führt nichts aus)",
        "en": "ThreadDesk UI  http://{host}:{port}  (executes nothing)",
    },
    # --- Kommandozeile: Hilfetexte ---
    "cli.help.lang": {
        "de": "Ausgabesprache: de oder en",
        "en": "Output language: de or en",
    },
    "cli.help.mode": {
        "de": "Sprachebene: plain (Klartext, Standard) oder expert (Fachsprache)",
        "en": "Wording: plain (default) or expert (technical terms)",
    },
    "cli.help.new": {
        "de": "Thread anlegen und aktivieren",
        "en": "Create and activate a thread",
    },
    "cli.help.list": {"de": "Threads listen", "en": "List threads"},
    "cli.help.include_archived": {
        "de": "inkl. archivierte",
        "en": "include archived",
    },
    "cli.help.switch": {
        "de": "Thread aktivieren (id, Nummer oder Titel)",
        "en": "Activate a thread (id, number or title)",
    },
    "cli.help.switch_id": {
        "de": "ohne Argument: Liste",
        "en": "without argument: list",
    },
    "cli.help.current": {
        "de": "Aktiven Thread inkl. Kontext zeigen",
        "en": "Show the active thread and its context",
    },
    "cli.help.note": {
        "de": "Notiz setzen (überschreibt, außer -a)",
        "en": "Set the note (overwrites unless -a)",
    },
    "cli.help.describe": {"de": "Beschreibung setzen", "en": "Set the description"},
    "cli.help.status": {
        "de": "idea | active | paused | done",
        "en": "idea | active | paused | done",
    },
    "cli.help.files": {
        "de": "Dateipfade im Kontext (kein Inhalt)",
        "en": "File paths in the context (no content)",
    },
    "cli.help.rename": {"de": "Thread umbenennen", "en": "Rename a thread"},
    "cli.help.archive": {"de": "Thread archivieren", "en": "Archive a thread"},
    "cli.help.unarchive": {
        "de": "Archiv holen (wird paused)",
        "en": "Bring back from archive (becomes paused)",
    },
    "cli.help.delete": {
        "de": "Archivierten Thread löschen",
        "en": "Delete an archived thread",
    },
    "cli.help.snap": {"de": "Zwischenstände", "en": "Saved states"},
    "cli.help.snap#expert": {"de": "Snapshots", "en": "Snapshots"},
    "cli.help.snap_save": {
        "de": "Notizen von jetzt festhalten", "en": "Keep the notes as they are now",
    },
    "cli.help.snap_save#expert": {
        "de": "Snapshot speichern", "en": "Save a snapshot",
    },
    "cli.help.snap_list": {
        "de": "Zwischenstände listen", "en": "List saved states",
    },
    "cli.help.snap_list#expert": {
        "de": "Snapshots listen", "en": "List snapshots",
    },
    "cli.help.snap_load": {
        "de": "Zwischenstand zurückholen (überschreibt die Notizen)",
        "en": "Bring a saved state back (overwrites the notes)",
    },
    "cli.help.snap_load#expert": {
        "de": "Snapshot laden", "en": "Load a snapshot",
    },
    "cli.help.prompt": {
        "de": "Text zum Kopieren aus dem Thread bauen (schickt ihn nirgendwo hin)",
        "en": "Build text to copy from the thread (sends it nowhere)",
    },
    "cli.help.prompt#expert": {
        "de": "Prompt aus Thread-Kontext bauen (führt nichts aus)",
        "en": "Build a prompt from the thread context (executes nothing)",
    },
    "cli.help.prompt_save": {"de": "im Thread speichern", "en": "store in the thread"},
    "cli.help.handoff": {
        "de": "Übergabe-Datei für Gnom-Hub schreiben (startet nichts)",
        "en": "Write a handover file for Gnom-Hub (starts nothing)",
    },
    "cli.help.inbox": {
        "de": "Lokale Rückgaben prüfen und bewusst entscheiden",
        "en": "Review local returns and decide explicitly",
    },
    "cli.help.gnom_job": {
        "de": "Lokale Gnom-Jobs binden und Rückmeldungen prüfen",
        "en": "Bind local Gnom jobs and validate callbacks",
    },
    "cli.help.module": {
        "de": "Module installieren, freigeben und verwalten",
        "en": "Install, approve and manage modules",
    },
    "cli.help.workshop": {"de": "Workshop-Modul", "en": "Workshop module"},
    "cli.module.unknown": {
        "de": "Unbekanntes Modul: {id}",
        "en": "Unknown module: {id}",
    },
    "cli.help.handoff#expert": {
        "de": "Lokales Handoff-JSON für Gnom-Hub (startet nichts)",
        "en": "Local handoff JSON for Gnom-Hub (starts nothing)",
    },
    "cli.help.mcp": {
        "de": "MCP-Server auf stdin/stdout (nur Thread-Daten)",
        "en": "MCP server on stdin/stdout (thread data only)",
    },
    "cli.help.grok": {
        "de": "Grok-Build-Paket schreiben (startet Grok nicht)",
        "en": "Write a Grok build packet (does not start Grok)",
    },
    "cli.help.grok_execute": {
        "de": "Execute-Paket, immer noch kein Start",
        "en": "Execute packet, still no start",
    },
    "cli.help.gnom": {
        "de": "gnom-hub-v1-Paket schreiben (startet und sendet nichts)",
        "en": "Write a gnom-hub-v1 packet (starts nothing, sends nothing)",
    },
    "cli.help.gnom_execute": {
        "de": "chat + /api/execute, immer noch kein POST",
        "en": "chat + /api/execute, still no POST",
    },
    "cli.help.gate": {
        "de": "Schranke: begrenzt Schleifen und Tagesmenge (startet kein Tollgate)",
        "en": "Gate: limits loops and the daily amount (does not start Tollgate)",
    },
    "cli.help.gate#expert": {
        "de": "Lokaler Loop-/Tages-Schutz (kein Tollgate-Start)",
        "en": "Local loop and daily guard (does not start Tollgate)",
    },
    "cli.help.dash": {
        "de": "Nur-Lese-Tafel (HTML + Terminal, kein Server)",
        "en": "Read-only board (HTML + terminal, no server)",
    },
    "cli.help.dash_open": {"de": "HTML lokal öffnen", "en": "Open the HTML locally"},
    "cli.help.graph": {
        "de": "Wissen anzeigen oder als JSON/Markdown/CSV/XLSX exportieren",
        "en": "Show knowledge or export it as JSON/Markdown/CSV/XLSX",
    },
    "cli.help.authority": {
        "de": "Authority-Events importieren (kein Wissen-SQLite)",
        "en": "Import authority events (not the knowledge SQLite)",
    },
    "cli.help.authority_import": {
        "de": "JSON/JSONL-Envelope einlesen und Graph-Snapshot schreiben",
        "en": "Read a JSON/JSONL envelope and write a graph snapshot",
    },
    "cli.graph.binary_output": {
        "de": "{format} braucht einen Dateinamen, zum Beispiel --output wissen.{extension}",
        "en": "{format} needs a file name, for example --output knowledge.{extension}",
    },
    "cli.help.whiteboard": {
        "de": "Whiteboard-Eintrag entfernen",
        "en": "Remove a whiteboard entry",
    },
    "cli.help.whiteboard_remove": {
        "de": "Ein Eintrag wird gelöscht, ohne Archiv",
        "en": "Delete one entry, with no archive",
    },
    "cli.help.serve": {
        "de": "Lokale UI auf localhost (führt nichts aus)",
        "en": "Local UI on localhost (executes nothing)",
    },
    "cli.help.serve_open": {"de": "Browser öffnen", "en": "Open the browser"},
}


CATALOG.update(FILE_STRINGS)
CATALOG.update(GRAPH_STRINGS)
CATALOG.update(TRASH_STRINGS)
CATALOG.update(PROJECT_MEMORY_STRINGS)


def normalise(language: str | None) -> str:
    """Gibt immer eine unterstuetzte Sprache zurueck."""
    if not language:
        return DEFAULT_LANGUAGE
    code = language.strip().lower().replace("_", "-").split("-", 1)[0]
    return code if code in LANGUAGES else DEFAULT_LANGUAGE


def from_accept_header(header: str | None) -> str:
    """Liest die erste unterstuetzte Sprache aus einem Accept-Language-Kopf."""
    if not header:
        return DEFAULT_LANGUAGE
    for chunk in header.split(","):
        code = chunk.split(";", 1)[0].strip().lower().replace("_", "-")
        base = code.split("-", 1)[0]
        if base in LANGUAGES:
            return base
    return DEFAULT_LANGUAGE


# Reihenfolge fuer die Kommandozeile: unsere eigene Variable schlaegt die
# Locale des Systems. "C" und "POSIX" heissen "keine Vorliebe" und werden
# uebersprungen, sonst wuerde jede Server-Shell stumm auf Deutsch landen.
ENVIRONMENT_VARIABLES = ("THREADDESK_LANG", "LC_ALL", "LC_MESSAGES", "LANG")
NEUTRAL_LOCALES = {"c", "posix", ""}


# Eigene Variable fuer die Sprachebene. Es gibt keine Locale dafuer, also
# gibt es auch nichts vom System zu erben.
REGISTER_VARIABLE = "THREADDESK_MODE"


def register_from_environment(env: dict[str, str] | None = None) -> str:
    """Liest die Sprachebene aus der Umgebung. Ohne Angabe: Klartext."""
    import os

    source = os.environ if env is None else env
    return normalise_register(source.get(REGISTER_VARIABLE))


def from_environment(env: dict[str, str] | None = None) -> str:
    """Liest die Sprache aus den ueblichen Locale-Variablen."""
    import os

    source = os.environ if env is None else env
    for name in ENVIRONMENT_VARIABLES:
        raw = (source.get(name) or "").strip()
        code = raw.split(".", 1)[0].split("@", 1)[0]
        if code.lower() in NEUTRAL_LOCALES:
            continue
        return normalise(code)
    return DEFAULT_LANGUAGE


def normalise_register(register: str | None) -> str:
    """Gibt immer eine unterstuetzte Sprachebene zurueck."""
    if not register:
        return DEFAULT_REGISTER
    value = register.strip().lower()
    return value if value in REGISTERS else DEFAULT_REGISTER


def _entry(key: str, register: str) -> dict[str, str] | None:
    """Der Eintrag fuer diesen Schluessel auf dieser Ebene.

    Auf der Fachebene zaehlt die Variante `<schluessel>.expert`, wenn es sie
    gibt. Gibt es sie nicht, bleibt der Klartext stehen — die meisten Texte
    brauchen keine zweite Fassung, und einen erfundenen Fachbegriff
    hinzuschreiben waere schlechter als der klare Satz.
    """
    if normalise_register(register) == EXPERT:
        variant = CATALOG.get(key + EXPERT_SUFFIX)
        if variant is not None:
            return variant
    return CATALOG.get(key)


def translate(key: str, language: str = DEFAULT_LANGUAGE,
              register: str = DEFAULT_REGISTER, **values: object) -> str:
    """Uebersetzt einen Schluessel.

    Ein unbekannter Schluessel gibt den Schluessel selbst zurueck, damit die
    Oberflaeche nicht zerbricht — der Test faengt ihn vorher ab.
    """
    entry = _entry(key, register)
    if entry is None:
        return key
    text = entry.get(normalise(language)) or entry[DEFAULT_LANGUAGE]
    return text.format(**values) if values else text


def catalog_for(language: str, register: str = DEFAULT_REGISTER) -> dict[str, str]:
    """Der ganze Katalog in einer Sprache — fuer die Kartenlogik im Browser.

    Die `.expert`-Varianten tauchen nicht als eigene Schluessel auf; sie sind
    bereits eingesetzt, wo die Fachebene gewaehlt ist.
    """
    code = normalise(language)
    keys = (key for key in CATALOG if not key.endswith(EXPERT_SUFFIX))
    return {key: (_entry(key, register) or CATALOG[key]).get(code)
                 or CATALOG[key][DEFAULT_LANGUAGE]
            for key in keys}
