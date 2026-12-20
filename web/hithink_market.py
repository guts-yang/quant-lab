"""同花顺公开 REST API 的 A 股检索与日线拉取封装，附带本地 Parquet 缓存。

严格沿用上游契约（GET https://fuyao.aicubes.cn，Header X-api-key，HTTP 200 且 code == 0），
不修改 financial_api/ 目录内的任何源码或调用方式。
"""

from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests

BASE_URL = "https://fuyao.aicubes.cn"
ROOT = Path(__file__).resolve().parent.parent
CACHE_ROOT = ROOT / "data" / "cache" / "hithink_daily"
SHANGHAI = ZoneInfo("Asia/Shanghai")

PRESET_STOCKS: tuple[tuple[str, str], ...] = (
    ("600519.SH", "贵州茅台"),
    ("000001.SZ", "平安银行"),
    ("300750.SZ", "宁德时代"),
    ("601318.SH", "中国平安"),
    ("002594.SZ", "比亚迪"),
)

WINDOW_OPTIONS: dict[str, int] = {
    "近 6 个月": 180,
    "近 1 年": 365,
    "近 2 年": 730,
    "近 3 年": 1095,
}

ADJUST_LABELS: dict[str, str] = {
    "forward": "前复权",
    "none": "不复权",
    "backward": "后复权",
}

DAILY_COLUMNS = ["ts_code", "trade_date", "open", "high", "low", "close", "volume", "turnover"]


class HithinkApiError(RuntimeError):
    """同花顺公开 API 调用失败或缺少凭据。"""


@dataclass(frozen=True)
class DailyBarsResult:
    thscode: str
    adjust: str
    window_days: int
    bars: pd.DataFrame
    data_timestamp_ms: int | None
    from_cache: bool
    fetched_at: str

    @property
    def data_time_label(self) -> str:
        if self.data_timestamp_ms is None:
            if not self.bars.empty:
                latest = pd.to_datetime(self.bars["trade_date"]).max()
                return latest.strftime("%Y-%m-%d")
            return "未知"
        moment = datetime.fromtimestamp(self.data_timestamp_ms / 1000, SHANGHAI)
        return moment.strftime("%Y-%m-%d %H:%M:%S CST")


def _credential_file_path() -> Path:
    home = Path.home()
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", "") or (home / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = home / "Library" / "Application Support"
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
        base = Path(xdg).expanduser() if xdg else home / ".config"
    return base / "hithink-finance" / "credentials.env"


def _read_key_from_env_file(path: Path) -> str:
    if not path.exists() or not path.is_file():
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


def load_api_key() -> str:
    """按环境变量 -> 仓库根 .env -> 用户凭据文件顺序读取 Key。"""
    key = os.environ.get("HITHINK_FINANCE_API_KEY", "").strip()
    if key:
        return key
    key = _read_key_from_env_file(ROOT / ".env")
    if key:
        return key
    return _read_key_from_env_file(_credential_file_path())


def has_api_key() -> bool:
    return bool(load_api_key())


