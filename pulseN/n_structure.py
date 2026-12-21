"""PulseN N 字结构、关键位、量价背离与相对强弱算法（纯 pandas/NumPy，完全可复现）。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from pulseN.models import NPivot, NStructure, normalize_symbol


def _extract_alternating_pivots(df: pd.DataFrame, window: int = 3) -> list[NPivot]:
    """基于对称窗口提取严格高低交替的波段拐点（不引入未来函数泄露给历史快照）。"""
    n = len(df)
    if n < window * 2 + 1:
        return []

    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    dates = pd.to_datetime(df["trade_date"]).dt.strftime("%Y-%m-%d").tolist()

    raw: list[NPivot] = []
    for i in range(window, n - window):
        h_slice = highs[i - window : i + window + 1]
        l_slice = lows[i - window : i + window + 1]
        is_high = highs[i] >= float(np.max(h_slice)) and highs[i] > float(highs[i - 1])
        is_low = lows[i] <= float(np.min(l_slice)) and lows[i] < float(lows[i - 1])
        if is_high and not is_low:
            raw.append(NPivot(trade_date=dates[i], kind="high", price=round(float(highs[i]), 4), bar_index=i))
        elif is_low and not is_high:
            raw.append(NPivot(trade_date=dates[i], kind="low", price=round(float(lows[i]), 4), bar_index=i))

    # 合并连续同向拐点：连续高点保留更高者，连续低点保留更低者
    merged: list[NPivot] = []
    for p in raw:
        if not merged:
            merged.append(p)
            continue
        prev = merged[-1]
        if prev.kind != p.kind:
            merged.append(p)
        elif p.kind == "high" and p.price >= prev.price:
            merged[-1] = p
        elif p.kind == "low" and p.price <= prev.price:
            merged[-1] = p
    return merged


def compute_relative_strength(
    bars: pd.DataFrame,
    benchmark_bars: pd.DataFrame | None,
    *,
    window: int = 20,
) -> float | None:
    """计算近 window 个交易日个股相对基准指数的超额收益率。"""
    if benchmark_bars is None or bars.empty or benchmark_bars.empty:
        return None
    stock = bars[["trade_date", "close"]].copy()
    bench = benchmark_bars[["trade_date", "close"]].copy()
    stock["trade_date"] = pd.to_datetime(stock["trade_date"])
    bench["trade_date"] = pd.to_datetime(bench["trade_date"])
    merged = pd.merge(stock, bench, on="trade_date", suffixes=("_s", "_b")).sort_values("trade_date")
    if len(merged) < 2:
        return None
    lookback = min(window, len(merged) - 1)
    s_ret = float(merged["close_s"].iloc[-1]) / float(merged["close_s"].iloc[-1 - lookback]) - 1.0
    b_ret = float(merged["close_b"].iloc[-1]) / float(merged["close_b"].iloc[-1 - lookback]) - 1.0
    return round(s_ret - b_ret, 4)


def detect_n_structure(
    bars: pd.DataFrame,
    *,
    benchmark_bars: pd.DataFrame | None = None,
    pivot_window: int = 3,
    lookback_bars: int = 90,
) -> NStructure:
    """识别 N 字结构关键位（A 低点、B 高点、C 接力位、支撑位、压力位）及量价状态。"""
    if bars is None or bars.empty:
        return NStructure(
            symbol="",
            asof_date="",
            pivots=[],
            n_low=None,
            n_high=None,
            relay_price=None,
            support_price=None,
            resistance_price=None,
            latest_close=None,
            trend_stage="数据不足",
            volume_price_divergence=False,
            high_volume_stall=False,
            relative_strength=None,
            signals=[],
        )

    df = bars.copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df = df.sort_values("trade_date").tail(lookback_bars).reset_index(drop=True)
    symbol = normalize_symbol(str(df["ts_code"].iloc[-1])) if "ts_code" in df.columns else ""
    asof_date = df["trade_date"].iloc[-1].strftime("%Y-%m-%d")
    latest_close = round(float(df["close"].iloc[-1]), 4)

    pivots = _extract_alternating_pivots(df, window=pivot_window)
    lows = [p for p in pivots if p.kind == "low"]
    highs = [p for p in pivots if p.kind == "high"]

    n_low: float | None = None
    n_high: float | None = None
    relay_price: float | None = None

    # 优先从最近一组 low -> high -> low 提取标准 N 字三点 (A, B, C)
    if len(pivots) >= 3:
        for idx in range(len(pivots) - 3, -1, -1):
            p1, p2, p3 = pivots[idx], pivots[idx + 1], pivots[idx + 2]
            if p1.kind == "low" and p2.kind == "high" and p3.kind == "low":
                n_low, n_high, relay_price = p1.price, p2.price, p3.price
                break

    if n_low is None:
        n_low = lows[-1].price if lows else round(float(df["low"].min()), 4)
    if n_high is None:
        n_high = highs[-1].price if highs else round(float(df["high"].max()), 4)
    if relay_price is None and n_low is not None and n_high is not None:
        relay_price = round(n_low + (n_high - n_low) * 0.5, 4)

    recent_20_low = round(float(df["low"].tail(20).min()), 4)
    recent_20_high = round(float(df["high"].tail(20).max()), 4)
    support_price = round(max(relay_price, recent_20_low), 4) if relay_price is not None else recent_20_low
    resistance_price = round(max(n_high, recent_20_high), 4) if n_high is not None else recent_20_high

    signals: list[str] = []

    # 1. 放量滞涨检测
    high_volume_stall = False
    if len(df) >= 21 and "volume" in df.columns:
        vol_ma20 = float(df["volume"].iloc[-21:-1].mean())
        last = df.iloc[-1]
        last_vol = float(last["volume"])
        bar_range = max(float(last["high"]) - float(last["low"]), 1e-6)
        body = abs(float(last["close"]) - float(last["open"]))
        upper_shadow = float(last["high"]) - max(float(last["open"]), float(last["close"]))
        prev_close = float(df["close"].iloc[-2])
        daily_ret = (float(last["close"]) - prev_close) / max(prev_close, 1e-6)
        if vol_ma20 > 0 and last_vol >= 1.6 * vol_ma20 and (
            (body / bar_range <= 0.35 and upper_shadow / bar_range >= 0.40) or abs(daily_ret) <= 0.012
        ):
            high_volume_stall = True
            signals.append("放量滞涨")

    # 2. 量价背离检测（创新高但均量明显萎缩）
    volume_price_divergence = False
    if len(df) >= 25 and "volume" in df.columns:
        recent_high = float(df["high"].tail(5).max())
        prior_high = float(df["high"].iloc[-25:-5].max())
        recent_vol = float(df["volume"].tail(5).mean())
        prior_vol = float(df["volume"].iloc[-25:-5].mean())
        if recent_high > prior_high and prior_vol > 0 and recent_vol < 0.80 * prior_vol:
            volume_price_divergence = True
            signals.append("量价顶背离")

    # 3. 相对强弱
    rs = compute_relative_strength(df, benchmark_bars, window=20)
    if rs is not None:
        if rs >= 0.05:
            signals.append("相对大盘强势")
        elif rs <= -0.05:
            signals.append("相对大盘走弱")

    # 4. N 字阶段判定
    if n_high is not None and n_low is not None and relay_price is not None:
        if latest_close > n_high and relay_price > n_low:
            trend_stage = "N字突破主升"
            signals.append("突破N字前高")
        elif latest_close < min(n_low, support_price):
            trend_stage = "结构破坏转弱"
            signals.append("跌破关键低点")
        elif relay_price > n_low and latest_close >= relay_price * 0.98:
            trend_stage = "N字回踩蓄势"
        else:
            trend_stage = "箱体震荡"
    else:
        trend_stage = "箱体震荡"

    return NStructure(
        symbol=symbol,
        asof_date=asof_date,
        pivots=pivots,
        n_low=n_low,
        n_high=n_high,
        relay_price=relay_price,
        support_price=support_price,
        resistance_price=resistance_price,
        latest_close=latest_close,
        trend_stage=trend_stage,
        volume_price_divergence=volume_price_divergence,
        high_volume_stall=high_volume_stall,
        relative_strength=rs,
        signals=signals,
    )
