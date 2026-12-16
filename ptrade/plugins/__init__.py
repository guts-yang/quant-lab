"""PTrade 策略可插拔风控与优化插件包。"""

from ptrade.plugins.safe_haven import BOND_ETF, GOLD_ETF, SafeHavenConfig, SafeHavenPlugin
from ptrade.plugins.smooth_trend import SmoothTrendConfig, SmoothTrendPlugin, annualized_slope_r2
from ptrade.plugins.trailing_stop import TrailingStopConfig, TrailingStopPlugin, TrailingStopState
from ptrade.plugins.triple_defense import PositionGuardState, TripleDefenseConfig, TripleDefensePlugin
from ptrade.plugins.vol_target import VolTargetConfig, VolTargetPlugin

__all__ = [
    "BOND_ETF",
    "GOLD_ETF",
    "PositionGuardState",
    "SafeHavenConfig",
    "SafeHavenPlugin",
    "SmoothTrendConfig",
    "SmoothTrendPlugin",
    "TrailingStopConfig",
    "TrailingStopPlugin",
    "TrailingStopState",
    "TripleDefenseConfig",
    "TripleDefensePlugin",
    "VolTargetConfig",
    "VolTargetPlugin",
    "annualized_slope_r2",
]
