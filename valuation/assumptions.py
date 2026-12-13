"""从该公司财报推导 DCF 假设。宏观预设只留在 ValuationConfig。

公司自身的增速、净利率、现金转换率和稳定期再投资都来自这家公司的报表。
算不出来就记一条待审兜底，审核通过之前不进入每股价值。
行业中位数、10% 净利率、0.9 转换率、固定 10% ROE、−20%–50% 增速夹取、
熊/牛全局倍数，都不再进入主估值。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path

import pandas as pd

from core.provider import FINANCIAL_COMP_TYPES
from valuation.fallbacks import (
    STATUS_PENDING,
    FallbackItem,
    load_approvals,
    resolve_input,
)
from valuation.discount import RATE_CAP, RATE_FLOOR, WaccBreakdown
from valuation.model import (
    FADE_DECAY,
    GROWTH_CAP,
    DcfInputs,
    InstitutionalDcfInputs,
    OperatingInputs,
    RimInputs,
    cap_growth,
    fade_path,
    stub_fraction_from_asof,
)

TEMPLATES = ("fcff", "rim", "fcfe", "net_income")
OPERATING_CASH_RATIO = 0.02

# 退出倍数只留给交叉校验，不进入 Gordon 主估值。
FALLBACK_EXIT_PS = 2.0
FALLBACK_EXIT_PE = 12.0
SCENARIO_MIN_SAMPLES = 3


@dataclass(frozen=True)
class DataGap:
    """报表附注或 Tushare 缺失项的显式记录，禁止编造估算。"""

    item: str
    note_ref: str
    impact: str

    @property
    def label(self) -> str:
        return f"数据缺口：需查{self.note_ref}"

    def to_dict(self) -> dict[str, str]:
        return {
            "item": self.item,
            "note_ref": self.note_ref,
            "impact": self.impact,
            "label": self.label,
        }


@dataclass(frozen=True)
class NormalizationDetail:
    """基准期 EBIT 与有效税率的正常化调整明细。"""

    reported_ebit: float | None
    one_off_gains: float
    one_off_losses: float
    cyclical_adjustment: float
    cyclical_adjusted: bool
    normalized_ebit: float | None
    normalized_ebit_margin: float | None
    effective_tax_rate_3_5y: float | None
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "reported_ebit": self.reported_ebit,
            "one_off_gains": self.one_off_gains,
            "one_off_losses": self.one_off_losses,
            "cyclical_adjustment": self.cyclical_adjustment,
            "cyclical_adjusted": self.cyclical_adjusted,
            "normalized_ebit": self.normalized_ebit,
            "normalized_ebit_margin": self.normalized_ebit_margin,
            "effective_tax_rate_3_5y": self.effective_tax_rate_3_5y,
            "notes": list(self.notes),
        }


@dataclass(frozen=True)
class ValuationConfig:
    forecast_years: int = 7
    risk_free: float = 0.018  # 10 年期国债收益率，可 CLI 覆盖
    risk_free_date: str = "2026-12-13"  # 国债收益率取值日期（CLI 可覆盖）
    equity_risk_premium: float = 0.055  # 中国股权风险溢价，Damodaran 口径
    erp_source: str = "Damodaran Country Risk Premium (China)"
    erp_date: str = "2026-01"
    marginal_tax_rate: float = 0.25  # 边际法定税率（CAS 25%，用于 WACC 税盾与 Hamada Beta）
    inflation_rate: float = 0.02  # 长期通胀率（用于维持性 CapEx ≈ D&A × (1 + 通胀率)）
    nominal_gdp_growth: float = 0.045  # 长期名义 GDP 增速上界（4%–5%）
    default_credit_spread: float = 0.015  # 仅在有息负债 > 0 且缺利息费用时作为显式假设兜底
    terminal_growth: float = 0.025  # 第 N 年收入增速的收敛目标
    perpetuity_growth: float = 0.025  # Gordon 终值的永续增速
    bear_discount_spread: float = 0.015  # 情景设计，不是财报估计
    bull_discount_spread: float = -0.01
    exit_basis: str = "ps"  # 交叉校验用的退出倍数口径
    bear_perpetuity_spread: float = -0.01  # 情景设计，不是财报估计
    bull_perpetuity_spread: float = 0.005
    min_industry_peers: int = 5
    operating_cash_ratio: float = OPERATING_CASH_RATIO
    growth_cap: float = GROWTH_CAP
    fade_decay: float = FADE_DECAY
    mid_year_convention: bool = True  # 年中折现（推荐）
    decay_mode: str = "geometric"  # "geometric"（几何插值）或 "linear"（线性衰减）
    accounting_standard: str = "CAS"  # 报告会计准则（A 股默认 CAS）
    currency: str = "CNY"


@dataclass(frozen=True)
class CompanyFundamentals:
    ts_code: str
    industry: str | None
    comp_type: str | None
    price: float | None
    total_mv: float | None  # 元
    shares: float | None  # 股
    revenue_ttm: float | None
    net_income_ttm: float | None
    ocf_ttm: float | None
    fcf_ttm: float | None
    revenue_cagr_5y: float | None
    margin_ttm: float | None
    margin_mean_5y: float | None
    fcf_conversion: float | None  # 近 5 个盈利年度 (OCF−Capex)/归母净利的中位数，保留负值和大于 1 的值
    name: str | None = None
    equity_reinvestment_rate: float | None = None
    reinvestment_reason: str | None = None
    roe_for_growth: float | None = None
    roe_median: float | None = None
    roe_reason: str | None = None
    revenue_growth_low: float | None = None
    revenue_growth_high: float | None = None
    revenue_growth_samples: int = 0
    margin_low: float | None = None
    margin_high: float | None = None
    margin_samples: int = 0
    noa: float | None = None
    excess_cash: float | None = None
    interest_debt: float | None = None
    minority_interest: float | None = None
    nopat_margin: float | None = None
    sales_to_capital: float | None = None
    book_equity: float | None = None
    revenue_growth_median: float | None = None
    revenue_growth_p25: float | None = None
    revenue_growth_p75: float | None = None
    roe_latest: float | None = None
    # --- 机构级 DCF 新增字段（均有默认值以保持向后兼容） ---
    latest_period_end: str | None = None
    oper_cost_ttm: float | None = None
    gross_margin_ttm: float | None = None
    gross_margin_5y: float | None = None
    sell_exp_ratio: float | None = None
    admin_exp_ratio: float | None = None
    rd_exp_ratio: float | None = None
    tax_surchg_ratio: float | None = None
    oth_income_ratio: float | None = None
    ebit_ttm: float | None = None
    ebit_margin_ttm: float | None = None
    ebit_margin_5y_mean: float | None = None
    ebit_margin_5y_min: float | None = None
    ebit_margin_5y_max: float | None = None
    effective_tax_rate_3_5y: float | None = None
    normalization: NormalizationDetail | None = None
    da_ttm: float | None = None
    da_to_revenue_5y: float | None = None
    fix_assets_latest: float | None = None
    cip_latest: float | None = None
    intan_assets_latest: float | None = None
    use_right_assets_latest: float | None = None
    composite_depr_rate: float | None = None
    intang_amort_ttm: float | None = None
    capex_ttm: float | None = None
    capex_to_revenue_5y: float | None = None
    dso_latest: float | None = None
    dso_5y_min: float | None = None
    dso_5y_median: float | None = None
    dso_5y_max: float | None = None
    dio_latest: float | None = None
    dio_5y_min: float | None = None
    dio_5y_median: float | None = None
    dio_5y_max: float | None = None
    dpo_latest: float | None = None
    dpo_5y_min: float | None = None
    dpo_5y_median: float | None = None
    dpo_5y_max: float | None = None
    other_op_ca_ratio: float | None = None
    other_op_cl_ratio: float | None = None
    nwc_latest: float | None = None
    cash_latest: float | None = None
    trad_asset_latest: float | None = None
    lease_liab_latest: float | None = None
    preferred_perpetual: float | None = None
    estimated_liab: float | None = None
    lt_eqt_invest: float | None = None
    hfs_assets: float | None = None
    int_exp_ttm: float | None = None
    actual_borrowing_rate: float | None = None
    d_to_e_5y_median: float | None = None
    diluted_shares: float | None = None
    diluted_shares_source: str | None = None
    data_gaps: tuple[DataGap, ...] = ()


@dataclass(frozen=True)
class IndustryStats:
    industry: str
    peers: int
    growth_median: float | None
    growth_p25: float | None
    growth_p75: float | None
    margin_median: float | None
    margin_p25: float | None
    margin_p75: float | None
    ps_median: float | None
    ps_p25: float | None
    ps_p75: float | None
    pe_median: float | None
    pe_p25: float | None
    pe_p75: float | None
    ebit_margin_median: float | None = None
    ev_ebitda_median: float | None = None
    ev_ebit_median: float | None = None
    d_to_e_median: float | None = None
    beta_u_median: float | None = None


class EstimatesProvider:
    """分析师一致预期不再进入主估值。接口保留，避免旧调用中断。"""

    def get(self, ts_code: str) -> dict[str, float] | None:
        return None


@dataclass(frozen=True)
class FileEstimatesProvider(EstimatesProvider):
    """从 JSON 文件读取手工填入的一致预期。主估值不使用这些数。"""

    path: str | Path

    def get(self, ts_code: str) -> dict[str, float] | None:
        path = Path(self.path)
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        entry = payload.get(str(ts_code))
        if not isinstance(entry, dict):
            return None
        return {key: float(value) for key, value in entry.items() if isinstance(value, (int, float)) and not isinstance(value, bool)}


@dataclass(frozen=True)
class DerivedInputs:
    """一个情景的输入。关键字段为 None，或仍有待审兜底时，不能当成正式估值。"""

    revenue_base: float | None
    growth_start: float | None
    growth_terminal: float
    margin_start: float | None
    margin_terminal: float | None
    cash_conversion: float | None
    forecast_years: int
    discount_rate: float
    exit_multiple: float
    exit_basis: str
    shares: float | None
    terminal_method: str
    perpetuity_growth: float
    stable_roe: float | None
    stable_cash_conversion: float | None
    fallbacks: tuple[FallbackItem, ...] = ()
    template: str = "fcff"
    noa: float | None = None
    sales_to_capital: float | None = None
    excess_cash: float | None = None
    interest_debt: float | None = None
    minority_interest: float | None = None
    book_equity: float | None = None
    roe_start: float | None = None
    roe_terminal: float | None = None
    # --- 机构级 FCFF-WACC 扩展字段 ---
    ebit_margin_start: float | None = None
    ebit_margin_terminal: float | None = None
    effective_tax_rate: float | None = None
    gross_margin_start: float | None = None
    gross_margin_terminal: float | None = None
    sell_exp_ratio: float = 0.0
    admin_exp_ratio: float = 0.0
    rd_exp_ratio: float = 0.0
    tax_surchg_ratio: float = 0.0
    oth_income_ratio: float = 0.0
    fix_assets_base: float | None = None
    composite_depr_rate: float | None = None
    intang_amort_base: float = 0.0
    da_to_revenue_ratio: float = 0.04
    inflation_rate: float = 0.02
    dso: float | None = None
    dio: float | None = None
    dpo: float | None = None
    other_op_ca_ratio: float = 0.0
    other_op_cl_ratio: float = 0.0
    nwc_base: float = 0.0
    steady_roic: float | None = None
    peer_ev_ebitda: float | None = None
    peer_ev_ebit: float | None = None
    nominal_gdp_growth: float = 0.045
    mid_year_convention: bool = True
    stub_fraction: float = 1.0
    decay_mode: str = "geometric"
    cash: float = 0.0
    trad_asset: float = 0.0
    preferred_perpetual: float = 0.0
    estimated_liab: float = 0.0
    non_operating_assets: float = 0.0
    diluted_shares: float | None = None
    ocf_base: float | None = None
    capex_base: float | None = None
    wacc_breakdown: WaccBreakdown | None = None

    @property
    def pending(self) -> tuple[FallbackItem, ...]:
        return tuple(item for item in self.fallbacks if item.status == STATUS_PENDING)

    @property
    def complete(self) -> bool:
        if self.pending:
            return False
        if self.template == "rim":
            required = (self.book_equity, self.roe_start, self.roe_terminal, self.growth_start, self.shares)
        elif self.template == "fcff":
            required = (
                self.revenue_base,
                self.growth_start,
                self.margin_start,
                self.margin_terminal,
                self.sales_to_capital,
                self.noa,
                self.excess_cash,
                self.interest_debt,
                self.minority_interest,
                self.shares,
            )
        else:
            required = (
                self.revenue_base,
                self.growth_start,
                self.margin_start,
                self.margin_terminal,
                self.cash_conversion,
                self.shares,
                self.stable_cash_conversion,
            )
        if any(value is None for value in required):
            return False
        if self.template == "fcff" and (self.noa <= 0 or self.sales_to_capital <= 0 or self.revenue_base <= 0):
            return False
        if self.template == "rim" and (self.book_equity <= 0 or self.roe_start <= 0 or self.roe_terminal <= 0):
            return False
        if self.revenue_base <= 0 or self.shares <= 0 or self.discount_rate <= 0:
            return False
        if self.discount_rate <= self.perpetuity_growth:
            return False
        return True

    def to_operating(self) -> OperatingInputs | None:
        if self.template != "fcff" or not self.complete:
            return None
        return OperatingInputs(
            revenue_base=float(self.revenue_base),
            noa_base=float(self.noa),
            sales_to_capital=float(self.sales_to_capital),
            margin_start=float(self.margin_start),
            margin_terminal=float(self.margin_terminal),
            growth_start=float(self.growth_start),
            perpetuity_growth=float(self.perpetuity_growth),
            forecast_years=int(self.forecast_years),
            discount_rate=float(self.discount_rate),
            excess_cash=float(self.excess_cash),
            interest_debt=float(self.interest_debt),
            minority_interest=float(self.minority_interest),
            shares=float(self.shares),
        )

    def to_institutional(self) -> InstitutionalDcfInputs | None:
        """构造机构级 FCFF-WACC 引擎输入；若缺少 EBIT 率或有效税率则返回 None。"""
        if self.template != "fcff" or not self.complete:
            return None
        if (
            self.ebit_margin_start is None
            or self.ebit_margin_terminal is None
            or self.effective_tax_rate is None
        ):
            return None
        shares = float(self.diluted_shares) if self.diluted_shares and self.diluted_shares > 0 else float(self.shares)
        return InstitutionalDcfInputs(
            revenue_base=float(self.revenue_base),
            growth_start=float(self.growth_start),
            perpetuity_growth=float(self.perpetuity_growth),
            forecast_years=int(self.forecast_years),
            wacc=float(self.discount_rate),
            effective_tax_rate=float(self.effective_tax_rate),
            ebit_margin_start=float(self.ebit_margin_start),
            ebit_margin_terminal=float(self.ebit_margin_terminal),
            gross_margin_start=self.gross_margin_start,
            gross_margin_terminal=self.gross_margin_terminal,
            sell_exp_ratio=float(self.sell_exp_ratio),
            admin_exp_ratio=float(self.admin_exp_ratio),
            rd_exp_ratio=float(self.rd_exp_ratio),
            tax_surchg_ratio=float(self.tax_surchg_ratio),
            oth_income_ratio=float(self.oth_income_ratio),
            fix_assets_base=self.fix_assets_base,
            composite_depr_rate=self.composite_depr_rate,
            intang_amort_base=float(self.intang_amort_base),
            da_to_revenue_ratio=float(self.da_to_revenue_ratio),
            inflation_rate=float(self.inflation_rate),
            sales_to_capital=float(self.sales_to_capital),
            dso=self.dso,
            dio=self.dio,
            dpo=self.dpo,
            other_op_ca_ratio=float(self.other_op_ca_ratio),
            other_op_cl_ratio=float(self.other_op_cl_ratio),
            nwc_base=float(self.nwc_base),
            steady_roic=self.steady_roic,
            peer_ev_ebitda=self.peer_ev_ebitda,
            peer_ev_ebit=self.peer_ev_ebit,
            nominal_gdp_growth=float(self.nominal_gdp_growth),
            mid_year_convention=bool(self.mid_year_convention),
            stub_fraction=float(self.stub_fraction),
            decay_mode=str(self.decay_mode),
            interest_debt=float(self.interest_debt),
            cash=float(self.cash),
            trad_asset=float(self.trad_asset),
            minority_interest=float(self.minority_interest),
            preferred_perpetual=float(self.preferred_perpetual),
            estimated_liab=float(self.estimated_liab),
            non_operating_assets=float(self.non_operating_assets),
            diluted_shares=shares,
            ocf_base=self.ocf_base,
            capex_base=self.capex_base,
            book_equity_base=self.book_equity,
        )

    def to_rim(self) -> RimInputs | None:
        if self.template != "rim" or not self.complete:
            return None
        return RimInputs(
            book_equity=float(self.book_equity),
            roe_start=float(self.roe_start),
            roe_terminal=float(self.roe_terminal),
            growth_start=float(self.growth_start),
            perpetuity_growth=float(self.perpetuity_growth),
            forecast_years=int(self.forecast_years),
            discount_rate=float(self.discount_rate),
            shares=float(self.shares),
        )

    def to_dcf(self) -> DcfInputs | None:
        if self.template in {"fcff", "rim"} or not self.complete:
            return None
        return DcfInputs(
            revenue_base=float(self.revenue_base),
            growth_start=float(self.growth_start),
            growth_terminal=float(self.growth_terminal),
            margin_start=float(self.margin_start),
            margin_terminal=float(self.margin_terminal),
            cash_conversion=float(self.cash_conversion),
            forecast_years=int(self.forecast_years),
            discount_rate=float(self.discount_rate),
            exit_multiple=float(self.exit_multiple),
            exit_basis=self.exit_basis,
            shares=float(self.shares),
            terminal_method=self.terminal_method,
            perpetuity_growth=float(self.perpetuity_growth),
            stable_roe=float(self.stable_roe) if self.stable_roe is not None else 0.0,
            stable_cash_conversion=float(self.stable_cash_conversion),
        )


def select_template(fundamentals: CompanyFundamentals) -> str:
    """金融业用剩余收益。其余用企业自由现金流，再桥接到归母股权。"""
    if fundamentals.comp_type in FINANCIAL_COMP_TYPES:
        return "rim"
    return "fcff"


def competitive_margin(discount_rate: float, sales_to_capital: float | None) -> float | None:
    """终值净经营利润率使增量资本回报率等于折现率，且不超过 100%。"""
    if sales_to_capital is None or sales_to_capital <= 0 or discount_rate <= 0:
        return None
    return min(1.0, float(discount_rate) / float(sales_to_capital))


def clamp_discount(rate: float) -> float:
    """熊市和牛市的点差加减之后，再统一夹回 6%–15%。"""
    return min(RATE_CAP, max(RATE_FLOOR, float(rate)))


def cagr(first: float, last: float, years: float) -> float | None:
    if first is None or last is None or first <= 0 or last <= 0 or years <= 0:
        return None
    return float((last / first) ** (1.0 / years) - 1.0)


def equity_reinvestment_rate(
    net_income: float | None,
    net_capex: float | None,
    delta_nwc: float | None,
    net_debt_issued: float | None,
) -> float | None:
    """股权再投资率 =（净资本开支 + 运营资本变动 − 净债务发行）/ 归母净利。

    归母净利非正，或三项里缺任何一项，返回 None。不拿别的口径顶上。
    """
    if net_income is None or net_capex is None or delta_nwc is None or net_debt_issued is None:
        return None
    if net_income <= 0:
        return None
    return (float(net_capex) + float(delta_nwc) - float(net_debt_issued)) / float(net_income)


def fundamental_growth(reinvestment_rate: float | None, roe: float | None) -> float | None:
    """Damodaran：预期增速 = 股权再投资率 × ROE。缺一不可。"""
    if reinvestment_rate is None or roe is None:
        return None
    return float(reinvestment_rate) * float(roe)


def stable_cash_conversion(perpetuity_growth: float, stable_roe: float | None) -> float | None:
    """稳定期再投资率 = 永续增速 / ROE_stable，现金转换 = 1 − 再投资率，再夹到 [0, 1]。

    ROE_stable 缺失或非正时返回 None，不再按 1 计。
    """
    if stable_roe is None or stable_roe <= 0:
        return None
    reinvestment = perpetuity_growth / stable_roe
    return min(1.0, max(0.0, 1.0 - reinvestment))


def derive_base_inputs(
    fundamentals: CompanyFundamentals,
    industry: IndustryStats | None,
    discount_rate: float,
    config: ValuationConfig,
    estimates: dict[str, float] | None = None,
    approvals_path: str | Path | None = None,
    *,
    wacc_breakdown: WaccBreakdown | None = None,
    asof: pd.Timestamp | None = None,
) -> DerivedInputs:
    """基准情景。estimates 不进入主估值。approvals_path 缺省读仓库里的审核文件。"""
    del estimates  # 分析师预期不是该公司财报，不混进主路径
    approvals = load_approvals(approvals_path)
    template = select_template(fundamentals)
    code = fundamentals.ts_code
    items: list[FallbackItem] = []
    # 机构级 FCFF 路径若传入 WACC 推导，直接使用未强行夹取的 WACC；否则沿用原夹取逻辑保持向后兼容
    rate = float(wacc_breakdown.wacc) if (template == "fcff" and wacc_breakdown is not None) else clamp_discount(discount_rate)
    perpetuity = _capped_growth(min(config.perpetuity_growth, config.nominal_gdp_growth), rate)

    shares, shares_item = resolve_input(
        "shares",
        fundamentals.shares,
        reason="总股本无法从总市值和现价算出。",
        proposed=None,
        ts_code=code,
        approvals=approvals,
    )
    _keep(items, shares_item)
    growth, growth_item = resolve_input(
        "growth_start",
        cap_growth(_scenario_growth(fundamentals, "median"), config.growth_cap),
        reason=_growth_reason(fundamentals),
        proposed=fundamentals.revenue_cagr_5y,
        ts_code=code,
        approvals=approvals,
    )
    _keep(items, growth_item)

    if template == "rim":
        return _derive_rim(fundamentals, industry, config, approvals, items, shares, growth, rate, perpetuity)

    revenue, revenue_item = resolve_input(
        "revenue_base",
        fundamentals.revenue_ttm,
        reason="TTM 收入无法计算。没有另一条收入口径可以代替。",
        proposed=None,
        ts_code=code,
        approvals=approvals,
    )
    _keep(items, revenue_item)
    margin_start, margin_item = resolve_input(
        "margin_start",
        fundamentals.nopat_margin,
        reason="税后经营利润率无法计算。不用归母净利率代替，也不用 25% 的税率顶上。",
        proposed=None,
        ts_code=code,
        approvals=approvals,
    )
    _keep(items, margin_item)
    noa, noa_item = resolve_input(
        "noa",
        fundamentals.noa,
        reason="净经营资产无法计算。缺归母净资产、超额现金或有息负债时不编造。",
        proposed=None,
        ts_code=code,
        approvals=approvals,
    )
    _keep(items, noa_item)
    sales, sales_item = resolve_input(
        "sales_to_capital",
        fundamentals.sales_to_capital,
        reason="近五年凑不出收入 / 净经营资产，销售资本比无法计算。",
        proposed=None,
        ts_code=code,
        approvals=approvals,
    )
    _keep(items, sales_item)
    excess, excess_item = resolve_input(
        "excess_cash",
        fundamentals.excess_cash,
        reason="超额现金无法计算。货币资金和收入缺一项就不把空值写成 0。",
        proposed=None,
        ts_code=code,
        approvals=approvals,
    )
    _keep(items, excess_item)
    debt, debt_item = resolve_input(
        "interest_debt",
        fundamentals.interest_debt,
        reason="有息负债无法从资产负债表确认。",
        proposed=None,
        ts_code=code,
        approvals=approvals,
    )
    _keep(items, debt_item)
    minority, minority_item = resolve_input(
        "minority_interest",
        fundamentals.minority_interest,
        reason="少数股东权益无法确认。",
        proposed=None,
        ts_code=code,
        approvals=approvals,
    )
    _keep(items, minority_item)
    margin_terminal = competitive_margin(rate, sales)
    if margin_terminal is None and sales is not None:
        _keep(
            items,
            FallbackItem(field="margin_terminal", reason="折现率或销售资本比不足，终值经营利润率无法计算。", proposed=None),
        )

    # --- 机构级 FCFF-WACC 扩展假设 ---
    eff_tax = fundamentals.effective_tax_rate_3_5y
    norm = fundamentals.normalization
    ebit_m_start = (
        norm.normalized_ebit_margin
        if (norm is not None and norm.normalized_ebit_margin is not None)
        else fundamentals.ebit_margin_ttm
    )
    if ebit_m_start is None and margin_start is not None and eff_tax is not None and eff_tax < 1.0:
        ebit_m_start = margin_start / (1.0 - eff_tax)

    ebit_m_terminal = _institutional_terminal_ebit_margin(
        ebit_m_start,
        fundamentals.ebit_margin_5y_mean,
        fundamentals.ebit_margin_5y_min,
        fundamentals.ebit_margin_5y_max,
        industry.ebit_margin_median if industry is not None else None,
    )

    steady_roic = None
    if ebit_m_terminal is not None and eff_tax is not None and sales is not None and sales > 0:
        steady_roic = ebit_m_terminal * (1.0 - eff_tax) * sales

    cash_val = float(fundamentals.cash_latest) if fundamentals.cash_latest is not None else float(excess or 0.0)
    trad_val = float(fundamentals.trad_asset_latest or 0.0)
    non_op_val = float(fundamentals.lt_eqt_invest or 0.0) + float(fundamentals.hfs_assets or 0.0)
    stub = stub_fraction_from_asof(asof) if asof is not None else 1.0
    da_ratio = (
        float(fundamentals.da_to_revenue_5y)
        if fundamentals.da_to_revenue_5y is not None and fundamentals.da_to_revenue_5y >= 0
        else (
            float(fundamentals.da_ttm / revenue)
            if fundamentals.da_ttm is not None and revenue is not None and revenue > 0
            else 0.04
        )
    )

    return DerivedInputs(
        revenue_base=revenue,
        growth_start=growth,
        growth_terminal=perpetuity,
        margin_start=margin_start,
        margin_terminal=margin_terminal,
        cash_conversion=None,
        forecast_years=config.forecast_years,
        discount_rate=rate,
        exit_multiple=_exit_multiple(industry, config.exit_basis),
        exit_basis=config.exit_basis,
        shares=shares,
        terminal_method="gordon",
        perpetuity_growth=perpetuity,
        stable_roe=fundamentals.roe_median,
        stable_cash_conversion=None,
        fallbacks=tuple(items),
        template=template,
        noa=noa,
        sales_to_capital=sales,
        excess_cash=excess,
        interest_debt=debt,
        minority_interest=minority,
        book_equity=fundamentals.book_equity,
        ebit_margin_start=ebit_m_start,
        ebit_margin_terminal=ebit_m_terminal,
        effective_tax_rate=eff_tax,
        gross_margin_start=fundamentals.gross_margin_ttm if fundamentals.gross_margin_ttm is not None else fundamentals.gross_margin_5y,
        gross_margin_terminal=fundamentals.gross_margin_5y if fundamentals.gross_margin_5y is not None else fundamentals.gross_margin_ttm,
        sell_exp_ratio=float(fundamentals.sell_exp_ratio or 0.0),
        admin_exp_ratio=float(fundamentals.admin_exp_ratio or 0.0),
        rd_exp_ratio=float(fundamentals.rd_exp_ratio or 0.0),
        tax_surchg_ratio=float(fundamentals.tax_surchg_ratio or 0.0),
        oth_income_ratio=float(fundamentals.oth_income_ratio or 0.0),
        fix_assets_base=fundamentals.fix_assets_latest,
        composite_depr_rate=fundamentals.composite_depr_rate,
        intang_amort_base=float(fundamentals.intang_amort_ttm or 0.0),
        da_to_revenue_ratio=da_ratio,
        inflation_rate=config.inflation_rate,
        dso=fundamentals.dso_5y_median,
        dio=fundamentals.dio_5y_median,
        dpo=fundamentals.dpo_5y_median,
        other_op_ca_ratio=float(fundamentals.other_op_ca_ratio or 0.0),
        other_op_cl_ratio=float(fundamentals.other_op_cl_ratio or 0.0),
        nwc_base=float(fundamentals.nwc_latest or 0.0),
        steady_roic=steady_roic,
        peer_ev_ebitda=industry.ev_ebitda_median if industry is not None else None,
        peer_ev_ebit=industry.ev_ebit_median if industry is not None else None,
        nominal_gdp_growth=config.nominal_gdp_growth,
        mid_year_convention=config.mid_year_convention,
        stub_fraction=stub,
        decay_mode=config.decay_mode,
        cash=cash_val,
        trad_asset=trad_val,
        preferred_perpetual=float(fundamentals.preferred_perpetual or 0.0),
        estimated_liab=float(fundamentals.estimated_liab or 0.0),
        non_operating_assets=non_op_val,
        diluted_shares=fundamentals.diluted_shares if fundamentals.diluted_shares is not None else shares,
        ocf_base=fundamentals.ocf_ttm,
        capex_base=fundamentals.capex_ttm,
        wacc_breakdown=wacc_breakdown,
    )


def _institutional_terminal_ebit_margin(
    ebit_m_start: float | None,
    hist_mean: float | None,
    hist_min: float | None,
    hist_max: float | None,
    peer_median: float | None,
) -> float | None:
    """终值 EBIT 率校验：优先落在「历史 5 年区间」与「同业中位数」的交集内。"""
    if ebit_m_start is None:
        return None
    anchor = hist_mean if hist_mean is not None else ebit_m_start
    if peer_median is not None:
        candidate = 0.5 * anchor + 0.5 * peer_median
    else:
        candidate = anchor
    if hist_min is not None and hist_max is not None:
        candidate = min(hist_max, max(hist_min, candidate))
    return float(candidate)


def derive_scenarios(
    base: DerivedInputs,
    fundamentals: CompanyFundamentals,
    config: ValuationConfig,
    industry: IndustryStats | None = None,
) -> dict[str, DerivedInputs]:
    """内部一致三情景：Bear 同步下调增速与 EBIT 率（经营去杠杆）并上调 WACC；Bull 同步改善。"""
    bear_discount = (
        base.discount_rate + config.bear_discount_spread
        if base.wacc_breakdown is not None
        else clamp_discount(base.discount_rate + config.bear_discount_spread)
    )
    bull_discount = (
        max(0.04, base.discount_rate + config.bull_discount_spread)
        if base.wacc_breakdown is not None
        else clamp_discount(base.discount_rate + config.bull_discount_spread)
    )
    bear = _scenario(
        base,
        fundamentals,
        config,
        industry,
        growth=cap_growth(_scenario_growth(fundamentals, "p25"), config.growth_cap),
        growth_samples=fundamentals.revenue_growth_samples,
        growth_field="bear_growth_start",
        discount=bear_discount,
        perpetuity_target=max(0.0, config.perpetuity_growth + config.bear_perpetuity_spread),
        exit_quantile="p25",
        margin_shift=-0.02,
    )
    bull = _scenario(
        base,
        fundamentals,
        config,
        industry,
        growth=cap_growth(_scenario_growth(fundamentals, "p75"), config.growth_cap),
        growth_samples=fundamentals.revenue_growth_samples,
        growth_field="bull_growth_start",
        discount=bull_discount,
        perpetuity_target=min(config.nominal_gdp_growth, config.perpetuity_growth + config.bull_perpetuity_spread),
        exit_quantile="p75",
        margin_shift=0.015,
    )
    return {"bear": bear, "base": base, "bull": bull}


def _derive_rim(fundamentals, industry, config, approvals, items, shares, growth, rate, perpetuity):
    code = fundamentals.ts_code
    book, book_item = resolve_input(
        "book_equity",
        fundamentals.book_equity,
        reason=fundamentals.roe_reason or "归属母公司股东权益无法计算，剩余收益没有锚。",
        proposed=None,
        ts_code=code,
        approvals=approvals,
    )
    _keep(items, book_item)
    roe_start, start_item = resolve_input(
        "roe_start",
        fundamentals.roe_latest,
        reason=fundamentals.roe_reason or "最近年度 ROE 无法计算。",
        proposed=None,
        ts_code=code,
        approvals=approvals,
    )
    _keep(items, start_item)
    roe_terminal, terminal_item = resolve_input(
        "roe_terminal",
        fundamentals.roe_median if fundamentals.roe_median is not None and fundamentals.roe_median > 0 else None,
        reason=_stable_reason(fundamentals),
        proposed=None,
        ts_code=code,
        approvals=approvals,
    )
    _keep(items, terminal_item)
    return DerivedInputs(
        revenue_base=fundamentals.revenue_ttm,
        growth_start=growth,
        growth_terminal=perpetuity,
        margin_start=roe_start,
        margin_terminal=roe_terminal,
        cash_conversion=None,
        forecast_years=config.forecast_years,
        discount_rate=rate,
        exit_multiple=_exit_multiple(industry, "pe"),
        exit_basis="pe",
        shares=shares,
        terminal_method="gordon",
        perpetuity_growth=perpetuity,
        stable_roe=roe_terminal,
        stable_cash_conversion=None,
        fallbacks=tuple(items),
        template="rim",
        book_equity=book,
        roe_start=roe_start,
        roe_terminal=roe_terminal,
    )


def _scenario_growth(fundamentals: CompanyFundamentals, which: str) -> float | None:
    if fundamentals.revenue_growth_samples < SCENARIO_MIN_SAMPLES:
        return None
    if which == "p25":
        return fundamentals.revenue_growth_p25 if fundamentals.revenue_growth_p25 is not None else fundamentals.revenue_growth_low
    if which == "p75":
        return fundamentals.revenue_growth_p75 if fundamentals.revenue_growth_p75 is not None else fundamentals.revenue_growth_high
    return fundamentals.revenue_growth_median


def _scenario(
    base: DerivedInputs,
    fundamentals: CompanyFundamentals,
    config: ValuationConfig,
    industry: IndustryStats | None,
    *,
    growth: float | None,
    growth_samples: int,
    growth_field: str,
    discount: float,
    perpetuity_target: float,
    exit_quantile: str,
    margin_shift: float = 0.0,
) -> DerivedInputs:
    fallbacks = [item for item in base.fallbacks if item.field != "growth_start"]
    growth_start = growth if growth_samples >= SCENARIO_MIN_SAMPLES and growth is not None else None
    if growth_start is None:
        fallbacks.append(
            FallbackItem(
                field=growth_field,
                reason=(
                    f"本公司历史年度收入增速只有 {growth_samples} 个样本，少于 {SCENARIO_MIN_SAMPLES} 个，"
                    "熊/牛增速无法计算。不再用单年最高或最低增速。"
                ),
                proposed=None,
            )
        )
    perpetuity = min(perpetuity_target, discount - 0.01)
    margin_terminal = competitive_margin(discount, base.sales_to_capital) if base.template == "fcff" else base.margin_terminal

    ebit_start = base.ebit_margin_start
    ebit_term = base.ebit_margin_terminal
    steady_roic = base.steady_roic
    if base.template == "fcff" and ebit_start is not None and ebit_term is not None:
        # 内部一致性纪律：Bear 增速下行时 EBIT 率同步压缩（固定成本摊薄消失）；Bull 适度改善
        ebit_start = max(0.01, ebit_start + margin_shift * 0.5)
        ebit_term = max(0.01, ebit_term + margin_shift)
        if margin_shift > 0 and fundamentals.ebit_margin_5y_max is not None:
            ebit_term = min(ebit_term, max(base.ebit_margin_terminal, fundamentals.ebit_margin_5y_max))
        if base.effective_tax_rate is not None and base.sales_to_capital is not None and base.sales_to_capital > 0:
            steady_roic = ebit_term * (1.0 - base.effective_tax_rate) * base.sales_to_capital

    return replace(
        base,
        growth_start=growth_start,
        growth_terminal=perpetuity,
        margin_terminal=margin_terminal,
        ebit_margin_start=ebit_start,
        ebit_margin_terminal=ebit_term,
        steady_roic=steady_roic,
        discount_rate=discount,
        perpetuity_growth=perpetuity,
        exit_multiple=_exit_multiple(industry, base.exit_basis, quantile=exit_quantile),
        fallbacks=tuple(fallbacks),
    )


def _resolve_conversion(fundamentals, template: str, approvals):
    if template == "net_income":
        return 1.0, None
    historical = fundamentals.fcf_conversion
    if historical is None:
        return resolve_input(
            "cash_conversion",
            None,
            reason="近 5 个盈利年度凑不出 (经营现金流−资本开支)/归母净利，高成长期现金转换率无法计算。不用 0.9，也不再夹到 0.5–1.2。",
            proposed=None,
            ts_code=fundamentals.ts_code,
            approvals=approvals,
        )
    if historical < 0:
        return resolve_input(
            "cash_conversion",
            historical,
            reason=(
                f"近 5 个盈利年度 (经营现金流−资本开支)/归母净利 的中位数为 {historical:.1%}。"
                "这个负值按财报保留，不再夹到 50%。"
                "若不愿把现金流出外推到预测期，可在审核文件里把 cash_conversion 批准为 1.0 或 0；"
                "若接受外推，把批准值写成这个中位数。"
                "1.0 和 0 不是财报里的另一条口径，建议兜底留空。审核通过前，负值也不进入估值。"
            ),
            proposed=None,
            ts_code=fundamentals.ts_code,
            approvals=approvals,
            block_computed=True,
        )
    return resolve_input(
        "cash_conversion",
        historical,
        reason="",
        proposed=None,
        ts_code=fundamentals.ts_code,
        approvals=approvals,
    )


def _resolve_stable(fundamentals, perpetuity: float, approvals):
    median = fundamentals.roe_median
    if median is not None and median > 0:
        return median, stable_cash_conversion(perpetuity, median), None
    reason = _stable_reason(fundamentals)
    approved_roe = resolve_input(
        "stable_roe",
        None,
        reason=reason,
        proposed=None,
        ts_code=fundamentals.ts_code,
        approvals=approvals,
        block_computed=True,
    )
    if approved_roe[0] is not None and approved_roe[0] > 0:
        roe = approved_roe[0]
        return roe, stable_cash_conversion(perpetuity, roe), approved_roe[1]
    approved_conv = resolve_input(
        "stable_cash_conversion",
        None,
        reason=reason,
        proposed=None,
        ts_code=fundamentals.ts_code,
        approvals=approvals,
    )
    # computed 记在最终待审条目上，这里不把非正的历史中位数当成已经可用的转换率。
    if approved_conv[0] is not None:
        return None, approved_conv[0], approved_conv[1]
    return None, None, FallbackItem(
        field="stable_cash_conversion",
        reason=reason,
        proposed=None,
        computed=median,
    )


def _stable_reason(fundamentals: CompanyFundamentals) -> str:
    median = fundamentals.roe_median
    if median is None:
        detail = fundamentals.roe_reason or "历史 ROE 无法计算。没有编造股东权益，也不再用固定的 10%。"
    else:
        detail = f"历史 ROE 中位数为 {median:.1%}，不是正数，稳定期再投资率 = 永续增速 / ROE 没有定义。"
    return detail + "稳定期现金转换率无法计算。建议兜底留空。"


def _growth_reason(fundamentals: CompanyFundamentals) -> str:
    if fundamentals.revenue_growth_samples >= SCENARIO_MIN_SAMPLES and _scenario_growth(fundamentals, "median") is not None:
        return ""
    parts = [
        f"近五年年度收入增速只有 {fundamentals.revenue_growth_samples} 个样本，少于 {SCENARIO_MIN_SAMPLES} 个。",
        "起始增速用中位数，不用单年极值，也不用股权再投资率去代替收入增速。",
    ]
    if fundamentals.revenue_cagr_5y is None:
        parts.append("本公司收入复合增速也算不出，建议兜底留空。")
    else:
        parts.append("建议兜底改用本公司收入复合增速，审核通过前不进入估值。")
    return "".join(parts)


def _terminal_margin(margin_ttm: float | None, margin_mean_5y: float | None) -> float | None:
    """终值净利率不超过当前：min(TTM 净利率, 近 5 年合计净利率)。不再向行业中位数靠拢。"""
    if margin_ttm is None or margin_mean_5y is None:
        return None
    return min(float(margin_ttm), float(margin_mean_5y))


def _terminal_margin_reason(fundamentals: CompanyFundamentals) -> str:
    if fundamentals.margin_ttm is None and fundamentals.margin_mean_5y is None:
        return "TTM 净利率和近 5 年合计净利率都无法计算，终值净利率无法计算。不用 10%，也不用行业中位数。"
    if fundamentals.margin_mean_5y is None:
        return "近 5 年合计净利率无法计算，终值净利率无法计算。不再向行业中位数靠拢。"
    return "TTM 净利率无法计算，终值净利率无法计算。不用 10%，也不用行业中位数。"


def _terminal_margin_proposal(fundamentals: CompanyFundamentals) -> float | None:
    if fundamentals.margin_mean_5y is None:
        return fundamentals.margin_ttm
    if fundamentals.margin_ttm is None:
        return fundamentals.margin_mean_5y
    return None


def _capped_growth(target: float, discount_rate: float) -> float:
    """长期增速必须低于折现率 1 个百分点。"""
    return min(float(target), float(discount_rate) - 0.01)


def _exit_multiple(industry: IndustryStats | None, basis: str, quantile: str = "median") -> float:
    name = f"{'ps' if basis == 'ps' else 'pe'}_{quantile}"
    value = _industry(industry, name)
    if value is None or value <= 0:
        value = _industry(industry, f"{'ps' if basis == 'ps' else 'pe'}_median")
    if value is None or value <= 0:
        return FALLBACK_EXIT_PS if basis == "ps" else FALLBACK_EXIT_PE
    return float(value)


def _industry(industry: IndustryStats | None, field: str) -> float | None:
    if industry is None:
        return None
    value = getattr(industry, field, None)
    if value is None or pd.isna(value):
        return None
    return float(value)


def _keep(items: list[FallbackItem], item: FallbackItem | None) -> None:
    if item is not None:
        items.append(item)
