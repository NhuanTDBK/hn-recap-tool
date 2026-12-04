import Foundation
import Testing
@testable import HNPalKit

/// Two pages of feed posts, then whatever `failure` says.
private actor StubState {
    var failure: APIError?
    func fail(with error: APIError?) { failure = error }
}

private struct StubClient: APIClientProtocol {
    let state = StubState()

    private func card(_ n: Int) throws -> PostCard {
        let json = """
        {"id":"p\(n)","hn_id":\(n),"title":"Post \(n)","url":"https://example.com/\(n)","domain":"example.com",
         "score":1,"comments":0,"created_at":"2026-12-04T09:00:00Z","summary":"s","key_points":[],"image_url":null}
        """
        return try JSONDecoder.api.decode(PostCard.self, from: Data(json.utf8))
    }

    func feed(before: String?) async throws -> Page<PostCard> {
        if let failure = await state.failure { throw failure }
        return before == nil
            ? Page(items: [try card(1), try card(2)], nextCursor: "more")
            : Page(items: [try card(2), try card(3)], nextCursor: nil)
    }

    func picks(before: String?) async throws -> Page<PostCard> { Page(items: [], nextCursor: nil) }
    func saved(before: String?) async throws -> Page<PostCard> { Page(items: [], nextCursor: nil) }
    func blogs(source: String?, before: String?) async throws -> Page<BlogPostCard> { Page(items: [], nextCursor: nil) }
    func blogSources() async throws -> [BlogSourceInfo] { [BlogSourceInfo(key: "a", name: "A", count: 4)] }
    func article(id: String, isBlog: Bool) async throws -> String? { nil }
}

@MainActor
@Test func pagesAreAppendedWithoutRepeats() async {
    let model = AppModel(client: StubClient())
    model.section = .feed
    await model.appeared()
    #expect(model.visibleEntries.map(\.id) == ["p1", "p2"])
    #expect(model.badge(for: .feed) == nil)  // more pages: the total is unknown
    await model.loadMore()
    #expect(model.visibleEntries.map(\.id) == ["p1", "p2", "p3"])
    #expect(model.badge(for: .feed) == 3)
    #expect(model.badge(for: .blogs(source: nil)) == 4)
}

@MainActor
@Test func aFailedRefreshKeepsWhatIsOnScreen() async {
    let client = StubClient()
    let model = AppModel(client: client)
    model.section = .feed
    await model.appeared()
    await client.state.fail(with: .unreachable)
    await model.refresh()
    #expect(model.visibleEntries.count == 2)
    #expect(model.banner == .unreachable)
    await client.state.fail(with: nil)
    await model.refresh()
    #expect(model.banner == nil)
}

@MainActor
@Test func aFirstLoadThatFailsExplainsItself() async {
    let client = StubClient()
    await client.state.fail(with: .unauthorized)
    let model = AppModel(client: client)
    model.section = .feed
    await model.appeared()
    #expect(model.phase == .failed(APIError.unauthorized.localizedDescription))
}

@Test(arguments: [
    ("http://127.0.0.1:8000", true), ("http://localhost:8000", true), ("https://hn.example.com", true),
    ("http://hn.example.com", false), ("http://192.168.1.5:8000", false), ("file:///etc/passwd", false), ("", false),
])
func plainHTTPOnlyToThisMachine(server: String, allowed: Bool) {
    #expect((HTTPClient.validated(server) != nil) == allowed)
}

@Test func onlyWebLinksAreFollowed() {
    #expect(webURL(URL(string: "https://example.com")) != nil)
    #expect(webURL(URL(string: "file:///etc/passwd")) == nil)
    #expect(webURL(URL(string: "x-apple.systempreferences:")) == nil)
}

@Test func articleBlocks() {
    let blocks = ArticleBlock.parse("# Title\n\nOne\ntwo\n\n```\nlet x = 1\n\nlet y = 2\n```\n#hashtag")
    #expect(blocks == [.heading("Title"), .paragraph("One\ntwo"), .code("let x = 1\n\nlet y = 2"), .paragraph("#hashtag")])
}

@Test func sampleDataStillDecodes() async throws {
    let client = FixtureClient()
    #expect(try await !client.feed(before: nil).items.isEmpty)
    #expect(try await client.blogSources().allSatisfy { ($0.count ?? 0) > 0 })
}

@Test func oldSummariesAreSplitIntoSentences() {
    let text = "A poisoned `.pyc` in `__pycache__` and a malicious `.git/config` run code, e.g. when a tool reads them. "
        + "Against the stock agent the first six traps hooked 33 of 36 runs, the fastest in 27 seconds. "
        + "It works."
    let blocks = SummaryText.blocks(text)
    #expect(blocks.count == 2)  // the short last sentence stays with the second
    #expect(SummaryText.plain(text).hasPrefix("A poisoned .pyc in __pycache__ and"))
}

@Test func takeawayAndPointsKeepTheirShape() {
    let text = "Seven honeypots attack pentest agents.\n\n• The first six hooked 33 of 36 runs. The seventh won 8 of 8.\n• Uses `.pyc` files."
    #expect(SummaryText.blocks(text) == [
        .paragraph("Seven honeypots attack pentest agents."),
        .point("The first six hooked 33 of 36 runs. The seventh won 8 of 8."),
        .point("Uses `.pyc` files."),
    ])
    #expect(SummaryText.plain(text).hasPrefix("Seven honeypots attack pentest agents. The first six"))
    #expect(!SummaryText.plain(text).contains("•"))
}
