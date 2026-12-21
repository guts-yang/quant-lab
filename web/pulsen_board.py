"""PulseN（N 字战法 / 动态止损 / 全流程交易复盘）Streamlit 交互看板。"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

_ROOT = str(Path(__file__).resolve().parent.parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from pulseN.analytics import compute_analytics
from pulseN.journal import compare_plan_and_executions, generate_daily_review
from pulseN.models import (
    EXECUTION_STATE_LABELS,
    PROVIDER_STATUS_LABELS,
    RULE_ENGINE_VERSION,
    SEVERITY_LABELS,
    STOP_LOSS_LABELS,
    SUBJECTIVE_TAG_PRESETS,
    TAKE_PROFIT_LABELS,
    TIMEZONE,
    ExecutionState,
    NStructure,
    PlanStatus,
    ProviderStatus,
    StopLossType,
    TakeProfitType,
    TradeExecution,
    TradePlan,
)
from pulseN.n_structure import detect_n_structure
from pulseN.planner import calculate_plan_risk, prefill_plan_from_structure
from pulseN.providers import (
    PRESET_SYMBOLS,
    FuyaoMarketProvider,
    MockMarketProvider,
    has_fuyao_credentials,
)
from pulseN.rules import RuleEngine, default_rule_definitions
from pulseN.storage import PulseNStorage

_ADJUST_LABELS = {"forward": "前复权", "none": "不复权", "backward": "后复权"}
_WINDOW_OPTIONS = {"近 3 个月": 100, "近 6 个月": 180, "近 1 年": 365}


def _get_provider(use_mock_only: bool):
    if use_mock_only:
        return MockMarketProvider()
    return FuyaoMarketProvider(fallback_to_mock=True)


@st.cache_data(ttl=600, show_spinner=False)
def _cached_bars(symbol: str, window_days: int, adjust: str, use_mock_only: bool, nonce: int):
    provider = _get_provider(use_mock_only)
    stock_res = provider.get_daily_bars(
        symbol, window_days=window_days, adjust=adjust, force_refresh=nonce > 0
    )
    index_res = provider.get_index_daily_bars(
        "000300.SH", window_days=window_days, force_refresh=nonce > 0
    )
    return stock_res, index_res


@st.cache_data(ttl=300, show_spinner=False)
def _cached_sentiment(use_mock_only: bool, nonce: int):
    del nonce
    provider = _get_provider(use_mock_only)
    return provider.get_market_sentiment()


def _build_pulsen_kline_chart(
    bars: pd.DataFrame,
    structure: NStructure,
    *,
    stop_price: float | None = None,
) -> alt.LayerChart:
    """绘制带 N 字波段拐点、支撑/接力/压力/止损水平线的 Altair K 线图。"""
    df = bars.copy()
    df["date_str"] = pd.to_datetime(df["trade_date"]).dt.strftime("%Y-%m-%d")
    df["trend"] = df.apply(lambda r: "涨" if float(r["close"]) >= float(r["open"]) else "跌", axis=1)
    dates = df["date_str"].tolist()
    step = max(1, len(dates) // 10)
    tick_dates = dates[::step]
    if dates and dates[-1] not in tick_dates:
        tick_dates.append(dates[-1])

    y_min = float(df["low"].min()) * 0.97
    y_max = float(df["high"].max()) * 1.03
    x_enc = alt.X(
        "date_str:N",
        sort=dates,
        title="交易日",
        axis=alt.Axis(values=tick_dates, labelAngle=-35),
    )
    color_enc = alt.Color(
        "trend:N",
        scale=alt.Scale(domain=["涨", "跌"], range=["#d9534f", "#2e8b57"]),
        legend=None,
    )

    base = alt.Chart(df).encode(
        x=x_enc,
        tooltip=[
            alt.Tooltip("date_str:N", title="日期"),
            alt.Tooltip("open:Q", title="开盘", format=".2f"),
            alt.Tooltip("high:Q", title="最高", format=".2f"),
            alt.Tooltip("low:Q", title="最低", format=".2f"),
            alt.Tooltip("close:Q", title="收盘", format=".2f"),
            alt.Tooltip("volume:Q", title="成交量", format=",.0f"),
        ],
    )
    wick = base.mark_rule(size=1.2).encode(
        y=alt.Y("low:Q", title="价格", scale=alt.Scale(domain=[y_min, y_max])),
        y2="high:Q",
        color=color_enc,
    )
    body = base.mark_bar(size=6).encode(y="open:Q", y2="close:Q", color=color_enc)

    layers: list[alt.Chart] = [wick, body]

    # N 字波段拐点连线
    if structure.pivots:
        piv_df = pd.DataFrame(
            [
                {
                    "date_str": p.trade_date,
                    "price": p.price,
                    "kind_label": "波段高点" if p.kind == "high" else "波段低点",
                }
                for p in structure.pivots
                if p.trade_date in dates
            ]
        )
        if not piv_df.empty:
            piv_line = (
                alt.Chart(piv_df)
                .mark_line(color="#1f77b4", strokeWidth=2)
                .encode(x=alt.X("date_str:N", sort=dates), y="price:Q")
            )
            piv_pts = (
                alt.Chart(piv_df)
                .mark_point(size=70, filled=True)
                .encode(
                    x=alt.X("date_str:N", sort=dates),
                    y="price:Q",
                    color=alt.Color(
                        "kind_label:N",
                        scale=alt.Scale(domain=["波段高点", "波段低点"], range=["#e67e22", "#16a085"]),
                        title="N字拐点",
                    ),
                    tooltip=["date_str:N", "kind_label:N", alt.Tooltip("price:Q", format=".2f")],
                )
            )
            layers.extend([piv_line, piv_pts])

    # 关键水平线（压力 / 接力 / 支撑 / 止损）
    level_rows = []
    for label, val, color in (
        ("压力位", structure.resistance_price, "#e74c3c"),
        ("接力位", structure.relay_price, "#f39c12"),
        ("支撑位", structure.support_price, "#27ae60"),
        ("计划止损", stop_price, "#8e44ad"),
    ):
        if val is not None and val > 0:
            level_rows.append({"label": f"{label} {val:.2f}", "price": float(val), "color": color})
    if level_rows:
        lvl_df = pd.DataFrame(level_rows)
        rules = (
            alt.Chart(lvl_df)
            .mark_rule(strokeDash=[5, 4], strokeWidth=1.5)
            .encode(
                y="price:Q",
                color=alt.Color("color:N", scale=None),
                tooltip=["label:N"],
            )
        )
        layers.append(rules)

    return alt.layer(*layers).properties(height=380).interactive()


def render_pulsen_board() -> None:
    """渲染 PulseN 完整交互看板（挂载在 web/app.py 的 PulseN 标签页）。"""
    st.subheader("PulseN · 捕捉盘面脉搏，校准交易节奏")
    st.caption(
        "N 字战法 / 动态止损 / 全流程交易复盘辅助模块。"
        "仅做数据整理、规则判断、风险提醒与复盘统计，默认关闭自动下单，不构成投资建议。"
    )

    storage = PulseNStorage()
    has_key = has_fuyao_credentials()

    # 顶部控制栏
    c1, c2, c3, c4, c5 = st.columns([2.2, 1.4, 1.2, 1.3, 1.1])
    preset_labels = {code: f"{code} {name}" for code, name in PRESET_SYMBOLS}
    with c1:
        custom_query = st.text_input("代码或名称检索（同花顺 Financial-API）", placeholder="例如 600519 或 比亚迪", key="pulsen_query")
    with c2:
        selected_code = st.selectbox(
            "预设标的",
            options=[code for code, _ in PRESET_SYMBOLS],
            format_func=lambda c: preset_labels[c],
            key="pulsen_preset",
        )
    with c3:
        window_label = st.selectbox("行情窗口", options=list(_WINDOW_OPTIONS.keys()), index=1, key="pulsen_window")
    with c4:
        adjust = st.selectbox(
            "复权方式",
            options=list(_ADJUST_LABELS.keys()),
            format_func=lambda k: _ADJUST_LABELS[k],
            key="pulsen_adjust",
        )
    with c5:
        use_mock_only = st.toggle("离线 Mock", value=not has_key, key="pulsen_mock_toggle")

    active_symbol = selected_code
    active_name = dict(PRESET_SYMBOLS).get(selected_code, selected_code)
    if custom_query.strip():
        provider = _get_provider(use_mock_only)
        hits = provider.search_symbols(custom_query.strip(), limit=8)
        if hits:
            hit_map = {h["ts_code"]: f"{h['ts_code']} {h['name']}" for h in hits}
            active_symbol = st.selectbox(
                "检索结果",
                options=list(hit_map.keys()),
                format_func=lambda k: hit_map[k],
                key="pulsen_search_pick",
            )
            active_name = next((h["name"] for h in hits if h["ts_code"] == active_symbol), active_symbol)
        else:
            st.warning("未检索到匹配标的，继续使用预设标的。")

    nonce = st.session_state.get("pulsen_refresh_nonce", 0)
    if st.button("刷新行情与情绪", key="pulsen_refresh_btn"):
        nonce += 1
        st.session_state["pulsen_refresh_nonce"] = nonce

    stock_res, index_res = _cached_bars(
        active_symbol, _WINDOW_OPTIONS[window_label], adjust, use_mock_only, nonce
    )
    sentiment = _cached_sentiment(use_mock_only, nonce)

    # 数据源状态明确披露
    status_text = PROVIDER_STATUS_LABELS.get(stock_res.status, stock_res.status.value)
    if stock_res.status in (ProviderStatus.MOCK, ProviderStatus.OFFLINE):
        st.warning(
            f"数据源状态：**{status_text}**（{stock_res.source_label}）| 数据截至：{stock_res.data_timestamp or '无'}"
            + (f" | 说明：{stock_res.message}" if stock_res.message else "")
        )
    else:
        st.info(
            f"数据源状态：**{status_text}**（{stock_res.source_label}）| 数据截至：{stock_res.data_timestamp or '无'} | 规则引擎 v{RULE_ENGINE_VERSION}"
        )

    structure = detect_n_structure(stock_res.bars, benchmark_bars=index_res.bars)
    plans = storage.list_plans()
    symbol_plans = [p for p in plans if p.symbol == stock_res.symbol]
    active_plan = symbol_plans[0] if symbol_plans else None

    tab_monitor, tab_plans, tab_journal, tab_analytics = st.tabs(
        ["总览与盘中跟踪", "盘前计划", "盘后复盘", "交易统计"]
    )

    # ==================================================================
    # 1. 总览与盘中跟踪
    # ==================================================================
    with tab_monitor:
        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("市场环境", sentiment.regime, f"沪深300 {sentiment.benchmark_change_pct * 100:+.2f}%")
        m2.metric("涨停 / 跌停", f"{sentiment.limit_up_count} / {sentiment.limit_down_count}", f"封板率 {sentiment.seal_rate * 100:.1f}%")
        m3.metric("N 字阶段", structure.trend_stage, f"现价 {structure.latest_close:.2f}" if structure.latest_close else "-")
        m4.metric(
            "支撑 / 压力",
            f"{structure.support_price:.2f} / {structure.resistance_price:.2f}"
            if structure.support_price and structure.resistance_price
            else "-",
            f"接力位 {structure.relay_price:.2f}" if structure.relay_price else "",
        )
        m5.metric(
            "20日相对强弱",
            f"{structure.relative_strength * 100:+.2f}%" if structure.relative_strength is not None else "-",
            ", ".join(structure.signals) if structure.signals else "暂无异常信号",
        )

        if not stock_res.bars.empty:
            chart = _build_pulsen_kline_chart(
                stock_res.bars.tail(90),
                structure,
                stop_price=active_plan.stop_price if active_plan else None,
            )
            st.altair_chart(chart, use_container_width=True)
        else:
            st.info("暂无可展示的 K 线数据。")

        st.markdown("#### 动态止损与关键位规则引擎")
        e_col1, e_col2, e_col3 = st.columns([1.2, 1.2, 1.6])
        pos_shares = e_col1.number_input("当前模拟持仓股数（用于硬底线校验）", min_value=0, step=100, value=1000, key="pulsen_pos_shares")
        acc_dd = e_col2.number_input("当前账户回撤(%)", min_value=0.0, max_value=50.0, step=0.5, value=2.0, key="pulsen_acc_dd") / 100.0
        merge_events = e_col3.checkbox("多条止损规则同时触发时按风险优先级合并", value=True, key="pulsen_merge_chk")

        if st.button("运行规则引擎评估", type="primary", key="pulsen_eval_btn"):
            engine = RuleEngine()
            events = engine.evaluate(
                stock_res.bars,
                structure,
                plan=active_plan,
                position_shares=int(pos_shares),
                account_drawdown_pct=float(acc_dd),
                merge_by_priority=merge_events,
            )
            if events:
                storage.save_rule_events(events)
                st.success(f"评估完成：生成 {len(events)} 条规则事件（状态默认为「建议」，不会自动下单）。")
            else:
                st.info("当前未触发预警或止损条件。")

        stored_events = storage.list_rule_events(symbol=stock_res.symbol, limit=20)
        if stored_events:
            evt_rows = [
                {
                    "事件ID": e.event_id,
                    "触发时间": e.trigger_time,
                    "规则": f"{e.rule_id} (v{e.rule_version})",
                    "等级": SEVERITY_LABELS.get(e.severity, e.severity.value),
                    "执行状态": EXECUTION_STATE_LABELS.get(e.execution_state, e.execution_state.value),
                    "合并来源": ", ".join(e.merged_rule_ids),
                    "建议动作": e.suggested_action,
                    "触发原因": e.reason,
                }
                for e in stored_events
            ]
            st.dataframe(pd.DataFrame(evt_rows), width="stretch", hide_index=True)

            act_c1, act_c2, act_c3 = st.columns([2, 1.2, 1])
            picked_evt = act_c1.selectbox("选择事件进行人工状态更新", options=[e.event_id for e in stored_events], key="pulsen_evt_pick")
            new_state = act_c2.selectbox(
                "更新状态",
                options=[ExecutionState.CONFIRMED, ExecutionState.EXECUTED, ExecutionState.DISMISSED],
                format_func=lambda s: EXECUTION_STATE_LABELS[s],
                key="pulsen_evt_state",
            )
            if act_c3.button("提交确认", key="pulsen_evt_confirm"):
                storage.update_rule_event_state(picked_evt, new_state)
                st.success(f"事件 {picked_evt} 已更新为 {EXECUTION_STATE_LABELS[new_state]}。")
                st.rerun()
        else:
            st.caption("该标的暂无历史规则事件，点击上方「运行规则引擎评估」即可生成。")

        with st.expander("查看内置声明式规则清单"):
            rules_df = pd.DataFrame(
                [
                    {
                        "规则ID": d.rule_id,
                        "名称": d.name,
                        "版本": d.version,
                        "优先级": d.priority,
                        "等级": SEVERITY_LABELS[d.severity],
                        "触发条件": d.condition_desc,
                        "失效条件": d.invalidation_desc,
                    }
                    for d in default_rule_definitions()
                ]
            )
            st.dataframe(rules_df, width="stretch", hide_index=True)

    # ==================================================================
    # 2. 盘前计划
    # ==================================================================
    with tab_plans:
        draft = prefill_plan_from_structure(structure, name=active_name)
        st.caption("填写盘前计划后会自动计算风险金额、整手仓位上限与盈亏比；每次保存均保留历史版本。")

        with st.form("pulsen_plan_form"):
            r1c1, r1c2, r1c3, r1c4 = st.columns(4)
            p_symbol = r1c1.text_input("标的代码", value=draft.symbol)
            p_name = r1c2.text_input("标的名称", value=draft.name)
            p_strategy = r1c3.text_input("战法标签", value=draft.strategy_tag)
            p_sector = r1c4.text_input("所属板块", value="核心龙头")

            r2c1, r2c2, r2c3, r2c4 = st.columns(4)
            p_entry = r2c1.number_input("计划介入价", min_value=0.01, value=float(draft.entry_price), step=0.1)
            p_stop = r2c2.number_input("止损价", min_value=0.01, value=float(draft.stop_price), step=0.1)
            p_target = r2c3.number_input("止盈目标价", min_value=0.01, value=float(draft.target_price), step=0.1)
            p_equity = r2c4.number_input("账户总资金(元)", min_value=1000.0, value=100000.0, step=10000.0)

            r3c1, r3c2, r3c3, r3c4 = st.columns(4)
            p_pos_pct = r3c1.number_input("计划仓位上限(%)", min_value=1.0, max_value=100.0, value=25.0, step=5.0) / 100.0
            p_max_loss = r3c2.number_input("单笔最大亏损(元)", min_value=100.0, value=2000.0, step=500.0)
            p_up_mult = r3c3.number_input("向上倍率(R)", min_value=0.5, value=2.0, step=0.5)
            p_down_mult = r3c4.number_input("向下倍率(R)", min_value=0.5, value=1.0, step=0.5)

            r4c1, r4c2, r4c3 = st.columns(3)
            p_stop_type = r4c1.selectbox(
                "止损类型",
                options=list(StopLossType),
                format_func=lambda s: STOP_LOSS_LABELS[s],
            )
            p_tp_type = r4c2.selectbox(
                "止盈类型",
                options=list(TakeProfitType),
                format_func=lambda s: TAKE_PROFIT_LABELS[s],
            )
            p_status = r4c3.selectbox("计划状态", options=list(PlanStatus), format_func=lambda s: s.value, index=1)

            p_thesis = st.text_area("交易假设与逻辑", value=draft.thesis, height=68)
            r5c1, r5c2 = st.columns(2)
            p_trigger = r5c1.text_input("介入触发条件", value=draft.trigger_condition)
            p_invalid = r5c2.text_input("计划失效条件", value=draft.invalidation_condition)

            submitted = st.form_submit_button("计算风控并保存计划", type="primary")
            if submitted:
                try:
                    new_plan = TradePlan(
                        symbol=p_symbol,
                        name=p_name,
                        strategy_tag=p_strategy,
                        sector=p_sector,
                        thesis=p_thesis,
                        trigger_condition=p_trigger,
                        invalidation_condition=p_invalid,
                        entry_price=p_entry,
                        stop_price=p_stop,
                        target_price=p_target,
                        n_high=structure.n_high,
                        n_low=structure.n_low,
                        relay_price=structure.relay_price,
                        support_price=structure.support_price,
                        resistance_price=structure.resistance_price,
                        account_equity=p_equity,
                        planned_position_pct=p_pos_pct,
                        upward_multiplier=p_up_mult,
                        downward_multiplier=p_down_mult,
                        max_single_loss=p_max_loss,
                        stop_loss_type=p_stop_type,
                        take_profit_type=p_tp_type,
                        market_regime=sentiment.regime,
                        status=p_status,
                    )
                    metrics = calculate_plan_risk(new_plan)
                    saved = storage.save_plan(new_plan)
                    st.success(
                        f"已保存计划 {saved.plan_id} (v{saved.version}) | "
                        f"风险收益比 {metrics.risk_reward_ratio:.2f} | "
                        f"最大股数 {metrics.max_shares} 股（仓位 {metrics.max_position_pct * 100:.1f}%）| "
                        f"实际最大风险 {metrics.max_loss_amount:.2f} 元"
                    )
                except ValueError as exc:
                    st.error(str(exc))

        all_plans = storage.list_plans()
        if all_plans:
            st.markdown("#### 已有交易计划列表")
            plan_rows = []
            for pl in all_plans:
                try:
                    rm = calculate_plan_risk(pl)
                    rr, max_sh = f"{rm.risk_reward_ratio:.2f}", rm.max_shares
                except ValueError:
                    rr, max_sh = "-", 0
                plan_rows.append(
                    {
                        "计划ID": pl.plan_id,
                        "版本": f"v{pl.version}",
                        "标的": f"{pl.symbol} {pl.name}",
                        "状态": pl.status.value,
                        "介入价": pl.entry_price,
                        "止损价": pl.stop_price,
                        "目标价": pl.target_price,
                        "盈亏比": rr,
                        "最大股数": max_sh,
                        "止损类型": STOP_LOSS_LABELS[pl.stop_loss_type],
                        "更新时间": pl.updated_at,
                    }
                )
            st.dataframe(pd.DataFrame(plan_rows), width="stretch", hide_index=True)

    # ==================================================================
    # 3. 盘后复盘
    # ==================================================================
    with tab_journal:
        st.markdown("#### 记录成交流水")
        with st.form("pulsen_exec_form"):
            ec1, ec2, ec3, ec4, ec5 = st.columns(5)
            ex_symbol = ec1.text_input("代码", value=stock_res.symbol)
            ex_side = ec2.selectbox("方向", options=["BUY", "SELL"])
            ex_price = ec3.number_input("成交价", min_value=0.01, value=float(structure.latest_close or 10.0), step=0.1)
            ex_shares = ec4.number_input("股数", min_value=100, value=500, step=100)
            ex_pnl = ec5.number_input("已实现盈亏(元，买入填0)", value=0.0, step=100.0)

            ec6, ec7, ec8, ec9 = st.columns(4)
            ex_days = ec6.number_input("持仓天数", min_value=0.0, value=3.0, step=1.0)
            ex_followed = ec7.checkbox("符合盘前计划", value=True)
            ex_stop_exec = ec8.checkbox("触发时已执行止损", value=True)
            ex_tags = ec9.multiselect("主观标签", options=list(SUBJECTIVE_TAG_PRESETS), default=["纪律执行良好"])

            if st.form_submit_button("记录成交"):
                rec = TradeExecution(
                    exec_id="",
                    plan_id=active_plan.plan_id if active_plan else None,
                    symbol=ex_symbol,
                    name=active_name,
                    side=ex_side,
                    trade_time=datetime.now(TIMEZONE).strftime("%Y-%m-%d %H:%M"),
                    price=float(ex_price),
                    shares=int(ex_shares),
                    amount=round(float(ex_price) * int(ex_shares), 2),
                    pnl=float(ex_pnl) if ex_side == "SELL" else None,
                    holding_days=float(ex_days),
                    strategy_tag=active_plan.strategy_tag if active_plan else "N字接力",
                    market_regime=sentiment.regime,
                    sector=active_plan.sector if active_plan else "未分类",
                    stop_loss_type=active_plan.stop_loss_type.value if active_plan else StopLossType.LEFT_SIDE.value,
                    followed_plan=ex_followed,
                    stop_executed=ex_stop_exec if ex_side == "SELL" else None,
                    subjective_tags=ex_tags,
                )
                storage.save_execution(rec)
                st.success("已记录成交。")

        executions = storage.list_executions()
        all_events = storage.list_rule_events(limit=100)
        comp_rows, dev_counts = compare_plan_and_executions(all_plans, executions, all_events)

        st.markdown("#### 计划 vs 实际偏差统计")
        dc1, dc2, dc3, dc4 = st.columns(4)
        dc1.metric("计划外交易", f"{dev_counts['计划外交易']} 笔")
        dc2.metric("漏单", f"{dev_counts['漏单']} 笔")
        dc3.metric("提前止损", f"{dev_counts['提前止损']} 笔")
        dc4.metric("未执行止损", f"{dev_counts['未执行止损']} 笔")

        if comp_rows:
            st.dataframe(pd.DataFrame(comp_rows), width="stretch", hide_index=True)

        st.markdown("#### 生成每日 Markdown 复盘")
        rev_date = st.text_input("复盘日期", value=datetime.now(TIMEZONE).strftime("%Y-%m-%d"), key="pulsen_rev_date")
        rev_tags = st.multiselect("今日整体主观标签", options=list(SUBJECTIVE_TAG_PRESETS), default=["纪律执行良好"], key="pulsen_rev_tags")
        rev_notes = st.text_area("今日复盘笔记", placeholder="记录盘面节奏、情绪变化与个人反思...", key="pulsen_rev_notes")
        rev_tomorrow = st.text_area("明日交易计划", placeholder="列出核心观察标的、介入条件与风控底线...", key="pulsen_rev_tomorrow")

        if st.button("生成并保存每日复盘报告", type="primary", key="pulsen_gen_rev"):
            review = generate_daily_review(
                trade_date=rev_date,
                sentiment=sentiment,
                plans=all_plans,
                executions=executions,
                rule_events=all_events,
                subjective_tags=rev_tags,
                notes=rev_notes,
                tomorrow_plan=rev_tomorrow,
                params_snapshot=RuleEngine().params_snapshot(),
            )
            saved_rev = storage.save_daily_review(review)
            st.session_state["pulsen_latest_review_md"] = saved_rev.markdown_content
            st.success(f"已保存每日复盘报告（{saved_rev.trade_date} · v{saved_rev.version}）。")

        latest_md = st.session_state.get("pulsen_latest_review_md")
        if not latest_md:
            prev_reviews = storage.list_daily_reviews(limit=1)
            if prev_reviews:
                latest_md = prev_reviews[0].markdown_content

        if latest_md:
            st.markdown(latest_md)
            dl1, dl2 = st.columns(2)
            dl1.download_button(
                "下载 Markdown 复盘",
                data=latest_md.encode("utf-8"),
                file_name=f"pulsen-review-{rev_date}.md",
                mime="text/markdown",
            )
            dl2.download_button(
                "导出全部 PulseN 数据 (JSON)",
                data=storage.export_json().encode("utf-8"),
                file_name=f"pulsen-backup-{rev_date}.json",
                mime="application/json",
            )

    # ==================================================================
    # 4. 交易统计
    # ==================================================================
    with tab_analytics:
        summary = compute_analytics(executions)
        if summary.total_trades == 0:
            st.info("暂无已平仓（SELL）成交流水，记录成交后将自动生成胜率、盈亏比、期望值与净值曲线。")
        else:
            a1, a2, a3, a4, a5 = st.columns(5)
            a1.metric("胜率", f"{summary.win_rate * 100:.1f}%", f"共 {summary.total_trades} 笔")
            a2.metric("盈亏比", f"{summary.profit_loss_ratio:.2f}", f"均盈 {summary.avg_win:.0f} / 均亏 {summary.avg_loss:.0f}")
            a3.metric("单笔期望值", f"{summary.expectancy:+.2f} 元", f"总盈亏 {summary.total_pnl:+.2f} 元")
            a4.metric("最大回撤", f"{summary.max_drawdown * 100:.2f}%", f"均持 {summary.avg_holding_days:.1f} 天")
            a5.metric(
                "纪律执行",
                f"计划 {summary.plan_adherence_rate * 100:.0f}%",
                f"止损执行 {summary.stop_execution_rate * 100:.0f}%",
            )

            eq_chart = (
                alt.Chart(summary.equity_curve)
                .mark_line(point=True, color="#2563eb")
                .encode(
                    x=alt.X("trade_time:N", title="交易时间"),
                    y=alt.Y("equity:Q", title="净值(元)", scale=alt.Scale(zero=False)),
                    tooltip=["trade_time:N", alt.Tooltip("equity:Q", format=",.2f"), alt.Tooltip("pnl:Q", format="+,.2f")],
                )
                .properties(height=260, title="账户净值曲线")
            )
            st.altair_chart(eq_chart, use_container_width=True)

            dd_chart = (
                alt.Chart(summary.equity_curve)
                .mark_area(color="#ef4444", opacity=0.35, line={"color": "#dc2626"})
                .encode(
                    x=alt.X("trade_time:N", title="交易时间"),
                    y=alt.Y("drawdown:Q", title="回撤", axis=alt.Axis(format="%")),
                    tooltip=["trade_time:N", alt.Tooltip("drawdown:Q", format=".2%")],
                )
                .properties(height=180, title="动态回撤曲线")
            )
            st.altair_chart(dd_chart, use_container_width=True)

            grp_choice = st.selectbox("多维分组统计", options=list(summary.grouped_stats.keys()), key="pulsen_grp_select")
            st.dataframe(summary.grouped_stats[grp_choice], width="stretch", hide_index=True)
