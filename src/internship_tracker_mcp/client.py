"""Small async HTTP client for the internship application tracker API."""

from __future__ import annotations

from typing import Any

import httpx

from .config import Settings


class TrackerError(Exception):
    """An error while talking to the tracker, with a message safe to show to the client."""


class StatsUnavailable(TrackerError):
    """An older tracker does not implement the summary endpoint."""


def _stats_unavailable(response: httpx.Response) -> bool:
    """Recognize missing routes, not application-level validation failures."""
    try:
        body = response.json()
    except ValueError:
        return False
    if not isinstance(body, dict):
        return False
    detail = body.get("detail")
    if response.status_code == 404:
        return detail == "Not Found"
    # Older FastAPI routers can match /stats to /applications/{application_id}.
    return (
        response.status_code == 422
        and isinstance(detail, list)
        and len(detail) == 1
        and isinstance(detail[0], dict)
        and detail[0].get("loc") == ["path", "application_id"]
        and detail[0].get("type") in ("int_parsing", "type_error.integer")
        and detail[0].get("input", "stats") == "stats"
    )


class TrackerClient:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        headers = {"Accept": "application/json"}
        if settings.api_key:
            headers["Authorization"] = f"Bearer {settings.api_key}"
        self._settings = settings
        self._http = httpx.AsyncClient(
            base_url=settings.base_url,
            headers=headers,
            timeout=settings.timeout,
            follow_redirects=False,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def request(
        self, method: str, path: str, *, missing_route_message: str | None = None, **kwargs: Any
    ) -> Any:
        try:
            response = await self._http.request(method, path, **kwargs)
        except httpx.TimeoutException as exc:
            raise TrackerError(
                f"The tracker at {self._settings.base_url} did not respond within "
                f"{self._settings.timeout:g} seconds."
            ) from exc
        except httpx.ConnectError as exc:
            raise TrackerError(
                f"Could not connect to the tracker at {self._settings.base_url}. "
                "Is it running, and is TRACKER_BASE_URL correct?"
            ) from exc
        except httpx.HTTPError as exc:
            raise TrackerError(
                f"Request to the tracker at {self._settings.base_url} failed: "
                f"{type(exc).__name__}."
            ) from exc

        if 300 <= response.status_code < 400:
            raise TrackerError(
                f"The tracker redirected the request (HTTP {response.status_code}). "
                "Check that TRACKER_BASE_URL points at the tracker API and not at a login page."
            )
        if (
            response.status_code in (404, 422)
            and method == "GET"
            and path == "/applications/stats"
            and _stats_unavailable(response)
        ):
            raise StatsUnavailable("The tracker does not implement /applications/stats.")
        if response.status_code == 404 and missing_route_message is not None:
            try:
                body = response.json()
            except ValueError:
                body = None
            if isinstance(body, dict) and body.get("detail") == "Not Found":
                raise TrackerError(missing_route_message)
        if response.status_code >= 400:
            raise TrackerError(_describe_error(response))
        if response.status_code == 204:
            return None
        if not response.content:
            raise TrackerError(
                f"The tracker returned an empty response (HTTP {response.status_code}). "
                "Check that TRACKER_BASE_URL points at the tracker API."
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise TrackerError(
                f"The tracker returned a non-JSON response (HTTP {response.status_code}). "
                "Check that TRACKER_BASE_URL points at the tracker API."
            ) from exc
        if data is None:
            raise TrackerError(
                f"The tracker returned an empty JSON response (HTTP {response.status_code}). "
                "Check that TRACKER_BASE_URL points at the tracker API."
            )
        return data

    async def _object(
        self, method: str, path: str, keys: tuple[str, ...] = (), **kwargs: Any
    ) -> dict:
        data = await self.request(method, path, **kwargs)
        if not isinstance(data, dict):
            raise TrackerError(_unexpected_shape(path, "an object", data))
        missing = [key for key in keys if key not in data]
        if missing:
            raise TrackerError(
                f"The tracker returned unexpected JSON for {path}: missing {', '.join(missing)}. "
                "Check that TRACKER_BASE_URL points at the tracker API."
            )
        return data

    async def _list(self, method: str, path: str, **kwargs: Any) -> list[dict]:
        data = await self.request(method, path, **kwargs)
        if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
            raise TrackerError(_unexpected_shape(path, "a list of records", data))
        return data

    async def get_application(self, application_id: int) -> dict:
        return await self._object(
            "GET", f"/applications/{application_id}", keys=("id", "company", "role")
        )

    async def get_application_history(self, application_id: int) -> list[dict]:
        return await self._list(
            "GET", f"/applications/{application_id}/history",
            missing_route_message=(
                "The tracker does not provide application status history at this endpoint. "
                "Update the tracker backend or check TRACKER_BASE_URL. "
                "No status history can be inferred from the current application status."
            ),
        )

    async def list_contacts(self, application_id: int) -> list[dict]:
        return await self._list("GET", f"/applications/{application_id}/contacts")

    async def create_application(self, payload: dict[str, Any]) -> dict:
        return await self._object("POST", "/applications", keys=("id",), json=payload)

    async def update_application(self, application_id: int, changes: dict[str, Any]) -> dict:
        return await self._object(
            "PATCH", f"/applications/{application_id}", keys=("id",), json=changes
        )

    async def delete_application(self, application_id: int) -> None:
        await self.request("DELETE", f"/applications/{application_id}")

    async def application_stats(self) -> dict:
        return await self._object("GET", "/applications/stats")

    async def list_due(self, days: int) -> dict:
        return await self._object(
            "GET", "/applications/due", keys=("overdue", "due_soon"), params={"days": days}
        )

    async def create_contact(self, application_id: int, payload: dict[str, Any]) -> dict:
        return await self._object(
            "POST", f"/applications/{application_id}/contacts", keys=("id",), json=payload
        )

    async def get_contact(self, contact_id: int) -> dict:
        return await self._object("GET", f"/contacts/{contact_id}", keys=("name",))

    async def update_contact(self, contact_id: int, changes: dict[str, Any]) -> dict:
        return await self._object("PATCH", f"/contacts/{contact_id}", keys=("id",), json=changes)

    async def delete_contact(self, contact_id: int) -> None:
        await self.request("DELETE", f"/contacts/{contact_id}")

    async def list_applications(self, params: dict[str, Any] | None = None) -> list[dict]:
        return await self._list("GET", "/applications", params=params or {})


def _unexpected_shape(path: str, expected: str, data: Any) -> str:
    return (
        f"The tracker returned unexpected JSON for {path}: expected {expected}, "
        f"got {type(data).__name__}. Check that TRACKER_BASE_URL points at the tracker API."
    )


def _describe_error(response: httpx.Response) -> str:
    detail: Any = None
    try:
        body = response.json()
        if isinstance(body, dict):
            detail = body.get("detail")
    except ValueError:
        pass

    if response.status_code == 404:
        return detail.strip() if isinstance(detail, str) and detail.strip() else "Not found in the tracker."
    if response.status_code == 422 and isinstance(detail, list):
        problems = []
        for err in detail:
            if not isinstance(err, dict):
                if err is not None:
                    text = str(err).strip()
                    if text:
                        problems.append(text)
                continue
            raw_loc = err.get("loc")
            loc = (
                ".".join(
                    str(p).strip()
                    for p in raw_loc
                    if p is not None and p not in ("body", "query") and str(p).strip()
                )
                if isinstance(raw_loc, list)
                else ""
            )
            raw_msg = err.get("msg")
            msg = str(raw_msg).strip() if raw_msg is not None and str(raw_msg).strip() else "invalid value"
            problems.append(f"{loc}: {msg}" if loc else msg)
        if not problems:
            return "The tracker rejected the request."
        return "The tracker rejected the request: " + "; ".join(problems)
    if isinstance(detail, str) and detail.strip():
        return f"The tracker returned HTTP {response.status_code}: {detail.strip()}"
    return f"The tracker returned HTTP {response.status_code}."
