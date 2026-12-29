"""只读研究结果页。运行：streamlit run web/app.py"""

from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

_HERE = str(Path(__file__).resolve().parent)
_ROOT = str(Path(__file__).resolve().parent.parent)
sys.path[:] = [path for path in sys.path if path not in {_HERE, _ROOT}]
sys.path.insert(0, _HERE)
sys.path.insert(0, _ROOT)

from chains import available_chains, available_segments, matches
from chan_board import render_price_structure_board
from pulsen_board import render_pulsen_board
from charts import (
    HISTORY_WINDOWS,
    calculation_process,
    chain_valuation_ranking,
    fcfe_frame,
    gap_label,
    growth_anchor_frame,
    history_headline,
    history_position,
    history_window,
    margin_frame,
    present_value_frame,
    price_value_lines,
    revenue_frame,
    scenario_value_chart_frame,
    scenario_value_chart_spec,
    scenario_value_panels,
    security_label,
    sensitivity_frame,
    skipped_value_note,
)
from labels import FACTOR_LABELS, MISSING, factor_rows, format_score, holdings_view, pool_view, reason_label, rejected_view
from macro_board import render_macro_board
from load import (
    Snapshot,
    filter_rows,
    list_backtests,
    list_books,
    list_chan,
    list_research,
    list_valuations,
    outside_holdings,
    visible_snapshots,
)


def _supported(widget, **wanted):
    """只传入当前 Streamlit 版本真正接受的控件参数。"""
    accepted = inspect.signature(widget).parameters
    return {key: value for key, value in wanted.items() if key in accepted}


def _render_holdings(snapshot: Snapshot) -> None:
    holdings = snapshot.holdings
    top_n = int(snapshot.summary.get("top_n") or len(holdings) or 8)
    kept = int(snapshot.summary.get("kept") or 0)
    first, second, third = st.columns(3)
    first.metric("通过排雷", f"{kept} 只")
    second.metric("列出前几名", f"{min(top_n, len(holdings))} 只")
    leader = ""
    if not holdings.empty and "composite" in holdings.columns:
        leader = format_score(holdings.iloc[0].get("composite"))
    third.metric("最高综合分", leader or MISSING)

    if holdings.empty:
        st.info("这一天没有选出股票。")
        return

    view = holdings_view(holdings)
    st.dataframe(view, width="stretch", hide_index=True)
    st.download_button(
        "下载候选名单",
        data=view.to_csv(index=False).encode("utf-8-sig"),
        file_name=f"holdings-{snapshot.asof}.csv",
        mime="text/csv",
    )

    options = holdings["ts_code"].astype(str).tolist()
    names = holdings["name"].fillna("").astype(str).tolist() if "name" in holdings.columns else [""] * len(options)
    choice = st.selectbox(
        "看一只股票的财务数字",
        options=options,
        format_func=lambda code: _choice_label(code, options, names),
    )
    row = holdings.loc[holdings["ts_code"].astype(str).eq(choice)].iloc[0]
    quality, value, growth = st.columns(3)
    quality.metric("质量", format_score(row.get("quality_score")))
    value.metric("价值", format_score(row.get("value_score")))
    growth.metric("成长", format_score(row.get("growth_score")))
    st.dataframe(factor_rows(row), width="stretch", hide_index=True)
    st.caption("综合分是质量、价值、成长三块百分位的加权平均。毛利率波动越低，质量分越高。")


def _render_rejections(snapshot: Snapshot) -> None:
    kept = int(snapshot.summary.get("kept") or 0)
    rejected_count = int(snapshot.summary.get("rejected") or len(snapshot.rejected))
    left, right = st.columns(2)
    left.metric("留下", f"{kept} 只")
    right.metric("剔除", f"{rejected_count} 只")

    reasons = snapshot.summary.get("reasons") or {}
    chart = pd.DataFrame(
        {"原因": [reason_label(key) for key in reasons], "家数": [int(reasons[key]) for key in reasons]}
    )
    chart = chart.loc[chart["家数"].gt(0)]
    if chart.empty:
        st.caption("这一天没有记录到剔除原因。")
    else:
        st.bar_chart(chart, x="原因", y="家数")

    query = st.text_input("按代码或名称查找", placeholder="例如 000001 或公司简称")
    rejected = filter_rows(snapshot.rejected, query)
    pool = filter_rows(outside_holdings(snapshot), query)
    if query.strip():
        st.subheader("被剔除")
        if rejected.empty:
            st.caption("没有匹配的剔除记录。")
        else:
            st.dataframe(rejected_view(rejected), width="stretch", hide_index=True)
    else:
        st.caption("输入代码或名称后，可以看到每只股票命中的全部原因。")

    top_n = int(snapshot.summary.get("top_n") or 8)
    st.subheader("通过了排雷，没有进入前列")
    st.caption(f"这些股票留在池子里。综合分只列出最高的 {top_n} 只作为候选。")
    if pool.empty:
        st.caption("没有落在候选名单之外的股票。")
    else:
        st.dataframe(pool_view(pool), width="stretch", hide_index=True)


