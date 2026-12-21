"""PulseN 声明式、参数化、可版本化规则引擎（关键位 + N 字结构 + 四类动态止损）。

核心约束：
1. 只输出规则判断、风险提醒与建议动作，绝不直接执行下单。
2. 明确区分「止损建议 (SUGGESTED)」与「已记录执行 (EXECUTED)」。
3. 多条风险规则同时触发时按风险优先级合并，避免重复刷屏。
4. 每条事件完整保存触发时间、输入快照、规则版本与触发原因。
"""

from __future__ import annotations

import uuid
from typing import Any

import pandas as pd

from pulseN.models import (
    RULE_ENGINE_VERSION,
    EventSeverity,
    ExecutionState,
    NStructure,
    RuleDefinition,
    RuleEvent,
    TradePlan,
    now_shanghai_iso,
)


def default_rule_definitions() -> list[RuleDefinition]:
    """返回第一版内置声明式规则清单（可按参数覆盖定制）。"""
    return [
        RuleDefinition(
            rule_id="STOP_HARD_FLOOR",
            version=RULE_ENGINE_VERSION,
            name="硬底线止损",
            category="stop_loss",
            timeframe="1d",
            input_fields=("latest_close", "entry_price", "position_shares", "max_single_loss", "account_drawdown_pct"),
            params={"max_account_drawdown_pct": 0.08},
            condition_desc="单笔浮亏达到最大允许亏损额，或总账户回撤触及硬底线阈值",
            severity=EventSeverity.MANUAL_CONFIRM,
            suggested_action="硬底线触发：建议立即人工确认并执行无条件风控离场",
            invalidation_desc="账户回撤回落且单笔亏损收窄至硬底线以内",
            priority=100,
        ),
        RuleDefinition(
            rule_id="STOP_LEFT_SIDE",
            version=RULE_ENGINE_VERSION,
            name="左侧动态止损",
            category="stop_loss",
            timeframe="1d",
            input_fields=("latest_close", "stop_price", "support_price", "n_low", "relative_strength"),
            params={"break_buffer_pct": 0.005, "weak_rs_threshold": -0.05},
            condition_desc="收盘有效跌破计划止损位/关键支撑位或 N 字起涨低点，结构破坏",
            severity=EventSeverity.MANUAL_CONFIRM,
            suggested_action="左侧结构破坏：建议人工确认按左侧止损计划减仓或离场",
            invalidation_desc="次日放量反包站回关键支撑位之上",
            priority=85,
        ),
        RuleDefinition(
            rule_id="STOP_RIGHT_SIDE",
            version=RULE_ENGINE_VERSION,
            name="右侧动态止损",
            category="stop_loss",
            timeframe="1d",
            input_fields=("bars", "support_price", "relay_price"),
            params={"rebound_fail_drop_pct": 0.015},
            condition_desc="跌破关键位后反抽无力、收阴回落且未能站回支撑/接力位，确认离场窗口",
            severity=EventSeverity.MANUAL_CONFIRM,
            suggested_action="右侧反弹失败确认：建议人工确认执行右侧止损离场",
            invalidation_desc="放量突破反抽高点并站稳关键支撑位",
            priority=80,
        ),
        RuleDefinition(
            rule_id="STOP_INERTIA",
            version=RULE_ENGINE_VERSION,
            name="惯性动态止损",
            category="stop_loss",
            timeframe="1d",
            input_fields=("bars", "high_volume_stall", "volume_price_divergence"),
            params={"lower_low_bars": 3, "ma_window": 10},
            condition_desc="趋势惯性消失：连续低点下移且跌破短期均线，或伴随量价结构恶化",
            severity=EventSeverity.TRIGGERED,
            suggested_action="趋势惯性衰减：建议收紧止损位或分批减仓防范转弱",
            invalidation_desc="重新创 5 日新高并伴随温和放量",
            priority=70,
        ),
        RuleDefinition(
            rule_id="KEY_LEVEL_BREAKOUT",
            version=RULE_ENGINE_VERSION,
            name="关键位突破",
            category="key_level",
            timeframe="1d",
            input_fields=("latest_close", "resistance_price", "n_high", "volume_ratio"),
            params={"min_volume_ratio": 1.2},
            condition_desc="收盘站上压力位/N字前高且量比达标",
            severity=EventSeverity.TRIGGERED,
            suggested_action="突破条件成立：结合盘前计划确认是否按接力/突破规则介入",
            invalidation_desc="跌回突破位下方形成假突破",
            priority=50,
        ),
        RuleDefinition(
            rule_id="VOLUME_PRICE_RISK",
            version=RULE_ENGINE_VERSION,
            name="量价背离/放量滞涨预警",
            category="structure",
            timeframe="1d",
            input_fields=("high_volume_stall", "volume_price_divergence"),
            params={},
            condition_desc="出现放量滞涨或缩量创新高顶背离信号",
            severity=EventSeverity.WARNING,
            suggested_action="量价结构预警：警惕短线派发，勿盲目追高并提高止损关注度",
            invalidation_desc="消化筹码后缩量企稳并再次健康放量突破",
            priority=40,
        ),
        RuleDefinition(
            rule_id="KEY_LEVEL_APPROACH",
            version=RULE_ENGINE_VERSION,
            name="接近关键支撑/压力位",
            category="key_level",
            timeframe="1d",
            input_fields=("latest_close", "support_price", "resistance_price", "relay_price"),
            params={"proximity_pct": 0.015},
            condition_desc="当前价格进入关键支撑位、接力位或压力位的预警缓冲区",
            severity=EventSeverity.WARNING,
            suggested_action="接近关键位：准备按盘前预案观察量能与分时承接",
            invalidation_desc="价格远离关键位缓冲区",
            priority=30,
        ),
    ]


