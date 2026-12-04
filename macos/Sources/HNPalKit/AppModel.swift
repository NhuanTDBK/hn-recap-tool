import Foundation
import Observation

public enum Section: Hashable, Sendable {
    case feed, picks, saved
    case blogs(source: String?)

    public var isBlogs: Bool {
        if case .blogs = self { true } else { false }
    }
}

public enum ListFilter: String, CaseIterable, Sendable, Identifiable {
    case all, popular, matching, explore, byYou, fromMore, auto
    public var id: String { rawValue }

    public var label: String {
        switch self {
        case .all: "All posts"
        case .popular: "450+ points"
        case .matching: "Matches taste"
        case .explore: "Explore"
        case .byYou: "Saved by you"
        case .fromMore: "From More"
        case .auto: "Auto-saved"
        }
    }
}

/// Only web links are opened or loaded: addresses come from crawled pages.
public func webURL(_ url: URL?) -> URL? {
    guard let url, ["http", "https"].contains(url.scheme?.lowercased() ?? "") else { return nil }
    return url
}

/// One row and detail page, whether it came from Hacker News or a company blog.
public struct Entry: Identifiable, Sendable {
    public let id: String
    public let isBlog: Bool
    public let title: String
    public let summary: String
    public let keyPoints: [String]
    public let url: URL?
    public let hnURL: URL?
    public let imageURL: URL?
    public let date: Date
    /// Domain for Hacker News, source name for blogs.
    public let origin: String
    public let category: String?
    public let score: Int?
    public let comments: Int?
    public let fitScore: Int?
    public let topic: String?
    public let kind: String?
    public let reason: String?
    public let saveSource: String?

    public var saveLabel: String? {
        switch saveSource {
        case "manual": "Saved by you"
        case "more": "From More"
        case "auto": "Auto-saved pick"
        default: nil
        }
    }

    init(_ post: PostCard) {
        id = post.id; isBlog = false; title = post.title; summary = post.summary; keyPoints = post.keyPoints
        url = webURL(post.url); hnURL = post.hnURL; imageURL = webURL(post.imageUrl); date = post.createdAt
        origin = post.domain; category = nil; score = post.score; comments = post.comments
        fitScore = post.fitScore; topic = post.topic; kind = post.kind; reason = post.reason
        saveSource = post.saveSource
    }

    init(_ post: BlogPostCard) {
        id = post.id; isBlog = true; title = post.title; summary = post.summary; keyPoints = []
        url = webURL(post.url); hnURL = nil; imageURL = webURL(post.imageUrl); date = post.publishedAt
        origin = post.sourceName; category = post.category; score = nil; comments = nil
        fitScore = nil; topic = nil; kind = nil; reason = nil; saveSource = nil
    }
}

/// Why the window shows a banner.
public enum Notice: Equatable, Sendable {
    case unreachable
    case problem(String)
}

@MainActor
@Observable
public final class AppModel {
    public enum Phase: Equatable, Sendable { case loading, loaded, failed(String) }

    private struct ListState {
        var entries: [Entry] = []
        var next: String?
        var phase: Phase = .loading
        /// False once a refresh asks for the list to be read again.
        var isFresh = false
        var isLoadingMore = false
    }

    public private(set) var sources: [BlogSourceInfo] = []
    public private(set) var notice: Notice?
    public private(set) var isSample: Bool
    public var section: Section = .picks { didSet { selectedID = nil; filter = .all } }
    public var selectedID: String?
    public var query = ""
    public var filter: ListFilter = .all
    /// Mockup switches for states the sample data cannot produce.
    public var offline = false
    public var showEmpty = false
    public var showLoading = false

    private var lists: [Section: ListState] = [:]
    private var client: any APIClientProtocol
    /// Bumped by refresh, so that answers to older requests are dropped.
    private var generation = 0

    public init(client: any APIClientProtocol, isSample: Bool = false) {
        self.client = client
        self.isSample = isSample
    }

    // MARK: Loading

    /// Switch to another server and start over.
    public func use(_ client: any APIClientProtocol) async {
        self.client = client
        generation += 1
        lists = [:]
        sources = []
        notice = nil
        await appeared()
    }

    /// Read what is on screen if it has not been read yet.
    public func appeared() async {
        if sources.isEmpty { await loadSources() }
        if lists[section]?.isFresh != true { await load(section) }
    }

    /// Read the sources and the current list again; other lists are re-read when opened.
    public func refresh() async {
        generation += 1
        for key in lists.keys {
            lists[key]?.isFresh = false
            lists[key]?.isLoadingMore = false
        }
        await loadSources()
        await load(section)
    }

