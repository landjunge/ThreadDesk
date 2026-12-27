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
    @Environment(\.scenePhase) private var phase
    var body: some View {
        VStack(spacing: 0) {
            FamilyHeader(local: desk.online, server: server, busy: desk.loading) { desk.refresh() }
            Divider()
            HStack(spacing: 7) {
                ForEach(SectionID.allCases, id: \.self) { page in
                    Button { desk.section = page } label: { Label(page.rawValue, systemImage: page.symbol) }
                        .buttonStyle(Outline(selected: desk.section == page))
                }
            }.disabled(!desk.online || desk.loading).padding(.vertical, 10)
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
                case .threads: Workspace(desk: desk)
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
                Text("\(desk.threads.count) Threads")
                Divider().frame(height: 11)
                Text(desk.paired ? "Family verbunden" : "Family nicht bestätigt")
            }.font(.caption).foregroundStyle(.secondary).padding(.horizontal, 15).frame(height: 26)
        }.frame(minWidth: 950, minHeight: 610)
        .background(Color(red: 26/255, green: 28/255, blue: 32/255))
        .preferredColorScheme(.dark)
        .sheet(item: $desk.form, onDismiss: { desk.refresh() }) { route in
            VStack(spacing: 0) {
                HStack {
                    Text("ThreadDesk").font(.headline)
                    Spacer()
                    Button("Schließen") { desk.form = nil }.keyboardShortcut(.cancelAction)
                }.padding(10)
                LocalForms(backend: desk.backend, path: route.path)
            }.frame(minWidth: 900, idealWidth: 1100, minHeight: 520, idealHeight: 680)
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
        }.defaultSize(width: 1300, height: 825).windowToolbarStyle(.unifiedCompact)
            .commands {
                CommandGroup(replacing: .newItem) {
                    Button("Neu laden") { desk.refresh() }.keyboardShortcut("r").disabled(desk.loading)
                }
            }
    }
}
#endif
