"""MCP server exposing the internship application tracker as tools."""

from __future__ import annotations

import sys
from typing import Annotated, Any, Literal, NoReturn

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field, ValidationError

from . import __version__
from .client import StatsUnavailable, TrackerClient, TrackerError
from .config import ConfigError, Settings
from .validation import InputError, check_date, check_email, check_text, check_url

STATUSES = ("applied", "assessment", "interview", "offer", "rejected", "withdrawn")
# Same as CLOSED_STATUSES in the tracker: these no longer need reminders.
CLOSED_STATUSES = frozenset({"offer", "rejected", "withdrawn"})
Status = Literal["applied", "assessment", "interview", "offer", "rejected", "withdrawn"]
SortField = Literal[
    "id", "company", "role", "status", "date_applied", "deadline", "follow_up_date", "updated_at"
]
SortOrder = Literal["asc", "desc"]

mcp = MCPServer(
    "internship-tracker",
    version=__version__,
    instructions=(
        "Tools for the internship application tracker: list and search applications, "
        "and see where each one stands."
    ),
)

_client: TrackerClient | None = None


def get_client() -> TrackerClient:
    global _client
    if _client is None:
        try:
            settings = Settings.from_env()
        except ConfigError as exc:
            raise ToolError(str(exc)) from exc
        _client = TrackerClient(settings)
    return _client


def set_client(client: TrackerClient | None) -> None:
    """Replace the tracker client (used by tests)."""
    global _client
    _client = client


async def _call(coro):
    try:
        return await coro
    except TrackerError as exc:
        raise ToolError(str(exc)) from exc


def _validate(check, *args, **kwargs):
    """Run an input check from validation.py and report failures as tool errors."""
    try:
        return check(*args, **kwargs)
    except TrackerError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
async def list_applications(
    status: Annotated[
        Status | None, Field(description="Only return applications with this status")
    ] = None,
    query: Annotated[
        str | None,
        Field(
            max_length=200,
            description="Text to find in the company, role or notes (case-insensitive for ASCII)",
        ),
    ] = None,
    sort_by: Annotated[SortField, Field(description="Column to sort by")] = "id",
    order: Annotated[SortOrder, Field(description="Sort direction")] = "asc",
    limit: Annotated[
        int | None, Field(ge=1, le=500, description="Maximum number of applications to return")
    ] = None,
) -> dict[str, Any]:
    """List internship applications, optionally filtered by status or search text and sorted."""
    params: dict[str, Any] = {"sort": sort_by, "order": order}
    if status is not None:
        params["status"] = status
    if query is not None and query.strip():
        params["q"] = query.strip()
    if query is not None:
        _validate(check_text, query, "query", 200)
    applications = await _call(get_client().list_applications(params))
    total = len(applications)
    if limit is not None:
        applications = applications[:limit]
    return {"total_matching": total, "returned": len(applications), "applications": applications}


# The tracker stores ids as SQLite 64-bit integers and rejects anything larger.
MAX_ID = 2**63 - 1
ApplicationId = Annotated[int, Field(ge=1, le=MAX_ID, description="Id of the application")]


@mcp.tool()
async def get_application(
    application_id: ApplicationId,
    include_contacts: Annotated[
        bool, Field(description="Also return the recruiter contacts linked to the application")
    ] = False,
) -> dict[str, Any]:
    """Get one internship application by id, optionally with its recruiter contacts."""
    client = get_client()
    application = await _call(client.get_application(application_id))
    if include_contacts:
        application = dict(application)
        application["contacts"] = await _call(client.list_contacts(application_id))
    return application


class StatusHistoryEvent(BaseModel):
    id: Annotated[int, Field(strict=True, ge=1, le=MAX_ID)]
    application_id: Annotated[int, Field(strict=True, ge=1, le=MAX_ID)]
    previous_status: Status | None
    status: Status
    changed_at: Annotated[str, Field(strict=True, min_length=1, description="Recorded UTC time")]


class ApplicationStatusHistory(BaseModel):
    application_id: ApplicationId
    count: int
    events: list[StatusHistoryEvent]


