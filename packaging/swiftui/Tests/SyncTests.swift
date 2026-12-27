import Foundation

// No launches or network. Exercise the same state and form logic used by ServerSync.
@main
struct SyncTests {
    @MainActor static func main() async throws {
        let local: [String: Any] = [
            "id": "local-conflict", "path": "thread/title", "operation_id": "resolve_known",
            "expected_current": ["lines": ["one", "two"]], "incoming": NSNull(), "current": "B & C"
        ]
        let row: [String: Any] = [
            "stamp": "verified-stamp", "path": "thread/title", "expected": "updated",
            "incoming": "B", "current": "A", "choices": ["current"]
        ]
        var snapshot: [String: Any] = [
            "thread_id": "synthetic", "config_id": "binding", "configured": true, "thread_revision": 23,
            "token_configured": true, "trashed": false, "project_id": "alpha", "local_metadata_conflicts": [local],
            "url": "https://example.invalid", "root": "/synthetic", "status": ["state": "pending"]
        ]
        var posts = [[String: String]]()
        var reads = 0
        var uncertain = false
        let model = SyncSession(id: "synthetic", read: { path in
            precondition(path == "/api/threads/synthetic/server-sync")
            reads += 1
            return snapshot
        }, submit: { path, form in
            precondition(path == "/threads/synthetic/server-sync")
            posts.append(form)
            if uncertain { throw URLError(.timedOut) }
            switch form["action"] {
            case "review_remote", "resolve_remote":
                let resolving = form["action"] == "resolve_remote"
                precondition(form["native"] == "1" && form["config_id"] == "binding")
                let review: [String: Any] = ["checked": "2026-12-27T12:00:00Z",
                    "message": resolving ? "sync.remote.resolved" : "sync.remote.checked",
                    "rows": resolving ? [] : [row]]
                return try JSONSerialization.data(withJSONObject: [
                    "thread_id":"synthetic", "config_id":"binding", "remote_review":review
                ] as [String: Any])
            case "offline":
                snapshot["config_id"] = "new-binding"
                snapshot["offline_enabled"] = form["offline"] == "on"
            case "configure":
                snapshot["root"] = form["root"]
                snapshot["config_id"] = "configured"
            case "resolve_local":
                snapshot["local_metadata_conflicts"] = []
            default: break
            }
            return Data()
        })
        await model.refresh()
        precondition(model.snapshot?.permitsRemote == true && posts.isEmpty)
        model.draft.root = "/draft"
        model.token = "not-a-credential"
        await model.refresh()
        precondition(model.draft.root == "/draft" && model.token == "not-a-credential")
        let verify = ["action":"review_remote", "native":"1", "config_id":"binding"]
        await model.send(verify)
        let remote = model.review!.rows[0]
        precondition(remote.fields("incoming", configID: "binding") == nil)
        let fields = remote.fields("current", configID: "binding")!
        precondition(fields == ["action":"resolve_remote","native":"1","stamp":"verified-stamp",
                                "choice":"current","config_id":"binding"])
        await model.send(fields)
        precondition(model.review?.rows.isEmpty == true)
        await model.send(fields)
        precondition(posts.count == 2 && !model.actionError.isEmpty)
        let choice = model.snapshot!.local[0].fields("incoming", configID: "binding")!
        precondition(choice["chosen_value"] == "null" && choice["operation_id"] == "resolve_known")
        let expected = try JSONSerialization.jsonObject(with: Data(choice["expected_current"]!.utf8))
        precondition(expected as? [String: [String]] == ["lines":["one", "two"]])
        await model.send(choice)
        precondition(model.snapshot!.local.isEmpty)
        model.offline = true
        await model.send(["action":"offline","offline":"on"])
        precondition(!model.changedElsewhere && model.draft.root == "/draft" && model.draft.offline)
        model.draft.automatic = false
        let config = model.draft.fields(token: model.token)
        precondition(config["automatic"] == nil && config["offline"] == "on")
        await model.send(config)
        precondition(model.token.isEmpty && posts.count == 5 && model.snapshot?.settings.root == "/draft")
        uncertain = true
        let before = reads
        await model.send(["action": "sync"])
        precondition(posts.count == 6 && reads == before + 2 && !model.actionError.isEmpty)
        await model.refresh()
        precondition(posts.count == 6)
        uncertain = false
        snapshot["trashed"] = true
        await model.refresh()
        await model.send(["action": "sync"])
        await model.send(["action": "lifecycle_sync","expected_revision":"22","operation_id":"stale"])
        precondition(posts.count == 6)
        await model.send(["action": "lifecycle_sync","expected_revision":"23","operation_id":"matching"])
        precondition(posts.count == 7)
        snapshot["once_state"] = "running"
        await model.refresh()
        await model.send(["action":"lifecycle_sync","expected_revision":"23","operation_id":"disabled"])
        precondition(posts.count == 7)
        snapshot["thread_id"] = "other"
        await model.refresh()
        precondition(!model.readError.isEmpty && model.review == nil)
        print("Sync checks passed")
    }
}
