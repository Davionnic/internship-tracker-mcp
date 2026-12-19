"""Small async HTTP client for the internship application tracker API."""

from __future__ import annotations

from typing import Any

import httpx

from .config import Settings


class TrackerError(Exception):
    """An error while talking to the tracker, with a message safe to show to the client."""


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
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def request(self, method: str, path: str, **kwargs: Any) -> Any:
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

        if response.status_code >= 400:
            raise TrackerError(_describe_error(response))
        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise TrackerError(
                f"The tracker returned a non-JSON response (HTTP {response.status_code}). "
                "Check that TRACKER_BASE_URL points at the tracker API."
            ) from exc

    async def get_application(self, application_id: int) -> dict:
        return await self.request("GET", f"/applications/{application_id}")

    async def list_contacts(self, application_id: int) -> list[dict]:
        return await self.request("GET", f"/applications/{application_id}/contacts")

    async def create_application(self, payload: dict[str, Any]) -> dict:
        return await self.request("POST", "/applications", json=payload)

    async def update_application(self, application_id: int, changes: dict[str, Any]) -> dict:
        return await self.request("PATCH", f"/applications/{application_id}", json=changes)

    async def delete_application(self, application_id: int) -> None:
        await self.request("DELETE", f"/applications/{application_id}")

    async def list_due(self, days: int) -> dict:
        return await self.request("GET", "/applications/due", params={"days": days})

    async def create_contact(self, application_id: int, payload: dict[str, Any]) -> dict:
        return await self.request(
            "POST", f"/applications/{application_id}/contacts", json=payload
        )

    async def get_contact(self, contact_id: int) -> dict:
        return await self.request("GET", f"/contacts/{contact_id}")

    async def update_contact(self, contact_id: int, changes: dict[str, Any]) -> dict:
        return await self.request("PATCH", f"/contacts/{contact_id}", json=changes)

    async def delete_contact(self, contact_id: int) -> None:
        await self.request("DELETE", f"/contacts/{contact_id}")

    async def list_applications(self, params: dict[str, Any] | None = None) -> list[dict]:
        return await self.request("GET", "/applications", params=params or {})


def _describe_error(response: httpx.Response) -> str:
    detail: Any = None
    try:
        body = response.json()
        if isinstance(body, dict):
            detail = body.get("detail")
    except ValueError:
        pass

    if response.status_code == 404:
        return str(detail) if isinstance(detail, str) else "Not found in the tracker."
    if response.status_code == 422 and isinstance(detail, list):
        problems = []
        for err in detail:
            loc = ".".join(str(p) for p in err.get("loc", []) if p not in ("body", "query"))
            msg = err.get("msg", "invalid value")
            problems.append(f"{loc}: {msg}" if loc else msg)
        return "The tracker rejected the request: " + "; ".join(problems)
    if isinstance(detail, str):
        return f"The tracker returned HTTP {response.status_code}: {detail}"
    return f"The tracker returned HTTP {response.status_code}."
