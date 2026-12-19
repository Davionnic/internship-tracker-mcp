import json

import httpx
import pytest

from internship_tracker_mcp import server
from internship_tracker_mcp.client import TrackerClient
from internship_tracker_mcp.config import Settings

BASE_URL = "http://tracker.test"


def make_app(id, company="Acme", role="Backend Intern", status="applied", **extra):
    row = {
        "id": id,
        "company": company,
        "role": role,
        "link": None,
        "date_applied": None,
        "status": status,
        "notes": None,
        "deadline": None,
        "follow_up_date": None,
        "created_at": "2026-12-01 08:00:00",
        "updated_at": "2026-12-01 08:00:00",
    }
    row.update(extra)
    return row


class FakeTracker:
    """In-memory stand-in for the tracker API, served through httpx.MockTransport."""

    def __init__(self, applications=None):
        self.applications = list(applications or [])
        self.requests: list[httpx.Request] = []
        self.down = False
        self.contacts: dict[int, list[dict]] = {}
        # When set, every write request gets this (status, body) response instead.
        self.reject_writes: tuple[int, dict] | None = None
        self.due: dict = {"today": "2026-12-19", "days": 7, "overdue": [], "due_soon": []}

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.down:
            raise httpx.ConnectError("connection refused", request=request)
        if self.reject_writes and request.method != "GET":
            status, body = self.reject_writes
            return httpx.Response(status, json=body)
        if request.method == "GET" and request.url.path == "/applications/due":
            self.due_days_requested = int(request.url.params.get("days", 7))
            return httpx.Response(200, json=self.due)
        if request.method == "GET" and request.url.path == "/applications":
            rows = self.applications
            status = request.url.params.get("status")
            if status:
                rows = [a for a in rows if a["status"] == status]
            q = request.url.params.get("q")
            if q:
                q = q.lower()
                rows = [
                    a for a in rows
                    if q in a["company"].lower() or q in a["role"].lower()
                    or q in (a["notes"] or "").lower()
                ]
            return httpx.Response(200, json=rows)
        if request.method == "POST" and request.url.path == "/applications":
            body = json.loads(request.content)
            new_id = max((a["id"] for a in self.applications), default=0) + 1
            row = make_app(new_id, body.pop("company"), body.pop("role"), body.pop("status", "applied"))
            row.update(body)
            self.applications.append(row)
            return httpx.Response(201, json=row)
        parts = request.url.path.strip("/").split("/")
        if parts[0] == "applications" and len(parts) >= 2 and parts[1].isdigit() and (request.method == "GET" or (request.method == "POST" and len(parts) == 3 and parts[2] == "contacts")):
            app_id = int(parts[1])
            if not any(a["id"] == app_id for a in self.applications):
                return httpx.Response(404, json={"detail": "Application not found"})
            if request.method == "GET" and len(parts) == 2:
                return httpx.Response(200, json=next(a for a in self.applications if a["id"] == app_id))
            if len(parts) == 3 and parts[2] == "contacts":
                if request.method == "GET":
                    return httpx.Response(200, json=self.contacts.get(app_id, []))
                if request.method == "POST":
                    body = json.loads(request.content)
                    new_id = max((c["id"] for rows in self.contacts.values() for c in rows), default=0) + 1
                    contact = {
                        "id": new_id,
                        "application_id": app_id,
                        "name": body["name"],
                        "email": None,
                        "phone": None,
                        "linkedin": None,
                        "notes": None,
                        "created_at": "2026-12-01 08:00:00",
                        "updated_at": "2026-12-01 08:00:00",
                    }
                    contact.update(body)
                    self.contacts.setdefault(app_id, []).append(contact)
                    return httpx.Response(201, json=contact)
        if request.method == "PATCH" and parts[0] == "applications" and len(parts) == 2 and parts[1].isdigit():
            app_id = int(parts[1])
            row = next((a for a in self.applications if a["id"] == app_id), None)
            if row is None:
                return httpx.Response(404, json={"detail": "Application not found"})
            row.update(json.loads(request.content))
            row["updated_at"] = "2026-12-19 09:00:00"
            return httpx.Response(200, json=row)
        if request.method == "DELETE" and parts[0] == "applications" and len(parts) == 2 and parts[1].isdigit():
            app_id = int(parts[1])
            if not any(a["id"] == app_id for a in self.applications):
                return httpx.Response(404, json={"detail": "Application not found"})
            self.applications = [a for a in self.applications if a["id"] != app_id]
            self.contacts.pop(app_id, None)
            return httpx.Response(204)
        if parts[0] == "contacts" and len(parts) == 2 and parts[1].isdigit():
            contact_id = int(parts[1])
            found = next(
                (c for rows in self.contacts.values() for c in rows if c["id"] == contact_id), None
            )
            if found is None:
                return httpx.Response(404, json={"detail": "Contact not found"})
            if request.method == "GET":
                return httpx.Response(200, json=found)
            if request.method == "PATCH":
                found.update(json.loads(request.content))
                return httpx.Response(200, json=found)
            if request.method == "DELETE":
                rows = self.contacts[found["application_id"]]
                rows.remove(found)
                return httpx.Response(204)
        return httpx.Response(404, json={"detail": "Not Found"})


@pytest.fixture()
def tracker():
    return FakeTracker([make_app(1), make_app(2, "Globex", "Data Intern", "interview")])


@pytest.fixture()
def client(tracker):
    c = TrackerClient(Settings(base_url=BASE_URL), transport=httpx.MockTransport(tracker.handler))
    server.set_client(c)
    yield c
    server.set_client(None)


async def call(tool_name, **args):
    return await server.mcp.call_tool(tool_name, args)


def result_data(result):
    """Return the structured result of a tool call as a dict."""
    data = result.structured_content
    if data is None:
        import json
        data = json.loads(result.content[0].text)
    return data


def due_item(application_id, company, kind, day, days_left, status="applied"):
    return {
        "application_id": application_id,
        "company": company,
        "role": "Intern",
        "status": status,
        "kind": kind,
        "date": day,
        "days_left": days_left,
    }
