# Configuration Guide

Complete reference for configuring HN Pal.

## Environment Variables

All configuration is managed through environment variables in `backend/.env`.

### Core Settings

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `APP_NAME` | Yes | `HN Pal` | Application name |
| `DEBUG` | No | `False` | Enable debug mode |
| `LOG_LEVEL` | No | `INFO` | Logging level (DEBUG, INFO, WARNING, ERROR) |

### Security

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `SECRET_KEY` | Yes | - | JWT signing key (use `python -c "import secrets; print(secrets.token_urlsafe(32))"`) |
| `ALGORITHM` | No | `HS256` | JWT algorithm |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | No | `30` | JWT expiration time |

### Database

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `DATABASE_URL` | Yes | - | PostgreSQL connection string (format: `postgresql+asyncpg://user:password@host:port/database`) |
| `REDIS_URL` | Yes | - | Redis connection string (format: `redis://host:port/db`) |

### OpenAI

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `OPENAI_API_KEY` | Yes | - | OpenAI API key from platform.openai.com |
| `OPENAI_MODEL` | No | `gpt-4o-mini` | Model to use (gpt-4o-mini, gpt-4o, gpt-4-turbo) |
| `OPENAI_DEFAULT_TEMPERATURE` | No | `0.7` | Response temperature (0-2, higher = more creative) |
| `OPENAI_DEFAULT_MAX_TOKENS` | No | `1000` | Maximum tokens per response |
| `MODEL_PRICING_JSON` | No | - | Prices in USD per 1M tokens for cost tracking, for example `{"my-model": {"input": 0.30, "output": 1.20, "cached_input": 0.03}}`. `cached_input` (optional) prices input tokens served from the provider's prompt cache; without it they are costed at the full input rate. A model with no price is recorded at cost 0 and a warning is logged once |

### Telegram

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `TELEGRAM_BOT_TOKEN` | Yes | - | Bot token from @BotFather |
| `TELEGRAM_GROUP_CHAT_ID` | Yes | - | Forum group that gets the summaries, for example `-1001234567890`. It is the only chat that gets them: DM users get no scheduled summaries. If unset, nothing is summarized or sent |
| `TELEGRAM_GROUP_TOPIC_ID` | No | General | Forum topic for the Streaming feed |
| `TELEGRAM_GROUP_SUMMARY_STYLE` | No | `basic` | Summary style for the group |
| `TELEGRAM_ALLOWED_USER_IDS` | No | empty | Comma-separated Telegram user ids allowed to message the bot. **Empty means anyone can register**, and a warning is logged at startup. Updates in `TELEGRAM_GROUP_CHAT_ID` are always accepted; other group chats are ignored |
| `TELEGRAM_USER_RATE_LIMIT_PER_MINUTE` | No | `30` | Updates (messages and button presses) one user may send per minute. Extra updates are dropped. `0` turns the limit off |

### Recommendations

