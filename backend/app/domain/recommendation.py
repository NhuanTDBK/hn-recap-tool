"""Domain types and pure rules for daily post recommendations.

Nothing here touches the database, the network or the LLM, so every rule can be
tested directly.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from uuid import UUID

from app.domain.exploration import KIND_EXPLOIT, ExplorePick, TopicStats

# Activity actions that say something about taste. ``why`` is an interaction with a
# recommendation (the reader looked at the reason) but not a verdict either way.
ACTION_SAVE = "save"
ACTION_NOT_FOR_ME = "not_for_me"
ACTION_OPENED = "show_more"
ACTION_WHY = "why"

STRONG_ACTIONS = frozenset({ACTION_SAVE, ACTION_NOT_FOR_ME})
ENGAGED_ACTIONS = frozenset({ACTION_SAVE, ACTION_NOT_FOR_ME, ACTION_OPENED, ACTION_WHY})

# Where a ``save`` row came from (``user_activity_log.source``). There is one save row
# per post; an upsert only ever moves it up this order: auto < more < manual.
SAVE_SOURCE_AUTO = (
    "auto"  # written when a pick is sent; keeps the post in Saved, no taste
)
SAVE_SOURCE_MORE = "more"  # the reader tapped More on a pick: a strong yes
SAVE_SOURCE_MANUAL = "manual"  # the reader tapped Save: the strongest yes
SAVE_SOURCE_RANK = {SAVE_SOURCE_AUTO: 0, SAVE_SOURCE_MORE: 1, SAVE_SOURCE_MANUAL: 2}

REASON_MAX_CHARS = 180
INTERESTS_MAX = 8


@dataclass(frozen=True)
class PostBrief:
    """A post reduced to what the ranking model needs."""

    post_id: UUID
    hn_id: int
    title: str
    domain: str | None
    score: int
    summary: str


@dataclass
class TasteSignals:
    """What we know about the reader's taste, newest first within each list."""

    saved: list[PostBrief] = field(default_factory=list)  # tapped Save
    not_for_me: list[PostBrief] = field(default_factory=list)
    opened: list[PostBrief] = field(default_factory=list)
    ignored: list[PostBrief] = field(default_factory=list)
    read_liked: list[PostBrief] = field(default_factory=list)  # tapped More on a pick
    saved_total: int = (
        0  # all distinct yes verdicts (Save and More on a pick), not just those shown
    )
    topics: list[TopicStats] = field(
        default_factory=list
    )  # record per topic, most shown first


@dataclass(frozen=True)
class RankedPick:
    """One post the model chose, with its rating and the reason shown to the reader."""

    hn_id: int
    fit: int
    reason: str
    topic: str = ""


@dataclass
class RankingResult:
    """The model's answer plus what it cost."""

    interests: list[str]
    picks: list[RankedPick]
    input_tokens: int = 0
    output_tokens: int = 0
    explore: list[ExplorePick] = field(
        default_factory=list
    )  # good posts outside the profile


@dataclass(frozen=True)
class NewPick:
    """A pick ready to be stored."""

    post_id: UUID
    rank: int
    fit: int
    reason: str
    topic: str = ""
    kind: str = KIND_EXPLOIT
    quality: int | None = None


@dataclass
class ActivityBuckets:
    """Posts grouped by what the reader did with them, newest first."""

    saved_ids: list[UUID]  # yes by a Save tap
    not_for_me_ids: list[UUID]
    opened_ids: list[UUID]
    engaged_ids: set[UUID]
    read_liked_ids: list[UUID] = field(default_factory=list)  # yes by More on a pick

    @property
    def liked_ids(self) -> list[UUID]:
        """Every post with a yes verdict, whichever tap gave it."""
        return self.saved_ids + self.read_liked_ids


def classify_activity(
    rows: Iterable[tuple],
) -> ActivityBuckets:
    """Reduce raw activity-log rows to one verdict per post.

    A post can carry several rows. Between a save and ``not_for_me`` the newest one
    wins, which lets a changed mind override the old verdict. ``show_more`` only
    counts as "opened" for posts with no verdict.

    A save with source ``auto`` (written when a pick is sent) says nothing about taste
    and is skipped, so an untouched pick still reads as ignored. A save with source
    ``more`` (More tapped on a pick) is a yes, kept in its own bucket.

    Args:
        rows: ``(post_id, action_type, created_at)`` or
            ``(post_id, action_type, created_at, source)`` in any order; a missing
            source means ``manual``

    Returns:
        Post IDs per bucket, newest first, plus every post the reader touched
    """
    verdict: dict[UUID, str] = {}
    saved: list[UUID] = []
    read_liked: list[UUID] = []
    rejected: list[UUID] = []
    opened_seen: set[UUID] = set()
    opened: list[UUID] = []
    engaged: set[UUID] = set()

    for row in sorted(rows, key=lambda r: r[2], reverse=True):
        post_id, action = row[0], row[1]
        source = (row[3] if len(row) > 3 else None) or SAVE_SOURCE_MANUAL
        if action == ACTION_SAVE and source == SAVE_SOURCE_AUTO:
            continue
        if action in ENGAGED_ACTIONS:
            engaged.add(post_id)
        if action in STRONG_ACTIONS and post_id not in verdict:
            verdict[post_id] = action
            if action == ACTION_NOT_FOR_ME:
                rejected.append(post_id)
            elif source == SAVE_SOURCE_MORE:
                read_liked.append(post_id)
            else:
                saved.append(post_id)
        elif action == ACTION_OPENED and post_id not in opened_seen:
            opened_seen.add(post_id)
            opened.append(post_id)

    return ActivityBuckets(
        saved_ids=saved,
        not_for_me_ids=rejected,
        opened_ids=[p for p in opened if p not in verdict],
        engaged_ids=engaged,
        read_liked_ids=read_liked,
    )


def clip(text: str | None, limit: int) -> str:
    """Collapse whitespace and cut ``text`` to ``limit`` characters, adding an ellipsis."""
    flat = " ".join((text or "").split())
    if len(flat) <= limit:
        return flat
    return flat[: max(0, limit - 1)].rstrip() + "…"
