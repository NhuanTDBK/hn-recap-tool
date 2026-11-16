# Recommendations

Picks posts the reader is likely to want, learned from what they **Save**, and sends them to their own forum topic. The goal is to scroll less in the Streaming topic.

**Each post goes to one topic.** A post that is picked goes to Recommended and is **saved automatically**. Streaming gets every other post. A pick never appears in Streaming.

The job runs every hour as step 4 of the pipeline, after the summaries are made and **before** Streaming is delivered (:00 UTC). Streaming arrives a few minutes later, after the ranking call. Each run makes one LLM call, and each run only ranks the posts summarized since the last one.

```
collect → crawl → summarize → 4 RECOMMEND (timeout 600 s) → 5 DELIVER Streaming
                                   │                           │
                                   ▼                           ▼
                          recommendations             skips delivered ∪ recommended
                          + save (source=auto)
```

If the recommend step fails or times out (`RECOMMENDATION_STEP_TIMEOUT_SECONDS`), only that step is lost: Streaming then sends every post.

## How it picks

Picks that match the profile are the **exploit** picks, described below. A small share of **explore** picks (good posts outside the profile, off by default) can be mixed in: see [recommendation-exploration.md](recommendation-exploration.md).

The model acts like a personal editor with a clippings folder: saved posts are examples of taste, and the taste is derived again on every run.

| Event on a post | Stored as | Prompt list | Weight |
|-----------------|-----------|-------------|--------|
| 🔖 Save in Streaming (or on an old pick message) | `save`, source `manual` | `<saved>` (newest 100) | strong yes |
| 📖 More on a pick, not dismissed | `save`, source `more` | `<read_liked>` (newest 50) | strong yes |
| 📖 More in Streaming, no other verdict | `show_more` | `<opened>` | weak yes |
| Pick sent and left untouched, last 14 days | `save`, source `auto` | `<ignored>` | weak no |
| 👎 Not for me | `not_for_me`, and the `save` row is deleted | `<not_for_me>` | strong no |

- An **auto** save only keeps the pick in Saved. It is not a taste signal: an untouched pick still counts as a weak no. If it counted as a yes, every pick would confirm the profile that chose it, and the profile would close in on itself.
- More-saves get their own list and cap, so they cannot push Save taps out of the prompt. Both count toward `RECOMMENDATION_MIN_SAVES`; auto saves do not.
- The newest verdict wins. A Save or More after a Not for me refreshes the save's time, so it wins again.
- 💡 Why only counts as engagement. It does not change the verdict.
- The model returns a **fit** from 3 to 5 per post and the interests it inferred. Code keeps `fit >= RECOMMENDATION_MIN_FIT` (3, so everything the model returns), sorts best first, and cuts to the day's remaining room (if a cap is set).
- There is **no daily limit** by default (`RECOMMENDATION_DAILY_MAX=0`). Set it above 0 to add a ceiling. Either way a quiet day sends few posts, and nothing is padded.
- If the model's reply cannot be parsed twice, the run sends nothing. There is no fallback to "top by score".

## One run

1. Resend unsent picks from earlier runs (up to one day old).
2. Stop with `too_soon` if the last run started under `RECOMMENDATION_MIN_GAP_MINUTES` ago (unless `--force`). The pipeline always passes force, so the hourly run is never skipped by this.
3. If `RECOMMENDATION_DAILY_MAX` is above 0, stop with `daily_cap_reached` when the day already has that many picks. No LLM call is made.
4. Stop with `too_few_saves` if there are under `RECOMMENDATION_MIN_SAVES` saves (manual + more).
5. Load candidates: summaries for this feed newer than the last run (at most `RECOMMENDATION_LOOKBACK_HOURS` back), live crawled stories, not already saved, rejected, recommended or delivered to Streaming. At most 150, highest score first.
6. One LLM call ranks them.
7. Store the run and picks, then send each pick (there is no header message). As Telegram accepts each one, mark it sent and save it with source `auto`, in one commit.

### Why posts are not repeated