def _render_backtest() -> None:
    runs = list_backtests()
    if not runs:
        st.info("还没有回测结果。本机运行 python -m backtest.engine --start YYYYMMDD --end YYYYMMDD，结果会写到 web/backtests。")
        return
    labels = {item.name: item.label for item in runs}
    selected = st.selectbox("回测区间", options=[item.name for item in runs], format_func=lambda key: labels[key])
    run = next(item for item in runs if item.name == selected)
    if run.sample:
        st.warning(str(run.summary.get("note") or "当前是合成价格示例，不是历史业绩。"))
    summary = run.summary
    cagr, drawdown, sharpe, calmar = st.columns(4)
    cagr.metric("年化", _percent(summary.get("cagr")))
    drawdown.metric("最大回撤", _percent(summary.get("max_drawdown")))
    sharpe.metric("夏普", _number(summary.get("sharpe")))
    calmar.metric("卡玛", _number(summary.get("calmar")))
    st.caption(
        "初始资金 %s 元，目标持仓 %s 只。卖出印花税、最低 5 元佣金和 0.1%% 滑点已计入。"
        "价格收益不含分红复权。"
        % (summary.get("capital", 40000), summary.get("top_n", 8))
    )
    if not run.equity.empty:
        curve = run.equity.copy()
        curve["trade_date"] = pd.to_datetime(curve["trade_date"])
        st.line_chart(curve.set_index("trade_date")["equity"])
    if run.trades.empty:
        st.caption("这段区间没有成交。")
        return
    view = run.trades.copy()
    view["trade_date"] = pd.to_datetime(view["trade_date"]).dt.strftime("%Y-%m-%d")
    rename = {"trade_date": "日期", "ts_code": "代码", "side": "方向", "shares": "股数", "price": "价格", "reason": "原因"}
    view["side"] = view["side"].map({"buy": "买入", "sell": "卖出"}).fillna(view["side"])
    view["reason"] = view["reason"].map({"stop": "止损", "rebalance": "调仓"}).fillna(view["reason"])
    st.dataframe(view.rename(columns=rename), width="stretch", hide_index=True)


def _percent(value: object) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return MISSING
    return f"{float(value) * 100:.1f}%"


def _number(value: object) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return MISSING
    return f"{float(value):.2f}"


def _render_about(snapshot: Snapshot) -> None:
    weights = snapshot.summary.get("weights") or {"quality": 0.4, "value": 0.3, "growth": 0.3}
    quality = int(round(float(weights.get("quality", 0.4)) * 100))
    value = int(round(float(weights.get("value", 0.3)) * 100))
    growth = int(round(float(weights.get("growth", 0.3)) * 100))
    st.markdown(
        f"""
综合分按 **质量 {quality}%、价值 {value}%、成长 {growth}%** 加权。每一块先在当天的股票池里做百分位，再取平均。

财务数字要等到实际公告日才使用。报告期结束、或者交易所规定的披露截止日，都不会提前当成已经公布。

页面上的利润和净资产除以截面日总市值，不用数据源里现成的市盈率和市净率。股息率用过去一年已经实施的现金分红。毛利率波动看最近已公告的毛利率有多散，越稳越好。

行业中位数用的是当前行业分类。拿它去填更早的截面时，行业变更会带来一点偏差。

净利润断层没有使用一致预期：最近 120 天内最新一份已公告财报，只有单季扣非同比为正时，才记录披露日后第一个交易日的开盘跳空。

数据只到前一个交易日，页面不提供实时行情，也不下单。
"""
    )
    st.caption("原始指标：" + "、".join(FACTOR_LABELS.values()))


_DECISIONS = {
    "continue_validation": "可以继续验证",
    "reject_current_definition": "当前定义未通过",
    "evidence_insufficient": "证据不足",
}


def _render_research() -> None:
    runs = list_research()
    if not runs:
        st.info(
            "还没有研究报告。本机运行 python -m research.report 后，再运行 python -m strategy.publish_site。"
        )
        return
    selected = st.selectbox("研究编号", options=[item.name for item in runs])
    run = next(item for item in runs if item.name == selected)
    decision = str(run.summary.get("decision") or "")
    st.metric("决策", _DECISIONS.get(decision, decision or MISSING))
    reasons = run.summary.get("reasons") or []
    if reasons:
        st.markdown("\n".join(f"- {reason}" for reason in reasons))
    if not run.rank_ic.empty:
        st.subheader("Rank IC")
        st.dataframe(run.rank_ic, width="stretch", hide_index=True)
    if not run.stress.empty:
        st.subheader("压力测试")
        st.dataframe(run.stress, width="stretch", hide_index=True)
    if run.report:
        st.markdown(run.report)


