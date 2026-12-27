import AppKit
import Darwin

// The Rust and Swift launchers must contend for the same lock and understand the
// same focus-only datagram. The test binary never reaches either live endpoint.
private func socketAddress<T>(_ path: String, _ operation: (UnsafePointer<sockaddr>, socklen_t) -> T) throws -> T {
    var address = sockaddr_un()
    let bytes = path.utf8CString
    guard bytes.count <= MemoryLayout.size(ofValue: address.sun_path) else { throw POSIXError(.ENAMETOOLONG) }
    address.sun_family = sa_family_t(AF_UNIX)
    address.sun_len = UInt8(MemoryLayout<sockaddr_un>.size)
    withUnsafeMutableBytes(of: &address.sun_path) { $0.copyBytes(from: bytes.map(UInt8.init(bitPattern:))) }
    return withUnsafePointer(to: &address) { pointer in
        pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) {
            operation($0, socklen_t(MemoryLayout<sockaddr_un>.size))
        }
    }
}

private func owned(_ path: String, type: mode_t, disallow: mode_t = 0) -> Bool {
    var info = stat()
    return lstat(path, &info) == 0 && info.st_uid == geteuid()
        && info.st_mode & S_IFMT == type && info.st_mode & disallow == 0
}

private func systemError() -> POSIXError { POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO) }

enum Instance {
    private static var listener: DispatchSourceRead?

    static func claim() throws -> Bool {
        let fm = FileManager.default
        let folder: URL
        let testHome = ProcessInfo.processInfo.environment["TD_SWIFT_TEST_HOME"]
        if let testHome {
            guard testHome.hasPrefix("/"), testHome != "/", owned(testHome, type: S_IFDIR) else {
                throw POSIXError(.EACCES)
            }
            folder = URL(fileURLWithPath: testHome)
        } else {
            folder = try fm.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                appropriateFor: nil, create: true).appendingPathComponent("KiraBridge Family/ThreadDesk")
        }
        let directory = folder.appendingPathComponent("instance")
        try fm.createDirectory(at: folder, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        guard owned(folder.path, type: S_IFDIR, disallow: 0o022) else { throw POSIXError(.EACCES) }
        try fm.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        guard owned(directory.path, type: S_IFDIR, disallow: 0o077) else { throw POSIXError(.EACCES) }

        let lock = open(directory.appendingPathComponent("owner").path, O_RDWR | O_CREAT | O_NOFOLLOW | O_CLOEXEC, 0o600)
        guard lock >= 0 else { throw systemError() }
        var keep = false
        defer { if !keep { close(lock) } }
        var info = stat()
        guard fstat(lock, &info) == 0, info.st_uid == geteuid(), info.st_nlink == 1,
              info.st_mode & S_IFMT == S_IFREG else { throw POSIXError(.EACCES) }
        let path = directory.appendingPathComponent("show").path
        let fd = socket(AF_UNIX, SOCK_DGRAM, 0)
        guard fd >= 0 else { throw systemError() }
        defer { if !keep { close(fd) } }
        guard fcntl(fd, F_SETFD, FD_CLOEXEC) == 0, fcntl(fd, F_SETFL, O_NONBLOCK) == 0 else { throw systemError() }
        if flock(lock, LOCK_EX | LOCK_NB) != 0 {
            guard errno == EWOULDBLOCK else { throw systemError() }
            for _ in 0..<40 {
                if owned(path, type: S_IFSOCK) {
                    let sent = try socketAddress(path) { sendto(fd, "show", 4, 0, $0, $1) }
                    if sent == 4 { return false }
                    guard errno == ENOENT || errno == ECONNREFUSED || errno == EAGAIN else { throw systemError() }
                } else if errno != ENOENT {
                    throw POSIXError(.EACCES)
                }
                usleep(25_000)
            }
            throw POSIXError(.ETIMEDOUT)
        }
        if lstat(path, &info) == 0 {
            guard info.st_uid == geteuid(), info.st_mode & S_IFMT == S_IFSOCK else { throw POSIXError(.EACCES) }
            guard unlink(path) == 0 else { throw systemError() }
        } else if errno != ENOENT { throw systemError() }
        guard try socketAddress(path, { Darwin.bind(fd, $0, $1) }) == 0 else { throw systemError() }
        let source = DispatchSource.makeReadSource(fileDescriptor: fd, queue: .main)
        source.setEventHandler {
            var bytes = [UInt8](repeating: 0, count: 8)
            guard recv(fd, &bytes, 8, 0) == 4, bytes.prefix(4).elementsEqual("show".utf8),
                  testHome == nil else { return }
            NSApp.activate(ignoringOtherApps: true)
            if let window = NSApp.windows.first(where: { $0.canBecomeMain && !($0 is NSPanel) }) {
                window.deminiaturize(nil)
                window.makeKeyAndOrderFront(nil)
            }
        }
        source.setCancelHandler { close(fd); close(lock) }
        keep = true
        listener = source
        source.resume()
        return true
    }
}

