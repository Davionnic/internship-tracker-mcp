"""upcoming_deadlines_and_follow_ups tool: window, kind filter and overdue toggle."""

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from conftest import call, due_item, result_data

TOOL = "upcoming_deadlines_and_follow_ups"


@pytest.fixture()
def tracker_with_due(tracker):
    tracker.due = {
        "today": "2026-12-19",
        "days": 7,
        "overdue": [due_item(2, "Globex", "follow_up", "2026-12-10", -9, "interview")],
        "due_soon": [
            due_item(1, "Acme", "deadline", "2026-12-20", 1),
            due_item(1, "Acme", "follow_up", "2026-12-23", 4),
            due_item(4, "Hooli", "deadline", "2026-12-26", 7),
        ],
    }
    return tracker


async def test_returns_overdue_and_due_soon_with_default_window(client, tracker_with_due):
    data = result_data(await call(TOOL))
    assert tracker_with_due.requests[-1].url.path == "/applications/due"
    assert tracker_with_due.due_days_requested == 7
    assert data["today"] == "2026-12-19"
    assert data["overdue_count"] == 1
    assert data["due_soon_count"] == 3
    assert data["overdue"][0]["company"] == "Globex"


async def test_days_window_is_forwarded(client, tracker_with_due):
    await call(TOOL, days=30)
    assert tracker_with_due.due_days_requested == 30
    await call(TOOL, days=0)
    assert tracker_with_due.due_days_requested == 0


async def test_kind_filters_deadlines(client, tracker_with_due):
    data = result_data(await call(TOOL, kind="deadline"))
    assert [i["kind"] for i in data["due_soon"]] == ["deadline", "deadline"]
    assert data["overdue"] == []
    assert data["overdue_count"] == 0


async def test_kind_filters_follow_ups(client, tracker_with_due):
    data = result_data(await call(TOOL, kind="follow_up"))
    assert [i["company"] for i in data["overdue"]] == ["Globex"]
    assert [i["date"] for i in data["due_soon"]] == ["2026-12-23"]


async def test_overdue_can_be_left_out(client, tracker_with_due):
    data = result_data(await call(TOOL, include_overdue=False))
    assert data["overdue"] == []
    assert data["due_soon_count"] == 3


async def test_nothing_due_returns_empty_lists(client, tracker):
    data = result_data(await call(TOOL))
    assert data["overdue"] == [] and data["due_soon"] == []


@pytest.mark.parametrize("args", [{"days": -1}, {"days": 366}, {"kind": "interview"}])
async def test_invalid_arguments_are_rejected_before_calling_the_tracker(client, tracker, args):
    with pytest.raises(ToolError):
        await call(TOOL, **args)
    assert tracker.requests == []


async def test_unreachable_tracker_is_reported(client, tracker):
    tracker.down = True
    with pytest.raises(ToolError, match="Could not connect"):
        await call(TOOL)
