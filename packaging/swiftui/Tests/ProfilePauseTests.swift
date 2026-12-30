import Foundation

@main
struct ProfilePauseTests {
    @MainActor static func main() async throws {
        var gate = ["state": "running", "profile": "local"]
        var actions = [String]()
        let model = SyncSession(id: "test", read: { _ in
            ["thread_revision": 5, "trashed": false, "configured": false,
             "status": ["state": "unconfigured"], "profile_sync": gate] as [String: Any]
        }, submit: { _, fields in
            let action = fields["action"]!
            actions.append(action)
            gate = action == "pause_profile" ? ["state": "draining", "profile": "local", "id": "p1"]
                                               : ["state": "running", "profile": "local"]
            return Data()
        })
        await model.refresh()
        await model.send(model.snapshot!.gate!.request!)
        precondition(model.snapshot!.gate!.request == nil && !model.snapshot!.allowsSync)
        gate["state"] = "paused"
        await model.refresh()
        let stale = model.snapshot!.gate!.request!
        gate["id"] = "p2"
        await model.send(stale)
        precondition(actions == ["pause_profile"])
        await model.send(model.snapshot!.gate!.request!)
        precondition(model.snapshot!.allowsSync && actions == ["pause_profile", "resume_profile"])
    }
}
