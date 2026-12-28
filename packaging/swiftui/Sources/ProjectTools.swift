import SwiftUI

struct ProjectTools: View {
    @ObservedObject var session: ToolSession
    let project: String
    @ObservedObject var desk: Desk
    @State private var memory: Fields = [:]
    @State private var plan: Fields = [:]
    @State private var board = ""
    @State private var title = ""
    @State private var idea = ""
    @State private var source = "ThreadDesk"
    @State private var version = "1"
    @State private var reason = ""
    @State private var fields: [String:String] = [:]
    @State private var ready = false
    @State private var archive = false
    @State private var history: [Fields] = []
    private let keys = ["goals","next_steps","open_questions"]
    private let labels = ["Ziele","Nächste Schritte","Offene Fragen"]

    private func load(_ offset:Int = 0) async throws {
        var args: Fields = ["project_id":project, "include_archived":archive, "offset":offset]
        if offset > 0 { args["expected_snapshot"] = memory.str("snapshot") }
        memory = try await session.read("project.memory", args)
    }

    private func open(_ id:String, revision:Int? = nil) async throws {
        var args:Fields = ["project_id":project,"thread_id":id]
        if let revision { args["revision"] = revision }
        let response = try await session.read("project.plan.get",args)
        board = id
        plan = response
        let snapshot = response.dict("snapshot")
        title = memory.dict("project").str("title")
        source = snapshot.str("source_ref")
        version = snapshot.str("source_revision")
        idea = snapshot.str("summary")
        history = response.rows("history")
        for key in keys {
            let group = revision == nil ? response.dict("live_plan") : snapshot.dict("plan")
            fields[key] = group.rows(key).map { $0.str("title") }.joined(separator:"\n")
        }
        reason = ""
        ready = true
    }

    private func submit() {
        session.run {
            var args:Fields = ["source_ref":source,"source_revision":version]
            let lines = fields.mapValues { $0.split(separator:"\n").map(String.init) }
            if project.isEmpty {
                args["language"] = "de"; args["idea"] = idea
                if !title.isEmpty { args["title"] = title }
                if !ready {
                    let preview = try await session.read("project.preview",args)
                    title = preview.str("title")
                    for key in keys { fields[key] = (preview.dict("plan")[key] as? [String] ?? []).joined(separator:"\n") }
                    ready = true
                    return
                }
                args["plan"] = lines
                let result = try await session.save("project.start",args,revision:0)
                guard !result.str("thread_id").isEmpty else { throw URLError(.cannotParseResponse) }
                desk.openAfterDismiss(result.str("thread_id"))
            } else {
                args["project_id"] = project; args["thread_id"] = board
                args["expected_plan_revision"] = plan.int("plan_revision")
                args["expected_basis"] = plan.str("basis_digest")
                args["reason"] = reason; args["summary"] = idea; args["plan"] = lines
                try await session.save("project.plan.revise",args,revision:plan.int("thread_revision"))
                try await open(board)
                session.notice = "Plan gespeichert"
            }
        }
    }

    private var editor: some View {
        VStack(alignment:.leading,spacing:12) {
            if project.isEmpty { TextField("Projekttitel",text:$title) }
            Text(project.isEmpty ? "Idee" : "Zusammenfassung").font(.headline)
            TextEditor(text:$idea).frame(height:70).accessibilityLabel("Idee")
            HStack {
                TextField("Quelle",text:$source)
                TextField("Quellversion",text:$version)
            }
            if ready {
                Text("Ein Punkt je Zeile, maximal acht pro Gruppe").foregroundStyle(.secondary)
                HStack {
                    ForEach(keys.indices,id:\.self) { i in
                        VStack(alignment:.leading) {
                            Text(labels[i]).foregroundStyle(lilac)
                            TextEditor(text:Binding(get:{fields[keys[i]] ?? ""},set:{fields[keys[i]] = $0}))
                                .frame(height:115).accessibilityLabel(labels[i])
                        }
                    }
                }
            }
            if !project.isEmpty { TextField("Änderungsgrund", text:$reason) }
            Button(project.isEmpty ? ready ? "Projekt anlegen" : "Vorschau erstellen" : "Plan speichern") { submit() }
                .disabled(source.isEmpty || version.isEmpty || (project.isEmpty ? idea.isEmpty : reason.isEmpty))
            if !history.isEmpty {
                Text("Planverlauf").font(.headline)
                ForEach(history,id:\.revision) { row in
                    HStack {
                        Button("Version \(row.revision) laden") { session.run { try await open(board,revision:row.revision) } }
                        Text(row.str("reason")).foregroundStyle(.secondary)
                    }
                }
                if let offset = plan["next_offset"] as? Int {
                    Button("Weitere Versionen") {
                        session.run {
                            let page = try await session.read("project.plan.get",["thread_id":board,"project_id":project,"offset":offset,"expected_plan_revision":plan.int("plan_revision")])
                            history += page.rows("history")
                            plan["next_offset"] = page["next_offset"]
                        }
                    }
                }
            }
        }.surface()
    }

