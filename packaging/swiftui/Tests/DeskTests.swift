import SwiftUI

@main struct DeskTests {
    struct Failure: Error, CustomStringConvertible {
        let description: String
        init(_ text: String) { description = text }
    }
    @MainActor static func checkSidebarWidths() throws {
        let cases: [(available: CGFloat, preferred: CGFloat, count: Int, expected: CGFloat)] = [
            (950, 292, 0, 0),
            (950, 292, 1, 292),
            (950, 292, 2, 279),
            (950, 390, 2, 279),
            (700, 390, 1, 309),
            (1636, 292, 1, 292),
            (1636, 292, 2, 292),
            (1636, 100, 1, 245),
            (1636, 100, 2, 245),
            (1636, 500, 1, 390),
            (1636, 500, 2, 390)
        ]
        for test in cases {
            let width = SidebarLayout.width(available: test.available, preferred: test.preferred, count: test.count)
            let center = test.available - CGFloat(test.count) * (width + 1)
            guard width == test.expected, center >= 390 else {
                throw Failure("Seitenleisten bei \(test.available) pt und \(test.count) Panels mit Wunschbreite \(test.preferred) pt. Erwartet \(test.expected) pt, erhalten \(width) pt, Mitte \(center) pt.")
            }
        }
    }

    @MainActor static func wait(_ desk: Desk) async throws {
        for _ in 0..<600 {
            if !desk.loading {
                guard desk.error.isEmpty else { throw Failure(desk.error) }
                return
            }
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        throw Failure("Zeitüberschreitung")
    }
    @MainActor static func main() async {
        let desk = Desk()
        do {
            try checkSidebarWidths()
            guard let home = ProcessInfo.processInfo.environment["TD_SWIFT_TEST_HOME"],
                  home.hasPrefix("/private/tmp/td-swift-desk."),
                  try FileManager.default.contentsOfDirectory(atPath: home).isEmpty,
                  try Instance.claim() else { throw Failure("Testpfad fehlt") }
            _ = NSApplication.shared
            NSApp.appearance = NSAppearance(named: .darkAqua)
            desk.refresh()
            try await wait(desk)
            guard desk.online, desk.threads.isEmpty else { throw Failure("Start") }
            desk.create("Family · Arbeitsbereich", parent: nil) {}
            try await wait(desk)
            let parent = desk.id
            desk.drafts[parent] = "Die Vorschau am Schreibtisch prüfen."
            desk.create("ThreadDesk für macOS", parent: parent) {}
            try await wait(desk)
            let child = desk.id
            desk.editNote()
            desk.noteEdits[child] = "Ansicht für macOS"
            desk.saveNote()
            try await wait(desk)
            guard desk.thread.dict("context").str("notes") == "Ansicht für macOS" else { throw Failure("Notiz") }
            guard child != parent, desk.threads.count == 2 else { throw Failure("Unterthread") }
            for (type, text) in [("decision","Die gemeinsame Kopfzeile bleibt über allen Arbeitsbereichen sichtbar."),
                                 ("task","Die Navigation mit Tastatur und Maus prüfen."),
                                 ("progress","Der Fenstermagnet sitzt in der Mitte. Die Seitenleisten lassen sich in der Breite anpassen.")] {
                desk.kinds[child] = type
                desk.drafts[child] = text
                desk.post()
                try await wait(desk)
            }
            guard desk.entries.count == 3, desk.drafts[child] == nil else { throw Failure("Whiteboard") }
            let results = try await desk.backend.read("/api/desktop/search?q=Navigation") as? Fields
            guard results?.rows("entries").first?.str("thread_id") == child else { throw Failure("Suchtreffer") }
            desk.select(parent)
            try await wait(desk)
            guard desk.drafts[parent] != nil else { throw Failure("Entwurf") }
            desk.select(child)
            try await wait(desk)
            let current = try await desk.backend.call("current_thread", [:]) as? Fields
            guard current?.selfID == child else { throw Failure("Aktiver Thread") }
            let view = NSHostingView(rootView: RootView(desk: desk))
            for width in [1280, 950] {
                view.frame = NSRect(x: 0, y: 0, width: width, height: width == 950 ? 620 : 800)
                view.layoutSubtreeIfNeeded()
                try await Task.sleep(nanoseconds: 300_000_000)
                guard let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { throw Failure("Bitmap") }
                view.cacheDisplay(in: view.bounds, to: bitmap)
                try bitmap.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: home + "/desk-\(width).png"))
            }
            let tools = ToolSession(desk.backend)
            for name in ["handoff","gnom","grok"] {
                let packet = try await tools.save("export_" + name,["id":desk.id],revision:desk.revision)
                let path = packet.str("path")
                guard !path.isEmpty, FileManager.default.fileExists(atPath:path) else { throw Failure("Übergabepaket " + name) }
            }
            desk.backend.stop()
            print("Desk OK – create, parent, drafts, entries, indexed search, switch and two window sizes")
        } catch {
            desk.backend.stop()
            print("Testfehler", error)
            exit(1)
        }
    }
}
