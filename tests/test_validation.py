"""Input validation shared by the tools: id bounds, NUL characters and field checks."""

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from conftest import call
from internship_tracker_mcp.validation import (
    InputError,
    check_date,
    check_email,
    check_text,
    check_url,
)

TOO_LARGE_ID = 2**63


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("get_application", {"application_id": TOO_LARGE_ID}),
        ("update_application", {"application_id": TOO_LARGE_ID, "status": "offer"}),
        ("delete_application", {"application_id": TOO_LARGE_ID, "confirm": True}),
        ("list_contacts", {"application_id": TOO_LARGE_ID}),
        ("add_contact", {"application_id": TOO_LARGE_ID, "name": "Jane"}),
        ("update_contact", {"contact_id": TOO_LARGE_ID, "name": "Jane"}),
        ("delete_contact", {"contact_id": TOO_LARGE_ID, "confirm": True}),
    ],
)
async def test_ids_larger_than_the_tracker_accepts_are_rejected(client, tracker, tool, args):
    with pytest.raises(ToolError):
        await call(tool, **args)
    assert tracker.requests == []


async def test_largest_valid_id_is_still_sent_to_the_tracker(client, tracker):
    with pytest.raises(ToolError, match="Application not found"):
        await call("get_application", application_id=TOO_LARGE_ID - 1)
    assert len(tracker.requests) == 1


async def test_search_query_with_nul_is_rejected_before_calling_the_tracker(client, tracker):
    with pytest.raises(ToolError, match="query: NUL"):
        await call("list_applications", query="acme\x00")
    assert tracker.requests == []


@pytest.mark.parametrize("value", ["2026-12-19", "2024-02-29", None])
def test_check_date_accepts_iso_dates(value):
    assert check_date(value, "deadline") == value


@pytest.mark.parametrize(
    "value",
    ["2026-12-19T00:00:00", "19-12-2026", "1734566400", "2026-1-1", "2026-12-19\n", "٢٠٢٦-١٢-١٩"],
)
def test_check_date_rejects_other_formats(value):
    with pytest.raises(InputError, match="YYYY-MM-DD"):
        check_date(value, "deadline")


@pytest.mark.parametrize("value", ["https://example.com/job", "http://example.com", None])
def test_check_url_accepts_http_urls(value):
    assert check_url(value, "link") == value


@pytest.mark.parametrize(
    "value",
    [
        "example.com",
        "ftp://example.com",
        "https://",
        "https://a b.com",
        "https://999.999.999.999/job",
        "http://256.1.1.1/",
        "http://1.2.3.4.5/",
        "http://0x7f000001/job",
        "http://0x7f.0.0.1/",
        "http://127.0.0.1./",
        "http://[::1",
        "http://127.0.0.1:abc",
        "http://127.0.0.1:99999",
        "https://example.com/\x07",
        "https://example.com/\x7f",
        "https://example.com/\x80",
        "https://example.com/\x9f",
    ],
)
def test_check_url_rejects_other_values(value):
    with pytest.raises(InputError, match="http"):
        check_url(value, "link")


def test_check_text_strips_required_values_and_limits_length():
    assert check_text("  Acme ", "company", 200, required=True) == "Acme"
    assert check_text("  spaced notes  ", "notes", 2000) == "  spaced notes  "
    with pytest.raises(InputError, match="at most 5"):
        check_text("too long", "phone", 5)
    with pytest.raises(InputError, match="must not be blank"):
        check_text(" \n ", "role", 200, required=True)


