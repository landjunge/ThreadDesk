import AppKit
import SwiftUI

struct TDGraphNode: Identifiable {
    let id, title, kind, status, details, band: String
    let thread, project: String?

    init?(_ row: [String: Any]) {
        guard let id = row["id"] as? String, !id.isEmpty,
              let title = row["title"] as? String, let kind = row["kind"] as? String,
              let status = row["status"] as? String else { return nil }
        self.id = id
        self.title = title
        self.kind = kind
        self.status = status
        details = row["details"] as? String ?? ""
        band = (row["activity"] as? [String: Any])?["band"] as? String ?? "unknown"
        let metadata = row["metadata"] as? [String: Any]
        thread = (metadata?["thread_id"] as? String).flatMap {
            $0.isEmpty || $0.contains(where: { "/?#".contains($0) }) ? nil : $0
        }
        project = (metadata?["project_id"] as? String) ?? (metadata?["project_ids"] as? [String])?.first
    }

    var caption: String {
        let marker = ["project":"▣ ", "area":"▤ ", "task":"☐ ", "decision":"◇ "][kind] ?? ""
        return (status == "unverified" ? "? " : "") + marker
    }

    var symbol: String {
        switch kind {
        case "project": return "folder"
        case "thread": return "text.bubble"
        case "area": return "square.stack.3d.up"
        case "question": return "questionmark"
        case "task": return "checkmark"
        case "decision": return "diamond"
        case "result": return "checkmark.seal"
        case "person": return "person"
        case "agent": return "cpu"
        case "tool": return "wrench"
        case "source": return "globe"
        case "workflow": return "arrow.triangle.branch"
        case "whiteboard": return "rectangle.and.pencil.and.ellipsis"
        default: return "doc"
        }
    }

    func color(mode: String) -> Color {
        if mode != "status" {
            switch band {
            case "24h": return .yellow
            case "7d": return .green
            case "30d": return .mint
            case "90d": return .cyan
            case "older": return .indigo
            default: return .gray
            }
        }
        switch status {
        case "confirmed", "accepted", "verified", "active", "done": return .green
        case "proposed", "review", "waiting", "ready", "assigned", "candidate", "idea": return .orange
        case "blocked", "rejected": return .red
        case "delivered", "unverified", "in_progress", "rework": return .cyan
        default: return .gray
        }
    }
}

struct TDGraphPage {
    struct Link {
        let source, target, kind: String
    }

    let nodes: [TDGraphNode]
    let links: [Link]
    let byID: [String: TDGraphNode]
    let neighbors: [String: Set<String>]
    let total: Int
    let next: Int?
    let truncated: Bool
    let hintsTruncated: Bool
    let activityUnavailable: Bool

    init?(_ response: Any) {
        guard let data = response as? [String: Any],
              let rows = data["nodes"] as? [[String: Any]],
              let edges = data["relations"] as? [[String: Any]] else { return nil }
        let nodes = rows.compactMap(TDGraphNode.init)
        guard nodes.count == rows.count, Set(nodes.map(\.id)).count == rows.count else { return nil }
        let index = Dictionary(uniqueKeysWithValues: nodes.map { ($0.id, $0) })
        var neighbors: [String: Set<String>] = [:]
        var links: [Link] = []
        for edge in edges {
            guard let source = edge["source_id"] as? String, index[source] != nil,
                  let target = edge["target_id"] as? String, index[target] != nil,
                  let kind = edge["kind"] as? String else { continue }
            links.append(Link(source: source, target: target, kind: kind))
            neighbors[source, default: []].insert(target)
            neighbors[target, default: []].insert(source)
        }
        self.nodes = nodes
        self.links = links
        self.neighbors = neighbors
        byID = index
        total = data["total"] as? Int ?? nodes.count
        next = data["next_offset"] as? Int
        truncated = data["relations_truncated"] as? Bool == true
        hintsTruncated = data["hints_truncated"] as? Bool == true
        activityUnavailable = data["activity_status"] as? String == "unavailable"
    }

