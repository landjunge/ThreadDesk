import SwiftUI
import CoreImage

// ProductHeader artwork and compatible published release selection follow
// KiraBridge 7c9059fe, FamilyShell.swift and FamilyIconInstaller.swift.
enum HeaderProduct: String, CaseIterable {
    case kirabridge, threaddesk, fourAllPass = "4allpass", tollgate, authority = "agent-authority", kiros

    var name: String {
        switch self {
        case .kirabridge: return "KiraBridge"
        case .threaddesk: return "ThreadDesk"
        case .fourAllPass: return "4AllPass"
        case .tollgate: return "TollGate"
        case .authority: return "Agent Authority"
        case .kiros: return "KirOS"
        }
    }

    var app: URL { URL(fileURLWithPath: "/Applications").appendingPathComponent(name + ".app") }

    func installedVersion(at url: URL) -> String? {
        guard url.resolvingSymlinksInPath().standardizedFileURL == url.standardizedFileURL,
              let data = try? Data(contentsOf: url.appendingPathComponent("Contents/Info.plist")),
              let info = try? PropertyListSerialization.propertyList(from: data, format: nil) as? [String: Any],
              let identifier = info["CFBundleIdentifier"] as? String,
              identifier == FamilyWindowMagnet.bundleIDs[rawValue],
              let binary = info["CFBundleExecutable"] as? String,
              !binary.isEmpty, !binary.contains("/"), binary != ".", binary != ".." else { return nil }
        let executable = url.appendingPathComponent("Contents/MacOS").appendingPathComponent(binary)
        guard (try? executable.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true,
              FileManager.default.isExecutableFile(atPath: executable.path) else { return nil }
        return (info["KiraBridgeVersion"] ?? info["CFBundleShortVersionString"]) as? String ?? ""
    }

    func icon(resources: URL?) -> NSImage? {
        let file = self == .kiros ? "KirOS.png" : "np-appbar-\(rawValue)-dark-256.png"
        guard let url = resources?.appendingPathComponent(file), let image = NSImage(contentsOf: url) else { return nil }
        return Self.framedArtwork(self == .tollgate ? Self.tollGateArtwork(image) : image, id: rawValue)
    }

    // Top-left source rectangles exclude baked-in borders and compensate for
    // different lettering margins in the pinned 256-unit product artwork.
    private static let artwork: [String: (NSRect, String)] = [
        "kirabridge": (NSRect(x: 40, y: 64, width: 166, height: 147), "fc63ad"),
        "threaddesk": (NSRect(x: 52, y: 60, width: 150, height: 144), "b99cff"),
        "4allpass": (NSRect(x: 42, y: 48, width: 170, height: 159), "6be4f2"),
        "tollgate": (NSRect(x: 51, y: 62, width: 148, height: 144), "e77745"),
        "agent-authority": (NSRect(x: 24, y: 55, width: 199, height: 157), "3b78fc"),
        "kiros": (NSRect(x: 29, y: 73, width: 197, height: 158), "50e18f")
    ]

    // Map the G's source orange (#eea258) to the brand frame (#e77745).
    // Weight the correction by red minus blue so the white T, neutral mesh
    // and antialiased edges keep their original luminance on neutral pixels.
    private static func tollGateArtwork(_ image: NSImage) -> NSImage {
        guard let source = image.cgImage(forProposedRect: nil, context: nil, hints: nil),
              let space = CGColorSpace(name: CGColorSpace.sRGB) else { return image }
        let corrected = CIImage(cgImage: source).applyingFilter("CIColorMatrix", parameters: [
            "inputRVector": CIVector(x: 143/150, y: 0, z: 7/150, w: 0),
            "inputGVector": CIVector(x: -43/150, y: 1, z: 43/150, w: 0),
            "inputBVector": CIVector(x: -19/150, y: 0, z: 169/150, w: 0)
        ])
        let context = CIContext(options: [.workingColorSpace: space, .outputColorSpace: space])
        guard let rendered = context.createCGImage(corrected, from: corrected.extent) else { return image }
        return NSImage(cgImage: rendered, size: image.size)
    }

    private static func framedArtwork(_ image: NSImage, id: String) -> NSImage? {
        guard let (crop, color) = artwork[id] else { return nil }
        image.size = NSSize(width: 256, height: 256)
        let source = NSRect(x: crop.minX, y: image.size.height - crop.maxY,
                            width: crop.width, height: crop.height)
        let edge = CGFloat(2)
        return NSImage(size: NSSize(width: 36, height: 36), flipped: false) { rect in
            headerColor(color).setFill()
            rect.fill()
            image.draw(in: rect.insetBy(dx: edge, dy: edge), from: source, operation: .sourceOver, fraction: 1)
            return true
        }
    }

    var repository: String { name.replacingOccurrences(of: " ", with: "") }
    enum Failure: Error { case network, unavailable }

    // Numeric components with an optional release candidate. A final version
    // sorts after its RCs. Never infer order for unrecognized version schemes.
    struct Version: Comparable {
        let numbers: [Int]
        let rc: Int?
        init?(_ value: String) {
            let pattern = #"^v?([0-9]+)\.([0-9]+)\.([0-9]+)(?:-?rc\.?([0-9]+))?$"#
            let input = value as NSString
            guard let match = try? NSRegularExpression(pattern: pattern).firstMatch(
                in: value, range: NSRange(location: 0, length: input.length)) else { return nil }
            let values = (1...3).compactMap { Int(input.substring(with: match.range(at: $0))) }
            guard values.count == 3 else { return nil }
            numbers = values
            if match.range(at: 4).location == NSNotFound { rc = nil }
            else {
                guard let number = Int(input.substring(with: match.range(at: 4))), number < Int.max else { return nil }
                rc = number
            }
        }
        static func < (lhs: Self, rhs: Self) -> Bool {
            if lhs.numbers != rhs.numbers { return lhs.numbers.lexicographicallyPrecedes(rhs.numbers) }
            return (lhs.rc ?? Int.max) < (rhs.rc ?? Int.max)
        }
    }

    struct Release: Decodable {
        let tag_name: String
        let draft: Bool
        let published_at: String?
        let assets: [Asset]
    }
    struct Asset: Decodable {
        let name: String
        let digest: String?
        let size: Int
        let browser_download_url: URL
    }
    struct Package {
        let tag: String
        let version: Version
        let asset: Asset
        let sha256: String
    }

    func select(_ releases: [Release]) throws -> Package {
        #if arch(arm64)
        let chip = "AppleSilicon", cpu = "aarch64"
        #else
        let chip = "Intel", cpu = "x64"
        #endif
        var best: Package?
        for release in releases where !release.draft && release.published_at != nil {
            let tag = release.tag_name
            guard let version = Version(tag), best.map({ version > $0.version }) ?? true else { continue }
            let number = tag.hasPrefix("v") ? String(tag.dropFirst()) : tag
            let stem = name.replacingOccurrences(of: " ", with: "-")
            var filenames = ["\(stem)-\(number)-macOS-\(chip).zip", "\(stem)-macOS-\(chip).dmg",
                             "\(stem)-\(number)-macOS-\(chip).dmg", "\(stem)_\(number)_\(cpu).dmg",
                             "\(stem)-\(chip).zip"]
            // The KiraBridge DMG can contain a bootstrapper. Take only the native desktop bundle.
            if repository == "KiraBridge" {
                filenames = ["KiraBridge-macOS-\(chip).tar.gz"]
                if chip == "Intel" { filenames.append("KiraBridge-macos.tar.gz") }
            }
            guard let asset = filenames.compactMap({ file in release.assets.first { $0.name == file } }).first,
                  asset.browser_download_url.absoluteString ==
                    "https://github.com/landjunge/\(repository)/releases/download/\(tag)/\(asset.name)",
                  let digest = asset.digest, digest.range(of: "^sha256:[a-f0-9]{64}$", options: .regularExpression) != nil,
                  (1...536870912).contains(asset.size) else { continue }
            best = Package(tag: tag, version: version, asset: asset, sha256: String(digest.dropFirst(7)))
        }
        guard let best else { throw Failure.unavailable }
        return best
    }

    func latest() async throws -> Package {
        var releases: [Release] = []
        var page = 1
        while true {
            let url = URL(string: "https://api.github.com/repos/landjunge/\(repository)/releases?per_page=100&page=\(page)")!
            let request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 25)
            let (data, response) = try await URLSession.shared.data(for: request)
            guard (response as? HTTPURLResponse)?.statusCode == 200, response.url?.host == "api.github.com"
            else { throw Failure.network }
            let rows = try JSONDecoder().decode([Release].self, from: data)
            releases += rows
            if rows.count < 100 { break }
            page += 1
        }
        return try select(releases)
    }

}

