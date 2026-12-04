import AppKit
import HNPalKit
import SwiftUI

/// Launch arguments: `--section feed|picks|saved|blogs`, `--appearance light|dark`, and for development
/// `--server URL`. `--mock` shows the sample data, where `--state offline|empty|loading` and
/// `--sheet add` open particular states. `HNPAL_API_TOKEN` in the environment replaces the Keychain token.
/// With `--server` the app opens no SSH tunnel.
struct LaunchOptions {
    private let arguments = ProcessInfo.processInfo.arguments

    func has(_ name: String) -> Bool { arguments.contains("--\(name)") }

    func value(_ name: String) -> String? {
        guard let i = arguments.firstIndex(of: "--\(name)"), i + 1 < arguments.count else { return nil }
        return arguments[i + 1]
    }
}

@main
struct HNPalApp: App {
    @State private var model: AppModel
    @State private var tunnel: SSHTunnel
    private let options = LaunchOptions()

    init() {
        let options = LaunchOptions()
        let mock = options.has("mock")
        let tunnel = SSHTunnel()
        if !mock, options.value("server") == nil {
            tunnel.configure(
                host: UserDefaults.standard.string(forKey: "sshHost") ?? SSHTunnel.defaultHost,
                server: UserDefaults.standard.string(forKey: "serverURL") ?? HTTPClient.defaultServer
            )
        }
        NotificationCenter.default.addObserver(
            forName: NSApplication.willTerminateNotification, object: nil, queue: .main
        ) { _ in
            MainActor.assumeIsolated { tunnel.stop() }
        }
        _tunnel = State(initialValue: tunnel)
        let client: any APIClientProtocol = mock ? FixtureClient() : Self.serverClient(options, tunnel: tunnel)
        let model = AppModel(client: client, isSample: mock)
        switch options.value("section") {
        case "feed": model.section = .feed
        case "saved": model.section = .saved
        case "blogs": model.section = .blogs(source: nil)
        default: model.section = .picks
        }
        model.offline = options.value("state") == "offline"
        model.showEmpty = options.value("state") == "empty"
        model.showLoading = options.value("state") == "loading"
        _model = State(initialValue: model)
    }

    private static func serverClient(_ options: LaunchOptions, tunnel: SSHTunnel) -> HTTPClient {
        HTTPClient(
            server: options.value("server")
                ?? UserDefaults.standard.string(forKey: "serverURL") ?? HTTPClient.defaultServer,
            token: ProcessInfo.processInfo.environment["HNPAL_API_TOKEN"] ?? TokenStore.load() ?? "",
            connect: { await tunnel.ensure() }
        )
    }

    var body: some Scene {
        WindowGroup("HN Pal") {
            RootView(model: model, tunnel: tunnel, showAddSource: options.value("sheet") == "add")
                .frame(minWidth: 900, minHeight: 560)
                .modifier(Themed())
                .task {
                    // `swift run` has no bundle, so ask to be a normal foreground app.
                    NSApplication.shared.setActivationPolicy(.regular)
                    if let appearance = options.value("appearance") {
                        NSApplication.shared.appearance = NSAppearance(named: appearance == "dark" ? .darkAqua : .aqua)
                    }
                }
        }
        .defaultSize(width: 1240, height: 780)
        .commands {
            CommandGroup(after: .toolbar) {
                Button("Refresh") { Task { await model.refresh() } }
                    .keyboardShortcut("r")
            }
            CommandMenu("Mockup") {
                Group {
                    Toggle("Offline", isOn: $model.offline)
                    Toggle("Empty list", isOn: $model.showEmpty)
                    Toggle("Loading", isOn: $model.showLoading)
                }
                .disabled(!model.isSample)
            }
        }

        Settings {
            SettingsView(model: model, tunnel: tunnel)
                .modifier(Themed())
        }
    }
}