    // Visit each component from its project or busiest node. Project metadata affects
    // proximity only. Only server-supplied relations are drawn or used for navigation.
    func components() -> [[String]] {
        let sorted = nodes.sorted { a, b in
            if (a.kind == "project") != (b.kind == "project") { return a.kind == "project" }
            if (a.kind == "area") != (b.kind == "area") { return a.kind == "area" }
            let lhs = neighbors[a.id]?.count ?? 0, rhs = neighbors[b.id]?.count ?? 0
            if lhs != rhs { return lhs > rhs }
            return (a.title, a.id) < (b.title, b.id)
        }
        var adjacent = neighbors
        for node in sorted {
            if let parent = node.project, byID[parent] != nil {
                adjacent[parent, default: []].insert(node.id)
                adjacent[node.id, default: []].insert(parent)
            }
        }
        let rank = Dictionary(uniqueKeysWithValues: sorted.enumerated().map { ($1.id, $0) })
        var seen = Set<String>(), groups: [[String]] = []
        for node in sorted where seen.insert(node.id).inserted {
            var queue = [node.id], start = 0
            while start < queue.count {
                let fresh = (adjacent[queue[start]] ?? []).filter { seen.insert($0).inserted }
                queue += fresh.sorted { rank[$0, default: 0] < rank[$1, default: 0] }
                start += 1
            }
            groups.append(queue)
        }
        return groups.sorted { $0.count > $1.count }
    }

    func positions() -> [String: CGPoint] {
        // Pack circular clusters into rows. Ring spacing leaves room for labels.
        let rowWidth = max(2, sqrt(CGFloat(nodes.count) * 2.2))
        var x: CGFloat = 0, y: CGFloat = 0, rowHeight: CGFloat = 0
        var result: [String: CGPoint] = [:]
        for group in components() {
            var rings = 0
            while 1 + 3 * rings * (rings + 1) < group.count { rings += 1 }
            let width = CGFloat(2 * rings + 1)
            if x > 0 && x + width > rowWidth { x = 0; y += rowHeight; rowHeight = 0 }
            let center = CGPoint(x: x + width / 2, y: y + width / 2)
            var cursor = 0
            for ring in 0...rings {
                let count = min(max(1, 6 * ring), group.count - cursor)
                for slot in 0..<count {
                    let angle = 2 * CGFloat.pi * CGFloat(slot) / CGFloat(count) - .pi / 2
                    result[group[cursor]] = CGPoint(
                        x: (center.x + cos(angle) * CGFloat(ring)) * 158,
                        y: (center.y + sin(angle) * CGFloat(ring)) * 102)
                    cursor += 1
                }
            }
            x += width
            rowHeight = max(rowHeight, width)
        }
        return result
    }
}

struct TDGraphCamera {
    var scale: CGFloat = 1
    var offset = CGPoint.zero
    func screen(_ point: CGPoint) -> CGPoint {
        CGPoint(x: point.x * scale + offset.x, y: point.y * scale + offset.y)
    }
    mutating func center(_ point: CGPoint, in size: CGSize) {
        offset = CGPoint(x: size.width / 2 - point.x * scale, y: size.height / 2 - point.y * scale)
    }
    mutating func zoom(_ factor: CGFloat, at point: CGPoint) {
        let next = min(5, max(0.01, scale * factor))
        offset.x = point.x + (offset.x - point.x) * next / scale
        offset.y = point.y + (offset.y - point.y) * next / scale
        scale = next
    }
    mutating func fit(_ positions: [String: CGPoint], in size: CGSize) {
        guard size.width > 0, size.height > 0, let first = positions.values.first else { return }
        var bounds = CGRect(origin: first, size: .zero)
        for point in positions.values { bounds = bounds.union(CGRect(origin: point, size: .zero)) }
        scale = min(1.35, size.width / (bounds.width + 170), size.height / (bounds.height + 130))
        center(CGPoint(x: bounds.midX, y: bounds.midY), in: size)
    }
}

struct TDGraphFilter: Equatable {
    var query = "", kind = "", mode = "status", center = ""
    var hops = 0, offset = 0
    var band = "", status = "", project = ""
    var arguments: [String: Any] {
        var args: [String: Any] = ["query": query, "kind": kind, "mode": mode, "limit": 1000, "offset": offset]
        if hops > 0 { args["center"] = center; args["hops"] = hops }
        if !band.isEmpty { args["band"] = band }
        if !status.isEmpty { args["status"] = status }
        if !project.isEmpty { args["project_id"] = project }
        return args
    }

