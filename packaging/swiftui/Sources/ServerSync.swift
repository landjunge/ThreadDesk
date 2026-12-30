import SwiftUI

private typealias SyncRow = [String: Any]

private struct SyncFailure: LocalizedError {
    let errorDescription: String?
    init(_ message: String) { errorDescription = message }
}

struct SyncConfiguration: Equatable {
    var url = "", project = "", root = "", files = "", directories = ""
    var automatic = true, offline = false

    fileprivate init(_ row: SyncRow = [:]) {
        url = row["url"] as? String ?? ""
        project = row["project_id"] as? String ?? ""
        root = row["root"] as? String ?? ""
        files = row["owner_references_text"] as? String ?? ""
        directories = row["approved_roots_text"] as? String ?? ""
        automatic = row["automatic"] as? Bool ?? true
        offline = row["offline_enabled"] as? Bool ?? false
    }

    func fields(token: String) -> [String: String] {
        var result = ["action": "configure", "url": url, "project_id": project, "root": root,
                      "owner_references": files, "approved_roots": directories, "token": token]
        if automatic { result["automatic"] = "on" }
        if offline { result["offline"] = "on" }
        return result
    }
}

struct SyncConflict: Identifiable {
    let id, path, incoming, current, expected: String
    let choices: [String]
    let operation: String?

    fileprivate init(_ row: SyncRow, remote: Bool) throws {
        func json(_ key: String) throws -> String {
            guard let value = row[key] else { throw SyncFailure("Konfliktwert fehlt.") }
            let bytes = try JSONSerialization.data(withJSONObject: value,
                options: [.fragmentsAllowed, .sortedKeys, .prettyPrinted, .withoutEscapingSlashes])
            return String(decoding: bytes, as: UTF8.self)
        }
        guard let key = row[remote ? "stamp" : "id"] as? String, !key.isEmpty,
              let path = row["path"] as? String else { throw SyncFailure("Konflikt nicht zugeordnet.") }
        id = key
        self.path = path
        current = try json("current")
        incoming = try json("incoming")
        expected = try json(remote ? "expected" : "expected_current")
        choices = remote ? row["choices"] as? [String] ?? [] : ["current", "incoming"]
        operation = remote ? nil : row["operation_id"] as? String
        if !remote && operation?.isEmpty != false { throw SyncFailure("Konfliktkennung fehlt.") }
    }

    func fields(_ choice: String, configID: String) -> [String: String]? {
        guard ["incoming", "current"].contains(choice), choices.contains(choice) else { return nil }
        if let operation {
            return ["action": "resolve_local", "conflict_id": id, "operation_id": operation,
                    "expected_current": expected, "chosen_value": choice == "current" ? current : incoming]
        }
        guard !configID.isEmpty else { return nil }
        // The server checks the stamp and resolves the chosen value itself.
        return ["action": "resolve_remote", "native": "1", "config_id": configID, "stamp": id, "choice": choice]
    }
}

struct SyncReview {
    let configID, checked, message: String
    let rows: [SyncConflict]

    init(_ data: Data, thread: String, binding: String) throws {
        guard let response = try JSONSerialization.jsonObject(with: data) as? SyncRow,
              response["thread_id"] as? String == thread,
              !binding.isEmpty, response["config_id"] as? String == binding,
              let review = response["remote_review"] as? SyncRow,
              let time = review["checked"] as? String, !time.isEmpty,
              let outcome = review["message"] as? String,
              ["sync.remote.checked", "sync.remote.resolved"].contains(outcome),
              let items = review["rows"] as? [SyncRow] else {
            throw SyncFailure("Serverantwort nicht bestätigt. Bitte Serverstand erneut prüfen.")
        }
        configID = binding
        checked = time
        message = outcome == "sync.remote.resolved"
            ? "Auswahl auf dem Server bestätigt. Lokalen Stand beim nächsten Abgleich prüfen."
            : "Vor dem Speichern wird das Feld erneut geprüft."
        rows = try items.map { try SyncConflict($0, remote: true) }
        guard Set(rows.map(\.id)).count == rows.count else { throw SyncFailure("Mehrdeutige Serverantwort.") }
    }
}

struct ProfileSync: Equatable {
    let state, profile, pauseID: String