Optional. The job is off until `RECOMMENDATION_ENABLED=true`. How it works: [recommendations.md](recommendations.md).

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `RECOMMENDATION_ENABLED` | No | `false` | Adds the recommend step to the hourly pipeline in `run_scheduler.py` |
| `TELEGRAM_RECOMMENDATION_TOPIC_ID` | When enabled | - | Forum topic for the picks. If unset, nothing is sent |
| `RECOMMENDATION_MODEL` | No | `OPENAI_MODEL` | Ranking model, for example `deepseek-v4-pro` |
| `RECOMMENDATION_DAILY_MAX` | No | `0` | Optional ceiling per local day across all runs. `0` means no limit |
| `RECOMMENDATION_MIN_FIT` | No | `3` | Lowest fit (3-5) that is sent. `3` sends everything the model returns |
| `RECOMMENDATION_MIN_GAP_MINUTES` | No | `120` | A run this soon after the last does nothing |
| `RECOMMENDATION_TIMEZONE` | No | `Asia/Ho_Chi_Minh` | Zone for the hours and the day boundary |
| `RECOMMENDATION_MIN_SAVES` | No | `5` | Fewer saves than this: skip |
| `RECOMMENDATION_LOOKBACK_HOURS` | No | `36` | Longest candidate window |
| `RECOMMENDATION_IGNORED_DAYS` | No | `14` | How far back untouched picks count as a weak no |
| `RECOMMENDATION_EXPLORE_ENABLED` | No | `false` | Mixes in picks outside the reader's profile. See [recommendation-exploration.md](recommendation-exploration.md) |
| `RECOMMENDATION_EXPLORE_RATIO` | No | `0.2` | Share of all picks that explore. Raised to 0.4 while fewer than 20 picks have been sent |
| `RECOMMENDATION_EXPLORE_MAX_PER_DAY` | No | `3` | Hard ceiling on explore picks per local day. `0` turns exploring off |
| `RECOMMENDATION_EXPLORE_MIN_QUALITY` | No | `4` | Lowest quality rating (1-5) that may be explored |
| `RECOMMENDATION_EXPLORE_COOLDOWN_DAYS` | No | `30` | Days a topic is left alone after the reader rejects an explore pick on it |
| `RECOMMENDATION_TOPIC_HALF_LIFE_DAYS` | No | `30` | Days for a topic outcome's weight to halve |

### Blog watcher

Optional. The job is off until `BLOG_WATCHER_ENABLED=true`. How it works: [blog-watcher.md](blog-watcher.md).

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `BLOG_WATCHER_ENABLED` | No | `false` | Adds the daily blog watcher job to `run_scheduler.py` |
| `TELEGRAM_BLOG_TOPIC_ID` | When enabled | - | Forum topic for blog posts, in `TELEGRAM_GROUP_CHAT_ID`. `1` is the General topic. If unset, nothing is sent |
| `BLOG_WATCHER_SOURCES` | No | empty | Comma-separated source keys. Empty means every registered source |
| `BLOG_WATCHER_HOUR` | No | `8` | Local hour of the daily run, which starts at half past |
| `BLOG_WATCHER_TIMEZONE` | No | `Asia/Ho_Chi_Minh` | Zone for the hour |
| `BLOG_WATCHER_MAX_AGE_DAYS` | No | `7` | Older posts are saved but never summarized or sent |
| `BLOG_WATCHER_MAX_PAGES` | No | `1` | Listing pages read per site; a next page only while all posts are new |
| `BLOG_WATCHER_MAX_NEW_PER_SOURCE` | No | `30` | Ceiling on new posts saved per site per run |
| `BLOG_WATCHER_TIMEOUT_SECONDS` | No | `1200` | The scheduler cancels a run after this |
| `BLOG_SUMMARY_MODEL` | No | `OPENAI_MODEL` | Model for blog summaries |

### App API

The read-only API behind the macOS app. See [macos-app.md](macos-app.md).

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `API_TOKEN` | On a server | unset | Bearer token the app must send. Unset = only requests from the same machine are answered |
| `API_HOST` | No | `127.0.0.1` | Address `scripts/run_api.py` listens on |
| `API_PORT` | No | `8000` | Port `scripts/run_api.py` listens on |
| `API_HOST_PORT` | No | `8000` | Docker Compose: host loopback port of the `api` service |

### Hacker News API

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `HN_API_BASE_URL` | No | `https://hacker-news.firebaseio.com/v0` | HN API endpoint |
| `HN_MAX_POSTS` | No | `30` | Number of posts to fetch per collection cycle |
| `HN_MAX_COMMENTS` | No | `5` | Maximum comments per post to fetch |

### Langfuse (Observability)

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `LANGFUSE_ENABLED` | No | `true` | Enable Langfuse tracking |
| `LANGFUSE_PUBLIC_KEY` | No | - | Langfuse public key from app.langfuse.com |
| `LANGFUSE_SECRET_KEY` | No | - | Langfuse secret key |

### Content Extraction

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `CONTENT_EXTRACTION_TIMEOUT` | No | `30` | Timeout in seconds for article extraction |

