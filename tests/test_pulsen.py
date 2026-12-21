"""PulseN 后端算法与存储离线测试（不访问网络）。"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from pulseN.analytics import compute_analytics
from pulseN.journal import compare_plan_and_executions, generate_daily_review
from pulseN.models import (
    AUTO_TRADING_ENABLED,
    RULE_ENGINE_VERSION,
    EventSeverity,
    ExecutionState,
    PlanStatus,
    ProviderStatus,
    StopLossType,
    TradeExecution,
    TradePlan,
    normalize_adjust,
    normalize_symbol,
)
from pulseN.n_structure import detect_n_structure
from pulseN.planner import calculate_plan_risk
from pulseN.providers import FuyaoMarketProvider, MockMarketProvider, ReadOnlyTradeProvider
from pulseN.rules import RuleEngine, mark_event_state
from pulseN.storage import PulseNStorage


def _make_bars(
    closes: list[float],
    *,
    opens: list[float] | None = None,
    highs: list[float] | None = None,
    lows: list[float] | None = None,
    volumes: list[float] | None = None,
    symbol: str = "600519.SH",
) -> pd.DataFrame:
    n = len(closes)
    dates = pd.bdate_range("2026-06-01", periods=n)
    o = opens if opens is not None else closes
    h = highs if highs is not None else [c * 1.015 for c in closes]
    l = lows if lows is not None else [c * 0.985 for c in closes]
    v = volumes if volumes is not None else [1_000_000.0] * n
    return pd.DataFrame(
        {
            "ts_code": [symbol] * n,
            "trade_date": dates,
            "open": o,
            "high": h,
            "low": l,
            "close": closes,
            "volume": v,
            "turnover": [c * vol for c, vol in zip(closes, v)],
        }
    )


def test_normalization_and_safety_boundaries():
    assert AUTO_TRADING_ENABLED is False
    assert normalize_symbol("600519") == "600519.SH"
    assert normalize_symbol("600519.SS") == "600519.SH"
    assert normalize_symbol("000001") == "000001.SZ"
    assert normalize_symbol("830799") == "830799.BJ"
    assert normalize_adjust("qfq") == "forward"
    assert normalize_adjust("bfq") == "backward"

    trade_provider = ReadOnlyTradeProvider()
    with pytest.raises(PermissionError):
        trade_provider.submit_order("600519.SH", "BUY", 100)


def test_fuyao_provider_normalizes_upstream_response(tmp_path: Path):
    class _StubFuyaoClient:
        def tickers_search(self, q, asset_type=None, limit=10):
            return [{"thscode": "600519.SH", "name": "贵州茅台", "exchange": "SH"}]

        def prices_historical(self, thscode, start_ms, end_ms, interval="1d", adjust="forward"):
            return [
                {
                    "date_ms": 1765987200000,  # 2025-12-18 CST
                    "open_price": 1500.0,
                    "high_price": 1530.0,
                    "low_price": 1490.0,
                    "close_price": 1520.0,
                    "volume": 20000,
                    "turnover": 30000000.0,
                }
            ]

        def index_prices_historical(self, thscode, start_ms, end_ms, interval="1d"):
            return [
                {
                    "date_ms": 1765987200000,
                    "open_price": 3900.0,
                    "high_price": 3950.0,
                    "low_price": 3890.0,
                    "close_price": 3930.0,
                    "volume": 5000000,
                    "turnover": 1.2e11,
                }
            ]

        def special_data_limit_up_statistics(self, date=None):
            return {
                "trade_date": "2026-12-18",
                "limit_up_count": 68,
                "limit_down_count": 5,
                "limit_break_count": 12,
                "max_consecutive_boards": 6,
            }

        def index_prices_snapshot(self, thscodes):
            return [{"thscode": "000300.SH", "last_price": 4040.0, "prev_price": 4000.0}]

    provider = FuyaoMarketProvider(
        cache_dir=tmp_path / "cache",
        min_interval_seconds=0.0,
        client_module=_StubFuyaoClient(),
    )
    hits = provider.search_symbols("600519")
    assert hits[0]["ts_code"] == "600519.SH"

    bars_res = provider.get_daily_bars("600519.SH", window_days=30, adjust="qfq")
    assert bars_res.status == ProviderStatus.ONLINE
    assert len(bars_res.bars) == 1
    assert bars_res.bars.iloc[0]["close"] == 1520.0

    # 二次读取命中本地缓存
    cached_res = provider.get_daily_bars("600519.SH", window_days=30, adjust="qfq")
    assert cached_res.status == ProviderStatus.CACHE

    sentiment = provider.get_market_sentiment()
    assert sentiment.status == ProviderStatus.ONLINE
    assert sentiment.limit_up_count == 68
    assert sentiment.regime == "进攻"


def test_n_structure_detection_on_mock_bars():
    mock = MockMarketProvider()
    stock = mock.get_daily_bars("600519.SH", window_days=180)
    bench = mock.get_index_daily_bars("000300.SH", window_days=180)
    struct = detect_n_structure(stock.bars, benchmark_bars=bench.bars)

    assert struct.symbol == "600519.SH"
    assert struct.n_low is not None and struct.n_high is not None
    assert struct.n_high > struct.n_low
    assert struct.relay_price is not None
    assert struct.support_price is not None
    assert struct.resistance_price is not None
    assert struct.relative_strength is not None


def test_plan_risk_calculator():
    plan = TradePlan(
        symbol="300750.SZ",
        entry_price=200.0,
        stop_price=190.0,
        target_price=225.0,
        account_equity=100000.0,
        planned_position_pct=0.50,
        max_single_loss=2000.0,
        upward_multiplier=2.5,
        downward_multiplier=1.0,
    )
    metrics = calculate_plan_risk(plan)
    assert metrics.risk_per_share == 10.0
    assert metrics.stop_distance_pct == 0.05
    assert metrics.risk_reward_ratio == 2.5
    # 单笔最大亏损 2000 / 10 = 200 股，同时受 50% 仓位(250股 -> 200股)约束
    assert metrics.max_shares == 200
    assert metrics.max_loss_amount == 2000.0
    assert metrics.max_position_amount == 40000.0

    with pytest.raises(ValueError):
        calculate_plan_risk(TradePlan(symbol="300750.SZ", entry_price=100.0, stop_price=105.0))


def test_rule_engine_golden_dynamic_stops_and_priority_merge():
    # 构造 30 根 K 线：前 25 根在 100 附近震荡，最后 5 根连续低点下移并跌破支撑 95
    closes = [100.0 + (i % 3) * 0.5 for i in range(25)] + [98.0, 96.5, 95.2, 93.0, 90.0]
    lows = [c - 1.0 for c in closes[:25]] + [97.0, 95.5, 94.0, 92.0, 89.0]
    bars = _make_bars(closes, lows=lows)
    struct = detect_n_structure(bars)

    plan = TradePlan(
        plan_id="pln_golden",
        symbol="600519.SH",
        entry_price=100.0,
        stop_price=95.0,
        support_price=95.0,
        resistance_price=105.0,
        max_single_loss=2000.0,
        stop_loss_type=StopLossType.LEFT_SIDE,
    )
    engine = RuleEngine()

    # 1. 关闭合并：应同时触发硬底线(100->90 * 300股 = 3000 >= 2000)、左侧止损(90 < 95)与惯性止损(连续3日低点下移且低于MA10)
    raw_events = engine.evaluate(
        bars, struct, plan=plan, position_shares=300, account_drawdown_pct=0.09, merge_by_priority=False
    )
    raw_ids = {e.rule_id for e in raw_events}
    assert {"STOP_HARD_FLOOR", "STOP_LEFT_SIDE", "STOP_INERTIA"}.issubset(raw_ids)
    assert all(e.execution_state == ExecutionState.SUGGESTED for e in raw_events)

    # 2. 开启风险优先级合并：多条止损只输出 1 条最高优先级的 STOP_HARD_FLOOR，并在 merged_rule_ids 中保留来源
    merged_events = engine.evaluate(
        bars, struct, plan=plan, position_shares=300, account_drawdown_pct=0.09, merge_by_priority=True
    )
    stop_merged = [e for e in merged_events if e.category == "stop_loss"]
    assert len(stop_merged) == 1
    assert stop_merged[0].rule_id == "STOP_HARD_FLOOR"
    assert stop_merged[0].severity == EventSeverity.MANUAL_CONFIRM
    assert set(stop_merged[0].merged_rule_ids) >= {"STOP_HARD_FLOOR", "STOP_LEFT_SIDE", "STOP_INERTIA"}

    # 3. 显式区分「建议」与「已执行」
    executed_evt = mark_event_state(stop_merged[0], ExecutionState.EXECUTED)
    assert stop_merged[0].execution_state == ExecutionState.SUGGESTED
    assert executed_evt.execution_state == ExecutionState.EXECUTED


def test_rule_engine_right_side_rebound_failure():
    # 前期跌破支撑 100，随后反抽至 100.2 附近受阻收阴回落到 97.5
    closes = [102.0] * 20 + [98.5, 99.0, 99.2, 97.5]
    opens = [102.0] * 20 + [100.5, 98.6, 99.0, 99.8]
    highs = [103.0] * 20 + [100.8, 99.6, 100.2, 100.1]
    lows = [101.0] * 20 + [98.0, 98.2, 98.5, 97.2]
    bars = _make_bars(closes, opens=opens, highs=highs, lows=lows)
    struct = detect_n_structure(bars)
    plan = TradePlan(
        plan_id="pln_right",
        symbol="600519.SH",
        entry_price=102.0,
        stop_price=96.0,
        support_price=100.0,
        max_single_loss=5000.0,
    )
    events = RuleEngine().evaluate(bars, struct, plan=plan, position_shares=100, merge_by_priority=False)
    assert any(e.rule_id == "STOP_RIGHT_SIDE" for e in events)


def test_journal_analytics_and_versioned_storage(tmp_path: Path):
    storage = PulseNStorage(db_path=tmp_path / "pulsen_test.db")

    # 计划版本管理 v1 -> v2
    plan = storage.save_plan(
        TradePlan(
            symbol="002594.SZ",
            name="比亚迪",
            entry_price=250.0,
            stop_price=238.0,
            target_price=280.0,
            status=PlanStatus.TRIGGERED,
        )
    )
    assert plan.version == 1
    plan.target_price = 285.0
    plan_v2 = storage.save_plan(plan)
    assert plan_v2.version == 2
    assert len(storage.list_plan_versions(plan.plan_id)) == 2

    # 成交与偏差对比 + 统计分析
    t1 = storage.save_execution(
        TradeExecution(
            exec_id="",
            plan_id=plan.plan_id,
            symbol="002594.SZ",
            side="SELL",
            trade_time="2026-12-16 14:20",
            price=268.0,
            shares=200,
            amount=53600.0,
            pnl=3600.0,
            holding_days=4.0,
            strategy_tag="N字接力",
            market_regime="进攻",
            sector="新能源",
            followed_plan=True,
            stop_executed=True,
        )
    )
    t2 = storage.save_execution(
        TradeExecution(
            exec_id="",
            plan_id=None,
            symbol="000001.SZ",
            side="SELL",
            trade_time="2026-12-18 10:15",
            price=11.2,
            shares=1000,
            amount=11200.0,
            pnl=-1200.0,
            holding_days=2.0,
            strategy_tag="盘中追高",
            market_regime="震荡",
            sector="银行",
            followed_plan=False,
            stop_executed=False,
        )
    )
    assert t1.exec_id and t2.exec_id

    _, dev_counts = compare_plan_and_executions([plan_v2], [t1, t2])
    assert dev_counts["计划外交易"] == 1
    assert dev_counts["漏单"] == 1  # plan 状态为 TRIGGERED 但无 BUY 成交

    sentiment = MockMarketProvider().get_market_sentiment("2026-12-18")
    rev = generate_daily_review(
        trade_date="2026-12-18",
        sentiment=sentiment,
        plans=[plan_v2],
        executions=[t1, t2],
        subjective_tags=["纪律执行良好"],
        notes="控制了回撤",
        tomorrow_plan="关注新能源接力机会",
    )
    saved_rev = storage.save_daily_review(rev)
    assert saved_rev.version == 1
    assert RULE_ENGINE_VERSION in saved_rev.markdown_content
    assert "PulseN 每日复盘报告" in saved_rev.markdown_content

    stats = compute_analytics([t1, t2], initial_equity=100000.0)
    assert stats.total_trades == 2
    assert stats.win_rate == 0.5
    assert stats.profit_loss_ratio == 3.0
    assert stats.expectancy == 1200.0
    assert stats.plan_adherence_rate == 0.5
    assert stats.stop_execution_rate == 0.5
    assert "按战法" in stats.grouped_stats
    assert '"plans"' in storage.export_json()
