"""PulseN 核心数据契约、枚举与标准化工具。

边界声明：PulseN 仅用于个人交易辅助、规则判断、风险提醒与复盘统计，
不自动下单（AUTO_TRADING_ENABLED 固定为 False），不构成投资建议。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

AUTO_TRADING_ENABLED: bool = False
TIMEZONE = ZoneInfo("Asia/Shanghai")
CURRENCY: str = "CNY"
RULE_ENGINE_VERSION: str = "1.0.0"

BAR_COLUMNS = ["ts_code", "trade_date", "open", "high", "low", "close", "volume", "turnover"]


class ProviderStatus(str, Enum):
    ONLINE = "ONLINE"
    CACHE = "CACHE"
    MOCK = "MOCK"
    DELAYED = "DELAYED"
    OFFLINE = "OFFLINE"


PROVIDER_STATUS_LABELS: dict[ProviderStatus, str] = {
    ProviderStatus.ONLINE: "同花顺在线",
    ProviderStatus.CACHE: "本地缓存",
    ProviderStatus.MOCK: "Mock 示例数据",
    ProviderStatus.DELAYED: "数据延迟",
    ProviderStatus.OFFLINE: "离线",
}


class StopLossType(str, Enum):
    LEFT_SIDE = "left_side"
    RIGHT_SIDE = "right_side"
    INERTIA = "inertia"
    FIXED_PRICE = "fixed_price"
    CYCLE_TURN = "cycle_turn"
    HARD_FLOOR = "hard_floor"


STOP_LOSS_LABELS: dict[StopLossType, str] = {
    StopLossType.LEFT_SIDE: "左侧止损（结构破坏/关键低点失守）",
    StopLossType.RIGHT_SIDE: "右侧止损（反弹失败/确认离场）",
    StopLossType.INERTIA: "惯性止损（趋势惯性消失/量价恶化）",
    StopLossType.FIXED_PRICE: "固定价格止损",
    StopLossType.CYCLE_TURN: "周期转差止损",
    StopLossType.HARD_FLOOR: "硬底线止损（最大亏损/回撤触达）",
}


class TakeProfitType(str, Enum):
    TARGET_PRICE = "target_price"
    STAGED_TRIM = "staged_trim"
    PROFIT_RETRACE = "profit_retrace"


TAKE_PROFIT_LABELS: dict[TakeProfitType, str] = {
    TakeProfitType.TARGET_PRICE: "目标位止盈",
    TakeProfitType.STAGED_TRIM: "逐级减仓止盈",
    TakeProfitType.PROFIT_RETRACE: "利润回吐止盈",
}


class EventSeverity(str, Enum):
    WARNING = "WARNING"
    TRIGGERED = "TRIGGERED"
    MANUAL_CONFIRM = "MANUAL_CONFIRM"


SEVERITY_LABELS: dict[EventSeverity, str] = {
    EventSeverity.WARNING: "预警",
    EventSeverity.TRIGGERED: "条件成立",
    EventSeverity.MANUAL_CONFIRM: "需要人工确认",
}


class ExecutionState(str, Enum):
    SUGGESTED = "SUGGESTED"
    CONFIRMED = "CONFIRMED"
    EXECUTED = "EXECUTED"
    DISMISSED = "DISMISSED"


EXECUTION_STATE_LABELS: dict[ExecutionState, str] = {
    ExecutionState.SUGGESTED: "止损/动作建议（未执行）",
    ExecutionState.CONFIRMED: "已人工确认",
    ExecutionState.EXECUTED: "已记录执行",
    ExecutionState.DISMISSED: "已忽略",
}


class PlanStatus(str, Enum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    TRIGGERED = "TRIGGERED"
    CLOSED = "CLOSED"
    INVALIDATED = "INVALIDATED"


SUBJECTIVE_TAG_PRESETS: tuple[str, ...] = (
    "纪律执行良好",
    "恐慌",
    "犹豫",
    "追高",
    "扛单",
    "提前止损",
    "重仓冲动",
    "耐心等待买点",
)


def now_shanghai_iso() -> str:
    return datetime.now(TIMEZONE).strftime("%Y-%m-%d %H:%M:%S CST")


def normalize_symbol(code: str) -> str:
    """统一股票代码格式为同花顺/研究侧标准（如 600519.SH / 000001.SZ / 830799.BJ）。"""
    raw = str(code or "").strip().upper()
    if not raw:
        raise ValueError("股票代码不能为空")
    if raw.endswith(".SS"):
        return f"{raw[:-3]}.SH"
    if "." in raw:
        body, market = raw.split(".", 1)
        if market in {"SH", "SZ", "BJ"} and len(body) == 6 and body.isdigit():
            return f"{body}.{market}"
        return raw
    if len(raw) == 6 and raw.isdigit():
        if raw.startswith(("5", "6", "9")):
            return f"{raw}.SH"
        if raw.startswith(("4", "8")):
            return f"{raw}.BJ"
        return f"{raw}.SZ"
    return raw


def normalize_adjust(adjust: str) -> str:
    """统一复权口径为同花顺 REST 参数：forward / backward / none。"""
    key = str(adjust or "forward").strip().lower()
    mapping = {
        "qfq": "forward",
        "forward": "forward",
        "bfq": "backward",
        "backward": "backward",
        "none": "none",
        "raw": "none",
    }
    if key not in mapping:
        raise ValueError(f"不支持的复权方式: {adjust}")
    return mapping[key]


@dataclass(frozen=True)
class MarketBarsResult:
    symbol: str
    name: str
    adjust: str
    bars: pd.DataFrame
    status: ProviderStatus
    source_label: str
    data_timestamp: str
    fetched_at: str
    message: str = ""


@dataclass(frozen=True)
class MarketSentiment:
    trade_date: str
    limit_up_count: int
    limit_down_count: int
    limit_break_count: int
    seal_rate: float
    max_lianban: int
    benchmark_code: str
    benchmark_change_pct: float
    regime: str
    status: ProviderStatus
    data_timestamp: str
    note: str = ""


@dataclass(frozen=True)
class NPivot:
    trade_date: str
    kind: str  # "low" | "high"
    price: float
    bar_index: int


@dataclass(frozen=True)
class NStructure:
    symbol: str
    asof_date: str
    pivots: list[NPivot]
    n_low: float | None
    n_high: float | None
    relay_price: float | None
    support_price: float | None
    resistance_price: float | None
    latest_close: float | None
    trend_stage: str
    volume_price_divergence: bool
    high_volume_stall: bool
    relative_strength: float | None
    signals: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class PlanRiskMetrics:
    entry_price: float
    stop_price: float
    target_price: float
    stop_distance_pct: float
    reward_distance_pct: float
    risk_reward_ratio: float
    risk_per_share: float
    max_loss_amount: float
    max_shares: int
    max_position_amount: float
    max_position_pct: float
    upward_target_price: float
    downward_alert_price: float


@dataclass
class TradePlan:
    symbol: str
    name: str = ""
    timeframe: str = "1d"
    strategy_tag: str = "N字接力"
    thesis: str = ""
    trigger_condition: str = ""
    invalidation_condition: str = ""
    entry_price: float = 0.0
    stop_price: float = 0.0
    target_price: float = 0.0
    n_high: float | None = None
    n_low: float | None = None
    relay_price: float | None = None
    support_price: float | None = None
    resistance_price: float | None = None
    account_equity: float = 100000.0
    planned_position_pct: float = 0.2
    upward_multiplier: float = 2.0
    downward_multiplier: float = 1.0
    max_single_loss: float = 2000.0
    stop_loss_type: StopLossType = StopLossType.LEFT_SIDE
    take_profit_type: TakeProfitType = TakeProfitType.STAGED_TRIM
    sector: str = ""
    market_regime: str = "震荡"
    status: PlanStatus = PlanStatus.ACTIVE
    version: int = 1
    plan_id: str = ""
    created_at: str = field(default_factory=now_shanghai_iso)
    updated_at: str = field(default_factory=now_shanghai_iso)
    notes: str = ""

    def __post_init__(self) -> None:
        self.symbol = normalize_symbol(self.symbol)
        if isinstance(self.stop_loss_type, str):
            self.stop_loss_type = StopLossType(self.stop_loss_type)
        if isinstance(self.take_profit_type, str):
            self.take_profit_type = TakeProfitType(self.take_profit_type)
        if isinstance(self.status, str):
            self.status = PlanStatus(self.status)


@dataclass(frozen=True)
class RuleDefinition:
    rule_id: str
    version: str
    name: str
    category: str
    timeframe: str
    input_fields: tuple[str, ...]
    params: dict[str, Any]
    condition_desc: str
    severity: EventSeverity
    suggested_action: str
    invalidation_desc: str
    priority: int  # 数值越大风险优先级越高


@dataclass
class RuleEvent:
    event_id: str
    rule_id: str
    rule_version: str
    symbol: str
    plan_id: str | None
    category: str
    severity: EventSeverity
    execution_state: ExecutionState
    priority: int
    trigger_time: str
    suggested_action: str
    reason: str
    invalidation_desc: str
    input_snapshot: dict[str, Any]
    merged_rule_ids: list[str] = field(default_factory=list)
    data_timestamp: str = ""


@dataclass
class TradeExecution:
    exec_id: str
    symbol: str
    side: str  # "BUY" | "SELL"
    trade_time: str
    price: float
    shares: int
    amount: float
    plan_id: str | None = None
    name: str = ""
    fee: float = 0.0
    pnl: float | None = None
    holding_days: float = 0.0
    strategy_tag: str = "N字接力"
    market_regime: str = "震荡"
    sector: str = ""
    stop_loss_type: str = StopLossType.LEFT_SIDE.value
    session_tag: str = "早盘"
    followed_plan: bool = True
    stop_executed: bool | None = None
    deviation_tags: list[str] = field(default_factory=list)
    subjective_tags: list[str] = field(default_factory=list)
    notes: str = ""

    def __post_init__(self) -> None:
        self.symbol = normalize_symbol(self.symbol)
        self.side = str(self.side).upper()


@dataclass
class DailyReview:
    review_id: str
    trade_date: str
    version: int
    market_summary: dict[str, Any]
    plan_vs_actual: list[dict[str, Any]]
    deviation_counts: dict[str, int]
    subjective_tags: list[str]
    notes: str
    tomorrow_plan: str
    rule_engine_version: str
    data_timestamp: str
    params_snapshot: dict[str, Any]
    markdown_content: str
    created_at: str = field(default_factory=now_shanghai_iso)


@dataclass(frozen=True)
class AnalyticsSummary:
    total_trades: int
    win_rate: float
    profit_loss_ratio: float
    expectancy: float
    avg_win: float
    avg_loss: float
    max_drawdown: float
    avg_holding_days: float
    stop_execution_rate: float
    plan_adherence_rate: float
    total_pnl: float
    equity_curve: pd.DataFrame
    grouped_stats: dict[str, pd.DataFrame]
