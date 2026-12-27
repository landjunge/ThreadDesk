import SwiftUI
import JavaScriptCore

@main
struct ShowboxTests {
    @MainActor static func main() async throws {
        guard let temp = ProcessInfo.processInfo.environment["TD_SWIFT_TEST_HOME"] else { exit(2) }
        let root = URL(fileURLWithPath: CommandLine.arguments[1])
        NSApplication.shared.setActivationPolicy(.prohibited)
        NSApp.finishLaunching()
        let library = ShowboxLibrary(directory: root)
        print("Chapters", library.chapters.count, "films", library.films.count)
        guard library.chapters.count == 9, library.films.count >= 155 else {
            print(library.scene.exception?.toString() ?? "missing data")
            exit(1)
        }
        let test = URL(fileURLWithPath: temp)
        guard ShowboxLibrary.isolated else { exit(2) }
        let project = test.appendingPathComponent("projekt.json")
        let fixture = #"{"app":"threaddesk","seite":"links","kampagne":"test","version":"v1","format":1,"dauer_ms":4000,"medien":{},"ebenen":[{"typ":"text","text":"Test","einblendung_ms":500},null,null]}"#
        try Data(fixture.utf8).write(to:project)
        let archive = test.appendingPathComponent("show.zip")
        let zip = Process()
        zip.executableURL = URL(fileURLWithPath:"/usr/bin/zip")
        zip.arguments = ["-q","-j",archive.path,project.path]
        try zip.run()
        zip.waitUntilExit()
        let campaign = try await ShowboxCampaign.load("links", archive:archive, resources:root)
        guard campaign.project.ebenen.first??.opacity(at:250) == 0.5,
              (try? await ShowboxCampaign.load("rechts",archive:archive,resources:root)) == nil,
              (try? await ShowboxCampaign.load("links",archive:nil,resources:root)) == nil else { exit(3) }
        print("Isolated campaign import OK")
        var failed = false
        library.scene.exceptionHandler = { _, error in print(error?.toString() ?? "bad frame"); failed = true }
        let start = Date()
        for (i,film) in library.films.enumerated() {
            guard let frame = library.frame(film,time:0.48), !failed else { print(film); exit(1) }
            if [0,20,80,150].contains(i) {
                try NSBitmapImageRep(cgImage:frame).representation(using:.png,properties:[:])?
                    .write(to:test.appendingPathComponent("film-\(i).png"))
            }
        }
        print("Showbox renderer OK", Date().timeIntervalSince(start))
    }
}
