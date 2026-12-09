"""创业板/纳指 ETF 动量轮动策略与回测引擎的单元测试。"""

from __future__ import annotations

import pandas as pd

from backtest.etf_rotation_verify import build_adjusted_series, run_rotation_backtest
from ptrade.etf_momentum_rotation import (
    CHINEXT_ETF,
    NASDAQ_ETF,
    SH_INDEX,
    compute_momentum,
    etf_lot_shares,
    plan_rotation_orders,
    round_etf_price,
    select_target,
    to_ptrade,
    to_research,
)


def test_code_conversion_and_etf_price_rounding():
    assert to_ptrade("513100.SH") == "513100.SS"
    assert to_ptrade("159915.SZ") == "159915.SZ"
    assert to_research("513100.SS") == "513100.SH"
    assert round_etf_price(1.2346) == 1.235
    assert round_etf_price(2.0004) == 2.0


def test_compute_momentum_and_select_target_boundaries():
    assert abs(compute_momentum(100.0, 105.0) - 0.05) < 1e-12
    assert compute_momentum(0.0, 100.0) is None
    assert compute_momentum(100.0, None) is None

    # 创业板最大且 > 0.1%
    assert select_target({CHINEXT_ETF: 0.05, NASDAQ_ETF: 0.02, SH_INDEX: 0.01}) == CHINEXT_ETF
    # 纳指最大且 > 0.1%
    assert select_target({CHINEXT_ETF: 0.01, NASDAQ_ETF: 0.03, SH_INDEX: 0.02}) == NASDAQ_ETF
    # 上证指数最大 -> 空仓
    assert select_target({CHINEXT_ETF: 0.02, NASDAQ_ETF: 0.03, SH_INDEX: 0.04}) is None
    # 恰好等于 0.1%（不满足严格 > 0.1%）-> 空仓
    assert select_target({CHINEXT_ETF: 0.001, NASDAQ_ETF: 0.0, SH_INDEX: -0.01}) is None
    # 全部为负 -> 空仓
    assert select_target({CHINEXT_ETF: -0.01, NASDAQ_ETF: -0.02, SH_INDEX: -0.03}) is None
    # 任一缺失 -> 空仓保护
    assert select_target({CHINEXT_ETF: 0.05, NASDAQ_ETF: None, SH_INDEX: 0.01}) is None


def test_plan_rotation_orders_sell_before_buy_and_limits():
    prices = {CHINEXT_ETF: 2.0, NASDAQ_ETF: 1.5}
    # 空仓买创业板，按 100 份整手取整
    shares = etf_lot_shares(cash=10_000.0, price=2.0)
    assert shares == 4900
    orders = plan_rotation_orders(CHINEXT_ETF, {}, prices, cash=10_000.0)
    assert orders == [(CHINEXT_ETF, 4900)]

    # 从创业板切换到纳指：先卖后买
    switch = plan_rotation_orders(NASDAQ_ETF, {CHINEXT_ETF: 5000}, prices, cash=500.0)
    assert switch[0] == (CHINEXT_ETF, 0)
    assert switch[1][0] == NASDAQ_ETF
    assert switch[1][1] > 0 and switch[1][1] % 100 == 0

    # 已持有目标 ETF 不重复下单
    assert plan_rotation_orders(CHINEXT_ETF, {CHINEXT_ETF: 5000}, prices, cash=100.0) == []

    # 涨停不买、跌停不卖
    blocked = plan_rotation_orders(
        NASDAQ_ETF,
        {CHINEXT_ETF: 5000},
        prices,
        cash=500.0,
        limit_state={CHINEXT_ETF: -1, NASDAQ_ETF: 1},
    )
    assert blocked == []


def test_build_adjusted_series_and_synthetic_backtest():
    dates = pd.bdate_range("2024-01-01", periods=30)
    daily = pd.DataFrame({"trade_date": dates, "close": [1.0] * 15 + [0.5] * 15})
    adj = pd.DataFrame({"trade_date": dates, "adj_factor": [1.0] * 15 + [2.0] * 15})
    series = build_adjusted_series(daily, adj)
    assert (series == 1.0).all()

    # 合成行情：前 10 日震荡，中间 10 日创业板大涨，后 10 日全部回落触发空仓
    cyb = [1.0] * 10 + [1.0 + 0.03 * i for i in range(1, 11)] + [1.3 - 0.04 * i for i in range(1, 11)]
    ndx = [1.0] * 30
    sh = [1.0] * 30
    panel = pd.DataFrame({CHINEXT_ETF: cyb, NASDAQ_ETF: ndx, SH_INDEX: sh}, index=dates)

    result = run_rotation_backtest(
        panel,
        start=dates[5],
        end=dates[-1],
        window_mode="trading_days",
        lookback=5,
    )
    assert not result.equity.empty
    assert len(result.trades) >= 1
    assert any(t.code == CHINEXT_ETF for t in result.trades)
    assert result.equity["holding"].iloc[-1] == "CASH"
    assert not result.annual.empty
