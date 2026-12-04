import HNPalKit
import SwiftUI

/// "Show full article": read from the server the first time it is opened.
struct ArticleView: View {
    private enum Content {
        case waiting
        case blocks([ArticleBlock])
        case missing
        case failed(String)
    }

    let model: AppModel
    let entry: Entry
    @State private var expanded = false
    @State private var content = Content.waiting

    var body: some View {
        DisclosureGroup("Show full article", isExpanded: $expanded) {
            Group {
                switch content {
                case .waiting:
                    ProgressView().controlSize(.small)
                case .blocks(let blocks):
                    article(blocks)
                case .missing:
                    Text("No article text was saved for this post.").foregroundStyle(.secondary)
                case .failed(let message):
                    Text(message).foregroundStyle(.secondary)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.top, 8)
        }
        .task(id: expanded) { await load() }
        // Article text comes from crawled pages: follow web links only.
        .environment(\.openURL, OpenURLAction { webURL($0) == nil ? .discarded : .systemAction })
    }

    private func load() async {
        guard expanded else { return }
        if case .blocks = content { return }
        content = .waiting
        do {
            let markdown = try await model.article(for: entry) ?? ""
            let blocks = ArticleBlock.parse(markdown)
            content = blocks.isEmpty ? .missing : .blocks(blocks)
        } catch is CancellationError {
        } catch {
            content = .failed(error.localizedDescription)
        }
    }

    private func article(_ blocks: [ArticleBlock]) -> some View {
        LazyVStack(alignment: .leading, spacing: 10) {
            ForEach(Array(blocks.enumerated()), id: \.offset) { _, block in
                switch block {
                case .heading(let text):
                    Text(inline(text)).font(.headline)
                case .paragraph(let text):
                    Text(inline(text))
                case .code(let text):
                    Text(text)
                        .font(.system(.callout, design: .monospaced))
                        .padding(10)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(.quaternary, in: .rect(cornerRadius: 8))
                }
            }
        }
    }

    private func inline(_ text: String) -> AttributedString {
        let options = AttributedString.MarkdownParsingOptions(interpretedSyntax: .inlineOnlyPreservingWhitespace)
        return (try? AttributedString(markdown: text, options: options)) ?? AttributedString(text)
    }
}
