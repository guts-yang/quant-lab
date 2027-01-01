#!/usr/bin/env python3
"""探测 PulseN 和缠论分型页实际使用的同花顺端点。

请求约定：GET https://fuyao.aicubes.cn，Header 为 X-api-key，
业务成功要求 HTTP 200 且响应 code == 0。Key 从环境变量或仓库根 .env 读取，
不写入代码、日志或本脚本的输出。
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
        {"name": "标的检索", "path": "/api/meta/tickers/search", "params": {"q": "600519", "limit": 1}},
        {"name": "A股行情快照", "path": "/api/a-share/prices/snapshot", "params": {"thscodes": "600519.SH"}},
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
        {"name": "指数快照", "path": "/api/a-share-index/prices/snapshot", "params": {"thscodes": "000300.SH"}},
        {
            "name": "指数历史日K",
            "path": "/api/a-share-index/prices/historical",
            "params": {"thscode": "000300.SH", "interval": "1d", "start": start_ms, "end": end_ms},
        },
        {"name": "涨停统计", "path": "/api/a-share/special-data/limit-up-statistics", "params": {}},
        {
            "name": "跌停池",
            "path": "/api/a-share/special-data/limit-down-pool",
            "params": {"page": 1, "size": 1},
        },
    ]


def summarize(name: str, path: str, response: requests.Response) -> dict[str, object]:
    try:
        body = response.json()
    except ValueError:
        body = None
    payload = body if isinstance(body, dict) else {}
    data = payload.get("data")
    count = None
    if isinstance(data, dict) and isinstance(data.get("item"), list):
        count = len(data["item"])
    elif isinstance(data, list):
        count = len(data)
    return {
        "name": name,
        "path": path,
        "http": response.status_code,
        "code": payload.get("code"),
        "message": payload.get("message"),
        "has_data": bool(data) and payload.get("code") == 0,
        "count": count,
    }


def main() -> int:
    key = load_api_key()
    if not key:
        print("缺少 HITHINK_FINANCE_API_KEY。请写入仓库根 .env 或导出同名环境变量。", file=sys.stderr)
        return 1
    rows: list[dict[str, object]] = []
    for spec in probes():
        try:
            response = requests.get(
                BASE_URL + str(spec["path"]),
                params=spec["params"],
                headers={"X-api-key": key},
                timeout=30,
            )
            rows.append(summarize(str(spec["name"]), str(spec["path"]), response))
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
                }
            )
        time.sleep(PAUSE_SECONDS)
    json.dump({"probes": rows}, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
