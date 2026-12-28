import SwiftUI

struct WorkspaceChoice: View {
    @AppStorage(Backend.operatorKey) private var next = false
    var body: some View {
        if Backend.operatorRoot != nil || Backend.usingOperator {
            VStack(alignment: .leading, spacing: 6) {
                Text(Backend.usingOperator ? "Aktiv · KiraBridge" : "Aktiv · Lokales Profil").font(.headline)
                Picker("Beim nächsten Start", selection: $next) {
                    Text("Lokales Profil").tag(false)
                    Text("KiraBridge").tag(true).disabled(Backend.operatorRoot == nil)
                }.pickerStyle(.segmented)
                if next != Backend.usingOperator {
                    Text("Beim Neustart wechselt nur der Arbeitsbereich. Beide Datenbestände bleiben getrennt.").foregroundStyle(.orange)
                }
            }.frame(maxWidth: 480, alignment: .leading)
        }
    }
}

struct ReplicaOverview: View {
    @ObservedObject var desk: Desk
    @State private var response: Fields = [:]
    @State private var loading = false
    @State private var error = ""

    private func load() async {
        loading = true
        defer { loading = false }
        do {
            guard let data = try await desk.backend.read("/api/desktop/replica-overview?probe=true") as? Fields
            else { throw URLError(.cannotParseResponse) }
            response = data
            error = ""
        } catch { self.error = error.localizedDescription }
    }

    var body: some View {
        ScrollView {
            VStack(alignment:.leading,spacing:16) {
                WorkspaceChoice()
                HStack {
                    Text("\(desk.threads.count) aktive Threads")
                    Spacer()
                    Button("Sichern, wiederherstellen und Profile verwalten") { desk.show("/data") }
                }
                Label(desk.paired ? "Family-Konto bestätigt" : "Family-Konto nicht bestätigt", systemImage:"person.crop.circle")
                Divider()
                HStack {
                    Label("Server und Datenstand", systemImage:"server.rack").font(.title3.bold())
                    Spacer()
                    if loading { ProgressView().controlSize(.small) }
                    Button("Prüfen") { Task { await load() } }.disabled(loading)
                }
                if !error.isEmpty { Text(error).foregroundStyle(.orange) }
                Text("Desktop · " + response.str("desktop").prefix(10)).font(.body.monospaced())
                ForEach(response.rows("servers"), id: \.serverBindingID) { item in
                    HStack {
                        Text(item.str("host"))
                        Spacer()
                        if item["authenticated"] as? Bool == true {
                            Text(item.str("commit").isEmpty ? "Verbunden" : String(item.str("commit").prefix(10))).font(.body.monospaced())
                            Text(item["matches"] as? Bool == true ? "Gleicher Build" : "Build prüfen")
                        } else { Text("Keine bestätigte Verbindung").foregroundStyle(.orange) }
                    }
                }
                if response.rows("bindings").isEmpty && !loading {
                    Text("Keine Serverbindung in diesem Arbeitsbereich.").foregroundStyle(.secondary)
                }
                ForEach(response.rows("bindings"),id: \.serverBindingID) { binding in
                    HStack {
                        VStack(alignment:.leading) {
                            Text(binding.str("title")).bold()
                            Text(binding.selfID + " · " + binding.str("project_id")).font(.caption.monospaced())
                            let stamp = binding.str("metadata_confirmed_at").isEmpty ? binding.str("last_sync_at") : binding.str("metadata_confirmed_at")
                            Text("Lokal r\(binding.int("revision")) · letzter Abgleich " + (stamp.isEmpty ? "ohne Beleg" : stamp))
                                .font(.caption).foregroundStyle(.secondary)
                        }
                        Spacer()
                        Text(status(binding)).foregroundStyle(binding.str("error").isEmpty ? Color.primary : .orange)
                        Button("Öffnen") { desk.select(binding.selfID) }.disabled(desk.loading)
                    }.surface()
                }
            }.padding(20).frame(maxWidth: 840, alignment:.leading)
        }.task { await load() }
    }

    private func status(_ row: Fields) -> String {
        if !row.str("error").isEmpty { return row.str("error") }
        if row.int("metadata_conflict_count") > 0 { return "Konflikt" }
        return ["pending":"Ausstehend","syncing":"Abgleich läuft","metadata_only":"Nur Metadaten",
                "conflict":"Konflikt","ready":"Bereit","blocked":"Blockiert","disconnected":"Getrennt"][row.str("state")] ?? row.str("state")
    }
}


struct ThreadReview: View {
    @ObservedObject var desk: Desk
    @Environment(\.dismiss) private var dismiss
    @State private var data: Fields = [:]
    @State private var tab = "Übergabe"
    @State private var error = ""
    @State private var pending = false