    init(_ value: Any?) {
        let row = value as? [String: Any]
        state = row?["state"] as? String ?? "unknown"
        profile = row?["profile"] as? String ?? ""
        pauseID = row?["id"] as? String ?? ""
    }

    var label: String {
        switch state {
        case "running": return "Freigegeben"
        case "draining": return "Laufende Vorgänge werden abgeschlossen"
        case "paused": return "Pausiert bis zur Freigabe"
        default: return "Pausenstatus nicht bestätigt"
        }
    }

    var request: [String: String]? {
        guard !profile.isEmpty else { return nil }
        switch state {
        case "running": return ["action": "pause_profile", "profile": profile]
        case "paused" where !pauseID.isEmpty:
            return ["action": "resume_profile", "profile": profile, "pause_id": pauseID]
        default: return nil
        }
    }
}

struct SyncSnapshot {
    let gate: ProfileSync?
    var allowsSync: Bool { gate == nil || gate?.state == "running" }
    let settings: SyncConfiguration
    let configID: String
    let revision: Int
    let tokenConfigured, trashed, configured, workerMissing: Bool
    let once, comparison, state: String
    let local: [SyncConflict]
    fileprivate let status: SyncRow

    init(_ raw: Any, thread: String) throws {
        guard let row = raw as? SyncRow, let status = row["status"] as? SyncRow,
              let state = status["state"] as? String, let revision = row["thread_revision"] as? Int,
              let configured = row["configured"] as? Bool, let trashed = row["trashed"] as? Bool,
              !configured || row["thread_id"] as? String == thread else {
            throw SyncFailure("Projektstatus konnte nicht bestätigt werden.")
        }
        gate = row["profile_sync"].map { ProfileSync($0) }
        self.revision = revision
        self.configured = configured
        self.trashed = trashed
        self.status = status
        self.state = state
        configID = row["config_id"] as? String ?? ""
        if configured && configID.isEmpty { throw SyncFailure("Projektbindung fehlt.") }
        tokenConfigured = row["token_configured"] as? Bool == true
        workerMissing = row["worker_missing"] as? Bool == true
        once = row["once_state"] as? String ?? ""
        comparison = row["metadata_comparison"] as? String ?? ""
        settings = SyncConfiguration(row)
        local = try (row["local_metadata_conflicts"] as? [SyncRow] ?? []).map { try SyncConflict($0, remote: false) }
    }

    var permitsRemote: Bool { configured && once.isEmpty && !trashed && tokenConfigured && !settings.project.isEmpty }
    var stateLabel: String {
        if workerMissing && ["ready", "metadata_only", "pending"].contains(state) { return "" }
        let labels = [
            "unconfigured": "Noch nicht verbunden", "pending": "Abgleich steht aus",
            "syncing": "Abgleich läuft", "metadata_only": "Nur Struktur und Metadaten",
            "metadata_blocked": "Abgleich angehalten", "blocked": "Dateien oder Abhängigkeiten fehlen",
            "ready": "Gemeldeter Projektbestand geprüft und offline bereit",
            "conflict": "Versionskonflikt · Beide Fassungen bleiben erhalten",
            "disconnected": "Keine bestätigte Verbindung", "once_running": "Einmalabgleich läuft",
            "once_success": "Metadaten bestätigt, Einmalabgleich beendet",
            "once_stopped": "Einmalabgleich ohne Bestätigung beendet",
            "once_excluded": "Projekt vom Einmalabgleich ausgeschlossen"
        ]
        if trashed && once.isEmpty { return "Thread im Papierkorb" }
        return labels[once.isEmpty ? state : "once_" + once] ?? "Status unbekannt"
    }

    var failure: String {
        let code = status["error"] as? String ?? ""
        if status["http_status"] as? Int == 401 { return "Serverzugriff abgelehnt (HTTP 401). Projektzugang prüfen." }
        switch code {
        case "sync_checkpoint_unverified": return "Ordner oder letzter Abgleich nicht bestätigt. Bitte die Projektbindung prüfen."
        case "sync_credentials_missing": return "Zugangsschlüssel fehlt. Bitte für dieses Projekt eintragen."
        case "metadata_notes_too_large": return "Die Notizen überschreiten 1.000.000 Zeichen. Es wurde nichts gekürzt."
        case "metadata_too_large": return "Die Metadaten überschreiten 8 MiB. Es wurde nichts gekürzt."
        case "sync_too_large": return "Der Server hat die Anfrage wegen ihrer Größe abgelehnt (HTTP 413)."
        case "metadata_unconfirmed": return "Speicherung unbestätigt. Bitte zuerst den Serverstand prüfen."
        default:
            let http = (status["http_status"] as? Int).map { "HTTP \($0)" }
            return [code, http, status["detail"] as? String].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · ")
        }
    }
}

