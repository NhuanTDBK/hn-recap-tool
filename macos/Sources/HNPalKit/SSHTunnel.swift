#if os(macOS)
import Darwin
import Foundation
import Observation

/// Keeps `ssh -L` open to the server while the app runs, so no terminal is needed.
@MainActor
@Observable
public final class SSHTunnel {
    public static let defaultHost = "vibe-vm"
    /// The port the API listens on, on the server's loopback address.
    static let remotePort = 8000

    struct Target: Equatable {
        let host: String
        let port: UInt16
    }

    /// Why the last attempt to open the tunnel failed.
    public private(set) var failure: String?
    /// Nil when the app has no tunnel to look after.
    private(set) var target: Target?

    private let executable: String
    private let timeout: Duration
    @ObservationIgnored private var process: Process?
    @ObservationIgnored private var opening: Task<Void, Never>?

    public convenience init() {
        self.init(executable: "/usr/bin/ssh", timeout: .seconds(15))
    }

    init(executable: String, timeout: Duration) {
        self.executable = executable
        self.timeout = timeout
    }

    public var host: String? { target?.host }

    /// The same tunnel, for typing into a terminal.
    public var command: String? {
        target.map { "ssh -N -L \($0.port):localhost:\(Self.remotePort) \($0.host)" }
    }

    /// Choose where the tunnel goes. An empty host, or a server that is not on this machine, means no tunnel.
    public func configure(host: String, server: String) {
        let next = Self.target(host: host, server: server)
        guard next != target else { return }
        stop()
        target = next
        failure = nil
    }

    static func target(host: String, server: String) -> Target? {
        let host = host.trimmingCharacters(in: .whitespacesAndNewlines)
        // A leading dash would be read by ssh as an option.
        guard !host.isEmpty, !host.hasPrefix("-"), !host.contains(where: \.isWhitespace),
              let url = HTTPClient.validated(server), url.scheme?.lowercased() == "http",
              let port = url.port.flatMap(UInt16.init(exactly:))
        else { return nil }
        return Target(host: host, port: port)
    }

    /// Open the tunnel unless it, or one started elsewhere, already listens on the port.
    public func ensure() async {
        if let opening { return await opening.value }
        guard let target else { return }
        if Self.isListening(target.port) {
            failure = nil
            return
        }
        let task = Task { await open(target) }
        opening = task
        await task.value
        if opening == task { opening = nil }
    }

    /// Close the tunnel this app opened. One started elsewhere is left alone.
    public func stop() {
        opening?.cancel()
        opening = nil
        process?.terminate()
        process = nil
    }

    static func arguments(_ target: Target) -> [String] {
        [
            "-N",
            // Never wait for a password: there is no terminal to type it into.
            "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=10",
            "-o", "ExitOnForwardFailure=yes",
            // Give up on a connection lost to sleep or a network change, so the next request reopens it.
            "-o", "ServerAliveInterval=15",
            "-o", "ServerAliveCountMax=3",
            // A shared connection would outlive this process.
            "-o", "ControlMaster=no",
            "-o", "ControlPath=none",
            "-L", "\(target.port):localhost:\(remotePort)",
            target.host,
        ]
    }

    private func open(_ target: Target) async {
        process?.terminate()
        // A file, not a pipe: a long-running ssh can't block on it.
        let log = FileManager.default.temporaryDirectory.appending(path: "hnpal-ssh-\(UUID().uuidString).log")
        FileManager.default.createFile(atPath: log.path, contents: nil)
        defer { try? FileManager.default.removeItem(at: log) }

        let ssh = Process()
        ssh.executableURL = URL(filePath: executable)
        ssh.arguments = Self.arguments(target)
        ssh.standardInput = FileHandle.nullDevice
        ssh.standardOutput = FileHandle.nullDevice
        ssh.standardError = (try? FileHandle(forWritingTo: log)) ?? FileHandle.nullDevice
        do {
            try ssh.run()
        } catch {
            failure = error.localizedDescription
            return
        }
        process = ssh

        let deadline = ContinuousClock.now + timeout
        while ContinuousClock.now < deadline {
            if Task.isCancelled { return }
            if Self.isListening(target.port) {
                failure = nil
                return
            }
            if !ssh.isRunning { break }
            try? await Task.sleep(for: .milliseconds(100))
        }
        if Task.isCancelled { return }
        let said = (try? String(contentsOf: log, encoding: .utf8))?
            .split(whereSeparator: \.isNewline).last.map(String.init)
        failure = said ?? (ssh.isRunning ? "ssh did not connect in time." : "ssh stopped without saying why.")
        ssh.terminate()
        process = nil
    }

    nonisolated static func isListening(_ port: UInt16) -> Bool {
        let descriptor = socket(AF_INET, SOCK_STREAM, 0)
        guard descriptor >= 0 else { return false }
        defer { close(descriptor) }
        var address = sockaddr_in()
        address.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        address.sin_family = sa_family_t(AF_INET)
        address.sin_port = port.bigEndian
        address.sin_addr.s_addr = inet_addr("127.0.0.1")
        return withUnsafePointer(to: &address) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                connect(descriptor, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        } == 0
    }
}
#endif