@pytest.mark.parametrize("value", ["jane@example.com", "a.b@c.d.example", None])
def test_check_email_accepts_addresses(value):
    assert check_email(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "jane",
        "jane@",
        "@example.com",
        "jane@example",
        "a b@example.com",
        "jane@example.com\n",
        "jane@.example.com",
        "jane@example.com.",
        "jane@example..com",
        ".jane@example.com",
        "jane.@example.com",
        "ja..ne@example.com",
        "jane@-example.com",
        "jane@example-.com",
        "jane@sub.-example.com",
        "jane@ex/ample.com",
        "jane@example.com:80",
        "jane@ex;ample.com",
        "jane@example.123",
        "jane\x07@example.com",
        "jane@example.com\x7f",
        "jane\x80@example.com",
        "jane@example.com\x9f",
        "a" * 65 + "@example.com",
        "jane@" + "a" * 64 + ".com",
        "jane@" + ".".join(["a" * 63] * 4) + ".com",
        "a\"b@example.com",
        "a,b@example.com",
        "a;b@example.com",
        "é@example.com",
        "a" * 64 + "@" + ".".join(["b" * 63] * 3) + ".com",
    ],
)
def test_check_email_rejects_invalid_addresses(value):
    with pytest.raises(InputError, match="email"):
        check_email(value)


@pytest.mark.parametrize("bad_timeout", ["nan", "inf", "-inf", "0", "-5"])
def test_settings_rejects_non_finite_or_non_positive_timeout(bad_timeout):
    from internship_tracker_mcp.config import ConfigError, Settings

    with pytest.raises(ConfigError, match="TRACKER_TIMEOUT"):
        Settings.from_env({"TRACKER_TIMEOUT": bad_timeout})


def test_settings_rejects_base_url_with_internal_whitespace():
    from internship_tracker_mcp.config import ConfigError, Settings

    with pytest.raises(ConfigError, match="TRACKER_BASE_URL"):
        Settings.from_env({"TRACKER_BASE_URL": "http://127.0.0.1:8000 /api"})


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("add_application", {"company": "Acme\x07", "role": "Intern"}),
        ("update_application", {"application_id": 1, "role": "Intern\x80"}),
        ("add_contact", {"application_id": 1, "name": "Jane\n", "phone": "555"}),
        ("add_contact", {"application_id": 1, "name": "Jane", "phone": "   "}),
        ("update_contact", {"contact_id": 1, "phone": "555\x7f"}),
    ],
)
async def test_single_line_text_and_phone_validation_reject_bad_values(client, tracker, tool, args):
    with pytest.raises(ToolError):
        await call(tool, **args)
    assert tracker.requests == []


async def test_add_contact_strips_phone_whitespace(client, tracker):
    import json

    await call("add_contact", application_id=1, name="Jane", phone="  555-0100  ")
    sent = json.loads(tracker.requests[-1].content)
    assert sent["phone"] == "555-0100"


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://999.999.999.999/job",
        "http://256.1.1.1/",
        "http://1.2.3.4.5/",
        "http://0x7f000001:8000",
        "http://0x7f.0.0.1:8000",
        "http://127.0.0.1.:8000",
        "http://[::1",
        "http://127.0.0.1:abc",
        "http://127.0.0.1:99999",
        "http://127.0.0.1:8000\x00/api",
        "http://127.0.0.1:8000/\x1f/api",
        "http://127.0.0.1:8000/\x07",
        "http://127.0.0.1:8000/\x7f",
        "http://127.0.0.1:8000/\x80",
        "http://127.0.0.1:8000?a=1",
        "http://127.0.0.1:8000?",
        "http://127.0.0.1:8000/api?",
        "http://127.0.0.1:8000#frag",
        "http://127.0.0.1:8000#",
        "http://user:pass@127.0.0.1:8000",
    ],
)
def test_settings_rejects_malformed_base_url(bad_url):
    from internship_tracker_mcp.config import ConfigError, Settings

    with pytest.raises(ConfigError, match="TRACKER_BASE_URL"):
        Settings.from_env({"TRACKER_BASE_URL": bad_url})


@pytest.mark.parametrize(
    "bad_key",
    ["tok\r\nX-Evil: 1", "tok\ntok", "tok\x00abc", "tok\x7f", "tok space", "tökén", "a\x85b"],
)
def test_settings_rejects_control_chars_or_whitespace_in_api_key(bad_key):
    from internship_tracker_mcp.config import ConfigError, Settings

    with pytest.raises(ConfigError, match="TRACKER_API_KEY"):
        Settings.from_env({"TRACKER_API_KEY": bad_key})
