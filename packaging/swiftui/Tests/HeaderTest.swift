// Build with Sources/FamilyHeader.swift and Sources/FamilyMagnet.swift. Copy Assets
// beside the test binary as ProductHeader. Set TD_SWIFT_TEST_HOME to a fresh temp directory.
import SwiftUI

private func check(_ condition: Bool, line: Int = #line) {
    if !condition {
        FileHandle.standardError.write(Data("Header check failed on line \(line)\n".utf8))
        exit(1)
    }
}

@main
struct HeaderTest {
    @MainActor static func main() throws {
        guard let test = ProcessInfo.processInfo.environment["TD_SWIFT_TEST_HOME"] else { throw CocoaError(.fileNoSuchFile) }
        let root = URL(fileURLWithPath: test)
        NSApplication.shared.setActivationPolicy(.prohibited)
        NSApp.finishLaunching()
        let assets = root.appendingPathComponent("ProductHeader")
        check(HeaderProduct.allCases.count == 6)
        for product in HeaderProduct.allCases {
            check(product.icon(resources: assets)?.size == NSSize(width: 36, height: 36))
        }
        let directory = root.appendingPathComponent(UUID().uuidString)
        let app = directory.appendingPathComponent("ThreadDesk.app")
        let binary = app.appendingPathComponent("Contents/MacOS/ThreadDesk")
        let fm = FileManager.default
        try fm.createDirectory(at: binary.deletingLastPathComponent(), withIntermediateDirectories: true)
        defer { try? fm.removeItem(at: directory) }
        let plist = try PropertyListSerialization.data(fromPropertyList: [
            "CFBundleIdentifier": "de.netzwerkpunkt.threaddesk.tauri", "CFBundleExecutable": "ThreadDesk",
            "CFBundleShortVersionString": "0.2.2"], format: .xml, options: 0)
        try plist.write(to: app.appendingPathComponent("Contents/Info.plist"))
        try Data().write(to: binary)
        try fm.setAttributes([.posixPermissions: 0o700], ofItemAtPath: binary.path)
        check(HeaderProduct.threaddesk.installedVersion(at: app) == "0.2.2")
        check(HeaderProduct.kiros.installedVersion(at: app) == nil)
        check(HeaderBroker.run(.kiros, home: directory) == .failed)
        let store = FamilyMagnetStore(directory: directory.appendingPathComponent("magnet"))
        let bounds = NSRect(x: 3, y: 1, width: 820, height: 640)
        let shared = try store.join(at: bounds, hasPeers: false)
        let copy = try store.join(at: .zero, hasPeers: true)
        check(shared == copy && copy.frame?.rect == bounds)
        let disabled = try store.toggle(using: bounds)
        check(!disabled.enabled && disabled.frame == nil)
        let report = Data(#"{"success":true,"active_product":"kiros","visible_family_windows":1,"actual_outer_bounds":{"x":0,"y":1,"width":820,"height":680}}"#.utf8)
        let stub = directory.appendingPathComponent(".local/bin/kirabridge")
        try fm.createDirectory(at: stub.deletingLastPathComponent(), withIntermediateDirectories: true)
        let script = """
        #!/bin/sh
        test "$*" = "--principal local family switch kiros --source-pid \(ProcessInfo.processInfo.processIdentifier)" || exit 1
        echo '\(String(decoding: report, as: UTF8.self))'
        """
        try Data(script.utf8).write(to: stub)
        try fm.setAttributes([.posixPermissions: 0o700], ofItemAtPath: stub.path)
        check(HeaderBroker.run(.kiros, home: directory) == .focused)
        check(HeaderBroker.receipt(report, success: true, target: .kiros) == .focused)
        check(HeaderBroker.receipt(report, success: false, target: .kiros) == .uncertain)
        check(HeaderBroker.receipt(report, success: true, target: .kirabridge) == .uncertain)
        check(HeaderBroker.receipt(Data(), success: true, target: .kiros) == .uncertain)
        check(HeaderProduct.Version("0.8.0rc84")! < HeaderProduct.Version("0.8.0rc103")!)
        let view = NSHostingView(rootView: FamilyHeader(local: true, server: false, busy: false, reload: {}))
        for width in [820, 1440] {
            view.frame = NSRect(x: 0, y: 0, width: width, height: 100)
            view.layoutSubtreeIfNeeded()
            guard let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { throw CocoaError(.fileReadUnknown) }
            view.cacheDisplay(in: view.bounds, to: bitmap)
            check(view.fittingSize.height == 100)
            try bitmap.representation(using: .png, properties: [:])?.write(to: root.appendingPathComponent("test-\(width).png"))
        }
        print("Header fixture passed")
    }
}
