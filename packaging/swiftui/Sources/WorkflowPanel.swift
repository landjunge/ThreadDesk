import SwiftUI

/// The sheet owns only a workflow snapshot and its command receipts.
struct WorkflowPanel: View {
    private enum Page: String, CaseIterable {
        case tasks = "Aufgaben", topics = "Themen", templates = "Vorlagen", review = "Übergabe & Abnahme"
    }
    @ObservedObject var desk: Desk
    @StateObject private var session: ToolSession
    @State private var page = Page.tasks
    @State private var snapshot: Fields = [:]
    @State private var focus = ""
    @State private var checked = Set<String>()
    @State private var sources = Set<String>()
    @State private var topic = ""
    @State private var newTasks = ""
    @State private var status = ""
    @State private var criteria = ""
    @State private var skills = ""
    @State private var prerequisite = ""
    @State private var templateID = ""
    @State private var templateName = ""
    @State private var lesson = ""
    @State private var kind = "error"
    @State private var agent = ""
    @State private var reason = ""
    @State private var delivery = ""
    @State private var proofs = [String:String]()
    @State private var confirmation = ""
    private let threadID: String

    init(desk: Desk) {
        self.desk = desk
        threadID = desk.id
        _session = StateObject(wrappedValue: ToolSession(desk.backend))
    }

    private var tasks: [Fields] { snapshot.rows("tasks") }
    private var templates: [Fields] { snapshot.rows("templates") }
    private var current: Fields { tasks.first { $0.str("id") == focus } ?? [:] }
    private var selected: [Fields] {
        checked.isEmpty ? [current].filter { !$0.isEmpty } : tasks.filter { checked.contains($0.str("id")) }
    }
    private var template: Fields { templates.first { $0.str("id") == templateID } ?? [:] }
    private var order: Fields { current.dict("order") }
    private var result: Fields { current.dict("result") }
    private var waves: [[String]] { snapshot["waves"] as? [[String]] ?? [] }
    private var sourceIDs: [String] { sources.isEmpty ? [threadID] : sources.sorted() }
    private func clean(_ value: String) -> String { value.trimmingCharacters(in: .whitespacesAndNewlines) }
    private func lines(_ value: String) -> [String] { value.components(separatedBy: "\n").map(clean).filter { !$0.isEmpty } }
    private func strings(_ row: Fields, _ key: String) -> [String] { row[key] as? [String] ?? [] }
    private func state(_ key: String) -> String {
        ["idea":"Idee", "ready":"Bereit", "assigned":"Zugewiesen", "in_progress":"In Arbeit",
         "blocked":"Blockiert", "delivered":"Geliefert", "review":"In Prüfung",
         "accepted":"Abgenommen", "rejected":"Nacharbeit", "done":"Erledigt"][key] ?? key
    }
    private func title(_ id: String) -> String { tasks.first { $0.str("id") == id }?.str("title") ?? id }

    private func select(_ id: String) {
        focus = id
        agent = current.str("assignee")
        delivery = ""; proofs = [:]; reason = ""; lesson = ""; kind = "error"
        resetChanges()
    }

    private func resetChanges() {
        status = ""; criteria = ""; skills = ""; prerequisite = ""
    }

    private func load(focusing id: String = "") async throws {
        let data = try await session.read("workflow.read", ["thread_id":threadID, "source_ids":sourceIDs])
        guard data.str("thread_id") == threadID, data.int("thread_revision") >= 0 else {
            throw URLError(.cannotParseResponse)
        }
        let oldRevision = current.revision
        snapshot = data
        let valid = Set(tasks.map { $0.str("id") })
        checked.formIntersection(valid)
        let next = valid.contains(id) ? id : valid.contains(focus) ? focus : tasks.first?.str("id") ?? ""
        if next != focus || current.revision != oldRevision { select(next) }
        if !templates.contains(where: { $0.str("id") == templateID }) {
            templateID = templates.first?.str("id") ?? ""
        }
    }