    var path: String {
        let args = arguments
        let query = args.keys.sorted().map { key in
            let raw = String(describing: args[key]!)
            return key + "=" + (raw.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? "")
        }
        return "/api/graph/v2?" + query.joined(separator: "&")
    }

    // Both endpoints call GraphReadService.query. The specialized endpoint returns
    // up to 2 MiB directly. Use digest-bound command pages only for larger results.
    func fetch(read: (String) async throws -> Any,
               call: (String, [String: Any]) async throws -> Any) async throws -> Any {
        do { return try await read(path) }
        catch where error.localizedDescription == "Narrow the graph query or reduce the page limit" {
            try Task.checkCancellation()
            return try await call("graph.query", arguments)
        }
    }
}

struct TDGraphView: View {
    let backend: Backend
    let onSelect: (String) -> Void
    @State private var page: TDGraphPage?
    @State private var filter = TDGraphFilter()
    @State private var search = ""
    @State private var reloadID = UUID()
    @State private var error: String?
    @State private var loading = false
    @State private var positions: [String: CGPoint] = [:]
    @State private var camera = TDGraphCamera()
    @State private var selection: String?
    @State private var size = CGSize.zero
    private enum Display { case flat, space, list }
    @State private var display = Display.flat
    @State private var lastMap = Display.flat
    @State private var space = TDGraphSpace()
    @State private var orbit = TDGraphOrbit()
    @State private var fitted = true

    private let current: String
    @State private var scope = "Projekte"
    @State private var focus = ""

    init(backend: Backend, current: String = "", onSelect: @escaping (String) -> Void) {
        self.current = current
        self.backend = backend
        self.onSelect = onSelect
    }

    private let kinds = ["thread":"Thread", "area":"Projektbereich", "question":"Frage", "project":"Projekt", "decision":"Entscheidung", "task":"Aufgabe", "result":"Ergebnis",
                         "person":"Person", "agent":"Agent", "document":"Dokument", "tool":"Werkzeug",
                         "source":"Quelle", "workflow":"Ablauf", "whiteboard":"Whiteboard"]
    private let statuses: [String: String] = ["idea":"Idee", "candidate":"Kandidat", "proposed":"Vorgeschlagen", "confirmed":"Bestätigt",
                            "active":"Aktiv", "ready":"Bereit", "assigned":"Zugewiesen", "in_progress":"In Arbeit",
                            "waiting":"Wartend", "blocked":"Blockiert", "delivered":"Geliefert", "review":"In Prüfung",
                            "unverified":"Ungeprüft", "verified":"Geprüft", "accepted":"Akzeptiert", "rejected":"Abgelehnt",
                            "rework":"Nacharbeit", "superseded":"Ersetzt", "done":"Erledigt", "paused":"Pausiert", "archived":"Archiviert"]
    private let modes = ["status":"Status", "work":"Dateiaktivität", "modified":"Geändert", "accessed":"Geöffnet"]
    private var selected: TDGraphNode? { selection.flatMap { page?.byID[$0] } }
    private var middle: CGPoint { CGPoint(x: size.width / 2, y: size.height / 2) }

