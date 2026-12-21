"""PulseN：N 字战法 / 动态止损 / 全流程交易复盘辅助模块。"""

from pulseN.analytics import compute_analytics
from pulseN.journal import compare_plan_and_executions, generate_daily_review
from pulseN.models import (
    AUTO_TRADING_ENABLED,
    RULE_ENGINE_VERSION,
    AnalyticsSummary,
    DailyReview,
    EventSeverity,
    ExecutionState,
    MarketBarsResult,
    MarketSentiment,
    NPivot,
    NStructure,
    PlanRiskMetrics,
    PlanStatus,
    ProviderStatus,
    RuleDefinition,
    RuleEvent,
    StopLossType,
    TakeProfitType,
    TradeExecution,
    TradePlan,
    normalize_adjust,
    normalize_symbol,
)
from pulseN.n_structure import compute_relative_strength, detect_n_structure
from pulseN.planner import calculate_plan_risk, prefill_plan_from_structure
from pulseN.providers import (
    FuyaoMarketProvider,
    MarketDataProvider,
    ReadOnlyTradeProvider,
    TradeProvider,
    has_fuyao_credentials,
)
from pulseN.rules import RuleEngine, default_rule_definitions, mark_event_state, merge_events_by_priority
from pulseN.storage import PulseNStorage

__all__ = [
    "AUTO_TRADING_ENABLED",
    "RULE_ENGINE_VERSION",
    "AnalyticsSummary",
    "DailyReview",
    "EventSeverity",
    "ExecutionState",
    "FuyaoMarketProvider",
    "MarketBarsResult",
    "MarketDataProvider",
    "MarketSentiment",
    "NPivot",
    "NStructure",
    "PlanRiskMetrics",
    "PlanStatus",
    "ProviderStatus",
    "PulseNStorage",
    "ReadOnlyTradeProvider",
    "RuleDefinition",
    "RuleEvent",
    "RuleEngine",
    "StopLossType",
    "TakeProfitType",
    "TradeExecution",
    "TradePlan",
    "TradeProvider",
    "calculate_plan_risk",
    "compare_plan_and_executions",
    "compute_analytics",
    "compute_relative_strength",
    "default_rule_definitions",
    "detect_n_structure",
    "generate_daily_review",
    "has_fuyao_credentials",
    "mark_event_state",
    "merge_events_by_priority",
    "normalize_adjust",
    "normalize_symbol",
    "prefill_plan_from_structure",
]
