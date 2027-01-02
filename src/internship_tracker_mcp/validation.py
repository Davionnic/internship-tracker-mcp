"""Checks for tool arguments that mirror the tracker API's own field rules.

Checking here means bad input is reported with a clear message before any
request is sent, instead of as a 422 from the tracker.
"""

from __future__ import annotations

import ipaddress
import re
from datetime import date
from urllib.parse import urlparse

from pydantic import HttpUrl, TypeAdapter, ValidationError

from .client import TrackerError

DATE_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+\Z")


class InputError(TrackerError):
    """A tool argument is invalid. Subclasses TrackerError so tools report it the same way."""


def check_text(
    value: str | None,
    field: str,
    max_length: int,
    *,
    required: bool = False,
    allow_control: bool = True,
    strip: bool = False,
) -> str | None:
    """Reject NUL characters, optional control characters, over-long text, and blank values."""
    if value is None:
        return None
    if "\x00" in value:
        raise InputError(f"{field}: NUL characters are not allowed")
    if (required or strip) and not value.strip():
        raise InputError(f"{field}: must not be blank")
    if not allow_control and any(ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F for c in value):
        raise InputError(f"{field}: control characters are not allowed")
    if required or strip:
        value = value.strip()
    if len(value) > max_length:
        raise InputError(f"{field}: must be at most {max_length} characters")
    return value


def check_date(value: str | None, field: str) -> str | None:
    """Accept only ISO dates written as YYYY-MM-DD."""
    if value is None:
        return None
    if not DATE_PATTERN.match(value):
        raise InputError(f"{field}: must be a date in YYYY-MM-DD format, got {value!r}")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise InputError(f"{field}: {value!r} is not a real calendar date") from exc
    return value


def check_url(value: str | None, field: str) -> str | None:
    """Accept only absolute http(s) URLs."""
    if value is None:
        return None
    if "\x00" in value:
        raise InputError(f"{field}: NUL characters are not allowed")
    try:
        parsed = urlparse(value)
        port = parsed.port
    except ValueError as exc:
        raise InputError(f"{field}: must be an http(s) URL, got {value!r}") from exc
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or (port is not None and not (1 <= port <= 65535))
        or any(c.isspace() or ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F for c in value)
    ):
        raise InputError(f"{field}: must be an http(s) URL, got {value!r}")
    if len(value) > 2083:
        raise InputError(f"{field}: URL is too long")
    try:
        ipaddress.IPv4Address(parsed.hostname)
    except ValueError:
        stripped_host = parsed.hostname.rstrip(".")
        if not stripped_host:
            raise InputError(f"{field}: must be an http(s) URL, got {value!r}")
        try:
            ipaddress.IPv4Address(stripped_host)
        except ValueError:
            if all(
                re.match(r"^(?:0[xX][0-9a-fA-F]+|[0-9]+)\Z", part)
                for part in stripped_host.split(".")
            ):
                raise InputError(f"{field}: must be an http(s) URL, got {value!r}")
        else:
            raise InputError(f"{field}: must be an http(s) URL, got {value!r}")
    try:
        TypeAdapter(HttpUrl).validate_python(value)
    except ValidationError as exc:
        raise InputError(f"{field}: must be an http(s) URL, got {value!r}") from exc
    return value


def check_email(value: str | None, field: str = "email") -> str | None:
    if value is None:
        return None
    check_text(value, field, 254)
    if any(ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F for c in value):
        raise InputError(f"{field}: must not contain control characters")
    if not EMAIL_PATTERN.match(value):
        raise InputError(f"{field}: must be an email address, got {value!r}")
    local, _, domain = value.partition("@")
    if len(local) > 64:
        raise InputError(f"{field}: email local part must be at most 64 characters")
    if not re.match(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+\Z", local):
        raise InputError(f"{field}: email local part contains invalid characters")
    if len(domain) > 253 or any(len(label) > 63 for label in domain.split(".")):
        raise InputError(
            f"{field}: email domain must be at most 253 characters with labels of at most 63 characters"
        )
    if not local or local.startswith(".") or local.endswith(".") or ".." in local:
        raise InputError(
            f"{field}: email local part must not start/end with a dot or have consecutive dots"
        )
    labels = domain.split(".")
    label_re = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
    if (
        not domain
        or domain.startswith(".")
        or domain.endswith(".")
        or ".." in domain
        or len(labels) < 2
        or not all(label_re.match(label) for label in labels)
    ):
        raise InputError(
            f"{field}: email domain must have valid ASCII labels without empty labels or leading/trailing hyphens"
        )
    if not labels[-1].isalpha() or len(labels[-1]) < 2:
        raise InputError(
            f"{field}: email top-level domain must be alphabetic and at least 2 characters"
        )
    return value
