import SwiftUI

extension Dictionary where Key == String, Value == Any {
    func int(_ key: String) -> Int { self[key] as? Int ?? -1 }
    var revision: Int { int("revision") }
}

@MainActor final class ToolSession: ObservableObject {
    let backend: Backend
    @Published var working = false
    @Published var warning = ""
    @Published var notice = ""
    private var pending: (Data,String)?

    init(_ backend: Backend) { self.backend = backend }
    func run(_ operation: @escaping () async throws -> Void) {
        guard !working else { return }
        working = true
        warning = ""; notice = ""
        Task {
            defer { working = false }
            do { try await operation() }
            catch { warning = error.localizedDescription }
        }
    }

    func read(_ name: String, _ args: Fields = [:]) async throws -> Fields {
        guard let value = try await backend.call(name,args) as? Fields else { throw URLError(.cannotParseResponse) }
        return value
    }

    @discardableResult func save(_ name: String, _ args: Fields, revision: Int? = nil) async throws -> Fields {
        var request = args
        if let revision { request["expected_revision"] = revision }
        let fingerprint = try JSONSerialization.data(withJSONObject: [name,request], options: .sortedKeys)
        let token = pending.flatMap { $0.0 == fingerprint ? $0.1 : nil } ?? UUID().uuidString
        pending = (fingerprint, token)
        request["operation_id"] = token
        let result = try await backend.call(name,request)
        pending = nil
        return result as? Fields ?? [:]
    }
}

struct NativeTools: View {
    @ObservedObject var desk: Desk
    let route: FormRoute
    @State private var locked = false
    @StateObject private var session: ToolSession
    init(desk: Desk, route: FormRoute) {
        self.desk = desk
        self.route = route
        _session = StateObject(wrappedValue: ToolSession(desk.backend))
    }
    private var path: String { route.path }
    private var key: String {
        URLComponents(string: path)?.queryItems?.first(where: { $0.name == "id" })?.value ?? ""
    }

    @ViewBuilder private var content: some View {
        switch path.split(separator:"?").first.map(String.init) {
        case "/data": DataTools(backend: desk.backend, busyChanged: { locked = $0 })
        case "/showbox": Showbox(section: key)
        case "/sync": ServerSync(backend: desk.backend, id:desk.id)
        case "/projects": ProjectTools(session:session, project:key, desk:desk)
        case "/knowledge": KnowledgeTools(session:session, initial:key)
        case "/trash": TrashTools(session:session, selected:key)
        case "/whiteboards": BoardTools(session:session, desk:desk)
        default: ThreadTools(session:session, desk:desk, tab: path == "/edit" ? "Thread" : "Dateien")
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text("ThreadDesk").font(.headline)
                if session.working { ProgressView().controlSize(.small) }
                if !session.warning.isEmpty {
                    Text(session.warning).foregroundStyle(.orange).textSelection(.enabled).lineLimit(4)
                } else if !session.notice.isEmpty { Text(session.notice).foregroundStyle(.secondary) }
                Spacer()
                Button("Schließen") { desk.form = nil }.keyboardShortcut(.cancelAction).disabled(session.working || locked)
            }.padding(12)
            Divider()
            content.disabled(session.working)
        }.frame(minWidth: 890, idealWidth: 1080, minHeight: 510, idealHeight: 640)
            .interactiveDismissDisabled(session.working || locked)
    }
}

