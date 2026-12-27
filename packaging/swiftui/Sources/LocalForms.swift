import SwiftUI
@preconcurrency import WebKit

/// Existing local forms share the owned server's HTTP session, never a browser profile.
struct LocalForms: View {
    let backend: Backend
    let path: String
    @StateObject private var session = LocalFormSession()

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                Button { session.web.goBack() } label: { Label("Zurück", systemImage: "chevron.left") }
                    .disabled(!session.canGoBack)
                if session.loading { ProgressView().controlSize(.small) }
                if let error = session.error {
                    Text(error).font(.callout).foregroundStyle(.orange).textSelection(.enabled)
                }
                Spacer()
            }.padding(.horizontal, 12).padding(.vertical, 8)
            Divider()
            LocalFormWebView(session: session)
        }
        .task(id: path) { await session.open(backend: backend, path: path) }
        .onDisappear { session.close() }
    }
}

private struct LocalFormWebView: NSViewRepresentable {
    let session: LocalFormSession
    func makeNSView(context: Context) -> WKWebView { session.web }
    func updateNSView(_ nsView: WKWebView, context: Context) {}
}

@MainActor
final class LocalFormSession: NSObject, ObservableObject, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    @Published private(set) var canGoBack = false
    @Published private(set) var loading = false
    @Published private(set) var error: String?
    let web: WKWebView
    private var origin: URL?
    private var activeDownload: WKDownload?
    private var destination: URL?
    private var temporary: URL?

    override init() {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.preferences.javaScriptCanOpenWindowsAutomatically = false
        // Navigation checks also cover form submissions. Constrain fetch and resources
        // before any application code runs, without exposing native messages to scripts.
        let setup = """
        const policy = document.createElement('meta');
        policy.httpEquiv = 'Content-Security-Policy';
        policy.content = "default-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-src 'none'; object-src 'none'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline' 'unsafe-eval'";
        const head = document.head || document.documentElement.appendChild(document.createElement('head'));
        head.prepend(policy);
        const style = document.createElement('style');
        style.textContent = '.td-window-bar, .topbar, .td-workspace-actions .view-nav { display:none !important }';
        head.appendChild(style);
        """
        config.userContentController.addUserScript(WKUserScript(
            source: setup, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        web = WKWebView(frame: .zero, configuration: config)
        super.init()
        web.navigationDelegate = self
        web.uiDelegate = self
    }

    func open(backend: Backend, path: String) async {
        do {
            let (url, cookies) = try backend.page(path)
            error = nil
            origin = url
            let store = web.configuration.websiteDataStore.httpCookieStore
            for cookie in cookies { await store.setCookie(cookie) }
            try Task.checkCancellation()
            web.load(URLRequest(url: url))
        } catch is CancellationError {
            return
        } catch {
            self.error = error.localizedDescription
        }
    }

    func close() {
        origin = nil
        web.stopLoading()
        activeDownload?.cancel { _ in }
        clearDownload()
    }

    func allowed(_ url: URL?) -> Bool {
        guard let origin, let url else { return false }
        return url.scheme == "http" && url.host == "127.0.0.1" && url.port == origin.port
            && url.user == nil && url.password == nil
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard allowed(action.request.url), action.targetFrame?.isMainFrame != false else {
            error = "ThreadDesk öffnet hier nur lokale Seiten."
            decisionHandler(.cancel)
            return
        }
        if action.shouldPerformDownload {
            decisionHandler(.download)
        } else if action.targetFrame == nil {
            decisionHandler(.cancel)
            webView.load(action.request)
        } else {
            decisionHandler(.allow)
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        guard let http = response.response as? HTTPURLResponse, allowed(http.url) else {
            error = "Antwort außerhalb der lokalen Sitzung blockiert."
            decisionHandler(.cancel)
            return
        }
        if http.statusCode >= 400 { error = "ThreadDesk meldet Fehler \(http.statusCode)." }
        let attachment = http.value(forHTTPHeaderField: "Content-Disposition")?.lowercased().hasPrefix("attachment") == true
        decisionHandler(attachment || !response.canShowMIMEType ? .download : .allow)
    }

    func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
        error = nil
        loading = true
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        loading = false
        canGoBack = webView.canGoBack
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        loading = false
        canGoBack = webView.canGoBack
        let cause = error as NSError
        // WebKit reports a navigation interruption when ownership passes to WKDownload.
        if cause.domain == NSURLErrorDomain && cause.code == NSURLErrorCancelled { return }
        if cause.code == 102 && [WKError.errorDomain, "WebKitErrorDomain"].contains(cause.domain) { return }
        self.error = error.localizedDescription
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        self.webView(webView, didFail: navigation, withError: error)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        loading = false
        error = "Das Formular wurde beendet. Bitte erneut öffnen."
    }

    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        attach(download)
    }

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        attach(download)
    }

    private func attach(_ download: WKDownload) {
        loading = false
        guard activeDownload == nil, allowed(download.originalRequest?.url) else {
            download.cancel { _ in }
            error = "Download nicht verfügbar."
            return
        }
        activeDownload = download
        download.delegate = self
    }

    func download(_ download: WKDownload, willPerformHTTPRedirection response: HTTPURLResponse,
                  newRequest request: URLRequest, decisionHandler: @escaping (WKDownload.RedirectPolicy) -> Void) {
        decisionHandler(allowed(request.url) ? .allow : .cancel)
    }

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                  suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
        guard activeDownload === download, allowed(response.url), let window = web.window else {
            if activeDownload === download { clearDownload() }
            completionHandler(nil)
            return
        }
        let panel = NSSavePanel()
        panel.nameFieldStringValue = (suggestedFilename as NSString).lastPathComponent
        panel.beginSheetModal(for: window) { [weak self] choice in
            guard let self, self.activeDownload === download else { completionHandler(nil); return }
            guard choice == .OK, let url = panel.url else {
                self.clearDownload()
                completionHandler(nil)
                return
            }
            do {
                // WebKit requires a new file. Never remove an existing backup before success.
                let folder = try FileManager.default.url(for: .itemReplacementDirectory,
                    in: .userDomainMask, appropriateFor: url, create: true)
                self.temporary = folder.appendingPathComponent("download")
                self.destination = url
                completionHandler(self.temporary)
            } catch {
                self.error = error.localizedDescription
                self.clearDownload()
                completionHandler(nil)
            }
        }
    }

    func downloadDidFinish(_ download: WKDownload) {
        guard activeDownload === download, let temporary, let destination else { return }
        defer { clearDownload() }
        do {
            if FileManager.default.fileExists(atPath: destination.path) {
                _ = try FileManager.default.replaceItemAt(destination, withItemAt: temporary)
            } else {
                try FileManager.default.moveItem(at: temporary, to: destination)
            }
        } catch { self.error = error.localizedDescription }
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        guard activeDownload === download else { return }
        self.error = error.localizedDescription
        clearDownload()
    }

    private func clearDownload() {
        if let temporary { try? FileManager.default.removeItem(at: temporary.deletingLastPathComponent()) }
        activeDownload = nil
        temporary = nil
        destination = nil
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        guard allowed(frame.request.url), let window = web.window else { completionHandler(false); return }
        let alert = NSAlert()
        alert.messageText = message
        alert.addButton(withTitle: "Abbrechen")
        alert.addButton(withTitle: "Bestätigen")
        alert.beginSheetModal(for: window) { completionHandler($0 == .alertSecondButtonReturn) }
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        guard allowed(frame.request.url), let window = web.window else { completionHandler(nil); return }
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.canChooseDirectories = parameters.allowsDirectories
        panel.beginSheetModal(for: window) { completionHandler($0 == .OK ? panel.urls : nil) }
    }
}
