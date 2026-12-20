from __future__ import annotations

import os
from collections.abc import Mapping
from urllib.parse import urlsplit

OFFICIAL_API_ORIGIN = "https://fuyao.aicubes.cn"
OFFICIAL_API_HOST = "fuyao.aicubes.cn"
CUSTOM_ORIGIN_OPT_IN_ENV = "MARKETDB_ALLOW_CUSTOM_ORIGIN"

_TRUTHY_VALUES = frozenset({"1", "true", "yes", "on"})


class UntrustedEndpointError(ValueError):
    """Raised when an API endpoint URL or redirect violates origin/transport safety rules."""


def custom_origin_allowed(env: Mapping[str, str] | None = None) -> bool:
    """Return True only when the process environment explicitly opts in to custom origins."""
    resolved_env = env if env is not None else os.environ
    raw = resolved_env.get(CUSTOM_ORIGIN_OPT_IN_ENV, "")
    return raw.strip().lower() in _TRUTHY_VALUES


def _has_control_or_whitespace(value: str) -> bool:
    return any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _parse_https_url(url: str, *, label: str) -> tuple[str, str, int | None, str, str, str]:
    if not isinstance(url, str):
        raise UntrustedEndpointError(f"{label} must be a non-empty HTTPS URL.")
    normalized = url.strip()
    if not normalized or _has_control_or_whitespace(normalized) or "\\" in normalized:
        raise UntrustedEndpointError(f"{label} contains empty or invalid characters")

    try:
        parts = urlsplit(normalized)
        port = parts.port
    except ValueError:
        raise UntrustedEndpointError(f"{label} has an invalid host or port.") from None
    scheme = parts.scheme.lower()
    if scheme != "https":
        raise UntrustedEndpointError(
            f"{label} must use https://."
        )
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise UntrustedEndpointError(
            f"{label} must not contain userinfo credentials"
        )

    hostname = parts.hostname
    if not hostname or hostname.endswith("."):
        raise UntrustedEndpointError(f"{label} must specify a valid hostname")

    return normalized, hostname.lower(), port, parts.path, parts.query, parts.fragment


def is_official_origin(url: str) -> bool:
    """Return True iff *url* targets the exact official HTTPS origin."""
    try:
        _, hostname, port, _, query, fragment = _parse_https_url(url, label="endpoint")
    except UntrustedEndpointError:
        return False
    if query or fragment:
        return False
    return hostname == OFFICIAL_API_HOST and (port is None or port == 443)


def validate_endpoint_url(
    url: str,
    *,
    label: str = "endpoint",
    allow_custom_origin: bool = False,
    allow_path: bool = False,
) -> str:
    """Validate an API base/endpoint URL before attaching credentials.

    By default only the exact official origin ``https://fuyao.aicubes.cn`` (port 443)
    is accepted. Custom HTTPS origins require explicit opt-in via
    ``allow_custom_origin=True``.
    """
    normalized, hostname, port, path, query, fragment = _parse_https_url(url, label=label)
    if query or fragment:
        raise UntrustedEndpointError(
            f"{label} must not include query parameters or fragments"
        )
    if not allow_path and path not in ("", "/"):
        raise UntrustedEndpointError(
            f"{label} must be an origin without a path component"
        )
    if allow_path and ".." in path.split("/"):
        raise UntrustedEndpointError(
            f"{label} must not contain '..' path segments"
        )

    if not allow_custom_origin:
        if hostname != OFFICIAL_API_HOST or (port is not None and port != 443):
            raise UntrustedEndpointError(
                f"{label} origin is not trusted. "
                f"Only {OFFICIAL_API_ORIGIN} is allowed by default; "
                f"set {CUSTOM_ORIGIN_OPT_IN_ENV}=1 in the process environment "
                "for an explicit custom HTTPS test endpoint."
            )

    return normalized.rstrip("/")


def validate_presigned_download_url(url: str) -> str:
    """Validate an unauthenticated presigned download URL (HTTPS, no userinfo)."""
    normalized, _, _, _, _, fragment = _parse_https_url(url, label="presigned_url")
    if fragment:
        raise UntrustedEndpointError(
            "presigned_url must not contain a fragment"
        )
    return normalized
