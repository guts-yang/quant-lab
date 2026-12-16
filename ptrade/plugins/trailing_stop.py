"""高点回撤移动止盈插件（TrailingStopPlugin）。

核心逻辑：跟踪建仓以来的持仓最高价，当价格相对最高价回撤达到设定阈值（如 8%~10%）时
立即清仓锁利，并通过信号重置或冷却期防止急跌途中反复买回。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class TrailingStopConfig:
    enabled: bool = True
    drawdown_pct: float = 0.08
    reentry_mode: Literal["signal_reset", "cooldown"] = "signal_reset"
    cooldown_days: int = 5


@dataclass
class TrailingStopState:
    code: str | None = None
    peak_price: float = 0.0
    blocked_code: str | None = None
    cooldown_left: int = 0


class TrailingStopPlugin:
    """高点回撤移动止盈插件。"""

    name: str = "高点回撤移动止盈"

    def __init__(self, config: TrailingStopConfig | None = None) -> None:
        self.config = config or TrailingStopConfig()
        self.state = TrailingStopState()
        self.stop_count: int = 0

    def reset(self) -> None:
        self.state = TrailingStopState()
        self.stop_count = 0

    def on_open(self, code: str, entry_price: float) -> None:
        self.state.code = code
        self.state.peak_price = float(entry_price)

    def on_close(self, stopped: bool = False) -> None:
        closed_code = self.state.code
        self.state.code = None
        self.state.peak_price = 0.0
        if stopped:
            self.stop_count += 1
            self.state.blocked_code = closed_code
            if self.config.reentry_mode == "cooldown":
                self.state.cooldown_left = max(0, int(self.config.cooldown_days))

    def evaluate_holding(self, current_price: float | None) -> bool:
        """更新持仓最高价并判断是否触发高点回撤止盈。"""
        if not self.config.enabled or self.state.code is None:
            return False
        if current_price is None or current_price <= 0 or not math.isfinite(current_price):
            return False
        cur = float(current_price)
        if cur > self.state.peak_price:
            self.state.peak_price = cur
            return False
        if self.state.peak_price <= 0:
            return False
        dd = cur / self.state.peak_price - 1.0
        return dd <= -float(self.config.drawdown_pct)

    def filter_target(self, raw_target: str | None) -> str | None:
        if not self.config.enabled or self.state.blocked_code is None:
            return raw_target
        if self.config.reentry_mode == "signal_reset":
            if raw_target != self.state.blocked_code:
                self.state.blocked_code = None
                return raw_target
            return None
        if self.state.cooldown_left > 0:
            self.state.cooldown_left -= 1
            if raw_target == self.state.blocked_code:
                return None
            return raw_target
        self.state.blocked_code = None
        return raw_target
