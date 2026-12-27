import Foundation

/// Runs against the packaged server with a newly created, empty test home only.
@main
struct DataTests {
    private static func check(_ condition: Bool, _ label: String) throws {
        if !condition { throw NSError(domain: "DataTests", code: 1, userInfo: [NSLocalizedDescriptionKey: label]) }
    }

    static func main() async {
        do {
            try await exercise()
            print("DataTests OK")
        } catch {
            print("DataTests failed: \(error)")
            exit(1)
        }
    }

    static func exercise() async throws {
        let fm = FileManager.default
        guard let home = ProcessInfo.processInfo.environment["TD_SWIFT_TEST_HOME"],
              home.hasPrefix("/private/tmp/td-swift-data."), try fm.contentsOfDirectory(atPath: home).isEmpty,
              URL(fileURLWithPath: home).deletingLastPathComponent().path == "/private/tmp",
              try URL(fileURLWithPath: home).resourceValues(forKeys: [.isSymbolicLinkKey]).isSymbolicLink == false
        else { throw URLError(.noPermissionsToReadFile) }
        let folder = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try fm.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? fm.removeItem(at: folder) }
        let backend = Backend()
        try await backend.start()
        defer { backend.stop() }
        typealias Row = [String: Any]
        for path in ["https://example.com/", "//127.0.0.1:8080/", "/\\example.com/"] {
            let refused = try? await backend.submit(path, fields: [:])
            try check(refused == nil, "foreign target")
        }
        let title = "Daten + Prüfung & Auswahl"
        _ = try await backend.call("thread_manage", ["action":"create", "expected_revision":0,
            "data":["title":title, "parent_thread_id":NSNull()] as Row])
        let source = try await backend.reloadSession()
        let backup = folder.appendingPathComponent("Sicherung.zip")
        try await backend.download(to: backup)
        let report = try await backend.verifyBackup(backup)
        try check(report.files > 0, "archive")
        let rejected: Void? = try? await backend.restoreBackup(backup, expectedDigest: "stale")
        try check(rejected == nil, "stale digest")
        try await backend.restoreBackup(backup, expectedDigest: report.digest)
        let restored = try await backend.reloadSession()
        try check(restored != source, "separate profile")
        let listing = try await backend.call("profiles.list", [:]) as? Row
        guard let active = listing?["active"] as? String else { throw URLError(.cannotParseResponse) }
        let rows = try await backend.call("list_threads", [:]) as? [Row]
        try check(rows?.contains { $0["title"] as? String == title } == true, "restored thread")
        try await backend.submit("/data/original", fields: [:])
        try check(try await backend.reloadSession() == source, "original")
        try await backend.submit("/data/profile", fields: ["name":active])
        try check(try await backend.reloadSession() == restored, "reopen")
        guard let item = rows?.first(where: { $0["title"] as? String == title }),
              let key = item["id"] as? String, let revision = item["revision"] as? Int else {
            throw URLError(.cannotParseResponse)
        }
        let moveID = UUID().uuidString
        let move = try await backend.call("trash.move", ["kind":"thread", "object_id":key,
            "expected_revision":revision, "operation_id":moveID]) as? Row
        guard let entry = move?["entry"] as? Row, let trashID = entry["trash_id"] as? String,
              let generation = entry["generation"] as? Int, let rev = entry["revision"] as? Int else {
            throw URLError(.cannotParseResponse)
        }
        let receipt = try await backend.call("trash.operation", ["operation_id":moveID]) as? Row
        try check(receipt?["found"] as? Bool == true, "move receipt")
        _ = try await backend.call("trash.restore", ["trash_id":trashID, "generation":generation,
            "expected_revision":rev, "operation_id":UUID().uuidString])
        _ = try await backend.call("get_thread", ["id":key])
        let sample = folder.appendingPathComponent("Prüfung.txt")
        try Data("Bühnentechnik".utf8).write(to: sample)
        let hash = try Backend.fileHash(sample)
        let imported = try await backend.call("library.selected_import", ["operation_id":UUID().uuidString,
            "files":[["path":sample.path,"name":sample.lastPathComponent,"sha256":hash]]]) as? Row
        try check(imported?["stored"] as? Int == 1, "selected import")
        let reindexID = UUID().uuidString
        _ = try await backend.call("library_manage", ["action":"reindex", "operation_id":reindexID])
        let verified = try await backend.call("library_query", ["action":"operation", "operation_id":reindexID]) as? Row
        try check(verified?["found"] as? Bool == true, "library operation receipt")
        let library = try await backend.read("/api/desktop/library") as? Row
        guard let records = library?["records"] as? [Row], let id = records.first?["id"] as? String
        else { throw URLError(.cannotParseResponse) }
        let data = try await backend.submit("/api/desktop/library/command", fields: ["command":"Finde Prüfung"])
        let search = try JSONSerialization.jsonObject(with: data) as? Row
        try check((search?["hits"] as? [Row])?.first?["id"] as? String == id, "library search")
        let copy = folder.appendingPathComponent("Kopie.txt")
        try await backend.download(to: copy, record:id, sha256:hash)
        try check(try Backend.fileHash(copy) == hash, "copy")
        let originals = folder.appendingPathComponent("Originale")
        try fm.createDirectory(at: originals, withIntermediateDirectories: false)
        try Data("Ordnerimport".utf8).write(to: originals.appendingPathComponent("Plan.txt"))
        let fromFolder = try await backend.call("library.folder_import", [
            "operation_id":UUID().uuidString, "path": originals.path
        ]) as? Row
        try check(fromFolder?["stored"] as? Int == 1, "folder import")
        try Data("Nachtrag".utf8).write(to: originals.appendingPathComponent("Nachtrag.txt"))
        let resumed = try await backend.call("library.journal_resume", ["operation_id":UUID().uuidString]) as? Row
        try check(resumed?["stored"] as? Int == 1, "folder resume")
        let package = folder.appendingPathComponent("Paket.zip")
        try Data("Paketinhalt".utf8).write(to: originals.appendingPathComponent("Liste.txt"))
        let zip = Process()
        zip.executableURL = URL(fileURLWithPath: "/usr/bin/zip")
        zip.currentDirectoryURL = originals
        zip.arguments = ["-q", package.path, "Liste.txt"]
        try zip.run()
        zip.waitUntilExit()
        try check(zip.terminationStatus == 0, "test archive")
        let fromZip = try await backend.call("library.package_import", [
            "operation_id":UUID().uuidString, "path":package.path, "sha256":try Backend.fileHash(package)
        ]) as? Row
        try check(fromZip?["stored"] as? Int == 1, "package import")
    }
}
