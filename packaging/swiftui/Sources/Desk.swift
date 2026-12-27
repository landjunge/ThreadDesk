import SwiftUI

typealias Fields = [String: Any]
extension Dictionary where Key == String, Value == Any {
    func str(_ key: String) -> String { self[key] as? String ?? "" }
    func dict(_ key: String) -> Fields { self[key] as? Fields ?? [:] }
    func rows(_ key: String) -> [Fields] { self[key] as? [Fields] ?? [] }
}
func escaped(_ value: String) -> String {
    value.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ""
}

enum SectionID: String, CaseIterable {
    case threads = "Threads", search = "Suche", projects = "Projekte", knowledge = "Wissenspool"
    case data = "Daten", map = "Karte", trash = "Papierkorb"
    var symbol: String {
        switch self {
        case .threads: return "text.bubble"
        case .search: return "magnifyingglass"
        case .projects: return "folder"
        case .knowledge: return "books.vertical"
        case .data: return "externaldrive"
        case .map: return "point.3.connected.trianglepath.dotted"
        case .trash: return "trash"
        }
    }
}

struct FormRoute: Identifiable {
    let path: String
    var id: String { path }
}

@MainActor final class Desk: ObservableObject {
    let backend = Backend()
    @Published var online = false
    @Published var loading = false
    @Published var error = ""
    @Published var section = SectionID.threads
    @Published var form: FormRoute?
    @Published var threads: [Fields] = []
    @Published var thread: Fields = [:]
    @Published var stand: Fields = [:]
    @Published var entries: [Fields] = []
    @Published var snapshots: [Fields] = []
    @Published var drafts: [String:String] = [:]
    @Published var author = "Ich"
    @Published var nextSteps: [String:String] = [:]
    @Published var sharedRoom: [String:String] = [:]
    @Published var kinds: [String:String] = [:]
    @Published var noteEdits: [String:String] = [:]
    private var noteRevisions: [String:Int] = [:]
    @Published var focusEntry = ""
    @Published var generation = 0
    @Published var paired = false
    private var activation = UUID()
    private var started = false
    private var workspace = ""
    private var pending: [String: (Data, String)] = [:]

    // A manual retry of an identical write must refer to the same operation.
    private func write(_ command: String, _ arguments: Fields, key: String) async throws -> Any {
        let fingerprint = try JSONSerialization.data(withJSONObject: arguments, options: .sortedKeys)
        let token = pending[key].flatMap { $0.0 == fingerprint ? $0.1 : nil } ?? UUID().uuidString
        pending[key] = (fingerprint, token)
        var body = arguments
        body["operation_id"] = token
        let result = try await backend.call(command, body)
        pending[key] = nil
        return result
    }
    var id: String { thread.str("id") }
    var path: String { "/?thread=" + escaped(id) }
    var revision: Int { thread["revision"] as? Int ?? -1 }

    func account(_ active: Bool) {
        activation = UUID()
        let key = activation
        paired = false
        guard active, ProcessInfo.processInfo.environment["TD_SWIFT_TEST_HOME"] == nil else { return }
        Task {
            let valid = await Task.detached { FamilyAccountPeer.identity(app: "threaddesk") != nil }.value
            if activation == key { paired = valid }
        }
    }

    func perform(_ operation: @escaping () async throws -> Void) {
        guard !loading else { return }
        loading = true
        error = ""
        Task {
            defer { loading = false }
            do { try await operation() }
            catch { self.error = error.localizedDescription }
        }
    }

    func refresh() {
        perform {
            if !self.started {
                try await self.backend.start()
                self.started = true
            }
            do {
                let workspace = try await self.backend.reloadSession()
                if workspace != self.workspace {
                    self.workspace = workspace
                    self.threads = []; self.thread = [:]; self.entries = []; self.snapshots = []; self.stand = [:]
                    self.drafts = [:]; self.kinds = [:]; self.pending = [:]
                    self.noteEdits = [:]; self.noteRevisions = [:]
                    self.sharedRoom = [:]; self.nextSteps = [:]; self.author = "Ich"
                    self.section = .threads
                }
                try await self.reload(self.id)
                self.generation += 1
            } catch {
                if (try? await self.backend.read("/api/desktop/search")) == nil {
                    self.online = false
                    self.started = false
                    self.backend.stop()
                }
                throw error
            }
        }
    }

