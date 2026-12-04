#if os(macOS)
import Darwin
import Foundation
import Testing
@testable import HNPalKit

/// A port that something else is listening on, until `close` is called.
private struct Listener {
    let descriptor: Int32
    let port: UInt16

    init() {
        descriptor = socket(AF_INET, SOCK_STREAM, 0)
        var address = sockaddr_in()
        address.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        address.sin_family = sa_family_t(AF_INET)
        address.sin_addr.s_addr = inet_addr("127.0.0.1")
        var length = socklen_t(MemoryLayout<sockaddr_in>.size)
        let fd = descriptor
        withUnsafeMutablePointer(to: &address) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                _ = bind(fd, $0, length)
                _ = listen(fd, 8)
                _ = getsockname(fd, $0, &length)
            }
        }
        port = UInt16(bigEndian: address.sin_port)
    }

    func close() { Darwin.close(descriptor) }
}

/// A port that nothing listens on.
private func freePort() -> UInt16 {
    let listener = Listener()
    listener.close()
    return listener.port
}

@MainActor
@Test func aTunnelIsOnlyForAPlainServerOnThisMachine() {
    let local = "http://127.0.0.1:8000"
    #expect(SSHTunnel.target(host: " vibe-vm ", server: local) == .init(host: "vibe-vm", port: 8000))
    #expect(SSHTunnel.target(host: "me@example.com", server: "http://localhost:9000")?.port == 9000)
    #expect(SSHTunnel.target(host: "", server: local) == nil)
    #expect(SSHTunnel.target(host: "-oProxyCommand=true", server: local) == nil)
    #expect(SSHTunnel.target(host: "two words", server: local) == nil)
    #expect(SSHTunnel.target(host: "vibe-vm", server: "https://example.com:443") == nil)
    #expect(SSHTunnel.target(host: "vibe-vm", server: "http://example.com:8000") == nil)
    #expect(SSHTunnel.target(host: "vibe-vm", server: "http://127.0.0.1") == nil)
}

@MainActor
@Test func theForwardUsesTheLocalPortAndTheServersAPIPort() {
    let arguments = SSHTunnel.arguments(.init(host: "vibe-vm", port: 9000))
    #expect(arguments.contains("9000:localhost:8000"))
    #expect(arguments.contains("BatchMode=yes"))
    #expect(arguments.last == "vibe-vm")
}

@MainActor
@Test func aTunnelOpenedElsewhereIsUsed() async {
    let listener = Listener()
    defer { listener.close() }
    // `false` would be reported as a failure if it were run.
    let tunnel = SSHTunnel(executable: "/usr/bin/false", timeout: .seconds(5))
    tunnel.configure(host: "vibe-vm", server: "http://127.0.0.1:\(listener.port)")
    await tunnel.ensure()
    #expect(tunnel.failure == nil)
}

@MainActor
@Test func aTunnelThatCannotOpenSaysSo() async {
    let tunnel = SSHTunnel(executable: "/usr/bin/false", timeout: .seconds(5))
    tunnel.configure(host: "vibe-vm", server: "http://127.0.0.1:\(freePort())")
    await tunnel.ensure()
    #expect(tunnel.failure == "ssh stopped without saying why.")
    tunnel.configure(host: "", server: "http://127.0.0.1:8000")
    #expect(tunnel.failure == nil)
    #expect(tunnel.command == nil)
}

/// Opens a real tunnel on a spare port: `HNPAL_TEST_SSH_HOST=vibe-vm sh macos/scripts/test.sh`.
@MainActor
@Test(.enabled(if: ProcessInfo.processInfo.environment["HNPAL_TEST_SSH_HOST"] != nil))
func aRealTunnelOpensAndCloses() async throws {
    let host = ProcessInfo.processInfo.environment["HNPAL_TEST_SSH_HOST"] ?? ""
    let port = freePort()
    let tunnel = SSHTunnel()
    tunnel.configure(host: host, server: "http://127.0.0.1:\(port)")
    async let first: Void = tunnel.ensure()
    async let second: Void = tunnel.ensure()
    _ = await (first, second)
    #expect(tunnel.failure == nil)
    let (_, response) = try await URLSession.shared.data(from: URL(string: "http://127.0.0.1:\(port)/api/health")!)
    #expect((response as? HTTPURLResponse)?.statusCode == 200)
    tunnel.stop()
    try await Task.sleep(for: .seconds(1))
    #expect(!SSHTunnel.isListening(port))
}
#endif
