import HNPalKit
import SwiftUI

// Content layer: no glass on rows.
struct PostListView: View {
    @Bindable var model: AppModel
    let addSource: () -> Void

    private var selection: Binding<String?> {
        Binding(get: { model.selectedEntry?.id }, set: { model.selectedID = $0 })
    }

    var body: some View {
        Group {
            if model.showLoading {
                ProgressView("Loading…")
            } else if model.phase == .loading {
                ProgressView("Loading…")
            } else if case .failed(let message) = model.phase {
                ContentUnavailableView {
                    Label("Couldn't load posts", systemImage: "exclamationmark.triangle")
                } description: {
                    Text(message)
                } actions: {
                    Button("Try again") { Task { await model.refresh() } }
                    SettingsLink { Text("Settings") }
                }
            } else if model.visibleEntries.isEmpty, model.cursor == nil {
                emptyState
            } else {
                List(selection: selection) {
                    ForEach(model.visibleEntries) { entry in
                        PostRow(entry: entry)
                            .tag(entry.id)
                    }
                    if model.cursor != nil {
                        moreRow
                    }
                }
                // Read the next page when scrolling gets near the end. A row's own appearance is no use
                // here: the Mac list prepares rows that are still far off screen.
                .onScrollGeometryChange(for: Bool.self) {
                    $0.contentSize.height > $0.containerSize.height
                        && $0.visibleRect.maxY >= $0.contentSize.height - 200
                } action: { _, nearEnd in
                    // With a search or filter it is the button only, so that a query matching nothing
                    // does not walk through the whole history.
                    if nearEnd, model.query.isEmpty, model.filter == .all {
                        Task { await model.loadMore() }
                    }
                }
                .scrollContentBackground(.hidden)
                // The window toolbar has no background, so keep rows from scrolling up behind the title:
                // a list that does not touch the top edge stays below it.
                .padding(.top, 1)
                .clipped()
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .navigationTitle(model.title)
        .safeAreaInset(edge: .bottom) {
            if model.section.isBlogs {
                Button("Add source", systemImage: "plus", action: addSource)
                    .buttonStyle(.glass)
                    .tint(nil)
                    .padding(10)
            }
        }
    }

    /// A spinner while the next page is read, otherwise a button that reads it.
    private var moreRow: some View {
        Group {
            if model.isLoadingMore {
                ProgressView().controlSize(.small)
            } else {
                Button("Load older posts") { Task { await model.loadMore() } }
            }
        }
        .frame(maxWidth: .infinity)
    }

    @ViewBuilder
    private var emptyState: some View {
        if !model.query.isEmpty || model.filter != .all {
            ContentUnavailableView("No matches", systemImage: "magnifyingglass",
                                   description: Text("Clear the search or filter to see everything."))
        } else if model.section.isBlogs {
            ContentUnavailableView("Nothing here yet", systemImage: "doc.richtext",
                                   description: Text("Posts appear after the next daily run. Only recent ones are summarized."))
        } else {
            ContentUnavailableView("Nothing here yet", systemImage: "tray",
                                   description: Text("New items appear after the next hourly run."))
        }
    }
}

struct PostRow: View {
    let entry: Entry

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            VStack(alignment: .leading, spacing: 4) {
                Text(entry.title)
                    .font(.headline)
                    .lineLimit(3)
                Text(SummaryText.plain(entry.summary))
                    .font(.callout)
                    .foregroundStyle(.secondary)
                    .lineLimit(2)
                Text(metaLine)
                    .font(.caption)
                    .monospacedDigit()
                    .foregroundStyle(.secondary)
                    .lineLimit(2)
                if let fit = entry.fitScore {
                    HStack(spacing: 6) {
                        FitDots(score: fit)
                        if let topic = entry.topic {
                            Text(topic).lineLimit(1)
                        }
                        if entry.kind == "explore" {
                            Text("Explore").foregroundStyle(.tint)
                        }
                    }
                    .font(.caption)
                }
                if let label = entry.saveLabel {
                    Label(label, systemImage: "bookmark.fill")
                        .font(.caption)
                }
            }
            Spacer(minLength: 0)
            if let url = entry.imageURL {
                RemoteImage(url: url) { image in
                    image.resizable().scaledToFill()
                        .frame(width: 64, height: 64)
                        .clipShape(.rect(cornerRadius: 10))
                }
            }
        }
        .padding(.vertical, 6)
    }

    private var metaLine: String {
        // Non-breaking spaces keep "13 hr ago" together when the line wraps.
        let when = entry.date.formatted(.relative(presentation: .numeric, unitsStyle: .narrow))
            .replacingOccurrences(of: " ", with: "\u{00a0}")
        if let score = entry.score, let comments = entry.comments {
            return "\(entry.origin) · ▲ \(score) · \(comments) comments · \(when)"
        }
        return [entry.origin, entry.category, when].compactMap { $0 }.joined(separator: " · ")
    }
}

struct FitDots: View {
    let score: Int

    var body: some View {
        HStack(spacing: 2) {
            ForEach(1...5, id: \.self) { i in
                Image(systemName: i <= score ? "circle.fill" : "circle")
                    .font(.system(size: 7))
            }
        }
        .foregroundStyle(.tint)
        .accessibilityElement()
        .accessibilityLabel("Fit \(score) of 5")
    }
}

/// A post image. Shows nothing at all when the link is broken or still loading.
struct RemoteImage<Content: View>: View {
    let url: URL
    @ViewBuilder let content: (Image) -> Content

    var body: some View {
        AsyncImage(url: url) { phase in
            if let image = phase.image {
                content(image)
            }
        }
    }
}