def _render_price_history(run) -> None:
    history = getattr(run, "history", None)
    if history is None or history.empty or "close" not in history.columns:
        return
    if history["close"].notna().sum() == 0:
        return
    st.subheader("股价与内在价值")
    choice = st.radio(
        "区间",
        list(HISTORY_WINDOWS),
        horizontal=True,
        index=list(HISTORY_WINDOWS).index("近3年"),
        label_visibility="collapsed",
        key=f"valuation-history-{run.name}",
    )
    window = history_window(history, run.asof, HISTORY_WINDOWS[choice])
    if window.empty:
        return
    has_intrinsic = "intrinsic" in window.columns and window["intrinsic"].notna().any()
    if has_intrinsic:
        headline = history_headline(_valuation_title(run), history_position(history, run.asof))
        if headline:
            st.markdown(headline)
    else:
        st.info("当前窗口内暂无满足模型口径的内在价值（遵循不编造原则留空），仅展示历史收盘价走势。")
    lines = price_value_lines(window)
    price_color = "#b42318"
    value_color = "#98a2b3"
    line = (
        alt.Chart(lines)
        .mark_line()
        .encode(
            x=alt.X("trade_date:T", title=None),
            y=alt.Y("价格:Q", title="元/股"),
            color=alt.Color(
                "序列:N",
                scale=alt.Scale(domain=["股价", "内在价值"], range=[price_color, value_color]),
                title=None,
            ),
            strokeDash=alt.StrokeDash(
                "序列:N",
                scale=alt.Scale(domain=["股价", "内在价值"], range=[[1, 0], [6, 4]]),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip("trade_date:T", title="日期"),
                "序列",
                alt.Tooltip("价格:Q", format=".2f", title="元/股"),
            ],
        )
    )
    if not has_intrinsic:
        st.altair_chart(line.properties(height=320), use_container_width=True)
        st.caption("虚线是基准情景的每股价值，只在财报公告日重算，其余交易日沿用上一次的结果。当前窗口内尚无有效基准估值。")
        return
    latest = window.dropna(subset=["intrinsic"]).iloc[-1]
    ends = pd.DataFrame(
        [
            {"trade_date": latest["trade_date"], "价格": latest["close"], "序列": "股价"},
            {"trade_date": latest["trade_date"], "价格": latest["intrinsic"], "序列": "内在价值"},
        ]
    )
    points = (
        alt.Chart(ends)
        .mark_point(filled=True, size=70)
        .encode(
            x="trade_date:T",
            y="价格:Q",
            color=alt.Color("序列:N", scale=alt.Scale(domain=["股价", "内在价值"], range=[price_color, value_color]), legend=None),
        )
    )
    label = gap_label(float(latest["premium"]))
    gap = pd.DataFrame(
        [
            {
                "trade_date": latest["trade_date"],
                "低": min(float(latest["close"]), float(latest["intrinsic"])),
                "高": max(float(latest["close"]), float(latest["intrinsic"])),
                "中": (float(latest["close"]) + float(latest["intrinsic"])) / 2,
                "标签": label,
            }
        ]
    )
    bracket = alt.Chart(gap).mark_rule(stroke="#667085").encode(x="trade_date:T", y="低:Q", y2="高:Q")
    badge = (
        alt.Chart(gap)
        .mark_text(align="right", dx=-8, fontSize=13, fontWeight="bold", color="#b42318" if float(latest["premium"]) > 0 else "#1f7a4d")
        .encode(x="trade_date:T", y="中:Q", text="标签:N")
    )
    band = window.dropna(subset=["premium"]).assign(色带=1)
    strip = (
        alt.Chart(band)
        .mark_bar(size=4)
        .encode(
            x=alt.X("trade_date:T", title=None, axis=None),
            y=alt.Y("色带:Q", axis=None, scale=alt.Scale(domain=[0, 1])),
            color=alt.Color(
                "premium:Q",
                scale=alt.Scale(domain=[-0.4, 0, 0.4], range=["#1f7a4d", "#f2f4f7", "#b42318"], interpolate="rgb"),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip("trade_date:T", title="日期"),
                alt.Tooltip("premium:Q", format=".0%", title="高估幅度"),
            ],
        )
        .properties(height=18)
    )
    chart = alt.vconcat(alt.layer(line, points, bracket, badge).properties(height=320), strip).resolve_scale(color="independent")
    st.altair_chart(chart, use_container_width=True)
    st.caption("虚线是基准情景的每股价值，只在财报公告日重算，其余交易日沿用上一次的结果。高估幅度 =（股价 − 内在价值）/ 股价。")


