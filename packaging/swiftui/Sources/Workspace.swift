import SwiftUI

let accent = Color(red: 0.96, green: 0.59, blue: 0.77)
let lilac = Color(red: 0.73, green: 0.63, blue: 0.98)
struct Outline: ButtonStyle {
    var selected = false
    @Environment(\.isEnabled) private var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.system(size: 12, weight: .medium))
            .foregroundStyle(selected ? accent : Color.primary)
            .padding(.horizontal, 10).frame(minHeight: 27)
            .background(.primary.opacity(configuration.isPressed ? 0.13 : selected ? 0.05 : 0.015))
            .clipShape(RoundedRectangle(cornerRadius: 7))
            .overlay(RoundedRectangle(cornerRadius: 7).stroke(accent.opacity(selected ? 0.5 : 0.22)))
            .opacity(enabled ? 1 : 0.45).contentShape(Rectangle())
    }
}
extension View {
    func surface() -> some View {
        padding(12).frame(maxWidth: .infinity, alignment: .leading)
            .background(.primary.opacity(0.035), in: RoundedRectangle(cornerRadius: 10))
    }
}
struct EmptyPanel: View {
    let title: String
    let icon: String
    var body: some View {
        VStack(spacing: 12) {
            Image(systemName: icon).font(.system(size: 30)).foregroundStyle(lilac)
            Text(title).foregroundStyle(.secondary).multilineTextAlignment(.center)
        }.padding().frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}
private let types = ["note":"Notiz", "decision":"Entscheidung", "result":"Ergebnis", "task":"Aufgabe",
                     "problem":"Problem", "question":"Frage", "progress":"Fortschritt", "claimed":"Übernommen"]
private func dateText(_ row: Fields) -> String {
    String(row.str("created_at").prefix(16)).replacingOccurrences(of: "T", with: " ")
}

// AppStorage would otherwise persist test clicks in the real app preferences.
enum SidebarSettings {
    static let store: UserDefaults = {
        guard ProcessInfo.processInfo.environment["TD_SWIFT_TEST_HOME"] != nil else { return .standard }
        return UserDefaults(suiteName: "ThreadDesk.test." + UUID().uuidString)!
    }()
}

enum SidebarLayout {
    static func width(available: CGFloat, preferred: CGFloat, count: Int) -> CGFloat {
        guard count > 0 else { return 0 }
        // Leave the editor at least 390 points plus one divider per visible panel.
        let limit = floor((available - 390) / CGFloat(count)) - 1
        return max(0, min(limit, min(390, max(245, preferred.rounded()))))
    }
}

struct Workspace: View {
    @AppStorage("sidebar.width", store: SidebarSettings.store) private var preferredWidth = 292.0
    @GestureState private var adjustment: CGFloat = 0
    @Environment(\.scenePhase) private var phase
    @ObservedObject var desk: Desk
    let showLeft: Bool
    let showRight: Bool
    @AppStorage("showbox.left.visible", store: SidebarSettings.store) private var leftEnabled = true
    @AppStorage("showbox.right.visible", store: SidebarSettings.store) private var rightEnabled = true
    @AppStorage("showbox.left.selected", store: SidebarSettings.store) private var leftPlayer = false
    @AppStorage("showbox.right.selected", store: SidebarSettings.store) private var rightPlayer = false
    @State private var left = "Threads"
    @State private var right = "Stand"
    @State private var query = ""
    @State private var adding = false
    @State private var options = false
    @State private var room: Fields = [:]
    @State private var title = ""
    @State private var child = false

