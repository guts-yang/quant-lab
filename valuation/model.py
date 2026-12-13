"""折现估值引擎。纯函数，不访问网络。

当前主路径：
- 非金融股用销售资本比内生再投资的企业自由现金流，并用剩余经营收益做恒等校验。
- 银行、保险、证券用账面净资产锚定的剩余收益。

`dcf_value` 仍保留旧的「收入 × 净利率 × 固定现金转换率」公式，只给重构前的快照和直接调用。
新估值不要再走这条路径。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

import pandas as pd

EXIT_BASES = ("ps", "pe")
TERMINAL_METHODS = ("multiple", "gordon")

# 反向 DCF 二分法求解的增速边界。收紧到 [-0.5, 1.0]：超出即标「未收敛」，
# 不再报 140% 这种无意义的隐含增速。
REVERSE_GROWTH_FLOOR = -0.5
REVERSE_GROWTH_CAP = 1.0
FADE_DECAY = 0.62  # 每年保留 62%，对应约 38% 的回归速度
GROWTH_CAP = 0.30
IDENTITY_TOLERANCE = 1e-6


@dataclass(frozen=True)
class DcfInputs:
    revenue_base: float  # TTM 收入，元
    growth_start: float  # 第 1 年收入增速
    growth_terminal: float  # 第 N 年收入增速（线性收敛目标）
    margin_start: float  # 当前净利率
    margin_terminal: float  # 第 N 年净利率
    cash_conversion: float  # 高成长期 FCFE / 净利润
    forecast_years: int  # 预测年数 N
    discount_rate: float  # 股权成本
    exit_multiple: float  # 退出倍数（仅 multiple 法或交叉校验用）
    exit_basis: str  # "ps"（收入倍数）或 "pe"（利润倍数）
    shares: float  # 总股本，股
    terminal_method: str = "gordon"  # "gordon"（默认）或 "multiple"
    perpetuity_growth: float = 0.025  # gordon 法的永续增速
    stable_roe: float = 0.10  # 仅供直接调用引擎时的缺省。假设层必须改写为该公司历史 ROE
    stable_cash_conversion: float | None = None  # 稳定期 FCFE/NI；缺省按 1 - g/ROE 推导


@dataclass(frozen=True)
class DcfResult:
    inputs: DcfInputs
    projection: pd.DataFrame
    terminal_value: float
    pv_terminal: float
    pv_explicit: float
    equity_value: float
    per_share: float
    terminal_weight: float  # 终值现值占股权价值的比例
    terminal_warning: str | None = None  # 终值占比过高或稳定期不可持续时的提示


@dataclass(frozen=True)
class ImpliedGrowth:
    growth_start: float  # 反解出的第 1 年增速
    average_growth: float  # 对应的预测期平均增速
    per_share: float  # 用该增速复算的每股价值，应约等于市价
    converged: bool  # 二分法是否在边界内收敛


@dataclass(frozen=True)
class OperatingInputs:
    """非金融股：收入和销售资本比决定净经营资产，自由现金流是 NOPAT 减再投资。"""

    revenue_base: float
    noa_base: float
    sales_to_capital: float
    margin_start: float
    margin_terminal: float
    growth_start: float
    perpetuity_growth: float
    forecast_years: int
    discount_rate: float
    excess_cash: float
    interest_debt: float
    minority_interest: float
    shares: float


@dataclass(frozen=True)
class RimInputs:
    """金融股：价值锚定归母净资产，超额收益按 ROE 与股权成本的差额折现。"""

    book_equity: float
    roe_start: float
    roe_terminal: float
    growth_start: float
    perpetuity_growth: float
    forecast_years: int
    discount_rate: float
    shares: float


def fade_path(start: float, terminal: float, years: int, decay: float = FADE_DECAY) -> list[float]:
    """第 1 年等于起点，之后按 decay 向终值指数衰减。"""
    if years < 1:
        raise ValueError("forecast_years 至少为 1")
    return [float(terminal + (start - terminal) * (decay ** (step))) for step in range(years)]


def cap_growth(growth: float | None, cap: float = GROWTH_CAP) -> float | None:
    """单年极值不能直接当起始增速。只限制上沿，不把负增速改成 0。"""
    if growth is None:
        return None
    return min(float(cap), float(growth))


def growth_path(growth_start: float, growth_terminal: float, years: int) -> list[float]:
    """第 1 年等于 growth_start，第 N 年等于 growth_terminal，中间线性过渡。"""
    if years < 1:
        raise ValueError("forecast_years 至少为 1")
    if years == 1:
        return [float(growth_start)]
    step = (growth_terminal - growth_start) / (years - 1)
    return [float(growth_start + step * i) for i in range(years)]


def margin_path(margin_start: float, margin_terminal: float, years: int) -> list[float]:
    """从当前净利率线性衰减/爬升到终值净利率，第 1 年等于起点，第 N 年等于终值。"""
    if years < 1:
        raise ValueError("forecast_years 至少为 1")
    if years == 1:
        return [float(margin_start)]
    step = (margin_terminal - margin_start) / (years - 1)
    return [float(margin_start + step * t) for t in range(years)]


def average_growth(inputs: DcfInputs) -> float:
    """预测期平均增速，对应 AlphaSpread 页面展示的单个 Revenue Growth 数字。"""
    path = growth_path(inputs.growth_start, inputs.growth_terminal, inputs.forecast_years)
    return float(sum(path) / len(path))


def project_fcfe(inputs: DcfInputs) -> pd.DataFrame:
    """逐年的收入、净利率、净利润、FCFE、折现因子和 FCFE 现值。"""
    _validate(inputs)
    growths = growth_path(inputs.growth_start, inputs.growth_terminal, inputs.forecast_years)
    margins = margin_path(inputs.margin_start, inputs.margin_terminal, inputs.forecast_years)
    rows: list[dict[str, float]] = []
    revenue = float(inputs.revenue_base)
    for index, (growth, margin) in enumerate(zip(growths, margins, strict=True), start=1):
        revenue = revenue * (1.0 + growth)
        net_income = revenue * margin
        fcfe = net_income * inputs.cash_conversion
        discount_factor = 1.0 / (1.0 + inputs.discount_rate) ** index
        rows.append(
            {
                "year": index,
                "growth": growth,
                "revenue": revenue,
                "margin": margin,
                "net_income": net_income,
                "fcfe": fcfe,
                "discount_factor": discount_factor,
                "pv_fcfe": fcfe * discount_factor,
            }
        )
    return pd.DataFrame(rows)


def stable_conversion(inputs: DcfInputs) -> float:
    """稳定期 FCFE/净利润。Damodaran：稳定期再投资率 = g/ROE，故 FCFE/NI = 1 - g/ROE。

    显式给定的 stable_cash_conversion 优先。否则用 perpetuity_growth / stable_roe 推导，
    并夹到 [0, 1]。ROE 缺失或非正时不把转换率改成 1，直接报错。
    假设层必须传入该公司自己的历史 ROE，不能依赖 DcfInputs 上 0.10 的引擎缺省。
    """
    if inputs.stable_cash_conversion is not None:
        return float(inputs.stable_cash_conversion)
    if inputs.stable_roe is None or inputs.stable_roe <= 0:
        raise ValueError("稳定期 ROE 非正或缺失，稳定期现金转换率无法计算")
    reinvestment = inputs.perpetuity_growth / inputs.stable_roe
    return min(1.0, max(0.0, 1.0 - reinvestment))


def terminal_value(inputs: DcfInputs, projection: pd.DataFrame) -> float:
    """Gordon 永续（默认）或退出倍数两种终值。

    Gordon：TV = FCFE_{N+1} / (r - g)，其中 FCFE_{N+1} 用稳定期现金转换率，
    而不是高成长期的 cash_conversion，保证稳定期再投资与永续增速自洽。
    终值净利率非正时，永续期生意不可持续，终值按 0 计。
    """
    _validate(inputs)
    last = projection.iloc[-1]
    if inputs.terminal_method == "gordon":
        r, g = inputs.discount_rate, inputs.perpetuity_growth
        if r <= g:
            raise ValueError(f"Gordon 终值要求折现率大于永续增速，得到 r={r}、g={g}")
        if inputs.margin_terminal <= 0:
            return 0.0
        stable_rev = float(last["revenue"]) * (1.0 + g)
        stable_ni = stable_rev * inputs.margin_terminal
        stable_fcfe = stable_ni * stable_conversion(inputs)
        return float(stable_fcfe) / (r - g)
    if inputs.exit_basis == "ps":
        return float(last["revenue"]) * inputs.exit_multiple
    return float(last["net_income"]) * inputs.exit_multiple


def dcf_value(inputs: DcfInputs) -> DcfResult:
    """股权价值 = Σ PV(FCFE) + PV(终值)，每股价值 = 股权价值 / 总股本。"""
    projection = project_fcfe(inputs)
    tv = terminal_value(inputs, projection)
    discount_factor_n = float(projection["discount_factor"].iloc[-1])
    pv_terminal = tv * discount_factor_n
    pv_explicit = float(projection["pv_fcfe"].sum())
    equity = pv_explicit + pv_terminal
    per_share = equity / inputs.shares
    weight = pv_terminal / equity if equity else 0.0
    warning = _terminal_warning(inputs, weight, equity)
    return DcfResult(
        inputs=inputs,
        projection=projection,
        terminal_value=tv,
        pv_terminal=pv_terminal,
        pv_explicit=pv_explicit,
        equity_value=equity,
        per_share=per_share,
        terminal_weight=weight,
        terminal_warning=warning,
    )


def _terminal_warning(inputs: DcfInputs, weight: float, equity: float) -> str | None:
    """终值占比过高或稳定期不可持续时给出可审计的提示。"""
    if inputs.terminal_method == "gordon" and inputs.margin_terminal <= 0:
        return "稳定期净利率非正，永续终值按 0 计"
    if equity > 0 and weight > 0.85:
        return f"终值占股权价值 {weight:.0%}，估值几乎由永续假设决定"
    return None


def reverse_dcf(inputs: DcfInputs, price: float) -> ImpliedGrowth:
    """固定其他假设，反解使 DCF 价值等于市价的第 1 年增速（二分法）。"""
    if price <= 0:
        raise ValueError("price 必须为正")

    def gap(growth_start: float) -> float:
        return dcf_value(replace(inputs, growth_start=growth_start)).per_share - price

    lo, hi = REVERSE_GROWTH_FLOOR, REVERSE_GROWTH_CAP
    f_lo, f_hi = gap(lo), gap(hi)
    if f_lo >= 0:
        solved = replace(inputs, growth_start=lo)
        return ImpliedGrowth(lo, average_growth(solved), dcf_value(solved).per_share, converged=False)
    if f_hi <= 0:
        solved = replace(inputs, growth_start=hi)
        return ImpliedGrowth(hi, average_growth(solved), dcf_value(solved).per_share, converged=False)
    for _ in range(80):
        mid = (lo + hi) / 2.0
        if gap(mid) > 0:
            hi = mid
        else:
            lo = mid
    growth_start = (lo + hi) / 2.0
    solved = replace(inputs, growth_start=growth_start)
    return ImpliedGrowth(growth_start, average_growth(solved), dcf_value(solved).per_share, converged=True)


def sensitivity_grid(
    inputs: DcfInputs,
    growth_deltas: tuple[float, ...] = (-0.05, -0.025, 0.0, 0.025, 0.05),
    discount_deltas: tuple[float, ...] = (-0.02, -0.01, 0.0, 0.01, 0.02),
) -> pd.DataFrame:
    """每股价值对「起始增速 × 折现率」的敏感性矩阵。行是折现率，列是起始增速。"""
    rows: dict[float, dict[float, float]] = {}
    for dd in discount_deltas:
        rate = round(inputs.discount_rate + dd, 6)
        row: dict[float, float] = {}
        for dg in growth_deltas:
            growth = round(inputs.growth_start + dg, 6)
            varied = replace(inputs, growth_start=growth, discount_rate=rate)
            try:
                row[growth] = dcf_value(varied).per_share
            except ValueError:
                row[growth] = float("nan")
        rows[rate] = row
    frame = pd.DataFrame.from_dict(rows, orient="index").sort_index()
    frame.index.name = "discount_rate"
    return frame


def value_operating(inputs: OperatingInputs) -> DcfResult:
    """FCFF 与剩余经营收益用同一套预计表。终值增量回报率收到折现率。"""
    _validate_operating(inputs)
    growths = fade_path(inputs.growth_start, inputs.perpetuity_growth, inputs.forecast_years)
    margins = fade_path(inputs.margin_start, inputs.margin_terminal, inputs.forecast_years)
    rows: list[dict[str, float]] = []
    revenue = float(inputs.revenue_base)
    noa = float(inputs.noa_base)
    pv_fcff = 0.0
    pv_reoi = 0.0
    rate = float(inputs.discount_rate)
    for index, (growth, margin) in enumerate(zip(growths, margins, strict=True), start=1):
        revenue = revenue * (1.0 + growth)
        nopat = revenue * margin
        noa_next = revenue / inputs.sales_to_capital
        fcff = nopat - (noa_next - noa)
        reoi = nopat - rate * noa
        discount_factor = 1.0 / (1.0 + rate) ** index
        pv_fcff += fcff * discount_factor
        pv_reoi += reoi * discount_factor
        rows.append(
            {
                "year": index,
                "growth": growth,
                "revenue": revenue,
                "margin": margin,
                "net_income": nopat,
                "fcfe": fcff,
                "discount_factor": discount_factor,
                "pv_fcfe": fcff * discount_factor,
                "noa": noa_next,
            }
        )
        noa = noa_next
    projection = pd.DataFrame(rows)
    nopat_next = float(projection.iloc[-1]["revenue"]) * (1.0 + inputs.perpetuity_growth) * inputs.margin_terminal
    # RONIC = r 时，TV = NOPAT_{N+1} / r，增长本身不再另加净现值。
    terminal = nopat_next / rate
    discount_n = float(projection["discount_factor"].iloc[-1])
    enterprise_fcff = pv_fcff + terminal * discount_n
    enterprise_reoi = float(inputs.noa_base) + pv_reoi + (terminal - noa) * discount_n
    identity_gap = enterprise_fcff - enterprise_reoi
    equity = enterprise_fcff + inputs.excess_cash - inputs.interest_debt - inputs.minority_interest
    per_share = equity / inputs.shares
    weight = (terminal * discount_n) / equity if equity else 0.0
    warning = None
    if not math.isfinite(identity_gap) or not math.isclose(
        enterprise_fcff,
        enterprise_reoi,
        rel_tol=IDENTITY_TOLERANCE,
        abs_tol=IDENTITY_TOLERANCE,
    ):
        warning = "FCFF 与剩余经营收益不一致，每股价值不采用"
        per_share = float("nan")
    elif equity > 0 and weight > 0.85:
        warning = f"终值占股权价值 {weight:.0%}，估值几乎由永续假设决定"
    legacy = DcfInputs(
        revenue_base=inputs.revenue_base,
        growth_start=inputs.growth_start,
        growth_terminal=inputs.perpetuity_growth,
        margin_start=inputs.margin_start,
        margin_terminal=inputs.margin_terminal,
        cash_conversion=1.0,
        forecast_years=inputs.forecast_years,
        discount_rate=inputs.discount_rate,
        exit_multiple=1.0,
        exit_basis="ps",
        shares=inputs.shares,
        perpetuity_growth=inputs.perpetuity_growth,
        stable_cash_conversion=1.0,
    )
    return DcfResult(
        inputs=legacy,
        projection=projection,
        terminal_value=float(terminal),
        pv_terminal=float(terminal * discount_n),
        pv_explicit=float(pv_fcff),
        equity_value=float(equity) if warning is None or "不一致" not in (warning or "") else float("nan"),
        per_share=float(per_share),
        terminal_weight=float(weight) if equity else 0.0,
        terminal_warning=warning,
    )


def value_rim(inputs: RimInputs) -> DcfResult:
    """剩余收益。ROE 等于股权成本时，增长不创造超额价值，股权价值等于账面净资产。"""
    _validate_rim(inputs)
    growths = fade_path(inputs.growth_start, inputs.perpetuity_growth, inputs.forecast_years)
    roes = fade_path(inputs.roe_start, inputs.roe_terminal, inputs.forecast_years)
    rows: list[dict[str, float]] = []
    book = float(inputs.book_equity)
    rate = float(inputs.discount_rate)
    pv_residual = 0.0
    for index, (growth, roe) in enumerate(zip(growths, roes, strict=True), start=1):
        growth = min(growth, roe) if roe > 0 else growth
        residual = (roe - rate) * book
        discount_factor = 1.0 / (1.0 + rate) ** index
        pv_residual += residual * discount_factor
        next_book = book * (1.0 + growth)
        rows.append(
            {
                "year": index,
                "growth": growth,
                "revenue": next_book,
                "margin": roe,
                "net_income": roe * book,
                "fcfe": residual,
                "discount_factor": discount_factor,
                "pv_fcfe": residual * discount_factor,
            }
        )
        book = next_book
    projection = pd.DataFrame(rows)
    terminal_roe = float(roes[-1])
    terminal_growth = min(float(inputs.perpetuity_growth), terminal_roe if terminal_roe > 0 else float(inputs.perpetuity_growth))
    if rate <= terminal_growth:
        raise ValueError(f"剩余收益终值要求折现率大于永续增速，得到 r={rate}、g={terminal_growth}")
    residual_next = (terminal_roe - rate) * book
    terminal = residual_next / (rate - terminal_growth)
    discount_n = float(projection["discount_factor"].iloc[-1])
    equity = float(inputs.book_equity) + pv_residual + terminal * discount_n
    per_share = equity / inputs.shares
    weight = (terminal * discount_n) / equity if equity else 0.0
    warning = f"终值占股权价值 {weight:.0%}，估值几乎由永续假设决定" if equity > 0 and weight > 0.85 else None
    legacy = DcfInputs(
        revenue_base=inputs.book_equity,
        growth_start=inputs.growth_start,
        growth_terminal=inputs.perpetuity_growth,
        margin_start=inputs.roe_start,
        margin_terminal=inputs.roe_terminal,
        cash_conversion=1.0,
        forecast_years=inputs.forecast_years,
        discount_rate=inputs.discount_rate,
        exit_multiple=1.0,
        exit_basis="pe",
        shares=inputs.shares,
        perpetuity_growth=inputs.perpetuity_growth,
        stable_cash_conversion=1.0,
    )
    return DcfResult(
        inputs=legacy,
        projection=projection,
        terminal_value=float(terminal),
        pv_terminal=float(terminal * discount_n),
        pv_explicit=float(pv_residual),
        equity_value=float(equity),
        per_share=float(per_share),
        terminal_weight=float(weight) if equity else 0.0,
        terminal_warning=warning,
    )


def _validate_operating(inputs: OperatingInputs) -> None:
    if inputs.revenue_base <= 0 or inputs.noa_base <= 0 or inputs.sales_to_capital <= 0:
        raise ValueError("收入、净经营资产和销售资本比必须为正")
    if inputs.shares <= 0 or inputs.discount_rate <= 0:
        raise ValueError("折现率和股本必须为正")
    if inputs.forecast_years < 1:
        raise ValueError("forecast_years 至少为 1")
    if inputs.discount_rate <= inputs.perpetuity_growth:
        raise ValueError("折现率必须大于永续增速")


def _validate_rim(inputs: RimInputs) -> None:
    if inputs.book_equity <= 0 or inputs.shares <= 0 or inputs.discount_rate <= 0:
        raise ValueError("账面净资产、折现率和股本必须为正")
    if inputs.roe_start <= 0 or inputs.roe_terminal <= 0:
        raise ValueError("ROE 非正，剩余收益无法计算")
    if inputs.forecast_years < 1:
        raise ValueError("forecast_years 至少为 1")


def _validate(inputs: DcfInputs) -> None:
    if inputs.revenue_base <= 0:
        raise ValueError("revenue_base 必须为正")
    if inputs.shares <= 0:
        raise ValueError("shares 必须为正")
    if inputs.discount_rate <= 0:
        raise ValueError("discount_rate 必须为正")
    if inputs.forecast_years < 1:
        raise ValueError("forecast_years 至少为 1")
    if inputs.exit_basis not in EXIT_BASES:
        raise ValueError(f"exit_basis 只能是 {EXIT_BASES}")
    if inputs.terminal_method not in TERMINAL_METHODS:
        raise ValueError(f"terminal_method 只能是 {TERMINAL_METHODS}")


# ---------------------------------------------------------------------------
# 机构级 FCFF ↔ WACC 估值引擎（含三表勾稽、终值三法、双敏感性与反向 DCF）
# ---------------------------------------------------------------------------

MIN_WACC_G_SPREAD = 0.02
MAX_PV_TV_SHARE = 0.70
BALANCE_TOLERANCE = 1e-4


@dataclass(frozen=True)
class InstitutionalDcfInputs:
    """机构级 FCFF-WACC 模型的全部显式输入参数。"""

    revenue_base: float  # 正常化基准期收入
    growth_start: float  # 第 1 年收入增速 g_1
    perpetuity_growth: float  # 永续增速 g（亦为第 N 年收敛目标 g_n）
    forecast_years: int  # 显性预测期 N（5–10 年）
    wacc: float  # 加权平均资本成本（与 FCFF 配对）
    effective_tax_rate: float  # 3–5 年平均实际有效税率
    # 利润率桥（以收入占比表示）
    ebit_margin_start: float
    ebit_margin_terminal: float
    gross_margin_start: float | None = None
    gross_margin_terminal: float | None = None
    sell_exp_ratio: float = 0.0
    admin_exp_ratio: float = 0.0
    rd_exp_ratio: float = 0.0
    tax_surchg_ratio: float = 0.0
    oth_income_ratio: float = 0.0
    # D&A 与固定资产 schedule
    fix_assets_base: float | None = None
    composite_depr_rate: float | None = None
    intang_amort_base: float = 0.0
    da_to_revenue_ratio: float = 0.04
    # CapEx 拆分
    inflation_rate: float = 0.02
    sales_to_capital: float = 2.0
    # 营运资本（周转天数法）
    dso: float | None = None
    dio: float | None = None
    dpo: float | None = None
    other_op_ca_ratio: float = 0.0
    other_op_cl_ratio: float = 0.0
    nwc_base: float = 0.0
    # 终值校验与退出倍数
    steady_roic: float | None = None
    peer_ev_ebitda: float | None = None
    peer_ev_ebit: float | None = None
    nominal_gdp_growth: float = 0.045
    # 折现口径
    mid_year_convention: bool = True
    stub_fraction: float = 1.0  # 1.0 = 年末基准日；否则 = 剩余月数 / 12
    decay_mode: str = "geometric"  # "geometric" 或 "linear"
    # EV → 股权价值桥
    interest_debt: float = 0.0  # 含租赁负债
    cash: float = 0.0
    trad_asset: float = 0.0
    minority_interest: float = 0.0
    preferred_perpetual: float = 0.0
    estimated_liab: float = 0.0
    non_operating_assets: float = 0.0  # 长期股权投资 + 持有待售资产
    # 每股价值
    diluted_shares: float = 1.0
    # 基期交叉校验（可选）
    ocf_base: float | None = None
    capex_base: float | None = None
    book_equity_base: float | None = None


@dataclass(frozen=True)
class TerminalValueComparison:
    """终值三法（A 永续增长 / B 退出倍数 / C 隐含再投资率）及稳态校验。"""

    tv_a_gordon: float
    pv_tv_a: float
    rr_implied_a: float | None
    roic_implied_a: float | None
    method_a_value_destroying: bool

    tv_b_multiple: float | None
    pv_tv_b: float | None
    peer_ev_ebitda: float | None

    tv_c_reinvestment: float
    pv_tv_c: float
    steady_roic: float
    rr_c: float

    primary_method: str  # 默认 "C"
    primary_tv: float
    primary_pv_tv: float
    pv_tv_share: float
    implied_tv_to_ebit_n: float | None
    g_le_gdp: bool
    spread_ge_2pct: bool
    roic_gt_wacc: bool
    pv_tv_le_70pct: bool
    warning: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "tv_a_gordon": self.tv_a_gordon,
            "pv_tv_a": self.pv_tv_a,
            "rr_implied_a": self.rr_implied_a,
            "roic_implied_a": self.roic_implied_a,
            "method_a_value_destroying": self.method_a_value_destroying,
            "tv_b_multiple": self.tv_b_multiple,
            "pv_tv_b": self.pv_tv_b,
            "peer_ev_ebitda": self.peer_ev_ebitda,
            "tv_c_reinvestment": self.tv_c_reinvestment,
            "pv_tv_c": self.pv_tv_c,
            "steady_roic": self.steady_roic,
            "rr_c": self.rr_c,
            "primary_method": self.primary_method,
            "primary_tv": self.primary_tv,
            "primary_pv_tv": self.primary_pv_tv,
            "pv_tv_share": self.pv_tv_share,
            "implied_tv_to_ebit_n": self.implied_tv_to_ebit_n,
            "g_le_gdp": self.g_le_gdp,
            "spread_ge_2pct": self.spread_ge_2pct,
            "roic_gt_wacc": self.roic_gt_wacc,
            "pv_tv_le_70pct": self.pv_tv_le_70pct,
            "warning": self.warning,
        }


@dataclass(frozen=True)
class EquityBridge:
    """EV → 普通股股权价值完整桥。"""

    pv_explicit: float
    pv_terminal: float
    enterprise_value: float
    interest_debt: float
    cash: float
    trad_asset: float
    minority_interest: float
    preferred_perpetual: float
    estimated_liab: float
    non_operating_assets: float
    equity_value: float
    diluted_shares: float
    per_share: float

    @property
    def net_debt_bridge(self) -> float:
        """EV − Equity = 净债务及其他非普通股求偿权（用于反向 DCF）。"""
        return (
            self.interest_debt
            - self.cash
            - self.trad_asset
            + self.minority_interest
            + self.preferred_perpetual
            + self.estimated_liab
            - self.non_operating_assets
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "pv_explicit": self.pv_explicit,
            "pv_terminal": self.pv_terminal,
            "enterprise_value": self.enterprise_value,
            "interest_debt": self.interest_debt,
            "cash": self.cash,
            "trad_asset": self.trad_asset,
            "minority_interest": self.minority_interest,
            "preferred_perpetual": self.preferred_perpetual,
            "estimated_liab": self.estimated_liab,
            "non_operating_assets": self.non_operating_assets,
            "net_debt_bridge": self.net_debt_bridge,
            "equity_value": self.equity_value,
            "diluted_shares": self.diluted_shares,
            "per_share": self.per_share,
        }


@dataclass(frozen=True)
class ReverseDcfResult:
    """反向 DCF：从市价反推隐含 EV、隐含 FCFF_n、隐含 WACC 与隐含起始增速。"""

    price: float
    market_cap: float
    net_debt_bridge: float
    implied_ev: float
    implied_pv_tv: float
    implied_tv: float
    implied_fcff_n: float
    assumed_fcff_n: float
    implied_to_assumed_fcff_ratio: float | None
    implied_wacc: float | None
    implied_wacc_converged: bool
    implied_growth_start: float | None
    implied_growth_converged: bool
    conclusion: str

    def to_dict(self) -> dict[str, object]:
        return {
            "price": self.price,
            "market_cap": self.market_cap,
            "net_debt_bridge": self.net_debt_bridge,
            "implied_ev": self.implied_ev,
            "implied_pv_tv": self.implied_pv_tv,
            "implied_tv": self.implied_tv,
            "implied_fcff_n": self.implied_fcff_n,
            "assumed_fcff_n": self.assumed_fcff_n,
            "implied_to_assumed_fcff_ratio": self.implied_to_assumed_fcff_ratio,
            "implied_wacc": self.implied_wacc,
            "implied_wacc_converged": self.implied_wacc_converged,
            "implied_growth_start": self.implied_growth_start,
            "implied_growth_converged": self.implied_growth_converged,
            "conclusion": self.conclusion,
        }


@dataclass(frozen=True)
class InstitutionalDcfResult:
    """机构级 FCFF 估值完整输出，同时提供兼容 DcfResult 的属性视图。"""

    inputs: InstitutionalDcfInputs
    projection: pd.DataFrame
    balance_sheet: pd.DataFrame
    three_statement_balanced: bool
    max_balance_gap: float
    terminal: TerminalValueComparison
    bridge: EquityBridge
    ocf_crosscheck_gap: float | None  # |FCFF_1 - (OCF - CapEx)| / |OCF - CapEx|
    implied_pe_y1: float | None
    implied_ev_ebitda_y1: float | None
    da_method: str
    nwc_method: str

    @property
    def enterprise_value(self) -> float:
        return self.bridge.enterprise_value

    @property
    def equity_value(self) -> float:
        return self.bridge.equity_value

    @property
    def per_share(self) -> float:
        return self.bridge.per_share

    @property
    def pv_explicit(self) -> float:
        return self.bridge.pv_explicit

    @property
    def pv_terminal(self) -> float:
        return self.bridge.pv_terminal

    @property
    def terminal_value(self) -> float:
        return self.terminal.primary_tv

    @property
    def terminal_weight(self) -> float:
        return self.terminal.pv_tv_share

    @property
    def terminal_warning(self) -> str | None:
        return self.terminal.warning


def linear_decay_path(g_start: float, g_end: float, years: int) -> list[float]:
    """线性衰减：g_t = g_1 − (g_1 − g_n) × (t − 1) / (n − 1)。"""
    if years < 1:
        raise ValueError("forecast_years 至少为 1")
    if years == 1:
        return [float(g_start)]
    return [float(g_start - (g_start - g_end) * (t / (years - 1))) for t in range(years)]


def geometric_decay_path(g_start: float, g_end: float, years: int) -> list[float]:
    """几何插值：g_t = g_1 × (g_n / g_1) ^ ((t − 1) / (n − 1))。非正值时退回线性衰减。"""
    if years < 1:
        raise ValueError("forecast_years 至少为 1")
    if years == 1:
        return [float(g_start)]
    if g_start <= 0 or g_end <= 0:
        return linear_decay_path(g_start, g_end, years)
    ratio = g_end / g_start
    return [float(g_start * (ratio ** (t / (years - 1)))) for t in range(years)]


def decay_growth_path(g_start: float, g_end: float, years: int, mode: str = "geometric") -> list[float]:
    if mode == "linear":
        return linear_decay_path(g_start, g_end, years)
    return geometric_decay_path(g_start, g_end, years)


def stub_fraction_from_asof(asof: pd.Timestamp) -> float:
    """估值基准日不在年末时计算 stub period = 剩余月数 / 12；年末返回 1.0。"""
    ts = pd.Timestamp(asof).normalize()
    if ts.month == 12 and ts.day >= 28:
        return 1.0
    remaining_months = 12 - ts.month + (1.0 - ts.day / 30.0)
    remaining_months = max(1.0, min(12.0, remaining_months))
    return float(remaining_months / 12.0)


def check_terminal_implied_roic(
    *,
    nopat_n: float,
    fcff_n: float,
    wacc: float,
    perpetuity_growth: float,
) -> tuple[float | None, float | None, bool]:
    """检验终值隐含再投资率与稳态 ROIC（如工业富联反例：ROIC < WACC 即价值毁灭）。

    返回 (rr_implied, roic_implied, is_value_destroying)。
    """
    if nopat_n <= 0:
        return None, None, True
    rr = (nopat_n - fcff_n) / nopat_n
    if rr <= 0:
        return float(rr), None, False
    roic = perpetuity_growth / rr
    return float(rr), float(roic), bool(roic < wacc)


def value_institutional_fcff(inputs: InstitutionalDcfInputs) -> InstitutionalDcfResult:
    """机构级 FCFF-WACC 估值主函数（纯函数，无网络调用）。"""
    _validate_institutional(inputs)
    n = int(inputs.forecast_years)
    wacc = float(inputs.wacc)
    g = float(inputs.perpetuity_growth)
    tax = float(inputs.effective_tax_rate)
    stub = float(inputs.stub_fraction)

    growths = decay_growth_path(inputs.growth_start, g, n, mode=inputs.decay_mode)
    ebit_margins = linear_decay_path(inputs.ebit_margin_start, inputs.ebit_margin_terminal, n)

    use_gross_bridge = inputs.gross_margin_start is not None
    if use_gross_bridge:
        gm_start = float(inputs.gross_margin_start)
        gm_end = float(inputs.gross_margin_terminal if inputs.gross_margin_terminal is not None else gm_start)
        base_gross_margins = linear_decay_path(gm_start, gm_end, n)
    else:
        base_gross_margins = [None] * n

    use_fa_schedule = (
        inputs.fix_assets_base is not None
        and inputs.fix_assets_base > 0
        and inputs.composite_depr_rate is not None
        and inputs.composite_depr_rate > 0
    )
    da_method = "固定资产 schedule（期初固定资产净额 × 综合折旧率 + 摊销）" if use_fa_schedule else "历史 D&A/收入 比率"

    use_wc_days = (
        inputs.dso is not None
        and inputs.dio is not None
        and inputs.dpo is not None
        and inputs.gross_margin_start is not None
    )
    nwc_method = "周转天数法（DSO/DIO/DPO）" if use_wc_days else "历史经营性营运资本占比（缺明细降级）"

    prev_rev = float(inputs.revenue_base)
    begin_fa = float(inputs.fix_assets_base) if inputs.fix_assets_base is not None else 0.0
    prev_nwc = float(inputs.nwc_base)

    # 简明三表勾稽初始状态（t = 0）
    bs_cash = float(inputs.cash)
    bs_debt = float(inputs.interest_debt)
    other_net = float(inputs.trad_asset + inputs.non_operating_assets)
    initial_total_assets = bs_cash + prev_nwc + begin_fa + other_net
    bs_equity = (
        float(inputs.book_equity_base)
        if inputs.book_equity_base is not None
        else initial_total_assets - bs_debt
    )
    # 若提供真实 book_equity_base，把差额记入表内其他净资产（商誉/递延税/其他长期项），保证 t=0 配平
    balancing_other = (bs_debt + bs_equity) - initial_total_assets

    proj_rows: list[dict[str, float]] = []
    bs_rows: list[dict[str, float]] = []
    pv_explicit = 0.0
    max_balance_gap = 0.0

    for idx, (growth, target_ebit_margin, gm_raw) in enumerate(
        zip(growths, ebit_margins, base_gross_margins, strict=True), start=1
    ):
        revenue = prev_rev * (1.0 + growth)
        # 利润率桥：保证 Gross Profit - OpEx + OthIncome = EBIT
        net_opex_ratio = (
            inputs.sell_exp_ratio
            + inputs.admin_exp_ratio
            + inputs.rd_exp_ratio
            + inputs.tax_surchg_ratio
            - inputs.oth_income_ratio
        )
        if use_gross_bridge and gm_raw is not None:
            # 当 EBIT 率路径与原始毛利率−费用率存在情景偏移时，由毛利率承接偏移保持桥接恒等
            implied_gm = target_ebit_margin + net_opex_ratio
            gross_margin = min(0.99, max(0.01, implied_gm))
        else:
            gross_margin = min(0.99, max(0.01, target_ebit_margin + net_opex_ratio))
        cogs = revenue * (1.0 - gross_margin)
        gross_profit = revenue * gross_margin
        sell_exp = revenue * inputs.sell_exp_ratio
        admin_exp = revenue * inputs.admin_exp_ratio
        rd_exp = revenue * inputs.rd_exp_ratio
        tax_surchg = revenue * inputs.tax_surchg_ratio
        oth_income = revenue * inputs.oth_income_ratio
        ebit = gross_profit - sell_exp - admin_exp - rd_exp - tax_surchg + oth_income
        ebit_margin = ebit / revenue if revenue > 0 else 0.0
        nopat = ebit * (1.0 - tax)

        # D&A
        if use_fa_schedule:
            fa_depr = begin_fa * float(inputs.composite_depr_rate)
            intang_amort = inputs.intang_amort_base * (revenue / float(inputs.revenue_base))
            da = fa_depr + intang_amort
        else:
            fa_depr = revenue * float(inputs.da_to_revenue_ratio)
            intang_amort = 0.0
            da = fa_depr
        ebitda = ebit + da

        # CapEx 拆分：维持性 + 扩张性
        maint_capex = da * (1.0 + inputs.inflation_rate)
        delta_rev = max(0.0, revenue - prev_rev)
        growth_capex = delta_rev / float(inputs.sales_to_capital)
        capex = maint_capex + growth_capex

        # 固定资产滚动（对三表勾稽使用总 D&A 与总 CapEx 保持一致）
        end_fa = max(0.0, begin_fa + capex - da)

        # 营运资本（周转天数法）
        if use_wc_days:
            ar = revenue * float(inputs.dso) / 365.0
            inv = cogs * float(inputs.dio) / 365.0
            ap = cogs * float(inputs.dpo) / 365.0
            other_ca = revenue * inputs.other_op_ca_ratio
            other_cl = revenue * inputs.other_op_cl_ratio
            nwc = ar + inv + other_ca - ap - other_cl
        else:
            ar = 0.0
            inv = 0.0
            ap = 0.0
            nwc = float(inputs.nwc_base) * (revenue / float(inputs.revenue_base))
        delta_nwc = nwc - prev_nwc

        fcff = nopat + da - capex - delta_nwc

        # 折现因子（年中折现 + stub period）
        if idx == 1:
            disc_period = 0.5 * stub if inputs.mid_year_convention else stub
        else:
            disc_period = (stub + (idx - 1.5)) if inputs.mid_year_convention else (stub + (idx - 1.0))
        df = 1.0 / ((1.0 + wacc) ** disc_period)
        pv_fcff = fcff * df
        pv_explicit += pv_fcff

        # 三表勾稽：现金流推动期末现金，资产负债表检查配平
        bs_cash = bs_cash + fcff
        bs_equity = bs_equity + nopat
        total_net_assets = bs_cash + nwc + end_fa + other_net + balancing_other
        total_capital = bs_debt + bs_equity
        gap = abs(total_net_assets - total_capital)
        rel_gap = gap / max(1.0, abs(total_capital))
        max_balance_gap = max(max_balance_gap, rel_gap)

        proj_rows.append(
            {
                "year": idx,
                "growth": growth,
                "revenue": revenue,
                "gross_margin": gross_margin,
                "gross_profit": gross_profit,
                "ebit": ebit,
                "ebit_margin": ebit_margin,
                "ebitda": ebitda,
                "margin": ebit_margin,  # 兼容旧 web/charts.py 列名
                "nopat": nopat,
                "net_income": nopat,  # 兼容旧 web/charts.py 列名
                "da": da,
                "maint_capex": maint_capex,
                "growth_capex": growth_capex,
                "capex": capex,
                "ar": ar,
                "inv": inv,
                "ap": ap,
                "nwc": nwc,
                "delta_nwc": delta_nwc,
                "fcff": fcff,
                "fcfe": fcff,  # 兼容旧 web/charts.py 列名
                "discount_period": disc_period,
                "discount_factor": df,
                "pv_fcff": pv_fcff,
                "pv_fcfe": pv_fcff,  # 兼容旧 web/charts.py 列名
                "end_fix_assets": end_fa,
            }
        )
        bs_rows.append(
            {
                "year": idx,
                "cash": bs_cash,
                "nwc": nwc,
                "fix_assets": end_fa,
                "other_net_assets": other_net + balancing_other,
                "total_net_assets": total_net_assets,
                "interest_debt": bs_debt,
                "equity": bs_equity,
                "total_capital": total_capital,
                "balance_gap": total_net_assets - total_capital,
            }
        )

        prev_rev = revenue
        begin_fa = end_fa
        prev_nwc = nwc

    projection = pd.DataFrame(proj_rows)
    balance_sheet = pd.DataFrame(bs_rows)
    three_statement_balanced = max_balance_gap <= BALANCE_TOLERANCE

    # --- 终值三法 ---
    last = projection.iloc[-1]
    fcff_n = float(last["fcff"])
    ebit_n = float(last["ebit"])
    ebitda_n = float(last["ebitda"])
    nopat_n = float(last["nopat"])
    tv_period = stub + (n - 1.0)
    df_tv = 1.0 / ((1.0 + wacc) ** tv_period)

    # 方法 A：永续增长法
    tv_a = fcff_n * (1.0 + g) / (wacc - g)
    pv_tv_a = tv_a * df_tv
    rr_a, roic_a, method_a_destroying = check_terminal_implied_roic(
        nopat_n=nopat_n, fcff_n=fcff_n, wacc=wacc, perpetuity_growth=g
    )

    # 方法 B：退出倍数法
    if inputs.peer_ev_ebitda is not None and inputs.peer_ev_ebitda > 0 and ebitda_n > 0:
        tv_b = ebitda_n * float(inputs.peer_ev_ebitda)
        pv_tv_b = tv_b * df_tv
    else:
        tv_b = None
        pv_tv_b = None

    # 方法 C：隐含再投资率法（主口径）
    if inputs.steady_roic is not None and inputs.steady_roic > 0:
        steady_roic = float(inputs.steady_roic)
    else:
        # 若未显式提供，按终值营业利润率 × 销售资本比推导稳态 ROIC
        implied_roic_from_ops = inputs.ebit_margin_terminal * (1.0 - tax) * float(inputs.sales_to_capital)
        steady_roic = max(wacc + 0.01, implied_roic_from_ops) if implied_roic_from_ops > 0 else wacc + 0.01

    rr_c = min(0.95, max(0.0, g / steady_roic)) if steady_roic > 0 else 0.0
    nopat_next = nopat_n * (1.0 + g)
    tv_c = nopat_next * (1.0 - rr_c) / (wacc - g) if nopat_next > 0 else 0.0
    pv_tv_c = tv_c * df_tv

    primary_tv = tv_c
    primary_pv_tv = pv_tv_c
    ev = pv_explicit + primary_pv_tv
    pv_tv_share = primary_pv_tv / ev if ev > 0 else 0.0
    implied_tv_to_ebit_n = primary_tv / ebit_n if ebit_n > 0 else None

    g_le_gdp = g <= inputs.nominal_gdp_growth + 1e-9
    spread_ge_2pct = (wacc - g) >= MIN_WACC_G_SPREAD - 1e-9
    roic_gt_wacc = steady_roic > wacc
    pv_tv_le_70pct = pv_tv_share <= MAX_PV_TV_SHARE + 1e-9

    warnings: list[str] = []
    if not spread_ge_2pct:
        warnings.append(f"WACC − g = {wacc - g:.2%} < 2%，模型对参数高度敏感")
    if not roic_gt_wacc:
        warnings.append(f"稳态 ROIC ({steady_roic:.2%}) ≤ WACC ({wacc:.2%})，终值隐含毁灭价值")
    if not pv_tv_le_70pct:
        cross_note = f"（已与方法 B 退出倍数法 PV(TV)={pv_tv_b / 1e8:.1f} 亿交叉验证）" if pv_tv_b is not None else "（缺少同业 EV/EBITDA 退出倍数交叉）"
        warnings.append(f"PV(TV)/EV = {pv_tv_share:.1%} > 70% 亮黄灯{cross_note}")
    if method_a_destroying and roic_a is not None:
        warnings.append(f"方法 A 永续增长法隐含稳态 ROIC={roic_a:.2%} < WACC={wacc:.2%}（故以方法 C 为主口径）")

    terminal = TerminalValueComparison(
        tv_a_gordon=float(tv_a),
        pv_tv_a=float(pv_tv_a),
        rr_implied_a=rr_a,
        roic_implied_a=roic_a,
        method_a_value_destroying=method_a_destroying,
        tv_b_multiple=None if tv_b is None else float(tv_b),
        pv_tv_b=None if pv_tv_b is None else float(pv_tv_b),
        peer_ev_ebitda=inputs.peer_ev_ebitda,
        tv_c_reinvestment=float(tv_c),
        pv_tv_c=float(pv_tv_c),
        steady_roic=float(steady_roic),
        rr_c=float(rr_c),
        primary_method="C",
        primary_tv=float(primary_tv),
        primary_pv_tv=float(primary_pv_tv),
        pv_tv_share=float(pv_tv_share),
        implied_tv_to_ebit_n=implied_tv_to_ebit_n,
        g_le_gdp=g_le_gdp,
        spread_ge_2pct=spread_ge_2pct,
        roic_gt_wacc=roic_gt_wacc,
        pv_tv_le_70pct=pv_tv_le_70pct,
        warning="；".join(warnings) if warnings else None,
    )

    # --- EV → 股权价值桥 ---
    equity_value = (
        ev
        - inputs.interest_debt
        + inputs.cash
        + inputs.trad_asset
        - inputs.minority_interest
        - inputs.preferred_perpetual
        - inputs.estimated_liab
        + inputs.non_operating_assets
    )
    per_share = equity_value / float(inputs.diluted_shares)
    bridge = EquityBridge(
        pv_explicit=float(pv_explicit),
        pv_terminal=float(primary_pv_tv),
        enterprise_value=float(ev),
        interest_debt=float(inputs.interest_debt),
        cash=float(inputs.cash),
        trad_asset=float(inputs.trad_asset),
        minority_interest=float(inputs.minority_interest),
        preferred_perpetual=float(inputs.preferred_perpetual),
        estimated_liab=float(inputs.estimated_liab),
        non_operating_assets=float(inputs.non_operating_assets),
        equity_value=float(equity_value),
        diluted_shares=float(inputs.diluted_shares),
        per_share=float(per_share),
    )

    # --- 基期 FCFF ≈ OCF − CapEx 交叉校验 ---
    ocf_gap = None
    if inputs.ocf_base is not None and inputs.capex_base is not None:
        ocf_minus_capex = float(inputs.ocf_base) - float(inputs.capex_base)
        fcff_y1 = float(projection.iloc[0]["fcff"])
        if abs(ocf_minus_capex) > 1e-6:
            ocf_gap = abs(fcff_y1 - ocf_minus_capex) / abs(ocf_minus_capex)

    # --- 隐含倍数反查（第 1 年预测） ---
    nopat_y1 = float(projection.iloc[0]["nopat"])
    ebitda_y1 = float(projection.iloc[0]["ebitda"])
    implied_pe_y1 = equity_value / nopat_y1 if nopat_y1 > 0 else None
    implied_ev_ebitda_y1 = ev / ebitda_y1 if ebitda_y1 > 0 else None

    return InstitutionalDcfResult(
        inputs=inputs,
        projection=projection,
        balance_sheet=balance_sheet,
        three_statement_balanced=three_statement_balanced,
        max_balance_gap=float(max_balance_gap),
        terminal=terminal,
        bridge=bridge,
        ocf_crosscheck_gap=ocf_gap,
        implied_pe_y1=implied_pe_y1,
        implied_ev_ebitda_y1=implied_ev_ebitda_y1,
        da_method=da_method,
        nwc_method=nwc_method,
    )


def sensitivity_wacc_g(
    inputs: InstitutionalDcfInputs,
    wacc_deltas: tuple[float, ...] = (-0.02, -0.015, -0.01, -0.005, 0.0, 0.005, 0.01, 0.015, 0.02),
    g_values: tuple[float, ...] = (0.015, 0.02, 0.025, 0.03, 0.035),
) -> pd.DataFrame:
    """敏感性矩阵 1：WACC（±2pct，步长 0.5pct）× g（1.5%–3.5%，步长 0.5pct）。"""
    rows: dict[float, dict[float, float]] = {}
    for dw in wacc_deltas:
        w = round(inputs.wacc + dw, 6)
        row: dict[float, float] = {}
        for g_val in g_values:
            g_rounded = round(g_val, 6)
            if w <= g_rounded + 0.005 or w <= 0:
                row[g_rounded] = float("nan")
                continue
            try:
                varied = replace(inputs, wacc=w, perpetuity_growth=g_rounded)
                row[g_rounded] = value_institutional_fcff(varied).per_share
            except ValueError:
                row[g_rounded] = float("nan")
        rows[w] = row
    frame = pd.DataFrame.from_dict(rows, orient="index").sort_index()
    frame.index.name = "wacc"
    return frame


def sensitivity_growth_ebit(
    inputs: InstitutionalDcfInputs,
    growth_deltas: tuple[float, ...] = (-0.04, -0.02, 0.0, 0.02, 0.04),
    ebit_margin_deltas: tuple[float, ...] = (-0.04, -0.02, 0.0, 0.02, 0.04),
) -> pd.DataFrame:
    """敏感性矩阵 2：收入起始增速 × EBIT 率（元/股）。"""
    rows: dict[float, dict[float, float]] = {}
    for dm in ebit_margin_deltas:
        m_start = round(inputs.ebit_margin_start + dm, 6)
        m_end = round(inputs.ebit_margin_terminal + dm, 6)
        row: dict[float, float] = {}
        for dg in growth_deltas:
            g_start = round(inputs.growth_start + dg, 6)
            try:
                varied = replace(
                    inputs,
                    growth_start=g_start,
                    ebit_margin_start=m_start,
                    ebit_margin_terminal=m_end,
                )
                row[g_start] = value_institutional_fcff(varied).per_share
            except ValueError:
                row[g_start] = float("nan")
        rows[m_start] = row
    frame = pd.DataFrame.from_dict(rows, orient="index").sort_index()
    frame.index.name = "ebit_margin"
    return frame


def reverse_dcf_institutional(
    inputs: InstitutionalDcfInputs,
    price: float,
    base_result: InstitutionalDcfResult | None = None,
) -> ReverseDcfResult:
    """反向 DCF：从市价反推隐含 EV、隐含 FCFF_n/假设 FCFF_n 之比、隐含 WACC 与隐含起始增速。"""
    if price <= 0:
        raise ValueError("price 必须为正")
    result = base_result or value_institutional_fcff(inputs)
    market_cap = float(price) * float(inputs.diluted_shares)
    net_debt = result.bridge.net_debt_bridge
    implied_ev = market_cap + net_debt
    implied_pv_tv = implied_ev - result.pv_explicit

    tv_period = float(inputs.stub_fraction) + (int(inputs.forecast_years) - 1.0)
    df_tv = 1.0 / ((1.0 + inputs.wacc) ** tv_period)
    implied_tv = implied_pv_tv / df_tv if df_tv > 0 else float("nan")
    implied_fcff_n = implied_tv * (inputs.wacc - inputs.perpetuity_growth) / (1.0 + inputs.perpetuity_growth)
    assumed_fcff_n = float(result.projection.iloc[-1]["fcff"])
    ratio = implied_fcff_n / assumed_fcff_n if abs(assumed_fcff_n) > 1e-6 else None

    # 数值求解市价隐含 WACC（固定现金流假设）
    implied_wacc, wacc_conv = _solve_implied_wacc(inputs, price)
    # 数值求解市价隐含起始增速（固定 WACC 与利润率）
    implied_g, g_conv = _solve_implied_growth_inst(inputs, price)

    parts: list[str] = []
    if ratio is not None:
        parts.append(f"终期隐含 FCFF 为基准假设的 {ratio:.2f} 倍")
    if implied_wacc is not None and wacc_conv:
        parts.append(f"隐含 WACC = {implied_wacc:.2%}（对比模型 WACC {inputs.wacc:.2%}）")
    if implied_g is not None and g_conv:
        parts.append(f"隐含第 1 年收入增速 = {implied_g:.1%}（对比基准 {inputs.growth_start:.1%}）")
    implied_desc = "、".join(parts) if parts else f"隐含 EV = {implied_ev / 1e8:.1f} 亿"
    conclusion = (
        f"现价（{price:.2f} 元）隐含 {implied_desc}；"
        "这是否合理取决于公司未来显性期收入增速能否兑现、EBIT 率是否保持在历史与同业合理区间，以及稳态 ROIC 能否持续高于 WACC。"
    )
    return ReverseDcfResult(
        price=float(price),
        market_cap=float(market_cap),
        net_debt_bridge=float(net_debt),
        implied_ev=float(implied_ev),
        implied_pv_tv=float(implied_pv_tv),
        implied_tv=float(implied_tv),
        implied_fcff_n=float(implied_fcff_n),
        assumed_fcff_n=float(assumed_fcff_n),
        implied_to_assumed_fcff_ratio=ratio,
        implied_wacc=implied_wacc,
        implied_wacc_converged=wacc_conv,
        implied_growth_start=implied_g,
        implied_growth_converged=g_conv,
        conclusion=conclusion,
    )


def _solve_implied_wacc(inputs: InstitutionalDcfInputs, price: float) -> tuple[float | None, bool]:
    lo = max(inputs.perpetuity_growth + 0.005, 0.03)
    hi = 0.30

    def gap(w: float) -> float:
        return value_institutional_fcff(replace(inputs, wacc=w)).per_share - price

    f_lo, f_hi = gap(lo), gap(hi)
    if not (math.isfinite(f_lo) and math.isfinite(f_hi)):
        return None, False
    if f_lo <= 0 or f_hi >= 0:
        return None, False
    for _ in range(70):
        mid = (lo + hi) / 2.0
        if gap(mid) > 0:
            lo = mid
        else:
            hi = mid
    return float((lo + hi) / 2.0), True


def _solve_implied_growth_inst(inputs: InstitutionalDcfInputs, price: float) -> tuple[float | None, bool]:
    lo, hi = REVERSE_GROWTH_FLOOR, REVERSE_GROWTH_CAP

    def gap(g_start: float) -> float:
        return value_institutional_fcff(replace(inputs, growth_start=g_start)).per_share - price

    f_lo, f_hi = gap(lo), gap(hi)
    if not (math.isfinite(f_lo) and math.isfinite(f_hi)):
        return None, False
    if f_lo >= 0 or f_hi <= 0:
        return None, False
    for _ in range(70):
        mid = (lo + hi) / 2.0
        if gap(mid) > 0:
            hi = mid
        else:
            lo = mid
    return float((lo + hi) / 2.0), True


def _validate_institutional(inputs: InstitutionalDcfInputs) -> None:
    if inputs.revenue_base <= 0:
        raise ValueError("revenue_base 必须为正")
    if inputs.diluted_shares <= 0:
        raise ValueError("diluted_shares 必须为正")
    if inputs.forecast_years < 1:
        raise ValueError("forecast_years 至少为 1")
    if inputs.wacc <= inputs.perpetuity_growth:
        raise ValueError(f"WACC ({inputs.wacc:.2%}) 必须大于永续增速 g ({inputs.perpetuity_growth:.2%})")
    if inputs.sales_to_capital <= 0:
        raise ValueError("sales_to_capital 必须为正")
    if not (0.0 <= inputs.effective_tax_rate <= 1.0):
        raise ValueError(f"effective_tax_rate ({inputs.effective_tax_rate}) 必须在 [0, 1] 内")
    if not (0.0 < inputs.stub_fraction <= 1.0):
        raise ValueError(f"stub_fraction ({inputs.stub_fraction}) 必须在 (0, 1] 内")

