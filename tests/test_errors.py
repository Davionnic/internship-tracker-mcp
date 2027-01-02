"""How the tools report tracker failures: timeouts, server errors and non-JSON responses."""

import httpx
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from conftest import BASE_URL, call
from internship_tracker_mcp import server
from internship_tracker_mcp.client import TrackerClient
from internship_tracker_mcp.config import Settings

TOOL_CALLS = [
    ("list_applications", {}),
    ("get_application", {"application_id": 1}),
    ("add_application", {"company": "Acme", "role": "Intern"}),
    ("update_application", {"application_id": 1, "status": "offer"}),
    ("delete_application", {"application_id": 1, "confirm": True}),
    ("upcoming_deadlines_and_follow_ups", {}),
    ("application_stats", {}),
    ("list_contacts", {"application_id": 1}),
    ("add_contact", {"application_id": 1, "name": "Jane"}),
    ("update_contact", {"contact_id": 1, "name": "Jane"}),
    ("delete_contact", {"contact_id": 1, "confirm": True}),
]


@pytest.fixture()
def respond_with():
    """Point the server at a tracker that answers every request with the given behaviour."""

    def install(behaviour):
        def handler(request):
            if isinstance(behaviour, Exception):
                raise behaviour
            return behaviour(request) if callable(behaviour) else behaviour

        client = TrackerClient(
            Settings(base_url=BASE_URL, timeout=2.5), transport=httpx.MockTransport(handler)
        )
        server.set_client(client)
        return client

    yield install
    server.set_client(None)


async def error_message(tool, args):
    with pytest.raises(ToolError) as info:
        await call(tool, **args)
    return str(info.value)


@pytest.mark.parametrize(("tool", "args"), TOOL_CALLS)
async def test_timeout_is_reported_with_the_configured_timeout(respond_with, tool, args):
    respond_with(httpx.ReadTimeout("timed out"))
    message = await error_message(tool, args)
    assert "did not respond within 2.5 seconds" in message
    assert BASE_URL in message


@pytest.mark.parametrize(("tool", "args"), TOOL_CALLS)
async def test_http_500_with_a_json_detail_is_reported(respond_with, tool, args):
    respond_with(httpx.Response(500, json={"detail": "Internal Server Error"}))
    message = await error_message(tool, args)
    assert "HTTP 500" in message
    assert "Internal Server Error" in message


@pytest.mark.parametrize(("tool", "args"), TOOL_CALLS)
async def test_http_500_with_a_plain_text_body_is_reported(respond_with, tool, args):
    respond_with(httpx.Response(500, text="Internal Server Error"))
    message = await error_message(tool, args)
    assert "HTTP 500" in message


@pytest.mark.parametrize(("tool", "args"), TOOL_CALLS)
async def test_non_json_success_response_is_reported(respond_with, tool, args):
    html = "<html><body>Sign in</body></html>"
    respond_with(httpx.Response(200, text=html, headers={"content-type": "text/html"}))
    message = await error_message(tool, args)
    assert "non-JSON" in message
    assert "TRACKER_BASE_URL" in message
    assert "<html>" not in message


async def test_broken_json_success_response_is_reported(respond_with):
    respond_with(httpx.Response(200, text='{"id": 1,', headers={"content-type": "application/json"}))
    assert "non-JSON" in await error_message("get_application", {"application_id": 1})


async def test_connection_failure_is_reported(respond_with):
    respond_with(httpx.ConnectError("connection refused"))
    message = await error_message("list_applications", {})
    assert "Could not connect" in message


async def test_empty_success_response_is_reported(respond_with):
    respond_with(httpx.Response(200))
    for tool, args in TOOL_CALLS:
        assert "empty response" in await error_message(tool, args)


async def test_json_null_response_is_reported(respond_with):
    respond_with(httpx.Response(200, content=b"null", headers={"content-type": "application/json"}))
    for tool, args in TOOL_CALLS:
        assert "empty JSON response" in await error_message(tool, args)


async def test_redirect_is_reported_instead_of_followed(respond_with):
    respond_with(httpx.Response(302, headers={"location": "/login"}))
    for tool, args in TOOL_CALLS:
        assert "redirected the request (HTTP 302)" in await error_message(tool, args)


async def test_json_of_the_wrong_shape_is_reported(respond_with):
    respond_with(httpx.Response(200, json="hello"))
    for tool, args in TOOL_CALLS:
        assert "unexpected JSON" in await error_message(tool, args)


def test_describe_error_ignores_blank_422_items_and_loc_parts():
    from internship_tracker_mcp.client import _describe_error

    assert _describe_error(httpx.Response(422, json={"detail": [""]})) == "The tracker rejected the request."
    assert (
        _describe_error(httpx.Response(422, json={"detail": ["   ", None]}))
        == "The tracker rejected the request."
    )
    assert (
        _describe_error(
            httpx.Response(422, json={"detail": [{"loc": ["body", "", None], "msg": "bad"}]})
        )
        == "The tracker rejected the request: bad"
    )


async def test_list_endpoint_returning_an_object_is_reported(respond_with):
    respond_with(httpx.Response(200, json={"detail": "x"}))
    assert "expected a list of records" in await error_message("list_applications", {})
    assert "expected a list of records" in await error_message("list_contacts", {"application_id": 1})


async def test_record_missing_expected_fields_is_reported(respond_with):
    respond_with(httpx.Response(200, json={"detail": "x"}))
    assert "missing id, company, role" in await error_message("delete_application", {"application_id": 1})
    assert "missing name" in await error_message("delete_contact", {"contact_id": 1})
    assert "missing overdue, due_soon" in await error_message("upcoming_deadlines_and_follow_ups", {})


async def test_deletes_still_accept_an_empty_204_response(respond_with):
    def handler(request):
        if request.method == "DELETE":
            return httpx.Response(204)
        if request.url.path.endswith("/contacts"):
            return httpx.Response(200, json=[])
        if request.url.path.startswith("/contacts/"):
            return httpx.Response(200, json={"id": 1, "name": "Jane"})
        return httpx.Response(200, json={"id": 1, "company": "Acme", "role": "Intern"})

    respond_with(handler)
    from conftest import result_data

    assert result_data(await call("delete_application", application_id=1, confirm=True))["deleted"]
    assert result_data(await call("delete_contact", contact_id=1, confirm=True))["deleted"]


async def test_blank_or_empty_error_details_fall_back_cleanly():
    from internship_tracker_mcp.client import _describe_error

    assert _describe_error(httpx.Response(404, json={"detail": ""})) == "Not found in the tracker."
    assert _describe_error(httpx.Response(404, json={"detail": "   "})) == "Not found in the tracker."
    assert _describe_error(httpx.Response(422, json={"detail": []})) == "The tracker rejected the request."
    assert (
        _describe_error(httpx.Response(422, json={"detail": [{"loc": ["body", "role"], "msg": "  "}]}))
        == "The tracker rejected the request: role: invalid value"
    )
    assert (
        _describe_error(httpx.Response(422, json={"detail": [{"loc": ["body", "role"], "msg": None}]}))
        == "The tracker rejected the request: role: invalid value"
    )
    assert _describe_error(httpx.Response(500, json={"detail": ""})) == "The tracker returned HTTP 500."


async def test_invalid_env_config_raises_tool_error(monkeypatch):
    server.set_client(None)
    monkeypatch.setenv("TRACKER_BASE_URL", "not-a-url")
    with pytest.raises(ToolError, match="TRACKER_BASE_URL"):
        await call("list_applications")
