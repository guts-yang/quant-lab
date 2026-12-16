"""避险资产轮动插件（SafeHavenPlugin）。

核心逻辑：引入低相关性避险资产（默认黄金 ETF 518880.SS、5 年期国债 ETF 511010.SS），
支持两种模式：
- fallback（空仓替代）：当原成长轮动信号为空仓时，改持当前动量最强且 > 门槛的避险 ETF。
- pool（全池竞争）：将避险 ETF 直接加入轮动池，与创业板、纳指同台竞争。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

GOLD_ETF = "518880.SS"
BOND_ETF = "511010.SS"
DEFAULT_DEFENSIVE_ETFS = (GOLD_ETF, BOND_ETF)


@dataclass(frozen=True)
class SafeHavenConfig:
    enabled: bool = True
    defensive_codes: tuple[str, ...] = DEFAULT_DEFENSIVE_ETFS
    mode: Literal["fallback", "pool"] = "fallback"
    min_momentum: float = 0.001


class SafeHavenPlugin:
    """避险资产轮动插件。"""

    name: str = "避险资产轮动"

    def __init__(self, config: SafeHavenConfig | None = None) -> None:
        self.config = config or SafeHavenConfig()

    def _best_defensive(self, returns: dict[str, float | None]) -> tuple[str | None, float]:
        best_code: str | None = None
        best_ret = float("-inf")
        for code in self.config.defensive_codes:
            val = returns.get(code)
            if val is None or not math.isfinite(val):
                continue
            if val > best_ret:
                best_ret = float(val)
                best_code = code
        if best_code is None or best_ret <= float(self.config.min_momentum):
            return None, float("-inf")
        return best_code, best_ret

    def resolve_target(
        self,
        raw_target: str | None,
        returns: dict[str, float | None],
    ) -> str | None:
        """结合避险资产动量修正目标持仓。"""
        if not self.config.enabled:
            return raw_target

        best_def, best_def_ret = self._best_defensive(returns)
        if self.config.mode == "fallback":
            return raw_target if raw_target is not None else best_def

        # pool 模式：若避险标的动量高于原目标（或原目标为空仓），切换到避险标的
        if raw_target is None:
            return best_def
        raw_ret = returns.get(raw_target)
        if best_def is not None and (raw_ret is None or not math.isfinite(raw_ret) or best_def_ret > raw_ret):
            return best_def
        return raw_target
