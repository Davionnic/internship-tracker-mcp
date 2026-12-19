"""delete_application tool: confirmation step, deletion and missing ids."""

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from conftest import call, result_data


async def test_without_confirm_nothing_is_deleted(client, tracker):
    tracker.contacts[1] = [{"id": 5, "application_id": 1, "name": "Jane"}]
    data = result_data(await call("delete_application", application_id=1))
    assert data["deleted"] is False
    assert data["application"]["company"] == "Acme"
    assert data["contacts_that_would_be_deleted"] == 1
    assert "confirm=true" in data["message"]
    assert all(r.method != "DELETE" for r in tracker.requests)
    assert len(tracker.applications) == 2


async def test_with_confirm_the_application_is_deleted(client, tracker):
    data = result_data(await call("delete_application", application_id=2, confirm=True))
    assert data["deleted"] is True
    assert data["application"]["company"] == "Globex"
    assert [a["id"] for a in tracker.applications] == [1]
    assert tracker.requests[-1].method == "DELETE"


async def test_confirm_false_is_the_same_as_omitting_it(client, tracker):
    data = result_data(await call("delete_application", application_id=1, confirm=False))
    assert data["deleted"] is False
    assert len(tracker.applications) == 2


async def test_missing_application_reports_not_found(client, tracker):
    with pytest.raises(ToolError, match="Application not found"):
        await call("delete_application", application_id=999, confirm=True)
    assert all(r.method != "DELETE" for r in tracker.requests)


async def test_invalid_id_is_rejected_before_calling_the_tracker(client, tracker):
    with pytest.raises(ToolError):
        await call("delete_application", application_id=-1, confirm=True)
    assert tracker.requests == []