- The candidate filter leaves out every post ever recommended, and the next run only looks past the last run's start time.
- `recommendations` has `UNIQUE (user_id, post_id)`, and picks are inserted with `ON CONFLICT DO NOTHING`. Two runs that overlap cannot both send the same post.
- The day is the local date in `RECOMMENDATION_TIMEZONE`. A cap, if set, counts every pick stored for that date.

### Why a post is never in both topics

- Streaming delivery skips every post with a `recommendations` row for the feed, sent or not (`HourlyDeliveryJob.get_excluded_post_ids`).
- Candidates skip every post already delivered to Streaming. This covers a failed run (it stores no run row, so the next window reaches back over posts Streaming already sent) and a post that was summarized again.

## Messages and buttons

Each pick is one message with `[📖 More] [💡 Why] [👎 Not for me]`. There is no Save button: the pick is already saved. After More, the row is `[💡 Why] [👎 Not for me]`.

| Button | `callback_data` prefix | Effect |
|--------|------------------------|--------|
| More | `show_more_` | Shows the full summary, logs `show_more`, and (unless dismissed) upserts the save with source `more` |
| Why | `why_rec_` | Popup with the stored reason (no LLM call), logs `why` |
| Not for me | `not_for_me_` | Logs `not_for_me`, deletes the save, relabels the button `👎 Noted` |

Pick messages sent before this change still have a Save button. Tapping it saves with source `manual` and redraws the keyboard without it.

Streaming keeps `[📖 More] [🔖 Save] [⚡ Actions]`. Its Save upserts a `manual` save.

Handlers are in `app/presentation/bot/handlers/callbacks.py`. Taps in the group are stored against the group's `users` row (`_resolve_feed_user`), so every member's taps shape one shared profile.

## Data

Picks are kept apart from `deliveries` on purpose. The reaction handlers expect one `deliveries` row per Streaming post, and picks have no reaction buttons.

- `recommendation_runs`: one row per run. `created_at` is the run's start time, used as the next run's window start. Also stores the inferred interests, signal counts, model and tokens.
- `recommendations`: one row per pick: `fit_score`, `reason`, `rank`, `message_id`, `sent_at` (null while unsent), and, for exploring, `topic`, `kind` (`exploit` or `explore`) and `quality`.
- `user_activity_log`: append-only, **except saves**. There is at most one `save` row per (user, post), enforced by the partial unique index `uq_activity_log_save_user_post ... WHERE action_type = 'save'`. Saves are written only by `upsert_save` and removed by `remove_save` (`activity_log_repo.py`). The `source` column is `auto` < `more` < `manual`: an upsert never lowers it, an `auto` upsert never touches an existing save, and `more`/`manual` refresh `created_at`.

Migrations: `alembic/versions/20261109_add_recommendations.py`, then `20261110_add_recommendation_exploration.py` for `topic`, `kind` and `quality`, then `20261116_add_activity_log_save_source.py`, which adds `source` (existing rows become `manual`), deletes duplicate `save` rows (keeping the newest), and creates the index. The downgrade does not bring the deleted duplicates back. Picks sent before it are not auto-saved.

## Settings

All in `backend/.env`; see `backend/.env.example`.

| Variable | Default | Meaning |
|----------|---------|---------|
| `RECOMMENDATION_ENABLED` | `false` | Adds the recommend step to the hourly pipeline |
| `RECOMMENDATION_STEP_TIMEOUT_SECONDS` | `600` | Longest the recommend step may hold up Streaming. On timeout the step is dropped and Streaming goes out |
| `TELEGRAM_RECOMMENDATION_TOPIC_ID` | unset | Forum topic for the picks. Unset means nothing is sent |
| `RECOMMENDATION_MODEL` | unset | Ranking model. Unset uses `OPENAI_MODEL`. Production uses `deepseek-v4-pro` |
| `RECOMMENDATION_DAILY_MAX` | `0` | Optional ceiling per local day, across all runs. `0` = no limit |
| `RECOMMENDATION_MIN_FIT` | `3` | Lowest fit that is sent |
| `RECOMMENDATION_MIN_GAP_MINUTES` | `120` | A run this soon after the last does nothing |
| `RECOMMENDATION_TIMEZONE` | `Asia/Ho_Chi_Minh` | Zone for the day boundary |
| `RECOMMENDATION_MIN_SAVES` | `5` | Fewer saves than this: skip |
| `RECOMMENDATION_LOOKBACK_HOURS` | `36` | Longest window for candidates |
| `RECOMMENDATION_IGNORED_DAYS` | `14` | How far back untouched picks count as a weak no |
| `RECOMMENDATION_EXPLORE_*`, `RECOMMENDATION_TOPIC_HALF_LIFE_DAYS` | off | Exploration settings, listed in [recommendation-exploration.md](recommendation-exploration.md) |

