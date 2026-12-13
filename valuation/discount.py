"""CAPM 股权成本与机构级 WACC（Hamada 去/再杠杆 β + 市值权重）。"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

BETA_FLOOR = 0.5
BETA_CAP = 2.5
BLUME_WEIGHT = 0.67
MIN_WEEKS = 52
DEFAULT_WINDOW_WEEKS = 104
RATE_FLOOR = 0.06
RATE_CAP = 0.15
MIN_WACC_GROWTH_SPREAD = 0.02


@dataclass(frozen=True)
class WaccBreakdown:
    """WACC 全链路推导结果，每一步均可回溯公式与来源。"""

    rf: float
    rf_date: str
    erp: float
    erp_source: str
    erp_date: str
    beta_raw: float
    beta_u: float
    beta_u_source: str
    beta_l: float
    current_d_to_e: float
    target_d_to_e: float
    target_d_to_e_source: str
    cost_of_equity: float
    pretax_cost_of_debt: float
    rd_source: str
    marginal_tax_rate: float
    aftertax_cost_of_debt: float
    market_equity: float
    interest_debt: float
    weight_equity: float
    weight_debt: float
    wacc: float
    wacc_minus_g: float | None = None

    @property
    def spread_ok(self) -> bool:
        if self.wacc_minus_g is None:
            return True
        return self.wacc_minus_g >= MIN_WACC_GROWTH_SPREAD

    def to_dict(self) -> dict[str, object]:
        return {
            "rf": self.rf,
            "rf_date": self.rf_date,
            "erp": self.erp,
            "erp_source": self.erp_source,
            "erp_date": self.erp_date,
            "beta_raw": self.beta_raw,
            "beta_u": self.beta_u,
            "beta_u_source": self.beta_u_source,
            "beta_l": self.beta_l,
            "current_d_to_e": self.current_d_to_e,
            "target_d_to_e": self.target_d_to_e,
            "target_d_to_e_source": self.target_d_to_e_source,
            "cost_of_equity": self.cost_of_equity,
            "pretax_cost_of_debt": self.pretax_cost_of_debt,
            "rd_source": self.rd_source,
            "marginal_tax_rate": self.marginal_tax_rate,
            "aftertax_cost_of_debt": self.aftertax_cost_of_debt,
            "market_equity": self.market_equity,
            "interest_debt": self.interest_debt,
            "weight_equity": self.weight_equity,
            "weight_debt": self.weight_debt,
            "wacc": self.wacc,
            "wacc_minus_g": self.wacc_minus_g,
            "spread_ok": self.spread_ok,
        }


def unlever_beta(beta_l: float, marginal_tax: float, d_to_e: float) -> float:
    """Hamada 去杠杆：β_U = β_L / (1 + (1 − T) × D/E)。"""
    leverage = max(0.0, float(d_to_e))
    tax = min(1.0, max(0.0, float(marginal_tax)))
    return float(beta_l) / (1.0 + (1.0 - tax) * leverage)


def relever_beta(beta_u: float, marginal_tax: float, target_d_to_e: float) -> float:
    """Hamada 再杠杆：β_L = β_U × (1 + (1 − T) × D/E_target)。"""
    leverage = max(0.0, float(target_d_to_e))
    tax = min(1.0, max(0.0, float(marginal_tax)))
    return float(beta_u) * (1.0 + (1.0 - tax) * leverage)


def compute_wacc(
    *,
    risk_free: float,
    risk_free_date: str,
    erp: float,
    erp_source: str,
    erp_date: str,
    beta_raw: float,
    marginal_tax_rate: float,
    market_equity: float,
    interest_debt: float,
    actual_borrowing_rate: float | None = None,
    default_credit_spread: float = 0.015,
    industry_beta_u: float | None = None,
    industry_d_to_e: float | None = None,
    company_d_to_e_5y: float | None = None,
    perpetuity_growth: float | None = None,
) -> WaccBreakdown:
    """按机构级口径计算 WACC：市值权重 + Hamada 去/再杠杆 β + 目标资本结构 + 边际税率税盾。"""
    if market_equity <= 0:
        raise ValueError("计算 WACC 要求市值 E 必须为正（不用账面净资产）")
    debt = max(0.0, float(interest_debt))
    tax = min(1.0, max(0.0, float(marginal_tax_rate)))
    current_d_to_e = debt / float(market_equity)

    if industry_beta_u is not None and industry_beta_u > 0:
        beta_u = float(industry_beta_u)
        beta_u_source = "同业去杠杆 β_U 中位数"
    else:
        beta_u = unlever_beta(beta_raw, tax, current_d_to_e)
        beta_u_source = "本公司周收益回归 β（Blume调整）按 Hamada 去杠杆"

    if industry_d_to_e is not None and industry_d_to_e >= 0:
        target_d_to_e = float(industry_d_to_e)
        target_source = "行业中枢 D/E 中位数（目标资本结构）"
    elif company_d_to_e_5y is not None and company_d_to_e_5y >= 0:
        target_d_to_e = float(company_d_to_e_5y)
        target_source = "本公司近 3–5 年 D/E 中位数（目标资本结构）"
    else:
        target_d_to_e = current_d_to_e
        target_source = "当前时点 D/E（缺行业中枢与历史序列）"

    beta_l = relever_beta(beta_u, tax, target_d_to_e)
    re = float(risk_free) + beta_l * float(erp)

    total_cap = float(market_equity) + debt
    we = float(market_equity) / total_cap
    wd = debt / total_cap

    if debt == 0.0:
        rd_pretax = float(risk_free)
        rd_source = "无有息负债（Wd = 0）"
    elif actual_borrowing_rate is not None and actual_borrowing_rate > 0:
        rd_pretax = float(actual_borrowing_rate)
        rd_source = "财报实际平均借款利率（利息费用 / 平均有息负债）"
    else:
        rd_pretax = float(risk_free) + float(default_credit_spread)
        rd_source = f"Rf + 默认信用利差 {default_credit_spread:.2%}（表内缺利息费用明细）"

    rd_aftertax = rd_pretax * (1.0 - tax)
    wacc = we * re + wd * rd_aftertax
    spread = None if perpetuity_growth is None else wacc - float(perpetuity_growth)

    return WaccBreakdown(
        rf=float(risk_free),
        rf_date=str(risk_free_date),
        erp=float(erp),
        erp_source=str(erp_source),
        erp_date=str(erp_date),
        beta_raw=float(beta_raw),
        beta_u=beta_u,
        beta_u_source=beta_u_source,
        beta_l=beta_l,
        current_d_to_e=current_d_to_e,
        target_d_to_e=target_d_to_e,
        target_d_to_e_source=target_source,
        cost_of_equity=re,
        pretax_cost_of_debt=rd_pretax,
        rd_source=rd_source,
        marginal_tax_rate=tax,
        aftertax_cost_of_debt=rd_aftertax,
        market_equity=float(market_equity),
        interest_debt=debt,
        weight_equity=we,
        weight_debt=wd,
        wacc=wacc,
        wacc_minus_g=spread,
    )


def weekly_returns(closes: pd.Series) -> pd.Series:
    """日收盘价（按日期升序、DatetimeIndex）重采样到周五收盘后的周收益。"""
    closes = closes.dropna().sort_index()
    if closes.empty:
        return pd.Series(dtype="Float64")
    weekly = closes.resample("W-FRI").last().dropna()
    return weekly.pct_change().dropna()


def estimate_beta(
    stock: pd.DataFrame,
    index: pd.DataFrame,
    *,
    window_weeks: int = DEFAULT_WINDOW_WEEKS,
    blume: bool = True,
) -> float | None:
    """个股周收益对指数周收益的回归斜率。数据不足 MIN_WEEKS 周时返回 None。

    stock / index 都需要 trade_date、close 两列。先按共同交易日对齐再重采样，
    避免个股停牌周被指数收益带偏。
    """
    left = _close_series(stock)
    right = _close_series(index)
    if left.empty or right.empty:
        return None
    common = left.index.intersection(right.index)
    if common.empty:
        return None
    stock_ret = weekly_returns(left.loc[common])
    index_ret = weekly_returns(right.loc[common])
    aligned = pd.concat([stock_ret.rename("stock"), index_ret.rename("index")], axis=1, join="inner").dropna()
    aligned = aligned.tail(window_weeks)
    if len(aligned) < MIN_WEEKS:
        return None
    variance = float(aligned["index"].var(ddof=1))
    if variance <= 0:
        return None
    beta = float(aligned["stock"].cov(aligned["index"]) / variance)
    if blume:
        beta = BLUME_WEIGHT * beta + (1.0 - BLUME_WEIGHT) * 1.0
    return min(BETA_CAP, max(BETA_FLOOR, beta))


def cost_of_equity(
    risk_free: float,
    beta: float,
    equity_risk_premium: float,
    *,
    floor: float = RATE_FLOOR,
    cap: float = RATE_CAP,
) -> float:
    """rf + β×ERP，夹取在 [floor, cap] 防止极端 beta 把估值打飞。"""
    rate = risk_free + beta * equity_risk_premium
    return min(cap, max(floor, rate))


def _close_series(frame: pd.DataFrame) -> pd.Series:
    if frame is None or frame.empty or "close" not in frame.columns:
        return pd.Series(dtype="Float64")
    dates = pd.to_datetime(frame["trade_date"], errors="coerce")
    closes = pd.to_numeric(frame["close"], errors="coerce")
    series = pd.Series(closes.to_numpy(dtype="float64"), index=pd.DatetimeIndex(dates))
    series = series[series.index.notna()].dropna()
    return series.groupby(level=0).last().sort_index()