@mcp.tool()
async def get_application_history(application_id: ApplicationId) -> ApplicationStatusHistory:
    """Get recorded status transitions, oldest first, for one application.

    Older records may have no recorded events; the tracker never invents past transitions.
    """
    rows = await _call(get_client().get_application_history(application_id))
    try:
        events = [StatusHistoryEvent.model_validate(row) for row in rows]
    except ValidationError as exc:
        raise ToolError(
            "The tracker returned unexpected status history records. "
            "Check that TRACKER_BASE_URL points at the tracker API."
        ) from exc
    last_id = 0
    for event in events:
        if event.application_id != application_id or event.id <= last_id:
            raise ToolError(
                "The tracker returned status history for the wrong application or out of order."
            )
        last_id = event.id
    return ApplicationStatusHistory(application_id=application_id, count=len(events), events=events)


DateText = Annotated[
    str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", description="Date in YYYY-MM-DD format")
]
RequiredName = Annotated[str, Field(min_length=1, max_length=200)]


@mcp.tool()
async def add_application(
    company: Annotated[RequiredName, Field(description="Company name")],
    role: Annotated[RequiredName, Field(description="Role or position applied for")],
    link: Annotated[str | None, Field(description="URL of the job posting (http or https)")] = None,
    date_applied: Annotated[DateText | None, Field(description="Date applied, YYYY-MM-DD")] = None,
    status: Annotated[Status, Field(description="Current status")] = "applied",
    notes: Annotated[str | None, Field(max_length=2000, description="Free-text notes")] = None,
    deadline: Annotated[DateText | None, Field(description="Application deadline, YYYY-MM-DD")] = None,
    follow_up_date: Annotated[
        DateText | None, Field(description="When to follow up, YYYY-MM-DD")
    ] = None,
) -> dict[str, Any]:
    """Add a new internship application to the tracker and return the stored record."""
    payload: dict[str, Any] = {
        "company": _validate(check_text, company, "company", 200, required=True, allow_control=False),
        "role": _validate(check_text, role, "role", 200, required=True, allow_control=False),
        "status": status,
    }
    optional = {
        "link": _validate(check_url, link, "link"),
        "date_applied": _validate(check_date, date_applied, "date_applied"),
        "notes": _validate(check_text, notes, "notes", 2000),
        "deadline": _validate(check_date, deadline, "deadline"),
        "follow_up_date": _validate(check_date, follow_up_date, "follow_up_date"),
    }
    payload.update({k: v for k, v in optional.items() if v is not None})
    return await _call(get_client().create_application(payload))


ClearableField = Literal["link", "date_applied", "notes", "deadline", "follow_up_date"]


@mcp.tool()
async def update_application(
    application_id: ApplicationId,
    company: Annotated[str | None, Field(max_length=200, description="New company name")] = None,
    role: Annotated[str | None, Field(max_length=200, description="New role")] = None,
    link: Annotated[str | None, Field(description="New job posting URL (http or https)")] = None,
    date_applied: Annotated[DateText | None, Field(description="New date applied, YYYY-MM-DD")] = None,
    status: Annotated[Status | None, Field(description="New status")] = None,
    notes: Annotated[str | None, Field(max_length=2000, description="New notes (replaces the old notes)")] = None,
    deadline: Annotated[DateText | None, Field(description="New deadline, YYYY-MM-DD")] = None,
    follow_up_date: Annotated[
        DateText | None, Field(description="New follow-up date, YYYY-MM-DD")
    ] = None,
    clear_fields: Annotated[
        list[ClearableField] | None,
        Field(description="Optional fields to empty, for example deadline or notes"),
    ] = None,
) -> dict[str, Any]:
    """Update some fields of an application. Fields left out stay unchanged; use clear_fields to empty one."""
    changes: dict[str, Any] = {}
    if company is not None:
        changes["company"] = _validate(check_text, company, "company", 200, required=True, allow_control=False)
    if role is not None:
        changes["role"] = _validate(check_text, role, "role", 200, required=True, allow_control=False)
    if status is not None:
        changes["status"] = status
    optional = {
        "link": _validate(check_url, link, "link"),
        "date_applied": _validate(check_date, date_applied, "date_applied"),
        "notes": _validate(check_text, notes, "notes", 2000),
        "deadline": _validate(check_date, deadline, "deadline"),
        "follow_up_date": _validate(check_date, follow_up_date, "follow_up_date"),
    }
    changes.update({k: v for k, v in optional.items() if v is not None})
    set_fields = set(changes)
    for field in clear_fields or []:
        if field in set_fields:
            raise ToolError(f"{field}: cannot be given a new value and listed in clear_fields")
        changes[field] = None
    if not changes:
        raise ToolError(
            "Nothing to update: give at least one field to change, or list fields in clear_fields."
        )
    return await _call(get_client().update_application(application_id, changes))


