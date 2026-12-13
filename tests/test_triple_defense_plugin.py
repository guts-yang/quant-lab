"""三防线风控盾（TripleDefensePlugin）与回测插件挂接单元测试。"""

from __future__ import annotations

import pandas as pd

from backtest.etf_rotation_verify import run_rotation_backtest
from ptrade.etf_momentum_rotation import CHINEXT_ETF, NASDAQ_ETF, SH_INDEX, plan_rotation_orders
from ptrade.plugins.triple_defense import TripleDefenseConfig, TripleDefensePlugin


def test_target_exposure_from_risk_budget():
    # 亏损上限 5%，铁底 5% -> 满仓 100%
    full = TripleDefensePlugin(TripleDefenseConfig(max_risk_pct=0.05, hard_stop_pct=0.05))
    assert full.target_exposure(entry_price=10.0, support_price=None) == 1.0

    # 亏损上限 2.5%，铁底 5% -> 反推 50% 仓位
    half = TripleDefensePlugin(TripleDefenseConfig(max_risk_pct=0.025, hard_stop_pct=0.05))
    assert abs(half.target_exposure(entry_price=10.0, support_price=None) - 0.5) < 1e-12

    # 自定义支撑距离 4% 比 5% 更紧 -> 2.5% / 4% = 62.5%
    assert abs(half.target_exposure(entry_price=10.0, support_price=9.6) - 0.625) < 1e-12

    # 仓位上限不超过 100%
    orders = plan_rotation_orders(CHINEXT_ETF, {}, {CHINEXT_ETF: 2.0}, cash=10_000.0, exposure=0.5)
    assert orders == [(CHINEXT_ETF, 2400)]


def test_compute_support_level_uses_strongest_bull_candle_bottom():
    plugin = TripleDefensePlugin(TripleDefenseConfig(support_lookback=5))
    # 第 3 根 K 线涨幅最大（10.0 -> 11.0，+10%），底边为 10.0
    opens = [9.5, 9.8, 10.0, 10.8, 10.9]
    closes = [9.7, 9.9, 11.0, 10.7, 11.1]
    assert plugin.compute_support_level(opens, closes, entry_price=11.1) == 10.0

    # 若全部为阴线则返回 None
    assert plugin.compute_support_level([10.0, 9.9], [9.8, 9.7], entry_price=9.7) is None


def test_three_layer_stops_and_reentry_guards():
    # 第一层：右侧跌破 2.5% -> 当日标记，次日清仓
    p1 = TripleDefensePlugin(TripleDefenseConfig(right_fail_pct=0.025, hard_stop_pct=0.05, reentry_mode="signal_reset"))
    p1.on_open(CHINEXT_ETF, entry_price=10.0, support_price=None)
    assert p1.evaluate_holding(9.8) == (False, None)
    assert p1.evaluate_holding(9.74) == (False, "L1_pending_next_day")
    assert p1.evaluate_holding(9.9) == (True, "L1_right_fail_next_day")
    p1.on_close("L1_right_fail_next_day")
    assert p1.stop_counts["L1_right_fail_next_day"] == 1
    # 信号重置模式下，同标的继续被拦截，直到原信号切换或转空
    assert p1.filter_target(CHINEXT_ETF) is None
    assert p1.filter_target(None) is None
    assert p1.filter_target(CHINEXT_ETF) == CHINEXT_ETF

    # 第二层：跌破自定义底边支撑 -> 当日立即清仓
    p2 = TripleDefensePlugin(TripleDefenseConfig(right_fail_pct=0.025, hard_stop_pct=0.05, reentry_mode="cooldown", cooldown_days=2))
    p2.on_open(CHINEXT_ETF, entry_price=10.0, support_price=9.85)
    assert p2.evaluate_holding(9.80) == (True, "L2_support_break")
    p2.on_close("L2_support_break")
    assert p2.stop_counts["L2_support_break"] == 1
    assert p2.filter_target(CHINEXT_ETF) is None
    assert p2.filter_target(CHINEXT_ETF) is None
    assert p2.filter_target(CHINEXT_ETF) == CHINEXT_ETF

    # 第三层：5% 静态铁底 -> 无条件当日清仓
    p3 = TripleDefensePlugin(TripleDefenseConfig(right_fail_pct=0.025, hard_stop_pct=0.05))
    p3.on_open(NASDAQ_ETF, entry_price=10.0, support_price=9.0)
    assert p3.evaluate_holding(9.49) == (True, "L3_hard_5pct")


def test_backtest_with_triple_defense_plugin():
    dates = pd.bdate_range("2024-01-01", periods=25)
    # 创业板先上涨触发买入（入场价 1.08），次日直接跌破 5% 铁底（0.98 < 1.08*0.95）触发 L3 止损
    cyb = [1.0] * 6 + [1.08, 0.98, 0.98, 0.98] + [0.98] * 15
    ndx = [1.0] * 25
    sh = [1.0] * 25
    panel = pd.DataFrame({CHINEXT_ETF: cyb, NASDAQ_ETF: ndx, SH_INDEX: sh}, index=dates)
    ohlc_map = {
        CHINEXT_ETF: pd.DataFrame({"open": [v * 0.99 for v in cyb], "close": cyb}, index=dates),
        NASDAQ_ETF: pd.DataFrame({"open": ndx, "close": ndx}, index=dates),
    }

    plugin = TripleDefensePlugin(TripleDefenseConfig(enabled=True, max_risk_pct=0.05, hard_stop_pct=0.05))
    res = run_rotation_backtest(
        panel,
        start=dates[5],
        end=dates[-1],
        window_mode="trading_days",
        lookback=5,
        plugin=plugin,
        ohlc_map=ohlc_map,
    )
    assert sum(res.stop_counts.values()) >= 1
    assert res.equity["holding"].iloc[-1] == "CASH"
