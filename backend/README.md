# HackerNews Digest Backend

## Quick Start

### 1. Setup Environment

```bash
# Create .env file
cp .env.example .env

# Add your OpenAI API key
echo "OPENAI_API_KEY=sk-proj-your-key-here" >> .env

# Start services
docker-compose up -d

# Run migrations
python -m alembic upgrade head
```

### 2. Crawling Pipeline

```bash
# Collect posts from HackerNews (hourly)
python scripts/trigger_posts_collection.py

# Check collected posts
docker exec hn-digest-postgres psql -U hn_pal -d hn_pal -c \
  "SELECT COUNT(*) FROM posts WHERE is_crawl_success = true;"
```

### 3. Summarization Pipeline

```bash
# Generate personalized summaries for all active users
python scripts/run_personalized_summarization.py

# Test with specific users
python scripts/run_personalized_summarization.py --user-ids 1,2,3 --post-limit 10

# Dry run to preview
python scripts/run_personalized_summarization.py --dry-run
```

### 4. Automation (Optional)

Add to cron for automatic execution:

```bash
# Collect posts every hour
0 * * * * cd /path/to/backend && python scripts/trigger_posts_collection.py

# Generate summaries every 30 minutes
*/30 * * * * cd /path/to/backend && python scripts/run_personalized_summarization.py
```

## Key Features

- **Prompt Caching**: 90% cost reduction on cached tokens
- **Grouped Summarization**: 95-98% fewer API calls by grouping users by delivery_style
- **Incremental Processing**: Only processes posts since user's last summary
- **Personalized Summaries**: Each user gets summaries tailored to their style
- **Telegram Bot Integration**: Full-featured bot with settings management
- **5 Summary Styles**: Basic, Technical, Business, Concise, Personalized
- **Interactive Settings Menu**: Inline keyboards for easy preference management
- **User Memory System**: Remembers conversations and preferences

## Documentation

- **PERSONALIZED_SUMMARIZATION_GUIDE.md** - Complete usage guide
- **PROMPT_CACHING_OPTIMIZATION.md** - Caching details
- **IMPLEMENTATION_COMPLETE.md** - Full implementation summary

## Database Verification

```bash
# Check summaries
docker exec hn-digest-postgres psql -U hn_pal -d hn_pal -c \
  "SELECT user_id, COUNT(*) FROM summaries GROUP BY user_id;"

# Check costs
docker exec hn-digest-postgres psql -U hn_pal -d hn_pal -c \
  "SELECT SUM(cost_usd) as total_cost FROM summaries;"
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| No posts found | Run `python scripts/trigger_posts_collection.py` |
| No summaries created | Ensure users are active and posts exist |
| High API costs | Verify prompt caching is enabled (check logs for "Cache hit") |
| Database errors | Check PostgreSQL is running: `docker-compose ps` |

## Telegram Bot Commands

### User Commands

- **`/start`** - Initialize account and set up preferences
- **`/settings`** - Manage your preferences via interactive menu
- **`/digest`** - Request instant digest of today's top stories
- **`/help`** - Get help with available commands

### Settings Menu

The `/settings` command provides an interactive interface to manage:

1. **📝 Summary Style** - Choose from 5 different summary styles:
   - **📝 Basic** (Recommended) - Balanced summaries for all content
   - **🔧 Technical** (For Engineers) - Deep technical details and benchmarks
   - **💼 Business** (For Leaders) - Market impact and strategy focus
   - **⚡ Concise** (Quick Scan) - Ultra-brief, one sentence only
   - **🎯 Personalized** (Adaptive) - Adapts to your interests and history

2. **📬 Delivery** - Pause or resume daily digests
3. **🧠 Memory** - Enable/disable conversation memory
4. **🏷️ Interests** - View and update your topic interests

### Running the Bot

```bash
# Start the bot in polling mode
python scripts/run_bot.py

# Or use the delivery pipeline (includes bot + scheduler)
python scripts/run_delivery_pipeline.py
```

### Group Topic Feed

The digest is posted into one topic of a Telegram forum group. This is the only place summaries go: users who talk to the bot in DMs get no scheduled summaries. The group is stored as its own row in `users` (with `telegram_id` set to the group chat ID), so it gets its own summaries and delivery tracking.

1. Add `@HNDigestBot` to the group and let it post in the target topic.
2. In that topic, copy a message link: `https://t.me/c/<A>/<TOPIC>/<MSG>`.
3. Set `TELEGRAM_GROUP_CHAT_ID=-100<A>` and `TELEGRAM_GROUP_TOPIC_ID=<TOPIC>` in `.env`. Optionally set `TELEGRAM_GROUP_SUMMARY_STYLE` (default `basic`).

The row is created on the next summarization run. While `TELEGRAM_GROUP_CHAT_ID` is unset, no summaries are made or sent. Bot commands in DMs keep working.

In the group, the buttons act on the group's feed, so members do not need to run `/start`. Because the bot runs in privacy mode, a Discuss follow-up must be a **reply** to the bot's message.

### Recommendations

Full reference: [docs/recommendations.md](../docs/recommendations.md).

To scroll less in the Streaming topic, the bot can send short lists of posts picked for you into a second topic of the same group, several times a day.

Each run reads what the group did in the feed: **Save** (strong yes), **👎 Not for me** (strong no), **More** (weak yes) and recommended posts nobody touched (weak no). One LLM call picks only the strong matches from the last day's posts. Each pick has a **💡 Why** button that shows the reason. The daily maximum is a ceiling, not a target: some days bring a few posts, none are padded.

1. In the group, create a "Recommended" topic and copy its ID the same way as for the Streaming topic.
2. Set in `.env` (see `.env.example` for all options): `RECOMMENDATION_ENABLED=true` and `TELEGRAM_RECOMMENDATION_TOPIC_ID=<TOPIC>`.
3. Run the migration (`alembic upgrade head`), then recreate **both** the `scheduler` and `bot` containers. The bot has the new buttons.

```bash
# Preview: one LLM call, nothing is written or sent. Shows signals, interests, picks and what the cut-off dropped.
python scripts/run_recommendations.py --dry-run

# Run now (does nothing if the last run was under RECOMMENDATION_MIN_GAP_MINUTES ago); --force runs anyway, within the day's cap
python scripts/run_recommendations.py
```

The scheduler runs it as the last step of the hourly pipeline, right after the summaries are delivered. `RECOMMENDATION_TIMEZONE` (default Asia/Ho_Chi_Minh) sets the day boundary. `RECOMMENDATION_MODEL` picks the ranking model, for example `deepseek-v4-pro`; the hourly summaries keep using `OPENAI_MODEL`.

Runs do not repeat each other:
- A run only looks at summaries newer than the last run, so a post the model passed over is not ranked again.
- A post is never picked twice: earlier picks are left out, and the database rejects a repeat if two runs overlap.
- `RECOMMENDATION_DAILY_MAX` counts all of a day's runs. When it is used up, a run stops before the LLM call.
- A run under `RECOMMENDATION_MIN_GAP_MINUTES` after the last one does nothing, unless you pass `--force`.
- Picks that failed to send are resent by the next run, under their own header. They are dropped after one more day.

With fewer than `RECOMMENDATION_MIN_SAVES` saves it does nothing. If the model call fails or its reply cannot be parsed twice, it sends nothing, logs an error, and the next run covers the same posts; it never falls back to "top by score".

## Architecture

```
Posts Collection → Personalized Summarization → Telegram Bot Delivery
     (hourly)            (every 30 min)            (scheduled)
```

Ready to use! 🚀