@mcp.tool()
async def delete_application(
    application_id: ApplicationId,
    confirm: Annotated[
        bool,
        Field(
            description=(
                "Must be true to delete. Without it the tool only shows which application "
                "would be deleted."
            )
        ),
    ] = False,
) -> dict[str, Any]:
    """Delete an application and its recruiter contacts. Cannot be undone; requires confirm=true."""
    client = get_client()
    application = await _call(client.get_application(application_id))
    label = f"{application['company']} - {application['role']} (id {application_id})"
    if not confirm:
        contacts = await _call(client.list_contacts(application_id))
        return {
            "deleted": False,
            "application": application,
            "contacts_that_would_be_deleted": len(contacts),
            "message": (
                f"Nothing was deleted. Call delete_application again with confirm=true to "
                f"permanently delete {label} and its {len(contacts)} contact(s)."
            ),
        }
    await _call(client.delete_application(application_id))
    return {"deleted": True, "application": application, "message": f"Deleted {label}."}


DueKind = Literal["all", "deadline", "follow_up"]


@mcp.tool()
async def upcoming_deadlines_and_follow_ups(
    days: Annotated[
        int,
        Field(ge=0, le=365, description="How many days ahead to look (0 means only today and overdue)"),
    ] = 7,
    kind: Annotated[
        DueKind, Field(description="Only deadlines, only follow-ups, or both")
    ] = "all",
    include_overdue: Annotated[
        bool, Field(description="Also return deadlines and follow-ups whose date has passed")
    ] = True,
) -> dict[str, Any]:
    """List overdue and upcoming application deadlines and follow-up dates for open applications."""
    due = await _call(get_client().list_due(days))
    _check_due_lists(due)

    def wanted(items: list[dict]) -> list[dict]:
        if kind != "all":
            if not all("kind" in item for item in items):
                raise ToolError(
                    "The tracker returned unexpected JSON for /applications/due: items are missing kind. "
                    "Check that TRACKER_BASE_URL points at the tracker API."
                )
            if not all(item["kind"] in ("deadline", "follow_up") for item in items):
                raise ToolError(
                    "The tracker returned unexpected JSON for /applications/due: invalid kind. "
                    "Check that TRACKER_BASE_URL points at the tracker API."
                )
        return [item for item in items if kind == "all" or item["kind"] == kind]

    overdue = wanted(due["overdue"]) if include_overdue else []
    due_soon = wanted(due["due_soon"])
    return {
        "today": due["today"],
        "days": due["days"],
        "kind": kind,
        "overdue_count": len(overdue),
        "due_soon_count": len(due_soon),
        "overdue": overdue,
        "due_soon": due_soon,
    }


def _check_due_lists(due: dict[str, Any]) -> None:
    """The due endpoint returns today, days, overdue and due_soon; anything else is not the tracker."""
    for key in ("today", "days"):
        if key not in due:
            raise ToolError(
                f"The tracker returned unexpected JSON for /applications/due: missing {key}. "
                "Check that TRACKER_BASE_URL points at the tracker API."
            )
    if not isinstance(due["today"], str):
        raise ToolError(
            "The tracker returned unexpected JSON for /applications/due: invalid today. "
            "Check that TRACKER_BASE_URL points at the tracker API."
        )
    try:
        check_date(due["today"], "today")
    except InputError as exc:
        raise ToolError(
            "The tracker returned unexpected JSON for /applications/due: invalid today. "
            "Check that TRACKER_BASE_URL points at the tracker API."
        ) from exc
    if type(due["days"]) is not int or due["days"] < 0:
        raise ToolError(
            "The tracker returned unexpected JSON for /applications/due: invalid days. "
            "Check that TRACKER_BASE_URL points at the tracker API."
        )
    for key in ("overdue", "due_soon"):
        if not isinstance(due[key], list) or not all(isinstance(item, dict) for item in due[key]):
            raise ToolError(
                f"The tracker returned unexpected JSON for /applications/due: {key} is not a list of records. "
                "Check that TRACKER_BASE_URL points at the tracker API."
            )


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


