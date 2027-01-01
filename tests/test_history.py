"""Recorded status history through the MCP tool and the HTTP client."""

import httpx
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from conftest import BASE_URL, call, result_data
from internship_tracker_mcp import server
from internship_tracker_mcp.client import TrackerClient
from internship_tracker_mcp.config import Settings


def recorded_events():
    return [
        {"id": 7, "application_id": 42, "previous_status": None,
         "status": "applied", "changed_at": "2026-12-01 09:00:00"},
        {"id": 12, "application_id": 42, "previous_status": "applied",
         "status": "interview", "changed_at": "2026-12-05 11:00:00"},
        {"id": 18, "application_id": 42, "previous_status": "interview",
         "status": "offer", "changed_at": "2026-12-08 16:30:00"},
    ]


@pytest.fixture()
async def timeline():
    requests = []
    response = {"status": 200, "body": recorded_events()}

    def handler(request):
        requests.append(request)
        return httpx.Response(response["status"], json=response["body"])

    client = TrackerClient(
        Settings(base_url=BASE_URL, api_key="synthetic-token"),
        transport=httpx.MockTransport(handler),
    )
    server.set_client(client)
    try:
        yield response, requests
    finally:
        server.set_client(None)
        await client.aclose()


async def test_returns_ordered_recorded_events_with_one_read_only_request(timeline):
    response, requests = timeline
    response["body"][0]["unexpected_notes"] = "not part of the history contract"
    data = result_data(await call("get_application_history", application_id=42))
    assert data == {"application_id": 42, "count": 3, "events": recorded_events()}
    assert [(r.method, r.url.path) for r in requests] == [
        ("GET", "/applications/42/history")
    ]
    assert requests[0].headers["Authorization"] == "Bearer synthetic-token"


async def test_supported_backend_can_return_no_recorded_events(timeline):
    response, requests = timeline
    response["body"] = []
    data = result_data(await call("get_application_history", application_id=42))
    assert data == {"application_id": 42, "count": 0, "events": []}
    assert len(requests) == 1


async def test_legacy_first_event_can_have_previous_status(timeline):
    response, _ = timeline
    response["body"] = recorded_events()[1:]
    data = result_data(await call("get_application_history", application_id=42))
    assert data["events"][0]["previous_status"] == "applied"
    assert data["count"] == 2


@pytest.mark.parametrize(("status", "body", "message"), [
    (404, {"detail": "Not Found"}, "Update the tracker backend"),
    (404, {"detail": "Application not found"}, "Application not found"),
    (401, {"detail": "Unauthorized"}, "Unauthorized"),
    (403, {"detail": "Forbidden"}, "Forbidden"),
    (500, {"detail": "Invalid stored status history"}, "Invalid stored status history"),
])
async def test_errors_are_not_empty_or_fabricated_histories(timeline, status, body, message):
    response, requests = timeline
    response.update(status=status, body=body)
    with pytest.raises(ToolError, match=message):
        await call("get_application_history", application_id=42)
    assert len(requests) == 1
    assert requests[0].url.path == "/applications/42/history"


@pytest.mark.parametrize("bad_id", [0, -1, 2**63])
async def test_invalid_application_id_never_reaches_tracker(timeline, bad_id):
    _, requests = timeline
    with pytest.raises(ToolError):
        await call("get_application_history", application_id=bad_id)
    assert requests == []


@pytest.mark.parametrize(("field", "value"), [
    ("application_id", 99),
    ("id", True),
    ("status", "unknown"),
    ("previous_status", "invalid"),
    ("changed_at", None),
])
async def test_malformed_records_fail_instead_of_presenting_an_inaccurate_timeline(
    timeline, field, value
):
    response, requests = timeline
    response["body"][0][field] = value
    with pytest.raises(ToolError, match="status history"):
        await call("get_application_history", application_id=42)
    assert len(requests) == 1


async def test_duplicate_or_reordered_event_ids_are_not_silently_sorted(timeline):
    response, _ = timeline
    response["body"].reverse()
    with pytest.raises(ToolError, match="out of order"):
        await call("get_application_history", application_id=42)


async def test_non_list_response_is_an_error(timeline):
    response, _ = timeline
    response["body"] = {"events": []}
    with pytest.raises(ToolError, match="unexpected JSON"):
        await call("get_application_history", application_id=42)