    var body: some View {
        VStack(spacing: 8) {
            controls
            HStack(spacing: 10) {
                Picker("Inhalt", selection: Binding(get: { scope }, set: { value in
                    scope = value
                    focus = value == "Aktueller Thread" ? current : ""
                    search = ""
                    selection = nil
                    change { $0 = TDGraphFilter() }
                })) {
                    Text("Projekte").tag("Projekte")
                    if !current.isEmpty { Text("Aktueller Thread").tag("Aktueller Thread") }
                    Text("Alle Quellen").tag("Alle Quellen")
                }.pickerStyle(.segmented).labelsHidden().fixedSize()
                if scope == "Projekte", let page, focus.isEmpty {
                    Menu("Bereiche") {
                        ForEach(page.nodes.filter { ["area","project"].contains($0.kind) }.sorted { $0.title < $1.title }) { node in
                            Button(node.title) {
                                search = ""
                                focus = node.thread ?? ""
                                change { $0 = TDGraphFilter(project: node.kind == "project" ? node.id : "") }
                            }
                        }
                    }.fixedSize()
                }
                if !focus.isEmpty && scope != "Aktueller Thread" {
                    Button("Fokus lösen") { focus = ""; change { $0 = TDGraphFilter() }; search = "" }
                }
                Spacer()
                if scope != "Alle Quellen", let page {
                    Label(String(page.nodes.filter { $0.kind == "task" }.count) + " Aufgaben", systemImage:"checkmark")
                    Label(String(page.nodes.filter { $0.kind == "decision" }.count) + " Beschlüsse", systemImage:"diamond")
                    if page.nodes.contains(where: { $0.status == "unverified" }) {
                        Text("? Ungeprüft").foregroundStyle(.orange)
                    }
                    if page.hintsTruncated { Text("Auszug").foregroundStyle(.orange).help("Hinweise gekürzt. Im Thread stehen alle Quellen.") }
                }
            }.font(.caption)
            if let error {
                Text(error).foregroundStyle(.orange).textSelection(.enabled)
            }
            ZStack {
                if let page, !page.nodes.isEmpty {
                    switch display {
                    case .list: nodeList(page)
                    case .flat: map(page)
                    case .space:
                        TDGraph3D(page: page, space: space, orbit: $orbit, mode: filter.mode, selection: selection) { id, focus in
                            guard let id, let node = page.byID[id] else { selection = nil; return }
                            select(node, focus: focus)
                        }
                    }
                } else if !loading && error == nil {
                    Text("Keine Knoten gefunden").foregroundStyle(.secondary)
                }
                if loading { ProgressView().controlSize(.small).padding().background(.regularMaterial, in: Capsule()) }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(Color(nsColor: .windowBackgroundColor))
            .clipShape(RoundedRectangle(cornerRadius: 10))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(Color.pink.opacity(0.5)))
            if let node = selected, let page { inspector(node, page) }
            if let page { footer(page) }
        }
        .padding(10)
        .controlSize(.small)
        .task(id: reloadID) { await load(reloadID) }
    }

    private var controls: some View {
        HStack(spacing: 6) {
            Picker("Kartenansicht", selection: $display) {
                Text("2D").tag(Display.flat)
                Text("3D").tag(Display.space)
                Text("Liste").tag(Display.list)
            }
            .pickerStyle(.segmented).labelsHidden().controlSize(.regular).fixedSize()
            .onChange(of: display) { if $0 != .list { lastMap = $0 } }
            TextField("Graph durchsuchen", text: $search)
                .textFieldStyle(.roundedBorder)
                .onSubmit { search = String(search.prefix(200)); change { $0.query = search } }
            Button { search = ""; change { $0 = TDGraphFilter() } } label: { Image(systemName: "xmark.circle") }
                .accessibilityLabel("Alle Filter aufheben").help("Alle Filter aufheben")
            Menu {
                Picker("Typ", selection: Binding(get: { filter.kind }, set: { value in change { $0.kind = value } })) {
                    Text("Alle Typen").tag("")
                    ForEach(kinds.keys.filter { scope != "Alle Quellen" || !["area","thread"].contains($0) }.sorted(), id: \.self) { Text(kinds[$0] ?? $0).tag($0) }
                }
                Picker("Status", selection: Binding(get: { filter.status }, set: { value in change { $0.status = value } })) {
                    Text("Alle Status").tag("")
                    ForEach(statuses.keys.sorted(), id: \.self) { Text(statuses[$0] ?? $0).tag($0) }
                }
                if scope == "Alle Quellen" {
                Picker("Dateialter", selection: Binding(get: { filter.band }, set: { value in change { $0.band = value } })) {
                    Text("Jedes Alter").tag("")
                    Text("Bis 24 Stunden").tag("24h")
                    Text("1–7 Tage").tag("7d")
                    Text("7–30 Tage").tag("30d")
                    Text("30–90 Tage").tag("90d")
                    Text("Über 90 Tage").tag("older")
                    Text("Unbekannt").tag("unknown")
                }
                Picker("Farbe", selection: Binding(get: { filter.mode }, set: { value in change { $0.mode = value } })) {
                    ForEach(modes.keys.sorted(), id: \.self) { Text(modes[$0] ?? $0).tag($0) }
                }
                }
            } label: { Label(kinds[filter.kind] ?? "Filter", systemImage: filter == TDGraphFilter()
                              ? "line.3.horizontal.decrease.circle" : "line.3.horizontal.decrease.circle.fill") }
            .fixedSize()
            Button { reloadID = UUID() } label: { Image(systemName: "arrow.clockwise") }
                .accessibilityLabel("Graph aktualisieren").help("Graph aktualisieren").disabled(loading)
        }
    }

