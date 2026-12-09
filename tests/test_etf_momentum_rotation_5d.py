"""平安证券配置 + 5日低频换仓/每日避险出场策略单元测试。"""

from __future__ import annotations

import pandas as pd
import pytest

from backtest.etf_rotation_5d_verify import run_5d_backtest
from core.account import load_account, order_cost
from ptrade.etf_momentum_rotation import CHINEXT_ETF, NASDAQ_ETF, SH_INDEX
from ptrade.etf_momentum_rotation_5d import decide_5d_target


def test_pingan_account_yaml_loads_a_share_rate():
    account = load_account("config/pingan_account.yaml")
    assert account.broker == "平安证券"
    stock = account.schedule("a_share")
    assert stock.commission.applied_rate == pytest.approx(0.001035)
    # 2万元买入：佣金 20.7 + 过户费 0.2 = 20.9
    assert order_cost(20_000, stock, "buy") == pytest.approx(20.9)
    # 2万元卖出：佣金 20.7 + 过户费 0.2 + 印花税 20.0 = 40.9
    assert order_cost(20_000, stock, "sell") == pytest.approx(40.9)


def test_decide_5d_target_cadence_and_same_day_cash_exit():
    # 首次允许开仓并记录调仓日
    target, last = decide_5d_target(10, CHINEXT_ETF, None, None, interval=5)
    assert (target, last) == (CHINEXT_ETF, 10)

    # 非调仓日（第 12 日）：想互换到纳指 -> 保持原持仓不动
    target, last = decide_5d_target(12, NASDAQ_ETF, CHINEXT_ETF, 10, interval=5)
    assert (target, last) == (CHINEXT_ETF, 10)

    # 非调仓日（第 13 日）：触发空仓 -> 当天立即转空仓，且不重置调仓日
    target, last = decide_5d_target(13, None, CHINEXT_ETF, 10, interval=5)
    assert (target, last) == (None, 10)

    # 仍未满 5 日（第 14 日）：空仓想新开仓 -> 继续空仓等待
    target, last = decide_5d_target(14, CHINEXT_ETF, None, 10, interval=5)
    assert (target, last) == (None, 10)

    # 满 5 日（第 15 日）：允许新开仓或互换
    target, last = decide_5d_target(15, NASDAQ_ETF, None, 10, interval=5)
    assert (target, last) == (NASDAQ_ETF, 15)


def test_run_5d_backtest_reduces_orders_on_synthetic_data():
    dates = pd.bdate_range("2024-01-01", periods=40)
    # 合成来回切换的行情
    cyb = [1.0 + 0.02 * (i % 4) + 0.005 * i for i in range(40)]
    ndx = [1.0 + 0.02 * ((i + 2) % 4) + 0.005 * i for i in range(40)]
    sh = [1.0] * 40
    panel = pd.DataFrame({CHINEXT_ETF: cyb, NASDAQ_ETF: ndx, SH_INDEX: sh}, index=dates)

    etf_fee = load_account().schedule("etf")
    res_1d = run_5d_backtest(panel, dates[5], dates[-1], capital=20_000, schedule=etf_fee, lookback_days=3, interval=1)
    res_5d = run_5d_backtest(panel, dates[5], dates[-1], capital=20_000, schedule=etf_fee, lookback_days=3, interval=5)
    assert res_5d.orders <= res_1d.orders
    assert res_5d.total_fees <= res_1d.total_fees
