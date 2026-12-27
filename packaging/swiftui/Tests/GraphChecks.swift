// Build with Sources/{Backend,GraphView}.swift. Optional input is a graph.query JSON result.
import Foundation

@main
struct GraphChecks {
    static func main() async throws {
        try await checkRoute()
        if CommandLine.arguments.count == 2 {
            let input = try Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))
            let data = try JSONSerialization.jsonObject(with: input)
            guard let page = TDGraphPage(data), !page.nodes.isEmpty else { fatalError("graph.query") }
            validate(page)
            print("graph.query", page.nodes.count, page.links.count)
        }
        var nodes: [[String: Any]] = []
        var links: [[String: String]] = []
        for i in 0..<1000 {
            var row: [String: Any] = ["id": String(i), "title": "Knoten \(i)", "status": "active"]
            row["kind"] = i == 0 ? "project" : "task"
            row["metadata"] = ["thread_id": i == 0 ? "abc" : "../wrong"]
            nodes.append(row)
            if i > 0 && i < 750 {
                links.append(["source_id": String(i / 3), "target_id": String(i), "kind": "contains"])
            }
        }
        let lone = TDGraphPage(["nodes": [nodes[0]], "relations": []])!
        precondition(lone.byID["0"]?.thread == "abc")
        validate(lone)
        let page = TDGraphPage(["nodes": nodes, "relations": links, "next_offset": 1000, "total": 1080])!
        precondition(page.byID["1"]?.thread == nil && page.next == 1000 && page.total == 1080)
        precondition(page.neighbors["0"] == Set(["1","2"]) && page.neighbors["2"]?.contains("0") == true)
        validate(page)
        let reversed = TDGraphPage(["nodes": Array(nodes.reversed()), "relations": Array(links.reversed())])!
        precondition(page.positions() == reversed.positions())
        precondition(TDGraphPage(["nodes": [nodes[0],nodes[0]], "relations": []]) == nil)
        precondition(TDGraphPage(["error": "broken"]) == nil)
        let partial = TDGraphPage(["nodes": [nodes[0]], "relations": links, "activity_status": "unavailable"])!
        precondition(partial.activityUnavailable && partial.links.isEmpty)
        print("Graph checks passed")
    }

    static func checkRoute() async throws {
        let filter = TDGraphFilter(query: "A+B ü#&?", mode: "modified", center: "node-1", hops: 2, offset: 1000)
        let fields = URLComponents(string: filter.path)!.queryItems!
        precondition(fields.first { $0.name == "query" }?.value == filter.query)
        precondition(!filter.path.contains("+") && !filter.path.contains("#"))
        let direct = try await filter.fetch(read: { path in
            precondition(path == filter.path)
            return "direct"
        }, call: { _, _ in fatalError("unexpected fallback") })
        precondition(direct as? String == "direct")
        let large = try await filter.fetch(read: { _ in
            throw NSError(domain: "TD", code: 400, userInfo: [
                NSLocalizedDescriptionKey: "Narrow the graph query or reduce the page limit"])
        }, call: { name, args in
            precondition(name == "graph.query" && args["offset"] as? Int == 1000)
            precondition(args["query"] as? String == filter.query && args["hops"] as? Int == 2)
            return "paged"
        })
        precondition(large as? String == "paged")
        do {
            _ = try await filter.fetch(read: { _ in throw URLError(.notConnectedToInternet) },
                                       call: { _, _ in fatalError("unexpected retry") })
            fatalError("Failure disappeared")
        } catch is URLError {}
    }

    static func validate(_ graph: TDGraphPage) {
        let points = graph.positions()
        precondition(points.count == graph.nodes.count)
        var distinct = Set<String>()
        let size = CGSize(width: 720, height: 440)
        var camera = TDGraphCamera()
        camera.fit(points, in: size)
        for p in points.values {
            precondition(distinct.insert("\(p.x.rounded()),\(p.y.rounded())").inserted)
            precondition(CGRect(origin: .zero, size: size).contains(camera.screen(p)))
        }
        let point = points.values.first!
        let anchor = camera.screen(point)
        for factor: CGFloat in [1.5, 0.9, 1000, 0.0001, 1.25] {
            camera.zoom(factor, at: anchor)
            precondition(abs(camera.screen(point).x - anchor.x) < 0.0001)
            precondition(abs(camera.screen(point).y - anchor.y) < 0.0001)
        }
    }
}