    private func change(_ update: (inout TDGraphFilter) -> Void) {
        var next = filter
        next.offset = 0
        update(&next)
        filter = next
        fitted = true
        positions = [:]
        orbit = TDGraphOrbit()
        page = nil
        reloadID = UUID()
    }

    @MainActor private func load(_ id: UUID) async {
        loading = true
        error = nil
        defer { if id == reloadID { loading = false } }
        do {
            let response: Any
            if scope == "Alle Quellen" {
                response = try await filter.fetch(read: backend.read, call: backend.call)
            } else {
                let path = filter.path.replacingOccurrences(of:"/api/graph/v2?",with:"/api/desktop/project-map?")
                response = try await backend.read(path + "&focus=" + (focus.addingPercentEncoding(withAllowedCharacters:.alphanumerics) ?? ""))
            }
            guard !Task.isCancelled, id == reloadID else { return }
            guard let updated = TDGraphPage(response) else {
                error = "Die Graphdaten sind unvollständig."
                return
            }
            var layout = updated.positions()
            if Set(layout.keys) == Set(positions.keys) { layout = positions }
            space = TDGraphSpace(updated)
            if let target = orbit.target, updated.byID[target] == nil { orbit = TDGraphOrbit() }
            positions = layout
            if let selection, updated.byID[selection] == nil { self.selection = nil }
            page = updated
            if fitted { camera.fit(layout, in: size) }
        } catch {
            if !Task.isCancelled && id == reloadID { self.error = error.localizedDescription }
        }
    }

    private func select(_ node: TDGraphNode, focus: Bool) {
        selection = node.id
        if focus && display == .space {
            orbit.focus(node.id, in: space)
            return
        }
        if focus, let point = positions[node.id] {
            fitted = false
            camera.scale = max(camera.scale, 1)
            camera.center(point, in: size)
        }
    }

    private func nodeList(_ page: TDGraphPage) -> some View {
        List(page.nodes) { node in
            Button {
                display = lastMap
                select(node, focus: true)
            } label: {
                HStack {
                    Image(systemName: node.symbol).foregroundStyle(node.color(mode: filter.mode))
                    Text(node.title)
                    Spacer()
                    Text(kinds[node.kind] ?? node.kind)
                    Text(statuses[node.status] ?? node.status).foregroundStyle(.secondary)
                }.contentShape(Rectangle())
            }.buttonStyle(.plain)
        }
    }

    private func relation(_ name: String) -> String {
        ["part_of":"Teil von", "depends_on":"benötigt", "blocks":"blockiert", "source_thread":"aus Thread",
         "parent":"Untergeordnet", "mention":"erwähnt", "related":"verwandt", "supersedes":"ersetzt"][name] ?? name
    }

