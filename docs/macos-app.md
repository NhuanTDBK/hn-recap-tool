# macOS app and its API

HN Pal's app shows the summaries feed, recommendations, saved posts and blog posts. It reads them from a small
read-only HTTP API. The app is in `macos/`.

## App

Needs macOS 26 or later. The Command Line Tools are enough to build it; Xcode is not required.

```bash
sh macos/scripts/bundle.sh
```

```bash
open "macos/build/HN Pal.app"
```

In **Settings** (⌘,), keep the server URL `http://127.0.0.1:8000`, paste the server's `API_TOKEN` and press
**Save and reconnect**. The token is stored in the Keychain. The build is signed ad hoc, so after a rebuild macOS
may ask again before the app can read it. Plain `http` is accepted for `127.0.0.1` and `localhost` only.

The icon is drawn by `sh macos/scripts/make-icon.sh [graphite|orange|silver]`.

**Settings** also has the app's colour (gray by default). Lists show 20 posts at first and read 20 more when
you scroll near the end. With a search or filter on, use **Load older posts** instead.

Launch arguments: `--mock` (bundled sample data), `--server URL`, `--section feed|picks|saved|blogs`,
`--appearance light|dark`. `HNPAL_API_TOKEN` in the environment replaces the Keychain token.

Tests (the live one runs only when `HNPAL_TEST_SERVER` points at a running API):

```bash
sh macos/scripts/test.sh
```

## API

Code: `backend/app/presentation/api/`, queries in `app_read_repo.py`. Everything shown belongs to the group's
subscriber row, so there are no user accounts.

| Endpoint | Returns |
|----------|---------|
| `GET /api/health` | Version and whether the database answers. No token |
| `GET /api/feed` | Posts delivered to Streaming, newest first |
| `GET /api/picks` | Sent recommendations with fit score, reason, topic and kind |
| `GET /api/saved` | Saved posts with how they were saved (`manual`, `more`, `auto`) |
| `GET /api/posts/{id}` | One post with the article as markdown |
| `GET /api/blogs?source=` | Summarized blog posts |
| `GET /api/blogs/sources` | Sources that have summarized posts, with counts |
| `GET /api/blogs/{id}` | One blog post with its text |

Lists take `limit` (default 50, max 200) and `before`, which is the `next_cursor` of the previous page.
Send `Authorization: Bearer $API_TOKEN`. Only the host names `127.0.0.1` and `localhost` are accepted.

## Run it locally

```bash
.venv/bin/python backend/scripts/run_api.py
```

```bash
curl http://127.0.0.1:8000/api/feed
```

## On the server

The `api` service in `docker-compose.yml` publishes port 8000 on the server's loopback address only.

1. Add `API_TOKEN` to `.env` (`openssl rand -hex 32`).
2. Build the image, then **run the migration before restarting any service**: the new code reads the
   `image_url` columns.

   ```bash
   docker compose run --rm api alembic upgrade head
   ```

3. Start the services: `docker compose up -d`.

From the Mac, open a tunnel and leave it running:

```bash
ssh -N -L 8000:localhost:8000 vibe-vm
```

## Images

`posts.image_url` and `blog_posts.image_url` hold the page's `og:image` address, saved when a page is crawled.
The app shows no image when there is none or the link is dead. Some sites (Meta AI) sign their image links, which
stop working after a few weeks.

Fill older rows once (no LLM calls):

```bash
docker compose run --rm scheduler python scripts/backfill_images.py --dry-run
```

Drop `--dry-run` to save. Add `--blogs` for blog posts, which downloads each page again.

## Not built yet

- Adding a blog source from the app. This needs write endpoints and protection against the server being asked to
  fetch private addresses.