private func headerColor(_ hex: String) -> NSColor {
    let v = UInt64(hex, radix: 16) ?? 0
    return NSColor(srgbRed: Double(v >> 16 & 255) / 255, green: Double(v >> 8 & 255) / 255,
                   blue: Double(v & 255) / 255, alpha: 1)
}

private func adaptiveHeader(_ dark: String, _ light: String) -> Color {
    Color(nsColor: NSColor(name: nil) { appearance in
        headerColor(appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua ? dark : light)
    })
}

// Same direct source PID, bounded stdout and receipt as tauri/src-tauri/src/family_switch.rs.
// No automatic retries or fallback launch after an ambiguous broker result.
enum HeaderBroker {
    enum Result { case focused, failed, uncertain }

    private struct Receipt: Decodable {
        let success: Bool
        let execution_outcome_unknown: Bool?
        let active_product: String?
        let visible_family_windows: Int?
        let actual_outer_bounds: [String: Double]?
        let error: Failure?
        struct Failure: Decodable { let code: String; let message: String }
    }

    static func receipt(_ data: Data, success: Bool, target: HeaderProduct) -> Result {
        guard data.count <= 65536, let value = try? JSONDecoder().decode(Receipt.self, from: data) else {
            return .uncertain
        }
        if !success && !value.success && value.execution_outcome_unknown == false && value.error != nil {
            return .failed
        }
        guard success, value.success, value.execution_outcome_unknown != true, value.error == nil,
              value.active_product == target.rawValue, value.visible_family_windows == 1,
              let bounds = value.actual_outer_bounds, bounds["x"] != nil, bounds["y"] != nil,
              let width = bounds["width"], width > 0, let height = bounds["height"], height > 0 else {
            return .uncertain
        }
        return .focused
    }