    var body: some View {
        VStack(spacing: 10) {
            HStack {
                Text(desk.thread.str("title")).font(.headline).lineLimit(1)
                Spacer()
                if pending { ProgressView().controlSize(.small) }
                Button("Schließen") { dismiss() }.keyboardShortcut(.cancelAction)
            }
            Picker("Bereich", selection:$tab) {
                ForEach(["Übergabe","Stand","Verlauf","Bezüge","Prüfen","Arbeitsablauf"], id:\.self) { Text($0) }
            }.labelsHidden().pickerStyle(.segmented)
            if tab == "Arbeitsablauf" {
                WorkflowPanel(desk:desk)
            } else {
                if !error.isEmpty { Text(error).foregroundStyle(.orange) }
                ScrollView {
                    LazyVStack(alignment:.leading,spacing:10) {
                        if data["truncated"] as? Bool == true { Text("Begrenzter Auszug").foregroundStyle(.orange) }
                        if tab == "Übergabe" {
                            let handoff = data.dict("handoff")
                            Text("\(max(0,handoff.int("included"))) von \(max(0,handoff.int("considered"))) Hinweisen · \(max(0,handoff.int("bytes"))) Byte · Revision \(max(0,data.int("revision")))")
                                .foregroundStyle(.secondary)
                            Text(verbatim:handoff.str("text")).textSelection(.enabled).surface()
                            Button("Übergabe kopieren") {
                                NSPasteboard.general.clearContents()
                                NSPasteboard.general.setString(handoff.str("text"), forType:.string)
                            }.disabled(handoff.str("text").isEmpty)
                        } else {
                            ForEach(collections, id:\.self) { key in
                                let rows = data.rows(key)
                                Text(label(key) + " · \(rows.count)").font(.headline)
                                ForEach(Array(rows.enumerated()),id:\.offset) { _, row in
                                    item(row, key)
                                }
                            }
                        }
                    }.padding(8)
                }
            }
        }.padding(18).frame(width:890,height:585)
        .task(id: tab == "Arbeitsablauf") {
            guard tab != "Arbeitsablauf" else { return }
            pending = true
            defer { pending = false }
            do {
                data = try await desk.backend.call("thread.insights", ["thread_id":desk.id]) as? Fields ?? [:]
                error = ""
            } catch { self.error = error.localizedDescription }
        }
    }

    private var collections: [String] {
        switch tab {
        case "Stand": return ["relevance","extracted"]
        case "Verlauf": return ["history"]
        case "Bezüge": return ["links","backlinks"]
        default: return ["conflicts","duplicates"]
        }
    }

    private func label(_ key: String) -> String {
        ["history":"Änderungen","links":"Verweise","backlinks":"Rückverweise","duplicates":"Mögliche Dubletten",
         "conflicts":"Widersprüche zur Prüfung","extracted":"Aus Text abgeleitet","relevance":"Einordnung",
         "current":"Aktuell","unconfirmed":"Unbestätigt","historical":"Historisch","conflicting":"Widersprüchlich",
         "decision":"Entscheidung","task":"Aufgabe","next_step":"Nächster Schritt","finding":"Befund","question":"Frage","source":"Quelle"][key] ?? key
    }

    private func item(_ row: Fields, _ key: String) -> some View {
        VStack(alignment:.leading,spacing:6) {
            switch key {
            case "history":
                Text([row.str("at"),row.str("actor"),row.str("source"),row.str("field")].joined(separator:" · ")).font(.headline)
                Text("Vorher · " + row.str("old")).foregroundStyle(.secondary)
                Text("Jetzt · " + row.str("new"))
            case "links","backlinks":
                Text(row.str("title")).bold()
                Text(row.str("kind") + " · r\(row.revision)").foregroundStyle(.secondary)
            case "duplicates","conflicts":
                Text(row.str("reason")).foregroundStyle(.orange)
                Text(row.str("left"))
                Text(row.str("right"))
                Text(row.str("source_ref") + " · " + row.str("other_ref")).font(.caption)
            default:
                Text(label(row.str("kind")) + " · " + label(row.str("state"))).font(.headline)
                Text(row.str("text"))
                Text(row.str("source_ref") + " · r\(row.int("source_revision"))").font(.caption)
            }
            if !row.str("thread_id").isEmpty && row.str("thread_id") != desk.id {
                Button("Thread öffnen") { desk.openAfterDismiss(row.str("thread_id")) }
            }
        }.textSelection(.enabled).surface()
    }
}

private extension Dictionary where Key == String, Value == Any { var serverBindingID: String { str("id") } }
