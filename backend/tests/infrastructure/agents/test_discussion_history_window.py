"""Discussion history is trimmed in blocks so the prompt prefix stays cacheable."""

from app.infrastructure.agents.discussion_agent import (
    HISTORY_WINDOW_MAX,
    HISTORY_WINDOW_STEP,
    history_window,
)


def test_short_history_is_sent_whole():
    history = list(range(HISTORY_WINDOW_MAX))
    assert history_window(history) == history


def test_window_never_exceeds_max():
    for n in range(0, 60):
        assert len(history_window(list(range(n)))) <= HISTORY_WINDOW_MAX


def test_window_start_is_stable_between_trims():
    """Adding messages must not move the first sent message until a whole block is dropped."""
    starts = [
        history_window(list(range(n)))[0] for n in range(HISTORY_WINDOW_MAX + 1, 60)
    ]
    changes = sum(1 for a, b in zip(starts, starts[1:], strict=False) if a != b)
    # One change per STEP messages, instead of one per message with a plain history[-MAX:].
    assert changes <= (60 - HISTORY_WINDOW_MAX) // HISTORY_WINDOW_STEP
    assert all(start % HISTORY_WINDOW_STEP == 0 for start in starts)


def test_window_keeps_most_recent_message():
    history = list(range(47))
    assert history_window(history)[-1] == 46