    private func refresh() { session.run { try await load() } }

    private func save(_ action: String, _ fields: Fields) {
        guard snapshot.str("thread_id") == threadID else { return }
        var body = fields
        body["thread_id"] = threadID
        body["action"] = action
        let revision = snapshot.int("thread_revision")
        session.run {
            let receipt = try await session.save("workflow.apply", body, revision:revision)
            guard receipt.str("thread_id") == threadID, receipt.str("action") == action,
                  receipt["execution_started"] as? Bool == false else { throw URLError(.cannotParseResponse) }
            let rows = receipt.rows("results")
            let first = rows.first?.str("id") ?? ""
            var target = ""
            switch action {
            case "create", "instantiate":
                target = first; checked.removeAll(); page = .tasks
                if action == "create" { newTasks = ""; topic = "" }
            case "batch": resetChanges()
            case "template": templateName = ""; templateID = first
            case "learn": lesson = ""
            default: break
            }
            session.notice = ["prepare","replace"].contains(action) ? "Entwurf gespeichert. Kein Versand." : "Gespeichert · \(rows.count) Einträge"
            do { try await load(focusing:target) }
            catch {
                snapshot = [:]
                session.warning = "Gespeichert. Ansicht bitte aktualisieren. " + error.localizedDescription
            }
        }
    }

    private func toggle(_ id: String, in binding: Binding<Set<String>>) -> Binding<Bool> {
        Binding(get: { binding.wrappedValue.contains(id) }, set: { enabled in
            if enabled { binding.wrappedValue.insert(id) } else { binding.wrappedValue.remove(id) }
        })
    }

    private var taskList: some View {
        VStack(alignment:.leading, spacing:8) {
            HStack {
                Text("\(tasks.count) Aufgaben").font(.headline)
                Spacer()
                if page != .review {
                    Button(checked.isEmpty ? "Alle" : "\(checked.count) abwählen") {
                        checked = checked.isEmpty ? Set(tasks.prefix(32).map { $0.str("id") }) : []
                        resetChanges()
                    }.disabled(tasks.isEmpty || (tasks.count > 32 && checked.isEmpty))
                }
            }
            if tasks.isEmpty { Text("Unter „Themen“ Aufgaben anlegen oder eine Vorlage laden.").foregroundStyle(.secondary) }
            ScrollView {
                LazyVStack(alignment:.leading, spacing:5) {
                    ForEach(tasks,id:\.selfID) { row in
                        let id = row.str("id")
                        HStack(spacing:6) {
                            if page != .review {
                                Toggle(row.str("title"), isOn:toggle(id,in:$checked)).labelsHidden().toggleStyle(.checkbox)
                                    .disabled(!checked.contains(id) && checked.count >= 32)
                            }
                            Button { select(id) } label: {
                                VStack(alignment:.leading, spacing:3) {
                                    Text("\(row.int("position")+1). \(row.str("title"))").lineLimit(2)
                                    HStack {
                                        Text(state(row.str("status")))
                                        if let index = waves.firstIndex(where: { $0.contains(id) }) { Text("· Phase \(index+1)") }
                                        if !row.dict("order").isEmpty { Image(systemName:"doc.text") }
                                    }.font(.caption).foregroundStyle(.secondary)
                                }.frame(maxWidth:.infinity,alignment:.leading).padding(7)
                                    .background(focus == id ? accent.opacity(0.1) : Color.clear, in:RoundedRectangle(cornerRadius:7))
                                    .contentShape(Rectangle())
                            }.buttonStyle(.plain)
                        }
                    }
                }
            }
        }
    }

