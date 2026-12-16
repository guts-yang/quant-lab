"""波动率目标仓位插件（VolTargetPlugin）。

核心逻辑：按「目标年化波动率 / 标的近 N 日实现年化波动率」动态缩放仓位，
平时低波稳步上涨时接近满仓，暴涨尾声波动率飙升（如 2015、2024-10）时自动降仓控回撤。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

TRADING_DAYS_PER_YEAR = 252.0


@dataclass(frozen=True)
class VolTargetConfig:
    enabled: bool = True
    target_vol: float = 0.22
    vol_window: int = 20
    min_exposure: float = 0.20
    max_exposure: float = 1.0
    rebalance_threshold: float = 0.10


class VolTargetPlugin:
    """波动率目标仓位插件。"""

    name: str = "波动率目标仓位"

    def __init__(self, config: VolTargetConfig | None = None) -> None:
        self.config = config or VolTargetConfig()

    def realized_volatility(self, closes: Sequence[float]) -> float | None:
        """根据收盘价序列计算近 vol_window 日的年化实现波动率。"""
        window = int(self.config.vol_window)
        if len(closes) < window + 1 or window < 2:
            return None
        tail = [float(x) for x in closes[-(window + 1) :]]
        rets: list[float] = []
        for i in range(1, len(tail)):
            prev, cur = tail[i - 1], tail[i]
            if not (math.isfinite(prev) and math.isfinite(cur)) or prev <= 0 or cur <= 0:
                return None
            rets.append(cur / prev - 1.0)
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
        if var <= 0:
            return 0.0
        return math.sqrt(var * TRADING_DAYS_PER_YEAR)

    def target_exposure(
        self,
        closes: Sequence[float],
        current_exposure: float | None = None,
    ) -> float:
        """返回建议的目标仓位比例 [min_exposure, max_exposure]。"""
        if not self.config.enabled:
            return 1.0
        vol = self.realized_volatility(closes)
        if vol is None or vol <= 1e-8:
            desired = float(self.config.max_exposure)
        else:
            raw = float(self.config.target_vol) / vol
            desired = min(float(self.config.max_exposure), max(float(self.config.min_exposure), raw))

        if current_exposure is not None and current_exposure > 0:
            if abs(desired - current_exposure) < float(self.config.rebalance_threshold):
                return float(current_exposure)
        return desired
