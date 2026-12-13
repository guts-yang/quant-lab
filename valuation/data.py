"""估值取数层：公告日对齐、YTD→TTM 换算、行业基准。provider 只给原始帧，换算都在这里。

利润表和现金流量表是年内累计值（YTD）：
- 年报（12-31）的 YTD 就是全年值
- 其他季度的 TTM = 本季 YTD + 上年年报 − 去年同期 YTD
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from core.pit import visible_history
from core.provider import HS300, recent_period_ends
from factors.fundamental.common import CONSOLIDATED_REPORTS, shift_quarter_end
from valuation.assumptions import (
    OPERATING_CASH_RATIO,
    SCENARIO_MIN_SAMPLES,
    CompanyFundamentals,
    DataGap,
    IndustryStats,
    NormalizationDetail,
    cagr,
    equity_reinvestment_rate,
)

# 5 年 CAGR + TTM 需要 6 年出头的季度报告期。
LOOKBACK_QUARTERS = 28
BETA_LOOKBACK_DAYS = int(365 * 2.6)
ANNUAL_MONTH_DAY = (12, 31)


@dataclass(frozen=True)
class ValuationData:
    fundamentals: CompanyFundamentals
    industry: IndustryStats | None
    stock_daily: pd.DataFrame
    index_daily: pd.DataFrame


def visible_frame(frame: pd.DataFrame | None, asof: pd.Timestamp) -> pd.DataFrame:
    """只留 asof 之前已公告的合并报表记录。"""
    return visible_history(frame, asof, allowed_report_types=CONSOLIDATED_REPORTS)


def annual_values(frame: pd.DataFrame, column: str) -> dict[str, dict[int, float]]:
    """每个代码的年度值序列（12-31 报告期）。返回 {code: {year: value}}。"""
    result: dict[str, dict[int, float]] = {}
    if frame is None or frame.empty or column not in frame.columns:
        return result
    for code, group in frame.groupby("ts_code", sort=False):
        series: dict[int, float] = {}
        for _, row in group.iterrows():
            end = row["end_date"]
            if pd.isna(end) or (end.month, end.day) != ANNUAL_MONTH_DAY:
                continue
            value = row[column]
            if pd.notna(value):
                series[int(end.year)] = float(value)
        if series:
            result[str(code)] = series
    return result


def ttm_at(values: dict[pd.Timestamp, float], end: pd.Timestamp) -> float | None:
    """YTD 序列在指定报告期的 TTM。缺任何一个组成部分则返回 None。"""
    end = pd.Timestamp(end).normalize()
    if pd.isna(end) or end not in values:
        return None
    current = values[end]
    if pd.isna(current):
        return None
    if (end.month, end.day) == ANNUAL_MONTH_DAY:
        return float(current)
    prev_fy = pd.Timestamp(end.year - 1, 12, 31)
    prev_same = shift_quarter_end(end, -4)
    if pd.isna(prev_same) or prev_fy not in values or prev_same not in values:
        return None
    fy, same = values[prev_fy], values[prev_same]
    if pd.isna(fy) or pd.isna(same):
        return None
    return float(current + fy - same)


def ttm_per_code(frame: pd.DataFrame, column: str) -> pd.DataFrame:
    """每个代码在最近已公告报告期的 TTM。返回 ts_code、end_date、ttm 三列。"""
    columns = ["ts_code", "end_date", "ttm"]
    if frame is None or frame.empty or column not in frame.columns:
        return pd.DataFrame(columns=columns)
    rows: list[dict[str, object]] = []
    for code, group in frame.groupby("ts_code", sort=False):
        values = _ytd_map(group, column)
        if not values:
            continue
        latest = max(values)
        rows.append({"ts_code": str(code), "end_date": latest, "ttm": ttm_at(values, latest)})
    return pd.DataFrame(rows, columns=columns)


def ttm_growth_per_code(frame: pd.DataFrame, column: str) -> pd.DataFrame:
    """最近 TTM 相对四个季度前 TTM 的同比。基期不为正时记缺失。"""
    columns = ["ts_code", "growth"]
    if frame is None or frame.empty or column not in frame.columns:
        return pd.DataFrame(columns=columns)
    rows: list[dict[str, object]] = []
    for code, group in frame.groupby("ts_code", sort=False):
        values = _ytd_map(group, column)
        if not values:
            continue
        latest = max(values)
        current = ttm_at(values, latest)
        previous = ttm_at(values, shift_quarter_end(latest, -4))
        growth = None
        if current is not None and previous is not None and previous > 0:
            growth = current / previous - 1.0
        rows.append({"ts_code": str(code), "growth": growth})
    return pd.DataFrame(rows, columns=columns)


def company_fundamentals(
    ts_code: str,
    income_visible: pd.DataFrame,
    cashflow_visible: pd.DataFrame,
    instruments: pd.DataFrame,
    daily_basic: pd.DataFrame,
    balance_visible: pd.DataFrame | None = None,
) -> CompanyFundamentals:
    """单票估值所需的全部历史输入，全部来自 asof 前已公告数据。"""
    code = str(ts_code)
    income = income_visible.loc[income_visible["ts_code"].astype(str).eq(code)]
    cashflow = cashflow_visible.loc[cashflow_visible["ts_code"].astype(str).eq(code)]

    revenue_annual = annual_values(income, "total_revenue").get(code, {})
    income_annual = annual_values(income, "n_income_attr").get(code, {})
    ocf_annual = annual_values(cashflow, "ocf").get(code, {})
    capex_annual = annual_values(cashflow, "capex").get(code, {})

    revenue_ttm = _scalar_ttm(income, "total_revenue")
    net_income_ttm = _scalar_ttm(income, "n_income_attr")
    ocf_ttm = _scalar_ttm(cashflow, "ocf")
    capex_ttm = _scalar_ttm(cashflow, "capex")
    fcf_ttm = None
    if ocf_ttm is not None and capex_ttm is not None:
        fcf_ttm = ocf_ttm - capex_ttm

    margin_ttm = _ratio(net_income_ttm, revenue_ttm)
    margin_mean_5y = _margin_mean(income_annual, revenue_annual)
    revenue_cagr = _revenue_cagr(revenue_annual)
    conversion = _fcf_conversion(ocf_annual, capex_annual, income_annual)

    industry = _instrument_industry(instruments, code)
    name = _instrument_name(instruments, code)
    comp_type = _latest_comp_type(income)
    price, total_mv = _market_snapshot(daily_basic, code)
    shares = total_mv / price if total_mv is not None and price else None
    roes, roe_median, roe_gap = _roe_history(balance_visible, code, income_annual)
    reinvestment, reinvestment_year, reinvestment_reason = _company_reinvestment(
        code, cashflow, balance_visible, income_annual
    )
    if reinvestment is None:
        roe_for_growth = roes[max(roes)] if roes else None
        roe_reason = None if roes else roe_gap
    else:
        paired = roes.get(reinvestment_year) if reinvestment_year is not None else None
        if paired is None:
            roe_for_growth = None
            roe_reason = (
                f"{reinvestment_year} 年股权再投资率可以计算，但该年归母净利 / 平均归属母公司股东权益无法计算。"
                "没有改用别的年度 ROE，也没有编造股东权益。"
            )
        else:
            roe_for_growth = paired
            roe_reason = None
    growth_p25, growth_median, growth_p75, growth_samples = _growth_distribution(revenue_annual)
    margin_low, margin_high, margin_samples = _margin_band(income_annual, revenue_annual)
    noa, excess_cash, interest_debt, minority_interest, sales_to_capital = _capital_snapshot(
        balance_visible, code, revenue_annual
    )
    book_equity = _latest_annual(_annual_for_code(balance_visible, code, "equity")) if balance_visible is not None else None
    roe_latest = roes[max(roes)] if roes else None

    # --- 机构级 DCF 历史数据提取 ---
    latest_period_end = _latest_period_label(income)
    oper_cost_ttm = _scalar_ttm(income, "oper_cost")
    gross_margin_ttm = (
        (revenue_ttm - oper_cost_ttm) / revenue_ttm
        if revenue_ttm is not None and oper_cost_ttm is not None and revenue_ttm > 0
        else None
    )
    oper_cost_annual = annual_values(income, "oper_cost").get(code, {})
    gross_margin_5y = _gross_margin_5y(revenue_annual, oper_cost_annual)

    sell_exp_ratio = _expense_ratio_ttm_or_annual(income, "sell_exp", revenue_ttm, revenue_annual, code)
    admin_exp_ratio = _expense_ratio_ttm_or_annual(income, "admin_exp", revenue_ttm, revenue_annual, code)
    rd_exp_ratio = _expense_ratio_ttm_or_annual(income, "rd_exp", revenue_ttm, revenue_annual, code)
    tax_surchg_ratio = _expense_ratio_ttm_or_annual(income, "biz_tax_surchg", revenue_ttm, revenue_annual, code)
    oth_income_ratio = _expense_ratio_ttm_or_annual(income, "oth_income", revenue_ttm, revenue_annual, code)

    ebit_ttm = _ebit_ttm(income)
    ebit_margin_ttm = _ratio(ebit_ttm, revenue_ttm)
    ebit_margin_5y_mean, ebit_margin_5y_min, ebit_margin_5y_max = _ebit_margin_history(income, code, revenue_annual)
    effective_tax_rate_3_5y = _effective_tax_rate_3_5y(income, code)
    normalization = _normalize_base_period(
        income=income,
        revenue_ttm=revenue_ttm,
        reported_ebit=ebit_ttm,
        ebit_margin_5y_mean=ebit_margin_5y_mean,
        effective_tax_rate_3_5y=effective_tax_rate_3_5y,
    )

    da_ttm, intang_amort_ttm, da_annual = _da_history(cashflow, code)
    da_to_revenue_5y = _ratio_mean_5y(da_annual, revenue_annual)
    capex_to_revenue_5y = _ratio_mean_5y(capex_annual, revenue_annual)

    fix_assets_annual = _annual_for_code(balance_visible, code, "fix_assets") if balance_visible is not None else {}
    fix_assets_latest = _latest_annual(fix_assets_annual)
    cip_latest = _latest_annual(_annual_for_code(balance_visible, code, "cip")) if balance_visible is not None else None
    intan_assets_latest = (
        _latest_annual(_annual_for_code(balance_visible, code, "intan_assets")) if balance_visible is not None else None
    )
    use_right_assets_latest = (
        _latest_annual(_annual_for_code(balance_visible, code, "use_right_assets"))
        if balance_visible is not None
        else None
    )
    depr_annual = _annual_for_code(cashflow, code, "depreciation")
    composite_depr_rate = _composite_depr_rate(depr_annual, fix_assets_annual)

    wc_stats = _working_capital_days(balance_visible, code, revenue_annual, oper_cost_annual)

    cash_latest = _latest_annual(_annual_for_code(balance_visible, code, "cash")) if balance_visible is not None else None
    trad_asset_latest = (
        _latest_annual(_annual_for_code(balance_visible, code, "trad_asset")) if balance_visible is not None else None
    )
    lease_liab_latest = (
        _latest_annual(_annual_for_code(balance_visible, code, "lease_liab")) if balance_visible is not None else None
    )
    preferred_perpetual = (
        _latest_annual(_annual_for_code(balance_visible, code, "oth_eqt_tools_p_shr"))
        if balance_visible is not None
        else None
    )
    estimated_liab = (
        _latest_annual(_annual_for_code(balance_visible, code, "estimated_liab"))
        if balance_visible is not None
        else None
    )
    lt_eqt_invest = (
        _latest_annual(_annual_for_code(balance_visible, code, "lt_eqt_invest"))
        if balance_visible is not None
        else None
    )
    hfs_assets = (
        _latest_annual(_annual_for_code(balance_visible, code, "hfs_assets")) if balance_visible is not None else None
    )

    int_exp_ttm = _scalar_ttm(income, "int_exp")
    debt_annual = _annual_for_code(balance_visible, code, "interest_debt") if balance_visible is not None else {}
    actual_borrowing_rate = _actual_borrowing_rate(income, code, int_exp_ttm, debt_annual)
    d_to_e_5y_median = _d_to_e_median(balance_visible, code, debt_annual, total_mv)
    diluted_shares, diluted_shares_source = _diluted_shares(income, shares)

    data_gaps = _collect_data_gaps(
        lease_liab_latest=lease_liab_latest,
        use_right_assets_latest=use_right_assets_latest,
        diluted_shares_source=diluted_shares_source,
        actual_borrowing_rate=actual_borrowing_rate,
        interest_debt=interest_debt,
        composite_depr_rate=composite_depr_rate,
        dso_median=wc_stats["dso_5y_median"],
    )

    return CompanyFundamentals(
        ts_code=code,
        industry=industry,
        comp_type=comp_type,
        price=price,
        total_mv=total_mv,
        shares=shares,
        revenue_ttm=revenue_ttm,
        net_income_ttm=net_income_ttm,
        ocf_ttm=ocf_ttm,
        fcf_ttm=fcf_ttm,
        revenue_cagr_5y=revenue_cagr,
        margin_ttm=margin_ttm,
        margin_mean_5y=margin_mean_5y,
        fcf_conversion=conversion,
        name=name,
        equity_reinvestment_rate=reinvestment,
        reinvestment_reason=reinvestment_reason,
        roe_for_growth=roe_for_growth,
        roe_median=roe_median,
        roe_reason=roe_reason,
        revenue_growth_low=growth_p25,
        revenue_growth_high=growth_p75,
        revenue_growth_samples=growth_samples,
        margin_low=margin_low,
        margin_high=margin_high,
        margin_samples=margin_samples,
        noa=noa,
        excess_cash=excess_cash,
        interest_debt=interest_debt,
        minority_interest=minority_interest,
        nopat_margin=_nopat_margin(income),
        sales_to_capital=sales_to_capital,
        book_equity=book_equity,
        revenue_growth_median=growth_median,
        revenue_growth_p25=growth_p25,
        revenue_growth_p75=growth_p75,
        roe_latest=roe_latest,
        latest_period_end=latest_period_end,
        oper_cost_ttm=oper_cost_ttm,
        gross_margin_ttm=gross_margin_ttm,
        gross_margin_5y=gross_margin_5y,
        sell_exp_ratio=sell_exp_ratio,
        admin_exp_ratio=admin_exp_ratio,
        rd_exp_ratio=rd_exp_ratio,
        tax_surchg_ratio=tax_surchg_ratio,
        oth_income_ratio=oth_income_ratio,
        ebit_ttm=ebit_ttm,
        ebit_margin_ttm=ebit_margin_ttm,
        ebit_margin_5y_mean=ebit_margin_5y_mean,
        ebit_margin_5y_min=ebit_margin_5y_min,
        ebit_margin_5y_max=ebit_margin_5y_max,
        effective_tax_rate_3_5y=effective_tax_rate_3_5y,
        normalization=normalization,
        da_ttm=da_ttm,
        da_to_revenue_5y=da_to_revenue_5y,
        fix_assets_latest=fix_assets_latest,
        cip_latest=cip_latest,
        intan_assets_latest=intan_assets_latest,
        use_right_assets_latest=use_right_assets_latest,
        composite_depr_rate=composite_depr_rate,
        intang_amort_ttm=intang_amort_ttm,
        capex_ttm=capex_ttm,
        capex_to_revenue_5y=capex_to_revenue_5y,
        dso_latest=wc_stats["dso_latest"],
        dso_5y_min=wc_stats["dso_5y_min"],
        dso_5y_median=wc_stats["dso_5y_median"],
        dso_5y_max=wc_stats["dso_5y_max"],
        dio_latest=wc_stats["dio_latest"],
        dio_5y_min=wc_stats["dio_5y_min"],
        dio_5y_median=wc_stats["dio_5y_median"],
        dio_5y_max=wc_stats["dio_5y_max"],
        dpo_latest=wc_stats["dpo_latest"],
        dpo_5y_min=wc_stats["dpo_5y_min"],
        dpo_5y_median=wc_stats["dpo_5y_median"],
        dpo_5y_max=wc_stats["dpo_5y_max"],
        other_op_ca_ratio=wc_stats["other_op_ca_ratio"],
        other_op_cl_ratio=wc_stats["other_op_cl_ratio"],
        nwc_latest=wc_stats["nwc_latest"],
        cash_latest=cash_latest,
        trad_asset_latest=trad_asset_latest,
        lease_liab_latest=lease_liab_latest,
        preferred_perpetual=preferred_perpetual,
        estimated_liab=estimated_liab,
        lt_eqt_invest=lt_eqt_invest,
        hfs_assets=hfs_assets,
        int_exp_ttm=int_exp_ttm,
        actual_borrowing_rate=actual_borrowing_rate,
        d_to_e_5y_median=d_to_e_5y_median,
        diluted_shares=diluted_shares,
        diluted_shares_source=diluted_shares_source,
        data_gaps=data_gaps,
    )


def industry_stats(
    income_visible: pd.DataFrame,
    instruments: pd.DataFrame,
    daily_basic: pd.DataFrame,
    industry: str,
    *,
    min_peers: int = 5,
    cashflow_visible: pd.DataFrame | None = None,
    balance_visible: pd.DataFrame | None = None,
) -> IndustryStats | None:
    """同行业（剔退市）的 TTM 增速、利润率、P/S、P/E、EV/EBITDA、EV/EBIT 与 D/E 中位数。"""
    peers = _listed_peers(instruments, industry)
    if peers.empty:
        return None
    revenue = ttm_per_code(income_visible, "total_revenue").rename(columns={"ttm": "revenue_ttm"})
    net_income = ttm_per_code(income_visible, "n_income_attr").rename(columns={"ttm": "net_income_ttm"})
    growth = ttm_growth_per_code(income_visible, "total_revenue")
    ebit = _ebit_ttm_per_code(income_visible)
    da = _da_ttm_per_code(cashflow_visible)
    balance_snap = _latest_balance_per_code(balance_visible)
    return _build_industry_stats(
        peers,
        revenue,
        net_income,
        growth,
        daily_basic,
        str(industry),
        min_peers=min_peers,
        ebit=ebit,
        da=da,
        balance_snap=balance_snap,
    )


def all_industry_stats(
    income_visible: pd.DataFrame,
    instruments: pd.DataFrame,
    daily_basic: pd.DataFrame,
    *,
    min_peers: int = 5,
    cashflow_visible: pd.DataFrame | None = None,
    balance_visible: pd.DataFrame | None = None,
) -> dict[str, IndustryStats]:
    """一次算完所有行业的横截面统计，口径与 industry_stats 完全一致。"""
    if instruments is None or instruments.empty or "industry" not in instruments.columns:
        return {}
    revenue = ttm_per_code(income_visible, "total_revenue").rename(columns={"ttm": "revenue_ttm"})
    net_income = ttm_per_code(income_visible, "n_income_attr").rename(columns={"ttm": "net_income_ttm"})
    growth = ttm_growth_per_code(income_visible, "total_revenue")
    ebit = _ebit_ttm_per_code(income_visible)
    da = _da_ttm_per_code(cashflow_visible)
    balance_snap = _latest_balance_per_code(balance_visible)
    listed = _listed_all(instruments)
    if listed.empty:
        return {}
    result: dict[str, IndustryStats] = {}
    for industry, peers in listed.groupby(listed["industry"].astype(str), sort=False):
        stats = _build_industry_stats(
            peers,
            revenue,
            net_income,
            growth,
            daily_basic,
            str(industry),
            min_peers=min_peers,
            ebit=ebit,
            da=da,
            balance_snap=balance_snap,
        )
        if stats is not None:
            result[str(industry)] = stats
    return result


def _build_industry_stats(
    peers: pd.DataFrame,
    revenue: pd.DataFrame,
    net_income: pd.DataFrame,
    growth: pd.DataFrame,
    daily_basic: pd.DataFrame,
    industry: str,
    *,
    min_peers: int = 5,
    ebit: pd.DataFrame | None = None,
    da: pd.DataFrame | None = None,
    balance_snap: pd.DataFrame | None = None,
) -> IndustryStats | None:
    if peers.empty:
        return None
    market = daily_basic[["ts_code", "total_mv"]].copy()
    market["ts_code"] = market["ts_code"].astype(str)

    frame = peers[["ts_code"]].merge(revenue[["ts_code", "revenue_ttm"]], on="ts_code", how="left")
    frame = frame.merge(net_income[["ts_code", "net_income_ttm"]], on="ts_code", how="left")
    frame = frame.merge(growth, on="ts_code", how="left").merge(market, on="ts_code", how="left")
    if ebit is not None and not ebit.empty:
        frame = frame.merge(ebit[["ts_code", "ebit_ttm"]], on="ts_code", how="left")
    else:
        frame["ebit_ttm"] = pd.NA
    if da is not None and not da.empty:
        frame = frame.merge(da[["ts_code", "da_ttm"]], on="ts_code", how="left")
    else:
        frame["da_ttm"] = pd.NA
    if balance_snap is not None and not balance_snap.empty:
        frame = frame.merge(balance_snap, on="ts_code", how="left")
    else:
        frame["interest_debt"] = pd.NA
        frame["cash"] = pd.NA
        frame["minority_interest"] = pd.NA

    frame["margin"] = frame["net_income_ttm"] / frame["revenue_ttm"].where(frame["revenue_ttm"] > 0)
    frame["ebit_margin"] = frame["ebit_ttm"] / frame["revenue_ttm"].where(frame["revenue_ttm"] > 0)
    frame["ps"] = frame["total_mv"] / frame["revenue_ttm"].where(frame["revenue_ttm"] > 0)
    frame["pe"] = frame["total_mv"] / frame["net_income_ttm"].where(frame["net_income_ttm"] > 0)

    debt = pd.to_numeric(frame["interest_debt"], errors="coerce").fillna(0.0)
    cash = pd.to_numeric(frame["cash"], errors="coerce").fillna(0.0)
    minority = pd.to_numeric(frame["minority_interest"], errors="coerce").fillna(0.0)
    ev = pd.to_numeric(frame["total_mv"], errors="coerce") + debt + minority - cash
    ebitda = pd.to_numeric(frame["ebit_ttm"], errors="coerce") + pd.to_numeric(frame["da_ttm"], errors="coerce")
    frame["ev_ebitda"] = ev / ebitda.where(ebitda > 0)
    frame["ev_ebit"] = ev / pd.to_numeric(frame["ebit_ttm"], errors="coerce").where(
        pd.to_numeric(frame["ebit_ttm"], errors="coerce") > 0
    )
    frame["d_to_e"] = debt / pd.to_numeric(frame["total_mv"], errors="coerce").where(
        pd.to_numeric(frame["total_mv"], errors="coerce") > 0
    )

    def quantiles(column: str) -> tuple[float | None, float | None, float | None]:
        values = pd.to_numeric(frame[column], errors="coerce").dropna()
        values = values[values > 0] if column in {"ps", "pe", "ev_ebitda", "ev_ebit"} else values
        if len(values) < min_peers:
            return None, None, None
        return float(values.quantile(0.25)), float(values.quantile(0.5)), float(values.quantile(0.75))

    growth_p25, growth_median, growth_p75 = quantiles("growth")
    margin_p25, margin_median, margin_p75 = quantiles("margin")
    ps_p25, ps_median, ps_p75 = quantiles("ps")
    pe_p25, pe_median, pe_p75 = quantiles("pe")
    _, ebit_margin_median, _ = quantiles("ebit_margin")
    _, ev_ebitda_median, _ = quantiles("ev_ebitda")
    _, ev_ebit_median, _ = quantiles("ev_ebit")
    _, d_to_e_median, _ = quantiles("d_to_e")
    return IndustryStats(
        industry=str(industry),
        peers=int(len(frame)),
        growth_median=growth_median,
        growth_p25=growth_p25,
        growth_p75=growth_p75,
        margin_median=margin_median,
        margin_p25=margin_p25,
        margin_p75=margin_p75,
        ps_median=ps_median,
        ps_p25=ps_p25,
        ps_p75=ps_p75,
        pe_median=pe_median,
        pe_p25=pe_p25,
        pe_p75=pe_p75,
        ebit_margin_median=ebit_margin_median,
        ev_ebitda_median=ev_ebitda_median,
        ev_ebit_median=ev_ebit_median,
        d_to_e_median=d_to_e_median,
    )


def load_valuation_inputs(
    provider,
    ts_code: str,
    asof: pd.Timestamp,
    *,
    lookback_quarters: int = LOOKBACK_QUARTERS,
    index_code: str = HS300,
) -> ValuationData:
    """编排取数：报表（按报告期全市场缓存）+ 证券信息 + 市值 + 个股与指数日线。"""
    asof = pd.Timestamp(asof).normalize()
    code = str(ts_code)
    periods = recent_period_ends(asof, n=lookback_quarters)
    income_visible = visible_frame(provider.get_income_statements(periods), asof)
    cashflow_visible = visible_frame(provider.get_cash_flows(periods), asof)
    get_balance = getattr(provider, "get_balance_sheets", None)
    balance_visible = None if get_balance is None else visible_frame(get_balance(periods), asof)
    instruments = provider.get_instruments(asof)
    daily_basic = provider.get_daily_basic(asof)

    fundamentals = company_fundamentals(
        code, income_visible, cashflow_visible, instruments, daily_basic, balance_visible
    )
    industry = None
    if fundamentals.industry:
        industry = industry_stats(
            income_visible,
            instruments,
            daily_basic,
            fundamentals.industry,
            cashflow_visible=cashflow_visible,
            balance_visible=balance_visible,
        )

    beta_start = asof - pd.Timedelta(days=BETA_LOOKBACK_DAYS)
    stock_daily = provider.get_stock_ohlc(code, beta_start, asof)
    index_daily = provider.get_index_daily(index_code, beta_start, asof)
    return ValuationData(fundamentals=fundamentals, industry=industry, stock_daily=stock_daily, index_daily=index_daily)


def _ytd_map(group: pd.DataFrame, column: str) -> dict[pd.Timestamp, float]:
    values: dict[pd.Timestamp, float] = {}
    for _, row in group.iterrows():
        end = row["end_date"]
        if pd.isna(end):
            continue
        value = row[column]
        values[pd.Timestamp(end).normalize()] = float(value) if pd.notna(value) else None
    return {key: value for key, value in values.items() if value is not None}


def _scalar_ttm(frame: pd.DataFrame, column: str) -> float | None:
    table = ttm_per_code(frame, column)
    if table.empty:
        return None
    value = table["ttm"].iloc[0]
    return float(value) if pd.notna(value) else None


def _ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or denominator <= 0:
        return None
    return numerator / denominator


def _margin_mean(income_annual: dict[int, float], revenue_annual: dict[int, float]) -> float | None:
    """最近 5 个年报年度的合计净利率（Σ利润/Σ收入），比逐年平均更抗异常年份。"""
    years = sorted(set(income_annual) & set(revenue_annual))[-5:]
    income = sum(income_annual[year] for year in years)
    revenue = sum(revenue_annual[year] for year in years)
    if not years or revenue <= 0:
        return None
    return income / revenue


def _revenue_cagr(revenue_annual: dict[int, float]) -> float | None:
    years = sorted(revenue_annual)[-6:]
    if len(years) < 2:
        return None
    first, last = years[0], years[-1]
    return cagr(revenue_annual[first], revenue_annual[last], last - first)


def _annual_for_code(frame: pd.DataFrame | None, code: str, column: str) -> dict[int, float]:
    if frame is None or column not in frame.columns:
        return {}
    scoped = frame.loc[frame["ts_code"].astype(str).eq(code)] if "ts_code" in frame.columns else frame
    return annual_values(scoped, column).get(code, {})


def _roe_history(
    balance: pd.DataFrame | None,
    code: str,
    income_annual: dict[int, float],
) -> tuple[dict[int, float], float | None, str | None]:
    """年度 ROE = 归母净利 / 平均归属母公司股东权益。没有权益就不编造。"""
    if balance is None:
        return {}, None, "没有读到资产负债表，归属母公司股东权益无法计算，ROE 无法计算。没有编造股东权益。"
    if "equity" not in balance.columns:
        return {}, None, "资产负债表没有归属母公司股东权益这一列，ROE 无法计算。没有编造股东权益。"
    equity_annual = _annual_for_code(balance, code, "equity")
    roes: dict[int, float] = {}
    for year, profit in income_annual.items():
        if year not in equity_annual or (year - 1) not in equity_annual:
            continue
        average = (equity_annual[year - 1] + equity_annual[year]) / 2.0
        if average <= 0:
            continue
        roes[year] = profit / average
    if not roes:
        if not equity_annual:
            reason = "资产负债表没有可用的归属母公司股东权益，ROE 无法计算。没有编造股东权益。"
        else:
            reason = "有归属母公司股东权益，但凑不出归母净利除以平均股东权益的年度，ROE 无法计算。没有编造股东权益。"
        return {}, None, reason
    median = float(pd.Series(list(roes.values())).median())
    return roes, median, None


def _company_reinvestment(
    code: str,
    cashflow: pd.DataFrame,
    balance: pd.DataFrame | None,
    income_annual: dict[int, float],
) -> tuple[float | None, int | None, str | None]:
    """最近一个三项齐全且归母净利为正的年度。字段不够就返回原因，不另找口径。"""
    net_capex, have_capex = _net_capex_by_year(cashflow, code)
    delta_nwc, have_nwc = _delta_nwc_by_year(cashflow, balance, code)
    net_debt, have_debt = _net_debt_by_year(cashflow, code)
    if not (have_capex and have_nwc and have_debt):
        return None, None, _missing_reinvestment_reason(have_capex, have_nwc, have_debt)
    for year in sorted(set(net_capex) & set(delta_nwc) & set(net_debt), reverse=True):
        rate = equity_reinvestment_rate(income_annual.get(year), net_capex.get(year), delta_nwc.get(year), net_debt.get(year))
        if rate is not None:
            return rate, year, None
    return None, None, "同一年度没有同时具备净资本开支、运营资本变动、净债务发行和正的归母净利，股权再投资率无法计算。不用行业中位数，也不用 2.5%。"


def _net_capex_by_year(cashflow: pd.DataFrame | None, code: str) -> tuple[dict[int, float], bool]:
    if cashflow is not None and "net_capex" in cashflow.columns:
        return _annual_for_code(cashflow, code, "net_capex"), True
    if cashflow is not None and {"capex", "depreciation"} <= set(cashflow.columns):
        capex = _annual_for_code(cashflow, code, "capex")
        depreciation = _annual_for_code(cashflow, code, "depreciation")
        disposal = _annual_for_code(cashflow, code, "disposal") if "disposal" in cashflow.columns else {}
        net = {
            year: capex[year] - depreciation[year] - disposal.get(year, 0.0)
            for year in set(capex) & set(depreciation)
        }
        return net, True
    return {}, False


def _delta_nwc_by_year(
    cashflow: pd.DataFrame | None,
    balance: pd.DataFrame | None,
    code: str,
) -> tuple[dict[int, float], bool]:
    if cashflow is not None and "delta_nwc" in cashflow.columns:
        return _annual_for_code(cashflow, code, "delta_nwc"), True
    if balance is not None and "nwc" in balance.columns:
        levels = _annual_for_code(balance, code, "nwc")
        deltas = {year: level - levels[year - 1] for year, level in levels.items() if year - 1 in levels}
        return deltas, True
    return {}, False


def _net_debt_by_year(cashflow: pd.DataFrame | None, code: str) -> tuple[dict[int, float], bool]:
    if cashflow is not None and "net_debt_issued" in cashflow.columns:
        return _annual_for_code(cashflow, code, "net_debt_issued"), True
    if cashflow is not None and {"debt_issued", "debt_repaid"} <= set(cashflow.columns):
        issued = _annual_for_code(cashflow, code, "debt_issued")
        repaid = _annual_for_code(cashflow, code, "debt_repaid")
        return {year: issued[year] - repaid[year] for year in set(issued) & set(repaid)}, True
    return {}, False


def _missing_reinvestment_reason(have_capex: bool, have_nwc: bool, have_debt: bool) -> str:
    missing: list[str] = []
    if not have_capex:
        missing.append("净资本开支（只有购建长期资产支付的现金不够，还要折旧或处置收回）")
    if not have_nwc:
        missing.append("运营资本变动")
    if not have_debt:
        missing.append("净债务发行")
    joined = "、".join(missing)
    return (
        "股权再投资率 =（净资本开支 + 运营资本变动 − 净债务发行）/ 归母净利。"
        f"缺少{joined}，股权再投资率无法计算。不用行业中位数，也不用 2.5%。"
    )


def _growth_distribution(
    revenue_annual: dict[int, float],
) -> tuple[float | None, float | None, float | None, int]:
    """近五年年度收入增速的第 25 分位、中位数和第 75 分位。样本少于 3 个则留空。"""
    years = sorted(revenue_annual)
    growths: list[float] = []
    for earlier, later in zip(years, years[1:]):
        if later != earlier + 1:
            continue
        base = revenue_annual[earlier]
        if base > 0:
            growths.append(revenue_annual[later] / base - 1.0)
    growths = growths[-5:]
    if len(growths) < SCENARIO_MIN_SAMPLES:
        return None, None, None, len(growths)
    series = pd.Series(growths, dtype="float64")
    return float(series.quantile(0.25)), float(series.median()), float(series.quantile(0.75)), len(growths)


def _latest_annual(values: dict[int, float]) -> float | None:
    if not values:
        return None
    return float(values[max(values)])


def _nopat_margin(income: pd.DataFrame) -> float | None:
    """NOPAT = (营业利润 + 财务费用) × (1 − 所得税/利润总额)。缺一块或税率越界就留空。"""
    operating = _scalar_ttm(income, "operate_profit")
    finance = _scalar_ttm(income, "fin_exp")
    tax = _scalar_ttm(income, "income_tax")
    profit = _scalar_ttm(income, "total_profit")
    revenue = _scalar_ttm(income, "total_revenue")
    if None in {operating, finance, tax, profit, revenue} or profit <= 0 or revenue <= 0:
        return None
    tax_rate = tax / profit
    if tax_rate < 0 or tax_rate > 1:
        return None
    return (operating + finance) * (1.0 - tax_rate) / revenue


def _capital_snapshot(
    balance: pd.DataFrame | None,
    code: str,
    revenue_annual: dict[int, float],
) -> tuple[float | None, float | None, float | None, float | None, float | None]:
    """最近一年的净经营资产、超额现金、有息负债、少数股东权益，以及销售资本比。"""
    if balance is None or "equity" not in balance.columns:
        return None, None, None, None, None
    equity = _annual_for_code(balance, code, "equity")
    if not equity:
        return None, None, None, None, None
    debt = _annual_for_code(balance, code, "interest_debt") if "interest_debt" in balance.columns else {}
    cash = _annual_for_code(balance, code, "cash") if "cash" in balance.columns else {}
    tradable = _annual_for_code(balance, code, "trad_asset") if "trad_asset" in balance.columns else {}
    minority = _annual_for_code(balance, code, "minority_interest") if "minority_interest" in balance.columns else {}
    reported_debt = any(value > 0 for value in debt.values())
    noa_by_year: dict[int, float] = {}
    excess_by_year: dict[int, float] = {}
    debt_by_year: dict[int, float] = {}
    minority_by_year: dict[int, float] = {}
    for year, book in equity.items():
        revenue = revenue_annual.get(year)
        cash_value = _optional_sum(cash.get(year), tradable.get(year))
        if revenue is None or cash_value is None:
            continue
        if year in debt:
            debt_value = debt[year]
        elif reported_debt:
            continue
        else:
            debt_value = 0.0
        minority_value = minority.get(year, 0.0)
        excess = max(0.0, cash_value - OPERATING_CASH_RATIO * revenue)
        noa_by_year[year] = book + minority_value + debt_value - excess
        excess_by_year[year] = excess
        debt_by_year[year] = debt_value
        minority_by_year[year] = minority_value
    if not noa_by_year:
        return None, None, None, None, None
    latest = max(noa_by_year)
    ratios = [
        revenue_annual[year] / noa_by_year[year]
        for year in sorted(noa_by_year)[-5:]
        if year in revenue_annual and noa_by_year[year] > 0 and revenue_annual[year] > 0
    ]
    sales = float(pd.Series(ratios, dtype="float64").median()) if ratios else None
    return noa_by_year[latest], excess_by_year[latest], debt_by_year[latest], minority_by_year[latest], sales


def _optional_sum(left: float | None, right: float | None) -> float | None:
    if left is None and right is None:
        return None
    return float(left or 0.0) + float(right or 0.0)


def _growth_band(revenue_annual: dict[int, float]) -> tuple[float | None, float | None, int]:
    years = sorted(revenue_annual)
    growths: list[float] = []
    for earlier, later in zip(years, years[1:]):
        if later != earlier + 1:
            continue
        base = revenue_annual[earlier]
        if base > 0:
            growths.append(revenue_annual[later] / base - 1.0)
    growths = growths[-5:]
    if len(growths) < SCENARIO_MIN_SAMPLES:
        return None, None, len(growths)
    return min(growths), max(growths), len(growths)


def _margin_band(
    income_annual: dict[int, float],
    revenue_annual: dict[int, float],
) -> tuple[float | None, float | None, int]:
    years = [year for year in sorted(set(income_annual) & set(revenue_annual)) if revenue_annual[year] > 0][-5:]
    margins = [income_annual[year] / revenue_annual[year] for year in years]
    if len(margins) < SCENARIO_MIN_SAMPLES:
        return None, None, len(margins)
    return min(margins), max(margins), len(margins)


def _fcf_conversion(
    ocf_annual: dict[int, float],
    capex_annual: dict[int, float],
    income_annual: dict[int, float],
) -> float | None:
    """最近 5 个年报年度 FCF/归母净利的中位数，只统计利润为正的年份。"""
    ratios: list[float] = []
    for year in sorted(set(ocf_annual) & set(capex_annual) & set(income_annual))[-5:]:
        profit = income_annual[year]
        if profit > 0:
            ratios.append((ocf_annual[year] - capex_annual[year]) / profit)
    if not ratios:
        return None
    return float(pd.Series(ratios).median())


def _instrument_name(instruments: pd.DataFrame, code: str) -> str | None:
    if instruments is None or instruments.empty or "name" not in instruments.columns:
        return None
    row = instruments.loc[instruments["ts_code"].astype(str).eq(code)]
    if row.empty:
        return None
    name = row.iloc[0]["name"]
    if name is None or pd.isna(name):
        return None
    text = str(name).strip()
    return text or None


def _instrument_industry(instruments: pd.DataFrame, code: str) -> str | None:
    if instruments is None or instruments.empty or "industry" not in instruments.columns:
        return None
    row = instruments.loc[instruments["ts_code"].astype(str).eq(code)]
    if row.empty:
        return None
    industry = row.iloc[0]["industry"]
    return str(industry) if industry is not None and pd.notna(industry) else None


def _latest_comp_type(income: pd.DataFrame) -> str | None:
    """公司类型（1 工商业 2 银行 3 保险 4 证券）取最近一期利润表记录。"""
    if income is None or income.empty or "comp_type" not in income.columns:
        return None
    latest = income.sort_values("end_date", kind="mergesort").iloc[-1]
    comp_type = latest.get("comp_type")
    return str(comp_type) if comp_type is not None and pd.notna(comp_type) else None


def _market_snapshot(daily_basic: pd.DataFrame, code: str) -> tuple[float | None, float | None]:
    if daily_basic is None or daily_basic.empty:
        return None, None
    row = daily_basic.loc[daily_basic["ts_code"].astype(str).eq(code)]
    if row.empty:
        return None, None
    record = row.iloc[0]
    price = pd.to_numeric(pd.Series([record.get("close")]), errors="coerce").iloc[0]
    total_mv = pd.to_numeric(pd.Series([record.get("total_mv")]), errors="coerce").iloc[0]
    return (
        float(price) if pd.notna(price) else None,
        float(total_mv) if pd.notna(total_mv) else None,
    )


def _listed_all(instruments: pd.DataFrame) -> pd.DataFrame:
    if instruments is None or instruments.empty or "industry" not in instruments.columns:
        return pd.DataFrame(columns=["ts_code", "industry"])
    frame = instruments.copy()
    listed = frame["list_status"].astype("string").eq("L")
    if "delist_date" in frame.columns:
        listed &= frame["delist_date"].isna()
    listed &= frame["industry"].notna()
    return frame.loc[listed].reset_index(drop=True)


def _listed_peers(instruments: pd.DataFrame, industry: str) -> pd.DataFrame:
    if instruments is None or instruments.empty or "industry" not in instruments.columns:
        return pd.DataFrame(columns=["ts_code"])
    frame = instruments.copy()
    listed = frame["list_status"].astype("string").eq("L")
    if "delist_date" in frame.columns:
        listed &= frame["delist_date"].isna()
    same_industry = frame["industry"].astype("string").eq(str(industry))
    return frame.loc[listed & same_industry].reset_index(drop=True)


# ---------------------------------------------------------------------------
# 机构级 DCF 历史数据提取与基准期正常化辅助函数
# ---------------------------------------------------------------------------

def _latest_period_label(income: pd.DataFrame) -> str | None:
    if income is None or income.empty or "end_date" not in income.columns:
        return None
    ends = pd.to_datetime(income["end_date"], errors="coerce").dropna()
    if ends.empty:
        return None
    return pd.Timestamp(ends.max()).strftime("%Y-%m-%d")


def _gross_margin_5y(revenue_annual: dict[int, float], oper_cost_annual: dict[int, float]) -> float | None:
    years = sorted(set(revenue_annual) & set(oper_cost_annual))[-5:]
    rev = sum(revenue_annual[y] for y in years)
    cost = sum(oper_cost_annual[y] for y in years)
    if not years or rev <= 0:
        return None
    return (rev - cost) / rev


def _expense_ratio_ttm_or_annual(
    income: pd.DataFrame,
    column: str,
    revenue_ttm: float | None,
    revenue_annual: dict[int, float],
    code: str,
) -> float | None:
    if income is None or income.empty or column not in income.columns:
        return None
    val_ttm = _scalar_ttm(income, column)
    if val_ttm is not None and revenue_ttm is not None and revenue_ttm > 0:
        return val_ttm / revenue_ttm
    ann = annual_values(income, column).get(code, {})
    return _ratio_mean_5y(ann, revenue_annual)


def _ratio_mean_5y(numer: dict[int, float], denom: dict[int, float]) -> float | None:
    years = sorted(set(numer) & set(denom))[-5:]
    n_sum = sum(numer[y] for y in years)
    d_sum = sum(denom[y] for y in years)
    if not years or d_sum <= 0:
        return None
    return n_sum / d_sum


def _ebit_ttm(income: pd.DataFrame) -> float | None:
    operating = _scalar_ttm(income, "operate_profit")
    finance = _scalar_ttm(income, "fin_exp")
    if operating is None:
        return None
    if finance is None:
        return operating
    return operating + finance


def _ebit_margin_history(
    income: pd.DataFrame,
    code: str,
    revenue_annual: dict[int, float],
) -> tuple[float | None, float | None, float | None]:
    op_annual = annual_values(income, "operate_profit").get(code, {})
    fin_annual = annual_values(income, "fin_exp").get(code, {})
    years = sorted(set(op_annual) & set(revenue_annual))[-5:]
    margins: list[float] = []
    ebit_sum = 0.0
    rev_sum = 0.0
    for y in years:
        rev = revenue_annual[y]
        if rev <= 0:
            continue
        ebit = op_annual[y] + fin_annual.get(y, 0.0)
        margins.append(ebit / rev)
        ebit_sum += ebit
        rev_sum += rev
    if not margins or rev_sum <= 0:
        return None, None, None
    return ebit_sum / rev_sum, min(margins), max(margins)


def _effective_tax_rate_3_5y(income: pd.DataFrame, code: str) -> float | None:
    """3–5 年平均实际有效税率 = Σ所得税费用 / Σ利润总额（仅统计利润总额为正的年度）。"""
    tax_annual = annual_values(income, "income_tax").get(code, {})
    profit_annual = annual_values(income, "total_profit").get(code, {})
    years = [y for y in sorted(set(tax_annual) & set(profit_annual))[-5:] if profit_annual[y] > 0]
    if years:
        tax_sum = sum(tax_annual[y] for y in years)
        profit_sum = sum(profit_annual[y] for y in years)
        if profit_sum > 0:
            rate = tax_sum / profit_sum
            if 0.0 <= rate <= 1.0:
                return rate
    # 若年报样本不足，退回 TTM 实际有效税率
    tax_ttm = _scalar_ttm(income, "income_tax")
    profit_ttm = _scalar_ttm(income, "total_profit")
    if tax_ttm is not None and profit_ttm is not None and profit_ttm > 0:
        rate = tax_ttm / profit_ttm
        if 0.0 <= rate <= 1.0:
            return rate
    return None


def _normalize_base_period(
    *,
    income: pd.DataFrame,
    revenue_ttm: float | None,
    reported_ebit: float | None,
    ebit_margin_5y_mean: float | None,
    effective_tax_rate_3_5y: float | None,
) -> NormalizationDetail | None:
    """基准期 EBIT 正常化：剔除一次性损益并检验周期位置。"""
    if reported_ebit is None or revenue_ttm is None or revenue_ttm <= 0:
        return None
    notes: list[str] = []
    disp = _scalar_ttm(income, "assets_disp_income")
    non_op_in = _scalar_ttm(income, "non_oper_income")
    non_op_out = _scalar_ttm(income, "non_oper_exp")
    asset_imp = _scalar_ttm(income, "asset_impair_loss")
    credit_imp = _scalar_ttm(income, "credit_impa_loss")

    one_off_gains = 0.0
    one_off_losses = 0.0
    if disp is not None:
        if disp > 0:
            one_off_gains += disp
            notes.append(f"扣减资产处置收益 {disp / 1e8:.2f} 亿")
        elif disp < 0:
            one_off_losses += abs(disp)
            notes.append(f"加回资产处置损失 {abs(disp) / 1e8:.2f} 亿")
    if non_op_in is not None and non_op_in > 0:
        one_off_gains += non_op_in
        notes.append(f"扣减营业外收入 {non_op_in / 1e8:.2f} 亿")
    if non_op_out is not None and non_op_out > 0:
        one_off_losses += non_op_out
        notes.append(f"加回营业外支出 {non_op_out / 1e8:.2f} 亿")
    # CAS 2019+ 资产/信用减值损失列报为负数，加回绝对值
    if asset_imp is not None and asset_imp < 0:
        one_off_losses += abs(asset_imp)
        notes.append(f"加回资产减值损失 {abs(asset_imp) / 1e8:.2f} 亿")
    if credit_imp is not None and credit_imp < 0:
        one_off_losses += abs(credit_imp)
        notes.append(f"加回信用减值损失 {abs(credit_imp) / 1e8:.2f} 亿")

    ebit_ex_oneoff = reported_ebit - one_off_gains + one_off_losses
    margin_ex_oneoff = ebit_ex_oneoff / revenue_ttm

    cyclical_adjustment = 0.0
    cyclical_adjusted = False
    if ebit_margin_5y_mean is not None and abs(margin_ex_oneoff - ebit_margin_5y_mean) > 0.05:
        target_ebit = revenue_ttm * ebit_margin_5y_mean
        cyclical_adjustment = target_ebit - ebit_ex_oneoff
        cyclical_adjusted = True
        notes.append(
            f"当期剔一次性后 EBIT 率 {margin_ex_oneoff:.1%} 偏离近 5 年均值 {ebit_margin_5y_mean:.1%} 超 5pct，"
            f"按周期正常化调整 {cyclical_adjustment / 1e8:+.2f} 亿"
        )

    normalized_ebit = ebit_ex_oneoff + cyclical_adjustment
    normalized_margin = normalized_ebit / revenue_ttm
    return NormalizationDetail(
        reported_ebit=reported_ebit,
        one_off_gains=one_off_gains,
        one_off_losses=one_off_losses,
        cyclical_adjustment=cyclical_adjustment,
        cyclical_adjusted=cyclical_adjusted,
        normalized_ebit=normalized_ebit,
        normalized_ebit_margin=normalized_margin,
        effective_tax_rate_3_5y=effective_tax_rate_3_5y,
        notes=tuple(notes),
    )


def _da_history(
    cashflow: pd.DataFrame,
    code: str,
) -> tuple[float | None, float | None, dict[int, float]]:
    depr_ttm = _scalar_ttm(cashflow, "depreciation")
    amort_ttm = _scalar_ttm(cashflow, "amort_intang")
    lt_amort_ttm = _scalar_ttm(cashflow, "lt_amort")
    parts_ttm = [v for v in (depr_ttm, amort_ttm, lt_amort_ttm) if v is not None]
    da_ttm = sum(parts_ttm) if parts_ttm else None

    intang_parts = [v for v in (amort_ttm, lt_amort_ttm) if v is not None]
    intang_amort_ttm = sum(intang_parts) if intang_parts else None

    depr_ann = _annual_for_code(cashflow, code, "depreciation")
    amort_ann = _annual_for_code(cashflow, code, "amort_intang")
    lt_ann = _annual_for_code(cashflow, code, "lt_amort")
    all_years = set(depr_ann) | set(amort_ann) | set(lt_ann)
    da_annual: dict[int, float] = {}
    for y in all_years:
        vals = [d[y] for d in (depr_ann, amort_ann, lt_ann) if y in d]
        if vals:
            da_annual[y] = sum(vals)
    return da_ttm, intang_amort_ttm, da_annual


def _composite_depr_rate(depr_annual: dict[int, float], fix_assets_annual: dict[int, float]) -> float | None:
    """综合折旧率 = 当年固定资产折旧 / 期初固定资产净额（近 3–5 年中位数）。"""
    rates: list[float] = []
    for y in sorted(depr_annual)[-5:]:
        begin_fa = fix_assets_annual.get(y - 1)
        if begin_fa is not None and begin_fa > 0 and depr_annual[y] >= 0:
            rate = depr_annual[y] / begin_fa
            if 0.0 < rate < 0.5:
                rates.append(rate)
    if not rates:
        return None
    return float(pd.Series(rates, dtype="float64").median())


def _working_capital_days(
    balance: pd.DataFrame | None,
    code: str,
    revenue_annual: dict[int, float],
    oper_cost_annual: dict[int, float],
) -> dict[str, float | None]:
    empty: dict[str, float | None] = {
        "dso_latest": None,
        "dso_5y_min": None,
        "dso_5y_median": None,
        "dso_5y_max": None,
        "dio_latest": None,
        "dio_5y_min": None,
        "dio_5y_median": None,
        "dio_5y_max": None,
        "dpo_latest": None,
        "dpo_5y_min": None,
        "dpo_5y_median": None,
        "dpo_5y_max": None,
        "other_op_ca_ratio": None,
        "other_op_cl_ratio": None,
        "nwc_latest": None,
    }
    if balance is None or balance.empty:
        return empty
    ar = _annual_for_code(balance, code, "accounts_receiv")
    nr = _annual_for_code(balance, code, "notes_receiv")
    inv = _annual_for_code(balance, code, "inventories")
    prep = _annual_for_code(balance, code, "prepayment")
    oth_rec = _annual_for_code(balance, code, "oth_receiv")
    ap = _annual_for_code(balance, code, "accounts_pay")
    npay = _annual_for_code(balance, code, "notes_pay")
    cl = _annual_for_code(balance, code, "contract_liab")
    adv = _annual_for_code(balance, code, "adv_receipts")
    payroll = _annual_for_code(balance, code, "payroll_payable")
    tax_p = _annual_for_code(balance, code, "taxes_payable")
    oth_pay = _annual_for_code(balance, code, "oth_payable")

    dso_by_year: dict[int, float] = {}
    dio_by_year: dict[int, float] = {}
    dpo_by_year: dict[int, float] = {}
    other_ca_ratios: list[float] = []
    other_cl_ratios: list[float] = []
    nwc_by_year: dict[int, float] = {}

    years = sorted(revenue_annual)[-5:]
    for y in years:
        rev = revenue_annual.get(y)
        cogs = oper_cost_annual.get(y)
        if rev is not None and rev > 0 and y in ar:
            dso_by_year[y] = ar[y] / rev * 365.0
        if cogs is not None and cogs > 0 and y in inv:
            dio_by_year[y] = inv[y] / cogs * 365.0
        if cogs is not None and cogs > 0 and y in ap:
            dpo_by_year[y] = ap[y] / cogs * 365.0

        other_ca = sum(d.get(y, 0.0) for d in (nr, prep, oth_rec))
        other_cl = sum(d.get(y, 0.0) for d in (npay, cl, adv, payroll, tax_p, oth_pay))
        if rev is not None and rev > 0:
            if any(y in d for d in (nr, prep, oth_rec)):
                other_ca_ratios.append(other_ca / rev)
            if any(y in d for d in (npay, cl, adv, payroll, tax_p, oth_pay)):
                other_cl_ratios.append(other_cl / rev)
        if y in ar or y in inv or y in ap:
            nwc_by_year[y] = (
                ar.get(y, 0.0) + inv.get(y, 0.0) + other_ca - ap.get(y, 0.0) - other_cl
            )

    def _stats(series_map: dict[int, float]) -> tuple[float | None, float | None, float | None, float | None]:
        if not series_map:
            return None, None, None, None
        vals = pd.Series(list(series_map.values()), dtype="float64")
        latest = series_map[max(series_map)]
        return float(latest), float(vals.min()), float(vals.median()), float(vals.max())

    dso_l, dso_min, dso_med, dso_max = _stats(dso_by_year)
    dio_l, dio_min, dio_med, dio_max = _stats(dio_by_year)
    dpo_l, dpo_min, dpo_med, dpo_max = _stats(dpo_by_year)
    return {
        "dso_latest": dso_l,
        "dso_5y_min": dso_min,
        "dso_5y_median": dso_med,
        "dso_5y_max": dso_max,
        "dio_latest": dio_l,
        "dio_5y_min": dio_min,
        "dio_5y_median": dio_med,
        "dio_5y_max": dio_max,
        "dpo_latest": dpo_l,
        "dpo_5y_min": dpo_min,
        "dpo_5y_median": dpo_med,
        "dpo_5y_max": dpo_max,
        "other_op_ca_ratio": float(pd.Series(other_ca_ratios).median()) if other_ca_ratios else None,
        "other_op_cl_ratio": float(pd.Series(other_cl_ratios).median()) if other_cl_ratios else None,
        "nwc_latest": float(nwc_by_year[max(nwc_by_year)]) if nwc_by_year else None,
    }


def _actual_borrowing_rate(
    income: pd.DataFrame,
    code: str,
    int_exp_ttm: float | None,
    debt_annual: dict[int, float],
) -> float | None:
    """实际平均借款利率 Rd = 利息费用 / 期初期末平均有息负债。"""
    if not debt_annual:
        return None
    years = sorted(debt_annual)
    latest = years[-1]
    if latest - 1 in debt_annual:
        avg_debt = (debt_annual[latest] + debt_annual[latest - 1]) / 2.0
    else:
        avg_debt = debt_annual[latest]
    if avg_debt <= 0:
        return None
    int_exp = int_exp_ttm
    if int_exp is None:
        int_ann = annual_values(income, "int_exp").get(code, {})
        int_exp = int_ann.get(latest)
    if int_exp is None or int_exp <= 0:
        return None
    rate = int_exp / avg_debt
    if 0.005 <= rate <= 0.25:
        return float(rate)
    return None


def _d_to_e_median(
    balance: pd.DataFrame | None,
    code: str,
    debt_annual: dict[int, float],
    total_mv: float | None,
) -> float | None:
    """近 3–5 年有息负债 / 归母净资产（或市值）中位数，用作单票回退目标资本结构。"""
    if balance is None or not debt_annual:
        return None
    if total_mv is not None and total_mv > 0:
        latest_debt = debt_annual[max(debt_annual)]
        if latest_debt >= 0:
            return float(latest_debt / total_mv)
    equity_ann = _annual_for_code(balance, code, "equity")
    ratios = [
        debt_annual[y] / equity_ann[y]
        for y in sorted(set(debt_annual) & set(equity_ann))[-5:]
        if equity_ann[y] > 0 and debt_annual[y] >= 0
    ]
    return float(pd.Series(ratios, dtype="float64").median()) if ratios else None


def _diluted_shares(income: pd.DataFrame, basic_shares: float | None) -> tuple[float | None, str | None]:
    """用最近期 basic_eps / diluted_eps 推算摊薄股本；无稀释差异时沿用基本股本。"""
    if basic_shares is None or basic_shares <= 0:
        return None, None
    if income is None or income.empty or "basic_eps" not in income.columns or "diluted_eps" not in income.columns:
        return basic_shares, "基本股本（缺少 diluted_eps 字段）"
    valid = income.dropna(subset=["basic_eps", "diluted_eps"]).sort_values("end_date", kind="mergesort")
    if valid.empty:
        return basic_shares, "基本股本（未披露 diluted_eps）"
    row = valid.iloc[-1]
    b_eps = float(row["basic_eps"])
    d_eps = float(row["diluted_eps"])
    if b_eps > 0 and d_eps > 0 and d_eps < b_eps:
        ratio = b_eps / d_eps
        return float(basic_shares * ratio), f"按最新期基本/稀释 EPS ({b_eps:.4f}/{d_eps:.4f}) 推算摊薄股本"
    return basic_shares, "基本股本（最新期 diluted_eps 与 basic_eps 无稀释差）"


def _collect_data_gaps(
    *,
    lease_liab_latest: float | None,
    use_right_assets_latest: float | None,
    diluted_shares_source: str | None,
    actual_borrowing_rate: float | None,
    interest_debt: float | None,
    composite_depr_rate: float | None,
    dso_median: float | None,
) -> tuple[DataGap, ...]:
    """按硬约束显式列出 Tushare 报表层无法覆盖的附注数据缺口，不编造估算。"""
    gaps: list[DataGap] = [
        DataGap(
            item="受限资金 / 质押存款",
            note_ref="年报附注「货币资金」",
            impact="EV→股权价值桥中的货币资金未扣减受限资金",
        ),
        DataGap(
            item="股权激励费用（SBC）",
            note_ref="年报附注「股份支付」",
            impact="FCFF 未单独加回非现金 SBC，依赖稀释 EPS/股本口径处理稀释",
        ),
        DataGap(
            item="期权 / RSU / 可转债库藏股明细",
            note_ref="年报附注「每股收益与股份支付」",
            impact=f"当前股本口径：{diluted_shares_source or '基本股本'}，未逐项按库藏股法重算",
        ),
        DataGap(
            item="未提足养老金负债 / 重大未决诉讼",
            note_ref="年报附注「应付职工薪酬」与「或有事项」",
            impact="股权价值桥仅扣减表内预计负债，未含表外或有负债",
        ),
        DataGap(
            item="税收优惠到期日（分段税率）",
            note_ref="年报附注「税项」",
            impact="预测期沿用近 3–5 年平均实际有效税率，未按到期日分段",
        ),
        DataGap(
            item="TAM × 市占率 / 产品线销量 × ASP 拆解",
            note_ref="年报「管理层讨论与分析」",
            impact="收入预测采用历史增速中位数向永续增速衰减，未做分产品线量价拆解",
        ),
    ]
    if lease_liab_latest is None:
        gaps.append(
            DataGap(
                item="租赁负债（CAS21/IFRS16）",
                note_ref="年报附注「租赁负债」",
                impact="Tushare 资产负债表该科目为空，有息负债中未单独计入租赁负债",
            )
        )
    if use_right_assets_latest is None:
        gaps.append(
            DataGap(
                item="使用权资产折旧",
                note_ref="年报附注「使用权资产」",
                impact="D&A 仅取表内固定资产折旧与无形资产摊销",
            )
        )
    if interest_debt is not None and interest_debt > 0 and actual_borrowing_rate is None:
        gaps.append(
            DataGap(
                item="实际平均借款利率（利息费用）",
                note_ref="年报附注「财务费用—利息费用」",
                impact="表内缺利息费用明细，税前 Rd 改用 Rf + 默认信用利差（显式假设）",
            )
        )
    if composite_depr_rate is None:
        gaps.append(
            DataGap(
                item="固定资产综合折旧率",
                note_ref="年报附注「固定资产」",
                impact="表内缺期初固定资产净额或折旧明细，D&A 降级使用历史 D&A/收入 比率",
            )
        )
    if dso_median is None:
        gaps.append(
            DataGap(
                item="营运资本周转天数（DSO/DIO/DPO）",
                note_ref="年报资产负债表「应收账款/存货/应付账款」",
                impact="缺少明细时 ΔNWC 降级为历史经营性营运资本占比",
            )
        )
    return tuple(gaps)


def _ebit_ttm_per_code(income_visible: pd.DataFrame) -> pd.DataFrame:
    cols = ["ts_code", "ebit_ttm"]
    if income_visible is None or income_visible.empty or "operate_profit" not in income_visible.columns:
        return pd.DataFrame(columns=cols)
    op = ttm_per_code(income_visible, "operate_profit").rename(columns={"ttm": "operate_profit"})
    if "fin_exp" in income_visible.columns:
        fin = ttm_per_code(income_visible, "fin_exp").rename(columns={"ttm": "fin_exp"})
        merged = op[["ts_code", "operate_profit"]].merge(fin[["ts_code", "fin_exp"]], on="ts_code", how="left")
        merged["ebit_ttm"] = merged["operate_profit"] + merged["fin_exp"].fillna(0.0)
    else:
        merged = op[["ts_code", "operate_profit"]].copy()
        merged["ebit_ttm"] = merged["operate_profit"]
    return merged[cols]


def _da_ttm_per_code(cashflow_visible: pd.DataFrame | None) -> pd.DataFrame:
    cols = ["ts_code", "da_ttm"]
    if cashflow_visible is None or cashflow_visible.empty or "depreciation" not in cashflow_visible.columns:
        return pd.DataFrame(columns=cols)
    depr = ttm_per_code(cashflow_visible, "depreciation").rename(columns={"ttm": "depreciation"})
    frame = depr[["ts_code", "depreciation"]].copy()
    total = frame["depreciation"]
    for col in ("amort_intang", "lt_amort"):
        if col in cashflow_visible.columns:
            part = ttm_per_code(cashflow_visible, col).rename(columns={"ttm": col})
            frame = frame.merge(part[["ts_code", col]], on="ts_code", how="left")
            total = total + frame[col].fillna(0.0)
    frame["da_ttm"] = total
    return frame[cols]


def _latest_balance_per_code(balance_visible: pd.DataFrame | None) -> pd.DataFrame:
    cols = ["ts_code", "interest_debt", "cash", "minority_interest"]
    if balance_visible is None or balance_visible.empty or "ts_code" not in balance_visible.columns:
        return pd.DataFrame(columns=cols)
    ordered = balance_visible.sort_values("end_date", kind="mergesort")
    latest = ordered.groupby("ts_code", sort=False).last().reset_index()
    out = pd.DataFrame({"ts_code": latest["ts_code"].astype(str)})
    for col in ("interest_debt", "cash", "minority_interest"):
        out[col] = latest[col] if col in latest.columns else pd.NA
    return out[cols]

