from datetime import datetime, timedelta

from jack.limits import LimitTracker, TokenUsage, UsageLimit, usage_limit


def test_token_usage_compact_and_add():
    a = TokenUsage(input_tokens=1400, output_tokens=50, cache_read_tokens=1000, total_tokens=1450)
    b = TokenUsage(input_tokens=200, output_tokens=30, total_tokens=230)
    total = a + b
    assert total.total_tokens == 1680
    assert total.compact() == "1.7k tok (1.0k cached)"


def test_usage_limit_detects_quota_error():
    ev = {
        "event": "result",
        "result": {
            "status": "ERROR",
            "error": "You have reached your 5-hour usage limit. Resets at 2026-12-18T18:00:00Z",
        },
    }
    lim = usage_limit(ev)
    assert lim is not None
    assert "usage limit" in lim.message.lower()


def test_non_limit_error_returns_none():
    ev = {"event": "result", "result": {"status": "ERROR", "error": "Invalid syntax"}}
    assert usage_limit(ev) is None


def test_tracker_switches_back_after_reset():
    now = datetime(2026, 12, 18, 15, 0)
    tr = LimitTracker()
    tr.hit(UsageLimit("quota exceeded", now + timedelta(minutes=10)), now)
    assert tr.limited(now + timedelta(minutes=5))
    assert not tr.check_reset(now + timedelta(minutes=5))
    assert tr.check_reset(now + timedelta(minutes=10))
    assert not tr.limited(now + timedelta(minutes=10))
