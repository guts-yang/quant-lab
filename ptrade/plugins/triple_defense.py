"""三防线风控盾（TripleDefensePlugin）：亏损上限反推仓位 + 三层止损防线。

设计原则：
1. 开仓前：由「单笔最大亏损上限 / 有效止损距离」反推目标仓位比例（上限 100%）。
2. 持仓中：由硬到软依次检查三层防线：
   - 第三层（静态铁底）：浮亏达到 5% 无条件当日清仓。
   - 第二层（自定义支撑底边）：不看公开均线，取入场前动量窗口内起涨标志阳线的底边，跌破即清仓。
   - 第一层（右侧动态失效）：跌破买入价 2%~3%（默认 2.5%）判定假突破，次日清仓。
3. 离场后：因插件止损离场后，通过信号重置或冷却期防止同标的次日反复回买。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class TripleDefenseConfig:
    enabled: bool = True
    mode: Literal["right", "left"] = "right"
    max_risk_pct: float = 0.05
    right_fail_pct: float = 0.025
    hard_stop_pct: float = 0.05
    support_lookback: int = 21
    reentry_mode: Literal["signal_reset", "cooldown"] = "signal_reset"
    cooldown_days: int = 5


@dataclass
class PositionGuardState:
    code: str | None = None
    entry_price: float = 0.0
    support_price: float | None = None
    pending_exit: bool = False
    blocked_code: str | None = None
    cooldown_left: int = 0


class TripleDefensePlugin:
    """三防线风控盾插件。纯 Python 状态机，无券商运行时依赖。"""

    name: str = "三防线风控盾"

    def __init__(self, config: TripleDefenseConfig | None = None) -> None:
        self.config = config or TripleDefenseConfig()
        self.state = PositionGuardState()
        self.stop_counts: dict[str, int] = {
            "L1_right_fail_next_day": 0,
            "L2_support_break": 0,
            "L3_hard_5pct": 0,
        }

    def reset(self) -> None:
        self.state = PositionGuardState()
        for key in self.stop_counts:
            self.stop_counts[key] = 0

    def compute_support_level(
        self,
        opens: Sequence[float],
        closes: Sequence[float],
        entry_price: float,
    ) -> float | None:
        """从入场前 K 线窗口提取起涨标志阳线的底边（实体开盘价）作为自定义支撑。

        不依赖 5/10/20 日均线或公开前低；只选择窗口内单日实体涨幅最大的阳线底边，
        且必须严格低于当前入场价，否则视为无有效支撑。
        """
        n = min(len(opens), len(closes))
        if n <= 0 or entry_price <= 0 or not math.isfinite(entry_price):
            return None

        best_gain = 0.0
        best_bottom: float | None = None
        start = max(0, n - self.config.support_lookback)
        for i in range(start, n):
            o = float(opens[i])
            c = float(closes[i])
            if not (math.isfinite(o) and math.isfinite(c)) or o <= 0 or c <= o:
                continue
            gain = c / o - 1.0
            if gain > best_gain and o < entry_price:
                best_gain = gain
                best_bottom = o
        return best_bottom

    def target_exposure(self, entry_price: float, support_price: float | None = None) -> float:
        """亏损上限 / 有效止损距离，反推目标仓位比例 [0.0, 1.0]。"""
        if not self.config.enabled:
            return 1.0
        if entry_price <= 0 or not math.isfinite(entry_price):
            return 0.0

        stop_distance = float(self.config.hard_stop_pct)
        if (
            support_price is not None
            and math.isfinite(support_price)
            and 0.0 < support_price < entry_price
        ):
            support_dist = 1.0 - float(support_price) / float(entry_price)
            stop_distance = min(stop_distance, max(float(self.config.right_fail_pct), support_dist))

        if stop_distance <= 0:
            return 0.0
        ratio = float(self.config.max_risk_pct) / stop_distance
        return min(1.0, max(0.0, ratio))

    def evaluate_holding(self, current_price: float | None) -> tuple[bool, str | None]:
        """评估当前持仓是否触发三层止损防线，返回 (是否今日立即清仓, 原因)。"""
        if not self.config.enabled or self.state.code is None:
            return False, None
        if current_price is None or current_price <= 0 or not math.isfinite(current_price):
            return False, None
        if self.state.entry_price <= 0:
            return False, None

        # 前一日第一层已判定假突破，今日无条件执行次日离场
        if self.state.pending_exit:
            return True, "L1_right_fail_next_day"

        pnl = float(current_price) / float(self.state.entry_price) - 1.0

        # 第三层：5% 静态铁底，无条件当日离场
        if pnl <= -float(self.config.hard_stop_pct):
            return True, "L3_hard_5pct"

        # 第二层：跌破自定义起涨 K 线底边支撑，当日离场
        if self.state.support_price is not None and float(current_price) < float(self.state.support_price):
            return True, "L2_support_break"

        # 第一层（右侧）：跌破买入价 2%~3%，确认失效，次日离场
        if self.config.mode == "right" and pnl <= -float(self.config.right_fail_pct):
            self.state.pending_exit = True
            return False, "L1_pending_next_day"

        return False, None

    def filter_target(self, raw_target: str | None) -> str | None:
        """止损离场后的防反复回买过滤器（信号重置或冷却期）。"""
        if not self.config.enabled or self.state.blocked_code is None:
            return raw_target

        if self.config.reentry_mode == "signal_reset":
            if raw_target != self.state.blocked_code:
                self.state.blocked_code = None
                return raw_target
            return None

        # cooldown 模式
        if self.state.cooldown_left > 0:
            self.state.cooldown_left -= 1
            if raw_target == self.state.blocked_code:
                return None
            return raw_target

        self.state.blocked_code = None
        return raw_target

    def on_open(self, code: str, entry_price: float, support_price: float | None = None) -> None:
        self.state.code = code
        self.state.entry_price = float(entry_price)
        self.state.support_price = float(support_price) if support_price is not None else None
        self.state.pending_exit = False

    def on_close(self, reason: str | None = None) -> None:
        closed_code = self.state.code
        self.state.code = None
        self.state.entry_price = 0.0
        self.state.support_price = None
        self.state.pending_exit = False

        if reason in self.stop_counts:
            self.stop_counts[reason] += 1
            self.state.blocked_code = closed_code
            if self.config.reentry_mode == "cooldown":
                self.state.cooldown_left = max(0, int(self.config.cooldown_days))