@mcp.tool()
async def application_stats() -> dict[str, Any]:
    """Summarize the applications: totals per status, response and offer rates, and reminders due."""
    client = get_client()
    try:
        summary = await client.application_stats()
    except StatsUnavailable:
        return await _legacy_application_stats(client)
    except TrackerError as exc:
        raise ToolError(str(exc)) from exc
    return _check_stats_summary(summary)


def _check_stats_summary(summary: dict) -> dict[str, Any]:
    """Keep the existing MCP result contract without exposing individual records."""

    def invalid(field: str) -> NoReturn:
        raise ToolError(
            f"The tracker returned unexpected JSON for /applications/stats: invalid {field}. "
            "Check that TRACKER_BASE_URL points at the tracker API."
        )

    counts = ("total", "open", "closed", "overdue_reminders", "reminders_due_next_7_days")
    for field in counts:
        value = summary.get(field)
        if type(value) is not int or value < 0:
            invalid(field)

    by_status = summary.get("by_status")
    if not isinstance(by_status, dict) or set(by_status) != set(STATUSES):
        invalid("by_status")
    if any(type(value) is not int or value < 0 for value in by_status.values()):
        invalid("by_status")

    total = summary["total"]
    closed = sum(by_status[status] for status in CLOSED_STATUSES)
    if (
        total != sum(by_status.values())
        or closed != summary["closed"]
        or total - closed != summary["open"]
    ):
        invalid("application counts")
    eligible = total - by_status["withdrawn"]
    for field, expected in (
        ("response_rate", _rate(eligible - by_status["applied"], eligible)),
        ("offer_rate", _rate(by_status["offer"], eligible)),
    ):
        value = summary.get(field)
        if (
            field not in summary
            or (value is not None and type(value) not in (int, float))
            or value != expected
        ):
            invalid(field)

    dates = ("first_date_applied", "last_date_applied")
    for field in dates:
        value = summary.get(field)
        if field not in summary or (value is not None and not isinstance(value, str)):
            invalid(field)
        try:
            check_date(value, field)
        except InputError:
            invalid(field)
    first, last = (summary[field] for field in dates)
    if (first is None) != (last is None) or (first is not None and (not total or first > last)):
        invalid("application date range")

    fields = (*counts, "by_status", "response_rate", "offer_rate", *dates)
    return {field: summary[field] for field in fields}


async def _legacy_application_stats(client: TrackerClient) -> dict[str, Any]:
    """Support trackers that predate the summary endpoint."""
    applications = await _call(client.list_applications())
    if not all("status" in a and "date_applied" in a for a in applications):
        raise ToolError(
            "The tracker returned unexpected JSON for /applications: records are missing status "
            "or date_applied. Check that TRACKER_BASE_URL points at the tracker API."
        )
    due = await _call(client.list_due(7))
    _check_due_lists(due)

    by_status = dict.fromkeys(STATUSES, 0)
    for application in applications:
        status = application["status"]
        if not isinstance(status, str) or status not in STATUSES:
            raise ToolError(
                f"The tracker returned an unexpected status value {status!r} for /applications."
            )
        applied = application["date_applied"]
        if applied is not None:
            if not isinstance(applied, str):
                raise ToolError(
                    f"The tracker returned an unexpected date_applied value {applied!r} for /applications."
                )
            try:
                check_date(applied, "date_applied")
            except InputError as exc:
                raise ToolError(
                    f"The tracker returned an unexpected date_applied value {applied!r} for /applications."
                ) from exc
        by_status[status] += 1

    total = len(applications)
    withdrawn = by_status["withdrawn"]
    # An application counts as answered once it moved past "applied".
    answered = total - by_status["applied"] - withdrawn
    offers = by_status["offer"]
    closed = sum(by_status[s] for s in CLOSED_STATUSES)
    dates = sorted(a["date_applied"] for a in applications if a["date_applied"])

    return {
        "total": total,
        "by_status": by_status,
        "open": total - closed,
        "closed": closed,
        "response_rate": _rate(answered, total - withdrawn),
        "offer_rate": _rate(offers, total - withdrawn),
        "first_date_applied": dates[0] if dates else None,
        "last_date_applied": dates[-1] if dates else None,
        "overdue_reminders": len(due["overdue"]),
        "reminders_due_next_7_days": len(due["due_soon"]),
    }

