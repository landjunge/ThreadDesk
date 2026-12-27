import SwiftUI

private final class Reachability: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
    static func check(_ backend: Backend, id: String) async -> Bool? {
        guard !id.isEmpty, ProcessInfo.processInfo.environment["TD_SWIFT_TEST_HOME"] == nil,
              let settings = try? await backend.read("/api/threads/\(escaped(id))/server-sync") as? Fields,
              settings["configured"] as? Bool == true, settings["automatic"] as? Bool == true,
              let url = URL(string: settings.str("url")), url.scheme == "https", url.host != nil,
              url.user == nil, url.password == nil, url.query == nil, url.fragment == nil,
              url.path.isEmpty || url.path == "/" else { return nil }
        let config = URLSessionConfiguration.ephemeral
        config.httpCookieStorage = nil
        config.urlCredentialStorage = nil
        config.urlCache = nil
        let session = URLSession(configuration: config, delegate: Reachability(), delegateQueue: nil)
        defer { session.invalidateAndCancel() }
        var request = URLRequest(url: url, timeoutInterval: 5)
        request.httpMethod = "HEAD"
        do {
            let (_, response) = try await session.data(for: request)
            return (response as? HTTPURLResponse).map { $0.statusCode < 500 }
        } catch { return false }
    }
}

struct RootView: View {
    @ObservedObject var desk: Desk
    @State private var server: Bool?
    @AppStorage("showbox.left.visible", store: SidebarSettings.store) private var leftEnabled = true
    @AppStorage("showbox.right.visible", store: SidebarSettings.store) private var rightEnabled = true
    @State private var showLeft = true
    @State private var showRight = true
    @Environment(\.scenePhase) private var phase
    var body: some View {
        VStack(spacing: 0) {
            FamilyHeader(local: desk.online, server: server, busy: desk.loading) { desk.refresh() }
            HStack(spacing: 4) {
                ForEach(SectionID.allCases, id: \.self) { page in
                    let selected = desk.section == page
                    let shape = RoundedRectangle(cornerRadius: 5)
                    Button { desk.section = page } label: {
                        Text(page == .map ? "Karte 2D / 3D" : page.rawValue)
                            .font(.system(size: 12, weight: .medium))
                            .frame(width: 110, height: 25)
                            .background(shape.fill(Color(red: 37/255, green: 40/255, blue: 46/255)))
                            .overlay(shape.strokeBorder(selected ? lilac.opacity(0.5) : Color(red: 128/255, green: 137/255, blue: 150/255)))
                            .contentShape(Rectangle())
                    }.buttonStyle(.plain).accessibilityAddTraits(selected ? .isSelected : [])
                }
            }.disabled(!desk.online || desk.loading).frame(height: 32)
            Divider()
            if !desk.error.isEmpty {
                HStack {
                    Image(systemName: "exclamationmark.triangle")
                    Text(desk.error).textSelection(.enabled)
                    Spacer()
                    Button("Schließen") { desk.error = "" }
                }.padding(9).foregroundStyle(.orange)
            }
            if desk.online {
                switch desk.section {
                case .threads: Workspace(desk: desk, showLeft: showLeft, showRight: showRight)
                case .map: TDGraphView(backend: desk.backend) { desk.select($0) }.buttonStyle(Outline()).id(desk.generation)
                default: Catalog(desk: desk, page: desk.section).id(desk.section)
                }
            } else if desk.loading {
                ProgressView("Lokaler Dienst wird gestartet …").frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                Button("Dienst erneut starten") { desk.refresh() }.frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            Divider()
            HStack(spacing: 8) {
                Circle().fill(desk.online ? Color.green : Color.secondary).frame(width: 6, height: 6)
                Text(desk.loading ? "Wird geladen …" : desk.online ? "Lokal verbunden" : "Lokal getrennt")
                Spacer()
                Button("Showbox") { desk.show("/showbox?id=story") }
                    .buttonStyle(.plain).foregroundStyle(lilac).disabled(desk.loading)
                Divider().frame(height: 11)
                Text("\(desk.threads.count) Threads")
                Divider().frame(height: 11)
                Text(desk.paired ? "Family verbunden" : "Family nicht bestätigt")
            }.font(.caption).foregroundStyle(.secondary).padding(.horizontal, 15).frame(height: 26)
        }.frame(minWidth: 950, minHeight: 610)
        .background(Color(red: 26/255, green: 28/255, blue: 32/255))
        .preferredColorScheme(.dark)
        .toolbar {
            ToolbarItemGroup(placement: .automatic) {
                Menu {
                    Button("Server-Sync einstellen") { desk.show("/sync") }
                        .disabled(!desk.online || desk.loading || desk.id.isEmpty)
                    Divider()
                    Toggle("Showbox links anzeigen", isOn: $leftEnabled)
                    Toggle("Showbox rechts anzeigen", isOn: $rightEnabled)
                } label: { Image(systemName: "gearshape") }
                .menuIndicator(.hidden).help("Einstellungen").accessibilityLabel("Einstellungen")
                sidebarButton(left: true, visible: $showLeft)
                sidebarButton(left: false, visible: $showRight)
            }
        }
        .sheet(item: $desk.form, onDismiss: { desk.finishTools() }) { route in
            if route.path.hasPrefix("/showbox?") { Showbox(section: "story") }
            else { NativeTools(desk: desk, route: route) }
        }
        .task(id: "\(desk.id)/\(desk.generation)/\(phase)") {
            server = nil
            guard phase == .active else { return }
            while !Task.isCancelled {
                let value = await Reachability.check(desk.backend, id: desk.id)
                if Task.isCancelled { break }
                server = value
                try? await Task.sleep(nanoseconds: 60_000_000_000)
            }
        }
        .onChange(of: phase) { desk.account($0 == .active) }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.willTerminateNotification)) { _ in desk.backend.stop() }
    }
    private func sidebarButton(left: Bool, visible: Binding<Bool>) -> some View {
        let title = (left ? "Linke" : "Rechte") + " Seitenleiste " + (visible.wrappedValue ? "ausblenden" : "einblenden")
        return Button { visible.wrappedValue.toggle() } label: {
            Image(systemName: left ? "sidebar.left" : "sidebar.right")
        }.disabled(!desk.online || desk.section != .threads).help(title).accessibilityLabel(title)
    }
}

#if !DESK_TEST
@main struct ThreadDeskApp: App {
    @StateObject private var desk = Desk()
    init() {
        do { if try !Instance.claim() { exit(0) } }
        catch {
            let alert = NSAlert(error: error)
            alert.messageText = "ThreadDesk konnte den Arbeitsbereich nicht exklusiv öffnen."
            alert.runModal()
            exit(1)
        }
    }
    var body: some Scene {
        Window("ThreadDesk", id: "desk") {
            RootView(desk: desk).onAppear { desk.refresh(); desk.account(NSApp.isActive) }
        }.defaultSize(width: 1300, height: 825).windowToolbarStyle(.unifiedCompact(showsTitle: false))
            .commands {
                CommandGroup(replacing: .newItem) {
                    Button("Neu laden") { desk.refresh() }.keyboardShortcut("r").disabled(desk.loading)
                }
            }
    }
}
#endif
