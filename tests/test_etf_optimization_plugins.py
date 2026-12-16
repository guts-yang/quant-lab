"""四大降回撤/优化插件单元测试。"""

from __future__ import annotations

import pandas as pd

from backtest.etf_plugins_benchmark import run_with_plugins
from ptrade.etf_momentum_rotation import CHINEXT_ETF, NASDAQ_ETF, SH_INDEX
from ptrade.plugins import (
    BOND_ETF,
    GOLD_ETF,
    SafeHavenConfig,
    SafeHavenPlugin,
    SmoothTrendConfig,
    SmoothTrendPlugin,
    TrailingStopConfig,
    TrailingStopPlugin,
    VolTargetConfig,
    VolTargetPlugin,
    annualized_slope_r2,
)


def test_vol_target_plugin_scales_exposure_inversely_with_volatility():
    plugin = VolTargetPlugin(VolTargetConfig(target_vol=0.20, vol_window=5, min_exposure=0.2, max_exposure=1.0))
    # 低波动序列 -> 接近满仓
    calm = [1.0, 1.002, 1.004, 1.003, 1.005, 1.007]
    assert plugin.target_exposure(calm) == 1.0
    # 剧烈波动序列 -> 自动压低仓位
    wild = [1.0, 1.08, 0.96, 1.07, 0.94, 1.06]
    exp = plugin.target_exposure(wild)
    assert 0.2 <= exp < 0.5
    # 小幅波动不触发再平衡阈值
    assert plugin.target_exposure(wild, current_exposure=exp + 0.03) == exp + 0.03


def test_trailing_stop_plugin_tracks_peak_and_blocks_reentry():
    plugin = TrailingStopPlugin(TrailingStopConfig(drawdown_pct=0.08, reentry_mode="signal_reset"))
    plugin.on_open(CHINEXT_ETF, 1.0)
    assert not plugin.evaluate_holding(1.20)  # 新高 1.20
    assert not plugin.evaluate_holding(1.12)  # 回撤 -6.67% 未触发
    assert plugin.evaluate_holding(1.10)  # 回撤 -8.33% 触发止盈
    plugin.on_close(stopped=True)
    assert plugin.stop_count == 1
    assert plugin.filter_target(CHINEXT_ETF) is None
    assert plugin.filter_target(None) is None
    assert plugin.filter_target(CHINEXT_ETF) == CHINEXT_ETF


def test_safe_haven_plugin_fallback_and_pool_modes():
    rets = {CHINEXT_ETF: -0.02, NASDAQ_ETF: -0.01, SH_INDEX: 0.01, GOLD_ETF: 0.04, BOND_ETF: 0.01}
    fb = SafeHavenPlugin(SafeHavenConfig(mode="fallback"))
    assert fb.resolve_target(None, rets) == GOLD_ETF
    assert fb.resolve_target(CHINEXT_ETF, {**rets, CHINEXT_ETF: 0.02}) == CHINEXT_ETF

    pool = SafeHavenPlugin(SafeHavenConfig(mode="pool"))
    assert pool.resolve_target(CHINEXT_ETF, {**rets, CHINEXT_ETF: 0.02}) == GOLD_ETF


def test_smooth_trend_plugin_slope_r2_and_multi_horizon():
    smooth_up = [1.0 * (1.01**i) for i in range(21)]
    choppy = [1.0 + (0.05 if i % 2 else -0.05) for i in range(21)]
    s_up = annualized_slope_r2(smooth_up)
    s_ch = annualized_slope_r2(choppy)
    assert s_up is not None and s_ch is not None and s_up > s_ch

    p_r2 = SmoothTrendPlugin(SmoothTrendConfig(mode="slope_r2", lookback=21))
    win = {CHINEXT_ETF: smooth_up, NASDAQ_ETF: choppy, SH_INDEX: [1.0] * 21}
    assert p_r2.select_target(win, CHINEXT_ETF, chinext_code=CHINEXT_ETF, nasdaq_code=NASDAQ_ETF, index_code=SH_INDEX) == CHINEXT_ETF

    # 多周期共振：短期回落时过滤掉买点
    short_down = [1.0] * 10 + [1.20 - 0.01 * i for i in range(11)]
    p_mh = SmoothTrendPlugin(SmoothTrendConfig(mode="multi_horizon", short_lookback=5))
    assert (
        p_mh.select_target(
            {CHINEXT_ETF: short_down, NASDAQ_ETF: [1.0] * 21, SH_INDEX: [1.0] * 21},
            CHINEXT_ETF,
            chinext_code=CHINEXT_ETF,
            nasdaq_code=NASDAQ_ETF,
            index_code=SH_INDEX,
        )
        is None
    )


def test_run_with_plugins_combined_smoke():
    dates = pd.bdate_range("2024-01-01", periods=35)
    panel = pd.DataFrame(
        {
            CHINEXT_ETF: [1.0] * 10 + [1.0 + 0.02 * i for i in range(1, 26)],
            NASDAQ_ETF: [1.0] * 35,
            SH_INDEX: [1.0] * 35,
            GOLD_ETF: [1.0 + 0.005 * i for i in range(35)],
            BOND_ETF: [1.0 + 0.001 * i for i in range(35)],
        },
        index=dates,
    )
    res = run_with_plugins(
        panel,
        start=dates[10],
        end=dates[-1],
        lookback=5,
        safe_haven=SafeHavenPlugin(SafeHavenConfig(mode="fallback")),
        vol_target=VolTargetPlugin(VolTargetConfig(target_vol=0.22, vol_window=5)),
    )
    assert not res.equity.empty
    assert res.metrics["cagr"] > 0
