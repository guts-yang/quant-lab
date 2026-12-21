"""PulseN 盘前交易计划风控计算与自动预填模块。"""

from __future__ import annotations

from pulseN.models import NStructure, PlanRiskMetrics, StopLossType, TakeProfitType, TradePlan


def calculate_plan_risk(plan: TradePlan) -> PlanRiskMetrics:
    """根据计划价位、单笔最大亏损和仓位上限，自动计算风险金额、最大股数（按 100 股整手）与盈亏比。"""
    entry = float(plan.entry_price)
    stop = float(plan.stop_price)
    if entry <= 0:
        raise ValueError("介入价 entry_price 必须大于 0")
    if stop <= 0:
        raise ValueError("止损价 stop_price 必须大于 0")
    if stop >= entry:
        raise ValueError("做多计划的止损价 stop_price 必须严格低于介入价 entry_price")

    risk_per_share = entry - stop
    stop_distance_pct = risk_per_share / entry

    up_mult = max(float(plan.upward_multiplier), 0.1)
    down_mult = max(float(plan.downward_multiplier), 0.1)
    upward_target = round(entry + risk_per_share * up_mult, 4)
    downward_alert = round(max(entry - risk_per_share * down_mult, 0.01), 4)

    target = float(plan.target_price) if float(plan.target_price) > entry else upward_target
    reward_per_share = max(target - entry, 0.0)
    reward_distance_pct = reward_per_share / entry
    rr_ratio = reward_per_share / risk_per_share

    equity = max(float(plan.account_equity), 1.0)
    planned_pct = min(max(float(plan.planned_position_pct), 0.0), 1.0)
    max_loss_cap = max(float(plan.max_single_loss), 0.0)

    shares_by_risk = int((max_loss_cap / risk_per_share) // 100) * 100 if max_loss_cap > 0 else 0
    shares_by_cap = int(((equity * planned_pct) / entry) // 100) * 100
    max_shares = max(0, min(shares_by_risk, shares_by_cap))

    max_position_amount = round(max_shares * entry, 2)
    max_position_pct = round(max_position_amount / equity, 4)
    actual_max_loss = round(max_shares * risk_per_share, 2)

    return PlanRiskMetrics(
        entry_price=round(entry, 4),
        stop_price=round(stop, 4),
        target_price=round(target, 4),
        stop_distance_pct=round(stop_distance_pct, 4),
        reward_distance_pct=round(reward_distance_pct, 4),
        risk_reward_ratio=round(rr_ratio, 2),
        risk_per_share=round(risk_per_share, 4),
        max_loss_amount=actual_max_loss,
        max_shares=max_shares,
        max_position_amount=max_position_amount,
        max_position_pct=max_position_pct,
        upward_target_price=upward_target,
        downward_alert_price=downward_alert,
    )


def prefill_plan_from_structure(
    structure: NStructure,
    *,
    name: str = "",
    account_equity: float = 100000.0,
    max_single_loss: float = 2000.0,
) -> TradePlan:
    """基于识别出的 N 字结构自动生成一份可编辑的盘前计划草案。"""
    entry = structure.latest_close or structure.relay_price or 10.0
    raw_stop = structure.support_price or structure.n_low or round(entry * 0.94, 2)
    stop = round(min(raw_stop, entry * 0.96), 2)
    if stop >= entry:
        stop = round(entry * 0.95, 2)
    risk = entry - stop
    target = round(max(structure.resistance_price or 0.0, entry + risk * 2.0), 2)

    return TradePlan(
        symbol=structure.symbol or "600519.SH",
        name=name or structure.symbol,
        timeframe="1d",
        strategy_tag="N字接力",
        thesis=f"当前阶段：{structure.trend_stage}；信号：{', '.join(structure.signals) or '结构观察'}",
        trigger_condition=f"放量站稳接力位 {structure.relay_price or entry:.2f} 或突破压力位 {structure.resistance_price or target:.2f}",
        invalidation_condition=f"收盘有效跌破支撑/止损位 {stop:.2f}",
        entry_price=round(entry, 2),
        stop_price=stop,
        target_price=target,
        n_high=structure.n_high,
        n_low=structure.n_low,
        relay_price=structure.relay_price,
        support_price=structure.support_price,
        resistance_price=structure.resistance_price,
        account_equity=account_equity,
        planned_position_pct=0.25,
        upward_multiplier=2.0,
        downward_multiplier=1.0,
        max_single_loss=max_single_loss,
        stop_loss_type=StopLossType.LEFT_SIDE,
        take_profit_type=TakeProfitType.STAGED_TRIM,
    )
