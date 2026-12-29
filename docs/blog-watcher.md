# Blog watcher

Once a day, the scheduler reads the watched company blogs, summarizes each new post with one LLM call, and sends it to
a "Blogs" forum topic in the Telegram group. It is separate from the Hacker News pipeline and uses its own table,
`blog_posts`.

## Watched sites

| Key | Site | How it is read |
|-----|------|----------------|
| `anthropic-research` | anthropic.com/research | JSON listing, post pages over HTTP |
| `meta-ai-blog` | ai.meta.com/blog | Headless Chrome |
| `meta-engineering` | engineering.fb.com | RSS feed, post pages over HTTP |
| `openai-developers` | developers.openai.com/blog | Listing and post pages over HTTP. Cards show no year, so it is worked out from their order |
| `google-research` | research.google/blog | RSS feed, post pages over HTTP |
| `linkedin-engineering` | www.linkedin.com/blog/engineering | Public index and full article pages over HTTP |
| `all-things-distributed` | allthingsdistributed.com (Werner Vogels) | RSS feed (at `atom.xml`), post pages over HTTP. Tracking query stripped from links |
| `pinterest-engineering` | medium.com/pinterest-engineering | Medium RSS feed only (newest 10). Post text comes from the feed: Medium answers post pages with a Cloudflare check. `?source=` query stripped, as robots.txt disallows it |
| `airbnb-tech` | airbnb.tech | RSS feed, post pages over HTTP. Interactive posts (body drawn by JavaScript) are read from the Markdown copy their `<noscript>` links to |
| `nish-tahir` | nishtahir.com (Nish Tahir) | Author's RSS feed (newest 15), post pages over HTTP |

LinkedIn Engineering uses a robots.txt exception scoped to the exact index and article paths on
`www.linkedin.com`. Its adapter rejects redirects and requires an article body before summarizing.

## How a run works

1. **Crawl.** Each site's listing is read. Posts not yet in `blog_posts` are saved; `UNIQUE (source, external_id)`
   means a post is stored and downloaded once. The text of each post worth sending is then downloaded.
2. **Summarize.** One call per post, shared by every reader. Cost is logged to `agent_calls` as
   `BlogSummarizationAgent` / `summarize_blog_post`.
3. **Deliver.** Summaries are sent oldest first, each once. Messages have no buttons yet.

Rules:

- A post is sent only if it was published within `BLOG_WATCHER_MAX_AGE_DAYS` days (counted in whole days, UTC).
  Older posts are saved as `skipped`: never downloaded, summarized or sent.
- A new site's first crawl therefore saves its whole listing and sends only the recent posts. On that first crawl, a
  post with no date on the listing is skipped too.
- A listing page is read each run (that is how new posts are found). A further page is read only while every post on
  the current one is new, up to `BLOG_WATCHER_MAX_PAGES`.
- A post page that fails to download is retried on the next runs, 3 attempts in all. After that the post is
  summarized from the listing's excerpt, if there is one.
- A failed summary or send is retried on the next run until the post is older than the window.
- One site or post failing never stops the others. A listing that returns **no posts** counts as a failure, because
  that is what a changed page layout looks like.

## Schedule and settings

`run_scheduler.py` registers the job only when `BLOG_WATCHER_ENABLED=true`. It runs daily at
`BLOG_WATCHER_HOUR`:30 in `BLOG_WATCHER_TIMEZONE` (default 08:30 Asia/Ho_Chi_Minh). All variables are in
[configuration.md](configuration.md#blog-watcher).

Posts go to `TELEGRAM_BLOG_TOPIC_ID` in `TELEGRAM_GROUP_CHAT_ID`. Create a "Blogs" topic in the group, send a message
in it, and copy its link: `https://t.me/c/<A>/<TOPIC>/<MSG>` gives the topic id `<TOPIC>`. To post into the General
topic instead, set `1`.

## Adding a site

Ask Claude Code to add it ("watch https://example.com/blog"). The `add-blog-source` skill
(`.claude/skills/add-blog-source/SKILL.md`) probes the page, writes the adapter and its test, and checks it with a dry
run.

By hand: write a module in `backend/app/infrastructure/blog_sources/sites/` and add it to `registry.py`. For a site
with an RSS feed of its posts, subclass `FeedBlogSource` and set `feed_url`. Otherwise subclass `ApiBlogSource` (JSON),
`HttpBlogSource` (plain HTML) or `BrowserBlogSource` (headless Chrome), and implement `listing_url` and
`parse_listing`.

## Operations

From the repository root:

```bash
.venv/bin/python -m playwright install --only-shell chromium   # once per machine
.venv/bin/python backend/scripts/run_blog_watcher.py --dry-run  # read the sites; no database, LLM or Telegram
.venv/bin/python backend/scripts/run_blog_watcher.py --no-send  # save and summarize; the next run sends
.venv/bin/python backend/scripts/run_blog_watcher.py            # a real run
.venv/bin/python backend/scripts/run_blog_watcher.py --source anthropic-research --pages 5  # record older posts
```

The exit code is 1 when the status is `source_failed`, `summarize_failed`, `send_failed`, `no_topic` or `no_group`.
Do not start a manual run while the scheduled one is running: both could send the same post.

**First deploy:** check free disk space (`df -h /`; Chromium adds a few hundred MB to the image), rebuild the image,
run `alembic upgrade head`, set `BLOG_WATCHER_ENABLED=true` and `TELEGRAM_BLOG_TOPIC_ID`, recreate the scheduler, then
run `python scripts/run_blog_watcher.py` once inside it.

Useful query:

```sql
SELECT source, delivery_status, content_status, count(*) FROM blog_posts GROUP BY 1, 2, 3 ORDER BY 1, 2, 3;
```