def _valuation_company(run) -> str:
    assumptions = run.assumptions or {}
    company = assumptions.get("name")
    if not company:
        fundamentals = assumptions.get("fundamentals") or {}
        company = fundamentals.get("name")
    name = str(company or "").strip()
    if name in {"", "None", "nan", "<NA>"}:
        return ""
    return name


def _valuation_title(run) -> str:
    company = _valuation_company(run)
    return security_label(company or None, run.code)


def _render_valuations() -> None:
    runs = list_valuations()
    if not runs:
        st.info(
            "还没有估值。本机运行 python -m valuation.run --code 600519.SH --asof YYYYMMDD，"
            "再运行 python -m strategy.publish_site。"
        )
        return
    chains = available_chains(item.code for item in runs)
    st.subheader("估值机会排名")
    selected_chain = st.segmented_control(
        "大类",
        chains,
        default=chains[0],
        key="valuation_chain",
        **_supported(st.segmented_control, required=True),
    )
    if not selected_chain:
        selected_chain = chains[0]
    segments = available_segments((item.code for item in runs), selected_chain)
    selected_segment = None
    if segments:
        selected_segment = st.pills(
            "环节",
            segments,
            default=None,
            key=f"valuation_segment_{selected_chain}",
            **_supported(st.pills, wrap=True),
        )
        st.caption("未点环节时，排名和股票列表是这个大类里的全部已发布股票。再点一次已选环节，可以回到全部。")
    ranking = chain_valuation_ranking(runs, chain=selected_chain, segment=selected_segment)
    if not ranking.empty:
        display = ranking.copy()
        for col in ("现价", "熊市", "基准", "牛市"):
            display[col] = display[col].map(lambda v: f"{v:.2f}" if pd.notna(v) else "")
        display["估值机会"] = display["估值机会"].map(lambda v: f"{v:+.1%}" if pd.notna(v) else "")
        st.dataframe(display, width="stretch", hide_index=True)
        st.caption("估值机会 = 基准每股价值 ÷ 现价 − 1，按基准情景相对现价的上行空间排序，最被低估的排最前。")
    visible = [item for item in runs if matches(item.code, selected_chain, selected_segment)]
    if not visible:
        st.info("这个范围没有估值。")
        return
    labels = {item.name: f"{_valuation_title(item)}  {item.asof}" for item in visible}
    selected = st.selectbox(
        "股票",
        options=[item.name for item in visible],
        format_func=lambda key: labels[key],
        key=f"valuation_stock_{selected_chain}_{selected_segment or '全部'}",
    )
    run = next(item for item in visible if item.name == selected)
    company = _valuation_company(run)
    st.header(f"**{company or run.code}**")
    _render_valuation_charts(run)
    st.subheader("计算过程")
    st.markdown(calculation_process(run.assumptions, run.forecast, run.scenarios))
    if not run.scenarios.empty:
        st.subheader("三情景")
        st.dataframe(run.scenarios, width="stretch", hide_index=True)
    if not run.sensitivity.empty:
        st.subheader("敏感性表（WACC × 永续增速 g / 折现率 × 增速）")
        st.dataframe(run.sensitivity.reset_index(), width="stretch", hide_index=True)
    if getattr(run, "sensitivity_ops", None) is not None and not run.sensitivity_ops.empty:
        st.subheader("敏感性表 2（EBIT 率 × 第 1 年收入增速）")
        st.dataframe(run.sensitivity_ops.reset_index(), width="stretch", hide_index=True)
    if run.report:
        st.markdown(run.report)


def _render_scenario_values(run) -> None:
    """熊市、基准、牛市各一张价值对照。没有每股价值的情景留空，并写明无法计算。"""
    panels = scenario_value_panels(run.scenarios, run.assumptions)
    if panels.empty:
        st.caption(skipped_value_note(run.assumptions))
        return
    st.subheader("价值对照")
    if panels["每股价值"].isna().any():
        st.caption("没有每股价值的情景写无法计算。")
    slots = st.columns(3)
    for slot, record in zip(slots, panels.to_dict(orient="records")):
        _render_one_scenario_value(slot, record)


