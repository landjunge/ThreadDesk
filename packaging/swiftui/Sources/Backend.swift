import CryptoKit
import Darwin
import Foundation

/// One owned ThreadDeskServer. The command service remains the only writer.
final class Backend {
    private struct Failure: LocalizedError {
        let message: String
        init(_ text: String) { message = text }
        var errorDescription: String? { message }
    }

    private final class LocalOnly: NSObject, URLSessionTaskDelegate {
        func urlSession(_ session: URLSession, task: URLSessionTask,
                        willPerformHTTPRedirection response: HTTPURLResponse,
                        newRequest request: URLRequest,
                        completionHandler: @escaping (URLRequest?) -> Void) {
            completionHandler(nil)
        }
    }

    private final class Server {
        let process = Process()
        let input = Pipe()
        let output = Pipe()
        let session: URLSession

        init() {
            let config = URLSessionConfiguration.ephemeral
            config.connectionProxyDictionary = [:]
            config.urlCache = nil
            config.urlCredentialStorage = nil
            config.timeoutIntervalForRequest = 60
            session = URLSession(configuration: config, delegate: LocalOnly(), delegateQueue: nil)
        }

        func launch() throws {
            guard let resources = Bundle.main.resourceURL else { throw Failure("ThreadDeskServer fehlt.") }
            let binary = resources.appendingPathComponent("bin/ThreadDeskServer")
            guard FileManager.default.isExecutableFile(atPath: binary.path),
                  try binary.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile == true
            else { throw Failure("ThreadDeskServer ist nicht ausführbar.") }
            var environment = ProcessInfo.processInfo.environment
            if let test = environment["TD_SWIFT_TEST_HOME"] {
                guard test.hasPrefix("/"), test != "/",
                      try URL(fileURLWithPath: test).resourceValues(forKeys: [.isDirectoryKey]).isDirectory == true
                else { throw Failure("Testverzeichnis fehlt.") }
                environment = ["HOME": test, "THREADDESK_HOME": test, "TMPDIR": NSTemporaryDirectory(),
                               "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "de_DE.UTF-8"]
            }
            // In normal mode the packaged backend resolves its own existing default_root().
            environment["THREADDESK_STORAGE"] = "json"
            process.environment = environment
            process.executableURL = binary
            process.standardInput = input
            process.standardOutput = output
            process.standardError = FileHandle.nullDevice
            try process.run()
        }

        func ready() throws -> URL {
            var fd = pollfd(fd: output.fileHandleForReading.fileDescriptor, events: Int16(POLLIN), revents: 0)
            let deadline = ProcessInfo.processInfo.systemUptime + 120
            var line = Data()
            while line.count < 4096 {
                let left = deadline - ProcessInfo.processInfo.systemUptime
                guard left > 0 else { throw Failure("Zeitüberschreitung beim Start von ThreadDeskServer.") }
                let status = poll(&fd, 1, Int32(left * 1000))
                if status < 0 && errno == EINTR { continue }
                var byte: UInt8 = 0
                guard status > 0, Darwin.read(fd.fd, &byte, 1) == 1 else {
                    throw Failure("ThreadDeskServer konnte den Arbeitsbereich nicht öffnen. Läuft ThreadDesk bereits?")
                }
                if byte == 10 {
                    return try Backend.readyURL(String(decoding: line, as: UTF8.self))
                }
                line.append(byte)
            }
            throw Failure("Ungültige Startmeldung.")
        }

        func close() {
            session.invalidateAndCancel()
            try? input.fileHandleForWriting.close()
            // EOF is the server's ordinary shutdown protocol.
            for _ in 0..<100 {
                guard process.isRunning else { return }
                usleep(20_000)
            }
            if process.isRunning { process.terminate() }
            for _ in 0..<50 {
                guard process.isRunning else { return }
                usleep(20_000)
            }
            if process.isRunning { kill(process.processIdentifier, SIGKILL) }
        }

        func request(_ url: URL, body: [String: Any]? = nil, token: String? = nil) async throws -> Data {
            guard process.isRunning else { throw Failure("ThreadDeskServer ist beendet.") }
            var request = URLRequest(url: url)
            if let body, let token, let port = url.port {
                request.httpMethod = "POST"
                request.httpBody = try JSONSerialization.data(withJSONObject: body)
                request.setValue("application/json", forHTTPHeaderField: "Content-Type")
                request.setValue("http://127.0.0.1:\(port)", forHTTPHeaderField: "Origin")
                request.setValue(token, forHTTPHeaderField: "X-ThreadDesk-CSRF")
            }
            let (data, response) = try await session.data(for: request)
            guard process.isRunning, let http = response as? HTTPURLResponse, http.url == url else {
                throw Failure("Lokale Verbindung wurde beendet.")
            }
            guard http.statusCode == 200 else {
                let failure = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
                let code = failure?["code"] as? String ?? "HTTP \(http.statusCode)"
                throw Failure(failure?["error"] as? String ?? code)
            }
            return data
        }
    }

