"""「缠论分型与价格结构」交互看板（Streamlit + Altair）。"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

_ROOT = str(Path(__file__).resolve().parent.parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from hithink_market import (
    ADJUST_LABELS,
    PRESET_STOCKS,
    WINDOW_OPTIONS,
    HithinkApiError,
    fetch_daily_bars,
    has_api_key,
    search_a_shares,
)
from strategy.chan.structure import PriceStructure, extract_price_structure, inspect_bar_position


@st.cache_data(ttl=300, show_spinner=False)
def _cached_search(query: str) -> list[dict[str, str]]:
    return search_a_shares(query, limit=12)


@st.cache_data(ttl=1800, show_spinner=False)
def _cached_daily(thscode: str, window_days: int, adjust: str, nonce: int):
    return fetch_daily_bars(
        thscode,
        window_days=window_days,
        adjust=adjust,
        force_refresh=nonce > 0,
    )


def _extract_selected_date(chart_state: Any) -> str | None:
    """从 st.altair_chart(on_select='rerun') 返回值中安全提取点击的 date_str。"""
    if chart_state is None:
        return None
    selection = None
    if isinstance(chart_state, dict):
        selection = chart_state.get("selection")
    else:
        selection = getattr(chart_state, "selection", None)
    if not selection:
        return None
    picked = selection.get("pick_bar") if isinstance(selection, dict) else getattr(selection, "pick_bar", None)
    if isinstance(picked, list) and picked:
        first = picked[0]
        if isinstance(first, dict) and first.get("date_str"):
            return str(first["date_str"])
    if isinstance(picked, dict):
        values = picked.get("date_str")
        if isinstance(values, list) and values:
            return str(values[0])
        if isinstance(values, str) and values:
            return values
    return None


def _build_tick_dates(dates: list[str], max_ticks: int = 12) -> list[str]:
    if len(dates) <= max_ticks:
        return dates
    step = max(1, len(dates) // max_ticks)
    ticks = dates[::step]
    if dates[-1] not in ticks:
        ticks.append(dates[-1])
    return ticks


def _build_bi_line_frame(bis: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for _, bi in bis.iterrows():
        bid = int(bi["bi_id"])
        status = str(bi["status_label"])
        direction = str(bi["direction_label"])
        rows.append(
            {
                "bi_id": bid,
                "seq": 0,
                "date_str": pd.Timestamp(bi["start_date"]).strftime("%Y-%m-%d"),
                "price": float(bi["start_value"]),
                "status_label": status,
                "direction_label": direction,
                "change_pct": float(bi["change_pct"]),
            }
        )
        rows.append(
            {
                "bi_id": bid,
                "seq": 1,
                "date_str": pd.Timestamp(bi["end_date"]).strftime("%Y-%m-%d"),
                "price": float(bi["end_value"]),
                "status_label": status,
                "direction_label": direction,
                "change_pct": float(bi["change_pct"]),
            }
        )
    return pd.DataFrame(rows)


def _build_xd_line_frame(xds: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for _, xd in xds.iterrows():
        xid = int(xd["xd_id"])
        rows.append(
            {
                "xd_id": xid,
                "seq": 0,
                "date_str": pd.Timestamp(xd["start_date"]).strftime("%Y-%m-%d"),
                "price": float(xd["start_value"]),
                "direction_label": str(xd["direction_label"]),
                "status_label": str(xd["status_label"]),
            }
        )
        rows.append(
            {
                "xd_id": xid,
                "seq": 1,
                "date_str": pd.Timestamp(xd["end_date"]).strftime("%Y-%m-%d"),
                "price": float(xd["end_value"]),
                "direction_label": str(xd["direction_label"]),
                "status_label": str(xd["status_label"]),
            }
        )
    return pd.DataFrame(rows)


def build_structure_chart(
    structure: PriceStructure,
    *,
    selected_date: str | None,
    show_fractals: bool = True,
    show_bis: bool = True,
    show_xds: bool = False,
    show_centers: bool = True,
    show_events: bool = True,
) -> alt.LayerChart:
    """构建带点击选点参数的 Altair 缠论 K 线分层图。"""
    bars = structure.bars.copy()
    bars["date_str"] = pd.to_datetime(bars["trade_date"]).dt.strftime("%Y-%m-%d")
    bars["trend"] = bars.apply(lambda r: "涨" if float(r["close"]) >= float(r["open"]) else "跌", axis=1)
    ordered_dates = bars["date_str"].tolist()
    tick_dates = _build_tick_dates(ordered_dates, max_ticks=12)

    y_min = float(bars["low"].min())
    y_max = float(bars["high"].max())
    pad = max((y_max - y_min) * 0.06, 0.05)
    y_scale = alt.Scale(domain=[y_min - pad, y_max + pad], zero=False)
    x_enc = alt.X(
        "date_str:O",
        sort=ordered_dates,
        title="交易日（点击任意 K 线查看缠论位置）",
        axis=alt.Axis(values=tick_dates, labelAngle=-35),
    )

    color_scale = alt.Scale(domain=["涨", "跌"], range=["#dc2626", "#16a34a"])
    pick_bar = alt.selection_point(name="pick_bar", fields=["date_str"], on="click", empty=False)
    bar_width = 7 if len(bars) <= 140 else (4 if len(bars) <= 320 else 2.5)

    layers: list[alt.Chart] = []

    # 1. 价格重叠区间（笔中枢）底层半透明色带
    if show_centers and not structure.centers.empty:
        bi_centers = structure.centers.loc[structure.centers["level"].eq("bi")].copy()
        if not bi_centers.empty:
            bi_centers["start_str"] = pd.to_datetime(bi_centers["start_date"]).dt.strftime("%Y-%m-%d")
            bi_centers["end_str"] = pd.to_datetime(bi_centers["end_date"]).dt.strftime("%Y-%m-%d")
            center_layer = (
                alt.Chart(bi_centers)
                .mark_rect(opacity=0.18, color="#f59e0b", stroke="#d97706", strokeWidth=1)
                .encode(
                    x=alt.X("start_str:O", sort=ordered_dates),
                    x2=alt.X2("end_str:O"),
                    y=alt.Y("zd:Q", scale=y_scale),
                    y2=alt.Y2("zg:Q"),
                    tooltip=[
                        alt.Tooltip("level_label:N", title="级别"),
                        alt.Tooltip("start_str:N", title="开始日期"),
                        alt.Tooltip("end_str:N", title="结束日期"),
                        alt.Tooltip("zg:Q", title="中枢上沿(ZG)", format=".2f"),
                        alt.Tooltip("zd:Q", title="中枢下沿(ZD)", format=".2f"),
                        alt.Tooltip("unit_count:Q", title="包含笔数"),
                    ],
                )
            )
            layers.append(center_layer)

    # 2. 日 K 线影线 + 实体 + 全列透明点击热区
    tooltips = [
        alt.Tooltip("date_str:N", title="交易日"),
        alt.Tooltip("open:Q", title="开盘", format=".2f"),
        alt.Tooltip("high:Q", title="最高", format=".2f"),
        alt.Tooltip("low:Q", title="最低", format=".2f"),
        alt.Tooltip("close:Q", title="收盘", format=".2f"),
        alt.Tooltip("change_pct:Q", title="涨跌幅(%)", format=".2f"),
    ]
    wicks = (
        alt.Chart(bars)
        .mark_rule(strokeWidth=1.1)
        .encode(
            x=x_enc,
            y=alt.Y("low:Q", title="价格", scale=y_scale),
            y2=alt.Y2("high:Q"),
            color=alt.Color("trend:N", scale=color_scale, legend=None),
        )
    )
    bodies = (
        alt.Chart(bars)
        .mark_bar(size=bar_width)
        .encode(
            x=x_enc,
            y=alt.Y("open:Q", scale=y_scale),
            y2=alt.Y2("close:Q"),
            color=alt.Color("trend:N", scale=color_scale, legend=None),
        )
    )
    hitbox_df = bars[["date_str", "open", "high", "low", "close", "change_pct"]].copy()
    hitbox_df["hit_low"] = y_min - pad
    hitbox_df["hit_high"] = y_max + pad
    hitbox = (
        alt.Chart(hitbox_df)
        .mark_bar(size=max(bar_width + 3, 6), opacity=0.01)
        .encode(
            x=x_enc,
            y=alt.Y("hit_low:Q", scale=y_scale),
            y2=alt.Y2("hit_high:Q"),
            tooltip=tooltips,
        )
        .add_params(pick_bar)
    )
    layers.extend([wicks, bodies, hitbox])

    # 3. 笔连线（已确认实线，延伸中虚线）
    if show_bis and not structure.bis.empty:
        bi_lines = _build_bi_line_frame(structure.bis)
        confirmed_lines = bi_lines.loc[bi_lines["status_label"].eq("已确认")]
        active_lines = bi_lines.loc[bi_lines["status_label"].eq("延伸中")]
        if not confirmed_lines.empty:
            layers.append(
                alt.Chart(confirmed_lines)
                .mark_line(color="#2563eb", strokeWidth=1.8)
                .encode(
                    x=x_enc,
                    y=alt.Y("price:Q", scale=y_scale),
                    detail="bi_id:N",
                    order="seq:Q",
                )
            )
        if not active_lines.empty:
            layers.append(
                alt.Chart(active_lines)
                .mark_line(color="#64748b", strokeWidth=1.8, strokeDash=[5, 4])
                .encode(
                    x=x_enc,
                    y=alt.Y("price:Q", scale=y_scale),
                    detail="bi_id:N",
                    order="seq:Q",
                )
            )

    # 4. 线段连线
    if show_xds and not structure.xds.empty:
        xd_lines = _build_xd_line_frame(structure.xds)
        layers.append(
            alt.Chart(xd_lines)
            .mark_line(color="#7c3aed", strokeWidth=2.6, opacity=0.8)
            .encode(
                x=x_enc,
                y=alt.Y("price:Q", scale=y_scale),
                detail="xd_id:N",
                order="seq:Q",
            )
        )

    # 5. 顶底分型三角标记
    if show_fractals and not structure.fractals.empty:
        fx = structure.fractals.copy()
        fx["date_str"] = pd.to_datetime(fx["trade_date"]).dt.strftime("%Y-%m-%d")
        offset = max((y_max - y_min) * 0.022, 0.02)
        top_fx = fx.loc[fx["kind"].eq("top")].copy()
        bot_fx = fx.loc[fx["kind"].eq("bottom")].copy()
        if not top_fx.empty:
            top_fx["plot_y"] = top_fx["value"] + offset
            layers.append(
                alt.Chart(top_fx)
                .mark_point(shape="triangle-down", size=65, filled=True)
                .encode(
                    x=x_enc,
                    y=alt.Y("plot_y:Q", scale=y_scale),
                    color=alt.condition(alt.datum.confirmed, alt.value("#b91c1c"), alt.value("#fca5a5")),
                    tooltip=[
                        alt.Tooltip("date_str:N", title="分型日期"),
                        alt.Tooltip("kind_label:N", title="类型"),
                        alt.Tooltip("status_label:N", title="状态"),
                        alt.Tooltip("value:Q", title="极值", format=".2f"),
                    ],
                )
            )
        if not bot_fx.empty:
            bot_fx["plot_y"] = bot_fx["value"] - offset
            layers.append(
                alt.Chart(bot_fx)
                .mark_point(shape="triangle-up", size=65, filled=True)
                .encode(
                    x=x_enc,
                    y=alt.Y("plot_y:Q", scale=y_scale),
                    color=alt.condition(alt.datum.confirmed, alt.value("#15803d"), alt.value("#86efac")),
                    tooltip=[
                        alt.Tooltip("date_str:N", title="分型日期"),
                        alt.Tooltip("kind_label:N", title="类型"),
                        alt.Tooltip("status_label:N", title="状态"),
                        alt.Tooltip("value:Q", title="极值", format=".2f"),
                    ],
                )
            )

    # 6. 已确认买卖点
    if show_events and not structure.events.empty:
        ev = structure.events.copy()
        ev["date_str"] = pd.to_datetime(ev["structure_date"]).dt.strftime("%Y-%m-%d")
        ev["confirm_str"] = pd.to_datetime(ev["confirm_date"]).dt.strftime("%Y-%m-%d")
        ev["side"] = ev["kind"].map(lambda k: "买点" if str(k).startswith("buy") else "卖点")
        ev = ev.loc[ev["date_str"].isin(ordered_dates)]
        if not ev.empty:
            layers.append(
                alt.Chart(ev)
                .mark_point(shape="diamond", size=110, filled=True)
                .encode(
                    x=x_enc,
                    y=alt.Y("price:Q", scale=y_scale),
                    color=alt.Color(
                        "side:N",
                        scale=alt.Scale(domain=["买点", "卖点"], range=["#0f766e", "#be123c"]),
                        legend=None,
                    ),
                    tooltip=[
                        alt.Tooltip("kind_label:N", title="已确认信号"),
                        alt.Tooltip("date_str:N", title="结构端点日"),
                        alt.Tooltip("confirm_str:N", title="信号确认日"),
                        alt.Tooltip("price:Q", title="结构价", format=".2f"),
                        alt.Tooltip("defend_price:Q", title="防守价", format=".2f"),
                        alt.Tooltip("basis:N", title="依据"),
                    ],
                )
            )
            layers.append(
                alt.Chart(ev)
                .mark_text(dy=-14, fontSize=11, fontWeight="bold")
                .encode(
                    x=x_enc,
                    y=alt.Y("price:Q", scale=y_scale),
                    text="kind_label:N",
                    color=alt.Color(
                        "side:N",
                        scale=alt.Scale(domain=["买点", "卖点"], range=["#0f766e", "#be123c"]),
                        legend=None,
                    ),
                )
            )

    # 7. 当前选中 K 线的高亮竖线
    if selected_date and selected_date in ordered_dates:
        sel_df = pd.DataFrame({"date_str": [selected_date]})
        layers.append(
            alt.Chart(sel_df)
            .mark_rule(color="#2563eb", strokeDash=[4, 3], strokeWidth=1.6)
            .encode(x=x_enc)
        )

    return alt.layer(*layers).properties(height=470).configure_axis(grid=True, gridOpacity=0.25)


def _render_inspector(structure: PriceStructure, selected_date: str) -> None:
    pos = inspect_bar_position(structure, selected_date)
    if not pos.get("found"):
        st.info(str(pos.get("summary_text") or "暂无位置信息。"))
        return

    st.markdown("#### 当前选中 K 线的缠论位置")
    st.info(str(pos["summary_text"]))

    c1, c2, c3, c4 = st.columns(4)
    chg = pos.get("change_pct")
    chg_text = f"{chg:+.2f}%" if isinstance(chg, (int, float)) else None
    c1.metric(f"收盘价（{pos['trade_date']:%Y-%m-%d}）", f"{pos['close']:.2f}", chg_text)

    bi = pos.get("bi")
    if isinstance(bi, dict):
        c2.metric(
            f"所在笔（第 {bi['bi_id']} 笔）",
            f"{bi['direction_label']} · {bi['status_label']}",
            f"{bi['change_pct']:+.2f}%",
        )
    else:
        c2.metric("所在笔", "新笔酝酿中")

    bc = pos.get("bi_center")
    if isinstance(bc, dict):
        c3.metric(
            "相对笔中枢",
            str(bc["zone_status"]),
            f"[{bc['zd']:.2f}, {bc['zg']:.2f}]",
        )
    else:
        c3.metric("相对笔中枢", "窗口内尚无笔中枢")

    fx = pos.get("fractal")
    if isinstance(fx, dict):
        c4.metric("分型命中", f"{fx['kind_label']}（{fx['status_label']}）", f"极值 {fx['value']:.2f}")
    else:
        c4.metric("分型命中", "非分型极值日", "包含合并K线" if pos.get("is_merged") else "独立K线")

    left, right = st.columns(2)
    with left:
        st.markdown("**波段与分型详情**")
        st.write(
            f"- 当日 OHLC：开 `{pos['open']:.2f}` / 高 `{pos['high']:.2f}` / "
            f"低 `{pos['low']:.2f}` / 收 `{pos['close']:.2f}`"
        )
        if isinstance(bi, dict):
            endpoint_note = "（当日为笔端点）" if bi["is_endpoint"] else ""
            st.write(
                f"- 笔区间：`{bi['start_date']:%Y-%m-%d}` ({bi['start_value']:.2f}) -> "
                f"`{bi['end_date']:%Y-%m-%d}` ({bi['end_value']:.2f}) {endpoint_note}"
            )
        xd = pos.get("xd")
        if isinstance(xd, dict):
            st.write(
                f"- 所在线段：第 {xd['xd_id']} 段 {xd['direction_label']}（{xd['status_label']}，"
                f"`{xd['start_date']:%Y-%m-%d}` -> `{xd['end_date']:%Y-%m-%d}`）"
            )
        else:
            st.write("- 所在线段：当前位置尚未归属已形成的线段")

    with right:
        st.markdown("**价格重叠区间（中枢）与确认信号**")
        if isinstance(bc, dict):
            span_label = "处于中枢时间跨度内" if bc["in_time_span"] else "延续参考最近笔中枢"
            st.write(
                f"- 最近笔中枢（{span_label}）：`{bc['start_date']:%Y-%m-%d}` ~ `{bc['end_date']:%Y-%m-%d}`，"
                f"重叠区 `[ZD {bc['zd']:.2f}, ZG {bc['zg']:.2f}]`，"
                f"距 ZG `{bc['dist_to_zg_pct']:+.2f}%` / 距 ZD `{bc['dist_to_zd_pct']:+.2f}%`"
            )
        else:
            st.write("- 最近笔中枢：截至该日尚未形成三笔重叠")
        events_on_day = pos.get("events_on_day") or []
        if events_on_day:
            for item in events_on_day:
                st.write(
                    f"- 当日信号：**{item['kind_label']}**（{item['role']}），"
                    f"结构日 `{item['structure_date']:%Y-%m-%d}` / 确认日 `{item['confirm_date']:%Y-%m-%d}`，"
                    f"防守价 `{item['defend_price']:.2f}`"
                )
        latest_ev = pos.get("latest_confirmed_event")
        if isinstance(latest_ev, dict):
            st.write(
                f"- 截至当日最近已确认信号：{latest_ev['kind_label']}（"
                f"结构日 `{latest_ev['structure_date']:%Y-%m-%d}`，确认日 `{latest_ev['confirm_date']:%Y-%m-%d}`，"
                f"防守价 `{latest_ev['defend_price']:.2f}`）"
            )
        else:
            st.write("- 截至当日最近已确认信号：无")


def _render_tables(structure: PriceStructure) -> None:
    fx_tab, bi_tab, zs_tab, ev_tab = st.tabs(["顶底分型", "笔清单", "价格重叠区间（中枢）", "已确认买卖点"])
    with fx_tab:
        if structure.fractals.empty:
            st.caption("当前窗口内未识别出分型。")
        else:
            view = structure.fractals[["trade_date", "kind_label", "value", "high", "low", "status_label"]].copy()
            view["trade_date"] = pd.to_datetime(view["trade_date"]).dt.strftime("%Y-%m-%d")
            view.columns = ["日期", "分型类型", "分型极值", "最高", "最低", "确认状态"]
            st.dataframe(view.iloc[::-1], width="stretch", hide_index=True)

    with bi_tab:
        if structure.bis.empty:
            st.caption("当前窗口内未形成完整笔。")
        else:
            view = structure.bis[
                ["bi_id", "direction_label", "start_date", "start_value", "end_date", "end_value", "change_pct", "status_label"]
            ].copy()
            view["start_date"] = pd.to_datetime(view["start_date"]).dt.strftime("%Y-%m-%d")
            view["end_date"] = pd.to_datetime(view["end_date"]).dt.strftime("%Y-%m-%d")
            view.columns = ["序号", "方向", "起点日期", "起点价", "终点日期", "终点价", "涨跌幅(%)", "状态"]
            st.dataframe(view.iloc[::-1], width="stretch", hide_index=True)

    with zs_tab:
        if structure.centers.empty:
            st.caption("当前窗口内未形成价格重叠区间（中枢）。")
        else:
            view = structure.centers[
                ["center_id", "level_label", "start_date", "end_date", "zd", "zg", "dd", "gg", "unit_count"]
            ].copy()
            view["start_date"] = pd.to_datetime(view["start_date"]).dt.strftime("%Y-%m-%d")
            view["end_date"] = pd.to_datetime(view["end_date"]).dt.strftime("%Y-%m-%d")
            view.columns = ["序号", "级别", "开始日期", "结束日期", "下沿(ZD)", "上沿(ZG)", "最低(DD)", "最高(GG)", "构成单元数"]
            st.dataframe(view.iloc[::-1], width="stretch", hide_index=True)

    with ev_tab:
        if structure.events.empty:
            st.caption("当前窗口内没有逐日回放确认的二买/三买/卖点。")
        else:
            view = structure.events[
                ["kind_label", "structure_date", "confirm_date", "price", "defend_price", "basis"]
            ].copy()
            view["structure_date"] = pd.to_datetime(view["structure_date"]).dt.strftime("%Y-%m-%d")
            view["confirm_date"] = pd.to_datetime(view["confirm_date"]).dt.strftime("%Y-%m-%d")
            view.columns = ["信号", "结构端点日", "确认日", "结构价", "防守价", "依据"]
            st.dataframe(view.iloc[::-1], width="stretch", hide_index=True)


def _render_chan_ideas() -> None:
    st.markdown("#### 缠论在这里看什么")
    st.write(
        "缠论看的是价格自己走出的结构。分型标出转折，笔把相邻转折连成一段，"
        "中枢是连续几笔重叠出来的价格区间，买卖点要等这段结构被后面的走势确认后才记下来。"
        "下面按这个顺序读图。"
    )
    st.markdown(
        """
