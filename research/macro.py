"""Fama-French 五因子模型的纯计算。输入不足时返回空，不填默认值，也不把残差写成 alpha。"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from valuation.discount import estimate_beta

STATUS_COMPUTED = "已计算"
STATUS_MISSING = "缺数据"
STATUS_EXCLUDED = "不入决策"

TURNOVER_MONTHS = 36
CAPEX_WARNING = 0.50

PSEUDO_ALPHA_SOURCES = (
    "遗漏因子：规模、账面市值比、盈利或投资没有进入回归，剩余收益会被误看成能力。",
    "复权或公告日错误：价格未按同一复权口径，或财报在公告日前进入计算。",
    "成本未计：佣金、印花税、过户费和滑点没有从收益里扣掉。",
    "幸存者偏差：样本只留下仍在交易的股票，已经退市的股票没有进入。",
)

RESIDUAL_GATES = (
    "成本后：扣掉交易费用以后，剩余部分仍然存在。",
    "样本外：换一段没有用来估计的区间，剩余部分仍然存在。",
    "公告日对齐：财报只在公告日之后进入，没有提前使用。",
    "去掉已退市股票：样本包含后来退市的股票，而不是只看还在交易的股票。",
)


@dataclass(frozen=True)
class Cell:
    label: str
    value: float | None
    status: str
    note: str


def interval_return(prices: pd.DataFrame | None, start: object, end: object) -> float | None:
    """区间收益用起点和终点各自最后一个不晚于该日的收盘价。缺任一端则留空。"""
    series = _close_series(prices)
    if series.empty:
        return None
    start_ts = pd.Timestamp(start).normalize()
    end_ts = pd.Timestamp(end).normalize()
    if end_ts < start_ts:
        return None
    before_start = series.loc[series.index <= start_ts]
    before_end = series.loc[series.index <= end_ts]
    if before_start.empty or before_end.empty:
        return None
    first = float(before_start.iloc[-1])
    last = float(before_end.iloc[-1])
    if first <= 0:
        return None
    return last / first - 1.0


def market_beta(stock: pd.DataFrame | None, index: pd.DataFrame | None) -> float | None:
    """周收益回归。样本不足时沿用折现模块的空结果。"""
    if stock is None or index is None or stock.empty or index.empty:
        return None
    return estimate_beta(stock, index)


def market_contribution(beta: float | None, market_return: float | None) -> float | None:
    if beta is None or market_return is None:
        return None
    return float(beta) * float(market_return)


def residual_return(stock_return: float | None, contribution: float | None) -> float | None:
    """残差 = 对象收益 − 市场 beta 贡献。标题只能写残差。"""
    if stock_return is None or contribution is None:
        return None
    return float(stock_return) - float(contribution)


def book_to_market(equity: float | None, market_value: float | None) -> float | None:
    """账面市值比 = 净资产 / 总市值。不用市盈率。"""
    if equity is None or market_value is None or market_value <= 0 or equity <= 0:
        return None
    return float(equity) / float(market_value)


def profitability(net_income: float | None, equity: float | None) -> float | None:
    if net_income is None or equity is None or equity <= 0:
        return None
    return float(net_income) / float(equity)


def investment_growth(assets_now: float | None, assets_then: float | None) -> float | None:
    if assets_now is None or assets_then is None or assets_then <= 0:
        return None
    return float(assets_now) / float(assets_then) - 1.0


def turnover_share(object_amount: float | None, market_amount: float | None) -> float | None:
    if object_amount is None or market_amount is None or market_amount <= 0 or object_amount < 0:
        return None
    return float(object_amount) / float(market_amount)


def turnover_deviation(shares: pd.Series | None, asof: object) -> float | None:
    """相对 36 个月滚动均值的偏离，单位是标准差。短于 36 个月则留空。"""
    if shares is None or shares.empty:
        return None
    series = pd.to_numeric(shares, errors="coerce").dropna()
    if series.empty:
        return None
    series.index = pd.to_datetime(series.index)
    end = pd.Timestamp(asof).normalize()
    start = end - pd.DateOffset(months=TURNOVER_MONTHS)
    window = series.loc[(series.index >= start) & (series.index <= end)]
    if window.empty or window.index.min() > start + pd.Timedelta(days=7):
        return None
    if (window.index.max() - window.index.min()).days < 360 * 3 - 14:
        return None
    std = float(window.std(ddof=1))
    if std <= 0:
        return None
    return (float(window.iloc[-1]) - float(window.mean())) / std


def scenario_gap(price: float | None, per_share: float | None) -> float | None:
    """情景每股价值相对现价的幅度。缺任一端则留空。"""
    if price is None or per_share is None or price <= 0:
        return None
    return float(per_share) / float(price) - 1.0


def claim_status(source: object, announced_on: object) -> str:
    """没有一手来源或日期的宣称不入决策。"""
    source_text = str(source or "").strip()
    date_text = str(announced_on or "").strip()
    if not source_text or not date_text:
        return STATUS_EXCLUDED
    return "可验证"


def capex_alert(growth: float | None) -> str:
    if growth is None:
        return STATUS_MISSING
    if float(growth) > CAPEX_WARNING:
        return "警惕"
    return "未超过 50%"


def cell(label: str, value: float | None, missing_note: str) -> Cell:
    if value is None:
        return Cell(label, None, STATUS_MISSING, missing_note)
    return Cell(label, float(value), STATUS_COMPUTED, "")


def _close_series(prices: pd.DataFrame | None) -> pd.Series:
    if prices is None or prices.empty or "trade_date" not in prices.columns or "close" not in prices.columns:
        return pd.Series(dtype="float64")
    frame = prices.copy()
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce")
    frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
    frame = frame.dropna(subset=["trade_date", "close"]).sort_values("trade_date")
    frame = frame.drop_duplicates("trade_date", keep="last")
    return frame.set_index("trade_date")["close"]