    private var threadList: some View {
        VStack(alignment:.leading, spacing:8) {
            Text("Quellthreads · \(sources.count)/32").font(.headline)
            ScrollView {
                LazyVStack(alignment:.leading,spacing:9) {
                    ForEach(desk.threads,id:\.selfID) { row in
                        Toggle(row.str("title"),isOn:toggle(row.selfID,in:$sources)).toggleStyle(.checkbox)
                            .disabled(!sources.contains(row.selfID) && sources.count >= 32)
                    }
                }
            }
            Button("Themen gruppieren") { refresh() }.disabled(sources.isEmpty)
        }
    }

    private func create(from ids: [String], topic name: String) {
        let steps = lines(newTasks).map { ["title":$0] }
        var body: Fields = ["steps":steps, "source_ids":ids]
        if !clean(name).isEmpty { body["topic"] = clean(name) }
        save("create",body)
    }
    private var topics: some View {
        VStack(alignment:.leading,spacing:10) {
            Text("Aufgaben in „\(desk.thread.str("title"))“ anlegen").font(.headline)
            TextField("Aufgaben · eine pro Zeile",text:$newTasks,axis:.vertical).lineLimit(3...7)
            TextField("Eigener Themenname (optional)",text:$topic)
            Button("Aus \(sourceIDs.count) gewählten Threads anlegen") { create(from:sourceIDs,topic:topic) }
                .disabled(sources.isEmpty || lines(newTasks).isEmpty || lines(newTasks).count > 32)
            Divider()
            Text("Gruppen aus dem letzten Abgleich").font(.headline)
            Text("Gemeinsame Wörter in Titeln und Beiträgen verbinden verwandte Threads.").foregroundStyle(.secondary)
            ForEach(Array(snapshot.rows("groups").enumerated()),id:\.offset) { _, group in
                let rows = group.rows("sources")
                VStack(alignment:.leading,spacing:6) {
                    HStack {
                        Text(group.str("topic")).bold()
                        Spacer()
                        Button("Nur diese Gruppe verwenden") {
                            sources = Set(rows.map { $0.str("thread_id") })
                            topic = group.str("topic")
                        }
                    }
                    ForEach(rows,id:\.sourceThreadKey) { row in
                        Text(row.str("title")).font(.callout)
                        Text(row.str("excerpt")).font(.caption).lineLimit(3).foregroundStyle(.secondary)
                    }
                }.surface()
            }
        }
    }

    private var allowed: [String] {
        ["ready","assigned","in_progress","blocked"].filter { option in
            !selected.isEmpty && selected.allSatisfy { strings($0,"allowed").contains(option) }
        }
    }
    private var editable: Bool {
        selected.allSatisfy { $0.dict("order").isEmpty && ["idea","ready","blocked","rejected"].contains($0.str("status")) }
    }
    private func batch(position: Int? = nil) {
        let changes: [Fields] = selected.enumerated().map { index, row in
            var data: Fields = ["id":row.selfID, "revision":row.revision]
            if let position { data["position"] = position + index }
            else {
                if !status.isEmpty { data["status"] = status }
                if !prerequisite.isEmpty { data["depends_on"] = [prerequisite] }
                if !lines(criteria).isEmpty { data["criteria"] = lines(criteria) }
                if !clean(skills).isEmpty { data["skills"] = lines(skills.replacingOccurrences(of:",",with:"\n")) }
            }
            return data
        }
        save("batch",["changes":changes])
    }

    private var selection: some View {
        Text(checked.isEmpty ? current.str("title") : "\(checked.count) markierte Aufgaben")
            .font(.headline).fixedSize(horizontal:false,vertical:true)
    }

