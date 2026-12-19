"""list_applications tool: listing, filters, sorting parameters and limit."""

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from conftest import call, result_data


async def test_lists_all_applications(client, tracker):
    data = result_data(await call("list_applications"))
    assert data["total_matching"] == 2
    assert [a["company"] for a in data["applications"]] == ["Acme", "Globex"]
    params = tracker.requests[-1].url.params
    assert params["sort"] == "id" and params["order"] == "asc"
    assert "status" not in params and "q" not in params


async def test_filters_by_status(client, tracker):
    data = result_data(await call("list_applications", status="interview"))
    assert [a["company"] for a in data["applications"]] == ["Globex"]
    assert tracker.requests[-1].url.params["status"] == "interview"


async def test_search_query_is_sent_trimmed(client, tracker):
    data = result_data(await call("list_applications", query="  globex "))
    assert [a["company"] for a in data["applications"]] == ["Globex"]
    assert tracker.requests[-1].url.params["q"] == "globex"


async def test_blank_query_is_not_sent(client, tracker):
    await call("list_applications", query="   ")
    assert "q" not in tracker.requests[-1].url.params


async def test_sort_parameters_are_forwarded(client, tracker):
    await call("list_applications", sort_by="deadline", order="desc")
    params = tracker.requests[-1].url.params
    assert params["sort"] == "deadline" and params["order"] == "desc"


async def test_limit_truncates_but_reports_total(client):
    data = result_data(await call("list_applications", limit=1))
    assert data["total_matching"] == 2
    assert data["returned"] == 1
    assert len(data["applications"]) == 1


@pytest.mark.parametrize(
    "args", [{"status": "hired"}, {"sort_by": "notes"}, {"order": "up"}, {"limit": 0}]
)
async def test_invalid_arguments_are_rejected_before_calling_the_tracker(client, tracker, args):
    with pytest.raises(ToolError):
        await call("list_applications", **args)
    assert tracker.requests == []