    static func run(_ target: HeaderProduct, home: URL) -> Result {
        let process = Process(), pipe = Pipe()
        process.executableURL = home.appendingPathComponent(".local/bin/kirabridge")
        process.arguments = ["--principal", "local", "family", "switch", target.rawValue,
                             "--source-pid", String(ProcessInfo.processInfo.processIdentifier)]
        process.standardInput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        process.standardOutput = pipe
        do { try process.run() } catch { return .failed }
        var data = Data()
        let input = pipe.fileHandleForReading
        do {
            while let chunk = try input.read(upToCount: 8192), !chunk.isEmpty {
                if data.count <= 65536 { data.append(chunk) }
            }
        } catch { try? input.close(); process.waitUntilExit(); return .uncertain }
        process.waitUntilExit()
        return receipt(data, success: process.terminationStatus == 0, target: target)
    }
}

private let headerIsolated = ProcessInfo.processInfo.environment["TD_SWIFT_TEST_HOME"] != nil

@MainActor
private final class HeaderState: ObservableObject {
    @Published var installed: [HeaderProduct: String] = [:]
    @Published var releases: [HeaderProduct: HeaderProduct.Package] = [:]
    @Published var magnetEnabled: Bool?
    @Published var notice = ""
    var magnet: FamilyWindowMagnet?
    weak var window: NSWindow?
    private var uncertain: Set<HeaderProduct> = []
    private var switching: HeaderProduct?
    private var nextLookup: [HeaderProduct: Date] = [:]

    func connect(_ host: NSWindow) {
        host.titleVisibility = .hidden
        guard !headerIsolated, window !== host else { return }
        window = host
        let controller = FamilyWindowMagnet(window: host, initialFrame: host.frame,
                                            hasPeers: FamilyWindowMagnet.hasRunningPeers())
        magnet = controller
        magnetEnabled = controller.state?.enabled
        controller.onStateChange = { [weak self] in self?.magnetEnabled = $0?.enabled }
    }

    func switchTo(_ product: HeaderProduct) {
        guard !headerIsolated, switching == nil else { return }
        if product == .threaddesk {
            notice = ""
            window?.makeKeyAndOrderFront(nil)
            return
        }
        let unclear = "Wechsel unklar. Fenster von \(product.name) prüfen."
        guard !uncertain.contains(product) else { notice = unclear; return }
        switching = product
        notice = "Wechsel zu \(product.name) …"
        let timeout = Task {
            try? await Task.sleep(nanoseconds: 30_000_000_000)
            if !Task.isCancelled { notice = unclear }
        }
        Task {
            let result = await Task.detached {
                HeaderBroker.run(product, home: FileManager.default.homeDirectoryForCurrentUser)
            }.value
            timeout.cancel()
            switching = nil
            switch result {
            case .focused: notice = ""
            case .failed: notice = "\(product.name) konnte nicht geöffnet werden."
            case .uncertain: uncertain.insert(product); notice = unclear
            }
        }
    }