    var body: some View {
        ScrollView {
            VStack(alignment:.leading,spacing:12) {
                Text(project.isEmpty ? "Neues Projekt" : memory.dict("project").str("title")).font(.title2.bold())
                if !project.isEmpty {
                    Toggle("Archivierte Threads einbeziehen",isOn:$archive).onChange(of:archive) { _ in session.run { try await load() } }
                    ForEach(memory.rows("threads"),id:\.selfID) { row in
                        VStack(alignment:.leading) {
                            HStack {
                                Text(row.str("title")).font(.headline); Spacer()
                                Button("Projektplan") { session.run { ready = false; try await open(row.selfID) } }
                                if row.str("status") != "archived" { Button("Thread öffnen") { desk.openAfterDismiss(row.selfID) } }
                            }
                            Text(row.str("notes_excerpt")).lineLimit(4).textSelection(.enabled)
                        }.surface()
                    }
                    if memory.int("offset") > 0 { Button("Zum Anfang") { session.run { try await load() } } }
                    if let next = memory["next_offset"] as? Int { Button("Weitere Threads") { session.run { try await load(next) } } }
                }
                if project.isEmpty || ready { editor }
            }.padding()
        }.buttonStyle(Outline()).onAppear { if !project.isEmpty { session.run { try await load() } } }
    }
}

struct KnowledgeTools: View {
    @ObservedObject var session: ToolSession
    let initial: String
    @State private var nodes: [Fields] = []
    @State private var id = ""
    @State private var title = ""
    @State private var details = ""
    @State private var source = ""
    @State private var kind = "document"
    @State private var transitions: [String] = []
    @State private var links: [Fields] = []
    @State private var destination = ""
    @State private var relation = "related_to"
    @State private var trash = false
    private var node: Fields { nodes.first { $0.selfID == id } ?? [:] }

    private func load(_ selected:String) async throws {
        guard let graph = try await session.backend.read("/api/graph") as? Fields else { throw URLError(.cannotParseResponse) }
        nodes = graph.rows("nodes").filter { $0.str("kind") != "whiteboard" }.sorted { $0.str("title") < $1.str("title") }
        links = graph.rows("relations").filter { [$0.str("source_id"),$0.str("target_id")].contains(selected) }
        transitions = []; destination = ""; id = selected
        if !selected.isEmpty {
            transitions = try await session.read("graph.node.transitions",["id":selected])["transitions"] as? [String] ?? []
        }
    }

    private var create: some View {
        VStack(alignment:.leading,spacing:14) {
            Picker("Typ",selection:$kind) {
                ForEach(["project","decision","task","result","person","agent","document","tool","source","workflow"],id:\.self) { Text($0) }
            }
            TextField("Titel",text:$title)
            TextField("Quelle",text:$source)
            Text("Details").font(.headline)
            TextEditor(text:$details).frame(height:120).accessibilityLabel("Details")
            Button("Eintrag anlegen") {
                session.run {
                    let row = try await session.save("graph.node.create",["kind":kind,"title":title,"details":details,"source":source.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty ? "local" : source],revision:0)
                    title = ""; details = ""; source = ""
                    try await load(row.selfID)
                }
            }.disabled(title.isEmpty)
        }
    }

    private var detail: some View {
        VStack(alignment:.leading,spacing:12) {
            Text(node.str("title")).font(.title2.bold())
            Text("\(node.str("kind")) · \(node.str("status")) · \(id)").foregroundStyle(.secondary)
            Text(node.str("details")).textSelection(.enabled)
            Text(node.str("source")).textSelection(.enabled)
            HStack {
                ForEach(transitions,id:\.self) { status in
                    Button("→ " + status) {
                        session.run {
                            try await session.save("graph.node.transition",["id":id,"status":status],revision:node.revision)
                            try await load(id)
                        }
                    }
                }
            }
            Divider()
            Text("Beziehungen").font(.headline)
            ForEach(links,id:\.selfID) { row in
                let outgoing = row.str("source_id") == id
                let peer = row.str(outgoing ? "target_id" : "source_id")
                let name = nodes.first(where: { $0.selfID == peer })?.str("title") ?? peer
                HStack {
                    Text((outgoing ? "→ " : "← ") + row.str("kind") + " · " + name)
                    Spacer()
                    Button("Verbindung entfernen") {
                        session.run {
                            try await session.save("trash.move",["kind":"relation","object_id":row.selfID],revision:row.revision)
                            try await load(id)
                        }
                    }
                }
            }
            Picker("Beziehung",selection:$relation) {
                ForEach(["contains","depends_on","assigned_to","produced","supports","references","blocks","follows","related_to"],id:\.self) { Text($0) }
            }
            Picker("Ziel",selection:$destination) {
                Text("Auswählen").tag("")
                ForEach(nodes.filter { $0.selfID != id },id:\.selfID) { Text($0.str("title")).tag($0.selfID) }
            }
            Button("Verknüpfen") {
                guard let target = nodes.first(where:{ $0.selfID == destination }) else { return }
                session.run {
                    try await session.save("graph.relation.create",["source_id":id,"target_id":destination,"kind":relation,"expected_target_revision":target.revision],revision:node.revision)
                    try await load(id)
                }
            }.disabled(destination.isEmpty)
            Divider()
            Button("Eintrag in den Papierkorb") { trash = true }
                .confirmationDialog("Eintrag verschieben?",isPresented:$trash) {
                    Button("In den Papierkorb",role:.destructive) {
                        session.run {
                            try await session.save("trash.move",["kind":"node","object_id":id],revision:node.revision)
                            try await load("")
                        }
                    }
                }
        }
    }
    var body: some View {
        HSplitView {
            VStack {
                Button("Neuer Eintrag") { session.run { try await load("") } }
                List(nodes,id:\.selfID) { row in
                    Button(row.str("title")) { session.run { try await load(row.selfID) } }.buttonStyle(.plain)
                }
            }.frame(minWidth:210,idealWidth:250,maxWidth:360)
            ScrollView {
                if id.isEmpty { create.padding() } else { detail.padding() }
            }.frame(minWidth:490)
        }.padding().buttonStyle(Outline()).onAppear { session.run { try await load(initial) } }
    }
}
