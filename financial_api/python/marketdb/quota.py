"""Account quota semantics shared by both REST clients."""

from typing import Any

import requests


def response_envelope(response: requests.Response) -> dict[str, Any]:
    """Keep gateway errors on the HTTP path and expose quota errors to the caller."""
    if getattr(response, "status_code", None) == 429:
        try:
            body = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict) and body.get("code") == 4001 and isinstance(body.get("message"), str):
            return body
    response.raise_for_status()
    return response.json()


def daily_limit_reached(body: dict[str, Any]) -> bool:
    """The marker precedes the optional localized hint in both 200 and 429 responses."""
    message = body.get("message")
    return (
        body.get("code") == 4001
        and isinstance(message, str)
        and message.partition(";")[0] == "User quota exceeded: daily_limited"
    )
