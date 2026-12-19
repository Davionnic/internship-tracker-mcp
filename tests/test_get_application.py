"""get_application tool: lookup by id, contacts, missing ids and invalid ids."""

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from conftest import call, result_data


async def test_returns_the_application(client):
    data = result_data(await call("get_application", application_id=2))
    assert data["company"] == "Globex"
    assert data["status"] == "interview"
    assert "contacts" not in data


async def test_includes_contacts_when_asked(client, tracker):
    tracker.contacts[1] = [{"id": 7, "application_id": 1, "name": "Jane Recruiter"}]
    data = result_data(await call("get_application", application_id=1, include_contacts=True))
    assert [c["name"] for c in data["contacts"]] == ["Jane Recruiter"]


async def test_includes_empty_contacts_list_when_there_are_none(client):
    data = result_data(await call("get_application", application_id=1, include_contacts=True))
    assert data["contacts"] == []


async def test_missing_application_reports_not_found(client):
    with pytest.raises(ToolError, match="Application not found"):
        await call("get_application", application_id=999)


@pytest.mark.parametrize("bad_id", [0, -3])
async def test_non_positive_id_is_rejected_before_calling_the_tracker(client, tracker, bad_id):
    with pytest.raises(ToolError):
        await call("get_application", application_id=bad_id)
    assert tracker.requests == []
