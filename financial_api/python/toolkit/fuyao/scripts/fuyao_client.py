"""PulseN 使用的同花顺公开 REST 客户端。

只保留标的检索、A 股快照、A 股日线、指数快照、指数日线、涨停统计和跌停池。
请求约定：GET https://fuyao.aicubes.cn，Header 为 X-api-key，HTTP 200 且 code == 0。
"""

from __future__ import annotations

import os
import re
import sys
import time
from datetime import date as Date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Literal

import requests

BASE_URL = "https://fuyao.aicubes.cn"
TEN_YEARS_MS = int(10 * 365.25 * 86400 * 1000)
RETRY_CODES = {4001, 5001, 5002, 5003}
MAX_RETRIES = 3
RETRY_BASE_SECONDS = 1.0
DEFAULT_TIMEOUT_SECONDS = 30
_SHANGHAI = timezone(timedelta(hours=8))

_ASSET_TYPES = {"a-share", "a-share-index"}


class FuyaoApiError(RuntimeError):
    """Raised when the Fuyao API returns a non-zero business code."""

    def __init__(self, code: int, message: str, request_id: str | None = None):
        super().__init__(f"[fuyao code={code}] {message} (request_id={request_id})")
        self.code = code
        self.message = message
        self.request_id = request_id


_session_obj: requests.Session | None = None


def _session() -> requests.Session:
    global _session_obj
    if _session_obj is None:
        _session_obj = requests.Session()
    return _session_obj


def _credential_file_path() -> Path:
    home = Path.home()
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", "") or (home / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = home / "Library" / "Application Support"
    else:
        config_root = os.environ.get("XDG_CONFIG_HOME", "").strip()
        base = Path(config_root).expanduser() if config_root else home / ".config"
    return base / "hithink-finance" / "credentials.env"


def _read_key_file(path: Path) -> str:
    if not path.exists():
        return ""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        if name.strip() == "HITHINK_FINANCE_API_KEY":
            return value.strip().strip('"').strip("'")
    return ""


def resolve_api_key() -> str:
    key = os.environ.get("HITHINK_FINANCE_API_KEY", "").strip()
    if key:
        return key
    root_env = Path(__file__).resolve().parents[5] / ".env"
    key = _read_key_file(root_env)
    if key:
        return key
    return _read_key_file(_credential_file_path())


def _token() -> str:
    key = resolve_api_key()
    if not key:
        raise RuntimeError(
            "HITHINK_FINANCE_API_KEY or the user credential file is required. "
            "Create an API key at https://fuyao.aicubes.cn/admin/."
        )
    return key


def _response_envelope(response: requests.Response) -> dict[str, Any]:
    if getattr(response, "status_code", None) == 429:
        try:
            body = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict) and body.get("code") == 4001 and isinstance(body.get("message"), str):
            return body
    response.raise_for_status()
    payload = response.json()
    return payload if isinstance(payload, dict) else {}


def _daily_limit_reached(body: dict[str, Any]) -> bool:
    message = body.get("message")
    return (
        body.get("code") == 4001
        and isinstance(message, str)
        and message.partition(";")[0] == "User quota exceeded: daily_limited"
    )


def _get(path: str, params: dict[str, Any]) -> Any:
    url = f"{BASE_URL}{path}"
    clean_params = {key: value for key, value in params.items() if value is not None}
    headers = {"X-api-key": _token()}
    last_exc: Exception | None = None
    for attempt in range(MAX_RETRIES):
        try:
            response = _session().get(
                url,
                params=clean_params,
                headers=headers,
                timeout=DEFAULT_TIMEOUT_SECONDS,
                allow_redirects=False,
            )
            status_code = getattr(response, "status_code", None)
            if isinstance(status_code, int) and 300 <= status_code < 400:
                raise RuntimeError(f"Refusing redirect ({status_code}) on authenticated Fuyao API request")
            payload = _response_envelope(response)
        except (requests.ConnectionError, requests.Timeout) as exc:
            last_exc = exc
            time.sleep(RETRY_BASE_SECONDS * (2**attempt))
            continue
        code = payload.get("code", -1)
        data = payload.get("data")
        if code == 0:
            return {} if data is None else data
        if code in RETRY_CODES and attempt < MAX_RETRIES - 1 and not _daily_limit_reached(payload):
            time.sleep(RETRY_BASE_SECONDS * (2**attempt))
            continue
        raise FuyaoApiError(
            code=code,
            message=str(payload.get("message") or ""),
            request_id=payload.get("request_id"),
        )
    if last_exc:
        raise last_exc
    raise RuntimeError("unreachable")