def _render_one_scenario_value(slot, record: dict) -> None:
    label = str(record["情景"])
    value = record["每股价值"]
    price = record["现价"]
    growth = record["起始增速"]
    missing_value = pd.isna(value)
    missing_price = pd.isna(price)
    missing_growth = pd.isna(growth)
    with slot:
        st.markdown(f"**{label}**")
        frame = scenario_value_chart_frame(
            label,
            None if missing_value else value,
            None if missing_price else price,
        )
        if frame.empty:
            st.info("无法计算")
        else:
            # 把单行数值直接写进图层 values：若拆成两个 DataFrame，Streamlit 1.50 切换股票更新多数据集哈希会画成 0 空轴；
            # 若走顶层 Arrow 表，同列结构的单行表在前端 Quiver.hash 相同也会沿用上一只股票的旧值。
            st.vega_lite_chart(spec=scenario_value_chart_spec(frame), use_container_width=True)
        notes: list[str] = []
        if not missing_growth:
            notes.append(f"起始增速 {float(growth):.1%}")
        elif missing_value:
            notes.append("起始增速缺失")
        if not missing_value and not missing_price:
            notes.append(f"横线是现价 {float(price):.2f} 元/股")
        if notes:
            st.caption("。".join(notes) + "。")


def _render_valuation_charts(run) -> None:
    _render_price_history(run)
    _render_scenario_values(run)

    present = present_value_frame(run.scenarios, run.assumptions)
    if not present.empty:
        st.subheader("现值构成")
        st.altair_chart(
            alt.Chart(present)
            .mark_bar()
            .encode(
                x=alt.X("构成:N", sort=list(present["构成"]), title=None, axis=alt.Axis(labelAngle=0)),
                y=alt.Y("现值:Q", title="亿元"),
                tooltip=["构成", alt.Tooltip("现值:Q", format=".1f", title="亿元")],
            )
            .properties(height=280),
            use_container_width=True,
        )
        st.caption("基准情景。显式期是预测期内股权现金流的现值，终值是退出倍数折现回来的部分。")

    revenue = revenue_frame(run.forecast, run.assumptions)
    margin = margin_frame(run.forecast, run.assumptions)
    cash = fcfe_frame(run.forecast, run.assumptions)
    if not revenue.empty or not margin.empty or not cash.empty:
        st.subheader("预测路径")
    if not revenue.empty:
        st.altair_chart(
            alt.Chart(revenue)
            .mark_line(point=True)
            .encode(
                x=alt.X("年份:O", title="预测年"),
                y=alt.Y("收入:Q", title="亿元"),
                color=alt.Color("情景:N", sort=["熊市", "基准", "牛市"], title=None),
                tooltip=["年份", "情景", alt.Tooltip("收入:Q", format=".1f", title="亿元")],
            )
            .properties(height=280),
            use_container_width=True,
        )
    if not margin.empty:
        st.altair_chart(
            alt.Chart(margin)
            .mark_line(point=True)
            .encode(
                x=alt.X("年份:O", title="预测年"),
                y=alt.Y("净利率:Q", title="净利率", axis=alt.Axis(format="%")),
                tooltip=["年份", alt.Tooltip("净利率:Q", format=".1%")],
            )
            .properties(height=240),
            use_container_width=True,
        )
        st.caption("净利率只画基准情景。")
    if not cash.empty:
        st.altair_chart(
            alt.Chart(cash)
            .mark_bar()
            .encode(
                x=alt.X("年份:O", title="预测年"),
                y=alt.Y("股权现金流:Q", title="亿元"),
                tooltip=["年份", alt.Tooltip("股权现金流:Q", format=".1f", title="亿元")],
            )
            .properties(height=240),
            use_container_width=True,
        )
        st.caption("股权现金流只画基准情景。")

    anchors = growth_anchor_frame(run.assumptions)
    if not anchors.empty:
        st.subheader("增速锚")
        st.altair_chart(
            alt.Chart(anchors)
            .mark_bar()
            .encode(
                x=alt.X("口径:N", sort=list(anchors["口径"]), title=None, axis=alt.Axis(labelAngle=0)),
                y=alt.Y("增速:Q", title="收入增速", axis=alt.Axis(format="%")),
                tooltip=["口径", alt.Tooltip("增速:Q", format=".1%")],
            )
            .properties(height=280),
            use_container_width=True,
        )

    heat = sensitivity_frame(run.sensitivity, run.assumptions)
    if not heat.empty:
        st.subheader("敏感性")
        growth_order = heat.sort_values("起始增速")["增速标签"].drop_duplicates().tolist()
        rate_order = heat.sort_values("折现率")["折现率标签"].drop_duplicates().tolist()
        st.altair_chart(
            alt.Chart(heat)
            .mark_rect()
            .encode(
                x=alt.X("增速标签:N", sort=growth_order, title="起始增速"),
                y=alt.Y("折现率标签:N", sort=rate_order, title="折现率"),
                color=alt.Color("每股价值:Q", title="元/股"),
                tooltip=[
                    alt.Tooltip("折现率标签:N", title="折现率"),
                    alt.Tooltip("增速标签:N", title="起始增速"),
                    alt.Tooltip("每股价值:Q", format=".2f", title="元/股"),
                ],
            )
            .properties(height=280),
            use_container_width=True,
        )
        st.caption("基准情景附近的每股价值。中间一格是当前折现率和起始增速。")