    static func readyURL(_ line: String) throws -> URL {
        let prefix = "THREADDESK_URL http://127.0.0.1:"
        guard line.hasPrefix(prefix), let port = UInt16(line.dropFirst(prefix.count)), port > 0,
              line == prefix + String(port), let url = URL(string: "http://127.0.0.1:\(port)") else {
            throw Failure("Ungültige lokale Serveradresse.")
        }
        return url
    }

    private struct Connection {
        let server: Server
        let origin: URL
        let workspace: String
        let token: String
        let established = Date()

        func url(_ path: String) throws -> URL {
            guard path.hasPrefix("/"), !path.hasPrefix("//"), !path.contains("\\"),
                  let url = URL(string: path, relativeTo: origin)?.absoluteURL,
                  url.scheme == origin.scheme, url.host == origin.host, url.port == origin.port,
                  url.user == nil, url.password == nil else { throw Failure("Unzulässige lokale Adresse.") }
            return url
        }
    }

    private let lock = NSLock()
    private var child: Server?
    private var connection: Connection?

    func start() async throws {
        let server = Server()
        do {
            try lock.withLock {
                guard child == nil else { throw Failure("ThreadDeskServer wurde bereits gestartet.") }
                try server.launch()
                child = server
            }
            let origin = try await Task.detached { try server.ready() }.value
            try await establish(server, origin)
        } catch {
            stop(only: server)
            throw error
        }
    }