    var body: some View {
        GeometryReader { area in
            let count = (showLeft ? 1 : 0) + (showRight ? 1 : 0)
            let base = SidebarLayout.width(available: area.size.width, preferred: preferredWidth, count: count)
            let width = SidebarLayout.width(available: area.size.width, preferred: base + adjustment, count: count)
            HStack(spacing: 0) {
                if showLeft {
                    sidebar.frame(width: width).clipped()
                }
                Group {
                    if desk.id.isEmpty {
                        EmptyPanel(title: "Mit einem neuen Thread beginnen", icon: "text.bubble")
                    } else {
                        center
                    }
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .padding(.leading, showLeft ? 1 : 0)
                .padding(.trailing, showRight ? 1 : 0)
                .overlay(alignment: .leading) {
                    if showLeft { handle(direction: 1, base: base, available: area.size.width, count: count) }
                }
                .overlay(alignment: .trailing) {
                    if showRight { handle(direction: -1, base: base, available: area.size.width, count: count) }
                }
                .zIndex(1)
                if showRight {
                    inspector.frame(width: width).clipped()
                }
            }.frame(maxHeight: .infinity)
        }.buttonStyle(Outline())
    }

    private func handle(direction: CGFloat, base: CGFloat, available: CGFloat, count: Int) -> some View {
        func resize(_ delta: CGFloat) {
            let width = SidebarLayout.width(available: available, preferred: base + delta, count: count)
            if width != base { preferredWidth = width }
        }
        return Rectangle().fill(Color(nsColor: .separatorColor)).frame(width: 1)
            .padding(.horizontal, 4).contentShape(Rectangle())
            .gesture(DragGesture(minimumDistance: 1, coordinateSpace: .global)
                .updating($adjustment) { value, state, _ in state = direction * value.translation.width }
                .onEnded { resize(direction * $0.translation.width) })
            .onHover { inside in
                if inside { NSCursor.resizeLeftRight.push() } else { NSCursor.pop() }
            }
            .accessibilityLabel("Breite der Seitenleisten")
            .accessibilityValue("\(Int(SidebarLayout.width(available: available, preferred: base + adjustment, count: count))) Punkte")
            .accessibilityAdjustableAction { resize($0 == .increment ? 10 : -10) }
            .offset(x: -4 * direction)
    }

    private func tabs(_ labels: [String], _ active: Binding<String>, side: String,
                      enabled: Bool, player: Binding<Bool>) -> some View {
        let options = enabled ? labels + ["Showbox"] : labels
        let current = enabled && player.wrappedValue ? "Showbox" : active.wrappedValue
        return HStack(spacing: 4) {
            ForEach(options, id: \.self) { name in
                let selected = name == current
                let shape = RoundedRectangle(cornerRadius: 5)
                Button {
                    player.wrappedValue = name == "Showbox"
                    if name != "Showbox" { active.wrappedValue = name }
                } label: {
                    Text(name).font(.system(size: 12, weight: .medium))
                        .lineLimit(1).minimumScaleFactor(0.9)
                        .padding(.horizontal, 4).frame(maxWidth: .infinity, minHeight: 25)
                        .background(shape.fill(Color(red: 37/255, green: 40/255, blue: 46/255)))
                        .overlay(shape.strokeBorder(selected ? lilac.opacity(0.5) : Color(red: 128/255, green: 137/255, blue: 150/255)))
                        .contentShape(Rectangle())
                }.buttonStyle(.plain)
                    .accessibilityLabel(name == "Showbox" ? "Showbox " + side : name)
                    .accessibilityAddTraits(selected ? .isSelected : [])
            }
        }.padding(.horizontal, 6).frame(height: 34)
    }

    private var filtered: [Fields] {
        desk.threads.filter {
            (query.isEmpty || $0.str("title").localizedCaseInsensitiveContains(query) || $0.str("id").contains(query))
                && (left != "Entwürfe" || !(desk.drafts[$0.str("id")] ?? "").isEmpty || desk.noteEdits[$0.selfID] != nil)
        }
    }

    private var sidebar: some View {
        VStack(spacing: 0) {
            tabs(["Threads","Entwürfe"], $left, side: "links", enabled: leftEnabled, player: $leftPlayer)
            if leftEnabled && leftPlayer {
                Divider()
                Showbox(section: "story", sidebar: true).buttonStyle(.automatic)
                    .environment(\.scenePhase, desk.form == nil ? phase : .inactive)
            } else {
                threadList
            }
        }
    }

    private var threadList: some View {
        VStack(spacing: 0) {
            HStack {
                TextField("Titel oder ID", text: $query).textFieldStyle(.roundedBorder)
                Button { adding.toggle() } label: { Image(systemName: "plus") }
                    .help("Thread anlegen").keyboardShortcut("n")
            }.padding(.horizontal, 12).padding(.bottom, 10)
            if adding {
                VStack(alignment: .leading) {
                    TextField("Neuer Titel", text: $title)
                    if !desk.id.isEmpty {
                        Toggle("Unter „\(desk.thread.str("title"))“", isOn: $child).lineLimit(1)
                    }
                    Button("Anlegen") {
                        desk.create(title, parent: child && !desk.id.isEmpty ? desk.id : nil) {
                            title = ""; adding = false; child = false; query = ""; left = "Threads"
                        }
                    }.disabled(desk.loading || title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }.surface().padding(.horizontal, 10).padding(.bottom, 10)
            }
            Divider()
            if filtered.isEmpty { EmptyPanel(title: "Keine \(left)", icon: "tray") }
            else {
                ScrollView {
                    LazyVStack(spacing: 3) {
                        ForEach(filtered, id: \.selfID) { row in
                            let id = row.str("id")
                            Button { desk.select(id) } label: {
                                VStack(alignment: .leading, spacing: 5) {
                                    Text(row.str("title")).fontWeight(.medium).lineLimit(2)
                                    HStack {
                                        Text(id).monospaced()
                                        Spacer()
                                        if !(desk.drafts[id] ?? "").isEmpty || desk.noteEdits[id] != nil { Image(systemName: "pencil") }
                                        Text(String(row.str("updated_at").prefix(10)))
                                    }.font(.caption).foregroundStyle(.secondary)
                                }.padding(10).frame(maxWidth: .infinity, alignment: .leading)
                                    .background(lilac.opacity(desk.id == id ? 0.14 : 0), in: RoundedRectangle(cornerRadius: 8))
                                    .contentShape(Rectangle())
                            }.buttonStyle(.plain).disabled(desk.loading)
                        }
                    }.padding(7)
                }
            }
            Divider()
            Button("Whiteboards verwalten") { desk.show("/whiteboards") }.padding(11)
        }
    }

    private var center: some View {
        VStack(spacing: 0) {
            HStack {
                VStack(alignment: .leading, spacing: 4) {
                    Text(desk.thread.str("title")).font(.title2.bold()).lineLimit(2)
                    Text("\(desk.id)  ·  \(desk.entries.count) Beiträge").font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
                }
                Spacer()
                Button("Kontext") { desk.show("/insights") }.help("Verlauf, Bezüge, Übergabe und Arbeitsabläufe")
                Button("Bearbeiten") { desk.show("/edit") }
            }.padding(15)
            Divider()
            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 10) {
                        if desk.entries.isEmpty { EmptyPanel(title: "Noch keine Beiträge", icon: "square.and.pencil") }
                        ForEach(desk.entries, id: \.selfID) { row in
                            VStack(alignment: .leading, spacing: 7) {
                                HStack {
                                    Text(types[row.str("entry_type")] ?? row.str("entry_type")).foregroundStyle(lilac)
                                    Text(row.str("actor")).lineLimit(1)
                                    Spacer()
                                    Text(dateText(row)).foregroundStyle(.secondary)
                                }.font(.callout.weight(.medium))
                                Text(row.str("content")).fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
                            }.surface().id(row.selfID)
                                .overlay(RoundedRectangle(cornerRadius: 10).stroke(accent.opacity(desk.focusEntry == row.selfID ? 0.5 : 0)))
                        }
                    }.padding(14)
                }.task(id: desk.id + desk.focusEntry + (desk.entries.first?.selfID ?? "")) {
                    await Task.yield()
                    if let target = desk.focusEntry.isEmpty ? desk.entries.first?.selfID : desk.focusEntry {
                        proxy.scrollTo(target, anchor: .top)
                    }
                }
            }
            Divider()
            composer
        }
    }