@MainActor
final class SyncSession: ObservableObject {
    let id: String
    private let path: String
    private let read: (String) async throws -> Any
    private let submit: (String, [String: String]) async throws -> Data
    @Published private(set) var snapshot: SyncSnapshot?
    @Published private(set) var review: SyncReview?
    @Published private(set) var loading = false
    @Published private(set) var sending = false
    @Published private(set) var changedElsewhere = false
    @Published private(set) var readError = ""
    @Published private(set) var actionError = ""
    @Published var draft = SyncConfiguration()
    @Published var token = ""
    @Published var offline = false

    init(id: String, read: @escaping (String) async throws -> Any,
         submit: @escaping (String, [String: String]) async throws -> Data) {
        self.id = id
        self.read = read
        self.submit = submit
        let key = id.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ""
        path = "/threads/" + key + "/server-sync"
    }

    func discardChanges() {
        guard let snapshot else { return }
        draft = snapshot.settings
        offline = draft.offline
        token = ""
        changedElsewhere = false
    }

    private func observed() async throws -> SyncSnapshot {
        try SyncSnapshot(await read("/api" + path), thread: id)
    }

    private func install(_ fresh: SyncSnapshot, reset: Bool = false) {
        let old = snapshot
        snapshot = fresh
        readError = ""
        if !fresh.permitsRemote || review?.configID != fresh.configID { review = nil }
        if reset || old == nil {
            discardChanges()
        } else if let old, old.configID != fresh.configID || old.settings != fresh.settings {
            if draft == old.settings && token.isEmpty && offline == old.settings.offline && !changedElsewhere {
                discardChanges()
            } else {
                changedElsewhere = true
            }
        }
    }

    func refresh() async {
        guard !loading, !sending else { return }
        loading = true
        defer { loading = false }
        do { install(try await observed()) }
        catch {
            review = nil
            readError = error.localizedDescription
        }
    }

    func send(_ fields: [String: String]) async {
        guard !loading, !sending, readError.isEmpty, let old = snapshot, old.once.isEmpty,
              let action = fields["action"] else { return }
        sending = true
        actionError = ""
        let previousReview = review
        review = nil
        defer { sending = false }
        do {
            let fresh = try await observed()
            install(fresh)
            guard fresh.once.isEmpty, old.configID == fresh.configID, old.trashed == fresh.trashed else {
                throw SyncFailure("Die Projektbindung hat sich geändert. Bitte erneut prüfen.")
            }
            let control = action == "pause_profile" || action == "resume_profile"
            guard fresh.gate == old.gate, control ? fresh.gate?.request == fields : fresh.allowsSync else {
                throw SyncFailure("Profilstatus geändert. Bitte erneut prüfen.")
            }
            switch action {
            case "pause_profile", "resume_profile": break
            case "configure":
                guard !fresh.trashed, !changedElsewhere, fields == draft.fields(token: token) else {
                    throw SyncFailure("Geänderte Einstellungen bitte zuerst neu laden.")
                }
            case "offline", "sync":
                guard fresh.configured, !fresh.trashed else { throw SyncFailure("Projekt nicht verbunden.") }
            case "lifecycle_sync":
                guard fresh.trashed, fresh.configured, fields["expected_revision"] == String(fresh.revision)
                else { throw SyncFailure("Papierkorbstatus geändert. Bitte erneut prüfen.") }
            case "resolve_local":
                guard fresh.local.contains(where: {
                    $0.fields("current", configID: fresh.configID) == fields ||
                    $0.fields("incoming", configID: fresh.configID) == fields
                }) else { throw SyncFailure("Der lokale Konflikt wurde geändert. Bitte erneut prüfen.") }
            case "resolve_remote", "review_remote":
                guard fresh.permitsRemote, fields["config_id"] == fresh.configID else {
                    throw SyncFailure("Serverstand nicht mehr bestätigt.")
                }
                if action == "resolve_remote" {
                    guard let choice = fields["choice"], previousReview?.configID == fresh.configID,
                          previousReview?.rows.contains(where: { $0.fields(choice, configID: fresh.configID) == fields }) == true
                    else { throw SyncFailure("Bitte Serverstand erneut prüfen.") }
                }
            default: throw SyncFailure("Unbekannte Aktion.")
            }
            try Task.checkCancellation()
            let data = try await submit(path, fields)
            if action == "configure" { token = "" }
            let result = try await observed()
            if action == "offline" {
                var expected = fresh.settings
                expected.offline = fields["offline"] == "on"
                if result.settings == expected {
                    // Switching offline mode rotates config_id. Keep unrelated draft edits.
                    if draft.offline == fresh.settings.offline { draft.offline = expected.offline }
                    offline = expected.offline
                    snapshot = result
                } else {
                    install(result)
                    throw SyncFailure("Offline-Einstellung nicht bestätigt.")
                }
            } else {
                install(result, reset: action == "configure")
            }
            if control {
                let allowed = action == "pause_profile" ? ["draining", "paused"] : ["running"]
                guard result.gate?.profile == fresh.gate?.profile, allowed.contains(result.gate?.state ?? "") else {
                    throw SyncFailure("Profilstatus nicht bestätigt. Bitte aktualisieren.")
                }
            }
            if action == "review_remote" || action == "resolve_remote" {
                guard result.permitsRemote, result.configID == fresh.configID else {
                    throw SyncFailure("Die Projektbindung hat sich geändert. Bitte Serverstand erneut prüfen.")
                }
                review = try SyncReview(data, thread: id, binding: result.configID)
            }
        } catch {
            actionError = error.localizedDescription
            // Do not repeat an ambiguous POST. Reconcile only the local public state.
            do { install(try await observed()) }
            catch { readError = error.localizedDescription }
        }
    }
}

