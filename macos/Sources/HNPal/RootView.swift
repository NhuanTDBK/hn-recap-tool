import HNPalKit
import SwiftUI

struct RootView: View {
    @Bindable var model: AppModel
    let tunnel: SSHTunnel
    @State var showAddSource: Bool

    var body: some View {
        NavigationSplitView {
            SidebarView(model: model) { showAddSource = true }
                .navigationSplitViewColumnWidth(min: 190, ideal: 220, max: 280)
        } content: {
            PostListView(model: model) { showAddSource = true }
                .navigationSplitViewColumnWidth(min: 280, ideal: 340, max: 440)
        } detail: {
            DetailView(model: model)
        }
        .containerBackground(for: .window) { Backdrop() }
        // No solid bar: the toolbar buttons float as glass over the content.
        .toolbarBackgroundVisibility(.hidden, for: .windowToolbar)
        .searchable(text: $model.query, placement: .toolbar, prompt: "Search")
        .toolbar {
            ToolbarItem {
                Button("Refresh", systemImage: "arrow.clockwise") { Task { await model.refresh() } }
                    .help("Refresh (⌘R)")
            }
            ToolbarSpacer(.fixed)
            ToolbarItem {
                Menu("Filter", systemImage: "line.3.horizontal.decrease") {
                    Picker("Filter", selection: $model.filter) {
                        ForEach(model.availableFilters) { Text($0.label).tag($0) }
                    }
                    .pickerStyle(.inline)
                }
            }
        }
        .overlay(alignment: .bottom) {
            if let notice = model.banner {
                ConnectionBanner(notice: notice, tunnel: tunnel) { Task { await model.refresh() } }
                    .padding(.bottom, 72)
            }
        }
        .task(id: model.section) { await model.appeared() }
        .sheet(isPresented: $showAddSource) {
            AddSourceSheet(model: model)
        }
    }
}