    private func establish(_ server: Server, _ origin: URL, expected: String? = nil) async throws {
        let html = try await server.request(origin.appendingPathComponent(""))
        let page = String(decoding: html, as: UTF8.self)
        guard let prefix = page.range(of: #"<meta name="threaddesk-csrf" content=""#),
              let token = page[prefix.upperBound...].split(separator: "\"", maxSplits: 1).first,
              token.count == 64, token.allSatisfy({ $0.isHexDigit }) else {
            throw Failure("Sitzungsprüfung fehlgeschlagen.")
        }
        let catalogURL = origin.appendingPathComponent("api/commands/catalog")
            .appending(queryItems: [URLQueryItem(name: "limit", value: "1")])
        let data = try await server.request(catalogURL)
        guard let catalog = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              catalog["schema"] as? String == "threaddesk.command-catalog.v1",
              let workspace = catalog["workspace_id"] as? String, !workspace.isEmpty else {
            throw Failure("Arbeitsbereich konnte nicht bestätigt werden.")
        }
        try Task.checkCancellation()
        try lock.withLock {
            guard child === server else { throw CancellationError() }
            if let expected, workspace != expected { throw Failure("Arbeitsbereich wurde gewechselt. Bitte neu laden.") }
            connection = Connection(server: server, origin: origin, workspace: workspace, token: String(token))
        }
    }

    func reloadSession() async throws -> String {
        let value = try current()
        try await establish(value.server, value.origin)
        return try current().workspace
    }

    private func stop(only server: Server?) {
        let previous = lock.withLock { () -> Server? in
            guard server == nil || child === server else { return nil }
            defer { child = nil; connection = nil }
            return child
        }
        previous?.close()
    }

    func stop() { stop(only: nil) }
    deinit { stop() }

    private func current() throws -> Connection {
        guard let value = lock.withLock({ connection }), value.server.process.isRunning else {
            throw Failure("ThreadDeskServer ist nicht bereit.")
        }
        return value
    }

    func page(_ path: String) throws -> (URL, [HTTPCookie]) {
        let value = try current()
        let url = try value.url(path)
        let cookies = value.server.session.configuration.httpCookieStorage?.cookies(for: url) ?? []
        guard let port = url.port, let cookie = cookies.first(where: { $0.name == "threaddesk_ui_\(port)" })
        else { throw Failure("Lokale Sitzung abgelaufen.") }
        return (url, [cookie])
    }

    func read(_ path: String) async throws -> Any {
        let value = try current()
        let data = try await value.server.request(value.url(path))
        return try JSONSerialization.jsonObject(with: data, options: [.fragmentsAllowed])
    }

    func call(_ name: String, _ args: [String: Any]) async throws -> Any {
        var value = try current()
        if Date().timeIntervalSince(value.established) > 7 * 3600 {
            try await establish(value.server, value.origin, expected: value.workspace)
            value = try current()
        }
        let endpoint = try value.url("/api/commands")
        var arguments = args
        var body: [String: Any] = ["version": 1, "workspace_id": value.workspace, "command": name]
        if let revision = arguments.removeValue(forKey: "expected_revision") {
            body["expected_revision"] = revision
            body["operation_id"] = arguments.removeValue(forKey: "operation_id") ?? UUID().uuidString
        } else if name != "command.operation" && name != "thread_operation_status",
                  let id = arguments.removeValue(forKey: "operation_id") {
            body["operation_id"] = id
        }
        body["arguments"] = arguments
        var bytes = Data()
        var offset = 0
        var total = 0
        for _ in 0..<8192 {
            let data = try await value.server.request(endpoint, body: body, token: value.token)
            guard let reply = try JSONSerialization.jsonObject(with: data) as? [String: Any],
                  reply["ok"] as? Bool == true,
                  reply["schema"] as? String == "threaddesk.command-result.v1",
                  reply["workspace_id"] as? String == value.workspace, reply["command"] as? String == name,
                  let hash = reply["result_digest"] as? String, hash.count == 64 else {
                throw Failure("Ungültige Befehlsantwort.")
            }
            if offset == 0, let result = reply["result"] { return result }
            if offset == 0 {
                total = reply["total"] as? Int ?? 0
                for field in ["result_digest", "catalog_revision", "snapshot_at"] { body[field] = reply[field] }
            }
            guard body["result_digest"] as? String == hash,
                  body["catalog_revision"] as? String == reply["catalog_revision"] as? String,
                  body["snapshot_at"] as? String == reply["snapshot_at"] as? String,
                  reply["encoding"] as? String == "json-text-codepoint-pages",
                  reply["offset"] as? Int == offset, reply["total"] as? Int == total,
                  (1...33_554_432).contains(total), let part = reply["result_page"] as? String,
                  !part.isEmpty, bytes.count + part.utf8.count <= 33_554_432 else {
                throw Failure("Ungültige oder geänderte Ergebnisseite.")
            }
            bytes.append(contentsOf: part.utf8)
            offset += part.unicodeScalars.count
            if offset == total, reply["next_offset"] is NSNull {
                let actual = SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
                guard actual == hash else { throw Failure("Prüfsumme stimmt nicht überein.") }
                return try JSONSerialization.jsonObject(with: bytes, options: [.fragmentsAllowed])
            }
            guard offset < total, reply["next_offset"] as? Int == offset else {
                throw Failure("Unvollständige Ergebnisseite.")
            }
            body["result_offset"] = offset
        }
        throw Failure("Antwort überschreitet das Seitenlimit.")
    }
}
