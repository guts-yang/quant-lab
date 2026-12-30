"""Fama-French 五因子模型：按对象和区间做八节交互。缺数留空，残差不写成 alpha。"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st


def _repo_root() -> Path:
    """找到含 research/factor_cases.py 的仓库根目录。Cloud 上 web/ 会进 sys.path。"""
    here = Path(__file__).resolve().parent
    for candidate in (here.parent, here, *here.parents):
        if (candidate / "research" / "factor_cases.py").is_file():
            return candidate
    return here.parent


_ROOT_PATH = _repo_root()
_ROOT = str(_ROOT_PATH)
if _ROOT in sys.path:
    sys.path.remove(_ROOT)
sys.path.insert(0, _ROOT)

_IMPORT_ERROR: Exception | None = None


def _load_repo_file(module_name: str, relative: str):
    path = _ROOT_PATH / relative
    if not path.is_file():
        raise ImportError(f"找不到 {path}")
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载 {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


try:
    _factor_cases = _load_repo_file("ql_factor_cases", "research/factor_cases.py")
    _macro = _load_repo_file("ql_macro", "research/macro.py")
except Exception as exc:  # noqa: BLE001 — Cloud 会把未捕获异常涂成 ImportError
    _IMPORT_ERROR = exc
    _factor_cases = None
    _macro = None

from hithink_market import HithinkApiError, fetch_daily_bars, has_api_key
from load import list_valuations

if _factor_cases is not None and _macro is not None:
    FORMULA = _factor_cases.FORMULA
    MEANINGS = _factor_cases.MEANINGS
    company_markdown = _factor_cases.company_markdown
    comparison_rows = _factor_cases.comparison_rows
    load_snapshot = _factor_cases.load_snapshot
    model_brief = _factor_cases.model_brief
    pct = _factor_cases.pct
    rate_pct = _factor_cases.rate_pct
    risk_free_markdown = _factor_cases.risk_free_markdown
    PSEUDO_ALPHA_SOURCES = _macro.PSEUDO_ALPHA_SOURCES
    RESIDUAL_GATES = _macro.RESIDUAL_GATES
    STATUS_EXCLUDED = _macro.STATUS_EXCLUDED
    STATUS_MISSING = _macro.STATUS_MISSING
    capex_alert = _macro.capex_alert
    cell = _macro.cell
    claim_status = _macro.claim_status
    interval_return = _macro.interval_return
    market_beta = _macro.market_beta
    market_contribution = _macro.market_contribution
    residual_return = _macro.residual_return
    scenario_gap = _macro.scenario_gap
    turnover_deviation = _macro.turnover_deviation
    turnover_share = _macro.turnover_share
else:
    FORMULA = ""
    MEANINGS = ()
    company_markdown = None
    comparison_rows = None
    load_snapshot = None
    model_brief = None
    pct = None
    rate_pct = None
    risk_free_markdown = None
    PSEUDO_ALPHA_SOURCES = ()
    RESIDUAL_GATES = ()
    STATUS_EXCLUDED = "不入决策"
    STATUS_MISSING = "缺数据"
    capex_alert = None
    cell = None
    claim_status = None
    interval_return = None
    market_beta = None
    market_contribution = None
    residual_return = None
    scenario_gap = None
    turnover_deviation = None
    turnover_share = None

PRESETS = (
    ("600519.SH", "贵州茅台"),
    ("000001.SZ", "平安银行"),
    ("300750.SZ", "宁德时代"),
    ("601318.SH", "中国平安"),
    ("600941.SH", "中国移动"),
)


def render_macro_board() -> None:
    if _IMPORT_ERROR is not None:
        st.error("五因子页面没有装上计算模块。")
        st.write(f"{type(_IMPORT_ERROR).__name__}: {_IMPORT_ERROR}")
        st.write(f"仓库根目录：{_ROOT}")
        st.write(f"案例模块存在：{(_ROOT_PATH / 'research' / 'factor_cases.py').is_file()}")
        st.write(f"计算模块存在：{(_ROOT_PATH / 'research' / 'macro.py').is_file()}")
        return
    st.subheader("Fama-French 五因子模型")
    st.caption(
        "这一页只展示已计算和已标注来源的格子。质量、价值、成长打分仍在原来的标签里。"
        "残差不是 alpha。A 股规模效应强、价值效应弱，价值用账面市值比，不用美股因子口径。"
    )
    snapshot_for_brief = load_snapshot(Path(_ROOT) / "web" / "factor_cases.json")
    _render_guide(model_brief())
    _render_guide(risk_free_markdown(snapshot_for_brief))
    rf = snapshot_for_brief.get("risk_free") or {}
    if rf:
        st.caption(
            f"当前短端无风险利率取三个月国债收益率 {rate_pct(rf.get('tenor_3m'))}，"
            f"曲线日期 {rf.get('curve_date')}。"
        )
    with st.expander("五因子怎么分析一家公司或一个行业", expanded=False):
        _render_guide(_guide_text())
    _render_factor_cases()
    _render_hs300_alpha()
    kind = st.radio("对象", ["股票", "行业", "ETF"], horizontal=True, key="macro_kind")
    labels = {code: f"{code}  {name}" for code, name in PRESETS}
    code = st.selectbox("股票", options=[item[0] for item in PRESETS], format_func=lambda key: labels[key], key="macro_code")
    start = st.date_input("开始日", value=pd.Timestamp("2025-12-29"), key="macro_start")
    end = st.date_input("结束日", value=pd.Timestamp("2026-12-29"), key="macro_end")
    if not st.button("生成拆解", key="macro_run"):
        st.info("选好对象和区间后点生成拆解。行业和全市场成交额没有缓存时，对应格子留空。")
        return

    stock_bars, index_bars, load_note = _load_prices(code, start, end)
    stock_ret = interval_return(stock_bars, start, end)
    market_ret = interval_return(index_bars, start, end)
    beta = market_beta(stock_bars, index_bars)
    contribution = market_contribution(beta, market_ret)
    residual = residual_return(stock_ret, contribution)
    valuation = _valuation_for(code)

    _section_attribution(stock_ret, market_ret, beta, contribution, residual, load_note)
    _section_quadrant(stock_bars)
    _section_claims()
    _section_chain()
    _section_four_steps()
    _section_crowding(stock_bars)
    _section_counterfactual(valuation)
    _section_tool(kind)
    _section_gaps(kind, load_note, valuation is not None)


def _load_prices(code: str, start, end) -> tuple[pd.DataFrame, pd.DataFrame, str]:
    stock = pd.DataFrame()
    index = pd.DataFrame()
    notes = []
    window = max(40, (pd.Timestamp(end) - pd.Timestamp(start)).days + 420)
    if has_api_key():
        try:
            stock = fetch_daily_bars(code, window_days=window, adjust="forward").bars
        except (HithinkApiError, ValueError, OSError) as exc:
            notes.append(f"股票日线没有取到：{exc}")
    else:
        notes.append("没有同花顺 Key，股票日线留空。")
    index = _cached_index(start, end)
    if index.empty:
        notes.append("本地没有沪深300日线缓存，市场收益和 beta 留空。")
    return stock, index, " ".join(notes)


def _cached_index(start, end) -> pd.DataFrame:
    path = Path(_ROOT) / "data" / "cache" / "index_daily" / "000300.SH.parquet"
    if not path.exists():
        folder = Path(_ROOT) / "data" / "cache" / "index_daily"
        matches = sorted(folder.glob("*000300*")) if folder.exists() else []
        if not matches:
            return pd.DataFrame()
        path = matches[0]
    frame = pd.read_parquet(path)
    if "trade_date" not in frame.columns or "close" not in frame.columns:
        return pd.DataFrame()
    frame["trade_date"] = pd.to_datetime(frame["trade_date"])
    lookback = pd.Timestamp(start) - pd.Timedelta(days=420)
    return frame.loc[frame["trade_date"].between(lookback, pd.Timestamp(end))].copy()


def _valuation_for(code: str):
    found = [item for item in list_valuations() if item.code == code]
    if not found:
        return None
    return sorted(found, key=lambda item: item.asof)[-1]


def _show_cells(rows: list) -> None:
    table = pd.DataFrame(
        [
            {
                "项目": item.label,
                "数值": "" if item.value is None else f"{item.value:.4f}",
                "状态": item.status,
                "说明": item.note,
            }
            for item in rows
        ]
    )
    st.dataframe(table, width="stretch", hide_index=True)


def _section_attribution(stock_ret, market_ret, beta, contribution, residual, load_note) -> None:
    st.markdown("### 一、收益归因")
    st.latex(
        r"\begin{aligned}"
        r"R_i - R_f &= \alpha + \beta_m(MKT-R_f) \\"
        r"&\quad + s\cdot SMB + h\cdot HML \\"
        r"&\quad + r\cdot RMW + c\cdot CMA + \varepsilon"
        r"\end{aligned}"
    )
    st.markdown(
        "MKT 是市场，SMB 是规模，HML 是账面市值比，RMW 是盈利，CMA 是投资。"
        "仓库没有这五条因子收益序列，所以不做回归，也不把特征当成因子收益。"
    )
    _show_cells(
        [
            cell("对象区间收益", stock_ret, "缺起点或终点收盘价"),
            cell("沪深300区间收益", market_ret, "缺指数收盘价"),
            cell("市场 beta", beta, "共同交易周不足 52 周"),
            cell("市场 beta 贡献", contribution, "beta 或市场收益缺失"),
            cell("规模暴露", None, "缺截面总市值，且没有 SMB 收益序列"),
            cell("账面市值比暴露", None, "缺已公告净资产或总市值。这里不用 PE"),
            cell("盈利暴露", None, "缺已公告净利润或净资产"),
            cell("投资暴露", None, "缺相邻两年已公告总资产"),
            cell("残差", residual, "对象收益或市场贡献缺失"),
        ]
    )
    if load_note:
        st.caption(load_note)
    st.caption("Brinson 回答做了什么配置；因子归因回答实际上押了什么暴露。上表的市场贡献是 beta 乘以市场收益，不是完整五因子回归。")
    st.markdown("**残差还不能称为能力。伪 alpha 来源：**")
    for line in PSEUDO_ALPHA_SOURCES:
        st.markdown(f"- {line}")
    st.markdown("**剩余部分要过这些检验：**")
    for line in RESIDUAL_GATES:
        st.markdown(f"- {line}")


def _section_quadrant(stock_bars: pd.DataFrame) -> None:
    st.markdown("### 二、先定性上涨原因")
    horizon = st.radio("利好期限", ["短期", "长期"], horizontal=True, key="macro_horizon")
    flow = st.radio("资金", ["资金轮换", "结构性资金买入"], horizontal=True, key="macro_flow")
    st.write(f"当前勾选：{horizon} × {flow}。这是定性，不是计算结论。")
    amount = None
    market_amount = None
    if stock_bars is not None and not stock_bars.empty and "turnover" in stock_bars.columns:
        amount = float(pd.to_numeric(stock_bars["turnover"], errors="coerce").dropna().iloc[-1]) if stock_bars["turnover"].notna().any() else None
    share = turnover_share(amount, market_amount)
    deviation = turnover_deviation(None, pd.Timestamp.today())
    _show_cells(
        [
            cell("最近一日成交额占比", share, "缺全市场成交额，不能用单只成交额代替占比"),
            cell("成交额占比相对 36 个月偏离", deviation, "没有 36 个月的占比序列"),
            cell("ETF 净流入", None, "公开接口不提供宽基 ETF 净流入"),
            cell("两融占比", None, "现有网关没有两融字段"),
        ]
    )
    st.caption("若成交额占比下降、而你勾了结构性买入，这个象限不成立。ETF 净流入或两融若与勾选相反，同样不成立。")


def _section_claims() -> None:
    st.markdown("### 三、再验证利好真实性")
    st.caption("没有一手来源和日期的行标为不入决策。")
    claimed = st.text_input("宣称的", key="macro_claim")
    source = st.text_input("一手来源", key="macro_source", placeholder="公司公告、财报、行业协会或交易所文件")
    announced = st.text_input("日期", key="macro_date", placeholder="YYYY-MM-DD")
    verified = st.text_input("可验证的", key="macro_verified")
    unverified = st.text_input("不可验证的", key="macro_unverified")
    status = claim_status(source, announced) if claimed.strip() else STATUS_MISSING
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "宣称的": claimed or "",
                    "可验证的": verified or "",
                    "不可验证的": unverified or "",
                    "来源": source or "",
                    "日期": announced or "",
                    "状态": status if claimed.strip() else STATUS_MISSING,
                }
            ]
        ),
        width="stretch",
        hide_index=True,
    )
    if claimed.strip() and status == STATUS_EXCLUDED:
        st.warning("这一行没有一手来源或日期，不入决策。")


def _section_chain() -> None:
    st.markdown("### 四、产业链与上下游")
    wave = st.selectbox("层次", ["第一波涨", "第二波涨", "风险点"], key="macro_wave")
    role = st.selectbox("环节判断", ["真受益", "概念牵连", "产能扩张先反噬"], key="macro_role")
    capex = st.number_input("资本开支增幅", value=None, key="macro_capex", placeholder="例如 0.6 表示 60%")
    st.write(f"{wave}：{role}。资本开支：{capex_alert(None if capex is None else float(capex))}。")
    st.caption("资本开支增幅超过 50% 标警惕。跨界公告潮和 18 个月后的产能，要靠公告日期核对，这里不自动下结论。")


def _section_four_steps() -> None:
    st.markdown("### 五、四步判断")
    st.text_area("基本面好不好", key="macro_step1")
    st.text_area("短期和长期潜在回报", key="macro_step2")
    st.text_area("实际落地产出", key="macro_step3")
    st.text_area("上下游牵连企业", key="macro_step4")
    falsify = st.text_input("什么可观测证据会推翻以上判断", key="macro_falsify")
    if not falsify.strip():
        st.info("推翻条件还空着，这一页的结论未完成。")


def _section_crowding(stock_bars: pd.DataFrame) -> None:
    st.markdown("### 六、热度与基本面")
    del stock_bars
    _show_cells(
        [
            cell("沪深300非金融共识行业权重", None, "缺指数行业权重。11%–15%，或从低点扩张 3 倍，才进入警戒"),
            cell("主动偏股型公募持仓集中度", None, "缺公募持仓。45%–50% 才标重视"),
            cell("成交额占比相对 36 个月偏离", None, "缺全市场成交额和 36 个月序列。超过 2 个标准差才标高位"),
            cell("两融余额及行业两融占比", None, "缺两融余额"),
        ]
    )
    st.caption("轮动过快或过慢都会抬高风险。热度只决定还能不能加，基本面才决定跌了敢不敢拿。不把价格高低点当成结论。")


def _section_counterfactual(valuation) -> None:
    st.markdown("### 七、反事实推演")
    price = None
    gaps = {"兑现": None, "中性": None, "落空": None}
    if valuation is not None and not valuation.scenarios.empty:
        price = _number((valuation.assumptions.get("fundamentals") or {}).get("price"))
        for name, scenario in (("兑现", "bull"), ("中性", "base"), ("落空", "bear")):
            matched = valuation.scenarios.loc[valuation.scenarios["scenario"].astype(str).eq(scenario)]
            per_share = _number(matched["per_share"].iloc[0]) if not matched.empty and "per_share" in matched.columns else None
            gaps[name] = scenario_gap(price, per_share)
    rows = []
    for name in ("兑现", "中性", "落空"):
        gap = gaps[name]
        rows.append(
            {
                "档": name,
                "相对现价": "" if gap is None else f"{gap:.2%}",
                "状态": STATUS_MISSING if gap is None else "已计算",
                "说明": "没有已发布估值，跌幅留空" if gap is None else "用已发布情景每股价值相对现价",
            }
        )
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    st.caption("故事讲得很好但产出不好的迹象：营收、毛利率或经营现金流没有跟上公告。热度退潮而估值没有盈利支撑时，价格会先回到已发布的情景，而不是回到故事。")


def _section_tool(kind: str) -> None:
    st.markdown("### 八、工具分工")
    if kind == "ETF":
        st.write("ETF 做的是板块配置和板块轮动，不按个股价值投资来判断。")
        return
    st.write("个股要做价值投资，先核对这些项目：收入、毛利率、经营现金流、资本开支、客户或试验数据。")
    st.text_area("如果跌 40%，凭什么加仓而不是卖出", key="macro_add")
    if kind == "行业":
        st.caption("行业对象先看板块，不把行业涨跌写成单一个股的价值。")


def _section_gaps(kind: str, load_note: str, has_valuation: bool) -> None:
    st.markdown("### 尚缺的一手数据")
    gaps = [
        "单只股票的八节拆解还没有把五因子收益扣进残差。沪深300 筛选表另用全市场因子收益回归。",
        "对象和全市场的日成交额，至少连续 36 个月。",
        "沪深300非金融行业权重、主动偏股公募持仓、两融余额。",
        "宣称对应的公告原文、日期，以及收入、份额、资本开支的报表数字。",
    ]
    if kind == "行业":
        gaps.append("该行业的成分股名单和成分成交额。")
    if not has_valuation:
        gaps.append("这只股票已发布的三情景估值。")
    if load_note:
        gaps.append(load_note)
    for item in gaps:
        st.markdown(f"- {item}")


def _render_factor_cases() -> None:
    snapshot = load_snapshot(Path(_ROOT) / "web" / "factor_cases.json")
    cases = snapshot.get("cases") or []
    st.markdown("### 每一项的物理意义")
    st.caption("收益、暴露和剩下的部分要分开看。五个因子都进去之前，剩下的部分不能叫能力。")
    st.latex(FORMULA)
    for symbol, title, text in MEANINGS:
        st.latex(symbol)
        st.markdown(f"**{title}。** {text}")
    st.latex(r"\text{市场贡献} = \beta_m \times R_m")
    st.latex(r"\text{残差} = R_i - \beta_m \times R_m")
    st.markdown("特征、载荷、因子收益是三件事。市值、账面市值比、盈利、资产增速是特征。`s`、`h`、`r`、`c` 是载荷。SMB、HML、RMW、CMA 是因子收益。没有因子收益时，只能说特征落在哪一侧。")

    st.markdown("### 五家公司手把手拆解")
    if not cases:
        st.info("还没有五因子案例快照。")
        return
    hot = snapshot.get("hot_list") or {}
    st.caption(
        f"价格区间 {snapshot.get('price_start')} 到 {snapshot.get('price_end')}，前复权。"
        f"总市值日期 {snapshot.get('market_cap_date')}。"
        f"热股榜拉取时间 {hot.get('fetched_at')}。"
        "残差不是 alpha。这不是买卖建议。"
    )
    for item in snapshot.get("name_resolution") or []:
        st.caption(f"检索「{item.get('asked')}」：{item.get('note')}")
    st.dataframe(pd.DataFrame(comparison_rows(snapshot)), width="stretch", hide_index=True)
    st.caption(f"同一区间沪深300收益是 {pct(snapshot.get('market_return'))}。表里的残差都还不是 alpha。")

    labels = {case["code"]: f"{case['name']}  {case['code']}" for case in cases}
    chosen = st.selectbox("按步骤看一家公司", options=[case["code"] for case in cases], format_func=lambda key: labels[key], key="factor_case")
    case = next(item for item in cases if item["code"] == chosen)
    _render_guide(company_markdown(snapshot, case))
    with st.expander("完整讲解稿", expanded=False):
        doc = Path(_ROOT) / "docs" / "valuation" / "fama_french_cases.md"
        if doc.exists():
            _render_guide(doc.read_text(encoding="utf-8"))
        else:
            st.info("讲解稿还没有放到 docs/valuation/fama_french_cases.md。")


def _render_guide(text: str) -> None:
    """说明文档里的 $$...$$ 交给 st.latex，避免 Markdown 把公式原样显示。"""
    parts = text.split("$$")
    for index, part in enumerate(parts):
        if index % 2 == 1:
            formula = part.strip()
            if formula:
                st.latex(formula)
        elif part.strip():
            st.markdown(part)


def _render_hs300_alpha() -> None:
    st.markdown("### 沪深300 五因子 alpha")
    path = Path(_ROOT) / "web" / "ff_hs300.json"
    if not path.exists():
        st.info("还没有沪深300 的五因子回归表。先在本机运行 python scripts/build_ff_hs300.py。")
        return
    payload = json.loads(path.read_text(encoding="utf-8"))
    st.caption(
        f"窗口 {payload.get('start')} 到 {payload.get('end')}。"
        f"因子收益用全 A 股构造，回归对象是窗口内出现过的沪深300 成分。"
        f"最近一期成分 {payload.get('latest_member_count')} 只。"
        "alpha 是周度回归截距，不是残差，也不是买卖结论。"
    )
    rf = payload.get("risk_free") or {}
    if rf:
        st.caption(
            f"无风险收益来源：{rf.get('source')}。区间收益 {pct(rf.get('interval_return'))}。"
            f"{rf.get('note') or ''}"
        )
    if not payload.get("members_complete"):
        st.warning("最近一期沪深300 成分不是 300 只，表里只保留已经取到的成分。")
    rows = payload.get("rows") or []
    if not rows:
        st.info("筛选表是空的。")
        return
    choice = st.radio(
        "按 alpha 筛选",
        ["全部", "只看 alpha 为正", "alpha 最高的 30 只"],
        horizontal=True,
        key="ff_hs300_filter",
    )
    ranked = [row for row in rows if row.get("alpha") is not None]
    blank = [row for row in rows if row.get("alpha") is None]
    if choice == "只看 alpha 为正":
        shown = [row for row in ranked if row["alpha"] > 0]
    elif choice == "alpha 最高的 30 只":
        shown = ranked[:30]
    else:
        shown = [*ranked, *blank]
    table = []
    for row in shown:
        table.append(
            {
                "代码": row.get("ts_code"),
                "名称": row.get("name") or "留空",
                "权重": "留空" if row.get("weight") is None else f"{row['weight']:.3f}",
                "区间收益": pct(row.get("stock_return")),
                "超额收益": pct(row.get("excess_return")),
                "alpha": pct(row.get("alpha")),
                "市场载荷": "留空" if row.get("beta_mkt") is None else f"{row['beta_mkt']:.2f}",
                "SMB 载荷": "留空" if row.get("beta_smb") is None else f"{row['beta_smb']:.2f}",
                "HML 载荷": "留空" if row.get("beta_hml") is None else f"{row['beta_hml']:.2f}",
                "RMW 载荷": "留空" if row.get("beta_rmw") is None else f"{row['beta_rmw']:.2f}",
                "CMA 载荷": "留空" if row.get("beta_cma") is None else f"{row['beta_cma']:.2f}",
                "周数": row.get("n_weeks") if row.get("n_weeks") else "留空",
            }
        )
    st.dataframe(pd.DataFrame(table), width="stretch", hide_index=True)
    st.caption(payload.get("alpha_note") or "alpha 高不等于可以买。")
    st.caption(f"当前筛选留下 {len(shown)} 行。超额收益是区间收益减去同一段无风险收益。")


def _guide_text() -> str:
    path = Path(_ROOT) / "docs" / "valuation" / "fama_french.md"
    if not path.exists():
        return "五因子说明文档还没有放到 docs/valuation/fama_french.md。"
    return path.read_text(encoding="utf-8")


def _number(value: object) -> float | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(number):
        return None
    return number
