"""add_application tool: creating applications and rejecting invalid input."""

import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from conftest import call, result_data


async def test_creates_an_application_with_defaults(client, tracker):
    data = result_data(await call("add_application", company="Initech", role="QA Intern"))
    assert data["id"] == 3
    assert data["company"] == "Initech"
    assert data["status"] == "applied"
    assert json.loads(tracker.requests[-1].content) == {
        "company": "Initech",
        "role": "QA Intern",
        "status": "applied",
    }


async def test_sends_all_optional_fields_and_strips_names(client, tracker):
    data = result_data(
        await call(
            "add_application",
            company="  Umbrella ",
            role=" Security Intern ",
            link="https://umbrella.example/jobs/7",
            date_applied="2026-12-15",
            status="assessment",
            notes="Referred by a friend",
            deadline="2026-12-31",
            follow_up_date="2026-12-22",
        )
    )
    assert data["company"] == "Umbrella"
    assert data["role"] == "Security Intern"
    assert data["deadline"] == "2026-12-31"
    assert json.loads(tracker.requests[-1].content)["link"] == "https://umbrella.example/jobs/7"


async def test_created_application_shows_up_in_the_list(client):
    await call("add_application", company="Initech", role="QA Intern")
    data = result_data(await call("list_applications"))
    assert data["total_matching"] == 3


async def test_tracker_validation_errors_are_reported(client, tracker):
    tracker.reject_writes = (
        422,
        {"detail": [{"loc": ["body", "link"], "msg": "Input should be a valid URL"}]},
    )
    with pytest.raises(ToolError, match="link: Input should be a valid URL"):
        await call("add_application", company="Initech", role="QA Intern")


async def test_unreachable_tracker_is_reported(client, tracker):
    tracker.down = True
    with pytest.raises(ToolError, match="Could not connect"):
        await call("add_application", company="Initech", role="QA Intern")


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ({"company": "   "}, "company: must not be blank"),
        ({"role": "\t"}, "role: must not be blank"),
        ({"notes": "bad\x00note"}, "notes: NUL"),
        ({"deadline": "2026-02-30"}, "deadline: '2026-02-30' is not a real calendar date"),
        ({"follow_up_date": "2026-13-01"}, "follow_up_date"),
        ({"link": "notaurl"}, "link: must be an http\\(s\\) URL"),
        ({"link": "ftp://files.example/job"}, "link: must be an http\\(s\\) URL"),
    ],
)
async def test_invalid_input_is_rejected_before_calling_the_tracker(client, tracker, args, message):
    payload = {"company": "Initech", "role": "QA Intern", **args}
    with pytest.raises(ToolError, match=message):
        await call("add_application", **payload)
    assert tracker.requests == []


@pytest.mark.parametrize(
    "args",
    [
        {"status": "hired"},
        {"deadline": "19/12/2026"},
        {"date_applied": "1734566400"},
        {"company": ""},
        {"role": "x" * 201},
    ],
)
async def test_schema_rejects_bad_types_and_formats(client, tracker, args):
    payload = {"company": "Initech", "role": "QA Intern", **args}
    with pytest.raises(ToolError):
        await call("add_application", **payload)
    assert tracker.requests == []
