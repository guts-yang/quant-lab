"""基于 chan-lun-core 1.2.2 提取单只股票的缠论分型、波段、中枢与已确认位置。"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from strategy.chan.bars import BI_STANDARD, require_chan, to_chan_bars
from strategy.chan.events import EVENT_COLUMNS, confirmed_events

KIND_LABELS: dict[str, str] = {
    "buy2": "笔二买",
    "buy3": "笔三买",
    "sell1": "笔一卖",
    "sell2": "笔二卖",
    "sell3": "笔三卖",
}

FRACTAL_COLUMNS = [
    "trade_date",
    "kind",
    "kind_label",
    "value",
    "high",
    "low",
    "confirmed",
    "status_label",
]
BI_COLUMNS = [
    "bi_id",
    "direction",
    "direction_label",
    "start_date",
    "end_date",
    "start_value",
    "end_value",
    "high",
    "low",
    "change_pct",
    "confirmed",
    "status_label",
]
XD_COLUMNS = [
    "xd_id",
    "direction",
    "direction_label",
    "start_date",
    "end_date",
    "start_value",
    "end_value",
    "gg",
    "dd",
    "complete",
    "evidence_date",
    "status_label",
]
CENTER_COLUMNS = [
    "center_id",
    "level",
    "level_label",
    "direction",
    "start_date",
    "end_date",
    "zd",
    "zg",
    "dd",
    "gg",
    "unit_count",
    "extended_9",
]


@dataclass(frozen=True)
class PriceStructure:
    ts_code: str
    bars: pd.DataFrame
    fractals: pd.DataFrame
    bis: pd.DataFrame
    xds: pd.DataFrame
    centers: pd.DataFrame
    events: pd.DataFrame
    raw_bar_count: int
    merged_bar_count: int
    window_start: pd.Timestamp | None
    window_end: pd.Timestamp | None


def _as_day(value: object) -> pd.Timestamp | None:
    if value is None or pd.isna(value):
        return None
    stamp = pd.to_datetime(value, errors="coerce")
    if pd.isna(stamp):
        return None
    return pd.Timestamp(stamp).normalize()


def _clean_bars(frame: pd.DataFrame | None) -> pd.DataFrame:
    if frame is None or frame.empty:
        return pd.DataFrame(columns=["ts_code", "trade_date", "open", "high", "low", "close", "volume", "turnover"])
    work = frame.copy()
    if "ts_code" not in work.columns:
        work["ts_code"] = ""
    work["ts_code"] = work["ts_code"].astype(str)
    work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce").dt.normalize()
    for col in ("open", "high", "low", "close"):
        work[col] = pd.to_numeric(work[col], errors="coerce")
    if "volume" not in work.columns:
        work["volume"] = 0.0
    else:
        work["volume"] = pd.to_numeric(work["volume"], errors="coerce").fillna(0.0)
    if "turnover" not in work.columns:
        work["turnover"] = pd.NA
    else:
        work["turnover"] = pd.to_numeric(work["turnover"], errors="coerce")
    work = work.dropna(subset=["trade_date", "open", "high", "low", "close"])
    valid = (work["open"] > 0) & (work["high"] > 0) & (work["low"] > 0) & (work["close"] > 0)
    valid &= (work["low"] <= work["open"]) & (work["low"] <= work["close"])
    valid &= (work["open"] <= work["high"]) & (work["close"] <= work["high"])
    work = work.loc[valid].sort_values("trade_date").drop_duplicates("trade_date", keep="last").reset_index(drop=True)
    work["prev_close"] = work["close"].shift(1)
    work["change_pct"] = (work["close"] / work["prev_close"] - 1.0) * 100.0
    return work


def _merged_dates(new_bars: list) -> set[pd.Timestamp]:
    """返回包含处理后代表日期集合；不在其中的原始 K 线说明被合并进了相邻包含 K 线。"""
    kept: set[pd.Timestamp] = set()
    for bar in new_bars or []:
        day = _as_day(getattr(bar, "dt", None))
        if day is not None:
            kept.add(day)
    return kept


def extract_price_structure(frame: pd.DataFrame | None, *, ts_code: str | None = None) -> PriceStructure:
    """对单只股票日线提取分型、笔、线段、笔/线段中枢以及已确认买卖点。"""
    bars = _clean_bars(frame)
    code = str(ts_code or (bars["ts_code"].iloc[0] if not bars.empty else "")).strip()
    if not bars.empty and code:
        bars["ts_code"] = code

    if len(bars) < 3:
        bars["is_merged"] = False
        empty_events = pd.DataFrame(columns=[*EVENT_COLUMNS, "kind_label"])
        return PriceStructure(
            ts_code=code,
            bars=bars,
            fractals=pd.DataFrame(columns=FRACTAL_COLUMNS),
            bis=pd.DataFrame(columns=BI_COLUMNS),
            xds=pd.DataFrame(columns=XD_COLUMNS),
            centers=pd.DataFrame(columns=CENTER_COLUMNS),
            events=empty_events,
            raw_bar_count=len(bars),
            merged_bar_count=len(bars),
            window_start=bars["trade_date"].min() if not bars.empty else None,
            window_end=bars["trade_date"].max() if not bars.empty else None,
        )

    chan = require_chan()
    chan_bars = to_chan_bars(bars)
    result = chan.analyze_bars(chan_bars, bi_standard=BI_STANDARD)

    kept_dates = _merged_dates(result.new_bars)
    bars["is_merged"] = ~bars["trade_date"].isin(kept_dates) if kept_dates else False

    # 笔：除最后一笔外，前序笔端点均已被后一笔固定为已确认。
    bi_rows: list[dict[str, object]] = []
    confirmed_cutoff: pd.Timestamp | None = None
    total_bis = len(result.bis)
    for idx, bi in enumerate(result.bis, start=1):
        start_day = _as_day(bi.start_dt)
        end_day = _as_day(bi.end_dt)
        if start_day is None or end_day is None:
            continue
        is_confirmed = idx < total_bis
        if is_confirmed:
            confirmed_cutoff = end_day
        start_val = float(bi.start_value)
        end_val = float(bi.end_value)
        chg = ((end_val / start_val) - 1.0) * 100.0 if start_val > 0 else 0.0
        direction = str(bi.direction)
        bi_rows.append(
            {
                "bi_id": idx,
                "direction": direction,
                "direction_label": "向上笔" if direction == "up" else "向下笔",
                "start_date": start_day,
                "end_date": end_day,
                "start_value": round(start_val, 4),
                "end_value": round(end_val, 4),
                "high": round(float(bi.high), 4),
                "low": round(float(bi.low), 4),
                "change_pct": round(chg, 2),
                "confirmed": is_confirmed,
                "status_label": "已确认" if is_confirmed else "延伸中",
            }
        )
    bis_df = pd.DataFrame(bi_rows, columns=BI_COLUMNS)

    # 分型：不晚于最后一笔已确认终点的分型标记为已确认。
    fx_rows: list[dict[str, object]] = []
    for fx in result.fxs:
        day = _as_day(fx.dt)
        if day is None:
            continue
        kind = str(fx.kind)
        is_confirmed = bool(confirmed_cutoff is not None and day <= confirmed_cutoff)
        fx_rows.append(
            {
                "trade_date": day,
                "kind": kind,
                "kind_label": "顶分型" if kind == "top" else "底分型",
                "value": round(float(fx.value), 4),
                "high": round(float(fx.high), 4),
                "low": round(float(fx.low), 4),
                "confirmed": is_confirmed,
                "status_label": "已确认" if is_confirmed else "未定型",
            }
        )
    fractals_df = pd.DataFrame(fx_rows, columns=FRACTAL_COLUMNS)

    # 线段
    xd_rows: list[dict[str, object]] = []
    for idx, xd in enumerate(result.xds, start=1):
        start_day = _as_day(xd.start_dt)
        end_day = _as_day(xd.end_dt)
        if start_day is None or end_day is None:
            continue
        direction = str(xd.direction)
        complete = bool(xd.complete)
        xd_rows.append(
            {
                "xd_id": idx,
                "direction": direction,
                "direction_label": "向上线段" if direction == "up" else "向下线段",
                "start_date": start_day,
                "end_date": end_day,
                "start_value": round(float(xd.start_value), 4),
                "end_value": round(float(xd.end_value), 4),
                "gg": round(float(xd.gg), 4),
                "dd": round(float(xd.dd), 4),
                "complete": complete,
                "evidence_date": _as_day(xd.evidence_dt),
                "status_label": "已完成" if complete else "延伸中",
            }
        )
    xds_df = pd.DataFrame(xd_rows, columns=XD_COLUMNS)

    # 中枢（价格重叠区间）：笔中枢 + 线段中枢
    center_rows: list[dict[str, object]] = []
    center_seq = 0
    for level, label, items in (
        ("bi", "笔中枢", result.bi_zss),
        ("xd", "线段中枢", result.xd_zss),
    ):
        for zs in items:
            start_day = _as_day(zs.start_dt)
            end_day = _as_day(zs.end_dt)
            if start_day is None or end_day is None:
                continue
            center_seq += 1
            center_rows.append(
                {
                    "center_id": center_seq,
                    "level": level,
                    "level_label": label,
                    "direction": str(zs.direction),
                    "start_date": start_day,
                    "end_date": end_day,
                    "zd": round(float(zs.zd), 4),
                    "zg": round(float(zs.zg), 4),
                    "dd": round(float(zs.dd), 4),
                    "gg": round(float(zs.gg), 4),
                    "unit_count": int(zs.xd_count),
                    "extended_9": bool(zs.extended_9),
                }
            )
    centers_df = pd.DataFrame(center_rows, columns=CENTER_COLUMNS)

    # 逐日回放得到的已确认买卖点（无未来函数）
    events_df = confirmed_events(bars[["ts_code", "trade_date", "open", "high", "low", "close", "volume"]])
    if events_df.empty:
        events_df = pd.DataFrame(columns=[*EVENT_COLUMNS, "kind_label"])
    else:
        events_df = events_df.copy()
        events_df["kind_label"] = events_df["kind"].map(lambda item: KIND_LABELS.get(str(item), str(item)))

    return PriceStructure(
        ts_code=code,
        bars=bars,
        fractals=fractals_df,
        bis=bis_df,
        xds=xds_df,
        centers=centers_df,
        events=events_df,
        raw_bar_count=len(bars),
        merged_bar_count=len(result.new_bars),
        window_start=bars["trade_date"].min(),
        window_end=bars["trade_date"].max(),
    )


def _locate_center(centers: pd.DataFrame, target: pd.Timestamp, close_price: float, level: str) -> dict[str, object] | None:
    sub = centers.loc[centers["level"].eq(level)]
    if sub.empty:
        return None
    active = sub.loc[sub["start_date"].le(target) & sub["end_date"].ge(target)]
    if not active.empty:
        row = active.iloc[-1]
        in_span = True
    else:
        prior = sub.loc[sub["start_date"].le(target)]
        if prior.empty:
            return None
        row = prior.iloc[-1]
        in_span = False
    zg = float(row["zg"])
    zd = float(row["zd"])
    if close_price > zg:
        zone_status = "中枢上沿(ZG)之上"
    elif close_price < zd:
        zone_status = "中枢下沿(ZD)之下"
    else:
        zone_status = "中枢重叠区间[ZD, ZG]内"
    return {
        "center_id": int(row["center_id"]),
        "level": level,
        "level_label": str(row["level_label"]),
        "start_date": row["start_date"],
        "end_date": row["end_date"],
        "zd": zd,
        "zg": zg,
        "dd": float(row["dd"]),
        "gg": float(row["gg"]),
        "unit_count": int(row["unit_count"]),
        "in_time_span": in_span,
        "zone_status": zone_status,
        "dist_to_zg_pct": round(((close_price / zg) - 1.0) * 100.0, 2) if zg > 0 else None,
        "dist_to_zd_pct": round(((close_price / zd) - 1.0) * 100.0, 2) if zd > 0 else None,
    }


def inspect_bar_position(structure: PriceStructure, target_date: pd.Timestamp | str) -> dict[str, object]:
    """给定用户点击的 K 线日期，返回该交易日在缠论结构中的完整位置说明。"""
    bars = structure.bars
    if bars.empty:
        return {"found": False, "summary_text": "当前窗口内没有可用日线数据。"}

    wanted = _as_day(target_date)
    if wanted is None:
        wanted = bars["trade_date"].iloc[-1]

    exact = bars.loc[bars["trade_date"].eq(wanted)]
    if exact.empty:
        prior = bars.loc[bars["trade_date"].le(wanted)]
        row = prior.iloc[-1] if not prior.empty else bars.iloc[0]
    else:
        row = exact.iloc[0]
    day = pd.Timestamp(row["trade_date"]).normalize()
    close_price = float(row["close"])

    # 1. 分型
    fx_info: dict[str, object] | None = None
    if not structure.fractals.empty:
        hit_fx = structure.fractals.loc[structure.fractals["trade_date"].eq(day)]
        if not hit_fx.empty:
            fx = hit_fx.iloc[0]
            fx_info = {
                "kind": str(fx["kind"]),
                "kind_label": str(fx["kind_label"]),
                "value": float(fx["value"]),
                "confirmed": bool(fx["confirmed"]),
                "status_label": str(fx["status_label"]),
            }

    # 2. 所在笔
    bi_info: dict[str, object] | None = None
    if not structure.bis.empty:
        hit_bi = structure.bis.loc[structure.bis["start_date"].le(day) & structure.bis["end_date"].ge(day)]
        if not hit_bi.empty:
            bi = hit_bi.iloc[-1]
            bi_info = {
                "bi_id": int(bi["bi_id"]),
                "direction": str(bi["direction"]),
                "direction_label": str(bi["direction_label"]),
                "start_date": bi["start_date"],
                "end_date": bi["end_date"],
                "start_value": float(bi["start_value"]),
                "end_value": float(bi["end_value"]),
                "change_pct": float(bi["change_pct"]),
                "confirmed": bool(bi["confirmed"]),
                "status_label": str(bi["status_label"]),
                "is_endpoint": bool(day == bi["start_date"] or day == bi["end_date"]),
            }

    # 3. 所在线段
    xd_info: dict[str, object] | None = None
    if not structure.xds.empty:
        hit_xd = structure.xds.loc[structure.xds["start_date"].le(day) & structure.xds["end_date"].ge(day)]
        if not hit_xd.empty:
            xd = hit_xd.iloc[-1]
            xd_info = {
                "xd_id": int(xd["xd_id"]),
                "direction": str(xd["direction"]),
                "direction_label": str(xd["direction_label"]),
                "start_date": xd["start_date"],
                "end_date": xd["end_date"],
                "complete": bool(xd["complete"]),
                "status_label": str(xd["status_label"]),
            }

    # 4. 相对中枢位置
    bi_center = _locate_center(structure.centers, day, close_price, "bi")
    xd_center = _locate_center(structure.centers, day, close_price, "xd")

    # 5. 当日及最近已确认买卖点
    events_on_day: list[dict[str, object]] = []
    latest_event: dict[str, object] | None = None
    if not structure.events.empty:
        matched = structure.events.loc[
            structure.events["structure_date"].eq(day) | structure.events["confirm_date"].eq(day)
        ]
        for _, ev in matched.iterrows():
            role = "结构端点日" if ev["structure_date"] == day else "信号确认日"
            events_on_day.append(
                {
                    "kind": str(ev["kind"]),
                    "kind_label": str(ev["kind_label"]),
                    "role": role,
                    "structure_date": ev["structure_date"],
                    "confirm_date": ev["confirm_date"],
                    "price": float(ev["price"]),
                    "defend_price": float(ev["defend_price"]),
                    "basis": str(ev["basis"]),
                }
            )
        prior_ev = structure.events.loc[structure.events["confirm_date"].le(day)]
        if not prior_ev.empty:
            ev = prior_ev.iloc[-1]
            latest_event = {
                "kind": str(ev["kind"]),
                "kind_label": str(ev["kind_label"]),
                "structure_date": ev["structure_date"],
                "confirm_date": ev["confirm_date"],
                "price": float(ev["price"]),
                "defend_price": float(ev["defend_price"]),
                "basis": str(ev["basis"]),
            }

    # 组装简明中文摘要
    parts: list[str] = [f"{day:%Y-%m-%d} 收盘 {close_price:.2f}"]
    if fx_info is not None:
        parts.append(f"命中{fx_info['kind_label']}（{fx_info['status_label']}，极值 {fx_info['value']:.2f}）")
    if bi_info is not None:
        parts.append(
            f"处于第 {bi_info['bi_id']} 笔{bi_info['direction_label']}（{bi_info['status_label']}，"
            f"{bi_info['start_date']:%Y-%m-%d} 至 {bi_info['end_date']:%Y-%m-%d}）"
        )
    else:
        parts.append("位于最新笔端点之外（新笔酝酿中）")
    if bi_center is not None:
        span_note = "区间内" if bi_center["in_time_span"] else "延续参考"
        parts.append(
            f"相对最近笔中枢 [{bi_center['zd']:.2f}, {bi_center['zg']:.2f}]（{span_note}）处于{bi_center['zone_status']}"
        )
    if events_on_day:
        labels = "、".join(f"{item['kind_label']}({item['role']})" for item in events_on_day)
        parts.append(f"当日事件：{labels}")

    return {
        "found": True,
        "trade_date": day,
        "open": float(row["open"]),
        "high": float(row["high"]),
        "low": float(row["low"]),
        "close": close_price,
        "volume": float(row["volume"]),
        "turnover": None if pd.isna(row.get("turnover")) else float(row["turnover"]),
        "change_pct": None if pd.isna(row.get("change_pct")) else round(float(row["change_pct"]), 2),
        "is_merged": bool(row.get("is_merged", False)),
        "fractal": fx_info,
        "bi": bi_info,
        "xd": xd_info,
        "bi_center": bi_center,
        "xd_center": xd_center,
        "events_on_day": events_on_day,
        "latest_confirmed_event": latest_event,
        "summary_text": "；".join(parts) + "。",
    }
