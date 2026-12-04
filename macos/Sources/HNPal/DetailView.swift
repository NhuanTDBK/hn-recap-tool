import AppKit
import HNPalKit
import SwiftUI

struct DetailView: View {
    let model: AppModel

    var body: some View {
        if let entry = model.selectedEntry, !model.showLoading {
            EntryDetail(model: model, entry: entry)
                .id(entry.id)
        } else {
            ContentUnavailableView("No selection", systemImage: "text.page", description: Text("Choose a post from the list."))
        }
    }
}

private struct EntryDetail: View {
    let model: AppModel
    let entry: Entry
    @State private var atTop = true

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                if let url = entry.imageURL {
                    CoverImage(url: url)
                }
                VStack(alignment: .leading, spacing: 20) {
                    header
                    TitledBlock("Summary") { SummaryBody(text: entry.summary) }
                    if !entry.keyPoints.isEmpty {
                        TitledBlock("Key points") {
                            ForEach(entry.keyPoints, id: \.self) { point in
                                Label(point, systemImage: "circle.fill")
                                    .labelStyle(BulletLabelStyle())
                            }
                        }
                    }
                    if let reason = entry.reason {
                        ReasonCard(reason: reason)
                    }
                    ArticleView(model: model, entry: entry)
                }
                .font(.body)
                .lineSpacing(3)
                .textSelection(.enabled)
                .frame(maxWidth: 620, alignment: .leading)
                .padding(28)
                .padding(.bottom, 64)
            }
        }
        // A cover runs up under the glass toolbar; text-only posts stay below it.
        .ignoresSafeArea(edges: entry.imageURL == nil ? [] : .top)
        .scrollEdgeEffectStyle(.soft, for: .top)
        // At rest the cover shows through the toolbar; once text scrolls up there, it fades again.
        .scrollEdgeEffectHidden(entry.imageURL != nil && atTop, for: .top)
        .onScrollGeometryChange(for: Bool.self) { $0.contentOffset.y + $0.contentInsets.top < 200 } action: { atTop = $1 }
        .overlay(alignment: .bottom) {
            ActionBar(entry: entry).padding(.bottom, 16)
        }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(entry.title)
                .font(.title.bold())
            Text("\(entry.origin) · \(entry.date.formatted(.relative(presentation: .named)))")
                .font(.callout)
                .foregroundStyle(.secondary)
            GlassEffectContainer(spacing: 6) {
                ChipFlow(chips: chips)
            }
        }
    }

    private var chips: [String] {
        var chips: [String] = []
        if let score = entry.score { chips.append("▲ \(score)") }
        if let comments = entry.comments { chips.append("\(comments) comments") }
        if entry.score == nil { chips.append(entry.origin) }
        if let category = entry.category { chips.append(category) }
        if let fit = entry.fitScore { chips.append("Fit \(fit)/5") }
        if let topic = entry.topic { chips.append(topic) }
        if let kind = entry.kind { chips.append(kind == "explore" ? "Explore" : "Matches taste") }
        if let label = entry.saveLabel { chips.append(label) }
        return chips
    }
}

/// A heading kept close to its own text, so each part of the page reads as one block.
private struct TitledBlock<Content: View>: View {
    private let title: String
    private let content: Content

    init(_ title: String, @ViewBuilder content: () -> Content) {
        self.title = title
        self.content = content()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(.headline).foregroundStyle(.secondary)
            content
        }
    }
}

/// The takeaway and its points, or short paragraphs, in a larger size with `code` set apart.
private struct SummaryBody: View {
    let text: String

    var body: some View {
        let blocks = SummaryText.blocks(text)
        let hasPoints = blocks.contains { if case .point = $0 { true } else { false } }
        VStack(alignment: .leading, spacing: 12) {
            ForEach(Array(blocks.enumerated()), id: \.offset) { index, block in
                switch block {
                case .paragraph(let paragraph):
                    // Above points, the first line is the takeaway.
                    Text(styled(paragraph))
                        .fontWeight(hasPoints && index == 0 ? .semibold : .regular)
                case .point(let point):
                    Label { Text(styled(point)) } icon: { Image(systemName: "circle.fill") }
                        .labelStyle(BulletLabelStyle())
                }
            }
        }
        .font(.system(size: 15))
        .lineSpacing(6)
        // Summaries are written from crawled pages: follow web links only.
        .environment(\.openURL, OpenURLAction { webURL($0) == nil ? .discarded : .systemAction })
    }

