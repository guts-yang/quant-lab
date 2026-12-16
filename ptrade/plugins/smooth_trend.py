"""平滑趋势过滤插件（SmoothTrendPlugin）。

核心逻辑：解决单一 21 日点对点涨幅的「基数效应」与震荡打脸，支持两种模式：
- slope_r2：对近 N 日对数价格做线性回归，按「年化斜率 × R²」排序，优先选择平滑上涨的趋势。
- multi_horizon：保留原 21 日排名，但要求短期（默认 10 日）与中期（21 日）动量共振为正才允许持有。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

TRADING_DAYS_PER_YEAR = 252.0


@dataclass(frozen=True)
class SmoothTrendConfig:
    enabled: bool = True
    mode: Literal["slope_r2", "multi_horizon"] = "slope_r2"
    lookback: int = 21
    short_lookback: int = 10
    min_score: float = 0.0
    min_short_momentum: float = 0.0


def annualized_slope_r2(closes: Sequence[float]) -> float | None:
    """计算对数价格序列的 年化斜率 × 拟合优度 R²。"""
    n = len(closes)
    if n < 3:
        return None
    ys: list[float] = []
    for v in closes:
        fv = float(v)
        if not math.isfinite(fv) or fv <= 0:
            return None
        ys.append(math.log(fv))

    x_mean = (n - 1) / 2.0
    y_mean = sum(ys) / n
    sxx = 0.0
    sxy = 0.0
    syy = 0.0
    for i, y in enumerate(ys):
        dx = i - x_mean
        dy = y - y_mean
        sxx += dx * dx
        sxy += dx * dy
        syy += dy * dy
    if sxx <= 0:
        return None
    slope = sxy / sxx
    r2 = (sxy * sxy) / (sxx * syy) if syy > 1e-16 else 0.0
    annualized = math.exp(slope * TRADING_DAYS_PER_YEAR) - 1.0
    return annualized * r2


class SmoothTrendPlugin:
    """平滑趋势过滤插件。"""

    name: str = "平滑趋势过滤"

    def __init__(self, config: SmoothTrendConfig | None = None) -> None:
        self.config = config or SmoothTrendConfig()

    def select_target(
        self,
        price_windows: dict[str, Sequence[float]],
        raw_target: str | None,
        *,
        chinext_code: str,
        nasdaq_code: str,
        index_code: str,
    ) -> str | None:
        if not self.config.enabled:
            return raw_target

        if self.config.mode == "multi_horizon":
            if raw_target is None:
                return None
            series = price_windows.get(raw_target)
            short_lb = int(self.config.short_lookback)
            if series is None or len(series) < short_lb + 1:
                return None
            ref = float(series[-(short_lb + 1)])
            cur = float(series[-1])
            if ref <= 0 or cur <= 0:
                return None
            short_ret = cur / ref - 1.0
            return raw_target if short_ret > float(self.config.min_short_momentum) else None

        # slope_r2 模式：三标的按「年化斜率 × R²」横向比较
        scores: dict[str, float | None] = {}
        lb = int(self.config.lookback)
        for code in (chinext_code, nasdaq_code, index_code):
            series = price_windows.get(code)
            if series is None or len(series) < lb:
                return None
            scores[code] = annualized_slope_r2(series[-lb:])

        cyb = scores.get(chinext_code)
        ndx = scores.get(nasdaq_code)
        sh = scores.get(index_code)
        if cyb is None or ndx is None or sh is None:
            return None
        best = max(cyb, ndx, sh)
        if best <= float(self.config.min_score):
            return None
        if cyb > ndx and cyb > sh:
            return chinext_code
        if ndx > cyb and ndx > sh:
            return nasdaq_code
        return None
