import SwiftUI

struct Catalog: View {
    @ObservedObject var desk: Desk
    let page: SectionID
    @State private var rows: [Fields] = []
    @State private var query = ""
    @State private var message = ""
    @State private var pending = false
    @State private var more = ""
    @State private var suffix = ""
    @State private var kind = "Alle"
    @State private var selected = ""
    @State private var sort = "priority"
    @State private var thread = ""
    @State private var filters = [String:String]()
    private var parameters: String {
        filters.keys.sorted().compactMap { key in
            guard let text = filters[key]?.trimmingCharacters(in: .whitespacesAndNewlines), !text.isEmpty else { return nil }
            return "&" + key + "=" + escaped(text)
        }.joined()
    }
    private var dataPath: String { "/" + String(describing: page) }
    private var visible: [Fields] {
        if page == .search { return rows }
        return rows.filter {
            (kind == "Alle" || $0.str("kind") == kind) &&
            (query.isEmpty || [$0.str("title"), $0.str("details"), $0.selfID].contains { $0.localizedCaseInsensitiveContains(query) })
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                Label(page.rawValue, systemImage: page.symbol).font(.title2.bold())
                if page != .data {
                    TextField(page == .search ? "Threads und Beiträge durchsuchen" : "Filtern", text: $query)
                        .textFieldStyle(.roundedBorder).frame(maxWidth: 350)
                        .onChange(of: query) { _ in suffix = "" }
                    if page == .knowledge {
                        Picker("Typ", selection: $kind) {
                            Text("Alle").tag("Alle")
                            ForEach(Set(rows.map { $0.str("kind") }).sorted(), id: \.self) { Text($0) }
                        }.frame(width: 180)
                    }
                }
                Spacer()
                if pending { ProgressView().controlSize(.small) }
                if page == .search {
                    Picker("Sortierung", selection:$sort) {
                        Text("Priorität").tag("priority")
                        Text("Relevanz").tag("relevance")
                        Text("Neueste").tag("newest")
                    }.labelsHidden().frame(width:135)
                    Picker("Thread",selection:$thread) {
                        Text("Alle Threads").tag("")
                        ForEach(desk.threads,id:\.selfID) { Text($0.str("title")).tag($0.selfID) }
                    }.labelsHidden().frame(width:190)
                } else if page != .data {
                    Button(page == .trash ? "Wiederherstellung" : page == .projects ? "Neues Projekt" : "Wissenspool verwalten") {
                        desk.show(dataPath)
                    }
                }
            }.padding()
            Divider()
            if page == .search {
                HStack {
                    ForEach(["project_id","agent","priority","status","since","until"], id: \.self) { key in
                        let titles = ["project_id":"Projekt-ID","agent":"Agent","priority":"Priorität","status":"Status","since":"Ab JJJJ-MM-TT","until":"Bis JJJJ-MM-TT"]
                        TextField(titles[key] ?? key, text: Binding(get: { filters[key] ?? "" }, set: {
                            filters[key] = $0; suffix = ""
                        })).textFieldStyle(.roundedBorder)
                    }
                    Button("Zurücksetzen") { filters = [:]; thread = ""; sort = "priority"; suffix = "" }
                }.padding(.horizontal).padding(.vertical, 8)
            }
            if page == .data {
                ReplicaOverview(desk: desk)
            } else if visible.isEmpty {
                EmptyPanel(title: pending ? "Wird geladen …" : message.isEmpty ? "Keine Treffer" : message, icon: page.symbol)
                if !more.isEmpty { Button("Weitere Treffer") { suffix = more }.disabled(pending).padding() }
            } else {
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 7) {
                        ForEach(Array(visible.enumerated()), id: \.offset) { _, row in
                            Button { open(row) } label: {
                                VStack(alignment: .leading, spacing: 5) {
                                    HStack {
                                        Text(row.str("title")).font(.headline)
                                        Spacer()
                                        Text(row.str("kind") + " " + row.str("actor")).foregroundStyle(.secondary)
                                        Image(systemName: "chevron.right").foregroundStyle(lilac)
                                    }
                                    if page == .search {
                                        Text([row.str("project_id"), row.str("priority"), row.str("status"),
                                              String(row.str("updated_at").prefix(10)), row.int("match_count") > 1 ? "\(row.int("match_count")) Treffer" : ""]
                                            .filter { !$0.isEmpty }.joined(separator: " · ")).font(.caption).foregroundStyle(.secondary)
                                    }
                                    let detail = row.str(page == .search ? "snippet" : page == .trash ? "deleted_at" : "details")
                                    if !detail.isEmpty { Text(detail).lineLimit(selected == row.selfID && !selected.isEmpty ? nil : 4).foregroundStyle(.secondary) }
                                }.surface().contentShape(Rectangle())
                            }.buttonStyle(.plain)
                            if page == .knowledge && selected == row.selfID {
                                HStack {
                                    Text(row.selfID).textSelection(.enabled).font(.caption.monospaced())
                                    Spacer()
                                    if let id = row.dict("metadata")["thread_id"] as? String {
                                        Button("Thread öffnen") { desk.select(id) }
                                    }
                                    Button("Wissenspool verwalten") { desk.show("/knowledge?id=" + escaped(row.selfID)) }
                                }.padding(.horizontal)
                            }
                        }
                        if !message.isEmpty { Text(message).foregroundStyle(.secondary) }
                        if !more.isEmpty { Button("Weitere Treffer") { suffix = more }.disabled(pending) }
                    }.padding()
                }
            }
        }.buttonStyle(Outline())
        .onChange(of: sort) { _ in suffix = "" }
        .onChange(of: thread) { _ in suffix = "" }
        .task(id: "\(parameters)|\(sort)|\(thread)|\(desk.generation)|\(page == .search ? query : "")|\(suffix)") { await fetch() }
    }

    private func open(_ row: Fields) {
        switch page {
        case .search: desk.select(row.str("thread_id"), entry: row.str("entry_id"))
        case .projects: desk.show("/projects?id=" + escaped(row.selfID))
        case .knowledge: selected = selected == row.selfID ? "" : row.selfID
        case .trash: desk.show("/trash?id=" + escaped(row.trashKey))
        default: break
        }
    }

    private func fetch() async {
        if suffix.isEmpty { rows = [] }
        message = ""; more = ""
        pending = true
        defer { if !Task.isCancelled { pending = false } }
        do {
            var result: [Fields] = []
            var next = "", hint = ""
            switch page {
            case .search:
                guard !query.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
                    message = "Suchbegriff oder Titel und Beitragsnummer eingeben"; return
                }
                try await Task.sleep(nanoseconds: 270_000_000)
                let path = "/api/desktop" + (suffix.isEmpty ? "/search?q=" + escaped(query) + "&sort=" + sort + "&thread=" + escaped(thread) + parameters : suffix)
                guard let response = try await desk.backend.read(path) as? Fields else { throw URLError(.cannotParseResponse) }
                result = response["groups"] != nil ? response.rows("groups") : response.rows("entries") + response.rows("threads")
                if response["complete"] as? Bool == false {
                    let reasons = response["reasons"] as? [String] ?? []
                    hint = reasons.contains("validation_error") ? "Filter oder Datumsformat prüfen." : "Teilstand · " + (reasons.isEmpty ? "Weitere Treffer möglich" : reasons.joined(separator: ", "))
                }
                next = response.str("more")
                if response["rebuilding"] as? Bool == true { hint = "Der Suchindex wird aktualisiert. " + hint }
            case .knowledge, .projects:
                guard let graph = try await desk.backend.read("/api/graph" + (page == .projects ? "?kind=project" : "")) as? Fields
                else { throw URLError(.cannotParseResponse) }
                result = graph.rows("nodes").sorted { $0.str("title").localizedStandardCompare($1.str("title")) == .orderedAscending }
            case .trash:
                guard let response = try await desk.backend.call("trash.list", ["offset":Int(suffix) ?? 0, "limit":50]) as? Fields
                else { throw URLError(.cannotParseResponse) }
                result = response.rows("items")
                if let offset = response["next_offset"] as? Int { next = String(offset) }
            default: break
            }
            try Task.checkCancellation()
            if page == .search {
                var known = Set(rows.map { $0.str("thread_id") })
                rows.append(contentsOf: result.filter { known.insert($0.str("thread_id")).inserted })
            } else { rows.append(contentsOf: result) }
            more = next; message = hint
        } catch { if !Task.isCancelled { message = error.localizedDescription } }
    }
}
