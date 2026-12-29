"""update_application tool: partial updates, clearing fields and invalid input."""

import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from conftest import call, result_data


async def test_updates_only_the_given_fields(client, tracker):
    data = result_data(await call("update_application", application_id=1, status="interview"))
    assert data["status"] == "interview"
    assert data["company"] == "Acme"
    request = tracker.requests[-1]
    assert request.method == "PATCH" and request.url.path == "/applications/1"
    assert json.loads(request.content) == {"status": "interview"}


async def test_updates_several_fields_and_strips_names(client, tracker):
    data = result_data(
        await call(
            "update_application",
            application_id=2,
            company=" Globex Corp ",
            notes="Second round on Friday",
            deadline="2027-01-05",
            link="https://globex.example/careers",
        )
    )
    assert data["company"] == "Globex Corp"
    assert data["notes"] == "Second round on Friday"
    assert json.loads(tracker.requests[-1].content) == {
        "company": "Globex Corp",
        "link": "https://globex.example/careers",
        "notes": "Second round on Friday",
        "deadline": "2027-01-05",
    }


async def test_clear_fields_sets_them_to_null(client, tracker):
    tracker.applications[0]["deadline"] = "2026-12-30"
    tracker.applications[0]["notes"] = "old"
    data = result_data(
        await call("update_application", application_id=1, clear_fields=["deadline", "notes"])
    )
    assert data["deadline"] is None and data["notes"] is None
    assert json.loads(tracker.requests[-1].content) == {"deadline": None, "notes": None}


async def test_duplicate_clear_fields_do_not_raise_conflict(client, tracker):
    tracker.applications[0]["deadline"] = "2026-12-30"
    data = result_data(
        await call("update_application", application_id=1, clear_fields=["deadline", "deadline"])
    )
    assert data["deadline"] is None
    assert json.loads(tracker.requests[-1].content) == {"deadline": None}


async def test_clear_fields_can_be_combined_with_other_changes(client, tracker):
    await call("update_application", application_id=1, status="offer", clear_fields=["follow_up_date"])
    assert json.loads(tracker.requests[-1].content) == {"status": "offer", "follow_up_date": None}


async def test_missing_application_reports_not_found(client):
    with pytest.raises(ToolError, match="Application not found"):
        await call("update_application", application_id=999, status="offer")


async def test_empty_update_is_rejected_before_calling_the_tracker(client, tracker):
    with pytest.raises(ToolError, match="Nothing to update"):
        await call("update_application", application_id=1)
    with pytest.raises(ToolError, match="Nothing to update"):
        await call("update_application", application_id=1, clear_fields=[])
    assert tracker.requests == []


async def test_field_cannot_be_set_and_cleared_at_once(client, tracker):
    with pytest.raises(ToolError, match="deadline: cannot be given a new value"):
        await call(
            "update_application", application_id=1, deadline="2027-01-01", clear_fields=["deadline"]
        )
    assert tracker.requests == []


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ({"company": "  "}, "company: must not be blank"),
        ({"role": "a\x00b"}, "role: NUL"),
        ({"date_applied": "2026-04-31"}, "date_applied"),
        ({"link": "javascript:alert(1)"}, "link: must be an http"),
    ],
)
async def test_invalid_values_are_rejected_before_calling_the_tracker(client, tracker, args, message):
    with pytest.raises(ToolError, match=message):
        await call("update_application", application_id=1, **args)
    assert tracker.requests == []


@pytest.mark.parametrize(
    "args",
    [
        {"application_id": 0, "status": "offer"},
        {"application_id": 1, "status": "hired"},
        {"application_id": 1, "clear_fields": ["status"]},
        {"application_id": 1, "clear_fields": ["company"]},
        {"application_id": 1, "deadline": "next week"},
    ],
)
async def test_schema_rejects_bad_arguments(client, tracker, args):
    with pytest.raises(ToolError):
        await call("update_application", **args)
    assert tracker.requests == []