    private var editor: some View {
        VStack(alignment:.leading,spacing:10) {
            selection
            HStack {
                Text("Verschieben")
                Button("Anfang") { batch(position:0) }
                Button("Höher") { batch(position:(selected.first?.int("position") ?? 0)-1) }
                    .disabled(selected.first?.int("position") == 0)
                Button("Tiefer") { batch(position:(selected.last?.int("position") ?? 0)+2-selected.count) }
                    .disabled(selected.last?.int("position") == tasks.count-1)
                Button("Ende") { batch(position:tasks.count-selected.count) }
            }
            Picker("Status",selection:$status) {
                Text("Unverändert").tag("")
                ForEach(allowed,id:\.self) { Text(state($0)).tag($0) }
            }
            if editable {
                Picker("Wartet zusätzlich auf",selection:$prerequisite) {
                    Text("Keine Änderung").tag("")
                    ForEach(tasks.filter { task in !selected.contains { $0.selfID == task.selfID } },id:\.selfID) {
                        Text($0.str("title")).tag($0.selfID)
                    }
                }
                TextField("Abnahmekriterien · eines pro Zeile",text:$criteria,axis:.vertical).lineLimit(2...6)
                TextField("Fähigkeiten · mit Kommas trennen",text:$skills)
                Text("Eingaben ersetzen die jeweiligen Listen. Leere Felder lassen sie unverändert.").font(.caption).foregroundStyle(.secondary)
            }
            Button("Änderungen für \(selected.count) speichern") { batch() }
                .disabled(status.isEmpty && clean(criteria).isEmpty && clean(skills).isEmpty && prerequisite.isEmpty)
            Divider()
            ForEach(selected,id:\.selfID) { row in
                VStack(alignment:.leading,spacing:5) {
                    Text(row.str("title")).bold()
                    if !row.str("details").isEmpty { Text(row.str("details")) }
                    if !row.str("topic").isEmpty { Text("Thema · " + row.str("topic")) }
                    let deps = strings(row,"depends_on").map(title)
                    if !deps.isEmpty { Text("Abhängig von · " + deps.joined(separator:", ")) }
                    let requirements = strings(row,"criteria")
                    if !requirements.isEmpty { Text("Abnahme · " + requirements.joined(separator:" · ")) }
                    let required = strings(row,"skills")
                    if !required.isEmpty { Text("Fähigkeiten · " + required.joined(separator:", ")) }
                    let from = row.rows("sources").map { $0.str("title") }
                    if !from.isEmpty { Text("Quellen · " + from.joined(separator:", ")).foregroundStyle(.secondary) }
                }.surface()
            }
        }
    }

    private var reference: Fields { ["template_id":templateID, "template_revision":template.revision] }
    private var taskRef: Fields { ["task_id":focus, "task_revision":current.revision] }
    private var library: some View {
        VStack(alignment:.leading,spacing:10) {
            Text("Vorlage aus der Auswahl").font(.headline)
            Text("Alle benötigten Vorgänger mit auswählen. Aufträge und Ergebnisse werden beim Übernehmen weggelassen.")
                .foregroundStyle(.secondary)
            HStack {
                TextField("Name der Vorlage",text:$templateName)
                Button("Aus \(selected.count) Aufgaben speichern") {
                    save("template",["title":clean(templateName),"task_ids":selected.map { $0.selfID }])
                }.disabled(selected.isEmpty || clean(templateName).isEmpty)
            }
            Divider()
            if !template.isEmpty {
                Picker("Vorlage",selection:$templateID) {
                    ForEach(templates,id:\.selfID) { Text($0.str("title")).tag($0.selfID) }
                }
                ForEach(Array(template.rows("steps").enumerated()),id:\.offset) { index, step in
                    Text("\(index+1). \(step.str("title"))")
                }
                Button("Als neue Aufgaben übernehmen") { save("instantiate",reference) }
                ForEach(Array(template.rows("lessons").enumerated()),id:\.offset) { _, item in
                    Text("Schritt \(item.int("step_index")+1) · \(item.str("lesson"))").surface()
                }
                if !current.dict("review").isEmpty && (current.str("template_id") == templateID || strings(template,"task_ids").contains(focus)) {
                    Text("Erkenntnis aus „\(current.str("title"))“").font(.headline)
                    Picker("Art",selection:$kind) {
                        Text("Fehler").tag("error")
                        Text("Doppelarbeit").tag("redundant")
                        if current.dict("review")["accepted"] as? Bool == true { Text("Erfolg").tag("success") }
                    }
                    TextField("Für künftige Durchläufe festhalten",text:$lesson,axis:.vertical)
                    Button("Erkenntnis speichern") {
                        var args = reference.merging(taskRef) { _, new in new }
                        args["kind"] = kind; args["lesson"] = clean(lesson)
                        save("learn",args)
                    }.disabled(clean(lesson).isEmpty)
                }
            } else { Text("Noch keine Vorlagen.").foregroundStyle(.secondary) }
        }
    }

