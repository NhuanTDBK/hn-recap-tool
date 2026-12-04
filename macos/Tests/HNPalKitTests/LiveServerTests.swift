import Foundation
import Testing
@testable import HNPalKit

private let environment = ProcessInfo.processInfo.environment

/// Reads every endpoint of a running API. Skipped unless `HNPAL_TEST_SERVER` is set:
/// `HNPAL_TEST_SERVER=http://127.0.0.1:8000 HNPAL_API_TOKEN=... sh scripts/test.sh`
@Test(.enabled(if: environment["HNPAL_TEST_SERVER"] != nil))
func everyEndpointDecodes() async throws {
    let server = environment["HNPAL_TEST_SERVER"] ?? ""
    let client = HTTPClient(server: server, token: environment["HNPAL_API_TOKEN"] ?? "")

    let feed = try await client.feed(before: nil)
    var seen = feed.items.map(\.id)
    var cursor = feed.nextCursor
    var pages = 1
    while let next = cursor, pages < 3 {
        let page = try await client.feed(before: next)
        seen += page.items.map(\.id)
        cursor = page.nextCursor
        pages += 1
    }
    #expect(Set(seen).count == seen.count)  // no post twice across pages

    let picks = try await client.picks(before: nil)
    let saved = try await client.saved(before: nil)
    let blogs = try await client.blogs(source: nil, before: nil)
    let sources = try await client.blogSources()
    print("feed \(seen.count) in \(pages) pages, picks \(picks.items.count), saved \(saved.items.count),",
          "blogs \(blogs.items.count), sources \(sources.map(\.key))")

    if let first = sources.first {
        let filtered = try await client.blogs(source: first.key, before: nil)
        #expect(filtered.items.allSatisfy { $0.source == first.key })
    }
    if let post = feed.items.first {
        let article = try await client.article(id: post.id, isBlog: false)
        print("post article:", article?.prefix(40) ?? "none")
    }
    if let blog = blogs.items.first {
        let article = try await client.article(id: blog.id, isBlog: true)
        print("blog article:", ArticleBlock.parse(article ?? "").count, "blocks")
    }

    await #expect(throws: APIError.unauthorized) {
        try await HTTPClient(server: server, token: "wrong").blogSources()
    }
    await #expect(throws: APIError.unreachable) {
        try await HTTPClient(server: "http://127.0.0.1:1", token: "").blogSources()
    }
}