    func reload(_ selected: String) async throws {
        guard let rows = try await backend.call("list_threads", [:]) as? [Fields] else { throw URLError(.cannotParseResponse) }
        online = true
        threads = rows.sorted { $0.str("updated_at") > $1.str("updated_at") }
        var target = selected
        if !threads.contains(where: { $0.str("id") == target }) {
            let current = try await backend.call("current_thread", [:]) as? Fields
            target = current?.str("id") ?? ""
            if !threads.contains(where: { $0.str("id") == target }) { target = threads.first?.str("id") ?? "" }
        }
        if target.isEmpty {
            thread = [:]; entries = []; snapshots = []; stand = [:]
        } else {
            try await load(target)
        }
    }

    func load(_ target: String, entry: String = "") async throws {
        let root = "/api/threads/" + escaped(target)
        guard let result = try await backend.read(root) as? Fields,
              result.dict("thread").str("id") == target,
              let board = try await backend.read(root + "/whiteboard") as? Fields,
              board.str("thread_id") == target else { throw URLError(.cannotParseResponse) }
        let history = try await backend.call("list_snapshots", ["id":target]) as? [Fields] ?? []
        thread = result.dict("thread")
        stand = result.dict("stand")
        entries = board.rows("entries").reversed()
        snapshots = history
        focusEntry = entry
    }

    func select(_ target: String, entry: String = "") {
        perform {
            guard let revision = self.threads.first(where: { $0.selfID == target })?["revision"] as? Int else {
                throw URLError(.resourceUnavailable)
            }
            _ = try await self.backend.call("thread_manage", ["action":"switch", "id":target,
                "expected_revision":revision, "data":Fields()])
            try await self.load(target, entry: entry)
            self.section = .threads
        }
    }

    func create(_ title: String, parent: String?, done: @escaping () -> Void) {
        perform {
            let data: Fields = ["title":title, "parent_thread_id":parent as Any? ?? NSNull()]
            guard let reply = try await self.write("thread_manage",
                ["action":"create", "expected_revision":0, "data":data], key:"create") as? Fields,
                let key = reply.dict("thread")["id"] as? String else { throw URLError(.cannotParseResponse) }
            done()
            try await self.reload(key)
            self.section = .threads
        }
    }

    func editNote() {
        noteEdits[id] = thread.dict("context").str("notes")
        noteRevisions[id] = revision
    }

    func saveNote() {
        let key = id
        guard let text = noteEdits[key], let expected = noteRevisions[key] else { return }
        perform {
            _ = try await self.write("thread_manage", [
                "id":key, "action":"set_note", "expected_revision":expected,
                "data":["text":text, "append":false] as Fields
            ], key:"notes-" + key)
            if self.noteEdits[key] == text { self.noteEdits[key] = nil; self.noteRevisions[key] = nil }
            try await self.reload(key)
        }
    }

    func post() {
        let key = id, text = drafts[id] ?? "", kind = kinds[id] ?? "note", rev = revision
        guard !key.isEmpty, !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        let room = sharedRoom[key] ?? "", step = nextSteps[key] ?? ""
        let actor = author.trimmingCharacters(in: .whitespacesAndNewlines)
        perform {
            var args: Fields = ["id":key, "actor":actor.isEmpty ? "Ich" : actor,
                                "actor_type":"human", "entry_type":kind, "content":text, "expected_revision":rev]
            if !step.isEmpty { args["metadata"] = ["next_step":step] }
            if !room.isEmpty {
                guard let current = try await self.backend.read("/api/desktop/rooms") as? Fields,
                      current.dict("current").selfID == room, ["owner","member"].contains(current.str("role")) else {
                    throw NSError(domain:"ThreadDesk", code:1, userInfo:[NSLocalizedDescriptionKey:"Raum oder Rolle geändert. Bitte die Freigabe erneut prüfen."])
                }
                args["room_id"] = room
            }
            _ = try await self.write("whiteboard.append", args, key:"board-" + key)
            if self.nextSteps[key] == step { self.nextSteps[key] = nil }
            self.sharedRoom[key] = nil
            if self.drafts[key] == text { self.drafts[key] = nil }
            try await self.reload(key)
        }
    }

    private var requestedThread: String?
    func openAfterDismiss(_ id: String) {
        requestedThread = id
        form = nil
    }
    func finishTools() {
        guard let id = requestedThread else { refresh(); return }
        requestedThread = nil
        perform {
            try await self.reload(id)
            if self.id == id {
                _ = try await self.backend.call("thread_manage", ["action":"switch", "id":id,
                    "expected_revision":self.revision, "data":Fields()])
                self.section = .threads
            }
        }
    }
    func show(_ path: String) {
        guard !loading else { return }
        form = FormRoute(path: path)
    }
}
