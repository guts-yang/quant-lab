"""拉取五因子案例所需的行情、市值和已公告财报，写成网页可读快照。"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "web"))

from core.tushare_provider import TushareProvider
from hithink_market import _request_json, fetch_daily_bars
from research.factor_cases import document_markdown, snapshot_path
from research.macro import (
    book_to_market,
    interval_return,
    investment_growth,
    market_beta,
    market_contribution,
    profitability,
    residual_return,
)

SHANGHAI = ZoneInfo("Asia/Shanghai")
ASOF = pd.Timestamp("2026-12-30")
PRICE_START = pd.Timestamp("2025-12-29")
NAMED = (
    ("工业复联", "工业富联", "601138.SH"),
    ("互电股份", "沪电股份", "002463.SZ"),
)


def main() -> None:
    fetched_at = datetime.now(SHANGHAI).strftime("%Y-%m-%d %H:%M:%S CST")
    hot = _hot_list()
    named_codes = {code for _, _, code in NAMED}
    selected_hot = []
    for item in hot["items"]:
        if item["code"] in named_codes:
            continue
        selected_hot.append(item)
        if len(selected_hot) == 3:
            break
    if len(selected_hot) < 3:
        raise RuntimeError("热股榜不足三只可分析股票")

    basics = TushareProvider().get_daily_basic(ASOF)
    if basics.empty:
        raise RuntimeError("没有总市值截面")
    market_cap_date = str(pd.to_datetime(basics["trade_date"]).max().date())
    caps = pd.to_numeric(basics["total_mv"], errors="coerce")
    caps = caps[caps > 0]
    index = _index_bars()
    valuations = _valuations([code for _, _, code in NAMED] + [item["code"] for item in selected_hot])

    cases = []
    for asked, matched, code in NAMED:
        cases.append(
            _case(
                code,
                matched,
                f"指定公司。检索「{asked}」后对应「{matched}」",
                basics,
                caps,
                index,
                valuations,
                market_cap_date,
            )
        )
    for item in selected_hot:
        cases.append(
            _case(
                item["code"],
                item["name"],
                f"热股榜第 {item['rank']}",
                basics,
                caps,
                index,
                valuations,
                market_cap_date,
            )
        )

    price_end = min(str(case["price_end"]) for case in cases)
    snapshot = {
        "asof": str(ASOF.date()),
        "price_start": str(PRICE_START.date()),
        "price_end": price_end,
        "price_adjust": "forward",
        "market_index": "000300.SH",
        "market_return": cases[0]["market_return"],
        "risk_free": None,
        "factor_returns": {"SMB": None, "HML": None, "RMW": None, "CMA": None},
        "market_cap_date": market_cap_date,
        "market_cap_median": float(caps.median()),
        "market_cap_count": int(caps.shape[0]),
        "valuation_timestamp": valuations.get("_timestamp"),
        "hot_list": {
            "source": "同花顺 A 股热股榜",
            "endpoint": "/api/a-share/special-data/hot-stock-list",
            "period": "day",
            "period_label": "24 小时",
            "fetched_at": fetched_at,
            "board_timestamp": hot["timestamp"],
            "selected": selected_hot,
        },
        "name_resolution": [
            {
                "asked": asked,
                "matched": matched,
                "code": code,
                "note": f"「{asked}」没有检索到 A 股简称。按常见识别偏差，核对为上市公司「{matched}」。",
            }
            for asked, matched, code in NAMED
        ],
        "cases": cases,
    }
    path = snapshot_path(ROOT)
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    doc = ROOT / "docs" / "valuation" / "fama_french_cases.md"
    doc.write_text(document_markdown(snapshot), encoding="utf-8")
    print(path)
    print(doc)
    for case in cases:
        print(case["code"], case["name"], case["why"])


def _hot_list() -> dict:
    payload = _request_json("/api/a-share/special-data/hot-stock-list", {"period": "day", "limit": 10})
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    items = []
    for row in data.get("item") or []:
        if not isinstance(row, dict) or not row.get("thscode"):
            continue
        items.append(
            {
                "rank": row.get("rank"),
                "code": str(row.get("thscode")),
                "name": str(row.get("name") or ""),
                "heat": row.get("heat"),
            }
        )
    timestamp = data.get("timestamp")
    label = None
    if isinstance(timestamp, (int, float)):
        label = datetime.fromtimestamp(timestamp / 1000, SHANGHAI).strftime("%Y-%m-%d %H:%M:%S CST")
    return {"timestamp": label, "items": items}


def _valuations(codes: list[str]) -> dict:
    payload = _request_json("/api/a-share/valuations/snapshot", {"thscodes": ",".join(codes)})
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    found = {"_timestamp": _stamp(data.get("timestamp"))}
    for row in data.get("item") or []:
        if isinstance(row, dict) and row.get("thscode"):
            found[str(row["thscode"])] = row
    return found


def _index_bars() -> pd.DataFrame:
    now = datetime.now(SHANGHAI)
    end_dt = now.replace(hour=23, minute=59, second=59, microsecond=0)
    start_dt = (now - timedelta(days=800)).replace(hour=0, minute=0, second=0, microsecond=0)
    payload = _request_json(
        "/api/a-share-index/prices/historical",
        {
            "thscode": "000300.SH",
            "interval": "1d",
            "start": int(start_dt.timestamp() * 1000),
            "end": int(end_dt.timestamp() * 1000),
        },
    )
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    rows = []
    for item in data.get("item") or []:
        if not isinstance(item, dict) or item.get("date_ms") is None:
            continue
        day = datetime.fromtimestamp(item["date_ms"] / 1000, SHANGHAI).date()
        rows.append({"trade_date": pd.Timestamp(day), "close": item.get("close_price")})
    return pd.DataFrame(rows)


def _case(code, name, why, basics, caps, index, valuations, market_cap_date) -> dict:
    bars = fetch_daily_bars(code, window_days=800, adjust="forward", force_refresh=True).bars
    price_end = pd.Timestamp(bars["trade_date"].max()) if not bars.empty else PRICE_START
    if not index.empty:
        price_end = min(price_end, pd.Timestamp(index["trade_date"].max()))
    stock_return = interval_return(bars, PRICE_START, price_end)
    market_return = interval_return(index, PRICE_START, price_end)
    beta = market_beta(bars, index)
    contribution = market_contribution(beta, market_return)
    residual = residual_return(stock_return, contribution)

    annual_income = _latest_annual(code, "income")
    annual_balance = _latest_annual(code, "balance")
    previous_balance = _previous_annual(code, annual_balance)
    latest_balance = _latest_quarter(code)
    income_year = None if annual_income is None else annual_income.get("fiscal_year")
    balance_year = None if annual_balance is None else annual_balance.get("fiscal_year")
    if income_year != balance_year:
        annual_income = None
        annual_balance = None
        previous_balance = None

    equity = _field(annual_balance, "holder_equity_total")
    assets = _field(annual_balance, "assets_total")
    prev_assets = _field(previous_balance, "assets_total")
    profit = _field(annual_income, "parent_holder_net_profit")
    row = basics.loc[basics["ts_code"].astype(str).eq(code)]
    total_mv = None if row.empty or pd.isna(row.iloc[0]["total_mv"]) else float(row.iloc[0]["total_mv"])
    close = None if row.empty or pd.isna(row.iloc[0]["close"]) else float(row.iloc[0]["close"])
    percentile = None
    if total_mv is not None and not caps.empty:
        percentile = float((caps <= total_mv).mean())
    quote = valuations.get(code) or {}
    pb = quote.get("pb_mrq")
    pb_number = float(pb) if isinstance(pb, (int, float)) and pb > 0 else None
    latest_equity = _field(latest_balance, "holder_equity_total")
    industry = _industry(code)
    return {
        "code": code,
        "name": name,
        "industry": industry,
        "why": why,
        "price_end": str(price_end.date()),
        "stock_return": stock_return,
        "market_return": market_return,
        "beta": beta,
        "market_contribution": contribution,
        "residual": residual,
        "close": close,
        "total_mv": total_mv,
        "market_cap_date": market_cap_date,
        "market_cap_percentile": percentile,
        "annual_fiscal_year": balance_year,
        "income_report_date": None if annual_income is None else annual_income.get("report_date"),
        "parent_net_profit": profit,
        "balance_report_date": None if annual_balance is None else annual_balance.get("report_date"),
        "equity": equity,
        "assets": assets,
        "prev_assets": prev_assets,
        "prev_balance_report_date": None if previous_balance is None else previous_balance.get("report_date"),
        "book_to_market_annual": book_to_market(equity, total_mv),
        "profitability": profitability(profit, equity),
        "investment": investment_growth(assets, prev_assets),
        "pb_mrq": pb_number,
        "book_to_market_from_pb": None if pb_number is None else 1.0 / pb_number,
        "latest_equity": latest_equity,
        "latest_equity_period": None if latest_balance is None else latest_balance.get("period_label"),
        "latest_equity_report_date": None if latest_balance is None else latest_balance.get("report_date"),
        "book_to_market_latest": book_to_market(latest_equity, total_mv),
        "factor_contribution": {"SMB": None, "HML": None, "RMW": None, "CMA": None},
        "alpha": None,
    }


def _latest_annual(code: str, kind: str) -> dict | None:
    path = (
        "/api/a-share/financials/income-statements"
        if kind == "income"
        else "/api/a-share/financials/balance-sheets"
    )
    rows = _statement_rows(path, code, "annual", 4)
    return rows[0] if rows else None


def _previous_annual(code: str, latest: dict | None) -> dict | None:
    if latest is None or latest.get("fiscal_year") is None:
        return None
    rows = _statement_rows("/api/a-share/financials/balance-sheets", code, "annual", 4)
    wanted = int(latest["fiscal_year"]) - 1
    for row in rows:
        if row.get("fiscal_year") == wanted:
            return row
    return None


def _latest_quarter(code: str) -> dict | None:
    rows = _statement_rows("/api/a-share/financials/balance-sheets", code, "quarterly", 4)
    return rows[0] if rows else None


def _statement_rows(path: str, code: str, period: str, limit: int) -> list[dict]:
    payload = _request_json(path, {"thscode": code, "period": period, "limit": limit})
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    rows = []
    for item in data.get("item") or []:
        if not isinstance(item, dict):
            continue
        report = _stamp(item.get("report_date_ms"))
        if report is None or pd.Timestamp(report) > ASOF:
            continue
        rows.append(
            {
                "fiscal_year": item.get("fiscal_year"),
                "fiscal_period": item.get("fiscal_period"),
                "period_label": f"{item.get('fiscal_year')} {item.get('fiscal_period')}",
                "report_date": report,
                "period_end": _stamp(item.get("period_end_ms")),
                "parent_holder_net_profit": item.get("parent_holder_net_profit"),
                "holder_equity_total": item.get("holder_equity_total"),
                "assets_total": item.get("assets_total"),
            }
        )
    rows.sort(key=lambda row: row.get("period_end") or "", reverse=True)
    return rows


def _industry(code: str) -> str | None:
    path = ROOT / "data" / "cache" / "stock_basic.parquet"
    if not path.exists():
        return None
    frame = pd.read_parquet(path)
    hit = frame.loc[frame["ts_code"].astype(str).eq(code)]
    if hit.empty or "industry" not in hit.columns:
        return None
    value = hit.iloc[0]["industry"]
    return None if pd.isna(value) else str(value)


def _field(row: dict | None, name: str) -> float | None:
    if row is None or row.get(name) is None:
        return None
    try:
        return float(row[name])
    except (TypeError, ValueError):
        return None


def _stamp(value: object) -> str | None:
    if not isinstance(value, (int, float)):
        return None
    return datetime.fromtimestamp(value / 1000, SHANGHAI).strftime("%Y-%m-%d")


if __name__ == "__main__":
    main()