ContactId = Annotated[int, Field(ge=1, le=MAX_ID, description="Id of the recruiter contact")]
ClearableContactField = Literal["email", "phone", "linkedin", "notes"]


def _contact_fields(
    email: str | None, phone: str | None, linkedin: str | None, notes: str | None
) -> dict[str, Any]:
    checked = {
        "email": _validate(check_email, email),
        "phone": _validate(check_text, phone, "phone", 50, allow_control=False, strip=True),
        "linkedin": _validate(check_url, linkedin, "linkedin"),
        "notes": _validate(check_text, notes, "notes", 2000),
    }
    return {k: v for k, v in checked.items() if v is not None}


@mcp.tool()
async def list_contacts(application_id: ApplicationId) -> dict[str, Any]:
    """List the recruiter contacts linked to an application."""
    contacts = await _call(get_client().list_contacts(application_id))
    return {"application_id": application_id, "count": len(contacts), "contacts": contacts}


@mcp.tool()
async def add_contact(
    application_id: ApplicationId,
    name: Annotated[RequiredName, Field(description="Contact's name")],
    email: Annotated[str | None, Field(max_length=254, description="Email address")] = None,
    phone: Annotated[str | None, Field(max_length=50, description="Phone number")] = None,
    linkedin: Annotated[str | None, Field(description="LinkedIn profile URL (http or https)")] = None,
    notes: Annotated[str | None, Field(max_length=2000, description="Notes about the contact")] = None,
) -> dict[str, Any]:
    """Add a recruiter contact to an application and return the stored contact."""
    payload: dict[str, Any] = {
        "name": _validate(check_text, name, "name", 200, required=True, allow_control=False)
    }
    payload.update(_contact_fields(email, phone, linkedin, notes))
    return await _call(get_client().create_contact(application_id, payload))


@mcp.tool()
async def update_contact(
    contact_id: ContactId,
    name: Annotated[str | None, Field(max_length=200, description="New name")] = None,
    email: Annotated[str | None, Field(max_length=254, description="New email address")] = None,
    phone: Annotated[str | None, Field(max_length=50, description="New phone number")] = None,
    linkedin: Annotated[
        str | None, Field(description="New LinkedIn profile URL (http or https)")
    ] = None,
    notes: Annotated[str | None, Field(max_length=2000, description="New notes")] = None,
    clear_fields: Annotated[
        list[ClearableContactField] | None,
        Field(description="Optional fields to empty, for example email or phone"),
    ] = None,
) -> dict[str, Any]:
    """Update some fields of a recruiter contact. Fields left out stay unchanged; use clear_fields to empty one."""
    changes: dict[str, Any] = {}
    if name is not None:
        changes["name"] = _validate(check_text, name, "name", 200, required=True, allow_control=False)
    changes.update(_contact_fields(email, phone, linkedin, notes))
    set_fields = set(changes)
    for field in clear_fields or []:
        if field in set_fields:
            raise ToolError(f"{field}: cannot be given a new value and listed in clear_fields")
        changes[field] = None
    if not changes:
        raise ToolError(
            "Nothing to update: give at least one field to change, or list fields in clear_fields."
        )
    return await _call(get_client().update_contact(contact_id, changes))


@mcp.tool()
async def delete_contact(
    contact_id: ContactId,
    confirm: Annotated[
        bool,
        Field(
            description=(
                "Must be true to delete. Without it the tool only shows which contact "
                "would be deleted."
            )
        ),
    ] = False,
) -> dict[str, Any]:
    """Delete a recruiter contact. Cannot be undone; requires confirm=true."""
    client = get_client()
    contact = await _call(client.get_contact(contact_id))
    label = f"{contact['name']} (contact id {contact_id})"
    if not confirm:
        return {
            "deleted": False,
            "contact": contact,
            "message": (
                f"Nothing was deleted. Call delete_contact again with confirm=true to "
                f"permanently delete {label}."
            ),
        }
    await _call(client.delete_contact(contact_id))
    return {"deleted": True, "contact": contact, "message": f"Deleted {label}."}


def main() -> None:
    try:
        Settings.from_env()
    except ConfigError as exc:
        print(f"internship-tracker-mcp: {exc}", file=sys.stderr)
        raise SystemExit(2)
    mcp.run()


if __name__ == "__main__":
    main()
