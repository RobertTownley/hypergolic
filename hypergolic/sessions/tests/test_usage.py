from datetime import UTC, datetime, timedelta

import pytest

from hypergolic.sessions.usage import (
    load_startup_usage,
    order_by_default_and_usage,
)
from tests.conftest import make_session

T0 = datetime(2024, 1, 1, tzinfo=UTC)


def test_order_by_default_and_usage_places_default_first_then_counts_then_order():
    items = ["a", "b", "c", "d", "e"]
    counts = {"a": 2, "b": 10, "c": 5, "d": 0, "e": 5}
    assert order_by_default_and_usage(items, lambda x: x, "d", counts) == [
        "d", "b", "c", "e", "a",
    ]


def test_order_by_default_and_usage_without_default():
    items = ["a", "b", "c"]
    counts = {"b": 3, "c": 7}
    assert order_by_default_and_usage(items, lambda x: x, None, counts) == [
        "c", "b", "a",
    ]


@pytest.mark.db
def test_load_startup_usage_counts_only_non_child_sessions():
    root_a1 = make_session("p-a", "s-a1", model="opus", role="generalist", created_at=T0)
    make_session("p-a", "s-a2", model="opus", role="researcher", created_at=T0 + timedelta(hours=2))
    root_b1 = make_session("p-b", "s-b1", model="sonnet", role="generalist", created_at=T0 + timedelta(hours=1))
    make_session("p-b", "s-child-1", model="haiku", role="worker", parent_id=root_a1, created_at=T0 + timedelta(hours=3))
    make_session("p-c", "s-child-2", model="haiku", role="worker", parent_id=root_b1, created_at=T0 + timedelta(hours=4))

    usage = load_startup_usage()
    assert usage.models == {"opus": 2, "sonnet": 1}
    assert usage.roles == {"generalist": 2, "researcher": 1}
    assert usage.projects == {"p-a": 2, "p-b": 1}
    assert usage.last_session_at == {
        "p-a": T0 + timedelta(hours=2),
        "p-b": T0 + timedelta(hours=3),
        "p-c": T0 + timedelta(hours=4),
    }
