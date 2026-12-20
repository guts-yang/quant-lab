#!/usr/bin/env python3
"""按同花顺公开 REST 约定探测少量端点。

调用方式与上游一致：GET https://fuyao.aicubes.cn ，Header 为 X-api-key，
业务成功要求 HTTP 200 且响应 code == 0。Key 从环境变量或仓库根 .env 读取，
不写入代码、日志或本脚本的输出。不修改 financial_api/ 内的任何文件。
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

BASE_URL = "https://fuyao.aicubes.cn"
ROOT = Path(__file__).resolve().parent.parent
SHANGHAI = ZoneInfo("Asia/Shanghai")
PAUSE_SECONDS = 0.4


def load_api_key() -> str:
    key = os.environ.get("HITHINK_FINANCE_API_KEY", "").strip()
    if key:
        return key
    env_path = ROOT / ".env"
    if not env_path.exists():
        return ""
    for line in env_path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        name, value = text.split("=", 1)
        if name.strip() == "HITHINK_FINANCE_API_KEY":
            return value.strip().strip('"').strip("'")
    return ""


def shanghai_millis(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def window() -> tuple[int, int]:
    end = datetime.now(SHANGHAI).replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=14)
    return shanghai_millis(start), shanghai_millis(end)


def probes() -> list[dict[str, object]]:
    start_ms, end_ms = window()
    return [
        {
            "name": "标的检索",
            "path": "/api/meta/tickers/search",
            "params": {"q": "600519", "limit": 1},
        },
        {
            "name": "A股行情快照",
            "path": "/api/a-share/prices/snapshot",
            "params": {"thscodes": "600519.SH"},
        },
        {
            "name": "A股历史日K",
            "path": "/api/a-share/prices/historical",
            "params": {
                "thscode": "600519.SH",
                "interval": "1d",
                "start": start_ms,
                "end": end_ms,
                "adjust": "none",
            },
        },
        {
            "name": "财务指标",
            "path": "/api/a-share/financials/indicators",
            "params": {"thscode": "600519.SH", "report": "2025-4"},
        },
        {
            "name": "估值快照",
            "path": "/api/a-share/valuations/snapshot",
            "params": {"thscodes": "600519.SH"},
        },
        {
            "name": "交易日历",
            "path": "/api/a-share/calendar/trading-days",
            "params": {},
        },
        {
            "name": "基金净值快照",
            "path": "/api/fund/performance/nav-snapshot",
            "params": {"thscodes": "510300.SH"},
        },
        {
            "name": "涨停股票池",
            "path": "/api/a-share/special-data/limit-up-pool",
            "params": {"page": 1, "size": 3},
        },
        {
            "name": "Market Dumps 近10日签名",
            "path": "/api/dump/market-dumps/daily-k-10d/download-url",
            "params": {},
            "redact_url": True,
        },
    ]


def format_time(value: object) -> str | None:
    if not isinstance(value, (int, float)):
        return None
    if value < 10**11:
        return None
    moment = datetime.fromtimestamp(value / 1000, SHANGHAI)
    return moment.strftime("%Y-%m-%d %H:%M:%S %Z")


def first_record(data: object) -> dict[str, object] | None:
    if isinstance(data, dict):
        item = data.get("item")
        if isinstance(item, list):
            if item and isinstance(item[0], dict):
                return item[0]
            return None
        abilities = data.get("abilities")
        if isinstance(abilities, list) and abilities and isinstance(abilities[0], dict):
            return abilities[0]
        return data
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


def record_count(data: object) -> int | None:
    if isinstance(data, dict):
        item = data.get("item")
        if isinstance(item, list):
            return len(item)
        abilities = data.get("abilities")
        if isinstance(abilities, list):
            return len(abilities)
    if isinstance(data, list):
        return len(data)
    return None


def field_names(record: dict[str, object] | None, *, redact_url: bool) -> list[str]:
    if record is None:
        return []
    names = []
    for name in record:
        if redact_url and "url" in name.lower():
            continue
        names.append(name)
    return names


def data_time(payload: dict[str, object], record: dict[str, object] | None) -> str | None:
    data = payload.get("data")
    if isinstance(data, dict):
        text = format_time(data.get("timestamp"))
        if text:
            return text
    if record is None:
        return None
    for key in ("date_ms", "report_date_ms", "period_end_ms", "nav_date_ms"):
        text = format_time(record.get(key))
        if text:
            return text
    if isinstance(record.get("date"), str):
        return str(record["date"])
    return None


def summarize(name: str, path: str, response: requests.Response, *, redact_url: bool) -> dict[str, object]:
    body: object
    try:
        body = response.json()
    except ValueError:
        body = None
    payload = body if isinstance(body, dict) else {}
    data = payload.get("data")
    record = first_record(data)
    url_present = False
    if redact_url and isinstance(data, dict):
        url_present = any("url" in key.lower() and data.get(key) for key in data)
    code = payload.get("code")
    return {
        "name": name,
        "path": path,
        "http": response.status_code,
        "code": code,
        "message": payload.get("message"),
        "has_data": bool(data) and code == 0,
        "count": record_count(data),
        "fields": field_names(record, redact_url=redact_url),
        "data_time": data_time(payload, record),
        "download_url_present": url_present if redact_url else None,
    }


def main() -> int:
    key = load_api_key()
    if not key:
        print("缺少 HITHINK_FINANCE_API_KEY。请写入仓库根 .env 或导出同名环境变量。", file=sys.stderr)
        return 1
    rows: list[dict[str, object]] = []
    daily_limited = False
    for spec in probes():
        if daily_limited:
            rows.append(
                {
                    "name": spec["name"],
                    "path": spec["path"],
                    "http": None,
                    "code": None,
                    "message": "skipped_after_daily_limit",
                    "has_data": False,
                    "count": None,
                    "fields": [],
                    "data_time": None,
                    "download_url_present": None,
                }
            )
            continue
        try:
            response = requests.get(
                BASE_URL + str(spec["path"]),
                params=spec["params"],
                headers={"X-api-key": key},
                timeout=30,
            )
        except requests.RequestException as exc:
            rows.append(
                {
                    "name": spec["name"],
                    "path": spec["path"],
                    "http": None,
                    "code": None,
                    "message": type(exc).__name__,
                    "has_data": False,
                    "count": None,
                    "fields": [],
                    "data_time": None,
                    "download_url_present": None,
                }
            )
            time.sleep(PAUSE_SECONDS)
            continue
        row = summarize(
            str(spec["name"]),
            str(spec["path"]),
            response,
            redact_url=bool(spec.get("redact_url")),
        )
        rows.append(row)
        message = str(row.get("message") or "")
        if row.get("code") == 4001 and "daily" in message.lower():
            daily_limited = True
        time.sleep(PAUSE_SECONDS)
    json.dump({"probes": rows}, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