    func update(_ product: HeaderProduct) -> String? {
        guard let installed = installed[product], let version = HeaderProduct.Version(installed),
              let latest = releases[product], latest.version > version else { return nil }
        return latest.tag
    }

    func monitor() async {
        guard !headerIsolated else { return }
        while !Task.isCancelled {
            var current: [HeaderProduct: String] = [:]
            for product in HeaderProduct.allCases {
                current[product] = product.installedVersion(at: product.app)
            }
            if installed != current { installed = current }
            // Only metadata for compatible published packages, once per hour at most.
            for product in current.keys where (nextLookup[product] ?? .distantPast) <= Date() {
                nextLookup[product] = Date().addingTimeInterval(3600)
                Task { [weak self] in
                    let result = try? await product.latest()
                    self?.releases[product] = result
                }
            }
            try? await Task.sleep(nanoseconds: 3_000_000_000)
        }
    }
}

private struct HeaderWindow: NSViewRepresentable {
    let state: HeaderState
    final class Probe: NSView {
        weak var owner: HeaderState?
        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            DispatchQueue.main.async { [weak self] in
                guard let self, let window = self.window else { return }
                self.owner?.connect(window)
            }
        }
    }
    func makeNSView(context: Context) -> Probe {
        let probe = Probe()
        probe.owner = state
        return probe
    }
    func updateNSView(_ nsView: Probe, context: Context) {}
}

private struct HeaderLight: View {
    let title: String
    let online: Bool?
    let busy: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        let status = online.map { $0 ? (busy ? "aktiv" : "online") : "offline" } ?? "unbekannt"
        let tint = online.map { $0 ? adaptiveHeader("7bdaa7", "246943") : adaptiveHeader("f49b9b", "963737") }
            ?? adaptiveHeader("afb6c1", "5b6370")
        VStack(spacing: 0) {
            TimelineView(.animation(minimumInterval: 1 / 24, paused: reduceMotion || online != true)) { context in
                let phase = context.date.timeIntervalSinceReferenceDate * 2 * Double.pi / (busy ? 1.7 : 3.2)
                Ellipse().fill(tint).frame(width: 14.5, height: 15)
                    .opacity(reduceMotion || online != true ? 1 : 0.725 + 0.275 * cos(phase))
            }.frame(width: 15, height: 28)
            Text(title).font(.system(size: 10)).foregroundColor(.secondary).frame(height: 13)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("ThreadDesk · \(title) · \(status)")
        .help("ThreadDesk · \(title) · \(status)")
    }
}

private struct HeaderName: View {
    let product: HeaderProduct
    let action: () -> Void
    @State private var hovering = false

    var body: some View {
        let selected = product == .threaddesk
        let edge = selected ? adaptiveHeader("b49af4", "6948a5").opacity(0.5) : adaptiveHeader("808996", "687381")
        let shape = RoundedRectangle(cornerRadius: 5)
        Button(action: action) {
            Text(product.name).font(.system(size: 12, weight: .medium))
                .frame(width: 110, height: 25)
                .background(shape.fill(hovering ? adaptiveHeader("353940", "c3cad4") : adaptiveHeader("25282e", "dce1e8")))
                .overlay(shape.strokeBorder(edge))
                .contentShape(Rectangle())
        }.buttonStyle(.plain)
            .onHover { hovering = $0 }
            .accessibilityAddTraits(selected ? .isSelected : [])
    }
}

private struct HeaderIcon: View {
    let product: HeaderProduct
    let installed: Bool
    let update: String?
    let busy: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private static let artwork = Dictionary(uniqueKeysWithValues: HeaderProduct.allCases.map {
        ($0, $0.icon(resources: Bundle.main.resourceURL?.appendingPathComponent("ProductHeader")))
    })

