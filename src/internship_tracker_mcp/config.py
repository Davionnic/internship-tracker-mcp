"""Server settings, read from environment variables."""

from __future__ import annotations

import ipaddress
import math
import os
import re
from dataclasses import dataclass
from urllib.parse import urlparse

from pydantic import HttpUrl, TypeAdapter, ValidationError

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_TIMEOUT_SECONDS = 10.0


class ConfigError(ValueError):
    """Raised when an environment variable has an invalid value."""


@dataclass(frozen=True)
class Settings:
    base_url: str = DEFAULT_BASE_URL
    api_key: str | None = None
    timeout: float = DEFAULT_TIMEOUT_SECONDS

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env

        base_url = env.get("TRACKER_BASE_URL", "").strip() or DEFAULT_BASE_URL
        if "\x00" in base_url:
            raise ConfigError(f"TRACKER_BASE_URL must not contain NUL bytes, got {base_url!r}")
        try:
            parsed = urlparse(base_url)
            port = parsed.port
        except ValueError as exc:
            raise ConfigError(
                f"TRACKER_BASE_URL must be an http(s) URL, got {base_url!r}"
            ) from exc
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or "?" in base_url
            or "#" in base_url
            or (port is not None and not (1 <= port <= 65535))
            or any(c.isspace() or ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F for c in base_url)
        ):
            raise ConfigError(
                f"TRACKER_BASE_URL must be an http(s) URL, got {base_url!r}"
            )
        try:
            ipaddress.IPv4Address(parsed.hostname)
        except ValueError:
            stripped_host = parsed.hostname.rstrip(".")
            if not stripped_host:
                raise ConfigError(
                    f"TRACKER_BASE_URL must be an http(s) URL, got {base_url!r}"
                )
            try:
                ipaddress.IPv4Address(stripped_host)
            except ValueError:
                if all(
                    re.match(r"^(?:0[xX][0-9a-fA-F]+|[0-9]+)\Z", part)
                    for part in stripped_host.split(".")
                ):
                    raise ConfigError(
                        f"TRACKER_BASE_URL must be an http(s) URL, got {base_url!r}"
                    )
            else:
                raise ConfigError(
                    f"TRACKER_BASE_URL must be an http(s) URL, got {base_url!r}"
                )
        try:
            TypeAdapter(HttpUrl).validate_python(base_url)
        except ValidationError as exc:
            raise ConfigError(
                f"TRACKER_BASE_URL must be an http(s) URL, got {base_url!r}"
            ) from exc
        base_url = base_url.rstrip("/")

        api_key = env.get("TRACKER_API_KEY", "").strip() or None
        if api_key is not None and any(not (0x21 <= ord(c) <= 0x7E) for c in api_key):
            raise ConfigError(
                "TRACKER_API_KEY must contain only printable ASCII characters without whitespace"
            )

        raw_timeout = env.get("TRACKER_TIMEOUT", "").strip()
        timeout = DEFAULT_TIMEOUT_SECONDS
        if raw_timeout:
            try:
                timeout = float(raw_timeout)
            except ValueError as exc:
                raise ConfigError(
                    f"TRACKER_TIMEOUT must be a number of seconds, got {raw_timeout!r}"
                ) from exc
            if not math.isfinite(timeout) or timeout <= 0:
                raise ConfigError("TRACKER_TIMEOUT must be a finite number greater than 0")

        return cls(base_url=base_url, api_key=api_key, timeout=timeout)