    private var composer: some View {
        let id = desk.id
        let text = desk.drafts[id] ?? ""
        return VStack(spacing: 8) {
            TextEditor(text: Binding(get: { desk.drafts[id] ?? "" }, set: { desk.drafts[id] = $0 }))
                .scrollContentBackground(.hidden).frame(height: 64).padding(7)
                .background(.primary.opacity(0.045), in: RoundedRectangle(cornerRadius: 8)).accessibilityLabel("Beitrag")
            HStack {
                Picker("Art", selection: Binding(get: { desk.kinds[id] ?? "note" }, set: { desk.kinds[id] = $0 })) {
                    ForEach(["note","task","decision","progress","result","problem","question"], id: \.self) { Text(types[$0]!).tag($0) }
                }.labelsHidden().frame(width: 132)
                Spacer()
                Button {
                    options = true
                } label: {
                    Image(systemName: desk.sharedRoom[id] == nil ? "slider.horizontal.3" : "person.2.fill")
                }.accessibilityLabel("Beitragsoptionen").help("Autor, nächster Schritt und Raum")
                    .popover(isPresented:$options) {
                        VStack(alignment:.leading,spacing:10) {
                            TextField("Autor",text:$desk.author)
                            TextField("Nächster Schritt",text:Binding(get:{ desk.nextSteps[id] ?? "" },set:{ desk.nextSteps[id] = $0 }))
                            if !room.dict("current").selfID.isEmpty && ["owner","member"].contains(room.str("role")) {
                                Toggle("Teilen in " + room.dict("current").str("name"),isOn:Binding(
                                    get:{ desk.sharedRoom[id] == room.dict("current").selfID },
                                    set:{ desk.sharedRoom[id] = $0 ? room.dict("current").selfID : nil }))
                            } else if desk.sharedRoom[id] != nil {
                                Button("Raumfreigabe zurücknehmen") { desk.sharedRoom[id] = nil }
                            }
                            Button("Fertig") { options = false }
                        }.padding().frame(width:300).task {
                            room = (try? await desk.backend.read("/api/desktop/rooms")) as? Fields ?? [:]
                        }
                    }
                Text("\(text.count) / 8000").font(.caption).foregroundStyle(.secondary)
                Button("Eintragen") { desk.post() }.keyboardShortcut(.return, modifiers: .command)
                    .disabled(desk.loading || text.count > 8000 || text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
        }.padding(13)
    }

    private var inspector: some View {
        VStack(spacing: 0) {
            tabs(["Stand","Dateien","Verlauf"], $right, side: "rechts", enabled: rightEnabled, player: $rightPlayer)
            Divider()
            if rightEnabled && rightPlayer {
                Showbox(section: "films", sidebar: true).buttonStyle(.automatic)
                    .environment(\.scenePhase, desk.form == nil ? phase : .inactive)
            } else if !desk.id.isEmpty {
                ScrollView {
                    VStack(alignment: .leading, spacing: 10) {
                        if right == "Stand" {
                            let lines = desk.stand.dict("head").dict("lines")
                            if !desk.stand.str("open_task").isEmpty { Text(desk.stand.str("open_task")).surface() }
                            line("Was gilt", lines.dict("applies"))
                            line(lines.dict("done")["completed"] as? Bool == true ? "Nachweislich erledigt" : "Letzter Ergebnisbeleg", lines.dict("done"))
                            line("Nächster offener Schritt", lines.dict("next"))
                            notes
                        } else if right == "Dateien" {
                            let files = desk.thread.dict("context")["files"] as? [String] ?? []
                            if files.isEmpty { EmptyPanel(title: "Keine Dateien", icon: "doc") }
                            ForEach(files.indices, id: \.self) { Text(files[$0]).textSelection(.enabled).surface() }
                        } else {
                            if desk.snapshots.isEmpty { EmptyPanel(title: "Keine Zwischenstände", icon: "clock") }
                            ForEach(desk.snapshots, id: \.selfID) { row in
                                VStack(alignment: .leading) {
                                    Text(row.str("label")); Text(dateText(row)).foregroundStyle(.secondary)
                                }.surface()
                            }
                        }
                    }.padding(11)
                }
                Divider()
                HStack {
                    Button("Server-Sync") { desk.show("/sync") }
                    Button("Werkzeuge") { desk.show("/tools") }
                }.padding(11)
            } else { Spacer() }
        }
    }

    private var notes: some View {
        let id = desk.id
        return VStack(alignment: .leading, spacing: 7) {
            HStack {
                Text("Notizen").font(.headline)
                Spacer()
                if desk.noteEdits[id] == nil {
                    Button("Bearbeiten") { desk.editNote() }
                }
            }
            if desk.noteEdits[id] != nil {
                TextEditor(text: Binding(get: { desk.noteEdits[id] ?? "" }, set: { desk.noteEdits[id] = $0 }))
                    .frame(height: 130).disabled(desk.loading).accessibilityLabel("Notizen")
                HStack {
                    Button("Verwerfen") { desk.noteEdits[id] = nil }
                    Button("Speichern") { desk.saveNote() }
                }.disabled(desk.loading)
            } else {
                Text(desk.thread.dict("context").str("notes")).textSelection(.enabled)
            }
        }.surface()
    }

    private func line(_ title: String, _ row: Fields) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(.callout.bold()).foregroundStyle(lilac)
            Text(row.str("text").isEmpty ? "Kein eindeutiger Nachweis" : row.str("text")).textSelection(.enabled)
            if row.str("state") == "changed" { Text("Seitdem geändert").foregroundStyle(.orange) }
            if row.str("state") == "contradicted" { Text("Nicht erledigt").foregroundStyle(.orange) }
            ForEach(row.rows("sources"), id: \.sourceID) { source in
                Button("Beleg öffnen") { desk.focusEntry = source.sourceID }
            }
        }.surface()
    }
}
extension Dictionary where Key == String, Value == Any {
    var selfID: String { str("id") }
    var sourceID: String { str("entry_id") }
}