def _validate_thscode(thscode: str) -> None:
    if not isinstance(thscode, str) or "." not in thscode:
        raise ValueError(f"thscode must include exchange suffix (e.g. '600519.SH'); got {thscode!r}")
    if "," in thscode:
        raise ValueError("single-thscode endpoint does not accept comma-separated input")


def _validate_adjust(adjust: str) -> None:
    if adjust not in ("none", "forward", "backward"):
        raise ValueError(f"adjust must be one of none/forward/backward; got {adjust!r}")


def _normalize_asset_type(asset_type: str | Iterable[str] | None) -> str | None:
    if asset_type is None:
        return None
    raw = asset_type.split(",") if isinstance(asset_type, str) else list(asset_type)
    normalized: list[str] = []
    for value in raw:
        token = value.strip().lower() if isinstance(value, str) else ""
        if not token or token not in _ASSET_TYPES:
            raise ValueError(f"asset_type contains unsupported value: {value!r}")
        if token not in normalized:
            normalized.append(token)
    return ",".join(normalized)


def _calendar_year_limit_ms(start_ms: int, years: int) -> int:
    start = datetime.fromtimestamp(start_ms / 1000, tz=_SHANGHAI)
    try:
        end = start.replace(year=start.year + years)
    except ValueError:
        end = start.replace(year=start.year + years, day=28)
    return int(end.timestamp() * 1000)


def _recent_index_lower_bound_ms() -> int:
    today = datetime.now(_SHANGHAI).replace(hour=0, minute=0, second=0, microsecond=0)
    return _calendar_year_limit_ms(int(today.timestamp() * 1000), -5)


def _parse_iso_date(value: str, field_name: str) -> Date:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(f"{field_name} must use YYYY-MM-DD format")
    try:
        return Date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid calendar date") from exc


def tickers_search(
    q: str,
    *,
    exchange: Literal["SH", "SZ", "BJ"] | None = None,
    asset_type: str | Iterable[str] | None = None,
    limit: int = 10,
) -> list[dict]:
    if not q:
        raise ValueError("q is required")
    if limit < 1 or limit > 50:
        raise ValueError("limit must be in [1, 50]")
    data = _get(
        "/api/meta/tickers/search",
        {
            "q": q,
            "exchange": exchange,
            "asset_type": _normalize_asset_type(asset_type),
            "limit": limit,
        },
    )
    return data.get("item", []) if isinstance(data, dict) else []


def prices_snapshot(thscodes: Iterable[str]) -> list[dict]:
    codes = list(thscodes)
    if not codes:
        raise ValueError("prices_snapshot requires non-empty thscodes")
    data = _get("/api/a-share/prices/snapshot", {"thscodes": ",".join(codes)})
    return data.get("item", []) if isinstance(data, dict) else []


