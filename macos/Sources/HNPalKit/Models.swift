import Foundation

// Mirrors of the API response shapes. The fixtures use the same JSON.

public struct Page<Item: Decodable & Sendable>: Decodable, Sendable {
    public let items: [Item]
    public let nextCursor: String?

    public init(items: [Item], nextCursor: String?) {
        self.items = items
        self.nextCursor = nextCursor
    }
}

public struct PostCard: Decodable, Sendable, Identifiable {
    public let id: String
    public let hnId: Int
    public let title: String
    public let url: URL?
    public let domain: String
    public let score: Int
    public let comments: Int
    public let createdAt: Date
    public let summary: String
    public let keyPoints: [String]
    public let imageUrl: URL?
    // Set on picks only.
    public let fitScore: Int?
    public let topic: String?
    public let kind: String?
    public let reason: String?
    // Set on saved posts only: manual, more or auto.
    public let saveSource: String?

    public var hnURL: URL? { URL(string: "https://news.ycombinator.com/item?id=\(hnId)") }
}

public struct BlogPostCard: Decodable, Sendable, Identifiable {
    public let id: String
    public let source: String
    public let sourceName: String
    public let title: String
    public let url: URL
    public let category: String?
    public let publishedAt: Date
    public let summary: String
    public let imageUrl: URL?
}

public struct BlogSourceInfo: Decodable, Sendable, Identifiable, Hashable {
    public let key: String
    public let name: String
    /// How many summarized posts the server has.
    public let count: Int?
    public var id: String { key }

    public init(key: String, name: String, count: Int? = nil) {
        self.key = key
        self.name = name
        self.count = count
    }
}
