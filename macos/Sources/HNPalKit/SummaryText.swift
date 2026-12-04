import Foundation

/// Summaries are a takeaway line followed by points, or, for older posts, one dense block.
/// Both carry a little inline markdown at times.
public enum SummaryText {
    public enum Block: Equatable, Sendable {
        case paragraph(String)
        case point(String)
    }

    /// Bulleted lines stay whole. Other lines are broken into one paragraph per sentence.
    public static func blocks(_ text: String) -> [Block] {
        text.split(whereSeparator: \.isNewline).flatMap { line -> [Block] in
            let line = line.trimmingCharacters(in: .whitespaces)
            for marker in ["• ", "- ", "* "] where line.hasPrefix(marker) {
                return [.point(String(line.dropFirst(marker.count)))]
            }
            return sentences(line).map(Block.paragraph)
        }
    }

    /// Bold, links and `code`; anything else stays as written.
    public static func inline(_ text: String) -> AttributedString {
        let options = AttributedString.MarkdownParsingOptions(interpretedSyntax: .inlineOnlyPreservingWhitespace)
        return (try? AttributedString(markdown: text, options: options)) ?? AttributedString(text)
    }

    /// One run of text without markdown or bullet marks, for the list's two-line preview.
    public static func plain(_ text: String) -> String {
        blocks(text).map { block in
            switch block {
            case .paragraph(let line), .point(let line): String(inline(line).characters)
            }
        }
        .joined(separator: " ")
    }

    private static func sentences(_ line: String) -> [String] {
        var result: [String] = []
        line.enumerateSubstrings(in: line.startIndex..., options: .bySentences) { _, _, enclosing, _ in
            let piece = String(line[enclosing])
            // A very short sentence stays with the one before it, and a `code` span is never cut in two.
            if let last = result.last,
               piece.count < 60 || last.filter({ $0 == "`" }).count % 2 == 1 {
                result[result.count - 1] = last + piece
            } else {
                result.append(piece)
            }
        }
        return result.map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
    }
}
