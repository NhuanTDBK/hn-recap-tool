import HNPalKit
import SwiftUI

// The sidebar gets its floating glass from NavigationSplitView; no backgrounds of its own.
struct SidebarView: View {
    @Bindable var model: AppModel
    let addSource: () -> Void

    private var selection: Binding<HNPalKit.Section?> {
        Binding(get: { model.section }, set: { if let new = $0 { model.section = new } })
    }

    var body: some View {
        List(selection: selection) {
            SwiftUI.Section("Hacker News") {
                row("Picks", "star", .picks)
                row("Feed", "list.bullet", .feed)
                row("Saved", "bookmark", .saved)
            }
            SwiftUI.Section("Company blogs") {
                row("All blogs", "doc.richtext", .blogs(source: nil))
                ForEach(model.sources) { source in
                    row(source.name, "building.2", .blogs(source: source.key))
                }
                Button(action: addSource) {
                    Label {
                        Text("Add source")
                    } icon: {
                        Image(systemName: "plus").foregroundStyle(.tint)
                    }
                }
                .buttonStyle(.plain)
                .foregroundStyle(.secondary)
            }
        }
        .safeAreaInset(edge: .bottom) {
            VStack(alignment: .leading, spacing: 6) {
                Label {
                    Text(status.text)
                } icon: {
                    Image(systemName: "circle.fill")
                        .font(.system(size: 7))
                        .foregroundStyle(status.color)
                }
                SettingsLink {
                    Label("Settings", systemImage: "gearshape")
                }
                .buttonStyle(.plain)
            }
            .font(.callout)
            .foregroundStyle(.secondary)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(14)
        }
    }

    private var status: (text: String, color: Color) {
        switch model.banner {
        case .unreachable: ("Offline", .red)
        case .problem: ("Server problem", .orange)
        case nil: (model.isSample ? "Sample data" : "Connected", .green)
        }
    }

    private func row(_ title: String, _ icon: String, _ section: HNPalKit.Section) -> some View {
        Label {
            Text(title)
        } icon: {
            // Sidebar icons ignore the app tint unless asked; the selected row stays white.
            Image(systemName: icon)
                .foregroundStyle(model.section == section ? AnyShapeStyle(.primary) : AnyShapeStyle(.tint))
        }
            .badge(model.badge(for: section) ?? 0)  // zero hides the badge
            .tag(section)
    }
}
