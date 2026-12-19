"""Recruiter contact tools: list, add, update and delete contacts."""

import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from conftest import call, result_data


def contact(id, application_id=1, name="Jane Recruiter", **extra):
    row = {
        "id": id,
        "application_id": application_id,
        "name": name,
        "email": None,
        "phone": None,
        "linkedin": None,
        "notes": None,
        "created_at": "2026-12-01 08:00:00",
        "updated_at": "2026-12-01 08:00:00",
    }
    row.update(extra)
    return row


@pytest.fixture()
def tracker_with_contacts(tracker):
    tracker.contacts[1] = [
        contact(1, email="jane@acme.example"),
        contact(2, name="Bob Hiring"),
    ]
    return tracker


# --- list_contacts -----------------------------------------------------------


async def test_lists_contacts_of_an_application(client, tracker_with_contacts):
    data = result_data(await call("list_contacts", application_id=1))
    assert data["application_id"] == 1
    assert data["count"] == 2
    assert [c["name"] for c in data["contacts"]] == ["Jane Recruiter", "Bob Hiring"]


async def test_application_without_contacts_returns_empty_list(client):
    data = result_data(await call("list_contacts", application_id=2))
    assert data == {"application_id": 2, "count": 0, "contacts": []}


async def test_listing_contacts_of_missing_application_reports_not_found(client):
    with pytest.raises(ToolError, match="Application not found"):
        await call("list_contacts", application_id=999)


# --- add_contact -------------------------------------------------------------


async def test_adds_a_contact_with_only_a_name(client, tracker):
    data = result_data(await call("add_contact", application_id=2, name="  Carol  "))
    assert data["name"] == "Carol"
    assert data["application_id"] == 2
    request = tracker.requests[-1]
    assert request.method == "POST" and request.url.path == "/applications/2/contacts"
    assert json.loads(request.content) == {"name": "Carol"}


async def test_adds_a_contact_with_all_fields(client, tracker):
    data = result_data(
        await call(
            "add_contact",
            application_id=1,
            name="Dan",
            email="dan@acme.example",
            phone="+63 900 000 0000",
            linkedin="https://www.linkedin.com/in/dan",
            notes="Met at career fair",
        )
    )
    assert data["email"] == "dan@acme.example"
    assert data["linkedin"] == "https://www.linkedin.com/in/dan"
    listed = result_data(await call("list_contacts", application_id=1))
    assert listed["count"] == 1


async def test_adding_a_contact_to_missing_application_reports_not_found(client):
    with pytest.raises(ToolError, match="Application not found"):
        await call("add_contact", application_id=999, name="Dan")


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ({"name": "   "}, "name: must not be blank"),
        ({"name": "Dan", "email": "not-an-email"}, "email: must be an email address"),
        ({"name": "Dan", "linkedin": "linkedin.com/in/dan"}, "linkedin: must be an http"),
        ({"name": "Dan", "phone": "1\x002"}, "phone: NUL"),
    ],
)
async def test_invalid_contact_input_is_rejected_before_calling_the_tracker(
    client, tracker, args, message
):
    with pytest.raises(ToolError, match=message):
        await call("add_contact", application_id=1, **args)
    assert tracker.requests == []


# --- update_contact ----------------------------------------------------------


async def test_updates_only_the_given_contact_fields(client, tracker_with_contacts):
    data = result_data(await call("update_contact", contact_id=2, phone="555-0100"))
    assert data["phone"] == "555-0100"
    assert data["name"] == "Bob Hiring"
    request = tracker_with_contacts.requests[-1]
    assert request.method == "PATCH" and request.url.path == "/contacts/2"
    assert json.loads(request.content) == {"phone": "555-0100"}


async def test_clears_contact_fields(client, tracker_with_contacts):
    data = result_data(await call("update_contact", contact_id=1, clear_fields=["email"]))
    assert data["email"] is None
    assert json.loads(tracker_with_contacts.requests[-1].content) == {"email": None}


async def test_contact_field_cannot_be_set_and_cleared_at_once(client, tracker_with_contacts):
    with pytest.raises(ToolError, match="email: cannot be given a new value"):
        await call("update_contact", contact_id=1, email="new@acme.example", clear_fields=["email"])
    assert tracker_with_contacts.requests == []


async def test_empty_contact_update_is_rejected(client, tracker_with_contacts):
    with pytest.raises(ToolError, match="Nothing to update"):
        await call("update_contact", contact_id=1)
    assert tracker_with_contacts.requests == []


async def test_updating_missing_contact_reports_not_found(client):
    with pytest.raises(ToolError, match="Contact not found"):
        await call("update_contact", contact_id=999, name="X")


async def test_contact_name_cannot_be_cleared(client, tracker_with_contacts):
    with pytest.raises(ToolError):
        await call("update_contact", contact_id=1, clear_fields=["name"])
    with pytest.raises(ToolError, match="name: must not be blank"):
        await call("update_contact", contact_id=1, name="  ")
    assert tracker_with_contacts.requests == []


# --- delete_contact ----------------------------------------------------------


async def test_delete_contact_without_confirm_only_previews(client, tracker_with_contacts):
    data = result_data(await call("delete_contact", contact_id=1))
    assert data["deleted"] is False
    assert data["contact"]["name"] == "Jane Recruiter"
    assert "confirm=true" in data["message"]
    assert len(tracker_with_contacts.contacts[1]) == 2
    assert all(r.method != "DELETE" for r in tracker_with_contacts.requests)


async def test_delete_contact_with_confirm_deletes_it(client, tracker_with_contacts):
    data = result_data(await call("delete_contact", contact_id=1, confirm=True))
    assert data["deleted"] is True
    assert [c["id"] for c in tracker_with_contacts.contacts[1]] == [2]


async def test_deleting_missing_contact_reports_not_found(client, tracker_with_contacts):
    with pytest.raises(ToolError, match="Contact not found"):
        await call("delete_contact", contact_id=999, confirm=True)


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("list_contacts", {"application_id": 0}),
        ("add_contact", {"application_id": 1, "name": ""}),
        ("update_contact", {"contact_id": -2, "name": "X"}),
        ("delete_contact", {"contact_id": 0}),
    ],
)
async def test_schema_rejects_bad_ids_and_names(client, tracker, tool, args):
    with pytest.raises(ToolError):
        await call(tool, **args)
    assert tracker.requests == []
