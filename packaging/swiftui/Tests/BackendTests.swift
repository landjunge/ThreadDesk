import Foundation

/// Compile together with Sources/Backend.swift in a temporary test bundle containing
/// Resources/bin/ThreadDeskServer. Never run these mutations in a user workspace.
@main
struct BackendTests {
    static func main() async throws {
        guard let test = ProcessInfo.processInfo.environment["TD_SWIFT_TEST_HOME"],
              test.hasPrefix("/private/tmp/td-swift-backend."),
              try FileManager.default.contentsOfDirectory(atPath: test).isEmpty else {
            throw NSError(domain: "Isolated empty test home required", code: 1)
        }
        let backend = Backend()
        defer { backend.stop() }
        for address in ["http://localhost:9000", "http://127.0.0.1:0", "http://127.0.0.1:80/path",
                        "http://127.0.0.1:1234@localhost", "http://127.0.0.1:99999"] {
            precondition((try? Backend.readyURL("THREADDESK_URL " + address)) == nil)
        }
        try await backend.start()
        let (url, cookies) = try backend.page("/?lang=de")
        precondition(url.host == "127.0.0.1" && cookies.count == 1 && cookies[0].isHTTPOnly)
        for path in ["https://example.com", "//example.com", "/\\example.com", "relative"] {
            precondition((try? backend.page(path)) == nil)
        }
        let created = try await backend.call("thread_manage", [
            "action": "create", "expected_revision": 0,
            "data": ["title": "Swift-Test", "parent_thread_id": NSNull()] as [String: Any]
        ]) as! [String: Any]
        let thread = created["thread"] as! [String: Any]
        let id = thread["id"] as! String
        let rows = try await backend.call("list_threads", [:]) as! [[String: Any]]
        precondition(rows.contains { $0["id"] as? String == id })
        let text = String(repeating: "Welt 🌍 e\u{301}\n", count: 4100)
        let note: [String: Any] = [
            "id": id, "action": "set_note", "expected_revision": thread["revision"]!,
            "data": ["text": text, "append": false] as [String: Any]
        ]
        _ = try await backend.call("thread_manage", note)
        do {
            _ = try await backend.call("thread_manage", note)
            preconditionFailure("Stale revision accepted")
        } catch { }
        let fresh = try await backend.call("get_thread", ["id": id]) as! [String: Any]
        precondition((fresh["notes"] as! String).contains(text.trimmingCharacters(in: .newlines)))
        let entry: [String: Any] = [
            "id": id, "actor": "Test", "actor_type": "human", "entry_type": "note",
            "expected_revision": fresh["revision"]!, "content": "Whiteboard-Test",
            "operation_id": UUID().uuidString
        ]
        _ = try await backend.call("whiteboard.append", entry)
        _ = try await backend.call("whiteboard.append", entry)
        let page = try await backend.call("whiteboard.list", ["id": id]) as! [String: Any]
        let items = page["items"] as! [[String: Any]]
        precondition(items.filter { $0["content"] as? String == "Whiteboard-Test" }.count == 1)
        _ = try await backend.read("/api/threads/\(id)/stand")
        _ = try await backend.call("graph.query", ["limit": 1000])
        backend.stop()
        precondition((try? backend.page("/")) == nil)
        try await backend.start()
        _ = try await backend.call("get_thread", ["id": id])
        print("BackendTests OK")
    }
}