    private func inspector(_ node: TDGraphNode, _ page: TDGraphPage) -> some View {
        let edges = page.links.filter { $0.source == node.id || $0.target == node.id }
        return VStack(alignment: .leading, spacing: 5) {
            HStack {
                Image(systemName: node.symbol).foregroundStyle(node.color(mode: filter.mode))
                Text(node.title).font(.headline).lineLimit(1).help(node.title).textSelection(.enabled)
                Spacer()
                if let thread = node.thread {
                    if scope == "Projekte" && thread != focus {
                        Button("Bereich zeigen") { focus = thread; search = ""; change { $0 = TDGraphFilter() } }
                    }
                    Button("Thread öffnen") { onSelect(thread) }
                }
                Button { selection = nil } label: { Image(systemName: "xmark") }.help("Auswahl aufheben")
            }
            HStack {
                Text([kinds[node.kind] ?? node.kind, statuses[node.status] ?? node.status, node.band == "unknown" ? nil : node.band]
                    .compactMap { $0 }.joined(separator: " · ")).lineLimit(1).foregroundStyle(.secondary)
                Spacer()
                Menu("Beziehungen (\(edges.count))") {
                    ForEach(edges.indices, id: \.self) { i in
                        let edge = edges[i]
                        let outgoing = edge.source == node.id
                        if let other = page.byID[outgoing ? edge.target : edge.source] {
                            Button((outgoing ? "→ " : "← ") + relation(edge.kind) + " · " + other.title) {
                                select(other, focus: true)
                            }
                        }
                    }
                }.fixedSize().disabled(edges.isEmpty)
                Menu("Umfeld") {
                    if node.kind == "project" {
                        Button("Im Projekt") {
                            if scope != "Alle Quellen" { scope = "Projekte"; focus = "" }
                            search = ""
                            change { $0 = TDGraphFilter(mode: filter.mode, project: node.id) }
                        }
                    }
                    ForEach(1...2, id: \.self) { hops in
                        Button(hops == 1 ? "Direkte Nachbarn" : "Bis zwei Schritte") {
                            search = ""
                            change { $0 = TDGraphFilter(mode: filter.mode, center: node.id, hops: hops) }
                        }
                    }
                }.fixedSize()
            }.font(.caption)
            if !node.details.isEmpty {
                ScrollView { Text(node.details).font(.callout).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading) }
                    .frame(maxHeight: 65)
            }
        }
        .padding(8)
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color.pink.opacity(0.5)))
    }

    private func footer(_ page: TDGraphPage) -> some View {
        HStack(spacing: 5) {
            if !filter.project.isEmpty {
                Button("Projekt ×") { change { $0.project = "" } }
            }
            if filter.hops > 0 {
                Button("Umfeld ×") { change { $0.center = ""; $0.hops = 0 } }
            }
            if filter.offset > 0 || page.next != nil {
                Button { change { $0.offset = max(0, filter.offset - 1000) } } label: { Image(systemName: "chevron.left") }
                    .disabled(filter.offset == 0).help("Vorherige Seite")
                Text("\(filter.offset + 1)–\(filter.offset + page.nodes.count) / \(page.total)")
                Button { if let next = page.next { change { $0.offset = next } } } label: { Image(systemName: "chevron.right") }
                    .disabled(page.next == nil).help("Nächste Seite")
            } else {
                Text("\(page.nodes.count) Knoten")
            }
            Text("· \(page.links.count)\(page.truncated ? "+" : "") Verbindungen")
                .lineLimit(1)
            Spacer()
            if filter.mode != "status" && page.activityUnavailable {
                Image(systemName: "exclamationmark.triangle").help("Dateiaktivität nicht verfügbar")
            }
            Text(modes[filter.mode] ?? "").foregroundStyle(.secondary).lineLimit(1)
            if display != .list {
                Button { zoom(0.8, middle) } label: { Image(systemName: "minus") }.accessibilityLabel("Verkleinern").help("Verkleinern")
                Text("\(Int(((display == .space ? orbit.scale : camera.scale) * 100).rounded())) %").monospacedDigit()
                Button { zoom(1.25, middle) } label: { Image(systemName: "plus") }.accessibilityLabel("Vergrößern").help("Vergrößern")
                Button { fit() } label: { Image(systemName: "arrow.up.left.and.arrow.down.right") }.accessibilityLabel("Alles einpassen").help("Alles einpassen")
                if display == .space {
                    Button { orbit = TDGraphOrbit() } label: { Image(systemName: "rotate.3d") }
                        .accessibilityLabel("Kamera zurücksetzen").help("Kamera zurücksetzen")
                } else {
                    Button { positions = page.positions(); fit() } label: { Image(systemName: "point.3.connected.trianglepath.dotted") }
                        .accessibilityLabel("Neu anordnen").help("Neu anordnen")
                }
            }
        }.font(.caption)
    }

    private func fit() {
        if display == .space { orbit.fit(); return }
        fitted = true
        camera.fit(positions, in: size)
    }

    private func zoom(_ factor: CGFloat, _ point: CGPoint) {
        if display == .space { orbit.zoom(factor); return }
        fitted = false
        camera.zoom(factor, at: point)
    }

    private func resize(_ newSize: CGSize) {
        camera.offset.x += (newSize.width - size.width) / 2
        camera.offset.y += (newSize.height - size.height) / 2
        size = newSize
        if fitted { fit() }
    }

    private func hit(_ location: CGPoint) -> String? {
        var best = max(9, min(30, 26 * camera.scale))
        var id: String?
        for (key, point) in positions {
            let p = camera.screen(point)
            let distance = hypot(p.x - location.x, p.y - location.y)
            if distance < best { id = key; best = distance }
        }
        return id
    }

    private func map(_ page: TDGraphPage) -> some View {
        GeometryReader { geo in
            Canvas { context, bounds in
                render(page, in: &context, size: bounds)
            }
            .overlay(GraphInput(page: page, hit: hit, zoom: zoom, drag: { id, delta in
                fitted = false
                if let id, var p = positions[id] {
                    p.x += delta.width / camera.scale
                    p.y += delta.height / camera.scale
                    positions[id] = p
                } else {
                    camera.offset.x += delta.width
                    camera.offset.y += delta.height
                }
            }, click: { id, twice in
                guard let id, let node = page.byID[id] else { selection = nil; return }
                select(node, focus: twice)
            }, focus: fit))
            .onAppear {
                resize(geo.size)
                if let selected { select(selected, focus: true) }
            }
            .onChange(of: geo.size, perform: resize)
        }
    }

    private func render(_ page: TDGraphPage, in context: inout GraphicsContext, size: CGSize) {
        let screen = positions.mapValues(camera.screen)
        let viewport = CGRect(origin: .zero, size: size).insetBy(dx: -90, dy: -70)
        let radius = max(2, min(29, 19 * camera.scale))
        let neighbors = selection.flatMap { page.neighbors[$0] } ?? []
        var normal = Path(), active = Path()
        for edge in page.links {
            guard let start = screen[edge.source], let end = screen[edge.target] else { continue }
            if edge.source == selection || edge.target == selection {
                active.move(to: start)
                active.addLine(to: end)
                if ["contains", "related_to", "references"].contains(edge.kind) { continue }
                let angle = atan2(end.y - start.y, end.x - start.x)
                let tip = CGPoint(x: end.x - radius * cos(angle), y: end.y - radius * sin(angle))
                for side: CGFloat in [-0.5, 0.5] {
                    active.move(to: tip)
                    active.addLine(to: CGPoint(x: tip.x - 7 * cos(angle + side), y: tip.y - 7 * sin(angle + side)))
                }
            } else {
                normal.move(to: start)
                normal.addLine(to: end)
            }
        }
        context.stroke(normal, with: .color(.secondary.opacity(selection == nil ? 0.42 : 0.16)), lineWidth: 0.8)
        context.stroke(active, with: .color(.pink.opacity(0.78)), lineWidth: 1.6)
        var labels = [CGRect]()
        let nodes = page.nodes.filter { $0.id != selection } + [selected].compactMap { $0 }
        for node in nodes {
            guard let point = screen[node.id], viewport.contains(point) else { continue }
            let chosen = node.id == selection
            let related = chosen || neighbors.contains(node.id)
            let tone = node.color(mode: filter.mode)
            let rect = CGRect(x: point.x - radius, y: point.y - radius, width: radius * 2, height: radius * 2)
            let shape = ["project", "area", "agent", "person"].contains(node.kind)
                ? Path(ellipseIn: rect) : Path(roundedRect: rect, cornerRadius: radius * 0.35)
            context.fill(shape, with: .color(Color(nsColor: .windowBackgroundColor)))
            context.fill(shape, with: .color(tone.opacity(radius < 9 ? 0.75 : 0.18)))
            context.stroke(shape, with: .color(tone), lineWidth: related ? 2 : 1)
            if chosen {
                context.stroke(Path(ellipseIn: rect.insetBy(dx: -6, dy: -6)), with: .color(.pink), lineWidth: 2)
            }
            if radius >= 9 {
                var glyph = context.resolve(Image(systemName: node.symbol))
                glyph.shading = .color(tone)
                context.draw(glyph, in: rect.insetBy(dx: radius * 0.52, dy: radius * 0.52))
            }
            guard radius >= 5 || related || ["project","area","decision"].contains(node.kind) else { continue }
            let count = max(8, min(24, Int(camera.scale * 18)))
            let title = node.caption + String(node.title.prefix(count)) + (node.title.dropFirst(count).isEmpty ? "" : "…")
            let text = context.resolve(Text(title).font(.system(size: 11, weight: related ? .bold : .regular)))
            let measured = text.measure(in: CGSize(width: 350, height: 20))
            let box = CGRect(x: point.x - measured.width / 2, y: point.y + radius + 6,
                             width: measured.width, height: measured.height)
            if chosen || !labels.contains(where: { $0.intersects(box) }) {
                labels.append(box.insetBy(dx: -4, dy: -2))
                context.fill(Path(roundedRect: box.insetBy(dx: -3, dy: -1), cornerRadius: 3),
                             with: .color(Color(nsColor: .windowBackgroundColor).opacity(0.9)))
                context.draw(text, in: box)
            }
        }
    }
}