struct BoardTools: View {
    @ObservedObject var session: ToolSession
    @ObservedObject var desk: Desk
    @State private var boards: [Fields] = []
    @State private var query = ""
    @State private var title = ""
    @State private var description = ""
    @State private var target: Fields?
    @State private var rename = ""
    private func load() async throws {
        var result: [Fields] = []
        var cursor: Int? = 0
        while let offset = cursor {
            let page = try await session.read("whiteboard.boards", ["include_archived":true,"limit":100,"offset":offset])
            result += page.rows("items")
            cursor = page["next_offset"] as? Int
        }
        boards = result
    }
    private func action(_ op:String, _ row:Fields, extra:Fields = [:]) {
        session.run {
            var args = extra
            args["id"] = row.selfID
            try await session.save("whiteboard." + op, args, revision:row.revision)
            if op == "open" { desk.openAfterDismiss(row.selfID) }
            else { try await load() }
        }
    }
    var body: some View {
        VStack(alignment:.leading,spacing:14) {
            HStack {
                Text("Whiteboards").font(.title2.bold())
                Spacer()
                TextField("Filtern",text:$query).frame(width:240)
            }
            HStack {
                TextField("Titel",text:$title)
                TextField("Beschreibung",text:$description)
                Button("Whiteboard anlegen") {
                    session.run {
                        try await session.save("whiteboard.create", ["title":title,"description":description], revision:0)
                        title = ""; description = ""
                        try await load()
                    }
                }.disabled(title.trimmingCharacters(in:.whitespaces).isEmpty)
            }
            List(boards.filter { query.isEmpty || $0.str("title").localizedCaseInsensitiveContains(query) },id:\.selfID) { row in
                HStack {
                    VStack(alignment:.leading) {
                        Text(row.str("title")).font(.headline)
                        Text("\(row.selfID) · \(row.int("entry_count")) Beiträge · \(row.str("status"))").foregroundStyle(.secondary)
                    }
                    Spacer()
                    if row.str("status") == "archived" {
                        Button("Reaktivieren") { action("unarchive",row) }
                    } else {
                        Button("Öffnen") { action("open",row) }
                        if row.str("state") == "open" { Button("Stilllegen") { action("close",row) } }
                        Button("Umbenennen") { rename = row.str("title"); target = row }
                        Button("Archivieren") { action("archive",row) }
                    }
                }.padding(.vertical,5)
            }
            if let row = target {
                HStack {
                    TextField("Neuer Titel",text:$rename)
                    Button("Abbrechen") { target = nil }
                    Button("Titel speichern") { action("rename",row,extra:["title":rename]); target = nil }.disabled(rename.isEmpty)
                }
            }
        }.padding().buttonStyle(Outline()).onAppear { session.run { try await load() } }
    }
}

struct TrashTools: View {
    @ObservedObject var session: ToolSession
    let selected: String
    @State private var rows: [Fields] = []
    @State private var confirm: Fields?
    @State private var offset = 0
    @State private var next: Int?
    private func load(_ position:Int) async throws {
        let page = try await session.read("trash.list", ["limit":50,"offset":position])
        rows = page.rows("items")
        offset = position
        next = page["next_offset"] as? Int
        if !selected.isEmpty && session.notice.isEmpty {
            let row = try await session.read("trash.get",["trash_id":selected])
            if row.str("state") == "trashed" { confirm = row }
        }
    }
    var body: some View {
        VStack(alignment:.leading) {
            Text("Papierkorb").font(.title2.bold())
            List(rows,id:\.trashKey) { row in
                HStack {
                    Text(row.str("title")); Spacer()
                    Text(row.str("kind")).foregroundStyle(.secondary)
                    Button("Wiederherstellen") { confirm = row }
                }.padding(.vertical, 4)
            }
            HStack {
                Button("Zurück") { session.run { try await load(max(0,offset-50)) } }.disabled(offset == 0)
                if let next { Button("Weiter") { session.run { try await load(next) } } }
            }
            if let row = confirm {
                HStack {
                    Text("„\(row.str("title"))“ wiederherstellen?")
                    Spacer()
                    Button("Abbrechen") { confirm = nil }
                    Button("Jetzt wiederherstellen") {
                        session.run {
                            let result = try await session.save("trash.restore",["trash_id":row.trashKey,"generation":row.int("generation")], revision:row.revision)
                            let check = try await session.read("trash.get",["trash_id":row.trashKey])
                            guard check.str("state") == "restored" else { throw URLError(.cannotParseResponse) }
                            session.notice = (result["unresolved_references"] as? [Any] ?? []).isEmpty ? "Wiederhergestellt" : "Wiederhergestellt mit offenen Verweisen"
                            confirm = nil
                            try await load(rows.count == 1 ? max(0,offset-50) : offset)
                        }
                    }
                }.surface()
            }
        }.padding().buttonStyle(Outline()).onAppear { session.run { try await load(0) } }
    }
}
extension Dictionary where Key == String, Value == Any {
    var trashKey: String { str("trash_id") }
}