def _render_chan() -> None:
    runs = list_chan()
    if not runs:
        st.info("还没有缠论研究结果。本机生成报告后，运行 python -m strategy.publish_site。")
        return
    selected = st.selectbox("缠论编号", options=[item.name for item in runs])
    run = next(item for item in runs if item.name == selected)
    decision = str(run.summary.get("decision") or "")
    st.metric("决策", _DECISIONS.get(decision, decision or MISSING))
    gaps = run.summary.get("known_gaps") or []
    if gaps:
        st.caption("口径：" + "；".join(str(item) for item in gaps))
    if not run.periods.empty:
        st.dataframe(run.periods, width="stretch", hide_index=True)
    if not run.equity.empty and "equity" in run.equity.columns:
        curve = run.equity.copy()
        curve["trade_date"] = pd.to_datetime(curve["trade_date"])
        st.line_chart(curve.set_index("trade_date")["equity"])
    if run.report:
        st.markdown(run.report)


def _render_books() -> None:
    books = list_books()
    if not books:
        st.info(
            "还没有交易清单。本机运行 python -m ptrade.export_book --asof YYYYMMDD --out fundamental_book.json，"
            "再运行 python -m strategy.publish_site --book fundamental_book.json。"
        )
        return
    selected = st.selectbox("清单日期", options=[item.name for item in books], format_func=lambda key: next(item.label for item in books if item.name == key))
    book = next(item for item in books if item.name == selected)
    ranked = pd.DataFrame(book.payload.get("ranked") or [])
    st.caption(f"目标新开仓 {book.payload.get('top_n', 8)} 只。页面只提供下载，下单仍在 PTrade 客户端完成。")
    if not ranked.empty:
        st.dataframe(ranked.rename(columns={"ts_code": "代码", "rank": "名次", "composite": "综合分"}), width="stretch", hide_index=True)
    st.download_button(
        "下载排名清单",
        data=json.dumps(book.payload, ensure_ascii=False, indent=2).encode("utf-8"),
        file_name=f"fundamental-book-{book.name}.json",
        mime="application/json",
    )