// Read only the account and device UUIDs. No tokens, workspace selection or persisted state.
enum FamilyAccountPeer {
    static func parse(_ reply: Data) -> (UUID, UUID)? {
        func uuid(_ value: String?) -> UUID? {
            guard let value, let id = UUID(uuidString: value), id.uuidString == value.uppercased(),
                  id.uuidString != "00000000-0000-0000-0000-000000000000" else { return nil }
            return id
        }
        // Exactly three key/string pairs. JSONSerialization alone silently merges duplicate keys.
        guard reply.count <= 512, reply.filter({ $0 == 34 }).count == 12,
              let obj = try? JSONSerialization.jsonObject(with: reply) as? [String: String],
              obj.count == 3, obj["app"] == "threaddesk",
              let account = uuid(obj["account"]), let device = uuid(obj["device"]) else { return nil }
        return (account, device)
    }

    static func identity(app: String) -> (UUID, UUID)? {
        guard app == "threaddesk", ProcessInfo.processInfo.environment["TD_SWIFT_TEST_HOME"] == nil else { return nil }
        let folder = "/private/tmp/kbfamily-\(geteuid())"
        let path = folder + "/account.sock"
        guard owned(folder, type: S_IFDIR, disallow: 0o077), owned(path, type: S_IFSOCK) else { return nil }
        let fd = socket(AF_UNIX, SOCK_STREAM, 0)
        guard fd >= 0 else { return nil }
        defer { close(fd) }
        var timeout = timeval(tv_sec: 1, tv_usec: 0)
        var one: Int32 = 1
        guard fcntl(fd, F_SETFD, FD_CLOEXEC) == 0,
              setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, socklen_t(MemoryLayout<timeval>.size)) == 0,
              setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, 4) == 0,
              (try? socketAddress(path, { Darwin.connect(fd, $0, $1) })) == 0 else { return nil }
        var uid: uid_t = 0, gid: gid_t = 0
        var pid: pid_t = 0
        var size = socklen_t(MemoryLayout<pid_t>.size)
        var executable = [CChar](repeating: 0, count: 4096)
        guard getpeereid(fd, &uid, &gid) == 0, uid == geteuid(),
              getsockopt(fd, SOL_LOCAL, LOCAL_PEERPID, &pid, &size) == 0,
              size == MemoryLayout<pid_t>.size, pid > 1, proc_pidpath(pid, &executable, 4096) > 0,
              String(cString: executable) == "/Applications/KiraBridge.app/Contents/MacOS/KiraBridge" else { return nil }
        let request = Data("{\"action\":\"identity\"}\n".utf8)
        guard request.withUnsafeBytes({ Darwin.send(fd, $0.baseAddress, $0.count, 0) }) == request.count else { return nil }
        let deadline = ProcessInfo.processInfo.systemUptime + 10
        var bytes = [UInt8](repeating: 0, count: 512)
        var reply = Data()
        while reply.count < bytes.count {
            let left = deadline - ProcessInfo.processInfo.systemUptime
            var event = pollfd(fd: fd, events: Int16(POLLIN), revents: 0)
            guard left > 0, poll(&event, 1, Int32(left * 1000)) > 0 else { return nil }
            let count = recv(fd, &bytes, 512 - reply.count, MSG_DONTWAIT)
            guard count > 0 else { return nil }
            reply.append(contentsOf: bytes.prefix(count))
            if reply.contains(10) { return reply.last == 10 ? parse(reply) : nil }
        }
        return nil
    }
}