    private var requirements: [String] { strings(current,"criteria") }
    private var canPrepare: Bool {
        !requirements.isEmpty && ["ready","assigned","in_progress","blocked","rejected"].contains(current.str("status"))
            && strings(current,"depends_on").allSatisfy { id in
                tasks.contains { $0.selfID == id && $0["complete"] as? Bool == true }
            }
    }

    private func submit(_ action:String) {
        var fields = taskRef
        switch action {
        case "prepare", "replace":
            if !clean(agent).isEmpty { fields["agent_id"] = clean(agent) }
            if action == "replace" { fields["reason"] = clean(reason) }
        case "deliver":
            fields["agent_id"] = clean(agent); fields["order_id"] = order.selfID
            fields["result"] = clean(delivery)
            fields["evidence"] = requirements.compactMap { key -> [String:String]? in
                let proof = clean(proofs[key] ?? "")
                return proof.isEmpty ? nil : ["criterion":key, "proof":proof]
            }
        case "accept", "reject":
            fields["order_id"] = order.selfID
            fields["accept"] = action == "accept"
            fields["reason"] = clean(reason)
            save("review",fields)
            return
        default: return
        }
        save(action,fields)
    }

    private var evidence: some View {
        VStack(alignment:.leading,spacing:9) {
            Text("Rückmeldung von \(result.str("agent_id"))").font(.headline)
            Text(result.str("text")).textSelection(.enabled)
            ForEach(requirements,id:\.self) { key in
                VStack(alignment:.leading) {
                    Text(key).bold()
                    if let proof = result.rows("evidence").first(where: { $0.str("criterion") == key }) {
                        Text(proof.str("proof")).textSelection(.enabled)
                    } else { Text("Nachweis fehlt").foregroundStyle(.orange) }
                }.surface()
            }
            if current.str("status") == "delivered" {
                Text("Die Angaben sind ungeprüft. Bitte jeden Nachweis selbst prüfen.").foregroundStyle(.secondary)
                TextField("Begründung für die Entscheidung",text:$reason,axis:.vertical)
                HStack {
                    Button("Nacharbeit anfordern") { confirmation = "reject" }
                    Button("Geprüft und abnehmen") { confirmation = "accept" }
                        .disabled(!strings(result,"missing").isEmpty)
                }.disabled(clean(reason).isEmpty)
            } else {
                Text(current.dict("review").str("reason"))
            }
        }
    }