## Operating it

```bash
# Preview: one LLM call, nothing is written or sent. Shows signals, interests, picks and what the cut-off dropped.
.venv/bin/python backend/scripts/run_recommendations.py --dry-run

# Run now. Does nothing if the last run was under the minimum gap ago.
.venv/bin/python backend/scripts/run_recommendations.py

# Run anyway, still within the day's cap (if set)
.venv/bin/python backend/scripts/run_recommendations.py --force

# Backfill: take candidates from a local date (e.g. the first day), not the last run's start
.venv/bin/python backend/scripts/run_recommendations.py --since 2026-11-09
.venv/bin/python backend/scripts/run_recommendations.py --force
```

The exit code is 1 for `ranking_failed`, `send_failed`, `no_topic` and `no_group`.

On the VM a ranking call takes about 3 minutes with the Pro model. Run it detached (`nohup ... > log &`) and read the log, because a dropped ssh session kills a foreground run.

**Deploying changes:** rebuild the image, then recreate **both** `scheduler` and `bot`. The bot holds the button handlers, the scheduler holds the job. Editing `.env` also needs a recreate. Run `df -h /` before a build: the production disk is 19 GB, and one build used about 2 GB (`docker builder prune -af` and `docker image prune -f` give it back afterwards).

## Code map

| Path | Role |
|------|------|
| `app/domain/recommendation.py` | Constants, dataclasses, `classify_activity` |
| `app/application/use_cases/recommendation.py` | One run: guards, selection, cap, sending |
| `app/infrastructure/agents/recommendation_agent.py` | Prompt input, JSON parsing, the LLM call with one retry |
| `app/infrastructure/prompts/recommendation_system.md` | System prompt (static, so it caches) |
| `app/infrastructure/repositories/postgres/recommendation_repo.py` | Queries, conflict-safe insert, `mark_sent` (also auto-saves) |
| `app/infrastructure/repositories/postgres/activity_log_repo.py` | `save_upsert_stmt`, `upsert_save`, `remove_save` |
| `app/infrastructure/jobs/hourly_delivery_job.py` | Streaming delivery; skips picks |
| `app/presentation/bot/handlers/recommendation_delivery.py` | Sends the picks |
| `scripts/run_recommendations.py` | CLI and the function the scheduler calls |
| `scripts/run_scheduler.py` | `recommend_step` is step 4 of the hourly pipeline, before `deliver_step` |

## Known limits

- The profile is shared by everyone in the group, since taps are stored against the group row.
- "Untouched" is a noisy signal: people skip posts for many reasons.
- The profile can narrow over time, because only things like what was saved or picked feed back in. [Exploration](recommendation-exploration.md) is the counterweight.
- `agent_calls` shows a cost of 0 for `deepseek-*` models because they are missing from the pricing table. Token counts are recorded.
- The SQL queries are covered by compile-time tests, not by a test database. The save upsert, the migration and the Streaming exclusion were also checked once against a throwaway Postgres 16.
- Streaming arrives a few minutes later than before, because it waits for the ranking call.
- A pick whose send keeps failing is dropped after one day. It is not sent to Streaming either, since its `recommendations` row still exists.
- A pick opened with More before this change stays `opened` (weak yes); it gets no `more` save.
- If editing the message fails on More, the handler returns before logging, so no `more` save is written.
