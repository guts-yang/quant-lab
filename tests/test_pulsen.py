"""PulseN 后端算法与存储离线测试（不访问网络；所有上游字段与同花顺真实响应对齐）。"""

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
    MarketSentiment,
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
from pulseN.providers import FuyaoMarketProvider, ReadOnlyTradeProvider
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


def test_fuyao_provider_normalizes_real_upstream_schema(tmp_path: Path):
    class _StubFuyaoClient:
        def tickers_search(self, q, asset_type=None, limit=10):
            return [{"thscode": "600519.SH", "name": "贵州茅台", "exchange": "SH"}]

        def prices_historical(self, thscode, start_ms, end_ms, interval="1d", adjust="forward"):
            return [
                {
                    "date_ms": 1765987200000,
                    "open_price": 1500.0,
                    "high_price": 1530.0,
                    "low_price": 1490.0,
                    "close_price": 1520.0,
                    "volume": 20000,
                    "turnover": 30000000.0,
                }
            ]

        def prices_snapshot(self, thscodes):
            return [
                {
                    "thscode": "600519.SH",
                    "last_price": 1505.03,
                    "open_price": 1517.17,
                    "high_price": 1526.5,
                    "low_price": 1492.1,
                    "prev_price": 1516.44,
                    "volume": 2559031,
                    "turnover": 3859601000,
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
                "trade_date": "2026-12-21",
                "limit_up_stock_count": 80,
                "open_stock_count": 28,
                "seal_rate": 0.7407,
                "exact_boards": [
                    {"board_num": 4, "stock_count": 1},
                    {"board_num": 3, "stock_count": 5},
                ],
            }

        def special_data_limit_down_pool(self, *, date_ms=None, page=1, size=1):
            return {"pagination": {"total": 18, "pages": 18, "size": 1, "page": 1}, "item": []}

        def index_prices_snapshot(self, thscodes):
            return [{"thscode": "000300.SH", "last_price": 4040.0, "prev_price": 4000.0}]

    provider = FuyaoMarketProvider(
        cache_dir=tmp_path / "cache",
        min_interval_seconds=0.0,
        client_module=_StubFuyaoClient(),
    )
    hits = provider.search_symbols("600519")
    assert hits[0]["ts_code"] == "600519.SH"

    bars_res = provider.get_daily_bars("600519.SH", window_days=30, adjust="qfq", include_snapshot=True)
    assert bars_res.status == ProviderStatus.ONLINE
    assert len(bars_res.bars) == 2  # 历史 1 根 + 当日实时快照合并 1 根
    assert bars_res.bars.iloc[-1]["close"] == 1505.03

    # 二次读取命中本地缓存
    cached_res = provider.get_daily_bars("600519.SH", window_days=30, adjust="qfq")
    assert cached_res.status == ProviderStatus.CACHE

    sentiment = provider.get_market_sentiment()
    assert sentiment.status == ProviderStatus.ONLINE
    assert sentiment.limit_up_count == 80
    assert sentiment.limit_down_count == 18
    assert sentiment.limit_break_count == 28
    assert sentiment.max_lianban == 4
    assert sentiment.regime == "进攻"


def test_fuyao_provider_returns_offline_never_mock_on_error(tmp_path: Path):
    class _FailingClient:
        def prices_historical(self, *args, **kwargs):
            raise RuntimeError("network timeout")

        def special_data_limit_up_statistics(self, *args, **kwargs):
            raise RuntimeError("network timeout")

    provider = FuyaoMarketProvider(
        cache_dir=tmp_path / "cache",
        min_interval_seconds=0.0,
        client_module=_FailingClient(),
    )
    res = provider.get_daily_bars("600519.SH", window_days=30)
    assert res.status == ProviderStatus.OFFLINE
    assert res.bars.empty
    assert "network timeout" in res.message

    sent = provider.get_market_sentiment()
    assert sent.status == ProviderStatus.OFFLINE
    assert sent.regime == "离线"


def test_n_structure_detection_on_n_wave():
    # A(20) -> B(28) -> C(24) -> D(30) 标准 N 字波段
    wave = (
        [21.0, 20.8, 20.4, 20.0, 20.5, 21.2, 22.0, 23.0, 24.5, 26.0, 27.2, 28.0, 27.5, 26.6, 25.8, 24.8, 24.0, 24.4, 25.2, 26.3, 27.4, 28.6, 29.4, 30.0]
    )
    bench = [3800.0 + i * 2.0 for i in range(len(wave))]
    bars = _make_bars(wave)
    bench_bars = _make_bars(bench, symbol="000300.SH")
    struct = detect_n_structure(bars, benchmark_bars=bench_bars)

    assert struct.symbol == "600519.SH"
    assert struct.n_low is not None and struct.n_high is not None
    assert struct.n_high > struct.n_low
    assert struct.relay_price is not None
    assert struct.trend_stage == "N字突破主升"
    assert struct.relative_strength is not None and struct.relative_strength > 0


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
    assert metrics.max_shares == 200
    assert metrics.max_loss_amount == 2000.0
    assert metrics.max_position_amount == 40000.0

    with pytest.raises(ValueError):
        calculate_plan_risk(TradePlan(symbol="300750.SZ", entry_price=100.0, stop_price=105.0))


def test_rule_engine_golden_dynamic_stops_and_priority_merge():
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

    raw_events = engine.evaluate(
        bars, struct, plan=plan, position_shares=300, account_drawdown_pct=0.09, merge_by_priority=False
    )
    raw_ids = {e.rule_id for e in raw_events}
    assert {"STOP_HARD_FLOOR", "STOP_LEFT_SIDE", "STOP_INERTIA"}.issubset(raw_ids)
    assert all(e.execution_state == ExecutionState.SUGGESTED for e in raw_events)

    merged_events = engine.evaluate(
        bars, struct, plan=plan, position_shares=300, account_drawdown_pct=0.09, merge_by_priority=True
    )
    stop_merged = [e for e in merged_events if e.category == "stop_loss"]
    assert len(stop_merged) == 1
    assert stop_merged[0].rule_id == "STOP_HARD_FLOOR"
    assert stop_merged[0].severity == EventSeverity.MANUAL_CONFIRM
    assert set(stop_merged[0].merged_rule_ids) >= {"STOP_HARD_FLOOR", "STOP_LEFT_SIDE", "STOP_INERTIA"}

    executed_evt = mark_event_state(stop_merged[0], ExecutionState.EXECUTED)
    assert stop_merged[0].execution_state == ExecutionState.SUGGESTED
    assert executed_evt.execution_state == ExecutionState.EXECUTED


def test_rule_engine_right_side_rebound_failure():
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
    assert dev_counts["漏单"] == 1

    sentiment = MarketSentiment(
        trade_date="2026-12-21",
        limit_up_count=80,
        limit_down_count=18,
        limit_break_count=28,
        seal_rate=0.7407,
        max_lianban=4,
        benchmark_code="000300.SH",
        benchmark_change_pct=0.0086,
        regime="进攻",
        status=ProviderStatus.ONLINE,
        data_timestamp="2026-12-21 14:00:00 CST",
    )
    rev = generate_daily_review(
        trade_date="2026-12-21",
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
