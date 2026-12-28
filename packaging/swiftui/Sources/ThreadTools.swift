import SwiftUI

struct ThreadTools: View {
    @ObservedObject var session: ToolSession
    @ObservedObject var desk: Desk
    @State var tab: String
    @State private var title = ""
    @State private var description = ""
    @State private var status = "idea"
    @State private var project = ""
    @State private var parent = ""
    @State private var projects:[Fields] = []
    @State private var file = ""
    @State private var label = ""
    @State private var variant = "detailed"
    @State private var recipient = "generic"
    @State private var output = ""
    @State private var gate: Fields = [:]
    @State private var room: Fields = [:]
    @State private var name = ""
    @State private var code = ""
    @State private var url = ""
    @State private var role = "member"
    @State private var confirmation = ""
    @State private var restore = ""
    @State private var confirm = false
    @State private var text = ""
    @State private var entry = ""
    private let tabs = ["Thread","Dateien","Verlauf","Whiteboard","Prompt","Übergabe","Raum","Gate"]
    private var id:String { desk.id }

    private func fill() {
        title = desk.thread.str("title")
        description = desk.thread.str("description")
        status = desk.thread.str("status")
        let org = desk.threads.first(where: { $0.selfID == id })?.dict("organization") ?? [:]
        project = org.str("project_id"); parent = org.str("parent_thread_id")
    }
    private func change(_ action:String, _ data:Fields = [:]) {
        session.run {
            try await session.save("thread_manage",["id":id,"action":action,"data":data], revision:desk.revision)
            if action == "archive" { desk.form = nil; return }
            try await desk.reload(id)
            fill(); file = ""; label = ""
            session.notice = "Änderung gespeichert"
        }
    }
    private func ask(_ message:String) { confirmation = message; confirm = true }

    private var editor: some View {
        VStack(alignment:.leading,spacing:12) {
            TextField("Titel",text:$title)
            Text("Beschreibung")
            TextEditor(text:$description).frame(height:92).accessibilityLabel("Beschreibung")
            Picker("Status",selection:$status) {
                Text("Idee").tag("idea"); Text("Aktiv").tag("active")
                Text("Pausiert").tag("paused"); Text("Erledigt").tag("done")
            }
            Button("Thread speichern") { change("update",["title":title,"description":description,"status":status]) }.disabled(title.isEmpty)
            Divider()
            Picker("Projekt",selection:$project) {
                Text("Ohne Projekt").tag("")
                ForEach(projects,id:\.selfID) { Text($0.str("title")).tag($0.selfID) }
            }
            Picker("Übergeordneter Thread",selection:$parent) {
                Text("Oberste Ebene").tag("")
                ForEach(desk.threads.filter { $0.selfID != id },id:\.selfID) { Text($0.str("title")).tag($0.selfID) }
            }
            HStack {
                Button("Zuordnung speichern") {
                    let p:Any = project.isEmpty ? NSNull() as Any : project
                    let t:Any = parent.isEmpty ? NSNull() as Any : parent
                    change("organize",["project_id":p,"parent_thread_id":t])
                }
                Spacer()
                Button("Archivieren") { ask("Thread archivieren?") }
                Button("Papierkorb") { ask("Thread mit Whiteboard in den Papierkorb verschieben?") }
            }
        }
    }
    private var files: some View {
        let paths = desk.thread.dict("context")["files"] as? [String] ?? []
        return VStack(alignment:.leading,spacing:12) {
            Text("Dateiverweise").font(.headline)
            Text("Das Entfernen eines Verweises lässt die Originaldatei unverändert.").foregroundStyle(.secondary)
            HStack {
                TextField("Pfad",text:$file)
                Button("Auswählen …") {
                    let panel = NSOpenPanel()
                    panel.allowsMultipleSelection = false
                    if panel.runModal() == .OK, let url = panel.url { file = url.path }
                }
                Button("Hinzufügen") { change("add_file",["path":file]) }.disabled(file.isEmpty)
            }
            ForEach(paths.indices,id:\.self) { i in
                HStack {
                    Text(paths[i]).textSelection(.enabled); Spacer()
                    Button("Verweis entfernen") { change("remove_file",["path":paths[i]]) }
                }.surface()
            }
        }
    }
    private var snapshots: some View {
        VStack(alignment:.leading,spacing:12) {
            HStack {
                TextField("Name des Zwischenstands",text:$label)
                Button("Zwischenstand sichern") { change("snapshot",["label":label]) }
            }
            ForEach(desk.snapshots,id:\.selfID) { row in
                HStack {
                    Text(row.str("label")); Text(row.str("created_at")).foregroundStyle(.secondary); Spacer()
                    Button("Wiederherstellen") { restore = row.selfID; ask("Zwischenstand wiederherstellen?") }
                }.surface()
            }
        }
    }
    private var corrections: some View {
        VStack(alignment:.leading,spacing:10) {
            Text("Korrekturen bleiben mit dem ursprünglichen Beitrag verknüpft.").foregroundStyle(.secondary)
            ForEach(desk.entries,id:\.selfID) { row in
                VStack(alignment:.leading,spacing:8) {
                    Text(row.str("actor")).font(.headline)
                    if entry == row.selfID {
                        TextEditor(text:$text).frame(height:120).accessibilityLabel("Korrektur")
                        HStack {
                            Button("Abbrechen") { entry = "" }
                            Button("Korrektur eintragen") {
                                session.run {
                                    try await session.save("whiteboard.edit",["id":id,"entry_id":entry,"content":text],revision:desk.revision)
                                    entry = ""
                                    try await desk.reload(id)
                                }
                            }.disabled(text.isEmpty)
                        }
                    } else {
                        Text(row.str("content")).lineLimit(5).textSelection(.enabled)
                        Button("Korrigieren") { entry = row.selfID; text = row.str("content") }
                    }
                }.surface()
            }
        }
    }