/// Keep wheel and pinch events inside the graph, including their precise cursor anchor.
struct GraphInput: NSViewRepresentable {
    let page: TDGraphPage

    // Opening the inspector after the first click resizes both maps. Keep
    // AppKit's click sequence bound to the first node, even if it moved.
    struct ClickSequence {
        private var first: String?

        mutating func finish(_ hit: String?, count: Int, page: TDGraphPage) -> (String?, Bool) {
            let previous = first
            first = count == 1 ? hit : nil
            if count == 2, let previous, page.byID[previous] != nil { return (previous, true) }
            return (hit, false)
        }
    }

    let hit: (CGPoint) -> String?
    let zoom: (CGFloat, CGPoint) -> Void
    let drag: (String?, CGSize) -> Void
    let click: (String?, Bool) -> Void
    let focus: () -> Void

    func makeNSView(context: Context) -> Surface { Surface() }
    func updateNSView(_ view: Surface, context: Context) { view.actions = self }

    final class Surface: NSView {
        var actions: GraphInput?
        private var start: CGPoint?
        private var last = CGPoint.zero
        private var dragged = false
        private var target: String?
        private var clicks = ClickSequence()

        override var isFlipped: Bool { true }
        override var acceptsFirstResponder: Bool { true }
        private func local(_ event: NSEvent) -> CGPoint { convert(event.locationInWindow, from: nil) }