1. **包含处理。** 相邻 K 线如果一根包住另一根，先按方向合并，再找分型。图上看到的合并后 K 线数，会少于原始日线根数。
2. **顶底分型。** 三根处理后的 K 线里，中间一根最高，记为顶分型；中间一根最低，记为底分型。分型是后面成笔的端点。
3. **笔。** 一笔连接一个顶和一个底，中间要隔开足够的 K 线。这里用 81 课笔标准。最后一笔还在延伸时画成虚线，前面已经走完的笔画成实线。
4. **线段。** 线段由连续的笔构成，用来看比单笔更大一级的方向。默认先不画，需要时再打开。
5. **中枢。** 连续至少三笔的价格重叠部分构成中枢。下沿叫 ZD，上沿叫 ZG。价格在中枢里来回，说明这段重叠还在；离开后再回来，才进入买卖点判断。
6. **买卖点。** 笔二买、笔三买和对应卖点，要等回抽那一笔被后一笔锁定后才确认。结构端点日是转折发生的那天，确认日是后来才知道这个转折成立的那天。页面只记录已经确认的点，不用后面的行情改写更早的判断。
"""
    )
    st.caption("点图中任意一根 K 线，可以看到当天落在哪一笔、相对哪一个中枢，以及截至当天最近一次已确认信号。")


def render_price_structure_board() -> None:
    """渲染「缠论分型与价格结构」交互看板。"""
    st.subheader("缠论分型与价格结构")
    st.caption(
        "缠论在这一页就是分型与价格结构。"
        "基于同花顺公开日线数据与 chan-lun-core 1.2.2（81 课笔标准），"
        "提取顶底分型、笔、线段、中枢，以及已经确认的买卖点。"
        "研究展示不构成投资建议。"
    )
    _render_chan_ideas()

    if not has_api_key():
        st.warning(
            "未检测到同花顺公开 API Key（`HITHINK_FINANCE_API_KEY`）。"
            "请先在仓库根目录 `.env` 中配置 `HITHINK_FINANCE_API_KEY`（可在 https://fuyao.aicubes.cn/admin/ 获取），"
            "配置后刷新页面即可实时检索 A 股并加载日线。"
        )
        return

    # 顶部控制栏：标的快选 + 搜索切换 + 历史窗口 + 复权口径
    top1, top2, top3, top4, top5 = st.columns([2.2, 2.2, 1.2, 1.1, 0.9])
    preset_codes = [code for code, _ in PRESET_STOCKS]
    preset_names = {code: name for code, name in PRESET_STOCKS}

    with top1:
        preset_code = st.selectbox(
            "常用标的",
            options=preset_codes,
            format_func=lambda code: f"{code} {preset_names[code]}",
            key="chan_board_preset",
        )
    with top2:
        keyword = st.text_input(
            "搜索其他 A 股（代码或简称）",
            placeholder="例如 600941 或 中国移动",
            key="chan_board_search",
        ).strip()

    active_code = preset_code
    active_name = preset_names.get(preset_code, "")

    if keyword:
        try:
            hits = _cached_search(keyword)
        except HithinkApiError as exc:
            st.error(f"标的检索失败：{exc}")
            hits = []
        if hits:
            hit_map = {item["thscode"]: item["name"] for item in hits}
            chosen = st.selectbox(
                "搜索结果（选择后立即切换标的）",
                options=list(hit_map.keys()),
                format_func=lambda code: f"{code} {hit_map[code]}".strip(),
                key="chan_board_search_pick",
            )
            active_code = chosen
            active_name = hit_map.get(chosen, "")
        else:
            st.caption(f"未检索到与「{keyword}」匹配的 A 股标的，继续展示常用标的。")

    with top3:
        window_label = st.selectbox(
            "历史窗口",
            options=list(WINDOW_OPTIONS.keys()),
            index=1,
            key="chan_board_window",
        )
    with top4:
        adjust = st.selectbox(
            "复权口径",
            options=list(ADJUST_LABELS.keys()),
            format_func=lambda key: ADJUST_LABELS[key],
            key="chan_board_adjust",
        )
    with top5:
        st.write("")
        st.write("")
        if st.button("刷新行情", key="chan_board_refresh"):
            st.session_state["chan_board_nonce"] = int(st.session_state.get("chan_board_nonce", 0)) + 1

    nonce = int(st.session_state.get("chan_board_nonce", 0))
    window_days = WINDOW_OPTIONS[window_label]

    try:
        with st.spinner(f"正在加载 {active_code} {active_name} 日线并计算缠论结构..."):
            fetched = _cached_daily(active_code, window_days, adjust, nonce)
    except HithinkApiError as exc:
        st.error(f"拉取 {active_code} 日线失败：{exc}")
        return

    if fetched.bars.empty:
        st.warning(f"{active_code} 在「{window_label}」内没有返回可用日线数据。")
        return

    structure = extract_price_structure(fetched.bars, ts_code=active_code)
    date_options = pd.to_datetime(structure.bars["trade_date"]).dt.strftime("%Y-%m-%d").tolist()

    # 图层开关
    g1, g2, g3, g4, g5 = st.columns(5)
    show_fractals = g1.checkbox("顶底分型", value=True, key="chan_layer_fx")
    show_bis = g2.checkbox("笔（波段）", value=True, key="chan_layer_bi")
    show_xds = g3.checkbox("线段", value=False, key="chan_layer_xd")
    show_centers = g4.checkbox("价格重叠区间（笔中枢）", value=True, key="chan_layer_zs")
    show_events = g5.checkbox("已确认买卖点", value=True, key="chan_layer_ev")

    cache_label = "命中本地当日缓存" if fetched.from_cache else "同花顺实时拉取"
    st.caption(
        f"标的：**{active_code} {active_name}** | 历史窗口：`{structure.window_start:%Y-%m-%d}` ~ `{structure.window_end:%Y-%m-%d}`"
        f"（原始 {structure.raw_bar_count} 根，包含处理后 {structure.merged_bar_count} 根）| "
        f"复权：{ADJUST_LABELS[adjust]} | 数据来源：同花顺金融数据服务（{cache_label}，数据时间 {fetched.data_time_label}）"
    )

    # 维护选中日期状态（优先响应图表点击，同时允许下拉同步选择）
    state_key = f"chan_selected_date_{active_code}_{window_days}_{adjust}"
    current_date = st.session_state.get(state_key)
    if current_date not in date_options:
        current_date = date_options[-1]

    chart = build_structure_chart(
        structure,
        selected_date=current_date,
        show_fractals=show_fractals,
        show_bis=show_bis,
        show_xds=show_xds,
        show_centers=show_centers,
        show_events=show_events,
    )
    chart_state = st.altair_chart(
        chart,
        use_container_width=True,
        on_select="rerun",
        selection_mode="pick_bar",
        key=f"chan_chart_{active_code}_{window_days}_{adjust}",
    )

    clicked_date = _extract_selected_date(chart_state)
    if clicked_date and clicked_date in date_options and clicked_date != current_date:
        current_date = clicked_date
        st.session_state[state_key] = current_date

    # 辅助日期选择器（与点击同步，方便逐日微调）
    manual_date = st.selectbox(
        "已选交易日（点击上方 K 线或在此切换）",
        options=date_options,
        index=date_options.index(current_date),
        key=f"chan_manual_date_{active_code}_{window_days}_{adjust}",
    )
    if manual_date != current_date:
        current_date = manual_date
        st.session_state[state_key] = current_date

    _render_inspector(structure, current_date)
    _render_tables(structure)

    with st.expander("规则说明与数据口径"):
        st.markdown(
            """
- **包含处理与顶底分型**：严格执行缠论 K 线包含关系合并后提取顶底分型（`chan-lun-core==1.2.2`）。
- **笔与确认边界**：采用 81 课笔标准。除最后一笔处于「延伸中（虚线）」外，前序笔及不晚于其终点的分型均为「已确认（实线/深色标记）」。
- **价格重叠区间（中枢）**：由连续至少三笔的价格重叠部分构成，下沿为 `ZD`，上沿为 `ZG`（图中橙色半透明区间）。
- **已确认买卖点**：通过 `strategy.chan.events.confirmed_events` 逐日收盘前缀回放生成，只有当回抽笔被后一笔锁定后才记录 `confirm_date`（确认日），不使用未来数据。
- **数据来源与缺失说明**：日线数据来自同花顺金融数据服务公开接口 `GET /api/a-share/prices/historical`；本看板仅覆盖日线级别，不包含分钟 K、资金流向或筹码分布（端内专用能力）。
            """
        )