def _render_etf_rotation() -> None:
    root = Path(_HERE) / "backtests" / "etf_rotation"
    summary_path = root / "summary.json"
    equity_path = root / "equity.parquet"
    annual_path = root / "annual.parquet"
    if not (summary_path.exists() and equity_path.exists() and annual_path.exists()):
        st.info("还没有 ETF 轮动回测数据。请先在本机运行 python -m backtest.etf_rotation_verify --export-web。")
        return

    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    equity = pd.read_parquet(equity_path)
    annual = pd.read_parquet(annual_path)
    equity["trade_date"] = pd.to_datetime(equity["trade_date"])

    st.subheader(summary.get("strategy") or "ETF 动量轮动回测")
    st.caption(
        f"区间：{summary['start_date']} ~ {summary['end_date']} | 回看窗口：{summary['lookback_label']} | "
        f"双边佣金：万{summary['commission_ratio'] * 10000:g} | 动量阈值：{summary['min_momentum'] * 100:.1f}%"
    )

    latest = summary.get("latest_metrics") or {}
    align = summary.get("align_metrics") or {}
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("全区间年化收益", f"{latest.get('cagr', 0.0) * 100:.2f}%")
    c2.metric(f"至 {summary['align_end_date']} 年化", f"{align.get('cagr', 0.0) * 100:.2f}%", delta="原图 27.28%")
    c3.metric("最大回撤", f"{latest.get('max_drawdown', 0.0) * 100:.2f}%")
    c4.metric(
        "夏普比率",
        f"{latest.get('sharpe', 0.0):.2f}",
        help="日收益率均值 / 日收益率波动率 × √252（未扣无风险利率）。衡量每承担 1 份日常波动换回多少收益，越高越好，大于 1 说明收益能覆盖波动。",
    )
    c5.metric(
        "卡玛比率",
        f"{latest.get('calmar', 0.0):.2f}",
        help="年化收益率 / |最大回撤|。衡量每承受 1 份历史最大回撤换回多少年化收益，越高越好，等于 1 表示约 1 年平均收益可补回最深回撤。",
    )
    st.caption(
        "指标说明：**夏普比率**衡量每承担 1 份日常波动换回多少收益（本页按日收益均值/波动率×√252，越高越好，>1 较优）；"
        "**卡玛比率** = 年化收益 / |最大回撤|，衡量承受最深回撤换回多少年化收益（越高越好，约 1/卡玛比率 年可补回最大回撤）。"
    )

    # 策略原理：择时 / 买入 / 卖出时机说明
    with st.expander("策略规则详解：择时、买入与卖出时机（点击收起/展开）", expanded=True):
        st.markdown(
            "**触发时点**：每个交易日 **14:50** 计算创业板 ETF（`159915.SZ`）、纳指 ETF（`513100.SS`）、上证指数（`000001.SS`）"
            "三者的 **近 21 个交易日前复权涨幅**（`14:50 最新价 / 21 交易日前收盘价 - 1`）。"
        )
        t_col, b_col, s_col = st.columns(3)
        with t_col:
            st.markdown("##### 1. 择时机制（两道过滤网）")
            st.markdown(
                "- **横向相对择时**：上证指数仅做比较基准、不参与买入；一旦**上证指数涨幅排第一**，直接空仓。\n"
                "- **纵向绝对择时**：即使某只 ETF 排第一，涨幅也必须**严格大于 `0.1%`**，否则判定无趋势，直接空仓。\n"
                "- 只有同时满足「非上证领涨」且「第一名 `> 0.1%`」才进场。"
            )
        with b_col:
            st.markdown("##### 2. 买入时机")
            st.markdown(
                "- **买创业板 ETF**：创业板涨幅严格最大且 `> 0.1%`，若当前未持有则满仓买入。\n"
                "- **买纳指 ETF**：纳指涨幅严格最大且 `> 0.1%`，若当前未持有则满仓买入。\n"
                "- 若已持有目标 ETF 则**保持不动**；目标涨停时跳过买入，按 100 份整手、3 位小数限价下单。"
            )
        with s_col:
            st.markdown("##### 3. 卖出时机")
            st.markdown(
                "- **轮动换仓卖出**：持有 A 时，14:50 另一只 ETF B 反超为第一且 `> 0.1%`，则**先清仓 A、再满仓买 B**。\n"
                "- **避险清仓卖出**：上证指数反超为第一，或三者最高涨幅回落至 `<= 0.1%`，全部清仓转为空仓现金。\n"
                "- 不设固定止损线，依靠每日重算趋势实现动态止损；持仓跌停时顺延不强卖。"
            )
        st.caption("完整文字版说明已同步保存至 docs/ptrade/strategy/etf_momentum_rotation.md。")

    # 1. 净值曲线对比（策略 vs 创业板ETF vs 纳指ETF vs 上证指数）
    st.markdown("#### 净值曲线对比")
    use_log = st.checkbox("使用对数坐标（推荐，便于观察长期复利）", value=True, key="etf_rot_log")
    nav_long = equity.rename(
        columns={
            "equity": "轮动策略",
            "cyb_nav": "创业板ETF (159915)",
            "ndx_nav": "纳指ETF (513100)",
            "sh_nav": "上证指数 (000001)",
        }
    ).melt(
        id_vars=["trade_date"],
        value_vars=["轮动策略", "创业板ETF (159915)", "纳指ETF (513100)", "上证指数 (000001)"],
        var_name="标的",
        value_name="净值",
    )
    y_scale = alt.Scale(type="log") if use_log else alt.Scale(type="linear")
    nav_chart = (
        alt.Chart(nav_long)
        .mark_line(strokeWidth=2)
        .encode(
            x=alt.X("trade_date:T", title="日期"),
            y=alt.Y("净值:Q", title="累计净值（首日=1.0）", scale=y_scale),
            color=alt.Color("标的:N", title="曲线"),
            tooltip=[
                alt.Tooltip("trade_date:T", title="日期", format="%Y-%m-%d"),
                alt.Tooltip("标的:N", title="标的"),
                alt.Tooltip("净值:Q", title="净值", format=".3f"),
            ],
        )
        .properties(height=360)
        .interactive()
    )
    st.altair_chart(nav_chart, use_container_width=True)

    # 2. 动态回撤曲线
    st.markdown("#### 策略动态回撤")
    dd_chart = (
        alt.Chart(equity)
        .mark_area(opacity=0.45, color="#d62728")
        .encode(
            x=alt.X("trade_date:T", title="日期"),
            y=alt.Y("drawdown:Q", title="回撤", axis=alt.Axis(format="%")),
            tooltip=[
                alt.Tooltip("trade_date:T", title="日期", format="%Y-%m-%d"),
                alt.Tooltip("drawdown:Q", title="回撤", format=".2%"),
                alt.Tooltip("holding:N", title="当日持仓"),
            ],
        )
        .properties(height=200)
        .interactive()
    )
    st.altair_chart(dd_chart, use_container_width=True)

    # 3. 年度收益率对比柱状图（实测 vs 原图）
    st.markdown("#### 年度收益率对比（实测 vs 原图）")
    ann_plot = annual[["year", "annual_return", "ref_return"]].copy()
    ann_plot["year"] = ann_plot["year"].astype(str)
    ann_long = ann_plot.rename(columns={"annual_return": "实测收益", "ref_return": "原图参考"}).melt(
        id_vars=["year"],
        value_vars=["实测收益", "原图参考"],
        var_name="口径",
        value_name="收益率",
    ).dropna(subset=["收益率"])
    bar_chart = (
        alt.Chart(ann_long)
        .mark_bar()
        .encode(
            x=alt.X("year:N", title="年份"),
            xOffset="口径:N",
            y=alt.Y("收益率:Q", title="年度收益率", axis=alt.Axis(format="%")),
            color=alt.Color("口径:N", title="口径"),
            tooltip=[
                alt.Tooltip("year:N", title="年份"),
                alt.Tooltip("口径:N", title="口径"),
                alt.Tooltip("收益率:Q", title="收益率", format=".2%"),
            ],
        )
        .properties(height=280)
    )
    st.altair_chart(bar_chart, use_container_width=True)

    # 4. 持仓占比与逐年明细表
    ratio = summary.get("holding_ratio") or {}
    r1, r2, r3 = st.columns(3)
    r1.metric("持有创业板 ETF 天数占比", f"{ratio.get('159915.SZ', 0.0) * 100:.1f}%")
    r2.metric("持有纳指 ETF 天数占比", f"{ratio.get('513100.SS', 0.0) * 100:.1f}%")
    r3.metric("空仓现金天数占比", f"{ratio.get('CASH', 0.0) * 100:.1f}%")

    st.markdown("#### 逐年明细表")
    table = pd.DataFrame(
        {
            "年份": annual["year"].astype(int),
            "实测次数": annual["trades"].astype(int),
            "原图次数": annual["ref_trades"].map(lambda v: "-" if pd.isna(v) else f"{int(v)}"),
            "实测胜率": annual["win_rate"].map(lambda v: f"{v * 100:.2f}%"),
            "原图胜率": annual["ref_win_rate"].map(lambda v: "-" if pd.isna(v) else f"{v * 100:.2f}%"),
            "实测收益": annual["annual_return"].map(lambda v: f"{v * 100:.2f}%"),
            "原图收益": annual["ref_return"].map(lambda v: "-" if pd.isna(v) else f"{v * 100:.2f}%"),
            "实测均持(交易日)": annual["avg_hold_days"].map(lambda v: f"{v:.2f}"),
            "原图均持(自然日)": annual["ref_avg_days"].map(lambda v: "-" if pd.isna(v) else f"{v:.2f}"),
        }
    )
    st.dataframe(table, width="stretch", hide_index=True)