class RuleEngine:
    """声明式规则评估引擎。"""

    def __init__(
        self,
        definitions: list[RuleDefinition] | None = None,
        param_overrides: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        base = definitions or default_rule_definitions()
        overrides = param_overrides or {}
        self.definitions: dict[str, RuleDefinition] = {}
        for item in base:
            merged_params = {**item.params, **overrides.get(item.rule_id, {})}
            self.definitions[item.rule_id] = RuleDefinition(
                rule_id=item.rule_id,
                version=item.version,
                name=item.name,
                category=item.category,
                timeframe=item.timeframe,
                input_fields=item.input_fields,
                params=merged_params,
                condition_desc=item.condition_desc,
                severity=item.severity,
                suggested_action=item.suggested_action,
                invalidation_desc=item.invalidation_desc,
                priority=item.priority,
            )

    def params_snapshot(self) -> dict[str, dict[str, Any]]:
        return {rid: dict(defn.params) for rid, defn in self.definitions.items()}

    def _make_event(
        self,
        defn: RuleDefinition,
        *,
        symbol: str,
        plan_id: str | None,
        reason: str,
        snapshot: dict[str, Any],
        data_timestamp: str,
    ) -> RuleEvent:
        return RuleEvent(
            event_id=f"evt_{uuid.uuid4().hex[:12]}",
            rule_id=defn.rule_id,
            rule_version=defn.version,
            symbol=symbol,
            plan_id=plan_id,
            category=defn.category,
            severity=defn.severity,
            execution_state=ExecutionState.SUGGESTED,
            priority=defn.priority,
            trigger_time=now_shanghai_iso(),
            suggested_action=defn.suggested_action,
            reason=reason,
            invalidation_desc=defn.invalidation_desc,
            input_snapshot=snapshot,
            merged_rule_ids=[defn.rule_id],
            data_timestamp=data_timestamp,
        )

    def evaluate(
        self,
        bars: pd.DataFrame,
        structure: NStructure,
        *,
        plan: TradePlan | None = None,
        position_shares: int = 0,
        account_drawdown_pct: float = 0.0,
        merge_by_priority: bool = True,
    ) -> list[RuleEvent]:
        """对单个标的执行全套规则评估，返回按风险优先级排序（可选合并）的事件列表。"""
        if bars is None or bars.empty or structure.latest_close is None:
            return []

        df = bars.copy()
        df["trade_date"] = pd.to_datetime(df["trade_date"])
        df = df.sort_values("trade_date").reset_index(drop=True)

        latest = df.iloc[-1]
        close = float(latest["close"])
        open_p = float(latest["open"])
        high_p = float(latest["high"])
        low_p = float(latest["low"])
        data_ts = df["trade_date"].iloc[-1].strftime("%Y-%m-%d")
        symbol = plan.symbol if plan is not None else structure.symbol
        plan_id = plan.plan_id if plan is not None and plan.plan_id else None

        vol_ma20 = float(df["volume"].iloc[-21:-1].mean()) if len(df) >= 21 and "volume" in df.columns else 0.0
        vol_ratio = float(latest["volume"]) / vol_ma20 if vol_ma20 > 0 and "volume" in df.columns else 1.0

        support = (plan.support_price if plan and plan.support_price else None) or structure.support_price
        resistance = (plan.resistance_price if plan and plan.resistance_price else None) or structure.resistance_price
        relay = (plan.relay_price if plan and plan.relay_price else None) or structure.relay_price
        stop_price = plan.stop_price if plan and plan.stop_price > 0 else support
        entry_price = plan.entry_price if plan and plan.entry_price > 0 else close

        base_snapshot: dict[str, Any] = {
            "trade_date": data_ts,
            "open": round(open_p, 4),
            "high": round(high_p, 4),
            "low": round(low_p, 4),
            "close": round(close, 4),
            "volume_ratio": round(vol_ratio, 3),
            "entry_price": round(entry_price, 4),
            "stop_price": round(stop_price, 4) if stop_price else None,
            "support_price": round(support, 4) if support else None,
            "resistance_price": round(resistance, 4) if resistance else None,
            "relay_price": round(relay, 4) if relay else None,
            "n_low": structure.n_low,
            "n_high": structure.n_high,
            "relative_strength": structure.relative_strength,
            "account_drawdown_pct": round(account_drawdown_pct, 4),
            "position_shares": position_shares,
        }

        raw_events: list[RuleEvent] = []

        # 1. 硬底线止损
        hard_def = self.definitions["STOP_HARD_FLOOR"]
        floating_loss = max(0.0, (entry_price - close) * max(position_shares, 0))
        max_loss_limit = plan.max_single_loss if plan and plan.max_single_loss > 0 else 0.0
        dd_limit = float(hard_def.params["max_account_drawdown_pct"])
        hit_loss = max_loss_limit > 0 and floating_loss >= max_loss_limit
        hit_dd = account_drawdown_pct >= dd_limit
        if hit_loss or hit_dd:
            parts = []
            if hit_loss:
                parts.append(f"单笔浮亏 {floating_loss:.2f} 元 >= 上限 {max_loss_limit:.2f} 元")
            if hit_dd:
                parts.append(f"总账户回撤 {account_drawdown_pct * 100:.2f}% >= 底线 {dd_limit * 100:.2f}%")
            raw_events.append(
                self._make_event(
                    hard_def,
                    symbol=symbol,
                    plan_id=plan_id,
                    reason="；".join(parts),
                    snapshot={**base_snapshot, "floating_loss": round(floating_loss, 2)},
                    data_timestamp=data_ts,
                )
            )

        # 2. 左侧动态止损（结构破坏 / 关键低点失守）
        left_def = self.definitions["STOP_LEFT_SIDE"]
        buf = float(left_def.params["break_buffer_pct"])
        key_floor = stop_price or support or structure.n_low
        if key_floor and close < key_floor * (1.0 - buf):
            extra = []
            if structure.n_low and close < structure.n_low:
                extra.append(f"同步跌破N字低点 {structure.n_low:.2f}")
            if structure.relative_strength is not None and structure.relative_strength <= float(
                left_def.params["weak_rs_threshold"]
            ):
                extra.append(f"相对强弱 {structure.relative_strength * 100:.1f}% 走弱")
            detail = f"收盘价 {close:.2f} 跌破关键止损/支撑位 {key_floor:.2f}"
            if extra:
                detail += "（" + "，".join(extra) + "）"
            raw_events.append(
                self._make_event(
                    left_def,
                    symbol=symbol,
                    plan_id=plan_id,
                    reason=detail,
                    snapshot=base_snapshot,
                    data_timestamp=data_ts,
                )
            )

        # 3. 右侧动态止损（反弹失败确认）
        right_def = self.definitions["STOP_RIGHT_SIDE"]
        if len(df) >= 4:
            ref_level = support or relay or stop_price
            drop_pct = float(right_def.params["rebound_fail_drop_pct"])
            recent3 = df.iloc[-4:-1]
            prior_broke = bool(ref_level and (recent3["close"] < ref_level).any())
            rebound_high = float(recent3["high"].max())
            failed_rebound = (
                ref_level is not None
                and prior_broke
                and high_p >= ref_level * 0.99
                and close < ref_level
                and close < open_p
                and close <= rebound_high * (1.0 - drop_pct)
            )
            if failed_rebound:
                raw_events.append(
                    self._make_event(
                        right_def,
                        symbol=symbol,
                        plan_id=plan_id,
                        reason=(
                            f"跌破关键位 {ref_level:.2f} 后反抽至 {high_p:.2f} 受阻，"
                            f"收阴于 {close:.2f}（较反抽高点回落 {(1 - close / rebound_high) * 100:.2f}%）"
                        ),
                        snapshot={**base_snapshot, "rebound_high": round(rebound_high, 4)},
                        data_timestamp=data_ts,
                    )
                )

        # 4. 惯性动态止损（趋势惯性消失 / 低点下移 / 量价恶化）
        inertia_def = self.definitions["STOP_INERTIA"]
        ll_bars = int(inertia_def.params["lower_low_bars"])
        ma_win = int(inertia_def.params["ma_window"])
        if len(df) >= max(ll_bars + 1, ma_win):
            recent_lows = df["low"].tail(ll_bars).to_numpy(dtype=float)
            consecutive_lower_lows = bool(all(recent_lows[i] < recent_lows[i - 1] for i in range(1, len(recent_lows))))
            ma_val = float(df["close"].tail(ma_win).mean())
            deteriorated = close < ma_val or structure.high_volume_stall or structure.volume_price_divergence
            if consecutive_lower_lows and deteriorated:
                raw_events.append(
                    self._make_event(
                        inertia_def,
                        symbol=symbol,
                        plan_id=plan_id,
                        reason=(
                            f"连续 {ll_bars} 日低点下移（最新低点 {low_p:.2f}），"
                            f"且收盘 {close:.2f} 弱于 {ma_win} 日均线 {ma_val:.2f}"
                        ),
                        snapshot={**base_snapshot, f"ma_{ma_win}": round(ma_val, 4)},
                        data_timestamp=data_ts,
                    )
                )

        # 5. 关键位突破
        brk_def = self.definitions["KEY_LEVEL_BREAKOUT"]
        if resistance and close > resistance and vol_ratio >= float(brk_def.params["min_volume_ratio"]):
            raw_events.append(
                self._make_event(
                    brk_def,
                    symbol=symbol,
                    plan_id=plan_id,
                    reason=f"放量突破压力位 {resistance:.2f}（收盘 {close:.2f}，量比 {vol_ratio:.2f}）",
                    snapshot=base_snapshot,
                    data_timestamp=data_ts,
                )
            )

        # 6. 量价背离 / 放量滞涨预警
        vp_def = self.definitions["VOLUME_PRICE_RISK"]
        if structure.high_volume_stall or structure.volume_price_divergence:
            tags = []
            if structure.high_volume_stall:
                tags.append("放量滞涨")
            if structure.volume_price_divergence:
                tags.append("量价顶背离")
            raw_events.append(
                self._make_event(
                    vp_def,
                    symbol=symbol,
                    plan_id=plan_id,
                    reason=f"检测到 {' / '.join(tags)} 信号，注意量价动能衰减",
                    snapshot=base_snapshot,
                    data_timestamp=data_ts,
                )
            )

        # 7. 接近关键位预警
        app_def = self.definitions["KEY_LEVEL_APPROACH"]
        prox = float(app_def.params["proximity_pct"])
        near_levels = []
        for label, level in (("支撑位", support), ("接力位", relay), ("压力位", resistance)):
            if level and level > 0 and abs(close - level) / level <= prox:
                near_levels.append(f"{label} {level:.2f}")
        if near_levels:
            raw_events.append(
                self._make_event(
                    app_def,
                    symbol=symbol,
                    plan_id=plan_id,
                    reason=f"现价 {close:.2f} 进入关键位 {prox * 100:.1f}% 缓冲区：{', '.join(near_levels)}",
                    snapshot=base_snapshot,
                    data_timestamp=data_ts,
                )
            )

        raw_events.sort(key=lambda e: e.priority, reverse=True)
        if not merge_by_priority or len(raw_events) <= 1:
            return raw_events

        return merge_events_by_priority(raw_events)


def merge_events_by_priority(events: list[RuleEvent]) -> list[RuleEvent]:
    """同标的/同计划同时触发多条止损规则时，按最高风险优先级合并为单条主事件，避免刷屏。"""
    stop_events = [e for e in events if e.category == "stop_loss"]
    other_events = [e for e in events if e.category != "stop_loss"]

    merged: list[RuleEvent] = []
    if stop_events:
        stop_events.sort(key=lambda e: e.priority, reverse=True)
        primary = stop_events[0]
        if len(stop_events) > 1:
            all_ids = [e.rule_id for e in stop_events]
            combined_reason = " | ".join(f"[{e.rule_id}] {e.reason}" for e in stop_events)
            primary = RuleEvent(
                event_id=primary.event_id,
                rule_id=primary.rule_id,
                rule_version=primary.rule_version,
                symbol=primary.symbol,
                plan_id=primary.plan_id,
                category=primary.category,
                severity=primary.severity,
                execution_state=primary.execution_state,
                priority=primary.priority,
                trigger_time=primary.trigger_time,
                suggested_action=primary.suggested_action,
                reason=combined_reason,
                invalidation_desc=primary.invalidation_desc,
                input_snapshot=primary.input_snapshot,
                merged_rule_ids=all_ids,
                data_timestamp=primary.data_timestamp,
            )
        merged.append(primary)

    merged.extend(other_events)
    merged.sort(key=lambda e: e.priority, reverse=True)
    return merged


def mark_event_state(event: RuleEvent, new_state: ExecutionState) -> RuleEvent:
    """明确区分「止损建议」与「人工确认 / 已记录执行 / 已忽略」。"""
    return RuleEvent(
        event_id=event.event_id,
        rule_id=event.rule_id,
        rule_version=event.rule_version,
        symbol=event.symbol,
        plan_id=event.plan_id,
        category=event.category,
        severity=event.severity,
        execution_state=new_state,
        priority=event.priority,
        trigger_time=event.trigger_time,
        suggested_action=event.suggested_action,
        reason=event.reason,
        invalidation_desc=event.invalidation_desc,
        input_snapshot=event.input_snapshot,
        merged_rule_ids=list(event.merged_rule_ids),
        data_timestamp=event.data_timestamp,
    )
