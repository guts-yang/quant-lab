"""PulseN 盘后复盘模块：计划与实际成交对比、偏差标记与结构化 Markdown 报告生成。"""

from __future__ import annotations

import uuid
from typing import Any

from pulseN.models import (
    RULE_ENGINE_VERSION,
    DailyReview,
    ExecutionState,
    MarketSentiment,
    PlanStatus,
    RuleEvent,
    TradeExecution,
    TradePlan,
    now_shanghai_iso,
)


def compare_plan_and_executions(
    plans: list[TradePlan],
    executions: list[TradeExecution],
    rule_events: list[RuleEvent] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """对比盘前计划与实际成交，自动标记计划外交易、漏单、提前止损与未执行止损。"""
    events = rule_events or []
    plan_by_id = {p.plan_id: p for p in plans if p.plan_id}
    plan_by_symbol = {p.symbol: p for p in plans}

    deviation_counts = {
        "计划外交易": 0,
        "漏单": 0,
        "提前止损": 0,
        "未执行止损": 0,
    }
    rows: list[dict[str, Any]] = []

    executed_symbols_buy = {e.symbol for e in executions if e.side == "BUY"}
    executed_symbols_sell = {e.symbol for e in executions if e.side == "SELL"}

    # 1. 检查每一笔成交是否符合计划
    for ex in executions:
        matched_plan = plan_by_id.get(ex.plan_id or "") or plan_by_symbol.get(ex.symbol)
        flags: list[str] = list(ex.deviation_tags)
        if matched_plan is None or not ex.followed_plan:
            if "计划外交易" not in flags:
                flags.append("计划外交易")
                deviation_counts["计划外交易"] += 1
        elif ex.side == "SELL" and ex.pnl is not None and ex.pnl < 0 and matched_plan.stop_price > 0:
            if ex.price > matched_plan.stop_price * 1.005:
                if "提前止损" not in flags:
                    flags.append("提前止损")
                    deviation_counts["提前止损"] += 1

        rows.append(
            {
                "symbol": ex.symbol,
                "name": ex.name or (matched_plan.name if matched_plan else ex.symbol),
                "side": ex.side,
                "trade_time": ex.trade_time,
                "price": ex.price,
                "shares": ex.shares,
                "pnl": ex.pnl,
                "plan_entry": matched_plan.entry_price if matched_plan else None,
                "plan_stop": matched_plan.stop_price if matched_plan else None,
                "deviations": flags,
                "subjective_tags": list(ex.subjective_tags),
            }
        )

    # 2. 检查漏单（已触发的计划但无买入成交）
    for plan in plans:
        if plan.status == PlanStatus.TRIGGERED and plan.symbol not in executed_symbols_buy:
            deviation_counts["漏单"] += 1
            rows.append(
                {
                    "symbol": plan.symbol,
                    "name": plan.name or plan.symbol,
                    "side": "MISSED",
                    "trade_time": plan.updated_at,
                    "price": None,
                    "shares": 0,
                    "pnl": None,
                    "plan_entry": plan.entry_price,
                    "plan_stop": plan.stop_price,
                    "deviations": ["漏单"],
                    "subjective_tags": [],
                }
            )

    # 3. 检查未执行止损（触发止损事件但既未标记 EXECUTED 也无卖出成交）
    for evt in events:
        if evt.category == "stop_loss" and evt.execution_state != ExecutionState.EXECUTED:
            if evt.symbol not in executed_symbols_sell:
                deviation_counts["未执行止损"] += 1
                rows.append(
                    {
                        "symbol": evt.symbol,
                        "name": evt.symbol,
                        "side": "STOP_UNEXECUTED",
                        "trade_time": evt.trigger_time,
                        "price": evt.input_snapshot.get("close"),
                        "shares": 0,
                        "pnl": None,
                        "plan_entry": evt.input_snapshot.get("entry_price"),
                        "plan_stop": evt.input_snapshot.get("stop_price"),
                        "deviations": ["未执行止损"],
                        "subjective_tags": [],
                    }
                )

    return rows, deviation_counts


def generate_daily_review(
    *,
    trade_date: str,
    sentiment: MarketSentiment,
    plans: list[TradePlan],
    executions: list[TradeExecution],
    rule_events: list[RuleEvent] | None = None,
    subjective_tags: list[str] | None = None,
    notes: str = "",
    tomorrow_plan: str = "",
    params_snapshot: dict[str, Any] | None = None,
    version: int = 1,
) -> DailyReview:
    """汇总大盘情绪、计划对比、偏差统计与主观笔记，生成带规则版本快照的 Markdown 每日复盘。"""
    plan_vs_actual, deviation_counts = compare_plan_and_executions(plans, executions, rule_events)
    tags = list(subjective_tags or [])
    snapshot = dict(params_snapshot or {})
    market_summary = {
        "trade_date": sentiment.trade_date,
        "regime": sentiment.regime,
        "limit_up_count": sentiment.limit_up_count,
        "limit_down_count": sentiment.limit_down_count,
        "limit_break_count": sentiment.limit_break_count,
        "seal_rate": sentiment.seal_rate,
        "max_lianban": sentiment.max_lianban,
        "benchmark_code": sentiment.benchmark_code,
        "benchmark_change_pct": sentiment.benchmark_change_pct,
        "data_status": sentiment.status.value,
    }

    lines = [
        f"# PulseN 每日复盘报告（{trade_date} · v{version}）",
        "",
        "> 声明：本报告仅用于个人交易记录与复盘统计，不构成投资建议。",
        "",
        "## 一、市场情绪与环境",
        f"- 市场定性：**{sentiment.regime}**（数据源状态：`{sentiment.status.value}`）",
        f"- 基准指数（{sentiment.benchmark_code}）：{sentiment.benchmark_change_pct * 100:+.2f}%",
        f"- 涨停：{sentiment.limit_up_count} 家 | 跌停：{sentiment.limit_down_count} 家 | 炸板：{sentiment.limit_break_count} 家 | 封板率：{sentiment.seal_rate * 100:.1f}% | 最高连板：{sentiment.max_lianban} 板",
        "",
        "## 二、计划执行与偏差汇总",
        f"- 计划外交易：{deviation_counts['计划外交易']} 笔",
        f"- 漏单：{deviation_counts['漏单']} 笔",
        f"- 提前止损：{deviation_counts['提前止损']} 笔",
        f"- 未执行止损：{deviation_counts['未执行止损']} 笔",
        "",
    ]

    if plan_vs_actual:
        lines.append("| 标的 | 动作 | 成交/现价 | 计划介入 | 计划止损 | 盈亏 | 偏差标记 |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for row in plan_vs_actual:
            p_str = f"{row['price']:.2f}" if row["price"] is not None else "-"
            e_str = f"{row['plan_entry']:.2f}" if row["plan_entry"] is not None else "-"
            s_str = f"{row['plan_stop']:.2f}" if row["plan_stop"] is not None else "-"
            pnl_str = f"{row['pnl']:+.2f}" if row["pnl"] is not None else "-"
            dev_str = ", ".join(row["deviations"]) or "按计划执行"
            lines.append(
                f"| {row['symbol']} {row['name']} | {row['side']} | {p_str} | {e_str} | {s_str} | {pnl_str} | {dev_str} |"
            )
    else:
        lines.append("- 今日暂无成交或计划偏差记录。")

    lines.extend(
        [
            "",
            "## 三、主观状态与复盘笔记",
            f"- 主观标签：{', '.join(tags) if tags else '无'}",
            f"- 复盘笔记：{notes.strip() or '（待补充）'}",
            "",
            "## 四、明日计划",
            tomorrow_plan.strip() or "（待补充）",
            "",
            "## 五、审计快照",
            f"- 规则引擎版本：`{RULE_ENGINE_VERSION}`",
            f"- 数据时间：`{sentiment.data_timestamp}`",
            f"- 生成时间：`{now_shanghai_iso()}`",
        ]
    )

    return DailyReview(
        review_id=f"rev_{uuid.uuid4().hex[:12]}",
        trade_date=trade_date,
        version=version,
        market_summary=market_summary,
        plan_vs_actual=plan_vs_actual,
        deviation_counts=deviation_counts,
        subjective_tags=tags,
        notes=notes,
        tomorrow_plan=tomorrow_plan,
        rule_engine_version=RULE_ENGINE_VERSION,
        data_timestamp=sentiment.data_timestamp,
        params_snapshot=snapshot,
        markdown_content="\n".join(lines),
    )
