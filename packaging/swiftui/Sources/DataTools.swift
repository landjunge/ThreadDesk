import SwiftUI
import UniformTypeIdentifiers

struct DataTools: View {
    let backend: Backend
    private let busyChanged: (Bool) -> Void

    init(backend: Backend, busyChanged: @escaping (Bool) -> Void = { _ in }) {
        self.backend = backend
        self.busyChanged = busyChanged
    }

    @Environment(\.dismiss) private var dismiss
    @State private var profiles: [Profile] = []
    @State private var selected = ""
    @State private var busy = false
    @State private var message = ""
    @State private var error = ""
    @State private var archive: Archive?
    @State private var library = false

    private struct Profile: Identifiable {
        let id: String
        let date: String
        let storage: String
    }

    private struct Archive: Identifiable {
        let url: URL
        let id: String
        let count: Int
    }

    var body: some View {
        VStack(spacing: 16) {
            Picker("Bereich", selection: $library) {
                Text("Sicherung und Profile").tag(false)
                Text("Bibliothek und Import").tag(true)
            }.pickerStyle(.segmented).frame(maxWidth: 420).disabled(busy)
            if library {
                LibraryTools(backend: backend, busy: $busy)
            } else {
                ScrollView {
                    VStack(alignment: .leading, spacing: 18) {
                        Label("Datensicherung", systemImage: "externaldrive").font(.title2.bold())
                        Text("Die ZIP-Datei enthält die privaten Daten des geöffneten Arbeitsbereichs. Bewahre sie an einem geschützten Ort auf.")
                            .foregroundStyle(.secondary)
                        HStack(spacing: 12) {
                            Button("Sicherung speichern …", action: save)
                            Button("Sicherung wiederherstellen …", action: choose)
                            if busy { ProgressView().controlSize(.small) }
                        }
                        if !message.isEmpty { Text(message).textSelection(.enabled) }
                        if !error.isEmpty { Text(error).foregroundStyle(.orange).textSelection(.enabled) }
                        Divider()
                        Text("Arbeitsbereiche").font(.headline)
                        profileRow("Ursprünglicher Arbeitsbereich", subtitle: "Original", id: nil)
                        ForEach(profiles) { profile in
                            Divider()
                            profileRow("Sicherung vom " + profile.date,
                                       subtitle: profile.storage + " · " + profile.id, id: profile.id)
                        }
                    }.frame(maxWidth: 780, alignment: .leading).padding(20).disabled(busy)
                }
            }
        }
        .padding(16)
        .onChange(of: busy, perform: busyChanged)
        .task {
            do { try await load() } catch { self.error = error.localizedDescription }
        }
        .alert(item: $archive) { item in
            Alert(title: Text("Als neuen Arbeitsbereich öffnen?"),
                  message: Text("\(item.url.lastPathComponent) enthält \(item.count) Dateien. Der aktuelle Arbeitsbereich bleibt erhalten. Du kannst jederzeit zurückwechseln."),
                  primaryButton: .default(Text("Wiederherstellen")) {
                      run {
                          try await backend.restoreBackup(item.url, expectedDigest: item.id)
                          dismiss()
                      }
                  }, secondaryButton: .cancel(Text("Abbrechen")))
        }
    }

    private func profileRow(_ title: String, subtitle: String, id: String?) -> some View {
        let active = id.map { $0 == selected } ?? !profiles.contains { $0.id == selected }
        return HStack {
            VStack(alignment: .leading, spacing: 4) {
                Text(title)
                Text(subtitle).font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
            }
            Spacer()
            if active {
                Label("Geöffnet", systemImage: "checkmark.circle").foregroundStyle(.green)
            } else {
                Button("Öffnen") {
                    run {
                        if let id { try await backend.submit("/data/profile", fields: ["name":id]) }
                        else { try await backend.submit("/data/original", fields: [:]) }
                        dismiss()
                    }
                }
            }
        }
    }

    private func load() async throws {
        guard let result = try await backend.call("profiles.list", [:]) as? [String: Any],
              let active = result["active"] as? String,
              let rows = result["profiles"] as? [[String: Any]] else { throw URLError(.cannotParseResponse) }
        selected = active
        profiles = try rows.map { row in
            guard let name = row["name"] as? String else { throw URLError(.cannotParseResponse) }
            let stamp = row["created_at"] as? String ?? ""
            let label = ISO8601DateFormatter().date(from: stamp)?.formatted(date: .numeric, time: .shortened)
            return Profile(id: name, date: label ?? stamp, storage: (row["backend"] as? String ?? "").uppercased())
        }
    }

    private func run(_ action: @escaping @MainActor () async throws -> Void) {
        guard !busy else { return }
        busy = true
        message = ""
        error = ""
        Task { @MainActor in
            defer { busy = false }
            do { try await action() } catch { self.error = error.localizedDescription }
        }
    }

    private func save() {
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.zip]
        panel.nameFieldStringValue = "ThreadDesk-backup.zip"
        guard panel.runModal() == .OK, let target = panel.url else { return }
        run {
            try await backend.download(to: target)
            message = "Sicherung geprüft und gespeichert unter \(target.path)"
        }
    }

    private func choose() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.zip]
        panel.canChooseDirectories = false
        guard panel.runModal() == .OK, let file = panel.url else { return }
        run {
            let report = try await backend.verifyBackup(file)
            archive = Archive(url: file, id: report.digest, count: report.files)
        }
    }
}
