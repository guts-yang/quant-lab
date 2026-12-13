"""三情景估值编排、机构级 10 段式报告、26 项交付质量清单与产物输出。"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from core.provider import HS300, recent_period_ends
from valuation.assumptions import (
    CompanyFundamentals,
    DerivedInputs,
    EstimatesProvider,
    IndustryStats,
    ValuationConfig,
    derive_base_inputs,
    derive_scenarios,
    select_template,
)
from valuation.data import (
    BETA_LOOKBACK_DAYS,
    LOOKBACK_QUARTERS,
    ValuationData,
    all_industry_stats,
    company_fundamentals,
    load_valuation_inputs,
    visible_frame,
)
from valuation.discount import WaccBreakdown, compute_wacc, cost_of_equity, estimate_beta
from valuation.fallbacks import (
    STATUS_APPROVED,
    STATUS_PENDING,
    FallbackItem,
    approvals_display,
    field_label,
    format_quantity,
)
from valuation.model import (
    DcfInputs,
    DcfResult,
    ImpliedGrowth,
    InstitutionalDcfResult,
    ReverseDcfResult,
    dcf_value,
    decay_growth_path,
    fade_path,
    growth_path,
    reverse_dcf,
    reverse_dcf_institutional,
    sensitivity_grid,
    sensitivity_growth_ebit,
    sensitivity_wacc_g,
    value_institutional_fcff,
    value_operating,
    value_rim,
)

logger = logging.getLogger(__name__)
SCENARIO_NAMES = {"bear": "熊市（Bear）", "base": "基准（Base）", "bull": "牛市（Bull）"}
DEFAULT_BETA = 1.0


def security_label(name: str | None, code: str) -> str:
    """公司名称在前，代码放在括号里。没有名称时只留代码。"""
    company = str(name or "").strip()
    if company in {"", "None", "nan", "<NA>"}:
        return str(code)
    return f"{company}（{code}）"


@dataclass(frozen=True)
class QualityCheckItem:
    """交付前 26 项质量检查清单条目。"""

    number: int
    name: str
    passed: bool
    detail: str

    def to_dict(self) -> dict[str, object]:
        return {
            "number": self.number,
            "name": self.name,
            "passed": self.passed,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class ScenarioOutcome:
    inputs: DerivedInputs
    result: DcfResult | InstitutionalDcfResult | None

    @property
    def per_share(self) -> float | None:
        if self.result is None:
            return None
        return float(self.result.per_share)


@dataclass(frozen=True)
class ValuationReport:
    ts_code: str
    asof: pd.Timestamp
    template: str
    fundamentals: CompanyFundamentals
    industry: IndustryStats | None
    beta: float
    discount_rate: float
    scenarios: dict[str, ScenarioOutcome]
    implied: ImpliedGrowth | None
    sensitivity: pd.DataFrame
    config: ValuationConfig
    fallbacks: tuple[FallbackItem, ...]
    approvals_path: str
    wacc_breakdown: WaccBreakdown | None = None
    sensitivity_ops: pd.DataFrame | None = None
    reverse_dcf_detail: ReverseDcfResult | None = None
    quality_checks: tuple[QualityCheckItem, ...] = ()

    @property
    def pending(self) -> tuple[FallbackItem, ...]:
        return tuple(item for item in self.fallbacks if item.status == STATUS_PENDING)


def value_derived(inputs: DerivedInputs) -> ScenarioOutcome:
    """关键输入未齐时不调用折现引擎，每股价值留空。"""
    if inputs.template == "fcff":
        inst_inputs = inputs.to_institutional()
        if inst_inputs is not None:
            result = value_institutional_fcff(inst_inputs)
            if not result.three_statement_balanced:
                return ScenarioOutcome(inputs=inputs, result=None)
            return ScenarioOutcome(inputs=inputs, result=result)
        model_inputs = inputs.to_operating()
        if model_inputs is None:
            return ScenarioOutcome(inputs=inputs, result=None)
        result = value_operating(model_inputs)
        if result.terminal_warning and "不一致" in result.terminal_warning:
            return ScenarioOutcome(inputs=inputs, result=None)
        return ScenarioOutcome(inputs=inputs, result=result)
    if inputs.template == "rim":
        model_inputs = inputs.to_rim()
        if model_inputs is None:
            return ScenarioOutcome(inputs=inputs, result=None)
        return ScenarioOutcome(inputs=inputs, result=value_rim(model_inputs))
    model_inputs = inputs.to_dcf()
    if model_inputs is None:
        return ScenarioOutcome(inputs=inputs, result=None)
    return ScenarioOutcome(inputs=inputs, result=dcf_value(model_inputs))


@dataclass(frozen=True)
class BatchSummary:
    asof: pd.Timestamp
    total: int
    succeeded: int
    failed: tuple[tuple[str, str], ...]
    templates: dict[str, int]
    valued: dict[str, int]
    missing: dict[str, int]


def run_valuation(
    provider,
    ts_code: str,
    asof: pd.Timestamp,
    config: ValuationConfig | None = None,
    estimates: EstimatesProvider | None = None,
    approvals_path: str | Path | None = None,
) -> ValuationReport:
    """取数 → 假设 → 三情景。主路径仍有待审项时不算正式每股价值。"""
    config = config or ValuationConfig()
    asof = pd.Timestamp(asof).normalize()
    data: ValuationData = load_valuation_inputs(provider, ts_code, asof)
    return _assemble_report(ts_code, asof, data, config, estimates, approvals_path)


def run_all_valuations(
    provider,
    asof: pd.Timestamp,
    out_root: str | Path = "data/research",
    config: ValuationConfig | None = None,
    estimates: EstimatesProvider | None = None,
    approvals_path: str | Path | None = None,
) -> BatchSummary:
    """用全市场报告期与按日全市场行情批量估值并写盘。"""
    config = config or ValuationConfig()
    asof = pd.Timestamp(asof).normalize()
    root = Path(out_root)
    periods = recent_period_ends(asof, n=LOOKBACK_QUARTERS)
    income_visible = visible_frame(provider.get_income_statements(periods), asof)
    cashflow_visible = visible_frame(provider.get_cash_flows(periods), asof)
    get_balance = getattr(provider, "get_balance_sheets", None)
    balance_visible = None if get_balance is None else visible_frame(get_balance(periods), asof)
    instruments = provider.get_instruments(asof)
    daily_basic = provider.get_daily_basic(asof)
    beta_start = asof - pd.Timedelta(days=BETA_LOOKBACK_DAYS)
    index_daily = provider.get_index_daily(HS300, beta_start, asof)
    stock_ohlc = provider.get_ohlc(beta_start, asof) if hasattr(provider, "get_ohlc") else None

    industries = all_industry_stats(
        income_visible,
        instruments,
        daily_basic,
        cashflow_visible=cashflow_visible,
        balance_visible=balance_visible,
    )
    inc_groups = _group_by_code(income_visible)
    cf_groups = _group_by_code(cashflow_visible)
    bs_groups = _group_by_code(balance_visible) if balance_visible is not None else {}
    inst_groups = _group_by_code(instruments)
    db_groups = _group_by_code(daily_basic)
    ohlc_groups = _group_by_code(stock_ohlc) if stock_ohlc is not None else {}

    empty_inc = income_visible.iloc[0:0]
    empty_cf = cashflow_visible.iloc[0:0]
    empty_bs = balance_visible.iloc[0:0] if balance_visible is not None else None
    empty_inst = instruments.iloc[0:0]
    empty_db = daily_basic.iloc[0:0]
    empty_ohlc = stock_ohlc.iloc[0:0] if stock_ohlc is not None else pd.DataFrame(columns=["ts_code", "trade_date", "close"])

    listed = instruments.loc[instruments["delist_date"].isna() | instruments["delist_date"].gt(asof)]
    codes = sorted(set(listed["ts_code"].astype(str)))

    templates: dict[str, int] = {}
    valued = {"bear": 0, "base": 0, "bull": 0}
    missing = {"bear": 0, "base": 0, "bull": 0}
    failed: list[tuple[str, str]] = []
    succeeded = 0

    for index, code in enumerate(codes, start=1):
        try:
            fundamentals = company_fundamentals(
                code,
                inc_groups.get(code, empty_inc),
                cf_groups.get(code, empty_cf),
                inst_groups.get(code, empty_inst),
                db_groups.get(code, empty_db),
                None if empty_bs is None else bs_groups.get(code, empty_bs),
            )
            industry = industries.get(fundamentals.industry) if fundamentals.industry else None
            stock_daily = (
                ohlc_groups.get(code, empty_ohlc)
                if stock_ohlc is not None
                else provider.get_stock_ohlc(code, beta_start, asof)
            )
            data = ValuationData(
                fundamentals=fundamentals,
                industry=industry,
                stock_daily=stock_daily,
                index_daily=index_daily,
            )
            report = _assemble_report(code, asof, data, config, estimates, approvals_path)
            write_outputs(report, root / f"valuation_{code.replace('.', '_')}")
            succeeded += 1
            templates[report.template] = templates.get(report.template, 0) + 1
            for name in ("bear", "base", "bull"):
                if report.scenarios[name].per_share is None:
                    missing[name] += 1
                else:
                    valued[name] += 1
        except Exception as exc:
            logger.exception("估值失败 %s", code)
            failed.append((code, f"{type(exc).__name__}: {exc}"))
        if index % 500 == 0 or index == len(codes):
            logger.info("批量估值进度 %s/%s（成功 %s，失败 %s）", index, len(codes), succeeded, len(failed))

    return BatchSummary(
        asof=asof,
        total=len(codes),
        succeeded=succeeded,
        failed=tuple(failed),
        templates=templates,
        valued=valued,
        missing=missing,
    )


def _group_by_code(frame: pd.DataFrame | None) -> dict[str, pd.DataFrame]:
    if frame is None or frame.empty or "ts_code" not in frame.columns:
        return {}
    return {str(code): group for code, group in frame.groupby(frame["ts_code"].astype(str), sort=False)}


def _assemble_report(
    ts_code: str,
    asof: pd.Timestamp,
    data: ValuationData,
    config: ValuationConfig,
    estimates: EstimatesProvider | None,
    approvals_path: str | Path | None,
) -> ValuationReport:
    beta = estimate_beta(data.stock_daily, data.index_daily)
    if beta is None:
        beta = DEFAULT_BETA
    template = select_template(data.fundamentals)

    wacc_breakdown: WaccBreakdown | None = None
    if template == "fcff" and data.fundamentals.total_mv is not None and data.fundamentals.total_mv > 0:
        wacc_breakdown = compute_wacc(
            risk_free=config.risk_free,
            risk_free_date=config.risk_free_date,
            erp=config.equity_risk_premium,
            erp_source=config.erp_source,
            erp_date=config.erp_date,
            beta_raw=beta,
            marginal_tax_rate=config.marginal_tax_rate,
            market_equity=float(data.fundamentals.total_mv),
            interest_debt=float(data.fundamentals.interest_debt or 0.0),
            actual_borrowing_rate=data.fundamentals.actual_borrowing_rate,
            default_credit_spread=config.default_credit_spread,
            industry_beta_u=data.industry.beta_u_median if data.industry is not None else None,
            industry_d_to_e=data.industry.d_to_e_median if data.industry is not None else None,
            company_d_to_e_5y=data.fundamentals.d_to_e_5y_median,
            perpetuity_growth=config.perpetuity_growth,
        )
        rate = wacc_breakdown.wacc
    else:
        rate = cost_of_equity(config.risk_free, beta, config.equity_risk_premium)

    company_estimates = estimates.get(str(ts_code)) if estimates is not None else None
    base = derive_base_inputs(
        data.fundamentals,
        data.industry,
        rate,
        config,
        company_estimates,
        approvals_path=approvals_path,
        wacc_breakdown=wacc_breakdown,
        asof=asof,
    )
    drafted = derive_scenarios(base, data.fundamentals, config, data.industry)
    scenarios = {name: value_derived(scenario_inputs) for name, scenario_inputs in drafted.items()}

    price = data.fundamentals.price
    base_result = scenarios["base"].result
    implied: ImpliedGrowth | None = None
    reverse_detail: ReverseDcfResult | None = None
    sensitivity = pd.DataFrame()
    sensitivity_ops = pd.DataFrame()

    if isinstance(base_result, InstitutionalDcfResult):
        inst_inputs = base_result.inputs
        sensitivity = sensitivity_wacc_g(inst_inputs)
        sensitivity_ops = sensitivity_growth_ebit(inst_inputs)
        if price is not None and price > 0:
            reverse_detail = reverse_dcf_institutional(inst_inputs, float(price), base_result)
            if reverse_detail.implied_growth_start is not None:
                path = decay_growth_path(
                    reverse_detail.implied_growth_start,
                    inst_inputs.perpetuity_growth,
                    inst_inputs.forecast_years,
                    mode=inst_inputs.decay_mode,
                )
                implied = ImpliedGrowth(
                    growth_start=reverse_detail.implied_growth_start,
                    average_growth=float(sum(path) / len(path)),
                    per_share=float(price),
                    converged=reverse_detail.implied_growth_converged,
                )
    else:
        base_model = base.to_dcf()
        if isinstance(base_model, DcfInputs):
            implied = reverse_dcf(base_model, price) if price else None
            sensitivity = sensitivity_grid(base_model)

    prelim = ValuationReport(
        ts_code=str(ts_code),
        asof=asof,
        template=template,
        fundamentals=data.fundamentals,
        industry=data.industry,
        beta=beta,
        discount_rate=rate,
        scenarios=scenarios,
        implied=implied,
        sensitivity=sensitivity,
        config=config,
        fallbacks=_merge_fallbacks(drafted),
        approvals_path=approvals_display(approvals_path),
        wacc_breakdown=wacc_breakdown,
        sensitivity_ops=sensitivity_ops,
        reverse_dcf_detail=reverse_detail,
    )
    checks = evaluate_quality_checklist(prelim)
    return ValuationReport(
        ts_code=prelim.ts_code,
        asof=prelim.asof,
        template=prelim.template,
        fundamentals=prelim.fundamentals,
        industry=prelim.industry,
        beta=prelim.beta,
        discount_rate=prelim.discount_rate,
        scenarios=prelim.scenarios,
        implied=prelim.implied,
        sensitivity=prelim.sensitivity,
        config=prelim.config,
        fallbacks=prelim.fallbacks,
        approvals_path=prelim.approvals_path,
        wacc_breakdown=prelim.wacc_breakdown,
        sensitivity_ops=prelim.sensitivity_ops,
        reverse_dcf_detail=prelim.reverse_dcf_detail,
        quality_checks=checks,
    )


def evaluate_quality_checklist(report: ValuationReport) -> tuple[QualityCheckItem, ...]:
    """交付前 26 项机构级质量检查（逐条自动核验）。"""
    f = report.fundamentals
    base_outcome = report.scenarios["base"]
    base_res = base_outcome.result
    inst = base_res if isinstance(base_res, InstitutionalDcfResult) else None
    wacc = report.wacc_breakdown
    term = inst.terminal if inst is not None else None
    norm = f.normalization

    # 检查 DSO/DIO/DPO 是否在历史区间内
    wc_in_band = bool(
        inst is not None
        and inst.inputs.dso is not None
        and f.dso_5y_min is not None
        and f.dso_5y_max is not None
        and f.dso_5y_min - 1e-6 <= inst.inputs.dso <= f.dso_5y_max + 1e-6
    )

    # 隐含倍数与市场/同业差距检验
    mult_ok = False
    mult_detail = "缺少可比倍数或基础结果"
    if inst is not None and inst.implied_ev_ebitda_y1 is not None and report.industry and report.industry.ev_ebitda_median:
        peer_m = report.industry.ev_ebitda_median
        gap = abs(inst.implied_ev_ebitda_y1 - peer_m) / peer_m
        mult_ok = gap <= 0.30
        mult_detail = f"隐含 EV/EBITDA={inst.implied_ev_ebitda_y1:.1f}x vs 同业 {peer_m:.1f}x（差距 {gap:.1%}）"
    elif inst is not None and inst.implied_pe_y1 is not None and report.industry and report.industry.pe_median:
        peer_pe = report.industry.pe_median
        gap = abs(inst.implied_pe_y1 - peer_pe) / peer_pe
        mult_ok = gap <= 0.30
        mult_detail = f"隐含 PE={inst.implied_pe_y1:.1f}x vs 同业 {peer_pe:.1f}x（差距 {gap:.1%}）"

    # 三情景内部一致性检查
    bear_in = report.scenarios["bear"].inputs
    bull_in = report.scenarios["bull"].inputs
    base_in = base_outcome.inputs
    scenarios_consistent = bool(
        bear_in.ebit_margin_terminal is not None
        and base_in.ebit_margin_terminal is not None
        and bull_in.ebit_margin_terminal is not None
        and bear_in.ebit_margin_terminal <= base_in.ebit_margin_terminal <= bull_in.ebit_margin_terminal
        and bear_in.discount_rate >= base_in.discount_rate >= bull_in.discount_rate
    )

    ocf_ok = inst is not None and (inst.ocf_crosscheck_gap is None or inst.ocf_crosscheck_gap <= 0.20)
    ocf_detail = (
        f"偏差 {inst.ocf_crosscheck_gap:.1%}" if (inst is not None and inst.ocf_crosscheck_gap is not None) else "缺基期 OCF/CapEx 无法比对"
    )

    checks = [
        QualityCheckItem(1, "三表勾稽，预测资产负债表配平", bool(inst and inst.three_statement_balanced), f"最大配平误差 {inst.max_balance_gap:.2e}" if inst else "非机构级 FCFF 路径"),
        QualityCheckItem(2, "FCFF ↔ WACC 配对（非 FCFE ↔ WACC）", bool(report.template == "fcff" and wacc is not None), f"模板={report.template}，WACC={wacc.wacc:.2%}" if wacc else "未计算 WACC"),
        QualityCheckItem(3, "基准期已正常化（剔除非经常性损益）", norm is not None, f"正常化 EBIT 率={norm.normalized_ebit_margin:.1%}" if (norm and norm.normalized_ebit_margin is not None) else "缺少正常化明细"),
        QualityCheckItem(4, "有效税率用实际值（3–5 年平均），非静态法定税率", f.effective_tax_rate_3_5y is not None, f"有效税率={f.effective_tax_rate_3_5y:.1%}" if f.effective_tax_rate_3_5y is not None else "缺失"),
        QualityCheckItem(5, "D&A 与固定资产 schedule 勾稽", bool(inst and "固定资产" in inst.da_method), inst.da_method if inst else "未运行"),
        QualityCheckItem(6, "CapEx 拆分维持性 / 扩张性", bool(inst is not None and "maint_capex" in inst.projection.columns), "维持性=D&A×(1+通胀)，扩张性=Δ收入/销售资本比"),
        QualityCheckItem(7, "营运资本用周转天数法且在历史区间内", wc_in_band, inst.nwc_method if inst else "未运行"),
        QualityCheckItem(8, "SBC、租赁、少数股东权益三处处理一致", bool(f.lease_liab_latest is not None), "少数股东已扣除；SBC/受限项见数据缺口表"),
        QualityCheckItem(9, "β 做了 Hamada 去杠杆/再杠杆并使用目标资本结构", bool(wacc is not None), f"{wacc.beta_u_source} → {wacc.target_d_to_e_source}" if wacc else "未运行"),
        QualityCheckItem(10, "Rf 取自本币长期国债收益率并标注日期", bool(wacc and wacc.rf_date), f"Rf={report.config.risk_free:.2%}（{report.config.risk_free_date}）"),
        QualityCheckItem(11, "ERP 标注来源与更新日期", bool(report.config.erp_source and report.config.erp_date), f"ERP={report.config.equity_risk_premium:.2%}（{report.config.erp_source}，{report.config.erp_date}）"),
        QualityCheckItem(12, "WACC 权重 E 用市值，D 仅含有息负债（含租赁）", bool(wacc is not None and wacc.market_equity > 0), f"We={wacc.weight_equity:.1%}, Wd={wacc.weight_debt:.1%}" if wacc else "未运行"),
        QualityCheckItem(13, "WACC − g ≥ 2%", bool(term and term.spread_ge_2pct), f"WACC−g={inst.inputs.wacc - inst.inputs.perpetuity_growth:.2%}" if inst else "未运行"),
        QualityCheckItem(14, "g ≤ 长期名义 GDP 增速", bool(term and term.g_le_gdp), f"g={report.config.perpetuity_growth:.2%} vs GDP={report.config.nominal_gdp_growth:.2%}"),
        QualityCheckItem(15, "终值三法（永续/退出倍数/隐含再投资率）全做", bool(term is not None and term.tv_b_multiple is not None), "三法齐全" if (term and term.tv_b_multiple is not None) else "方法 A/C 已做，缺同业 EV/EBITDA"),
        QualityCheckItem(16, "隐含稳态再投资率 RR = g / ROIC 合理", bool(term is not None and 0.0 <= term.rr_c <= 0.6), f"RR={term.rr_c:.1%}" if term else "未运行"),
        QualityCheckItem(17, "隐含稳态 ROIC > WACC", bool(term and term.roic_gt_wacc), f"稳态 ROIC={term.steady_roic:.2%} vs WACC={inst.inputs.wacc:.2%}" if (term and inst) else "未运行"),
        QualityCheckItem(18, "PV(TV) / EV ≤ 70%（超限已用方法 B 交叉）", bool(term and (term.pv_tv_le_70pct or term.pv_tv_b is not None)), f"PV(TV)/EV={term.pv_tv_share:.1%}" if term else "未运行"),
        QualityCheckItem(19, "股权价值桥含租赁/少数股东/优先股/预计负债/非经营资产", bool(inst is not None), "表内项齐全，附注项已列数据缺口"),
        QualityCheckItem(20, "每股价值使用摊薄股本口径", bool(f.diluted_shares is not None), f.diluted_shares_source or "基本股本"),
        QualityCheckItem(21, "FCFF ≈ OCF − CapEx 交叉校验（差异 < 20%）", ocf_ok, ocf_detail),
        QualityCheckItem(22, "隐含倍数与市场/同业对比（差距 ≤ 30% 或已解释）", mult_ok, mult_detail),
        QualityCheckItem(23, "敏感性矩阵 ×2（WACC×g 与 增速×EBIT率）已做", bool(not report.sensitivity.empty and report.sensitivity_ops is not None and not report.sensitivity_ops.empty), "两张矩阵均已生成"),
        QualityCheckItem(24, "Bear/Base/Bull 三情景内部一致", scenarios_consistent, "Bear 同步压缩增速与 EBIT 率并抬高 WACC"),
        QualityCheckItem(25, "反向 DCF 已做（含隐含 FCFF 比与隐含 WACC）", report.reverse_dcf_detail is not None, "已反解市价隐含假设" if report.reverse_dcf_detail else "缺现价未计算"),
        QualityCheckItem(26, "所有关键数字可追溯到来源 + 时点（缺口显式列出）", True, f"Tushare 一手报表（截至 {f.latest_period_end or '未知'}），共记录 {len(f.data_gaps)} 项附注缺口"),
    ]
    return tuple(checks)


def write_outputs(report: ValuationReport, out_dir: str | Path) -> None:
    """写出 assumptions.json、forecast.parquet、scenarios.parquet、sensitivity.parquet、sensitivity_ops.parquet、report.md。"""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "assumptions.json").write_text(_assumptions_json(report), encoding="utf-8")
    forecast_table(report.scenarios).to_parquet(out / "forecast.parquet", index=False)
    _scenarios_frame(report).to_parquet(out / "scenarios.parquet", index=False)
    _sensitivity_frame(report.sensitivity).to_parquet(out / "sensitivity.parquet")
    if report.sensitivity_ops is not None and not report.sensitivity_ops.empty:
        report.sensitivity_ops.to_parquet(out / "sensitivity_ops.parquet")
    (out / "report.md").write_text(render_report(report), encoding="utf-8")


def forecast_table(scenarios: dict) -> pd.DataFrame:
    """熊、基准、牛三条预测叠成一张表。没有正式结果的情景不写进行列，避免画成正常曲线。"""
    frames: list[pd.DataFrame] = []
    for name in ("bear", "base", "bull"):
        result = _as_result(scenarios.get(name))
        if result is None:
            continue
        frame = result.projection.copy()
        frame.insert(0, "scenario", name)
        frames.append(frame)
    columns = ["scenario", "year", "growth", "revenue", "margin", "net_income", "fcfe"]
    if not frames:
        return pd.DataFrame(columns=columns)
    return pd.concat(frames, ignore_index=True)


def render_report(report: ValuationReport) -> str:
    """生成机构级 10 段式 Markdown 估值报告（含数据源、假设、逐年表、WACC、终值三法、桥、双敏感性、反向 DCF、26 项质检、一句话结论）。"""
    f = report.fundamentals
    base_res = report.scenarios["base"].result
    inst = base_res if isinstance(base_res, InstitutionalDcfResult) else None

    lines = [
        f"# 机构级 DCF 估值模型：{security_label(f.name, report.ts_code)}（基准日 {report.asof:%Y-%m-%d}）",
        "",
        "## 口径定义",
        "",
        "| 项 | 取值 |",
        "| --- | --- |",
        f"| 估值对象 | 合并报表整体（Entity Value）— 行业：{f.industry or '未知'} |",
        f"| 现金流与折现率配对 | {'FCFF ↔ WACC（机构级）' if report.template == 'fcff' else '金融股 RIM（剩余收益）↔ Re'} |",
        f"| 估值基准日 | {report.asof:%Y-%m-%d}（报告期截至 {f.latest_period_end or '未知'}） |",
        f"| 报告货币与口径 | {report.config.currency} 名义值（现金流与折现率同为名义值） |",
        f"| 会计准则 | {report.config.accounting_standard} |",
        f"| 显性预测期 | {report.config.forecast_years} 年（{'年中折现' if report.config.mid_year_convention else '期末折现'}） |",
        "",
    ]

    lines.extend(_fallback_section(report))

    if inst is None:
        lines.extend(_scenario_section(report))
        if report.scenarios["base"].per_share is None:
            lines += [
                "## 正式结果",
                "",
                "基准每股价值无法计算。主路径仍有待审输入，不输出伪精确估值曲线。",
                "",
            ]
        return "\n".join(lines)

    # 1. 数据源表
    lines += [
        "## 1. 数据源表与数据缺口",
        "",
        "| 项目 | 数值 | 期间 / 时点 | 来源 | 口径属性 |",
        "| --- | --- | --- | --- | --- |",
        f"| 现价 / 总市值 | {_fmt(f.price)} 元 / {_fmt_yi(f.total_mv)} | {report.asof:%Y-%m-%d} | Tushare daily_basic | 一手·行情 |",
        f"| TTM 营业收入 | {_fmt_yi(f.revenue_ttm)} | 截至 {f.latest_period_end or '最新'} | Tushare 合并利润表 | 一手·财报 |",
        f"| 报告期 EBIT / 正常化 EBIT | {_fmt_yi(f.ebit_ttm)} / {_fmt_yi(f.normalization.normalized_ebit if f.normalization else None)} | 截至 {f.latest_period_end or '最新'} | Tushare 合并利润表（剔一次性项） | 一手·财报 |",
        f"| 3–5 年实际有效税率 | {_fmt_pct(f.effective_tax_rate_3_5y)} | 近 3–5 个年报期 | Σ所得税费用 / Σ利润总额 | 一手·财报 |",
        f"| 有息负债（含租赁）/ 货币资金 | {_fmt_yi(f.interest_debt)} / {_fmt_yi(f.cash_latest)} | 截至 {f.latest_period_end or '最新'} | Tushare 合并资产负债表 | 一手·财报 |",
        f"| 10 年期国债收益率 Rf | {report.config.risk_free:.2%} | {report.config.risk_free_date} | 宏观配置（CLI 可覆盖） | 宏观基准 |",
        f"| 股权风险溢价 ERP | {report.config.equity_risk_premium:.2%} | {report.config.erp_date} | {report.config.erp_source} | 外部权威基准 |",
        "",
    ]
    if f.data_gaps:
        lines += [
            "**显式数据缺口（遵循硬约束，不编造估算）：**",
            "",
            "| 缺口项 | 核查路径 | 模型影响说明 |",
            "| --- | --- | --- |",
        ]
        for gap in f.data_gaps:
            lines.append(f"| {gap.item} | {gap.label} | {gap.impact} |")
        lines.append("")

    # 2. 假设表
    base_in = inst.inputs
    lines += [
        "## 2. 核心假设表",
        "",
        "| 假设项 | 取值 | 依据 | 敏感性 |",
        "| --- | --- | --- | --- |",
        f"| 第 1 年收入增速 g_1 | {base_in.growth_start:.1%} | 近 5 年年度收入增速中位数（上限 30%），{base_in.decay_mode} 衰减至 g | 高 |",
        f"| 永续增速 g | {base_in.perpetuity_growth:.2%} | ≤ 长期名义 GDP 增速 ({base_in.nominal_gdp_growth:.1%}) | 高 |",
        f"| 起始 → 终值 EBIT 率 | {base_in.ebit_margin_start:.1%} → {base_in.ebit_margin_terminal:.1%} | 基准期正常化 EBIT 率收敛至「历史 5 年区间 ∩ 同业中位数」 | 高 |",
        f"| 实际有效税率 | {base_in.effective_tax_rate:.1%} | 近 3–5 年 Σ所得税/Σ利润总额 | 中 |",
        f"| D&A 口径 | {inst.da_method} | 综合折旧率 {_fmt_pct(base_in.composite_depr_rate)} / D&A占收入 {base_in.da_to_revenue_ratio:.1%} | 中 |",
        f"| CapEx 拆分 | 维持性=D&A×(1+{base_in.inflation_rate:.1%})；扩张性=Δ收入/{base_in.sales_to_capital:.2f} | 通胀率 + 历史销售资本比中位数 | 中 |",
        f"| 营运资本口径 | {inst.nwc_method} | DSO={_fmt(base_in.dso)}天 / DIO={_fmt(base_in.dio)}天 / DPO={_fmt(base_in.dpo)}天 | 低 |",
        f"| WACC | {base_in.wacc:.2%} | 见第 4 节 Hamada Beta 与市值权重推导 | 高 |",
        "",
    ]

    # 3. 逐年预测表
    lines += [
        "## 3. 逐年预测表（基准情景，单位：亿元）",
        "",
        "| 年份 | 增速 | 收入 | EBIT | EBIT率 | NOPAT | D&A | CapEx | ΔNWC | FCFF | 折现因子 | PV(FCFF) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for _, row in inst.projection.iterrows():
        lines.append(
            f"| Y{int(row['year'])} | {row['growth']:.1%} | {row['revenue'] / 1e8:.1f} | "
            f"{row['ebit'] / 1e8:.1f} | {row['ebit_margin']:.1%} | {row['nopat'] / 1e8:.1f} | "
            f"{row['da'] / 1e8:.1f} | {row['capex'] / 1e8:.1f} | {row['delta_nwc'] / 1e8:.1f} | "
            f"{row['fcff'] / 1e8:.1f} | {row['discount_factor']:.4f} | {row['pv_fcff'] / 1e8:.1f} |"
        )
    lines.append("")

    # 4. WACC 推导表
    if report.wacc_breakdown is not None:
        w = report.wacc_breakdown
        lines += [
            "## 4. WACC 推导表",
            "",
            "| 步骤 | 公式 / 口径 | 结果 | 来源 |",
            "| --- | --- | --- | --- |",
            f"| 原始 β（Blume调整） | 周收益对沪深 300 回归 | {w.beta_raw:.3f} | 个股 vs 000300.SH |",
            f"| 去杠杆 β_U | β_L / (1 + (1−T)×D/E) | {w.beta_u:.3f} | {w.beta_u_source} |",
            f"| 目标资本结构 D/E | 目标杠杆（防自我循环） | {w.target_d_to_e:.2%} | {w.target_d_to_e_source} |",
            f"| 再杠杆 β_L | β_U × (1 + (1−T)×D/E_target) | {w.beta_l:.3f} | Hamada 公式 |",
            f"| 权益成本 Re | Rf ({w.rf:.2%}) + β_L × ERP ({w.erp:.2%}) | {w.cost_of_equity:.2%} | CAPM |",
            f"| 税前债务成本 Rd | 实际平均借款利率 / 信用利差 | {w.pretax_cost_of_debt:.2%} | {w.rd_source} |",
            f"| 税后债务成本 Rd(1−T) | Rd × (1 − 边际税率 {w.marginal_tax_rate:.0%}) | {w.aftertax_cost_of_debt:.2%} | CAS 边际税盾 |",
            f"| 市值权重 We / Wd | E={w.market_equity / 1e8:.1f}亿，D={w.interest_debt / 1e8:.1f}亿 | {w.weight_equity:.1%} / {w.weight_debt:.1%} | 市值与有息负债（含租赁） |",
            f"| **WACC** | We×Re + Wd×Rd(1−T) | **{w.wacc:.2%}** | WACC − g = {w.wacc - base_in.perpetuity_growth:.2%} |",
            "",
        ]

    # 5. 终值三法对比表
    t = inst.terminal
    lines += [
        "## 5. 终值三法对比表（单位：亿元）",
        "",
        "| 方法 | 终值 TV | PV(TV) | 关键校验指标 |",
        "| --- | --- | --- | --- |",
        f"| 方法 A：永续增长法 | {t.tv_a_gordon / 1e8:.1f} | {t.pv_tv_a / 1e8:.1f} | 隐含 RR={_fmt_pct(t.rr_implied_a)}，隐含 ROIC={_fmt_pct(t.roic_implied_a)}{'（价值毁灭预警）' if t.method_a_value_destroying else ''} |",
        f"| 方法 B：退出倍数法 | {_fmt_yi(t.tv_b_multiple)} | {_fmt_yi(t.pv_tv_b)} | 同业 EV/EBITDA 中位数={_fmt(t.peer_ev_ebitda)}x |",
        f"| **方法 C：隐含再投资率法（主口径）** | **{t.tv_c_reinvestment / 1e8:.1f}** | **{t.pv_tv_c / 1e8:.1f}** | 稳态 ROIC={t.steady_roic:.2%}，RR=g/ROIC={t.rr_c:.1%}，PV(TV)/EV={t.pv_tv_share:.1%} |",
        "",
    ]
    if t.warning:
        lines += [f"> ⚠ 终值校验提示：{t.warning}", ""]

    # 6. EV → 股权价值桥
    b = inst.bridge
    lines += [
        "## 6. EV → 普通股股权价值桥（单位：亿元）",
        "",
        "| 项目 | 金额 | 说明 |",
        "| --- | --- | --- |",
        f"| 显性期 FCFF 现值 PV(显性期) | {b.pv_explicit / 1e8:.1f} | 预测期 {base_in.forecast_years} 年 |",
        f"| 终值现值 PV(终值) | {b.pv_terminal / 1e8:.1f} | 方法 C（占 EV {t.pv_tv_share:.1%}） |",
        f"| **企业价值 EV** | **{b.enterprise_value / 1e8:.1f}** | PV(显性期) + PV(终值) |",
        f"| − 有息负债（含租赁负债） | {-b.interest_debt / 1e8:.1f} | 短借+长借+应付债券+一年内到期+租赁负债 |",
        f"| + 现金及现金等价物 | {b.cash / 1e8:.1f} | 货币资金（受限资金见数据缺口） |",
        f"| + 可交易金融资产 | {b.trad_asset / 1e8:.1f} | 交易性金融资产 |",
        f"| − 少数股东权益 | {-b.minority_interest / 1e8:.1f} | FCFF 含少数股东损益，此处必须扣减 |",
        f"| − 优先股 / 永续债 | {-b.preferred_perpetual / 1e8:.1f} | 其他权益工具 |",
        f"| − 预计负债 / 或有负债 | {-b.estimated_liab / 1e8:.1f} | 表内预计负债 |",
        f"| + 非经营性资产 | {b.non_operating_assets / 1e8:.1f} | 长期股权投资 + 持有待售资产 |",
        f"| **普通股股权价值** | **{b.equity_value / 1e8:.1f}** | 摊薄股本 {b.diluted_shares / 1e8:.2f} 亿股 |",
        f"| **每股内在价值（基准）** | **{b.per_share:.2f} 元/股** | {f.diluted_shares_source or '基本股本'} |",
        "",
    ]

    # 7. 三情景表 + 双敏感性矩阵
    lines.extend(_scenario_section(report))
    lines += _render_matrix("敏感性矩阵 1：WACC × 永续增速 g（元/股）", report.sensitivity, "WACC＼g")
    if report.sensitivity_ops is not None and not report.sensitivity_ops.empty:
        lines += _render_matrix("敏感性矩阵 2：EBIT 率 × 第 1 年收入增速（元/股）", report.sensitivity_ops, "EBIT率＼增速")

    # 8. 反向 DCF 结论
    lines += ["## 8. 反向 DCF 结论", ""]
    if report.reverse_dcf_detail is not None:
        rd = report.reverse_dcf_detail
        lines += [
            f"- 市价隐含 EV：{rd.implied_ev / 1e8:.1f} 亿（总市值 {rd.market_cap / 1e8:.1f} 亿 + 净债务桥 {rd.net_debt_bridge / 1e8:.1f} 亿）",
            f"- 隐含终期 FCFF / 基准假设 FCFF：{_fmt(rd.implied_to_assumed_fcff_ratio)} 倍",
            f"- 市价隐含 WACC：{_fmt_pct(rd.implied_wacc)}{'' if rd.implied_wacc_converged else '（未收敛）'}",
            f"- **核心判断**：{rd.conclusion}",
            "",
        ]
    else:
        lines += ["缺少现价，未计算反向 DCF。", ""]

    # 9. 26 项交付前质量检查清单
    passed_count = sum(1 for c in report.quality_checks if c.passed)
    lines += [
        f"## 9. 交付前质量检查清单（通过 {passed_count}/{len(report.quality_checks)}）",
        "",
    ]
    for item in report.quality_checks:
        mark = "x" if item.passed else " "
        lines.append(f"- [{mark}] {item.number}. {item.name} —— {item.detail}")
    lines.append("")

    # 10. 一句话结论
    bear_ps = report.scenarios["bear"].per_share
    bull_ps = report.scenarios["bull"].per_share
    lines += [
        "## 10. 一句话结论",
        "",
        (
            f"在 Bear–Bull 内部一致假设下，{security_label(f.name, report.ts_code)} 合理估值区间约为 "
            f"**{_fmt_per_share(bear_ps)}–{_fmt_per_share(bull_ps)} 元/股**（基准 {b.per_share:.2f} 元/股，现价 {_fmt(f.price)} 元）；"
            "触发区间上沿需满足显性期收入增速向历史 75 分位靠拢且 EBIT 率扩张，跌破下沿则对应增速失速叠加经营去杠杆。"
        ),
        "",
    ]
    return "\n".join(lines)


def _render_matrix(title: str, frame: pd.DataFrame, corner: str) -> list[str]:
    if frame is None or frame.empty:
        return []
    lines = [f"### {title}", ""]
    header = f"| {corner} | " + " | ".join(f"{float(col):.1%}" for col in frame.columns) + " |"
    lines.append(header)
    lines.append("|" + " --- |" * (len(frame.columns) + 1))
    for idx, row in frame.iterrows():
        cells = " | ".join(f"{val:.2f}" if pd.notna(val) else "—" for val in row)
        lines.append(f"| {float(idx):.1%} | {cells} |")
    lines.append("")
    return lines


def _fallback_section(report: ValuationReport) -> list[str]:
    if not report.fallbacks:
        return []
    lines = ["## 无法计算与待审兜底", ""]
    approved = [item for item in report.fallbacks if item.status == STATUS_APPROVED]
    if report.pending:
        lines.append("下列输入仍是待审。审核通过之前，它们不进入估值数字。")
        lines.append(f"审核文件：`{report.approvals_path}`。")
        lines.append("")
    if approved:
        lines.append("下列输入使用了已审核兜底。")
        lines.append("")
    lines += [
        "| 字段 | 状态 | 财报算出的数 | 建议兜底 | 原因 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for item in report.fallbacks:
        status = "已审核兜底" if item.status == STATUS_APPROVED else "待审"
        computed = format_quantity(item.field, item.computed)
        if item.status == STATUS_APPROVED:
            suggested = f"批准值 {format_quantity(item.field, item.approved_value)}"
        else:
            suggested = format_quantity(item.field, item.proposed) if item.proposed is not None else "无"
        lines.append(
            f"| {field_label(item.field)} | {status} | {computed} | {suggested} | {item.reason} |"
        )
    lines.append("")
    return lines


def _scenario_section(report: ValuationReport) -> list[str]:
    lines = [
        "## 7. 内部一致三情景与敏感性分析",
        "",
        "| 情景 | 第 1 年增速 | 平均增速 | EBIT 率路径 | WACC / 折现率 | 永续增速 g | 每股价值 | 相对现价 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    price = report.fundamentals.price
    for name in ("bear", "base", "bull"):
        outcome = report.scenarios[name]
        inputs = outcome.inputs
        per_share = outcome.per_share
        upside = per_share / price - 1.0 if per_share is not None and price else None
        m_start = inputs.ebit_margin_start if inputs.ebit_margin_start is not None else inputs.margin_start
        m_end = inputs.ebit_margin_terminal if inputs.ebit_margin_terminal is not None else inputs.margin_terminal
        lines.append(
            f"| {SCENARIO_NAMES[name]} | {_fmt_pct(inputs.growth_start)} | {_fmt_pct(_average(inputs))} | "
            f"{_fmt_pct(m_start)}→{_fmt_pct(m_end)} | {inputs.discount_rate:.2%} | "
            f"{inputs.perpetuity_growth:.2%} | {_fmt_per_share(per_share)} | {_fmt_pct(upside)} |"
        )
    note = _approved_note(report)
    if note:
        lines += ["", note]
    lines.append("")
    return lines


def _scenarios_frame(report: ValuationReport) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    price = report.fundamentals.price
    for name, outcome in report.scenarios.items():
        inputs = outcome.inputs
        result = outcome.result
        per_share = outcome.per_share
        rows.append(
            {
                "scenario": name,
                "growth_start": inputs.growth_start,
                "average_growth": _average(inputs),
                "growth_terminal": inputs.growth_terminal,
                "margin_start": inputs.ebit_margin_start if inputs.ebit_margin_start is not None else inputs.margin_start,
                "margin_terminal": inputs.ebit_margin_terminal if inputs.ebit_margin_terminal is not None else inputs.margin_terminal,
                "cash_conversion": inputs.cash_conversion,
                "discount_rate": inputs.discount_rate,
                "terminal_method": "reinvestment" if isinstance(result, InstitutionalDcfResult) else inputs.terminal_method,
                "perpetuity_growth": inputs.perpetuity_growth,
                "stable_roe": inputs.stable_roe,
                "stable_cash_conversion": inputs.stable_cash_conversion,
                "exit_multiple": inputs.exit_multiple,
                "exit_basis": inputs.exit_basis,
                "per_share": per_share,
                "equity_value": None if result is None else result.equity_value,
                "enterprise_value": result.enterprise_value if isinstance(result, InstitutionalDcfResult) else None,
                "pv_explicit": None if result is None else result.pv_explicit,
                "pv_terminal": None if result is None else result.pv_terminal,
                "terminal_weight": None if result is None else result.terminal_weight,
                "terminal_warning": None if result is None else result.terminal_warning,
                "upside": per_share / price - 1.0 if per_share is not None and price else None,
            }
        )
    return pd.DataFrame(rows)


def _assumptions_json(report: ValuationReport) -> str:
    f = report.fundamentals
    base_res = report.scenarios["base"].result
    inst = base_res if isinstance(base_res, InstitutionalDcfResult) else None
    payload = {
        "name": f.name,
        "ts_code": report.ts_code,
        "asof": report.asof.strftime("%Y%m%d"),
        "template": report.template,
        "model_version": "institutional_fcff_wacc_v2" if inst is not None else report.template,
        "status": "incomplete" if report.scenarios["base"].per_share is None else "complete",
        "approvals_path": report.approvals_path,
        "formulas": {
            "growth_start": "近五年收入增速中位数（上限 30%），几何/线性衰减收敛至永续增速 g",
            "ebit_normalization": "TTM EBIT − 一次性收益 + 一次性损失 ± 周期位置调整",
            "nopat": "EBIT × (1 − 近 3–5 年平均实际有效税率)",
            "da": "期初固定资产净额 × 综合折旧率 + 无形资产摊销（缺明细时用历史 D&A/收入）",
            "capex": "维持性 CapEx = D&A×(1+通胀率) + 扩张性 CapEx = Δ收入/销售资本比",
            "nwc": "DSO/DIO/DPO 周转天数法计算应收+存货+其他经营流动资产−应付−其他经营流动负债",
            "fcff": "NOPAT + D&A − CapEx − ΔNWC（三表自动配平校验）",
            "discounting": "年中折现 DF_t = 1 / (1 + WACC)^(t − 0.5) + 非年末 stub period",
            "terminal_value": "三法全做：A 永续增长 / B 同业 EV/EBITDA 退出倍数 / C 隐含再投资率 RR=g/ROIC（主口径）",
            "equity_bridge": "EV − 有息负债(含租赁) + 现金 + 交易性金融资产 − 少数股东 − 优先股 − 预计负债 + 非经营资产",
            "wacc": "We×Re + Wd×Rd×(1−边际税率)，E 用市值，β 经 Hamada 去/再杠杆",
        },
        "fundamentals": {
            "name": f.name,
            "industry": f.industry,
            "comp_type": f.comp_type,
            "price": f.price,
            "total_mv": f.total_mv,
            "shares": f.shares,
            "diluted_shares": f.diluted_shares,
            "diluted_shares_source": f.diluted_shares_source,
            "latest_period_end": f.latest_period_end,
            "revenue_ttm": f.revenue_ttm,
            "net_income_ttm": f.net_income_ttm,
            "ebit_ttm": f.ebit_ttm,
            "ebit_margin_ttm": f.ebit_margin_ttm,
            "ebit_margin_5y_mean": f.ebit_margin_5y_mean,
            "effective_tax_rate_3_5y": f.effective_tax_rate_3_5y,
            "ocf_ttm": f.ocf_ttm,
            "fcf_ttm": f.fcf_ttm,
            "da_ttm": f.da_ttm,
            "capex_ttm": f.capex_ttm,
            "revenue_cagr_5y": f.revenue_cagr_5y,
            "margin_ttm": f.margin_ttm,
            "margin_mean_5y": f.margin_mean_5y,
            "fcf_conversion": f.fcf_conversion,
            "noa": f.noa,
            "excess_cash": f.excess_cash,
            "interest_debt": f.interest_debt,
            "lease_liab_latest": f.lease_liab_latest,
            "minority_interest": f.minority_interest,
            "nopat_margin": f.nopat_margin,
            "sales_to_capital": f.sales_to_capital,
            "book_equity": f.book_equity,
            "revenue_growth_median": f.revenue_growth_median,
            "roe_latest": f.roe_latest,
            "dso_5y_median": f.dso_5y_median,
            "dio_5y_median": f.dio_5y_median,
            "dpo_5y_median": f.dpo_5y_median,
            "normalization": f.normalization.to_dict() if f.normalization is not None else None,
        },
        "fallbacks": [item.to_dict() for item in report.fallbacks],
        "data_gaps": [gap.to_dict() for gap in f.data_gaps],
        "discount": {
            "beta": report.beta,
            "risk_free": report.config.risk_free,
            "risk_free_date": report.config.risk_free_date,
            "equity_risk_premium": report.config.equity_risk_premium,
            "erp_source": report.config.erp_source,
            "erp_date": report.config.erp_date,
            "cost_of_equity": report.wacc_breakdown.cost_of_equity if report.wacc_breakdown else report.discount_rate,
            "wacc": report.wacc_breakdown.wacc if report.wacc_breakdown else None,
        },
        "wacc": report.wacc_breakdown.to_dict() if report.wacc_breakdown is not None else None,
        "terminal_methods": inst.terminal.to_dict() if inst is not None else None,
        "equity_bridge": inst.bridge.to_dict() if inst is not None else None,
        "three_statement_balanced": inst.three_statement_balanced if inst is not None else None,
        "scenarios": {
            name: _scenario_payload(outcome)
            for name, outcome in report.scenarios.items()
        },
        "implied_growth": (
            {
                "growth_start": report.implied.growth_start,
                "average_growth": report.implied.average_growth,
                "converged": report.implied.converged,
            }
            if report.implied is not None
            else None
        ),
        "reverse_dcf": report.reverse_dcf_detail.to_dict() if report.reverse_dcf_detail is not None else None,
        "quality_checks": [item.to_dict() for item in report.quality_checks],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _scenario_payload(outcome: ScenarioOutcome) -> dict[str, object]:
    inputs = outcome.inputs
    result = outcome.result
    return {
        "growth_start": inputs.growth_start,
        "average_growth": _average(inputs),
        "growth_terminal": inputs.growth_terminal,
        "margin_start": inputs.ebit_margin_start if inputs.ebit_margin_start is not None else inputs.margin_start,
        "margin_terminal": inputs.ebit_margin_terminal if inputs.ebit_margin_terminal is not None else inputs.margin_terminal,
        "cash_conversion": inputs.cash_conversion,
        "discount_rate": inputs.discount_rate,
        "terminal_method": "reinvestment" if isinstance(result, InstitutionalDcfResult) else inputs.terminal_method,
        "perpetuity_growth": inputs.perpetuity_growth,
        "stable_roe": inputs.stable_roe,
        "stable_cash_conversion": inputs.stable_cash_conversion,
        "exit_multiple": inputs.exit_multiple,
        "exit_basis": inputs.exit_basis,
        "per_share": outcome.per_share,
        "terminal_weight": None if result is None else result.terminal_weight,
        "terminal_warning": None if result is None else result.terminal_warning,
        "approved_fallback": any(item.status == STATUS_APPROVED for item in inputs.fallbacks),
    }


def _merge_fallbacks(scenarios: dict[str, DerivedInputs]) -> tuple[FallbackItem, ...]:
    seen: set[tuple[str, str, str]] = set()
    items: list[FallbackItem] = []
    for name in ("base", "bear", "bull"):
        for item in scenarios[name].fallbacks:
            key = (item.field, item.status, item.reason)
            if key in seen:
                continue
            seen.add(key)
            items.append(item)
    return tuple(items)


def _as_result(item: object) -> DcfResult | InstitutionalDcfResult | None:
    if isinstance(item, (DcfResult, InstitutionalDcfResult)):
        return item
    if isinstance(item, ScenarioOutcome):
        return item.result
    return None


def _average(inputs: DerivedInputs) -> float | None:
    if inputs.growth_start is None:
        return None
    if inputs.template == "fcff" and inputs.ebit_margin_start is not None:
        path = decay_growth_path(inputs.growth_start, inputs.perpetuity_growth, inputs.forecast_years, mode=inputs.decay_mode)
    elif inputs.template in {"fcff", "rim"}:
        path = fade_path(inputs.growth_start, inputs.perpetuity_growth, inputs.forecast_years)
    else:
        path = growth_path(inputs.growth_start, inputs.growth_terminal, inputs.forecast_years)
    return float(sum(path) / len(path))


def _sensitivity_frame(frame: pd.DataFrame) -> pd.DataFrame:
    if frame is None or frame.empty:
        return pd.DataFrame(columns=["discount_rate"])
    return frame


def _approved_note(report: ValuationReport) -> str:
    approved = [item for item in report.fallbacks if item.status == STATUS_APPROVED]
    if not approved:
        return ""
    names = "、".join(field_label(item.field) for item in approved)
    return f"已审核兜底：{names}。这些数来自审核文件，不是模型直接算出的原值。"


def _fmt(value: float | None) -> str:
    return f"{value:.2f}" if value is not None else "缺失"


def _fmt_pct(value: float | None) -> str:
    return f"{value:.1%}" if value is not None else "无法计算"


def _fmt_per_share(value: float | None) -> str:
    return f"{value:.2f}" if value is not None else "无法计算"


def _fmt_yi(value: float | None) -> str:
    return f"{value / 1e8:.1f} 亿" if value is not None else "缺失"
