"""Regression tests for malformed /applications/due payloads."""

import httpx
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from conftest import BASE_URL, call
from internship_tracker_mcp import server
from internship_tracker_mcp.client import TrackerClient
from internship_tracker_mcp.config import Settings


@pytest.mark.parametrize(
    "payload",
    [
        {"days": 7, "overdue": [], "due_soon": []},
        {"today": "2026-12-20", "overdue": [], "due_soon": []},
        {"today": "2026-12-20", "days": 7, "overdue": "bad", "due_soon": []},
        {"today": "not-a-date", "days": 7, "overdue": [], "due_soon": []},
        {"today": "2026-12-20", "days": True, "overdue": [], "due_soon": []},
    ],
)
async def test_due_rejects_missing_or_malformed_fields(payload):
    def handler(request):
        return httpx.Response(200, json=payload)

    client = TrackerClient(
        Settings(base_url=BASE_URL, timeout=2.5), transport=httpx.MockTransport(handler)
    )
    server.set_client(client)
    try:
        with pytest.raises(ToolError, match="unexpected JSON"):
            await call("upcoming_deadlines_and_follow_ups")
    finally:
        server.set_client(None)


async def test_due_kind_filter_rejects_items_missing_kind():
    def handler(request):
        return httpx.Response(
            200,
            json={"today": "2026-12-20", "days": 7, "overdue": [{"application_id": 1}], "due_soon": []},
        )

    client = TrackerClient(
        Settings(base_url=BASE_URL, timeout=2.5), transport=httpx.MockTransport(handler)
    )
    server.set_client(client)
    try:
        with pytest.raises(ToolError, match="missing kind"):
            await call("upcoming_deadlines_and_follow_ups", kind="deadline")
    finally:
        server.set_client(None)


async def test_due_kind_filter_rejects_invalid_kind_value():
    def handler(request):
        return httpx.Response(
            200,
            json={
                "today": "2026-12-20",
                "days": 7,
                "overdue": [{"application_id": 1, "kind": "interview"}],
                "due_soon": [],
            },
        )

    client = TrackerClient(
        Settings(base_url=BASE_URL, timeout=2.5), transport=httpx.MockTransport(handler)
    )
    server.set_client(client)
    try:
        with pytest.raises(ToolError, match="unexpected JSON"):
            await call("upcoming_deadlines_and_follow_ups", kind="deadline")
    finally:
        server.set_client(None)
