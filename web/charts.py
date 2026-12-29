"""估值页图表用的数据框。只整理已发布的表，不重新估值。"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

_WEB_DIR = str(Path(__file__).resolve().parent)
_ROOT = str(Path(__file__).resolve().parent.parent)
sys.path[:] = [path for path in sys.path if path not in {_WEB_DIR, _ROOT}]
sys.path.insert(0, _WEB_DIR)
sys.path.insert(0, _ROOT)

from chains import matches, segment_label

SCENARIO_ORDER = ("bear", "base", "bull")
SCENARIO_LABELS = {"bear": "熊市", "base": "基准", "bull": "牛市"}


def security_label(name: str | None, code: str) -> str:
    """公司名称在前，代码放在括号里。没有名称时只留代码。"""
    company = str(name or "").strip()
    if company in {"", "None", "nan", "<NA>"}:
        return str(code)
    return f"{company}（{code}）"


def value_frame(scenarios: pd.DataFrame | None, assumptions: dict | None = None) -> pd.DataFrame:
    """熊、基准、牛里已经算出的每股价值。某一格为空就跳过，不造柱。

    待审兜底不再把其余情景一并抹掉。基准缺每股价值时，熊市和牛市仍留在表里。
    """
    columns = ["情景", "每股价值"]
    panels = scenario_value_panels(scenarios, assumptions)
    if panels.empty:
        return pd.DataFrame(columns=columns)
    kept = panels.loc[panels["每股价值"].notna(), columns]
    return kept.reset_index(drop=True)


def scenario_value_panels(scenarios: pd.DataFrame | None, assumptions: dict | None = None) -> pd.DataFrame:
    """三个市场情景各一行：每股价值、现价、起始增速。顺序固定为熊、基准、牛。

    每股价值或起始增速缺失时该格是空值，页面据此显示无法计算。数字只来自情景表，
    情景表没有这一列时才用 assumptions 里已经发布的同一字段。
    """
    columns = ["情景", "每股价值", "现价", "起始增速"]
    payload = assumptions if isinstance(assumptions, dict) else None
    has_table = isinstance(scenarios, pd.DataFrame) and not scenarios.empty and "scenario" in scenarios.columns
    stored = _mapping((payload or {}).get("scenarios"))
    if not has_table and not stored:
        return pd.DataFrame(columns=columns)
    price = quoted_price(payload)
    table = scenarios if has_table else None
    rows = [
        {
            "情景": SCENARIO_LABELS[name],
            "每股价值": _panel_number(table, payload, name, "per_share"),
            "现价": price,
            "起始增速": _panel_number(table, payload, name, "growth_start"),
        }
        for name in SCENARIO_ORDER
    ]
    return pd.DataFrame(rows, columns=columns)


def scenario_value_chart_frame(label: str, per_share: object, price: object = None) -> pd.DataFrame:
    """单个情景的价值柱与现价线共用的单行表。每股价值为空时返回空表，不把缺失画成 0。"""
    quoted = _number(price)
    columns = ["情景", "每股价值"] if quoted is None else ["情景", "每股价值", "现价"]
    number = _number(per_share)
    if number is None:
        return pd.DataFrame(columns=columns)
    row: dict[str, object] = {"情景": str(label), "每股价值": float(number)}
    if quoted is not None:
        row["现价"] = float(quoted)
    return pd.DataFrame([row], columns=columns)


def scenario_value_chart_spec(frame: pd.DataFrame) -> dict[str, object]:
    """单个情景的价值柱与现价虚线规范。把单行数值直接放进图层，避开 Streamlit 多数据集哈希与表结构哈希复用。"""
    if frame is None or frame.empty:
        return {}
    label = str(frame["情景"].iloc[0])
    records: list[dict[str, object]] = [
        {
            "情景": label,
            "每股价值": float(frame["每股价值"].iloc[0]),
            **(
                {"现价": float(frame["现价"].iloc[0])}
                if "现价" in frame.columns and pd.notna(frame["现价"].iloc[0])
                else {}
            ),
        }
    ]
    include_price = "现价" in records[0]
    layers: list[dict[str, object]] = [
        {
            "data": {"values": records},
            "mark": {"type": "bar"},
            "encoding": {
                "x": {
                    "field": "情景",
                    "type": "nominal",
                    "sort": [label],
                    "title": None,
                    "axis": {"labelAngle": 0},
                },
                "y": {
                    "field": "每股价值",
                    "type": "quantitative",
                    "title": "元/股",
                },
                "tooltip": [
                    {"field": "情景", "type": "nominal"},
                    {"field": "每股价值", "type": "quantitative", "format": ".2f", "title": "元/股"},
                ],
            },
        }
    ]
    if include_price:
        layers.append(
            {
                "data": {"values": records},
                "mark": {"type": "rule", "strokeDash": [6, 3]},
                "encoding": {
                    "y": {"field": "现价", "type": "quantitative"},
                    "tooltip": [
                        {"field": "现价", "type": "quantitative", "format": ".2f", "title": "现价（元/股）"},
                    ],
                },
            }
        )
    spec: dict[str, object] = {
        "$schema": "https://vega.github.io/schema/vega-lite/v5.json",
        "height": 280,
        "layer": layers,
    }
    if include_price:
        spec["resolve"] = {"scale": {"y": "shared"}}
    return spec


def quoted_price(assumptions: dict | None) -> float | None:
    fundamentals = (assumptions or {}).get("fundamentals") or {}
    return _number(fundamentals.get("price"))


def present_value_frame(scenarios: pd.DataFrame | None, assumptions: dict | None = None) -> pd.DataFrame:
    """基准情景的显式期现值与终值现值，单位是亿元。"""
    columns = ["构成", "现值"]
    if has_pending_fallback(assumptions):
        return pd.DataFrame(columns=columns)
    if scenarios is None or scenarios.empty or "scenario" not in scenarios.columns:
        return pd.DataFrame(columns=columns)
    matched = scenarios.loc[scenarios["scenario"].astype(str).eq("base")]
    if matched.empty:
        return pd.DataFrame(columns=columns)
    row = matched.iloc[0]
    explicit = _number(row.get("pv_explicit"))
    terminal = _number(row.get("pv_terminal"))
    if explicit is None or terminal is None:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(
        [
            {"构成": "显式期", "现值": explicit / 1e8},
            {"构成": "终值", "现值": terminal / 1e8},
        ],
        columns=columns,
    )


def revenue_frame(forecast: pd.DataFrame | None, assumptions: dict | None = None) -> pd.DataFrame:
    """三情景收入路径，单位是亿元。没有 scenario 列时全部记为基准。"""
    columns = ["年份", "情景", "收入"]
    if has_pending_fallback(assumptions):
        return pd.DataFrame(columns=columns)
    if forecast is None or forecast.empty or "revenue" not in forecast.columns or "year" not in forecast.columns:
        return pd.DataFrame(columns=columns)
    frame = forecast.copy()
    if "scenario" not in frame.columns:
        frame["scenario"] = "base"
    frame["情景"] = frame["scenario"].astype(str).map(SCENARIO_LABELS)
    frame = frame.dropna(subset=["情景"])
    frame["年份"] = pd.to_numeric(frame["year"], errors="coerce")
    frame["收入"] = pd.to_numeric(frame["revenue"], errors="coerce") / 1e8
    frame = frame.dropna(subset=["年份", "收入"])
    if frame.empty:
        return pd.DataFrame(columns=columns)
    order = {label: index for index, label in enumerate(SCENARIO_LABELS.values())}
    frame = frame.assign(_order=frame["情景"].map(order)).sort_values(["_order", "年份"], kind="mergesort")
    return frame[columns].reset_index(drop=True)


def margin_frame(forecast: pd.DataFrame | None, assumptions: dict | None = None) -> pd.DataFrame:
    """基准情景净利率，仍是比率。"""
    columns = ["年份", "净利率"]
    if has_pending_fallback(assumptions):
        return pd.DataFrame(columns=columns)
    base = _base_forecast(forecast)
    if base.empty or "margin" not in base.columns:
        return pd.DataFrame(columns=columns)
    frame = pd.DataFrame(
        {
            "年份": pd.to_numeric(base["year"], errors="coerce"),
            "净利率": pd.to_numeric(base["margin"], errors="coerce"),
        }
    ).dropna()
    return frame.sort_values("年份", kind="mergesort").reset_index(drop=True)


def fcfe_frame(forecast: pd.DataFrame | None, assumptions: dict | None = None) -> pd.DataFrame:
    """基准情景股权现金流，单位是亿元。"""
    columns = ["年份", "股权现金流"]
    if has_pending_fallback(assumptions):
        return pd.DataFrame(columns=columns)
    base = _base_forecast(forecast)
    if base.empty or "fcfe" not in base.columns:
        return pd.DataFrame(columns=columns)
    frame = pd.DataFrame(
        {
            "年份": pd.to_numeric(base["year"], errors="coerce"),
            "股权现金流": pd.to_numeric(base["fcfe"], errors="coerce") / 1e8,
        }
    ).dropna()
    return frame.sort_values("年份", kind="mergesort").reset_index(drop=True)


def growth_anchor_frame(assumptions: dict | None) -> pd.DataFrame:
    """历史、基准、现价隐含三种收入增速。缺哪一项就少一根柱。"""
    columns = ["口径", "增速"]
    payload = assumptions or {}
    rows: list[dict[str, object]] = []
    history = _number(((payload.get("fundamentals") or {}).get("revenue_cagr_5y")))
    if history is not None:
        rows.append({"口径": "5年历史", "增速": history})
    base = _number(((payload.get("scenarios") or {}).get("base") or {}).get("average_growth"))
    if base is not None:
        rows.append({"口径": "基准情景", "增速": base})
    implied = payload.get("implied_growth") or {}
    implied_growth = _number(implied.get("average_growth")) if isinstance(implied, dict) else None
    if implied_growth is not None:
        rows.append({"口径": "现价隐含", "增速": implied_growth})
    return pd.DataFrame(rows, columns=columns)


def sensitivity_frame(sensitivity: pd.DataFrame | None, assumptions: dict | None = None) -> pd.DataFrame:
    """折现率 × 起始增速的长表。标签按数值排序，避免百分号字符串的字典序。"""
    columns = ["折现率", "起始增速", "每股价值", "折现率标签", "增速标签"]
    if has_pending_fallback(assumptions):
        return pd.DataFrame(columns=columns)
    if sensitivity is None or sensitivity.empty:
        return pd.DataFrame(columns=columns)
    grid = sensitivity.copy()
    grid.index = pd.to_numeric(grid.index, errors="coerce")
    grid.columns = pd.to_numeric(grid.columns, errors="coerce")
    long = grid.stack(future_stack=True).rename("每股价值").reset_index()
    long.columns = ["折现率", "起始增速", "每股价值"]
    long["折现率"] = pd.to_numeric(long["折现率"], errors="coerce")
    long["起始增速"] = pd.to_numeric(long["起始增速"], errors="coerce")
    long["每股价值"] = pd.to_numeric(long["每股价值"], errors="coerce")
    long = long.dropna()
    if long.empty:
        return pd.DataFrame(columns=columns)
    long["折现率标签"] = long["折现率"].map(lambda value: f"{value:.1%}")
    long["增速标签"] = long["起始增速"].map(lambda value: f"{value:.1%}")
    return long[columns].reset_index(drop=True)


HISTORY_WINDOWS = {"近1年": 1, "近3年": 3}


def history_window(history: pd.DataFrame | None, asof: object, years: int) -> pd.DataFrame:
    """截到截面日为止的最近若干年。premium = (收盘价 − 内在价值) / 收盘价。"""
    columns = ["trade_date", "close", "intrinsic", "premium"]
    if history is None or history.empty or "trade_date" not in history.columns:
        return pd.DataFrame(columns=columns)
    frame = history.copy()
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    frame["close"] = pd.to_numeric(frame.get("close"), errors="coerce")
    frame["intrinsic"] = pd.to_numeric(frame.get("intrinsic"), errors="coerce") if "intrinsic" in frame.columns else pd.NA
    frame = frame.dropna(subset=["trade_date", "close"])
    if frame.empty:
        return pd.DataFrame(columns=columns)
    end = pd.Timestamp(asof).normalize() if asof else frame["trade_date"].max()
    start = end - pd.DateOffset(years=int(years))
    frame = frame.loc[frame["trade_date"].between(start, end)]
    frame = frame.sort_values("trade_date", kind="mergesort").drop_duplicates("trade_date", keep="last")
    close = frame["close"]
    intrinsic = frame["intrinsic"]
    frame["premium"] = (close - intrinsic) / close.where(close > 0)
    return frame[columns].reset_index(drop=True)


def history_position(history: pd.DataFrame | None, asof: object) -> dict[str, float] | None:
    """过去 3 年里，高估幅度大于或等于今天的交易日占比。缺内在价值的日期不计。"""
    window = history_window(history, asof, HISTORY_WINDOWS["近3年"])
    usable = window.dropna(subset=["premium"])
    if usable.empty:
        return None
    latest = usable.iloc[-1]
    share = float((usable["premium"] >= float(latest["premium"])).mean())
    return {
        "close": float(latest["close"]),
        "intrinsic": float(latest["intrinsic"]),
        "premium": float(latest["premium"]),
        "expensive_share": share,
    }


def history_headline(name: str, position: dict[str, float] | None) -> str | None:
    """三年位置的一句话。占比不随页面上的 1 年 / 3 年切换改变。"""
    if not position:
        return None
    share = position["expensive_share"]
    pct = f"{share:.0%}"
    if share < 0.5:
        return f"{name}比往常更贵。过去 3 年里，只有约 {pct} 的交易日达到或超过今天的高估幅度。"
    if share > 0.5:
        return f"{name}比往常更便宜。过去 3 年里，约 {pct} 的交易日达到或超过今天的高估幅度。"
    return f"{name}的估值处在过去 3 年的中间。约 {pct} 的交易日达到或超过今天的高估幅度。"


def gap_label(premium: float) -> str:
    """徽章文字。正数是现价里高出内在价值的部分。"""
    if abs(premium) < 0.005:
        return "与内在价值接近"
    if premium > 0:
        return f"{premium:.0%} 高估"
    return f"{abs(premium):.0%} 低估"


def price_value_lines(window: pd.DataFrame | None) -> pd.DataFrame:
    """股价实线和内在价值虚线共用的长表。"""
    columns = ["trade_date", "序列", "价格"]
    if window is None or window.empty:
        return pd.DataFrame(columns=columns)
    price = window.loc[window["close"].notna(), ["trade_date", "close"]].rename(columns={"close": "价格"})
    price["序列"] = "股价"
    intrinsic = window.loc[window["intrinsic"].notna(), ["trade_date", "intrinsic"]].rename(columns={"intrinsic": "价格"})
    intrinsic["序列"] = "内在价值"
    lines = pd.concat([price, intrinsic], ignore_index=True)
    return lines[columns]


ALL_INDUSTRIES = "全部"
UNCLASSIFIED_INDUSTRY = "未分类"
_OPPORTUNITY_COLUMNS = ["公司", "行业", "代码", "截面日", "现价", "熊市", "基准", "牛市", "估值机会"]
_RANKING_COLUMNS = ["排名", *_OPPORTUNITY_COLUMNS]
_CHAIN_RANKING_COLUMNS = ["排名", "公司", "环节", "行业", "代码", "截面日", "现价", "熊市", "基准", "牛市", "估值机会"]


def valuation_industry(source: object) -> str:
    """行业取 assumptions.fundamentals.industry，否则取 assumptions 顶层 industry。都没有就是未分类。"""
    assumptions = source if isinstance(source, dict) else getattr(source, "assumptions", None)
    if not isinstance(assumptions, dict):
        return UNCLASSIFIED_INDUSTRY
    fundamentals = assumptions.get("fundamentals")
    if isinstance(fundamentals, dict):
        found = _industry_text(fundamentals.get("industry"))
        if found:
            return found
    return _industry_text(assumptions.get("industry")) or UNCLASSIFIED_INDUSTRY


def industry_filter_options(industries) -> list[str]:
    """「全部」加上出现过的行业。中文名按拼音排序，「未分类」放最后。"""
    seen: set[str] = set()
    for item in industries or []:
        seen.add(_industry_text(item) or UNCLASSIFIED_INDUSTRY)
    classified = sorted((name for name in seen if name != UNCLASSIFIED_INDUSTRY), key=_chinese_name_key)
    options = [ALL_INDUSTRIES, *classified]
    if UNCLASSIFIED_INDUSTRY in seen:
        options.append(UNCLASSIFIED_INDUSTRY)
    return options


def valuation_ranking(runs, industry: str | None = None) -> pd.DataFrame:
    """把估值按基准情景相对现价的上行空间排序，最被低估的排最前。

    估值机会 = 基准每股价值 / 现价 − 1。现价或基准缺失的股票不进排名。
    industry 为 None 或「全部」时保留全部；指定行业时只留该行业，排名从 1 重编。
    页面主导航不再调用这个行业筛选，测试仍用它。
    """
    frame = _opportunity_frame(runs)
    chosen = _industry_text(industry)
    if chosen and chosen != ALL_INDUSTRIES:
        frame = frame.loc[frame["行业"].astype(str).eq(chosen)] if not frame.empty else frame
    return _ranked(frame, _RANKING_COLUMNS)


def chain_valuation_ranking(runs, chain: str | None = None, segment: str | None = None) -> pd.DataFrame:
    """按产业链筛选后排序。估值机会 = 基准每股价值 / 现价 − 1，从高到低，排名从 1 编号。

    chain 为空时不按大类收窄。segment 为空时保留该大类的全部股票。
    「环节」列用产业链环节；分销商写成「环节·分销」；其他已估值写成「—」。
    数据源行业仍留在「行业」列，不参与筛选。
    """
    frame = _opportunity_frame(runs)
    if frame.empty:
        return pd.DataFrame(columns=_CHAIN_RANKING_COLUMNS)
    labeled = frame.copy()
    labeled.insert(1, "环节", [segment_label(code) for code in labeled["代码"]])
    if chain:
        keep = [matches(code, chain, segment) for code in labeled["代码"]]
        labeled = labeled.loc[keep]
    elif segment:
        keep = [segment_label(code) == segment or segment_label(code) == f"{segment}·分销" for code in labeled["代码"]]
        labeled = labeled.loc[keep]
    return _ranked(labeled, _CHAIN_RANKING_COLUMNS)


def _opportunity_frame(runs) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for run in runs or []:
        assumptions = getattr(run, "assumptions", None) or {}
        if not isinstance(assumptions, dict):
            assumptions = {}
        fundamentals = assumptions.get("fundamentals") or {}
        if not isinstance(fundamentals, dict):
            fundamentals = {}
        price = _number(fundamentals.get("price"))
        name = str(assumptions.get("name") or "").strip()
        if name in {"", "None", "nan", "<NA>"}:
            name = str(getattr(run, "code", "") or "")
        scenarios = getattr(run, "scenarios", None)
        per_share: dict[str, float | None] = {}
        if scenarios is not None and not scenarios.empty and "scenario" in scenarios.columns:
            for label in ("bear", "base", "bull"):
                matched = scenarios.loc[scenarios["scenario"].astype(str).eq(label)]
                per_share[label] = _number(matched["per_share"].iloc[0]) if not matched.empty else None
        else:
            per_share = {"bear": None, "base": None, "bull": None}
        base = per_share.get("base")
        if price is None or price <= 0 or base is None:
            continue
        rows.append(
            {
                "公司": name,
                "行业": valuation_industry(assumptions),
                "代码": str(getattr(run, "code", "") or ""),
                "截面日": str(getattr(run, "asof", "") or ""),
                "现价": price,
                "熊市": per_share.get("bear"),
                "基准": base,
                "牛市": per_share.get("bull"),
                "估值机会": base / price - 1.0,
            }
        )
    return pd.DataFrame(rows, columns=_OPPORTUNITY_COLUMNS)


def _ranked(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame(columns=columns)
    ordered = frame.sort_values("估值机会", ascending=False, kind="stable").reset_index(drop=True)
    ordered.insert(0, "排名", range(1, len(ordered) + 1))
    return ordered.loc[:, columns]


def _industry_text(value: object) -> str:
    if value is None or isinstance(value, (dict, list, tuple, set)):
        return ""
    if isinstance(value, float) and pd.isna(value):
        return ""
    text = str(value).strip()
    if text in {"", "None", "nan", "NaN", "<NA>", "NaT"}:
        return ""
    return text


def _chinese_name_key(text: str) -> bytes:
    """GBK 一级汉字按拼音排列，用来给行业名一个稳定的中文顺序。"""
    try:
        return text.encode("gbk")
    except UnicodeEncodeError:
        return text.encode("utf-8")


def _base_forecast(forecast: pd.DataFrame | None) -> pd.DataFrame:
    if forecast is None or forecast.empty or "year" not in forecast.columns:
        return pd.DataFrame()
    if "scenario" not in forecast.columns:
        return forecast
    return forecast.loc[forecast["scenario"].astype(str).eq("base")]


def _number(value: object) -> float | None:
    if _is_missing(value) or isinstance(value, (dict, list)):
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if _is_missing(number):
        return None
    return number


def _is_missing(value: object) -> bool:
    """None、NaN、pd.NA 都算缺。pd.NA 不能放进 if 或 or，否则是 TypeError。"""
    if value is None:
        return True
    if isinstance(value, (str, bytes, dict, list, tuple, set)):
        return False
    try:
        missing = pd.isna(value)
    except (TypeError, ValueError):
        return False
    try:
        return bool(missing)
    except (TypeError, ValueError):
        return False


def _fallback_status(item: dict) -> str:
    status = item.get("status")
    if _is_missing(status):
        return "pending_review"
    text = str(status).strip()
    return text or "pending_review"


def _fallback_text(value: object, default: str = "") -> str:
    if _is_missing(value):
        return default
    return str(value).strip()


def has_pending_fallback(assumptions: dict | None) -> bool:
    """旧假设没有 fallbacks 字段时返回 False，已发布页面仍按原样打开。"""
    return bool(_pending_fallbacks(assumptions))


def skipped_value_note(assumptions: dict | None) -> str:
    """连情景表都没有时说明原因。某一情景为空由该格自己写无法计算。"""
    if has_pending_fallback(assumptions):
        return "正式每股价值无法计算。还有待审兜底，待审项写在下面的计算过程里。"
    return "情景表里没有可用的每股价值，所以不画价值对照。"


def _pending_fallbacks(assumptions: dict | None) -> list[dict]:
    if not isinstance(assumptions, dict):
        return []
    raw = assumptions.get("fallbacks")
    if not isinstance(raw, list):
        return []
    pending: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        if _fallback_status(item) == "pending_review":
            pending.append(item)
    return pending


def _pending_process(name: str, code: str, asof: object, fundamentals: dict, pending: list[dict], approvals_path: object) -> str:
    who = security_label(name or None, code) if code else (name or "这家公司")
    when = _fmt_asof(asof)
    dated = f"在 {when} " if when else ""
    lines = [
        f"{who}{dated}的正式每股价值无法计算。主路径还有待审兜底，这里不把空价值画成一条估值曲线。",
        "**无法计算**",
    ]
    for item in pending:
        field = _fallback_text(item.get("field"), "输入") or "输入"
        reason = _fallback_text(item.get("reason"))
        lines.append(
            f"- {field}：{reason} "
            f"财报算出的数 {_fmt_fallback(field, item.get('computed'))}；"
            f"建议兜底 {_fmt_fallback(field, item.get('proposed'))}。"
        )
    path = _fallback_text(approvals_path, "valuation/fallback_approvals.json") or "valuation/fallback_approvals.json"
    lines.append(f"审核文件：`{path}`。写入批准值之前，这些数不进入估值。")
    lines.append(_calc_now(fundamentals))
    return "\n\n".join(lines)


def _approved_fallback_line(assumptions: dict) -> str:
    raw = assumptions.get("fallbacks")
    if not isinstance(raw, list):
        return ""
    names = [
        _fallback_text(item.get("field"), "输入") or "输入"
        for item in raw
        if isinstance(item, dict) and _fallback_status(item) == "approved"
    ]
    if not names:
        return ""
    return "已审核兜底：" + "、".join(names) + "。这些数来自审核文件，审核通过后才进入估值。"


def _fmt_fallback(field: str, value: object) -> str:
    if _is_missing(value):
        return "无"
    if field in {"revenue_base"}:
        return _fmt_yi(value)
    if field == "shares":
        return _fmt_shares(value)
    return _fmt_pct(value)


# 只用来说明已经写进 assumptions 的折现率和转换率，页面不重算估值。
_DISCOUNT_FLOOR = 0.06
_DISCOUNT_CAP = 0.15
_CONVERSION_FLOOR = 0.5
_CONVERSION_CAP = 1.2


def calculation_process(
    assumptions: dict | None,
    forecast: pd.DataFrame | None = None,
    scenarios: pd.DataFrame | None = None,
) -> str:
    """基准情景的计算过程。数字来自已发布的假设、预测和情景表，缺数写「缺失」。"""
    payload = assumptions if isinstance(assumptions, dict) else {}
    fundamentals = _mapping(payload.get("fundamentals"))
    discount = _mapping(payload.get("discount"))
    implied = payload.get("implied_growth")
    implied = implied if isinstance(implied, dict) else {}
    template = _fallback_text(payload.get("template"))
    if not isinstance(forecast, pd.DataFrame):
        forecast = None
    if not isinstance(scenarios, pd.DataFrame):
        scenarios = None

    name = _company_name(payload, fundamentals)
    code = _fallback_text(payload.get("ts_code"))
    if payload.get("model_version") == "institutional_fcff_wacc_v2":
        return _institutional_process(name, code, payload, fundamentals)
    if template in {"fcff", "rim"}:
        return _clean_surplus_process(name, code, payload, fundamentals, template)
    pending = _pending_fallbacks(payload)
    if pending:
        return _pending_process(name, code, payload.get("asof"), fundamentals, pending, payload.get("approvals_path"))
    base = _published_scenario(payload, scenarios, "base")
    discount_rate = _number(base.get("discount_rate"))
    if discount_rate is None:
        discount_rate = _number(discount.get("cost_of_equity"))
    records = _year_records(forecast, discount_rate)
    sections = [
        _calc_intro(name, code, payload.get("asof")),
        _approved_fallback_line(payload),
        _calc_now(fundamentals),
        _calc_revenue(base, records),
        _calc_margin_cash(template, fundamentals, base, records),
        _calc_discount(discount, base, records),
        _calc_terminal(template, base, records),
        _calc_per_share(fundamentals, base, records),
        _calc_aside(fundamentals, implied, _published_scenario(payload, scenarios, "bear"), _published_scenario(payload, scenarios, "bull")),
    ]
    return "\n\n".join(section for section in sections if section)


def _institutional_process(name: str, code: str, payload: dict, fundamentals: dict) -> str:
    """机构级 FCFF-WACC 快照摘要展示（保留对旧快照的完全兼容）。"""
    who = security_label(name or None, code) if code else (name or "这家公司")
    wacc = _mapping(payload.get("wacc"))
    term = _mapping(payload.get("terminal_methods"))
    bridge = _mapping(payload.get("equity_bridge"))
    rd = _mapping(payload.get("reverse_dcf"))
    checks = payload.get("quality_checks") or []
    gaps = payload.get("data_gaps") or []
    passed = sum(1 for item in checks if isinstance(item, dict) and item.get("passed"))

    parts = [
        (
            f"{who}采用**机构级 FCFF ↔ WACC** 估值模型（年中折现，三表自动配平）。"
            f"WACC = {_fmt_pct(wacc.get('wacc'))}（Re = {_fmt_pct(wacc.get('cost_of_equity'))}，"
            f"税后 Rd = {_fmt_pct(wacc.get('aftertax_cost_of_debt'))}，"
            f"市值权重 We = {_fmt_pct(wacc.get('weight_equity'))} / Wd = {_fmt_pct(wacc.get('weight_debt'))}，"
            f"Hamada 再杠杆 β_L = {_fmt_num(wacc.get('beta_l'))}）。"
        ),
        (
            f"终值三法：方法 A 永续增长 TV = {_fmt_yi(term.get('tv_a_gordon'))}；"
            f"方法 B 退出倍数 TV = {_fmt_yi(term.get('tv_b_multiple'))}；"
            f"**方法 C 隐含再投资率（主口径）** TV = {_fmt_yi(term.get('tv_c_reinvestment'))}"
            f"（稳态 ROIC = {_fmt_pct(term.get('steady_roic'))}，再投资率 RR = {_fmt_pct(term.get('rr_c'))}，"
            f"PV(TV)/EV = {_fmt_pct(term.get('pv_tv_share'))}）。"
        ),
        (
            f"EV → 股权价值桥：EV = {_fmt_yi(bridge.get('enterprise_value'))}，"
            f"扣减有息负债（含租赁）{_fmt_yi(bridge.get('interest_debt'))}、"
            f"少数股东权益 {_fmt_yi(bridge.get('minority_interest'))}、"
            f"优先股/预计负债，加回现金及非经营性资产后得普通股股权价值 {_fmt_yi(bridge.get('equity_value'))}，"
            f"基准每股价值 **{_fmt_yuan(bridge.get('per_share'))}**。"
        ),
    ]
    if rd.get("conclusion"):
        parts.append(f"**反向 DCF**：{rd['conclusion']}")
    if checks:
        parts.append(f"交付前 26 项质量检查：通过 **{passed}/{len(checks)}**；显式记录报表附注数据缺口 **{len(gaps)}** 项。")
    return "\n\n".join(parts)


def _clean_surplus_process(name: str, code: str, payload: dict, fundamentals: dict, template: str) -> str:
    """新公式的说明只解释已发布数字，不把旧快照重算一遍。"""
    who = security_label(name or None, code) if code else (name or "这家公司")
    if template == "rim":
        body = (
            f"{who}使用剩余收益模型。股权价值锚定归母净资产 {_fmt_yi(fundamentals.get('book_equity'))}，"
            "超额收益是（ROE − 股权成本）乘以期初净资产。ROE 向本公司历史中位数衰减，"
            "账面净资产按留存后的增速滚动。ROE 等于股权成本时，每股价值等于账面净资产除以总股本。"
        )
    else:
        body = (
            f"{who}使用企业自由现金流。净经营资产 {_fmt_yi(fundamentals.get('noa'))}，"
            f"销售资本比 {_fmt_num(fundamentals.get('sales_to_capital'))}，"
            f"税后经营利润率 {_fmt_pct(fundamentals.get('nopat_margin'))}。"
            "每年再投资等于净经营资产增量，自由现金流等于税后经营利润减去这份再投资。"
            f"超额现金 {_fmt_yi(fundamentals.get('excess_cash'))}按货币资金加交易性金融资产、再减去收入的 2% 计算；"
            f"有息负债 {_fmt_yi(fundamentals.get('interest_debt'))}，"
            f"少数股东权益 {_fmt_yi(fundamentals.get('minority_interest'))}。"
            "归母股权价值等于经营价值加超额现金，减去有息负债和少数股东权益。"
            "终值里新增投资的回报率收到折现率，不再把历史高 ROE 永久锁进稳定期。"
        )
    return "\n\n".join(
        [
            f"下面是{who}已发布的清洁盈余估值。旧快照没有这些字段时，页面仍只展示当时的每股价值。",
            body,
        ]
    )


def _fmt_num(value: object) -> str:
    number = _number(value)
    if number is None:
        return "缺失"
    return f"{number:.2f}"


def _calc_intro(name: str, code: str, asof: object) -> str:
    who = security_label(name or None, code) if code else (name or "这家公司")
    when = _fmt_asof(asof)
    dated = f"在 {when} " if when else ""
    return (
        f"下面用{who}{dated}的已发布基准情景，把计算从现在的盈利写到每股价值。"
        "金额四舍五入到亿元或元。分年收入、利润和现金流来自已发布的预测，"
        "股权价值和每股价值来自已发布的情景表。"
    )


def _calc_now(fundamentals: dict) -> str:
    rows = [
        ["TTM 收入", _fmt_yi(fundamentals.get("revenue_ttm"))],
        ["TTM 归母净利", _fmt_yi(fundamentals.get("net_income_ttm"))],
        ["TTM 净利率", _fmt_pct(fundamentals.get("margin_ttm"))],
        ["TTM 自由现金流", _fmt_yi(fundamentals.get("fcf_ttm"))],
        ["自由现金流转换率", _fmt_pct(fundamentals.get("fcf_conversion"))],
        ["现价", _fmt_yuan(fundamentals.get("price"))],
        ["总股本", _fmt_shares(fundamentals.get("shares"))],
    ]
    return "\n\n".join(["**1. 现在赚多少**", _md_table(["项目", "数值"], rows)])


def _calc_revenue(base: dict, records: list[dict]) -> str:
    lines = ["**2. 未来各年收入与增速**"]
    lines.append(
        "基准情景的收入从最近十二个月出发，第 1 年用起始增速，最后一年收到预测期末增速，中间按年线性过渡。"
        "预测期末增速和 Gordon 永续增速是两个输入：基准情景里通常相同，熊市和牛市只改永续增速。"
    )
    lines.append(r"$$g_t=g_1+\frac{t-1}{N-1}(g_N-g_1),\qquad Rev_t=Rev_{t-1}(1+g_t)$$")
    if not records:
        lines.append("分年收入缺失。")
        return "\n\n".join(lines)
    start = _number(base.get("growth_start"))
    if start is None:
        start = records[0]["growth"]
    terminal = _number(base.get("growth_terminal"))
    if terminal is None:
        terminal = records[-1]["growth"]
    average = _number(base.get("average_growth"))
    growths = [row["growth"] for row in records if row["growth"] is not None]
    if average is None and growths:
        average = sum(growths) / len(growths)
    last_year = _fmt_year(records[-1]["year"])
    bits = []
    if start is not None:
        bits.append(f"第 1 年增速 {_fmt_pct(start)}")
    if terminal is not None:
        bits.append(f"第 {last_year} 年增速 {_fmt_pct(terminal)}")
    if bits:
        lines.append("，".join(bits) + "。")
    if average is not None:
        lines.append(f"平均增速 {_fmt_pct(average)} 是这 {len(records)} 个年度增速的算术平均。")
    rows = [
        [_fmt_year(row["year"]), _fmt_pct(row["growth"]), _fmt_yi(row["revenue"])]
        for row in records
    ]
    lines.append(_md_table(["年", "增速", "收入"], rows))
    return "\n\n".join(lines)


def _calc_margin_cash(template: str, fundamentals: dict, base: dict, records: list[dict]) -> str:
    lines = ["**3. 净利率与股权现金流**"]
    if template == "fcfe":
        lines.append("这家公司用股权自由现金流模板。每年股权现金流 = 收入 × 净利率 × 转换率。")
        lines.append(r"$$m_t=m_0+\frac{t-1}{N-1}(m_N-m_0),\qquad FCFE_t=Rev_t\times m_t\times c$$")
    elif template:
        lines.append("这家公司用净利润模板：转换率取 1，终值用 Gordon 永续。每年股权现金流等于归母净利。")
        lines.append(r"$$m_t=m_0+\frac{t-1}{N-1}(m_N-m_0),\qquad NI_t=Rev_t\times m_t$$")
    else:
        lines.append("假设里没有写模板。下面按预测表里的净利率和股权现金流列示。")
    margin_start = _number(base.get("margin_start"))
    margin_terminal = _number(base.get("margin_terminal"))
    if records:
        if margin_start is None:
            margin_start = records[0]["margin"]
        if margin_terminal is None:
            margin_terminal = records[-1]["margin"]
    if margin_start is not None or margin_terminal is not None:
        year = _fmt_year(records[-1]["year"]) if records else "N"
        lines.append(
            f"第 1 年净利率等于起始净利率 {_fmt_pct(margin_start)}，"
            f"第 {year} 年等于终值净利率 {_fmt_pct(margin_terminal)}，中间按年线性过渡。"
        )
    lines.append(_conversion_sentence(template, fundamentals, base))
    if not records:
        lines.append("分年净利率和股权现金流缺失。")
        return "\n\n".join(line for line in lines if line)
    rows = [
        [
            _fmt_year(row["year"]),
            _fmt_pct(row["margin"]),
            _fmt_yi(row["net_income"]),
            _fmt_yi(row["fcfe"]),
        ]
        for row in records
    ]
    lines.append(_md_table(["年", "净利率", "归母净利", "股权现金流"], rows))
    return "\n\n".join(line for line in lines if line)


def _conversion_sentence(template: str, fundamentals: dict, base: dict) -> str:
    historical = _number(fundamentals.get("fcf_conversion"))
    used = _number(base.get("cash_conversion"))
    if template and template != "fcfe":
        if historical is None:
            return "报表上的自由现金流转换率缺失。净利润模板的路径使用转换率 1。"
        if used is None or abs(used - 1.0) < 1e-9:
            return f"报表上的自由现金流转换率是 {_fmt_pct(historical)}。净利润模板的路径使用转换率 1。"
        return (
            f"报表上的自由现金流转换率是 {_fmt_pct(historical)}。"
            f"基准情景表里的转换率是 {_fmt_pct(used)}。"
        )
    if historical is None and used is None:
        return "自由现金流转换率缺失。"
    if historical is None:
        return f"历史上的自由现金流转换率缺失。基准情景使用的转换率是 {_fmt_pct(used)}。"
    if used is None:
        return f"历史上的自由现金流转换率是 {_fmt_pct(historical)}。基准情景使用的转换率缺失。"
    if abs(historical - used) < 1e-6:
        return f"基准情景使用的转换率是 {_fmt_pct(used)}。"
    if abs(used - _CONVERSION_FLOOR) < 1e-6 or abs(used - _CONVERSION_CAP) < 1e-6:
        return (
            f"历史上的自由现金流转换率是 {_fmt_pct(historical)}。"
            "模型把转换率限制在 50% 到 120%，"
            f"基准情景使用 {_fmt_pct(used)}。"
        )
    return (
        f"历史上的自由现金流转换率是 {_fmt_pct(historical)}。"
        f"基准情景使用 {_fmt_pct(used)}。"
    )


def _calc_discount(discount: dict, base: dict, records: list[dict]) -> str:
    lines = ["**4. 折现率与各年现值**"]
    lines.append(
        "折现率用资本资产定价模型。"
        "β 取最近约 104 周周收益对沪深 300 的回归斜率，"
        "做 Blume 调整（0.67×原始 β + 0.33）后限制在 0.5 到 2.5；"
        "不足 52 周时按 1 计。"
        "算出来的折现率再限制在 6% 到 15%。"
    )
    lines.append(r"$$r=r_f+\beta\times ERP$$")
    beta = _number(discount.get("beta"))
    risk_free = _number(discount.get("risk_free"))
    premium = _number(discount.get("equity_risk_premium"))
    used = _number(base.get("discount_rate"))
    if used is None:
        used = _number(discount.get("cost_of_equity"))
    raw = None
    if beta is not None and risk_free is not None and premium is not None:
        raw = risk_free + beta * premium
        lines.append(
            f"β = {beta:.2f}，无风险利率 rf = {risk_free:.2%}，股权风险溢价 ERP = {premium:.2%}。"
        )
        lines.append(
            "$$r="
            f"{risk_free * 100:.2f}\\%+{beta:.2f}\\times {premium * 100:.2f}\\%"
            f"={raw * 100:.2f}\\%$$"
        )
    else:
        lines.append("β、无风险利率或股权风险溢价缺失。")
    lines.append(_discount_bound_sentence(raw, used))
    if not records:
        lines.append("各年现值缺失。")
        return "\n\n".join(lines)
    lines.append(r"$$PV_t=\frac{CF_t}{(1+r)^t}$$")
    total = 0.0
    complete = True
    rows: list[list[str]] = []
    for row in records:
        if row["pv"] is None:
            complete = False
        else:
            total += row["pv"]
        rows.append([_fmt_year(row["year"]), _fmt_yi(row["fcfe"]), _fmt_yi(row["pv"])])
    if complete:
        rows.append(["合计", "", _fmt_yi(total)])
    lines.append(_md_table(["年", "股权现金流", "现值"], rows))
    if not complete:
        lines.append("缺折现率或现金流的年份，现值标为缺失。")
    return "\n\n".join(lines)


def _discount_bound_sentence(raw: float | None, used: float | None) -> str:
    if used is None:
        return "基准情景实际使用的折现率缺失。"
    used_text = f"{used:.2%}"
    if raw is None:
        return f"基准情景实际用 r = {used_text}。"
    raw_text = f"{raw:.2%}"
    if raw < _DISCOUNT_FLOOR - 1e-12 and abs(used - _DISCOUNT_FLOOR) <= 1e-9:
        return f"{raw_text} 低于下限，基准情景实际用 r = {used_text}。"
    if raw > _DISCOUNT_CAP + 1e-12 and abs(used - _DISCOUNT_CAP) <= 1e-9:
        return f"{raw_text} 高于上限，基准情景实际用 r = {used_text}。"
    if abs(raw - used) <= 1e-9:
        return f"{raw_text} 落在 6% 到 15% 以内，基准情景实际用 r = {used_text}。"
    return f"基准情景实际用 r = {used_text}。"


def _calc_terminal(template: str, base: dict, records: list[dict]) -> str:
    method = str(base.get("terminal_method") or "gordon").strip().lower()
    lines = ["**5. 终值（Gordon 永续）**" if method == "gordon" else "**5. 终值（退出倍数）**"]
    last = records[-1] if records else None
    g = _number(base.get("perpetuity_growth"))
    r = _number(base.get("discount_rate"))
    margin_terminal = _number(base.get("margin_terminal"))
    stable_conv = _number(base.get("stable_cash_conversion"))
    stable_roe = _number(base.get("stable_roe"))
    year = _fmt_year(last["year"]) if last else "N"
    rev_n = None if last is None else last["revenue"]
    if method == "gordon":
        lines.append(
            "终值用 Gordon 永续增长。行业中位市销率不进入股权价值："
            "市销率 = 市盈率 × 净利率，行业市销率隐含的是行业典型利润率，"
            "直接乘到利润率差很多的公司上会把估值打飞。"
        )
        lines.append(r"$$TV_N=\frac{FCFE_{N+1}}{r-g},\qquad FCFE_{N+1}=Rev_N\times(1+g)\times m_N\times c_{\text{stable}}$$")
        stable_conv = _explained_stable_conversion(stable_conv, g, stable_roe)
        sentence = _stable_conversion_sentence(g, stable_roe, stable_conv)
        if sentence:
            lines.append(sentence)
        if margin_terminal is not None and margin_terminal <= 0:
            lines.append(
                f"终值净利率 {_fmt_pct(margin_terminal)} 非正，永续期生意不可持续，终值按 0 计。"
            )
            lines.append(f"第 {year} 年收入 {_fmt_yi(rev_n)}，永续终值 0。")
        else:
            stable_rev = rev_n * (1 + g) if rev_n is not None and g is not None else None
            stable_ni = stable_rev * margin_terminal if stable_rev is not None and margin_terminal is not None else None
            stable_fcfe = stable_ni * stable_conv if stable_ni is not None and stable_conv is not None else None
            terminal = stable_fcfe / (r - g) if stable_fcfe is not None and r is not None and g is not None and r > g else None
            lines.append(
                f"第 {year} 年收入 {_fmt_yi(rev_n)}，永续增速 {_fmt_pct(g)}，"
                f"终值净利率 {_fmt_pct(margin_terminal)}，稳定现金转换 {_fmt_pct(stable_conv)}，"
                f"折现率 {_fmt_pct(r)}，永续终值 {_fmt_yi(terminal)}。"
            )
    else:
        basis = str(base.get("exit_basis") or "").strip().lower()
        if basis not in {"ps", "pe"}:
            basis = "pe" if template and template != "fcfe" else "ps"
        multiple = _number(base.get("exit_multiple"))
        amount_name = "收入" if basis == "ps" else "归母净利"
        amount = None if last is None else (last["revenue"] if basis == "ps" else last["net_income"])
        lines.append(f"终值用退出{'市销率' if basis == 'ps' else '市盈率'}，基数是最后一年的{amount_name}。")
        terminal = amount * multiple if amount is not None and multiple is not None else None
        multiple_text = "退出倍数缺失" if multiple is None else f"退出倍数 {_fmt_multiple(multiple)} 倍"
        lines.append(f"第 {year} 年{amount_name} {_fmt_yi(amount)}，{multiple_text}，终值 {_fmt_yi(terminal)}。")
    terminal_pv = _number(base.get("pv_terminal"))
    weight = _number(base.get("terminal_weight"))
    equity = _resolved_equity(base, records)
    if weight is None and terminal_pv is not None and equity not in (None, 0.0):
        weight = terminal_pv / equity
    lines.append(f"终值现值 {_fmt_yi(terminal_pv)}，终值现值占股权价值 {_fmt_pct(weight)}。")
    warning = _fallback_text(base.get("terminal_warning"))
    if warning and warning not in {"None", "nan", "NaN", "<NA>"}:
        lines.append(f"> ⚠ {warning}。")
    return "\n\n".join(lines)


def _calc_per_share(fundamentals: dict, base: dict, records: list[dict]) -> str:
    lines = ["**6. 每股价值**"]
    lines.append(r"$$\text{每股价值}=\frac{\text{股权价值}}{\text{总股本}}$$")
    explicit = _resolved_explicit(base, records)
    terminal_pv = _number(base.get("pv_terminal"))
    equity = _resolved_equity(base, records)
    shares = _number(fundamentals.get("shares"))
    per_share = _number(base.get("per_share"))
    if per_share is None and equity is not None and shares is not None and shares > 0:
        per_share = equity / shares
    lines.append(
        f"显式期现值合计 {_fmt_yi(explicit)}，终值现值 {_fmt_yi(terminal_pv)}，股权价值 {_fmt_yi(equity)}。"
    )
    if per_share is not None and shares is not None and shares > 0:
        lines.append(f"总股本 {_fmt_shares(shares)}。基准每股价值 = 股权价值 / 总股本 = {_fmt_yuan(per_share)}。")
    else:
        lines.append(f"总股本 {_fmt_shares(shares)}。情景表里的基准每股价值是 {_fmt_yuan(per_share)}。")
    price = _number(fundamentals.get("price"))
    if per_share is None or price is None or price <= 0:
        lines.append("现价或基准每股价值缺失，算不出估值机会。")
        return "\n\n".join(lines)
    opportunity = per_share / price - 1.0
    lines.append(
        "估值机会 = 基准每股价值 / 现价 − 1 = "
        f"{per_share:.2f} / {price:.2f} − 1 = {opportunity:+.1%}。"
    )
    lines.append(_opportunity_sentence(opportunity))
    return "\n\n".join(lines)


def _explained_stable_conversion(
    published: float | None,
    perpetuity_growth: float | None,
    stable_roe: float | None,
) -> float | None:
    """讲解终值时用的稳定转换率。缺公布值时按 1−g/ROE 推导；结果夹到 [0, 1]，与引擎一致。"""
    if stable_roe is not None and stable_roe <= 0 and published is None:
        return 1.0
    if published is None:
        if perpetuity_growth is None or stable_roe is None:
            return None
        raw = 1.0 - perpetuity_growth / stable_roe
    else:
        raw = published
    return min(1.0, max(0.0, raw))


def _stable_conversion_sentence(perpetuity_growth: float | None, stable_roe: float | None, stable_conv: float | None) -> str:
    if stable_conv is None:
        return ""
    if stable_roe is not None and stable_roe <= 0:
        return f"稳定期 ROE 非正，稳定期现金转换率按 1 计，这里是 {_fmt_pct(stable_conv)}。高成长期转换率不用于终值。"
    reinvestment = None
    if perpetuity_growth is not None and stable_roe is not None and stable_roe > 0:
        reinvestment = perpetuity_growth / stable_roe
    return (
        "第 1 年到第 N 年仍用高成长期转换率；终值里的下一年现金流改用稳定期转换率。"
        f"再投资率 = g/ROE = {_fmt_pct(reinvestment)}，"
        f"稳定期现金转换率 = 1 − g/ROE，并限制在 0 到 1，这里是 {_fmt_pct(stable_conv)}。"
    )


def _calc_aside(fundamentals: dict, implied: dict, bear: dict, bull: dict) -> str:
    lines = ["**7. 熊市、牛市与反向 DCF**"]
    lines.append(
        "熊市和牛市沿用同一套公式，预测年数和预测期末增速不动。"
        "变动的是第 1 年增速、终值净利率、折现率和永续增速。"
        "终值净利率非正时，永续终值按 0 计。"
    )
    price = _number(fundamentals.get("price"))
    parts = []
    for label, row in (("熊市", bear), ("牛市", bull)):
        value = _number(row.get("per_share"))
        if value is None:
            parts.append(f"{label}每股价值缺失")
            continue
        if price is None or price <= 0:
            parts.append(f"{label}每股价值 {_fmt_yuan(value)}")
            continue
        upside = value / price - 1.0
        parts.append(f"{label}每股价值 {_fmt_yuan(value)}，相对现价 {upside:+.1%}")
    lines.append("；".join(parts) + "。同一组每股价值在三情景表里。")
    for label, row in (("熊市", bear), ("牛市", bull)):
        warning = _fallback_text(row.get("terminal_warning"))
        if warning and warning not in {"None", "nan", "NaN", "<NA>"}:
            lines.append(f"{label}：{warning}。")
    implied_line = _implied_sentence(implied)
    if implied_line:
        lines.append(implied_line)
    return "\n\n".join(lines)


def _implied_sentence(implied: dict) -> str:
    start = _number(implied.get("growth_start"))
    average = _number(implied.get("average_growth"))
    bits = []
    if start is not None:
        bits.append(f"第 1 年增速 {_fmt_pct(start)}")
    if average is not None:
        bits.append(f"预测期平均增速 {_fmt_pct(average)}")
    if not bits:
        return ""
    suffix = ""
    converged = implied.get("converged")
    if not _is_missing(converged) and (converged is False or converged == 0):
        suffix = "（触及求解边界，未收敛）"
    return "反向 DCF 在 −50% 到 100% 之间反解第 1 年增速，使每股价值等于现价：" + "，".join(bits) + suffix + "。"


def _opportunity_sentence(opportunity: float) -> str:
    signed = f"{opportunity:+.1%}"
    if signed in {"+0.0%", "-0.0%"}:
        return "若按这条基准路径，模型给出的每股价值与现价接近。"
    word = "高" if opportunity > 0 else "低"
    return f"若按这条基准路径，模型给出的每股价值比现价{word} {abs(opportunity):.1%}。"


def _resolved_explicit(base: dict, records: list[dict]) -> float | None:
    explicit = _number(base.get("pv_explicit"))
    if explicit is not None:
        return explicit
    values = [row["pv"] for row in records]
    if values and all(value is not None for value in values):
        return float(sum(values))
    return None


def _resolved_equity(base: dict, records: list[dict]) -> float | None:
    equity = _number(base.get("equity_value"))
    if equity is not None:
        return equity
    explicit = _resolved_explicit(base, records)
    terminal_pv = _number(base.get("pv_terminal"))
    if explicit is None or terminal_pv is None:
        return None
    return explicit + terminal_pv


def _year_records(forecast: pd.DataFrame | None, discount_rate: float | None) -> list[dict]:
    frame = _base_forecast(forecast)
    if frame.empty:
        return []
    rows: list[dict] = []
    ordered = frame.copy()
    ordered["year"] = pd.to_numeric(ordered["year"], errors="coerce")
    ordered = ordered.dropna(subset=["year"]).sort_values("year", kind="mergesort")
    has_published_pv = "pv_fcfe" in ordered.columns
    for raw in ordered.to_dict(orient="records"):
        year = _number(raw.get("year"))
        if year is None:
            continue
        revenue = _number(raw.get("revenue"))
        margin = _number(raw.get("margin"))
        net_income = _number(raw.get("net_income"))
        if net_income is None and revenue is not None and margin is not None:
            net_income = revenue * margin
        fcfe = _number(raw.get("fcfe"))
        pv = _number(raw.get("pv_fcfe")) if has_published_pv else None
        if pv is None and not has_published_pv and fcfe is not None and discount_rate is not None and discount_rate > -1:
            pv = fcfe / (1.0 + discount_rate) ** year
        rows.append(
            {
                "year": year,
                "growth": _number(raw.get("growth")),
                "revenue": revenue,
                "margin": margin,
                "net_income": net_income,
                "fcfe": fcfe,
                "pv": pv,
            }
        )
    return rows


def _published_scenario(assumptions: dict, scenarios: pd.DataFrame | None, name: str) -> dict:
    stored = _mapping(_mapping(assumptions.get("scenarios")).get(name))
    row = _scenario_row(scenarios, name)
    if not row:
        return stored
    merged = dict(stored)
    for key, value in row.items():
        if key == "scenario" or _is_missing(value):
            continue
        plain = value.item() if hasattr(value, "item") else value
        if _is_missing(plain):
            continue
        merged[key] = plain
    return merged


def _panel_number(scenarios: pd.DataFrame | None, assumptions: dict | None, name: str, field: str) -> float | None:
    """情景表里有这个字段时以情景表为准，空值保持为空。没有该列时才读 assumptions。"""
    row = _scenario_row(scenarios, name)
    if row is not None and field in row:
        return _number(row.get(field))
    stored = _mapping(_mapping((assumptions or {}).get("scenarios")).get(name))
    if field in stored:
        return _number(stored.get(field))
    return None


def _scenario_row(scenarios: pd.DataFrame | None, name: str) -> dict | None:
    if scenarios is None or scenarios.empty or "scenario" not in scenarios.columns:
        return None
    matched = scenarios.loc[scenarios["scenario"].astype(str).eq(name)]
    if matched.empty:
        return None
    return matched.iloc[0].to_dict()


def _company_name(assumptions: dict, fundamentals: dict) -> str:
    for source in (assumptions.get("name"), fundamentals.get("name")):
        text = _fallback_text(source)
        if text and text not in {"None", "nan", "<NA>"}:
            return text
    return ""


def _mapping(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _fmt_asof(value: object) -> str:
    text = _fallback_text(value)
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    if text in {"", "None", "nan", "<NA>"}:
        return ""
    return text


def _fmt_yi(value: object) -> str:
    number = _number(value)
    if number is None:
        return "缺失"
    return f"{number / 1e8:.1f} 亿"


def _fmt_yuan(value: object) -> str:
    number = _number(value)
    if number is None:
        return "缺失"
    return f"{number:.2f} 元"


def _fmt_shares(value: object) -> str:
    number = _number(value)
    if number is None:
        return "缺失"
    return f"{number / 1e8:.2f} 亿股"


def _fmt_pct(value: object) -> str:
    number = _number(value)
    if number is None:
        return "缺失"
    return f"{number:.1%}"


def _fmt_multiple(value: object) -> str:
    number = _number(value)
    if number is None:
        return "缺失"
    return f"{number:.3f}"


def _fmt_year(value: object) -> str:
    number = _number(value)
    if number is None:
        return "缺失"
    if float(number).is_integer():
        return str(int(number))
    return f"{number:g}"


def _md_table(headers: list[str], rows: list[list[str]]) -> str:
    def cell(value: object) -> str:
        return str(value).replace("|", "\\|").replace("\n", " ")

    head = "| " + " | ".join(cell(item) for item in headers) + " |"
    rule = "| " + " | ".join("---" for _ in headers) + " |"
    body = ["| " + " | ".join(cell(item) for item in row) + " |" for row in rows]
    return "\n".join([head, rule, *body])
