import Foundation

/// Data access used by the app.
public protocol APIClientProtocol: Sendable {
    func feed(before: String?) async throws -> Page<PostCard>
    func picks(before: String?) async throws -> Page<PostCard>
    func saved(before: String?) async throws -> Page<PostCard>
    func blogs(source: String?, before: String?) async throws -> Page<BlogPostCard>
    func blogSources() async throws -> [BlogSourceInfo]
    /// The article as markdown, or nil when the server has none.
    func article(id: String, isBlog: Bool) async throws -> String?
}

public enum APIError: LocalizedError, Equatable {
    case missingFixture(String)
    case badServerURL
    case unreachable
    case unauthorized
    case server(status: Int, detail: String?)
    case unreadable

    public var errorDescription: String? {
        switch self {
        case .missingFixture(let name): "Sample data file \(name).json is missing."
        case .badServerURL: "The server URL must be https, or http on 127.0.0.1 or localhost."
        case .unreachable: "Can't reach the server."
        case .unauthorized: "The server refused the API token. Check it in Settings."
        case .server(let status, let detail): detail ?? "The server answered with error \(status)."
        case .unreadable: "The server's answer could not be read. Is the app older than the server?"
        }
    }
}

extension JSONDecoder {
    static var api: JSONDecoder {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        decoder.dateDecodingStrategy = .iso8601
        return decoder
    }
}

private struct ArticleBody: Decodable {
    let markdown: String?
}

private struct ErrorBody: Decodable {
    let detail: String?
}

/// Talks to the read-only API, normally through an SSH tunnel on localhost.
public struct HTTPClient: APIClientProtocol {
    public static let defaultServer = "http://127.0.0.1:8000"
    /// Posts read at a time; the next ones are read on reaching the end of the list.
    public static let pageSize = 20

    private let base: URL?
    private let token: String
    private let session: URLSession
    private let connect: (@Sendable () async -> Void)?

    /// `connect` runs before each request, to open whatever the request travels through.
    public init(server: String, token: String, connect: (@Sendable () async -> Void)? = nil) {
        base = Self.validated(server)
        self.connect = connect
        self.token = token.trimmingCharacters(in: .whitespacesAndNewlines)
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = 15
        session = URLSession(configuration: configuration)
    }

    /// Plain http is only allowed to this machine, so the token never crosses a network unencrypted.
    static func validated(_ server: String) -> URL? {
        guard let url = URL(string: server.trimmingCharacters(in: .whitespacesAndNewlines)),
              let scheme = url.scheme?.lowercased(), let host = url.host()
        else { return nil }
        let local = ["127.0.0.1", "localhost"].contains(host.lowercased())
        return scheme == "https" || (scheme == "http" && local) ? url : nil
    }

    public func feed(before: String?) async throws -> Page<PostCard> {
        try await page("api/feed", before: before)
    }

    public func picks(before: String?) async throws -> Page<PostCard> {
        try await page("api/picks", before: before)
    }

    public func saved(before: String?) async throws -> Page<PostCard> {
        try await page("api/saved", before: before)
    }

    public func blogs(source: String?, before: String?) async throws -> Page<BlogPostCard> {
        try await page("api/blogs", query: source.map { [URLQueryItem(name: "source", value: $0)] } ?? [], before: before)
    }

    public func blogSources() async throws -> [BlogSourceInfo] {
        try await get("api/blogs/sources")
    }

    public func article(id: String, isBlog: Bool) async throws -> String? {
        let body: ArticleBody = try await get("api/\(isBlog ? "blogs" : "posts")/\(id)")
        return body.markdown
    }

    private func page<T: Decodable>(_ path: String, query: [URLQueryItem] = [], before: String?) async throws -> T {
        var items = query + [URLQueryItem(name: "limit", value: String(Self.pageSize))]
        if let before { items.append(URLQueryItem(name: "before", value: before)) }
        return try await get(path, query: items)
    }

    private func get<T: Decodable>(_ path: String, query items: [URLQueryItem] = []) async throws -> T {
        guard let base else { throw APIError.badServerURL }
        var url = base.appending(path: path)
        if !items.isEmpty { url.append(queryItems: items) }
        var request = URLRequest(url: url)
        if !token.isEmpty { request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }

        await connect?()

        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await session.data(for: request)
        } catch let error as URLError where error.code == .cancelled {
            throw CancellationError()
        } catch is URLError {
            throw APIError.unreachable
        }
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        if status == 401 { throw APIError.unauthorized }
        guard status == 200 else {
            throw APIError.server(status: status, detail: (try? JSONDecoder.api.decode(ErrorBody.self, from: data))?.detail)
        }
        do {
            return try JSONDecoder.api.decode(T.self, from: data)
        } catch {
            throw APIError.unreadable
        }
    }
}

/// Reads the bundled sample data (`--mock`).
public struct FixtureClient: APIClientProtocol {
    public init() {}

    public func feed(before: String?) async throws -> Page<PostCard> { try load("feed") }
    public func picks(before: String?) async throws -> Page<PostCard> { try load("picks") }
    public func saved(before: String?) async throws -> Page<PostCard> { try load("saved") }

    public func blogs(source: String?, before: String?) async throws -> Page<BlogPostCard> {
        let page: Page<BlogPostCard> = try load("blogs")
        guard let source else { return page }
        return Page(items: page.items.filter { $0.source == source }, nextCursor: nil)
    }

    public func blogSources() async throws -> [BlogSourceInfo] {
        let sources: [BlogSourceInfo] = try load("sources")
        let posts = try await blogs(source: nil, before: nil).items
        return sources.map { source in
            BlogSourceInfo(key: source.key, name: source.name, count: posts.filter { $0.source == source.key }.count)
        }
    }

    public func article(id: String, isBlog: Bool) async throws -> String? {
        "## Sample article\n\nThe crawled article text appears here, rendered from **Markdown**."
    }

    private func load<T: Decodable>(_ name: String) throws -> T {
        guard let url = Self.bundle.url(forResource: name, withExtension: "json", subdirectory: "Fixtures") else {
            throw APIError.missingFixture(name)
        }
        return try JSONDecoder.api.decode(T.self, from: Data(contentsOf: url))
    }

    /// Inside an .app the resource bundle sits in Contents/Resources; `swift run` finds it via `Bundle.module`.
    private static var bundle: Bundle {
        if let url = Bundle.main.resourceURL?.appendingPathComponent("HNPal_HNPalKit.bundle"),
           let packaged = Bundle(url: url) {
            return packaged
        }
        return .module
    }
}