    private func styled(_ paragraph: String) -> AttributedString {
        var text = SummaryText.inline(paragraph)
        let code = text.runs.filter { $0.inlinePresentationIntent?.contains(.code) == true }.map(\.range)
        for range in code {
            text[range].font = .system(size: 13.5, design: .monospaced)
            text[range].backgroundColor = .primary.opacity(0.07)
        }
        return text
    }
}

/// Secondary to the summary, so it sits below it in a quiet box.
private struct ReasonCard: View {
    let reason: String

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Image(systemName: "lightbulb")
                .foregroundStyle(.tint)
            VStack(alignment: .leading, spacing: 3) {
                Text("Why this was picked")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(.secondary)
                Text(reason)
                    .font(.callout)
            }
            Spacer(minLength: 0)
        }
        .padding(12)
        .background(.primary.opacity(0.05), in: .rect(cornerRadius: 10))
    }
}

private struct CoverImage: View {
    let url: URL

    var body: some View {
        AsyncImage(url: url) { phase in
            if let image = phase.image {
                // The image sets no layout width of its own, so a wide picture cannot stretch the pane.
                Color.clear
                    .frame(height: 300)
                    .overlay { image.resizable().scaledToFill() }
                    .clipped()
                    .backgroundExtensionEffect()
            } else {
                // Broken link: leave only the room the toolbar needs.
                Color.clear.frame(height: phase.error == nil ? 300 : 52)
            }
        }
    }
}

/// Glass capsules that wrap to the next line when the pane is narrow.
private struct ChipFlow: View {
    let chips: [String]

    var body: some View {
        WrapLayout(spacing: 6) {
            ForEach(chips, id: \.self) { chip in
                Text(chip)
                    .font(.caption.weight(.semibold))
                    .padding(.horizontal, 10)
                    .padding(.vertical, 5)
                    .glassEffect(.regular, in: .capsule)
            }
        }
    }
}

private struct WrapLayout: Layout {
    let spacing: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let width = proposal.width ?? .infinity
        let frames = frames(width: width, subviews: subviews)
        return CGSize(width: frames.map(\.maxX).max() ?? 0, height: frames.map(\.maxY).max() ?? 0)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        for (view, frame) in zip(subviews, frames(width: bounds.width, subviews: subviews)) {
            view.place(at: CGPoint(x: bounds.minX + frame.minX, y: bounds.minY + frame.minY), proposal: .unspecified)
        }
    }

    private func frames(width: CGFloat, subviews: Subviews) -> [CGRect] {
        var x: CGFloat = 0
        var y: CGFloat = 0
        var rowHeight: CGFloat = 0
        return subviews.map { view in
            let size = view.sizeThatFits(.unspecified)
            if x > 0, x + size.width > width {
                x = 0
                y += rowHeight + spacing
                rowHeight = 0
            }
            let frame = CGRect(origin: CGPoint(x: x, y: y), size: size)
            x += size.width + spacing
            rowHeight = max(rowHeight, size.height)
            return frame
        }
    }
}

private struct ActionBar: View {
    let entry: Entry
    @Environment(\.openURL) private var openURL
    @State private var copied = false

    var body: some View {
        if let link = entry.url ?? entry.hnURL {
            GlassEffectContainer(spacing: 8) {
                HStack(spacing: 8) {
                    Button("Open article") { openURL(link) }
                        .buttonStyle(.glassProminent)
                    if let hnURL = entry.hnURL {
                        Button("Open on HN") { openURL(hnURL) }
                            .buttonStyle(.glass)
                            .tint(nil)
                    }
                    Button(copied ? "Copied" : "Copy link") {
                        NSPasteboard.general.clearContents()
                        NSPasteboard.general.setString(link.absoluteString, forType: .string)
                        copied = true
                    }
                    .buttonStyle(.glass)
                    .tint(nil)
                }
                .controlSize(.large)
            }
        }
    }
}

private struct BulletLabelStyle: LabelStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            // Level with the middle of the small letters, not sitting on the baseline.
            configuration.icon.font(.system(size: 5))
                .alignmentGuide(.firstTextBaseline) { $0[VerticalAlignment.center] + 4 }
            configuration.title
        }
    }
}