def prices_historical(
    thscode: str,
    start_ms: int,
    end_ms: int,
    *,
    interval: Literal["1d"] = "1d",
    adjust: Literal["none", "forward", "backward"] = "forward",
) -> list[dict]:
    _validate_thscode(thscode)
    _validate_adjust(adjust)
    if interval != "1d":
        raise ValueError("interval: only '1d' is supported currently")
    if not isinstance(start_ms, int) or not isinstance(end_ms, int):
        raise ValueError("start_ms / end_ms must be int milliseconds")
    if end_ms < start_ms:
        raise ValueError("end_ms must be >= start_ms")

    slices: list[tuple[int, int]] = []
    cur_start = start_ms
    while cur_start < end_ms:
        cur_end = min(cur_start + TEN_YEARS_MS, end_ms)
        slices.append((cur_start, cur_end))
        cur_start = cur_end + 1

    bars: list[dict] = []
    seen: set[int] = set()
    for start, end in slices:
        data = _get(
            "/api/a-share/prices/historical",
            {
                "thscode": thscode,
                "interval": interval,
                "start": start,
                "end": end,
                "adjust": adjust,
            },
        )
        items = data.get("item", []) if isinstance(data, dict) else []
        for bar in items:
            date_ms = bar.get("date_ms")
            if date_ms in seen:
                continue
            seen.add(date_ms)
            bars.append(bar)
    bars.sort(key=lambda bar: bar.get("date_ms", 0))
    return bars


def index_prices_snapshot(thscodes: Iterable[str]) -> list[dict]:
    codes = list(thscodes) if thscodes is not None else []
    if not codes:
        raise ValueError("index_prices_snapshot requires non-empty thscodes")
    data = _get("/api/a-share-index/prices/snapshot", {"thscodes": ",".join(codes)})
    return data.get("item", []) if isinstance(data, dict) else []


def index_prices_historical(
    thscode: str,
    start_ms: int,
    end_ms: int,
    *,
    interval: Literal["1d"] = "1d",
) -> list[dict]:
    _validate_thscode(thscode)
    if interval != "1d":
        raise ValueError(f"index interval must be 1d; got {interval!r}")
    if type(start_ms) is not int or type(end_ms) is not int or start_ms < 0 or end_ms < start_ms:
        raise ValueError("start_ms / end_ms must be nonnegative integer milliseconds with end_ms >= start_ms")
    if start_ms < _recent_index_lower_bound_ms():
        raise ValueError("index history is available for the recent five calendar years")
    data = _get(
        "/api/a-share-index/prices/historical",
        {"thscode": thscode, "interval": interval, "start": start_ms, "end": end_ms},
    )
    seen: set[int] = set()
    bars: list[dict] = []
    items = data.get("item", []) if isinstance(data, dict) else []
    for bar in items:
        date_ms = bar.get("date_ms")
        if date_ms not in seen:
            seen.add(date_ms)
            bars.append(bar)
    bars.sort(key=lambda bar: bar.get("date_ms", 0))
    return bars


def special_data_limit_up_statistics(date: str | None = None) -> dict[str, Any]:
    if date is not None:
        _parse_iso_date(date, "date")
    data = _get("/api/a-share/special-data/limit-up-statistics", {"date": date})
    return data if isinstance(data, dict) else {}


def special_data_limit_down_pool(
    *,
    date_ms: int | None = None,
    page: int = 1,
    size: int = 50,
    sort_field: str = "last_limit_time",
    sort_dir: Literal["asc", "desc"] = "desc",
) -> dict[str, Any]:
    if page < 1:
        raise ValueError("page must be >= 1")
    if not 1 <= size <= 200:
        raise ValueError("size must be in [1, 200]")
    allowed = (
        "last_limit_time",
        "first_limit_time",
        "last_price",
        "price_change_ratio_pct",
        "turnover_ratio_pct",
    )
    if sort_field not in allowed:
        raise ValueError(f"sort_field must be one of {allowed}")
    if sort_dir not in ("asc", "desc"):
        raise ValueError("sort_dir must be asc or desc")
    data = _get(
        "/api/a-share/special-data/limit-down-pool",
        {
            "date_ms": date_ms,
            "page": page,
            "size": size,
            "sort_field": sort_field,
            "sort_dir": sort_dir,
        },
    )
    return data if isinstance(data, dict) else {}


__all__ = [
    "FuyaoApiError",
    "tickers_search",
    "prices_snapshot",
    "prices_historical",
    "index_prices_snapshot",
    "index_prices_historical",
    "special_data_limit_up_statistics",
    "special_data_limit_down_pool",
]