def _choice_label(code: str, options: list[str], names: list[str]) -> str:
    name = names[options.index(code)] if code in options else ""
    return f"{code}  {name}".strip()


st.set_page_config(page_title="研究记录", layout="wide")
st.title("研究记录")
st.caption("这是按公告日整理的研究记录，不是买卖建议。")

snapshots = visible_snapshots()
snapshot = None
if snapshots:
    selected_labels = {item.asof: item.label for item in snapshots}
    selected = st.sidebar.selectbox(
        "截面日",
        options=[item.asof for item in snapshots],
        format_func=lambda key: selected_labels[key],
        index=len(snapshots) - 1,
    )
    snapshot = next(item for item in snapshots if item.asof == selected)
    if snapshot.sample:
        st.warning("当前是示例数据，用来看页面长什么样。发布真实截面后，这个日期会从列表里消失。")

holding_tab, reject_tab, backtest_tab, etf_rot_tab, research_tab, valuation_tab, chan_tab, structure_tab, pulsen_tab, macro_tab, book_tab, about_tab = st.tabs(
    ["候选持仓", "为什么没入选", "回测", "ETF 轮动", "研究结论", "估值", "缠论", "分型与价格结构", "PulseN", "Fama-French 五因子模型", "交易清单", "这些数字怎么来的"]
)
with holding_tab:
    if snapshot is None:
        st.info("还没有可展示的截面。在本机运行 python -m strategy.publish --asof YYYYMMDD --top 8。")
    else:
        _render_holdings(snapshot)
with reject_tab:
    if snapshot is None:
        st.info("还没有可展示的截面。在本机运行 python -m strategy.publish --asof YYYYMMDD --top 8。")
    else:
        _render_rejections(snapshot)
with backtest_tab:
    _render_backtest()
with etf_rot_tab:
    _render_etf_rotation()
with research_tab:
    _render_research()
with valuation_tab:
    _render_valuations()
with chan_tab:
    _render_chan()
with structure_tab:
    render_price_structure_board()
with pulsen_tab:
    render_pulsen_board()
with macro_tab:
    render_macro_board()
with book_tab:
    _render_books()
with about_tab:
    if snapshot is None:
        st.info("发布一个截面后，这里会显示打分口径。")
    else:
        _render_about(snapshot)