### CORS

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `CORS_ORIGINS` | No | `["http://localhost:3000"]` | CORS allowed origins (JSON array format) |

## Docker Compose Services

The `docker-compose.yml` file defines these services:

### PostgreSQL
- **Port**: 5433 (mapped to avoid conflicts with local PostgreSQL)
- **Database**: `hackernews_digest`
- **User**: `user`
- **Password**: `password`
- **Volume**: `postgres_data` (persistent storage)

### Redis
- **Port**: 6379
- **Volume**: `redis_data` (persistent storage)

### pgAdmin
- **Port**: 5050
- **Login**: admin@admin.com / admin
- **Purpose**: Web-based database management UI

**Commands**:
```bash
# Start all services
docker-compose up -d

# Stop all services
docker-compose down

# View logs
docker-compose logs -f [service-name]

# Restart a service
docker-compose restart [service-name]
```

## Database Migrations

HN Pal uses Alembic for database schema migrations.

### Common Commands

```bash
# Apply all pending migrations
python -m alembic upgrade head

# Create a new migration (after modifying models)
python -m alembic revision --autogenerate -m "description of changes"

# Rollback to previous version
python -m alembic downgrade -1

# View migration history
python -m alembic history

# View current version
python -m alembic current
```

### Migration Workflow

1. Modify models in `backend/app/infrastructure/database/models.py`
2. Generate migration: `python -m alembic revision --autogenerate -m "add new field"`
3. Review generated migration in `backend/alembic/versions/`
4. Apply migration: `python -m alembic upgrade head`

## Example .env File

```env
# Core
APP_NAME=HN Pal
DEBUG=False
LOG_LEVEL=INFO

# Security
SECRET_KEY=your-secret-key-here
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30

# Database
DATABASE_URL=postgresql+asyncpg://user:password@localhost:5433/hackernews_digest
REDIS_URL=redis://localhost:6379/0

# OpenAI
OPENAI_API_KEY=sk-proj-xxxxx
OPENAI_MODEL=gpt-4o-mini
OPENAI_DEFAULT_TEMPERATURE=0.7
OPENAI_DEFAULT_MAX_TOKENS=1000

# Telegram
TELEGRAM_BOT_TOKEN=1234567890:ABCdefGHIjklMNOpqrsTUVwxyz
TELEGRAM_GROUP_CHAT_ID=-1001234567890
TELEGRAM_GROUP_TOPIC_ID=42

# HackerNews API
HN_API_BASE_URL=https://hacker-news.firebaseio.com/v0
HN_MAX_POSTS=30
HN_MAX_COMMENTS=5

# Langfuse (optional)
LANGFUSE_ENABLED=true
LANGFUSE_PUBLIC_KEY=pk-xxxxx
LANGFUSE_SECRET_KEY=sk-xxxxx

# Content Extraction
CONTENT_EXTRACTION_TIMEOUT=30

# CORS
CORS_ORIGINS=["http://localhost:3000"]
```

## Production Considerations

### Security
- Generate strong `SECRET_KEY` (at least 32 bytes)
- Never commit `.env` files to version control
- Use environment-specific configurations
- Rotate API keys regularly

### Database
- Use connection pooling in production
- Set appropriate `DATABASE_URL` with SSL for remote databases
- Regular backups recommended

### OpenAI
- Monitor API usage via platform.openai.com
- Set up billing alerts
- Consider rate limiting for production

### Telegram
- Use separate bot tokens for dev/staging/prod
- Verify webhook setup if using webhooks instead of polling

## Storage Configuration

### RocksDB
Article content is stored in `data/content.rocksdb/`.

**Permissions**:
```bash
# Ensure proper permissions
chmod -R 755 data/content.rocksdb/
chown -R $USER:$USER data/
```

**Storage location** can be changed by modifying the path in `backend/app/infrastructure/services/content_extractor.py`.

### Data Directory Structure
```
data/
├── content.rocksdb/    # Article content storage
└── test_posts.json     # Sample posts for testing
```