def _request_json(path: str, params: dict[str, object], *, timeout: int = 30) -> dict[str, object]:
    key = load_api_key()
    if not key:
        raise HithinkApiError(
            "未检测到 HITHINK_FINANCE_API_KEY。请将其写入仓库根目录 .env 或设置为环境变量后重试。"
        )
    try:
        response = requests.get(
            f"{BASE_URL}{path}",
            params=params,
            headers={"X-api-key": key},
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise HithinkApiError(f"请求同花顺接口失败（{type(exc).__name__}）") from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise HithinkApiError(f"接口返回非 JSON（HTTP {response.status_code}）") from exc

    if not isinstance(payload, dict):
        raise HithinkApiError(f"接口返回结构异常（HTTP {response.status_code}）")

    code = payload.get("code")
    if response.status_code != 200 or code != 0:
        message = str(payload.get("message") or "unknown_error")
        request_id = str(payload.get("request_id") or "")
        detail = f"HTTP {response.status_code}, code={code}, message={message}"
        if request_id:
            detail += f", request_id={request_id}"
        raise HithinkApiError(detail)
    return payload


def search_a_shares(query: str, *, limit: int = 10) -> list[dict[str, str]]:
    """按代码或简称搜索 A 股标的，返回标准化的 thscode 与名称列表。"""
    keyword = query.strip()
    if not keyword:
        return []
    capped = max(1, min(int(limit), 50))
    payload = _request_json(
        "/api/meta/tickers/search",
        {"q": keyword, "asset_type": "a-share", "limit": capped},
    )
    data = payload.get("data")
    items = data.get("item") if isinstance(data, dict) else None
    # 除权除息日简称常被截断（如 XD贵州茅），四字以上中文简称无结果时按前三字回退检索一次。
    if (not isinstance(items, list) or not items) and len(keyword) >= 4 and any("\u4e00" <= ch <= "\u9fff" for ch in keyword):
        fallback = _request_json(
            "/api/meta/tickers/search",
            {"q": keyword[:3], "asset_type": "a-share", "limit": capped},
        )
        fb_data = fallback.get("data")
        items = fb_data.get("item") if isinstance(fb_data, dict) else None
    if not isinstance(items, list):
        return []
    results: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in items:
        if not isinstance(row, dict):
            continue
        code = str(row.get("thscode") or "").strip().upper()
        if not code or code in seen:
            continue
        seen.add(code)
        results.append(
            {
                "thscode": code,
                "name": str(row.get("name") or "").strip(),
                "exchange": str(row.get("exchange") or "").strip(),
                "list_date": str(row.get("list_date") or "").strip(),
            }
        )
    return results


def _cache_paths(thscode: str, adjust: str, window_days: int, cache_dir: Path) -> tuple[Path, Path]:
    safe_code = thscode.replace("/", "_").upper()
    stem = f"{safe_code}_{adjust}_{int(window_days)}d"
    return cache_dir / f"{stem}.parquet", cache_dir / f"{stem}.meta.json"


def _is_same_shanghai_day(path: Path) -> bool:
    if not path.exists():
        return False
    mtime = datetime.fromtimestamp(path.stat().st_mtime, SHANGHAI).date()
    today = datetime.now(SHANGHAI).date()
    return mtime == today


def _normalize_historical_items(thscode: str, items: list[object]) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        date_ms = item.get("date_ms")
        if not isinstance(date_ms, (int, float)):
            continue
        day = datetime.fromtimestamp(date_ms / 1000, SHANGHAI).strftime("%Y-%m-%d")
        rows.append(
            {
                "ts_code": thscode,
                "trade_date": pd.Timestamp(day),
                "open": item.get("open_price"),
                "high": item.get("high_price"),
                "low": item.get("low_price"),
                "close": item.get("close_price"),
                "volume": item.get("volume"),
                "turnover": item.get("turnover"),
            }
        )
    if not rows:
        return pd.DataFrame(columns=DAILY_COLUMNS)
    frame = pd.DataFrame(rows, columns=DAILY_COLUMNS)
    for col in ("open", "high", "low", "close", "volume", "turnover"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame = frame.dropna(subset=["trade_date", "open", "high", "low", "close"])
    return frame.sort_values("trade_date").drop_duplicates("trade_date", keep="last").reset_index(drop=True)


def fetch_daily_bars(
    thscode: str,
    *,
    window_days: int = 365,
    adjust: str = "forward",
    force_refresh: bool = False,
    cache_dir: Path = CACHE_ROOT,
) -> DailyBarsResult:
    """拉取单只 A 股历史日 K，当日有效期内命中本地 Parquet 缓存。"""
    code = thscode.strip().upper()
    if adjust not in ADJUST_LABELS:
        raise ValueError(f"不支持的复权口径：{adjust}")
    data_path, meta_path = _cache_paths(code, adjust, window_days, cache_dir)

    if not force_refresh and _is_same_shanghai_day(data_path) and meta_path.exists():
        try:
            bars = pd.read_parquet(data_path)
            bars["trade_date"] = pd.to_datetime(bars["trade_date"])
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            return DailyBarsResult(
                thscode=code,
                adjust=adjust,
                window_days=int(window_days),
                bars=bars,
                data_timestamp_ms=meta.get("data_timestamp_ms"),
                from_cache=True,
                fetched_at=str(meta.get("fetched_at") or ""),
            )
        except (OSError, ValueError):
            pass

    now = datetime.now(SHANGHAI)
    end_dt = now.replace(hour=23, minute=59, second=59, microsecond=0)
    start_dt = (now - timedelta(days=int(window_days))).replace(hour=0, minute=0, second=0, microsecond=0)

    payload = _request_json(
        "/api/a-share/prices/historical",
        {
            "thscode": code,
            "interval": "1d",
            "start": int(start_dt.timestamp() * 1000),
            "end": int(end_dt.timestamp() * 1000),
            "adjust": adjust,
        },
    )
    data = payload.get("data")
    items = data.get("item") if isinstance(data, dict) else []
    timestamp_ms = data.get("timestamp") if isinstance(data, dict) else None
    if not isinstance(timestamp_ms, (int, float)):
        timestamp_ms = None
    else:
        timestamp_ms = int(timestamp_ms)

    bars = _normalize_historical_items(code, items if isinstance(items, list) else [])
    fetched_at = datetime.fromtimestamp(time.time(), SHANGHAI).strftime("%Y-%m-%d %H:%M:%S CST")

    cache_dir.mkdir(parents=True, exist_ok=True)
    bars.to_parquet(data_path, index=False)
    meta_path.write_text(
        json.dumps(
            {
                "thscode": code,
                "adjust": adjust,
                "window_days": int(window_days),
                "data_timestamp_ms": timestamp_ms,
                "fetched_at": fetched_at,
                "rows": len(bars),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    return DailyBarsResult(
        thscode=code,
        adjust=adjust,
        window_days=int(window_days),
        bars=bars,
        data_timestamp_ms=timestamp_ms,
        from_cache=False,
        fetched_at=fetched_at,
    )