    private var handoff: some View {
        VStack(alignment:.leading,spacing:10) {
            Text(current.str("title")).font(.headline)
            Text(state(current.str("status"))).foregroundStyle(.secondary)
            if !order.isEmpty {
                Text("Auftrag \(order.selfID) · \(order.str("agent_id").isEmpty ? "ohne Zuweisung" : order.str("agent_id"))")
                    .font(.caption).textSelection(.enabled)
            }
            if !result.isEmpty { evidence }
            if canPrepare {
                Text("Nur lokaler Entwurf. Keine Live-Auskunft von KirOS, kein automatischer Versand.")
                    .foregroundStyle(.secondary)
                TextField("Agenten-ID · optional für den Entwurf",text:$agent)
                if !order.isEmpty {
                    TextField("Ersatz begründen",text:$reason)
                }
                HStack {
                    if order.isEmpty || (current.str("status") == "rejected" && !current.dict("review").isEmpty) {
                        Button("Auftrag vorbereiten") { confirmation = "prepare" }
                    }
                    if !order.isEmpty {
                        Button("Ersatz vorbereiten") { confirmation = "replace" }
                            .disabled(clean(reason).isEmpty || (!clean(agent).isEmpty && clean(agent) == order.str("agent_id")))
                    }
                }
                if order.isEmpty {
                    ForEach(requirements,id:\.self) { Text("• " + $0) }
                } else if result.isEmpty {
                    Divider()
                    Text("Externe Rückmeldung dokumentieren").font(.headline)
                    TextField("Ergebnis",text:$delivery,axis:.vertical).lineLimit(2...5)
                    ForEach(requirements,id:\.self) { key in
                        Text(key)
                        TextField("Nachweis",text:Binding(get:{ proofs[key] ?? "" }, set:{ proofs[key] = $0 }),axis:.vertical)
                    }
                    Button("Rückmeldung eintragen") { submit("deliver") }
                        .disabled(clean(agent).isEmpty || clean(delivery).isEmpty ||
                                  (!order.str("agent_id").isEmpty && clean(agent) != order.str("agent_id")))
                }
            } else if result.isEmpty {
                Text("Unter „Aufgaben“ den Status auf „Bereit“ setzen und Abnahmekriterien festlegen. Abhängige Schritte brauchen zuerst die Abnahme ihrer Vorgänger.").foregroundStyle(.secondary)
            }
        }
    }

    @ViewBuilder private var detail: some View {
        switch page {
        case .topics: topics
        case .templates: library
        case .tasks, .review:
            if current.isEmpty { Text("Eine Aufgabe auswählen oder unter „Themen“ anlegen.").foregroundStyle(.secondary) }
            else if page == .tasks { editor }
            else { handoff }
        }
    }

    var body: some View {
        VStack(alignment:.leading,spacing:10) {
            HStack {
                Picker("Ansicht",selection:$page) {
                    ForEach(Page.allCases,id:\.self) { Text($0.rawValue).tag($0) }
                }.labelsHidden().pickerStyle(.segmented)
                if session.working { ProgressView().controlSize(.small) }
                Button { refresh() } label: { Label("Aktualisieren",systemImage:"arrow.clockwise") }.labelStyle(.iconOnly)
            }
            HStack(alignment:.top,spacing:14) {
                Group { if page == .topics { threadList } else { taskList } }
                    .frame(width:265)
                Divider()
                ScrollView {
                    detail.frame(maxWidth:.infinity,alignment:.leading).padding(4)
                }.id(page).disabled(snapshot.isEmpty)
            }
            if !session.warning.isEmpty {
                Text(session.warning).foregroundStyle(.orange).lineLimit(3).textSelection(.enabled)
            } else {
                Text(session.notice.isEmpty ? "Reihenfolge und Phasen sind Planungsangaben." : session.notice)
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
        .buttonStyle(Outline())
        .disabled(session.working)
        .onAppear {
            if sources.isEmpty { sources = [threadID] }
            if snapshot.isEmpty { refresh() }
        }
        .onChange(of:checked) { _ in resetChanges() }
        .alert("„\(current.str("title"))“",isPresented:Binding(get:{ !confirmation.isEmpty }, set:{ if !$0 { confirmation = "" } }),
               presenting:confirmation) { action in
            Button("Abbrechen",role:.cancel) {}
            Button(["prepare":"Entwurf speichern","replace":"Ersatz speichern","accept":"Abnehmen","reject":"Nacharbeit festhalten"][action] ?? "Bestätigen") {
                submit(action)
            }
        } message: { action in
            Text(action == "accept" || action == "reject" ? clean(reason) :
                   "Lokaler Auftragsentwurf für \(clean(agent).isEmpty ? "einen noch offenen Agenten" : clean(agent)). Es wird nichts versendet.")
        }
    }
}

private extension Dictionary where Key == String, Value == Any {
    var sourceThreadKey: String { str("thread_id") }
}
