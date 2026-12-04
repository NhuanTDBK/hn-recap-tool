import AppKit
import HNPalKit
import SwiftUI

struct ConnectionBanner: View {
    let notice: Notice
    private let command = "ssh -N -L 8000:localhost:8000 vibe-vm"
    @State private var copied = false

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            switch notice {
            case .unreachable:
                Label("Can't reach the server", systemImage: "wifi.exclamationmark")
                    .font(.headline)
                Text("Start the SSH tunnel, then press Refresh.")
                HStack {
                    Text(command)
                        .font(.system(.callout, design: .monospaced))
                        .textSelection(.enabled)
                    Button(copied ? "Copied" : "Copy") {
                        NSPasteboard.general.clearContents()
                        NSPasteboard.general.setString(command, forType: .string)
                        copied = true
                    }
                }
            case .problem(let message):
                Label(message, systemImage: "exclamationmark.triangle")
            }
        }
        .padding(16)
        .glassEffect(.regular.tint(.red.opacity(0.3)), in: .rect(cornerRadius: 20))
    }
}

/// Mockup of adding an RSS feed. The check and its results are simulated.
struct AddSourceSheet: View {
    let model: AppModel
    @Environment(\.dismiss) private var dismiss
    @State private var address = ""
    @State private var name = ""
    @State private var checked = false
    @State private var message = ""

    var body: some View {
        if model.isSample {
            mockForm
        } else {
            VStack(alignment: .leading, spacing: 12) {
                Text("Add blog source").font(.title3.bold())
                Text("Adding a source from the app isn't available yet. For now, sources are added to the server's code.")
                    .fixedSize(horizontal: false, vertical: true)
                HStack {
                    Spacer()
                    Button("Close") { dismiss() }
                        .keyboardShortcut(.defaultAction)
                }
            }
            .padding(20)
            .frame(width: 440)
        }
    }

    private var mockForm: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Add blog source").font(.title3.bold())
            Form {
                TextField("RSS feed", text: $address, prompt: Text("https://example.com/feed.xml"))
                    .onChange(of: address) { checked = false; message = "" }
                TextField("Name", text: $name, prompt: Text("Shown in the sidebar"))
            }
            .textFieldStyle(.roundedBorder)
            if checked {
                VStack(alignment: .leading, spacing: 3) {
                    Text("• Sample post: newest entry in the feed")
                    Text("• Sample post: second entry")
                    Text("• Sample post: third entry")
                }
                .font(.callout)
            }
            Text("Only sites with an RSS feed can be added here. Other sites need a crawler written in code.")
                .font(.caption)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            HStack {
                Text(message).foregroundStyle(.secondary)
                Spacer()
                Button("Cancel") { dismiss() }
                    .keyboardShortcut(.cancelAction)
                Button("Check feed", action: check)
                Button("Add source") {
                    model.addSource(name: name)
                    dismiss()
                }
                .buttonStyle(.glassProminent)
                .disabled(!checked || name.trimmingCharacters(in: .whitespaces).isEmpty)
            }
        }
        .padding(20)
        .frame(width: 440)
    }

    private func check() {
        guard let url = URL(string: address.trimmingCharacters(in: .whitespaces)),
              ["http", "https"].contains(url.scheme), let host = url.host()
        else {
            message = "Enter a full web address."
            return
        }
        if model.offline {
            message = "Server unreachable."
            return
        }
        if name.isEmpty { name = host.replacingOccurrences(of: "www.", with: "") }
        checked = true
        message = "Feed found"
    }
}

struct SettingsView: View {
    let model: AppModel
    @AppStorage("serverURL") private var storedServer = HTTPClient.defaultServer
    @AppStorage(Theme.key) private var themeHex = Theme.defaultHex
    @State private var server = ""
    @State private var token = ""
    @State private var result = ""
    @State private var busy = false

    var body: some View {
        Form {
            SwiftUI.Section("Appearance") {
                ColorPicker("Colour", selection: themeColor, supportsOpacity: false)
                Button("Reset to gray") { themeHex = Theme.defaultHex }
                    .disabled(themeHex == Theme.defaultHex)
            }
            SwiftUI.Section("Server") {
                TextField("Server URL", text: $server)
                SecureField("API token", text: $token, prompt: Text("API_TOKEN from the server's .env"))
                HStack {
                    Button("Test connection", action: test)
                    Button("Save and reconnect", action: save)
                        .keyboardShortcut(.defaultAction)
                    if busy { ProgressView().controlSize(.small) }
                }
                if !result.isEmpty {
                    Text(result).foregroundStyle(.secondary)
                }
                if model.isSample {
                    Text("Showing sample data (--mock), so these settings are not used.")
                        .foregroundStyle(.secondary)
                }
            }
            .disabled(model.isSample)
        }
        .formStyle(.grouped)
        .frame(width: 440)
        .fixedSize(horizontal: false, vertical: true)
        .onAppear {
            guard !model.isSample else { return }
            server = storedServer
            token = TokenStore.load() ?? ""
        }
    }

    private var themeColor: Binding<Color> {
        Binding(get: { Theme.color(themeHex) }, set: { themeHex = $0.hex ?? themeHex })
    }

    private var client: HTTPClient { HTTPClient(server: server, token: token) }

    private func test() {
        let client = client
        busy = true
        result = ""
        Task {
            do {
                // Needs the token, unlike the health check.
                _ = try await client.blogSources()
                result = "Connected."
            } catch {
                result = error.localizedDescription
            }
            busy = false
        }
    }

    private func save() {
        storedServer = server
        let saved = TokenStore.save(token.trimmingCharacters(in: .whitespacesAndNewlines))
        result = saved ? "Saved." : "The Keychain refused to store the token."
        let client = client
        Task { await model.use(client) }
    }
}