    private func loadSources() async {
        let asked = generation
        do {
            let loaded = try await client.blogSources()
            guard asked == generation else { return }
            sources = loaded + sources.filter { $0.key.hasPrefix("added-") }
        } catch is CancellationError {
        } catch {
            if asked == generation { report(error) }
        }
    }

    private func load(_ section: Section) async {
        let asked = generation
        // Entries already shown stay on screen while they are read again.
        if lists[section]?.entries.isEmpty != false { lists[section] = ListState() }
        do {
            let (entries, next) = try await page(of: section, before: nil)
            guard asked == generation else { return }
            lists[section] = ListState(entries: entries, next: next, phase: .loaded, isFresh: true)
            notice = nil
        } catch is CancellationError {
        } catch {
            guard asked == generation else { return }
            report(error)
            if lists[section]?.entries.isEmpty != false {
                lists[section]?.phase = .failed(error.localizedDescription)
            }
        }
    }

    public func loadMore() async {
        let section = section
        let asked = generation
        guard let state = lists[section], let cursor = state.next, !state.isLoadingMore else { return }
        lists[section]?.isLoadingMore = true
        do {
            let (entries, next) = try await page(of: section, before: cursor)
            guard asked == generation else { return }
            let known = Set(lists[section]?.entries.map(\.id) ?? [])
            lists[section]?.entries += entries.filter { !known.contains($0.id) }
            lists[section]?.next = next
        } catch is CancellationError {
        } catch {
            guard asked == generation else { return }
            report(error)
        }
        lists[section]?.isLoadingMore = false
    }

    public func article(for entry: Entry) async throws -> String? {
        try await client.article(id: entry.id, isBlog: entry.isBlog)
    }

    private func page(of section: Section, before: String?) async throws -> ([Entry], String?) {
        switch section {
        case .feed: entries(try await client.feed(before: before))
        case .picks: entries(try await client.picks(before: before))
        case .saved: entries(try await client.saved(before: before))
        case .blogs(let source): entries(try await client.blogs(source: source, before: before))
        }
    }

    private func entries(_ page: Page<PostCard>) -> ([Entry], String?) {
        (page.items.map(Entry.init), page.nextCursor)
    }

    private func entries(_ page: Page<BlogPostCard>) -> ([Entry], String?) {
        (page.items.map(Entry.init), page.nextCursor)
    }

    private func report(_ error: any Error) {
        notice = error as? APIError == .unreachable ? .unreachable : .problem(error.localizedDescription)
    }

    // MARK: What the views read

    public var phase: Phase { lists[section]?.phase ?? .loading }
    public var cursor: String? { lists[section]?.next }
    public var isLoadingMore: Bool { lists[section]?.isLoadingMore ?? false }
    public var banner: Notice? { offline ? .unreachable : notice }

    /// A count only where the whole number is known, not just what has been loaded.
    public func badge(for section: Section) -> Int? {
        switch section {
        case .blogs(let key?):
            return sources.first { $0.key == key }?.count
        case .blogs(nil):
            let counts = sources.compactMap(\.count)
            return counts.isEmpty ? nil : counts.reduce(0, +)
        default:
            guard let state = lists[section], state.phase == .loaded, state.next == nil else { return nil }
            return state.entries.count
        }
    }

    public var visibleEntries: [Entry] {
        guard !showEmpty else { return [] }
        return (lists[section]?.entries ?? []).filter { entry in
            let matchesQuery = query.isEmpty
                || entry.title.localizedCaseInsensitiveContains(query)
                || entry.summary.localizedCaseInsensitiveContains(query)
            let matchesFilter = switch filter {
            case .all: true
            case .popular: (entry.score ?? 0) >= 450
            case .matching: entry.kind == "exploit"
            case .explore: entry.kind == "explore"
            case .byYou: entry.saveSource == "manual"
            case .fromMore: entry.saveSource == "more"
            case .auto: entry.saveSource == "auto"
            }
            return matchesQuery && matchesFilter
        }
    }

    public var selectedEntry: Entry? {
        visibleEntries.first { $0.id == selectedID } ?? visibleEntries.first
    }

    public var availableFilters: [ListFilter] {
        switch section {
        case .feed: [.all, .popular]
        case .picks: [.all, .matching, .explore]
        case .saved: [.all, .byYou, .fromMore, .auto]
        case .blogs: [.all]
        }
    }

    public var title: String {
        switch section {
        case .feed: "Feed"
        case .picks: "Picks"
        case .saved: "Saved"
        case .blogs(let key): sources.first { $0.key == key }?.name ?? "All blogs"
        }
    }

    /// Sample data only: the server has no way to add a source yet.
    public func addSource(name: String) {
        let source = BlogSourceInfo(key: "added-\(sources.count)", name: name)
        sources.append(source)
        query = ""
        section = .blogs(source: source.key)
    }
}