struct ServerSync: View {
    let backend: Backend
    let id: String

    var body: some View {
        // Changing the selected thread must also discard every previous field and decision.
        SyncPanel(id: id, backend: backend).id(id)
    }
}

private struct SyncPanel: View {
    @StateObject private var model: SyncSession
    @Environment(\.scenePhase) private var phase

    init(id: String, backend: Backend) {
        _model = StateObject(wrappedValue: SyncSession(id: id, read: backend.read, submit: backend.submit))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("Serverabgleich").font(.title2.bold())
                Text(model.id).foregroundStyle(.secondary).textSelection(.enabled)
                Spacer()
                if model.sending || model.loading { ProgressView().controlSize(.small) }
                Button { Task { await model.refresh() } } label: {
                    Label("Aktualisieren", systemImage: "arrow.clockwise")
                }.disabled(model.loading || model.sending)
            }
            if !model.readError.isEmpty {
                Text("Status nicht bestätigt. " + model.readError).foregroundStyle(.orange).textSelection(.enabled)
            }
            if !model.actionError.isEmpty {
                Text(model.actionError).foregroundStyle(.orange).textSelection(.enabled)
            }
            ScrollView {
                if let snapshot = model.snapshot {
                    VStack(alignment: .leading, spacing: 14) {
                        if let gate = snapshot.gate, snapshot.once.isEmpty {
                            GroupBox("Serverabgleich für das gesamte Profil") {
                                HStack {
                                    Text(gate.label)
                                    Spacer()
                                    if let fields = gate.request {
                                        action(gate.state == "paused" ? "Abgleich fortsetzen" : "Profil pausieren") { fields }
                                    }
                                }.padding(6)
                            }
                        }
                        status(snapshot)
                        if snapshot.once.isEmpty && snapshot.allowsSync {
                            if snapshot.configured && !snapshot.trashed && !snapshot.settings.project.isEmpty {
                                remote(snapshot)
                            }
                            if !snapshot.local.isEmpty {
                                GroupBox("Lokale Metadatenkonflikte") {
                                    ForEach(snapshot.local) { conflict($0, binding: snapshot.configID) }
                                }
                            }
                            if !snapshot.trashed { configuration(snapshot) }
                            Text("Originale und frühere Versionen bleiben erhalten. Fehlende Abhängigkeiten verhindern die Bereitschaftsbestätigung. Zugangsdaten bleiben privat auf diesem Rechner.")
                                .font(.caption).foregroundStyle(.secondary)
                        }
                    }
                    .disabled(model.sending || !model.readError.isEmpty)
                    .padding(2)
                }
            }
        }
        .padding(16)
        .background(Color(nsColor: .windowBackgroundColor))
        .task {
            await model.refresh()
            while !Task.isCancelled {
                do { try await Task.sleep(nanoseconds: 5_000_000_000) } catch { break }
                if phase == .active { await model.refresh() }
            }
        }
    }

    private func action(_ label: String, _ fields: @escaping () -> [String: String]) -> some View {
        Button(label) {
            let payload = fields()
            Task { await model.send(payload) }
        }.disabled(model.loading || model.sending)
    }

    private func status(_ value: SyncSnapshot) -> some View {
        let row = value.status
        let issues = (row["issues"] as? [String] ?? []) + (row["missing_files"] as? [String] ?? [])
        return GroupBox("Abgleichstatus") {
            VStack(alignment: .leading, spacing: 8) {
                if !value.stateLabel.isEmpty { Text(value.stateLabel).font(.headline) }
                if value.workerMissing { Text("Der automatische Abgleich läuft in dieser App nicht.").foregroundStyle(.orange) }
                if !value.failure.isEmpty { Text(value.failure).foregroundStyle(.orange).textSelection(.enabled) }
                switch value.comparison {
                case "same": Text("Lokale Revision wie beim letzten Abgleich. Der Server wurde nicht erneut geprüft.")
                case "changed": Text("Lokale Änderungen seit dem letzten Abgleich. Der aktuelle Serverstand ist unbekannt.")
                case "unknown": Text("Der gespeicherte Abgleich belegt die aktuelle Threadrevision nicht.")
                default: EmptyView()
                }
                if let date = row["last_sync_at"] as? String { Text("Neuestes Gerätemanifest · " + date).font(.caption) }
                if let date = row["metadata_confirmed_at"] as? String { Text("Metadaten lokal bestätigt · " + date).font(.caption) }
                ForEach(issues.indices, id: \.self) { i in Text(issues[i]).textSelection(.enabled) }
                if value.once.isEmpty && value.configured && value.allowsSync {
                    if value.trashed {
                        Text("Der Abgleich überträgt nur Metadaten und den Papierkorbstatus. Originaldateien bleiben unberührt.")
                        action("Metadaten abgleichen") {
                            ["action": "lifecycle_sync", "operation_id": UUID().uuidString,
                             "expected_revision": String(value.revision)]
                        }
                    } else {
                        HStack {
                            Toggle("Auch offline", isOn: $model.offline)
                            action("Option anwenden") {
                                model.offline ? ["action": "offline", "offline": "on"] : ["action": "offline"]
                            }.disabled(model.changedElsewhere)
                            Spacer()
                            action("Jetzt abgleichen") { ["action": "sync"] }
                        }
                    }
                }
            }.frame(maxWidth: .infinity, alignment: .leading).padding(6)
        }
    }

    private func remote(_ snapshot: SyncSnapshot) -> some View {
        let status = snapshot.status
        let count = (status["remote_metadata_conflict_count"] as? Int).map(String.init) ?? "—"
        let cached = (status["metadata_conflicts"] as? [SyncRow] ?? []).compactMap { $0["path"] as? String }
        return GroupBox("Serverkonflikte bei Metadaten · " + snapshot.settings.project) {
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    action("Serverstand prüfen") {
                        ["action": "review_remote", "config_id": snapshot.configID, "native": "1"]
                    }.disabled(!snapshot.permitsRemote)
                    Text("Beim letzten Abgleich gemeldet · " + count).foregroundStyle(.secondary)
                    Spacer()
                }
                if let review = model.review, review.configID == snapshot.configID {
                    Text(review.message)
                    Text("Geprüft am \(review.checked) · \(review.rows.count) offen").font(.caption)
                    ForEach(review.rows) { conflict($0, binding: snapshot.configID) }
                } else {
                    ForEach(cached.indices, id: \.self) { i in Text(cached[i]).textSelection(.enabled) }
                }
            }.padding(6)
        }
    }

    private func conflict(_ item: SyncConflict, binding: String) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Divider()
            Text(item.path).font(.headline).textSelection(.enabled)
            if item.expected != item.current {
                Text("Der aktuelle Wert weicht ab. Die Auswahl ersetzt diesen Wert.").foregroundStyle(.orange)
                conflictText(item.expected)
            }
            HStack(alignment: .top, spacing: 12) {
                ForEach(["current", "incoming"], id: \.self) { key in
                    VStack(alignment: .leading, spacing: 6) {
                        Text(key == "current" ? "Gespeichert beim Konflikt" : "Eingehende Fassung")
                        conflictText(key == "current" ? item.current : item.incoming)
                        if let fields = item.fields(key, configID: binding) {
                            action(key == "current" ? "Gespeicherte Fassung wählen" : "Eingehende Fassung wählen") { fields }
                        } else {
                            Text("Diese Fassung kann hier nicht übernommen werden.").font(.caption)
                        }
                    }.frame(maxWidth: .infinity, alignment: .leading)
                }
            }
        }.padding(6)
    }

    private func conflictText(_ text: String) -> some View {
        ScrollView {
            Text(text).font(.system(.body, design: .monospaced)).textSelection(.enabled)
                .frame(maxWidth: .infinity, alignment: .leading).padding(6)
        }
        .frame(height: 110)
        .background(.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 6))
    }

    private func configuration(_ snapshot: SyncSnapshot) -> some View {
        GroupBox("Verbindung und Projektdateien") {
            VStack(alignment: .leading, spacing: 10) {
                if model.changedElsewhere {
                    HStack {
                        Text("Die Verbindung wurde geändert. Der Entwurf bleibt bis zum Neuladen erhalten.").foregroundStyle(.orange)
                        Spacer()
                        Button("Entwurf verwerfen und neu laden") { model.discardChanges() }
                    }
                }
                Text("Verbindet diesen Thread mit Notizen, Aufgaben, Whiteboard und Projektdateien. Neue Dateien werden bei jedem Abgleich erkannt.")
                Grid(alignment: .leading, horizontalSpacing: 14, verticalSpacing: 8) {
                    GridRow {
                        Text("Server-Adresse")
                        TextField("https://", text: $model.draft.url)
                    }
                    GridRow {
                        Text("Zugangsschlüssel")
                        SecureField(snapshot.tokenConfigured ? "Leer lassen, um den bisherigen Schlüssel zu behalten" : "Erforderlich",
                                    text: $model.token)
                    }
                    GridRow {
                        Text("Projektordner")
                        HStack {
                            TextField("Lokaler Pfad", text: $model.draft.root)
                            Button("Auswählen …") { chooseFolder() }
                        }
                    }
                    GridRow {
                        Text("Projektkennung")
                        TextField("Optional · Bei leerem Feld wird das Serverprojekt automatisch zugeordnet", text: $model.draft.project)
                    }
                }.textFieldStyle(.roundedBorder)
                Text("Nur lokale Freigaben erweitern den Projektordner. Übertragene Metadaten erteilen keine Leserechte. Gib je Zeile einen Pfad an.")
                    .foregroundStyle(.secondary).font(.callout)
                HStack(spacing: 12) {
                    paths("Zusätzlich freigegebene Dateien", text: $model.draft.files)
                    paths("Freigegebene Abhängigkeitsordner", text: $model.draft.directories)
                }
                Toggle("Automatisch abgleichen, während ThreadDesk läuft", isOn: $model.draft.automatic)
                HStack {
                    Toggle("Auch offline", isOn: $model.draft.offline)
                    Spacer()
                    action("Verbinden und abgleichen") { model.draft.fields(token: model.token) }
                        .disabled(model.changedElsewhere || model.draft.url.isEmpty || model.draft.root.isEmpty ||
                                  (model.token.isEmpty && !snapshot.tokenConfigured))
                }
            }.padding(6)
        }
    }

    private func paths(_ title: String, text: Binding<String>) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            Text(title)
            TextEditor(text: text).font(.system(.body, design: .monospaced))
                .frame(height: 64).accessibilityLabel(title)
                .overlay(RoundedRectangle(cornerRadius: 5).stroke(Color.secondary.opacity(0.4)))
        }
    }

    private func chooseFolder() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.canCreateDirectories = false
        if panel.runModal() == .OK, let url = panel.url { model.draft.root = url.path }
    }
}
