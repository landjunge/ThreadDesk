import SwiftUI
import UniformTypeIdentifiers

private typealias LibraryRow = [String: Any]

struct LibraryTools: View {
    let backend: Backend
    @Binding var busy: Bool
    @State private var catalog = LibraryRow()
    @State private var command = ""
    @State private var matches: [LibraryRow]?
    @State private var notice = ""
    @State private var error = ""

    private var counts: LibraryRow { catalog["counts"] as? LibraryRow ?? [:] }
    private var index: LibraryRow { catalog["index"] as? LibraryRow ?? [:] }
    private var rows: [LibraryRow] { matches ?? catalog["records"] as? [LibraryRow] ?? [] }
    private var source: String { catalog["source"] as? String ?? "" }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Label("Bibliothek", systemImage: "books.vertical").font(.title2.bold())
                Spacer()
                if busy { ProgressView().controlSize(.small) }
                Button("Ordner …") { choose(.folder) }
                Button("Dateien …") { choose(.files) }
                Button("ZIP-Paket …") { choose(.package) }
                Button("Fortsetzen") { run { try await apply("library.journal_resume", [:]) } }
                    .disabled(source.isEmpty || !FileManager.default.fileExists(atPath: source))
                    .help("Ordnerimport fortsetzen · " + source)
            }
            Text("ThreadDesk speichert lokale Kopien. Pro Import sind bis zu 2.000 Dateien, 256 MB pro Datei und 2 GB insgesamt möglich.")
                .font(.callout).foregroundStyle(.secondary)
            HStack(spacing: 18) {
                Text(catalog["complete"] as? Bool == true ? "Vollständig" : "Offen")
                Text("Gespeichert \(number("stored"))")
                Text("Ausstehend \(number("outstanding"))")
                Text("In Arbeit \(number("pending"))")
                Text("Fehlgeschlagen \(number("failed"))")
                Spacer()
                Text(index["status"] as? String == "ready" ? "Index · \(index["documents"] as? Int ?? 0) Dokumente" : "Index nicht bereit")
            }.font(.callout)
            HStack {
                TextField("Finde …  ·  Öffne …  ·  Ordne Dateiname zu Threadtitel", text: $command)
                    .textFieldStyle(.roundedBorder).onSubmit(execute)
                    .help("Zum Diktieren die Diktierfunktion von macOS im Textfeld verwenden.")
                Button("Ausführen", action: execute).disabled(command.isEmpty || command.count > 400)
                if matches != nil { Button("Alle anzeigen") { matches = nil; command = ""; notice = "" } }
            }
            if !error.isEmpty { Text(error).foregroundStyle(.orange).textSelection(.enabled) }
            if !notice.isEmpty { Text(notice).textSelection(.enabled) }
            List {
                ForEach(["failures", "pending", "outstanding"], id: \.self) { key in
                    if let items = catalog[key] as? [LibraryRow], !items.isEmpty {
                        DisclosureGroup(key == "failures" ? "Fehler" : key == "pending" ? "In Arbeit" : "Ausstehend") {
                            ForEach(items.indices, id: \.self) { i in
                                Text([items[i]["relative_path"], items[i]["error"]].compactMap { $0 as? String }.joined(separator: " · "))
                                    .textSelection(.enabled)
                            }
                        }
                    }
                }
                if rows.isEmpty { Text(matches == nil ? "Keine Dateien gespeichert." : "Keine Treffer.").foregroundStyle(.secondary) }
                ForEach(rows.indices, id: \.self) { i in
                    fileRow(rows[i])
                }
            }.listStyle(.inset)
        }
        .disabled(busy)
        .onAppear { run { try await refresh() } }
    }

    private func number(_ key: String) -> Int { counts[key] as? Int ?? 0 }

    private func fileRow(_ row: LibraryRow) -> some View {
        HStack {
            VStack(alignment: .leading, spacing: 4) {
                Text(row["filename"] as? String ?? "").fontWeight(.semibold)
                Text(["thread_title", "format", "size_label", "origin_path"].compactMap { row[$0] as? String }.joined(separator: " · "))
                    .foregroundStyle(.secondary).font(.caption)
            }.textSelection(.enabled)
            Spacer()
            if row["integrity"] as? String == "verified" {
                Image(systemName: "checkmark.shield").help("Geprüfte Kopie")
            }
            Button("Kopie sichern …") { run { try await save(row) } }
        }.padding(.vertical, 4)
    }

    private func run(_ action: @escaping @MainActor () async throws -> Void) {
        guard !busy else { return }
        busy = true
        notice = ""
        error = ""
        Task { @MainActor in
            defer { busy = false }
            do { try await action() } catch { self.error = error.localizedDescription }
        }
    }

    private func refresh() async throws {
        guard let value = try await backend.read("/api/desktop/library") as? LibraryRow else {
            throw URLError(.cannotParseResponse)
        }
        catalog = value
        matches = nil
    }

    private enum Source { case folder, files, package }

    private func choose(_ source: Source) {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = source == .folder
        panel.canChooseFiles = source != .folder
        panel.allowsMultipleSelection = source == .files
        panel.prompt = "Importieren"
        if source == .package { panel.allowedContentTypes = [.zip] }
        guard panel.runModal() == .OK, let url = panel.url else { return }
        let urls = panel.urls
        run {
            switch source {
            case .folder:
                try await apply("library.folder_import", ["path": url.path])
            case .files:
                let files = try await Self.selection(urls)
                try await apply("library.selected_import", ["files":files])
            case .package:
                let files = try await Self.selection(urls)
                guard let hash = files.first?["sha256"] else { throw URLError(.cannotParseResponse) }
                try await apply("library.package_import", ["path":url.path, "sha256":hash])
            }
        }
    }

    private static func selection(_ urls: [URL]) async throws -> [[String:String]] {
        try await Task.detached {
            var total = 0
            var names = Set<String>()
            guard !urls.isEmpty, urls.count <= 2000 else { throw CocoaError(.fileReadTooLarge) }
            return try urls.map { url in
                guard names.insert(url.lastPathComponent.lowercased()).inserted else {
                    throw CocoaError(.fileWriteFileExists)
                }
                let size = try url.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? 0
                guard size <= 256 * 1024 * 1024 else { throw CocoaError(.fileReadTooLarge) }
                total += size
                guard total <= 2 * 1024 * 1024 * 1024 else { throw CocoaError(.fileReadTooLarge) }
                return ["name": url.lastPathComponent, "path": url.path, "sha256": try Backend.fileHash(url)]
            }
        }.value
    }

    private func apply(_ action: String, _ arguments: LibraryRow) async throws {
        var request = arguments
        request["operation_id"] = UUID().uuidString
        guard let summary = try await backend.call(action, request) as? LibraryRow else {
            throw URLError(.cannotParseResponse)
        }
        notice = "Neu: \(summary["stored"] as? Int ?? 0) · Schon vorhanden: \(summary["duplicate"] as? Int ?? 0) · Fehler: \(summary["failed"] as? Int ?? 0)"
        try await refresh()
    }

    private func execute() {
        let text = command.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, text.count <= 400 else { return }
        run {
            let data = try await backend.submit("/api/desktop/library/command", fields: ["command":text])
            guard let reply = try JSONSerialization.jsonObject(with: data) as? LibraryRow,
                  let hits = reply["hits"] as? [LibraryRow] else { throw URLError(.cannotParseResponse) }
            if reply["action"] as? String == "organize" { try await refresh() }
            matches = hits
            if reply["ok"] as? Bool != true {
                switch reply["error"] as? String {
                case "thread_missing": error = "Der Zielthread fehlt oder ist nicht eindeutig."
                case "not_found": error = "Datei nicht gefunden."
                default: error = "Verwende „Finde …“, „Öffne …“ oder „Ordne … zu …“."
                }
            } else if reply["action"] as? String == "open", let hit = hits.first {
                try await save(hit)
            } else if reply["action"] as? String == "choose" {
                notice = "Mehrere passende Dateien. Bitte den Dateinamen genauer angeben."
            } else if reply["action"] as? String == "organize" {
                notice = "Datei zugeordnet."
            }
        }
    }

    private func save(_ row: LibraryRow) async throws {
        guard let id = row["id"] as? String, let filename = row["filename"] as? String,
              let hash = row["sha256"] as? String else { throw URLError(.cannotParseResponse) }
        let panel = NSSavePanel()
        panel.nameFieldStringValue = (filename as NSString).lastPathComponent
        guard panel.runModal() == .OK, let url = panel.url else { return }
        try await backend.download(to: url, record: id, sha256: hash)
        notice = "Kopie gespeichert unter \(url.path)"
    }
}
