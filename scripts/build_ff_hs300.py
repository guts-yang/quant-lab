"""拉取沪深300 五因子回归所需数据，写出网页可读的筛选表。"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.provider import HS300, select_index_snapshot
from core.tushare_provider import TushareProvider
from research.ff_hs300 import (
    adjusted_closes,
    build_screen_rows,
    characteristics_on,
    factor_returns,
    month_end_sessions,
    weekly_returns,
    weekly_risk_free,
)

LOGGER = logging.getLogger("build_ff_hs300")
DEFAULT_START = "2025-12-29"
DEFAULT_END = "2026-12-29"
CASE_PATH = ROOT / "web" / "factor_cases.json"
OUT_PATH = ROOT / "web" / "ff_hs300.json"


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    parser = argparse.ArgumentParser(description="计算沪深300 五因子 alpha 筛选表")
    parser.add_argument("--start", default=DEFAULT_START)
    parser.add_argument("--end", default=DEFAULT_END)
    parser.add_argument("--out", default=str(OUT_PATH))
    args = parser.parse_args()
    start = pd.Timestamp(args.start).normalize()
    end = pd.Timestamp(args.end).normalize()
    rf = _risk_free(start, end)
    provider = TushareProvider(cache_dir=ROOT / "data" / "cache")

    price_start = start - pd.Timedelta(days=45)
    LOGGER.info("拉取收盘价 %s 到 %s", price_start.date(), end.date())
    closes = provider.get_closes(price_start, end)
    LOGGER.info("拉取复权因子")
    factors = provider.get_adj_factors(price_start, end)
    adj = adjusted_closes(closes, factors)
    weekly = weekly_returns(adj)
    sessions = month_end_sessions(closes["trade_date"] if not closes.empty else [])
    formations = [day for day in sessions if day < end]
    if not formations:
        raise SystemExit("没有可用于分组的月末交易日")
    LOGGER.info("拉取 %s 个形成日的总市值", len(formations))
    market = provider.get_daily_basic_history(formations)

    periods = _annual_periods(start, end)
    LOGGER.info("拉取年报资产负债表和利润表 %s", ",".join(periods))
    balances = provider.get_balance_sheets(periods)
    incomes = provider.get_income_statements(periods)

    LOGGER.info("拉取沪深300 成分")
    weights = provider.get_index_weights(HS300, start - pd.Timedelta(days=40), end)
    members = _window_members(weights, formations, end)
    latest = select_index_snapshot(weights, end)
    names = _names(provider, end)
    weekly_rf = weekly_risk_free(rf["interval_return"] if rf else None)
    chars = {day: characteristics_on(day, market, balances, incomes) for day in formations}
    factor_frame = factor_returns(weekly, chars, weekly_rf)
    rows = build_screen_rows(
        members,
        names,
        adj,
        weekly,
        factor_frame,
        start=start,
        end=end,
        annual_rf=None if rf is None else rf["interval_return"],
    )
    payload = {
        "start": start.strftime("%Y-%m-%d"),
        "end": end.strftime("%Y-%m-%d"),
        "index": HS300,
        "frequency": "weekly",
        "min_weeks": 40,
        "member_count": int(members["ts_code"].nunique()) if not members.empty else 0,
        "latest_member_count": int(latest["ts_code"].nunique()) if latest is not None and not latest.empty else 0,
        "members_complete": bool(latest is not None and latest["ts_code"].nunique() == 300),
        "risk_free": rf,
        "weekly_risk_free": weekly_rf,
        "factor_weeks": int(factor_frame["smb"].notna().sum()) if not factor_frame.empty else 0,
        "factor_note": "因子收益由全 A 股按上月末市值和已公告年报分组。SMB 是三组规模差的平均。CMA 是低投资减高投资。",
        "alpha_note": "alpha 是五因子回归的周度截距。残差不是 alpha。alpha 高不等于可以买。",
        "rows": rows,
    }
    out = Path(args.out)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    filled = sum(1 for row in rows if row["alpha"] is not None)
    LOGGER.info("写出 %s，成分 %s，alpha 有值 %s", out, payload["member_count"], filled)


def _risk_free(start: pd.Timestamp, end: pd.Timestamp) -> dict | None:
    if not CASE_PATH.exists():
        return None
    payload = json.loads(CASE_PATH.read_text(encoding="utf-8"))
    rf = payload.get("risk_free") or {}
    if payload.get("price_start") != start.strftime("%Y-%m-%d") or payload.get("price_end") != end.strftime("%Y-%m-%d"):
        return None
    if rf.get("interval_return") is None or not rf.get("source") or not rf.get("curve_date"):
        return None
    return {
        "source": rf.get("source"),
        "curve_date": rf.get("curve_date"),
        "interval_start": rf.get("interval_start"),
        "interval_return": rf.get("interval_return"),
        "tenor_1y": rf.get("tenor_1y"),
        "note": "这一年窗口沿用已核对的区间无风险收益，再折成周收益。",
    }


def _annual_periods(start: pd.Timestamp, end: pd.Timestamp) -> list[str]:
    first_year = start.year - 3
    last_year = end.year - 1
    return [f"{year}1231" for year in range(first_year, last_year + 1)]


def _window_members(weights: pd.DataFrame, formations: list[pd.Timestamp], end: pd.Timestamp) -> pd.DataFrame:
    snaps = []
    for day in [*formations, end]:
        snap = select_index_snapshot(weights, day)
        if snap is not None and not snap.empty:
            snaps.append(snap)
    if not snaps:
        return pd.DataFrame(columns=["ts_code", "weight"])
    latest = select_index_snapshot(weights, end)
    union = pd.concat(snaps, ignore_index=True).drop_duplicates("ts_code", keep="last")
    if latest is not None and not latest.empty:
        weight = latest.loc[:, ["ts_code", "weight"]]
        union = union.drop(columns=["weight"], errors="ignore").merge(weight, on="ts_code", how="left")
    return union.loc[:, ["ts_code", "weight"]].drop_duplicates("ts_code")


def _names(provider: TushareProvider, asof: pd.Timestamp) -> dict[str, str]:
    basic = provider.get_instruments(asof)
    if basic is None or basic.empty or "name" not in basic.columns:
        return {}
    return {str(row.ts_code): str(row.name) for row in basic.itertuples(index=False)}


if __name__ == "__main__":
    main()