    var body: some View {
        ZStack {
            if let original = Self.artwork[product] ?? nil {
                Image(nsImage: original)
            } else {
                Text(String(product.name.prefix(2)))
            }
            if update != nil {
                TimelineView(.animation(minimumInterval: 1 / 24, paused: reduceMotion)) { context in
                    let phase = context.date.timeIntervalSinceReferenceDate * 2 * Double.pi / 3.2
                    let light = reduceMotion ? 0 : (1 + cos(phase)) / 2
                    Rectangle().strokeBorder(Color(red: 1, green: 0.53 + 0.19 * light, blue: 0.04 + 0.29 * light), lineWidth: 2)
                }
            } else if !installed {
                Rectangle().strokeBorder(Color(white: 0.58), lineWidth: 2)
            }
            if busy {
                Rectangle().strokeBorder(Color.green, lineWidth: 2)
            }
        }.frame(width: 36, height: 36)
            .frame(width: 44, height: 44).contentShape(Rectangle())
    }
}

struct FamilyHeader: View {
    let local: Bool
    let server: Bool?
    let busy: Bool
    let reload: () -> Void
    @StateObject private var state = HeaderState()

    private var identity: some View {
        let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? ""
        let update = state.update(.threaddesk)
        return HStack(alignment: .top, spacing: 0) {
            VStack(alignment: .leading, spacing: 1) {
                (Text("Thread").foregroundColor(adaptiveHeader("ffffff", "17191f")) +
                 Text("Desk").foregroundColor(adaptiveHeader("b49af4", "6948a5")))
                    .font(.system(size: 28, weight: .bold)).fixedSize()
                Text(version.isEmpty || version.hasPrefix("v") ? version : "v" + version)
                    .font(.system(size: 11)).foregroundColor(update == nil ? .secondary : .orange)
                    .help(update.map { "Update verfügbar · " + $0 } ?? version)
            }
            HeaderLight(title: "Lokal", online: local, busy: busy).frame(width: 28).padding(.top, 5.5)
            HeaderLight(title: "Server", online: server, busy: false).frame(width: 40).padding(.top, 5.5)
            Button(action: reload) {
                Image(systemName: "arrow.clockwise").font(.system(size: 14, weight: .semibold))
                    .foregroundColor(.secondary).frame(width: 26, height: 28).contentShape(Rectangle())
            }
            .buttonStyle(.plain).disabled(busy).padding(.top, 5.5)
            .accessibilityLabel("ThreadDesk neu laden").help("ThreadDesk neu laden")
        }.fixedSize()
    }

    private func hint(_ product: HeaderProduct) -> String {
        if let version = state.update(product) { return product.name + " · Update verfügbar · " + version }
        return product.name + (state.installed[product] == nil ? " · nicht installiert" : " · installiert")
    }

    var body: some View {
        VStack(spacing: 12) {
            HStack(spacing: 4) {
                ForEach(HeaderProduct.allCases, id: \.self) { product in
                    Button { state.switchTo(product) } label: {
                        HeaderIcon(product: product, installed: state.installed[product] != nil,
                                   update: state.update(product), busy: product == .threaddesk && busy)
                    }.buttonStyle(.plain).help(hint(product)).accessibilityLabel(hint(product))
                }
            }.frame(maxWidth: .infinity)
                .overlay(alignment: .topLeading) { identity.padding(.leading, 16).offset(y: 5) }
                .overlay(alignment: .trailing) {
                    Text(state.notice).font(.system(size: 12)).foregroundColor(.secondary)
                        .lineLimit(2).frame(maxWidth: 220, alignment: .trailing)
                        .help(state.notice).padding(.trailing, 16).allowsHitTesting(false)
                }
            HStack(spacing: 4) {
                ForEach(HeaderProduct.allCases, id: \.self) { product in
                    HeaderName(product: product) { state.switchTo(product) }.help(hint(product))
                }
            }
        }
        .padding(.top, 12).frame(maxWidth: .infinity, minHeight: 100, maxHeight: 100, alignment: .top)
        .background(adaptiveHeader("1a1c20", "ffffff"))
        .background(HeaderWindow(state: state))
        .task { await state.monitor() }
        .toolbar {
            ToolbarItem(placement: .principal) {
                let title = state.magnetEnabled.map { $0 ? "Fenstermagnet ausschalten" : "Fenstermagnet einschalten" }
                    ?? "Fenstermagnet nicht verfügbar"
                Button { state.magnet?.toggle() } label: {
                    Image(nsImage: FamilyWindowMagnet.icon)
                        .foregroundColor(state.magnetEnabled == true ? adaptiveHeader("fc63ad", "a72669") : .secondary)
                }.disabled(state.magnet == nil).accessibilityLabel(title).help(title)
            }
        }
    }
}