        override func mouseDown(with event: NSEvent) {
            window?.makeFirstResponder(self)
            last = local(event)
            start = last
            dragged = false
            target = actions?.hit(last)
        }
        override func mouseDragged(with event: NSEvent) {
            guard let start else { return }
            let p = local(event)
            guard dragged || hypot(start.x - p.x, start.y - p.y) >= 3 else { return }
            dragged = true
            actions?.drag(target, CGSize(width: p.x - last.x, height: p.y - last.y))
            last = p
        }
        override func mouseUp(with event: NSEvent) {
            if start != nil && !dragged, let actions {
                let (id, focus) = clicks.finish(target, count: event.clickCount, page: actions.page)
                actions.click(id, focus)
            } else {
                clicks = ClickSequence()
            }
            start = nil
            target = nil
        }
        override func scrollWheel(with event: NSEvent) {
            let step = event.scrollingDeltaY
            guard step != 0 else { return }
            let amount = event.hasPreciseScrollingDeltas ? min(0.2, max(-0.2, step / 150)) : (step > 0 ? 0.12 : -0.12)
            actions?.zoom(exp(amount), local(event))
        }
        override func magnify(with event: NSEvent) { actions?.zoom(1 + event.magnification, local(event)) }
        override func keyDown(with event: NSEvent) {
            let center = CGPoint(x: bounds.midX, y: bounds.midY)
            switch event.charactersIgnoringModifiers {
            case "+", "=": actions?.zoom(1.25, center)
            case "-": actions?.zoom(0.8, center)
            case "0": actions?.focus()
            default: super.keyDown(with: event)
            }
        }
    }
}
