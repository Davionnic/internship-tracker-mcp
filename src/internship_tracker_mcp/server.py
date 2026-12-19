"""MCP server exposing the internship application tracker as tools."""

from __future__ import annotations

import sys
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from . import __version__
from .client import TrackerClient, TrackerError
from .config import ConfigError, Settings
from .validation import check_date, check_text, check_url

STATUSES = ("applied", "assessment", "interview", "offer", "rejected", "withdrawn")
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
        _client = TrackerClient(Settings.from_env())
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
    applications = await _call(get_client().list_applications(params))
    total = len(applications)
    if limit is not None:
        applications = applications[:limit]
    return {"total_matching": total, "returned": len(applications), "applications": applications}


ApplicationId = Annotated[int, Field(ge=1, description="Id of the application")]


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


DateText = Annotated[
    str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$", description="Date in YYYY-MM-DD format")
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
        "company": _validate(check_text, company, "company", 200, required=True),
        "role": _validate(check_text, role, "role", 200, required=True),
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


def main() -> None:
    try:
        Settings.from_env()
    except ConfigError as exc:
        print(f"internship-tracker-mcp: {exc}", file=sys.stderr)
        raise SystemExit(2)
    mcp.run()


if __name__ == "__main__":
    main()
