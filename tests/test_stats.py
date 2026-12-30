"""application_stats tool: counts per status, rates and reminder counts."""

import httpx
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from conftest import BASE_URL, FakeTracker, call, due_item, make_app, result_data
from internship_tracker_mcp import server
from internship_tracker_mcp.client import TrackerClient
from internship_tracker_mcp.config import Settings


@pytest.fixture()
def stats_tracker():
    rows = [
        make_app(1, status="applied", date_applied="2026-12-03"),
        make_app(2, status="applied", date_applied="2026-11-20"),
        make_app(3, status="assessment"),
        make_app(4, status="interview", date_applied="2026-12-10"),
        make_app(5, status="offer"),
        make_app(6, status="rejected"),
        make_app(7, status="withdrawn"),
    ]
    tracker = FakeTracker(rows)
    tracker.due = {
        "today": "2026-12-19",
        "days": 7,
        "overdue": [due_item(2, "Acme", "follow_up", "2026-12-10", -9)],
        "due_soon": [due_item(1, "Acme", "deadline", "2026-12-20", 1)],
    }
    c = TrackerClient(Settings(base_url=BASE_URL), transport=httpx.MockTransport(tracker.handler))
    server.set_client(c)
    yield tracker
    server.set_client(None)


async def test_counts_applications_by_status(stats_tracker):
    data = result_data(await call("application_stats"))
    assert data["total"] == 7
    assert data["by_status"] == {
        "applied": 2,
        "assessment": 1,
        "interview": 1,
        "offer": 1,
        "rejected": 1,
        "withdrawn": 1,
    }
    assert data["open"] == 4
    assert data["closed"] == 3


async def test_rates_ignore_withdrawn_applications(stats_tracker):
    data = result_data(await call("application_stats"))
    # 6 applications remain after removing the withdrawn one; 4 moved past "applied", 1 is an offer.
    assert data["response_rate"] == round(4 / 6, 3)
    assert data["offer_rate"] == round(1 / 6, 3)


async def test_reports_first_and_last_application_dates(stats_tracker):
    data = result_data(await call("application_stats"))
    assert data["first_date_applied"] == "2026-11-20"
    assert data["last_date_applied"] == "2026-12-10"


async def test_includes_reminder_counts_for_the_next_week(stats_tracker):
    data = result_data(await call("application_stats"))
    assert data["overdue_reminders"] == 1
    assert data["reminders_due_next_7_days"] == 1
    due_requests = [r for r in stats_tracker.requests if r.url.path == "/applications/due"]
    assert due_requests[0].url.params["days"] == "7"


async def test_empty_tracker_has_zero_counts_and_no_rates(client):
    for app_id in (1, 2):
        await call("delete_application", application_id=app_id, confirm=True)
    data = result_data(await call("application_stats"))
    assert data["total"] == 0
    assert set(data["by_status"].values()) == {0}
    assert data["response_rate"] is None and data["offer_rate"] is None
    assert data["first_date_applied"] is None


async def test_unreachable_tracker_is_reported(client, tracker):
    tracker.down = True
    with pytest.raises(ToolError, match="Could not connect"):
        await call("application_stats")


@pytest.mark.parametrize("bad_date", ["", "not-a-date", "2026-02-30", "12/20/2026"])
async def test_invalid_date_applied_is_reported(bad_date):
    tracker = FakeTracker([make_app(1, status="applied", date_applied=bad_date)])
    c = TrackerClient(Settings(base_url=BASE_URL), transport=httpx.MockTransport(tracker.handler))
    server.set_client(c)
    try:
        with pytest.raises(ToolError, match="unexpected date_applied value"):
            await call("application_stats")
    finally:
        server.set_client(None)