    private func prompt(save:Bool) {
        session.run {
            let args:Fields = ["id":id,"target":recipient,"variant":variant]
            if save {
                let reply = try await session.save("generate_prompt",args.merging(["save":true,"max_chars":200000]) { _,new in new },revision:desk.revision)
                output = reply.str("text")
                try await desk.reload(id)
                session.notice = "Prompt gespeichert"
            } else { output = try await session.read("prompt.preview",args).str("text") }
        }
    }
    private var promptView: some View {
        VStack(alignment:.leading,spacing:12) {
            Picker("Ziel",selection:$recipient) {
                Text("Allgemein").tag("generic"); Text("Gnom").tag("gnom"); Text("Grok").tag("grok")
            }
            Picker("Format",selection:$variant) {
                Text("Ausführlich").tag("detailed"); Text("Kurz").tag("short")
                Text("Schritte").tag("steps"); Text("Agent").tag("agent")
            }
            HStack {
                Button("Vorschau") { prompt(save:false) }
                Button("Prompt speichern") { prompt(save:true) }
                if !output.isEmpty {
                    Button("Kopieren") { NSPasteboard.general.clearContents(); NSPasteboard.general.setString(output,forType:.string) }
                }
            }
            Text(output).textSelection(.enabled)
        }
    }
    private var packet: some View {
        VStack(alignment:.leading,spacing:12) {
            Text("Lokales Übergabepaket erstellen").font(.headline)
            Text("Es wird kein Agent gestartet.").foregroundStyle(.secondary)
            HStack {
                ForEach(["handoff","gnom","grok"],id:\.self) { name in
                    Button(name == "handoff" ? "Allgemein" : name.capitalized) {
                        session.run {
                            let result = try await session.save("export_" + name,["id":id],revision:desk.revision)
                            output = ["path","prompt_path","chat_path","command","prompt"].map { result.str($0) }
                                .filter { !$0.isEmpty }.joined(separator:"\n\n")
                            session.notice = "Übergabepaket erstellt"
                        }
                    }
                }
            }
            if !output.isEmpty {
                Button("Pakettext kopieren") {
                    NSPasteboard.general.clearContents()
                    NSPasteboard.general.setString(output,forType:.string)
                }
                Text(output).textSelection(.enabled)
            }
        }
    }
    private func rooms(_ action:String, _ fields:[String:String] = [:]) {
        session.run {
            if !action.isEmpty { _ = try await session.backend.submit(action,fields:fields) }
            room = try await session.backend.read("/api/desktop/rooms") as? Fields ?? [:]
            code = ""; name = ""
        }
    }
    private var roomView: some View {
        VStack(alignment:.leading,spacing:13) {
            Text(room.dict("current").str("name") + " · " + room.str("role") + " · " + room.str("state"))
            HStack {
                TextField("Raumname",text:$name)
                Button("Raum anlegen") { rooms("/rooms",["name":name]) }.disabled(name.isEmpty)
            }
            ForEach(room.rows("rooms"),id:\.selfID) { row in
                Button(row.str("name")) { rooms("/rooms/select",["room_id":row.selfID]) }
            }
            if room.str("role") == "owner" {
                HStack {
                    Picker("Rolle",selection:$role) { Text("Mitglied").tag("member"); Text("Nur lesen").tag("read_only") }
                    Button("Einladung erzeugen") { rooms("/rooms/invite",["role":role]) }
                }
                Text(room.str("invite_code")).textSelection(.enabled)
            }
            if !room.dict("current").isEmpty {
                Button("Raum synchronisieren") { rooms("/rooms/sync") }
                Text(room.str("last_sync"))
            }
            Divider()
            HStack {
                SecureField("Einladungscode",text:$code)
                TextField("Gegenstelle",text:$url)
                Button("Beitreten") { rooms("/rooms/join",["code":code,"base_url":url]) }.disabled(code.isEmpty || url.isEmpty)
            }
        }
    }
    private var gateView: some View {
        let frozen = gate["frozen"] as? Bool == true
        let today = gate.dict("today"), policy = gate.dict("policy")
        return VStack(alignment:.leading,spacing:12) {
            Text(frozen ? "Gate gesperrt" : "Gate offen").font(.title2)
            Text("Ausführungen heute   \(today.int("execute")) / \(policy.int("max_execute_day"))")
            Text("Übergaben heute   \(today.int("handoff")) / \(policy.int("max_handoff_day"))")
            Text("Wartezeit   \(policy.int("cooldown_seconds")) s")
            Button(frozen ? "Freigeben" : "Sperren") { ask("Gate ändern?") }.disabled(gate.isEmpty)
        }
    }
    var body: some View {
        VStack(alignment:.leading,spacing:14) {
            Text(desk.thread.str("title")).font(.title2.bold())
            Picker("Werkzeug",selection:$tab) {
                ForEach(tabs,id:\.self) { Text($0) }
            }.pickerStyle(.segmented).labelsHidden()
            ScrollView {
                Group {
                    switch tab {
                    case "Thread": editor
                    case "Dateien": files
                    case "Verlauf": snapshots
                    case "Whiteboard": corrections
                    case "Prompt": promptView
                    case "Übergabe": packet
                    case "Raum": roomView
                    default: gateView
                    }
                }.surface()
            }
        }.padding().buttonStyle(Outline())
        .onAppear {
            fill()
            session.run { projects = (try await session.backend.read("/api/graph?kind=project") as? Fields)?.rows("nodes") ?? [] }
        }
        .onChange(of:tab) { value in
            output = ""
            if value == "Raum" { rooms("") }
            if value == "Gate" { session.run { gate = try await session.read("gate.status") } }
        }
        .confirmationDialog(confirmation,isPresented:$confirm,titleVisibility:.visible) {
            Button("Bestätigen") {
                if tab == "Gate" {
                    session.run {
                        try await session.save("gate.freeze",["frozen":gate["frozen"] as? Bool != true])
                        gate = try await session.read("gate.status")
                    }
                } else if tab == "Verlauf" { change("restore_snapshot",["snapshot_id":restore]) }
                else if confirmation.contains("Papierkorb") {
                    session.run {
                        try await session.save("trash.move",["kind":"thread","object_id":id],revision:desk.revision)
                        desk.form = nil
                    }
                } else { change("archive") }
            }
        }
    }
}
