import Foundation

/// A piece of an article. Only the block types crawled text actually needs.
public enum ArticleBlock: Equatable, Sendable {
    case heading(String)
    case paragraph(String)
    case code(String)

    public static func parse(_ markdown: String) -> [ArticleBlock] {
        var blocks: [ArticleBlock] = []
        var lines: [String] = []
        var inCode = false

        func flush(asCode: Bool = false) {
            let text = lines.joined(separator: "\n")
            lines = []
            if !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                blocks.append(asCode ? .code(text) : .paragraph(text))
            }
        }

        for line in markdown.split(separator: "\n", omittingEmptySubsequences: false).map(String.init) {
            let trimmed = line.trimmingCharacters(in: .whitespaces)
            if trimmed.hasPrefix("```") {
                flush(asCode: inCode)
                inCode.toggle()
            } else if inCode {
                lines.append(line)
            } else if trimmed.isEmpty {
                flush()
            } else if trimmed.hasPrefix("#"), trimmed.drop(while: { $0 == "#" }).first == " " {
                flush()
                blocks.append(.heading(String(trimmed.drop { $0 == "#" }.dropFirst())))
            } else {
                lines.append(line)
            }
        }
        flush(asCode: inCode)
        return blocks
    }
}
