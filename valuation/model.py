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
