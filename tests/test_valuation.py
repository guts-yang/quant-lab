"""DCF 引擎、假设推导和 PIT 对齐的合成数据测试。不访问网络。"""

import json
import math

import pandas as pd
import pytest

from valuation.assumptions import (
    CompanyFundamentals,
    IndustryStats,
    ValuationConfig,
    derive_base_inputs,
    derive_scenarios,
    equity_reinvestment_rate,
    fundamental_growth,
    select_template,
)
from valuation.fallbacks import STATUS_APPROVED, STATUS_PENDING
from valuation.data import annual_values, company_fundamentals, ttm_at, ttm_growth_per_code, ttm_per_code, visible_frame
from valuation.discount import cost_of_equity, estimate_beta
from valuation.history import align_history, announcement_dates, build_history, valuation_knots
from valuation.model import (
    DcfInputs,
    average_growth,
    dcf_value,
    growth_path,
    margin_path,
    reverse_dcf,
    sensitivity_grid,
    value_operating,
)
from valuation.scenario import forecast_table, security_label, value_derived


def _inputs(**overrides) -> DcfInputs:
    base = {
        "revenue_base": 100.0,
        "growth_start": 0.10,
        "growth_terminal": 0.10,
        "margin_start": 0.10,
        "margin_terminal": 0.10,
        "cash_conversion": 1.0,
        "forecast_years": 2,
        "discount_rate": 0.10,
        "exit_multiple": 1.0,
        "exit_basis": "ps",
        "shares": 10.0,
    }
    return DcfInputs(**{**base, **overrides})


def test_growth_path_is_linear_between_endpoints():
    assert growth_path(0.2, 0.0, 3) == [pytest.approx(0.2), pytest.approx(0.1), pytest.approx(0.0)]
    assert growth_path(0.15, 0.03, 1) == [pytest.approx(0.15)]
    with pytest.raises(ValueError):
        growth_path(0.1, 0.0, 0)


def test_margin_path_starts_at_start_and_lands_on_terminal():
    path = margin_path(0.5, 0.4, 5)
    assert path[0] == pytest.approx(0.5)  # 第 1 年等于起点
    assert path[-1] == pytest.approx(0.4)  # 第 N 年等于终值
    assert len(path) == 5


def test_security_label_leads_with_the_company_name():
    assert security_label("中际旭创", "300308.SZ") == "中际旭创（300308.SZ）"
    assert security_label(None, "300308.SZ") == "300308.SZ"
    assert security_label("  ", "300308.SZ") == "300308.SZ"


def test_forecast_table_stacks_three_scenarios_and_keeps_base_numbers():
    bear = dcf_value(_inputs(growth_start=0.05))
    base = dcf_value(_inputs())
    bull = dcf_value(_inputs(growth_start=0.20))
    table = forecast_table({"base": base, "bull": bull, "bear": bear})
    assert list(table["scenario"].drop_duplicates()) == ["bear", "base", "bull"]
    base_rows = table.loc[table["scenario"].eq("base")].reset_index(drop=True)
    assert list(base_rows["revenue"]) == pytest.approx(list(base.projection["revenue"]))
    assert "scenario" in table.columns


def test_dcf_value_matches_hand_computation_gordon():
    # 收入 100，增速 10% 不变，净利率 10%，转换率 1，两年，折现率 10%，10 股。
    # 默认终值用 Gordon 永续：稳定期再投资率 = g/ROE = 0.03/0.10 = 30%，稳定现金转换 = 70%。
    # FCFE1 = 110×0.1×1 = 11，FCFE2 = 121×0.1×1 = 12.1
    # TV = 121×1.03×0.10×0.70 / (0.10-0.03) = 121×1.03×0.07/0.07 = 121×1.03 = 124.63
    inputs = _inputs(perpetuity_growth=0.03, stable_roe=0.10)
    result = dcf_value(inputs)
    expected_pv_explicit = 11 / 1.1 + 12.1 / 1.21
    expected_tv = 121.0 * 1.03 * 0.10 * 0.70 / 0.07
    expected_equity = expected_pv_explicit + expected_tv / 1.21
    assert result.pv_explicit == pytest.approx(expected_pv_explicit)
    assert result.terminal_value == pytest.approx(expected_tv)
    assert result.equity_value == pytest.approx(expected_equity)
    assert result.per_share == pytest.approx(expected_equity / 10)


def test_pe_exit_basis_uses_net_income():
    result = dcf_value(_inputs(terminal_method="multiple", exit_basis="pe", exit_multiple=8.0))
    assert result.terminal_value == pytest.approx(12.1 * 8.0)


def test_gordon_terminal_requires_discount_above_growth():
    result = dcf_value(_inputs(terminal_method="gordon", perpetuity_growth=0.03, stable_roe=0.10))
    # 稳定期现金转换 = 1 - 0.03/0.10 = 0.70
    assert result.terminal_value == pytest.approx(121.0 * 1.03 * 0.10 * 0.70 / 0.07)
    with pytest.raises(ValueError):
        dcf_value(_inputs(terminal_method="gordon", perpetuity_growth=0.10))


def test_gordon_zero_terminal_when_margin_nonpositive():
    # 终值净利率非正时，永续生意不可持续，终值按 0 计。
    result = dcf_value(_inputs(margin_terminal=-0.01, terminal_method="gordon"))
    assert result.terminal_value == 0.0
    assert result.terminal_warning is not None


def test_invalid_inputs_raise():
    with pytest.raises(ValueError):
        dcf_value(_inputs(shares=0))
    with pytest.raises(ValueError):
        dcf_value(_inputs(revenue_base=-1))
    with pytest.raises(ValueError):
        dcf_value(_inputs(exit_basis="ev"))


def test_reverse_dcf_recovers_implied_growth():
    target = _inputs(growth_start=0.25, growth_terminal=0.03, forecast_years=7)
    price = dcf_value(target).per_share
    implied = reverse_dcf(_inputs(growth_start=0.0, growth_terminal=0.03, forecast_years=7), price)
    assert implied.converged
    assert implied.growth_start == pytest.approx(0.25, abs=1e-6)
    assert implied.per_share == pytest.approx(price, rel=1e-6)


def test_reverse_dcf_flags_unconverged_at_boundary():
    implied = reverse_dcf(_inputs(), price=1e9)
    assert not implied.converged


def test_sensitivity_moves_the_right_direction():
    grid = sensitivity_grid(_inputs(), growth_deltas=(-0.05, 0.0, 0.05), discount_deltas=(-0.01, 0.0, 0.01))
    center = grid.loc[0.10, 0.10]
    assert grid.loc[0.10, 0.15] > center  # 增速越高价值越大
    assert grid.loc[0.11, 0.10] < center  # 折现率越高价值越小
    assert center == pytest.approx(dcf_value(_inputs()).per_share)


def _fundamentals(**overrides) -> CompanyFundamentals:
    base = {
        "ts_code": "600519.SH",
        "industry": "白酒",
        "comp_type": "1",
        "price": 100.0,
        "total_mv": 1e11,
        "shares": 1e9,
        "revenue_ttm": 5e10,
        "net_income_ttm": 2.5e10,
        "ocf_ttm": 2.6e10,
        "fcf_ttm": 2.2e10,
        "revenue_cagr_5y": 0.20,
        "margin_ttm": 0.50,
        "margin_mean_5y": 0.45,
        "fcf_conversion": 0.88,
    }
    return CompanyFundamentals(**{**base, **overrides})


def _industry(**overrides) -> IndustryStats:
    base = {
        "industry": "白酒",
        "peers": 12,
        "growth_median": 0.10,
        "growth_p25": 0.05,
        "growth_p75": 0.18,
        "margin_median": 0.30,
        "margin_p25": 0.20,
        "margin_p75": 0.40,
        "ps_median": 4.0,
        "ps_p25": 2.5,
        "ps_p75": 6.0,
        "pe_median": 15.0,
        "pe_p25": 10.0,
        "pe_p75": 22.0,
    }
    return IndustryStats(**{**base, **overrides})


def _complete(**overrides) -> CompanyFundamentals:
    """清洁盈余模型所需的公司数都齐。"""
    fields = {
        "equity_reinvestment_rate": 0.50,
        "roe_for_growth": 0.20,
        "roe_median": 0.15,
        "roe_latest": 0.20,
        "revenue_growth_low": 0.02,
        "revenue_growth_high": 0.18,
        "revenue_growth_p25": 0.02,
        "revenue_growth_p75": 0.18,
        "revenue_growth_median": 0.10,
        "revenue_growth_samples": 4,
        "margin_low": 0.20,
        "margin_high": 0.55,
        "margin_samples": 4,
        "nopat_margin": 0.20,
        "noa": 2.5e10,
        "sales_to_capital": 2.0,
        "excess_cash": 1.0e9,
        "interest_debt": 0.0,
        "minority_interest": 0.0,
        "book_equity": 2.0e10,
    }
    fields.update(overrides)
    return _fundamentals(**fields)


def test_industry_median_does_not_enter_growth_or_margin():
    config = ValuationConfig()
    inputs = derive_base_inputs(_complete(revenue_growth_median=0.12), _industry(), 0.10, config)
    assert inputs.growth_start == pytest.approx(0.12)
    assert inputs.growth_start != pytest.approx(0.10)
    assert inputs.margin_start == pytest.approx(0.20)
    assert inputs.margin_terminal == pytest.approx(min(1.0, 0.10 / 2.0))
    assert inputs.template == "fcff"
    assert inputs.complete
    assert inputs.exit_basis == "ps"


def test_estimates_do_not_blend_into_company_growth():
    inputs = derive_base_inputs(_complete(), _industry(), 0.10, ValuationConfig(), {"revenue_growth_next": 0.21})
    assert inputs.growth_start == pytest.approx(0.10)
    assert inputs.growth_start != pytest.approx(0.21)


def test_financial_template_uses_residual_income():
    fundamentals = _complete(comp_type="2", roe_latest=0.10, roe_median=0.10, book_equity=5.0e10, shares=1.0e9)
    assert select_template(fundamentals) == "rim"
    inputs = derive_base_inputs(fundamentals, _industry(), 0.10, ValuationConfig())
    assert inputs.template == "rim"
    assert inputs.cash_conversion is None
    assert inputs.exit_basis == "pe"
    assert inputs.complete
    from valuation.scenario import value_derived

    assert value_derived(inputs).per_share == pytest.approx(50.0)


def test_scenarios_use_company_history_not_global_multiples():
    fundamentals = _complete(revenue_growth_p75=0.96)
    config = ValuationConfig()
    base = derive_base_inputs(fundamentals, _industry(), 0.10, config)
    scenarios = derive_scenarios(base, fundamentals, config, _industry())
    assert scenarios["base"].growth_start == pytest.approx(0.10)
    assert scenarios["bear"].growth_start == pytest.approx(0.02)
    assert scenarios["bull"].growth_start == pytest.approx(0.30)
    assert scenarios["bull"].growth_start != pytest.approx(0.96)
    assert scenarios["bear"].discount_rate == pytest.approx(0.115)
    assert scenarios["bull"].discount_rate == pytest.approx(0.09)


def test_bull_discount_cannot_cross_the_floor():
    fundamentals = _complete()
    base = derive_base_inputs(fundamentals, None, 0.06, ValuationConfig())
    scenarios = derive_scenarios(base, fundamentals, ValuationConfig(), None)
    assert scenarios["base"].discount_rate == pytest.approx(0.06)
    assert scenarios["bull"].discount_rate == pytest.approx(0.06)


def test_terminal_margin_fades_toward_the_cost_of_capital():
    inputs = derive_base_inputs(_complete(nopat_margin=0.40, sales_to_capital=2.0), _industry(), 0.10, ValuationConfig())
    assert inputs.margin_start == pytest.approx(0.40)
    assert inputs.margin_terminal == pytest.approx(0.05)


def test_missing_industry_keeps_exit_multiple_out_of_the_growth_model():
    inputs = derive_base_inputs(_complete(), None, 0.10, ValuationConfig())
    assert inputs.exit_multiple == pytest.approx(2.0)
    assert inputs.growth_start == pytest.approx(0.10)


def test_historical_cash_conversion_does_not_enter_fcff():
    inputs = derive_base_inputs(_complete(fcf_conversion=1.9), _industry(), 0.10, ValuationConfig())
    assert inputs.cash_conversion is None
    assert inputs.complete


def test_nonpositive_stable_roe_does_not_silently_convert_at_one():
    with pytest.raises(ValueError, match="无法计算"):
        dcf_value(_inputs(stable_roe=-0.01, stable_cash_conversion=None))


def _income_frame() -> pd.DataFrame:
    rows = [
        # 2023 年报：收入 100，归母净利 10（2024-04-01 公告）
        ("600519.SH", "2023-12-31", "2024-04-01", 100.0, 10.0),
        # 2024 一季报 YTD：收入 30（2024-04-25 公告）
        ("600519.SH", "2024-03-31", "2024-04-25", 30.0, 4.0),
        # 2024 中报 YTD：收入 70（2024-08-20 公告）
        ("600519.SH", "2024-06-30", "2024-08-20", 70.0, 9.0),
        # 2023 中报 YTD：收入 60（2023-08-15 公告）
        ("600519.SH", "2023-06-30", "2023-08-15", 60.0, 7.0),
        # 2023 一季报 YTD：收入 25（2023-04-20 公告）
        ("600519.SH", "2023-03-31", "2023-04-20", 25.0, 3.0),
        # 另一家同行业公司
        ("000858.SZ", "2023-12-31", "2024-04-01", 80.0, 8.0),
        ("000858.SZ", "2024-06-30", "2024-08-20", 50.0, 6.0),
        ("000858.SZ", "2023-06-30", "2023-08-15", 45.0, 5.0),
    ]
    frame = pd.DataFrame(rows, columns=["ts_code", "end_date", "ann_date", "total_revenue", "n_income_attr"])
    frame["end_date"] = pd.to_datetime(frame["end_date"])
    frame["ann_date"] = pd.to_datetime(frame["ann_date"])
    frame["report_type"] = "1"
    frame["comp_type"] = "1"
    frame["basic_eps"] = 1.0
    return frame


def test_ttm_at_uses_ytd_plus_fy_minus_same_quarter():
    frame = visible_frame(_income_frame(), pd.Timestamp("2024-09-01"))
    code_frame = frame.loc[frame["ts_code"].eq("600519.SH")]
    values = {row["end_date"]: row["total_revenue"] for _, row in code_frame.iterrows()}
    # 2024H1 TTM = 70 + 100 − 60 = 110
    assert ttm_at(values, pd.Timestamp("2024-06-30")) == pytest.approx(110.0)
    # 年报的 TTM 就是全年
    assert ttm_at(values, pd.Timestamp("2023-12-31")) == pytest.approx(100.0)


def test_ttm_per_code_picks_latest_announced_period():
    frame = visible_frame(_income_frame(), pd.Timestamp("2024-09-01"))
    table = ttm_per_code(frame, "total_revenue")
    row = table.loc[table["ts_code"].eq("600519.SH")].iloc[0]
    assert row["end_date"] == pd.Timestamp("2024-06-30")
    assert row["ttm"] == pytest.approx(110.0)


def test_ttm_growth_compares_four_quarters_back():
    frame = visible_frame(_income_frame(), pd.Timestamp("2024-09-01"))
    growth = ttm_growth_per_code(frame, "total_revenue")
    # 600519：2024H1 TTM 110 对 2023H1 TTM（60+? 2022 年报缺失 → 不可算）
    row = growth.loc[growth["ts_code"].eq("600519.SH")].iloc[0]
    assert pd.isna(row["growth"]) or row["growth"] is None


def test_visible_frame_blocks_announcements_after_asof():
    frame = visible_frame(_income_frame(), pd.Timestamp("2024-05-01"))
    ends = frame.loc[frame["ts_code"].eq("600519.SH"), "end_date"]
    assert pd.Timestamp("2024-06-30") not in set(ends)  # 8 月才公告，5 月看不到
    assert pd.Timestamp("2024-03-31") in set(ends)


def test_annual_values_only_counts_december_periods():
    annual = annual_values(visible_frame(_income_frame(), pd.Timestamp("2024-09-01")), "total_revenue")
    assert annual["600519.SH"] == {2023: 100.0}


def test_company_fundamentals_shares_derived_from_market_cap():
    income = visible_frame(_income_frame(), pd.Timestamp("2024-09-01"))
    cashflow = pd.DataFrame(columns=["ts_code", "ann_date", "end_date", "ocf", "capex", "report_type", "comp_type"])
    instruments = pd.DataFrame(
        {
            "ts_code": ["600519.SH"],
            "list_date": [pd.Timestamp("2001-08-27")],
            "delist_date": [pd.NaT],
            "list_status": ["L"],
            "industry": ["白酒"],
            "name": ["贵州茅台"],
        }
    )
    daily_basic = pd.DataFrame(
        {"ts_code": ["600519.SH"], "trade_date": [pd.Timestamp("2024-08-30")], "close": [20.0], "total_mv": [2.2e10]}
    )
    fundamentals = company_fundamentals("600519.SH", income, cashflow, instruments, daily_basic)
    assert fundamentals.revenue_ttm == pytest.approx(110.0)
    assert fundamentals.margin_ttm == pytest.approx(12.0 / 110.0)  # NI TTM = 9+10−7 = 12
    assert fundamentals.shares == pytest.approx(2.2e10 / 20.0)
    assert fundamentals.industry == "白酒"
    assert fundamentals.name == "贵州茅台"
    assert fundamentals.comp_type == "1"


def _daily(closes: list[float]) -> pd.DataFrame:
    dates = pd.bdate_range("2023-01-02", periods=len(closes))
    return pd.DataFrame({"ts_code": "X", "trade_date": dates, "open": closes, "high": closes, "low": closes, "close": closes})


def test_beta_of_leveraged_index_copy_is_two_before_blume():
    # 日收益有正有负（常数序列会让周收益方差退化到浮点噪声）。
    rets = [0.0005 + 0.002 * math.sin(i / 7.0) for i in range(400)]
    index = _daily([100.0])
    closes = [100.0]
    for r in rets[1:]:
        closes.append(closes[-1] * (1.0 + r))
    index = _daily(closes)
    # 个股日收益恰为指数 2 倍，周收益复利后 beta 仍应接近 2。
    stock_close = [100.0]
    for r in rets[1:]:
        stock_close.append(stock_close[-1] * (1.0 + 2.0 * r))
    stock = _daily(stock_close)
    beta = estimate_beta(stock, index, blume=False)
    assert beta == pytest.approx(2.0, abs=0.05)
    blume = estimate_beta(stock, index, blume=True)
    assert blume == pytest.approx(0.67 * beta + 0.33, abs=0.05)


def test_beta_returns_none_when_history_is_short():
    frame = _daily([10.0 + 0.01 * i for i in range(60)])
    assert estimate_beta(frame, frame) is None


def test_cost_of_equity_is_clamped():
    assert cost_of_equity(0.018, 1.0, 0.055) == pytest.approx(0.073)
    assert cost_of_equity(0.018, 5.0, 0.055) == pytest.approx(0.15)  # 上限
    assert cost_of_equity(0.0, 0.5, 0.01) == pytest.approx(0.06)  # 下限


def test_valuation_knots_keep_the_prior_announcement_and_the_asof():
    dates = pd.to_datetime(["2020-04-30", "2021-08-28", "2024-04-30", "2026-11-16"])
    knots = valuation_knots(dates, pd.Timestamp("2021-11-16"), pd.Timestamp("2026-11-16"))
    assert knots == [
        pd.Timestamp("2021-08-28"),
        pd.Timestamp("2024-04-30"),
        pd.Timestamp("2026-11-16"),
    ]


def test_align_history_leaves_days_before_the_first_value_blank():
    prices = pd.DataFrame({"trade_date": ["2024-01-02", "2024-04-30", "2024-05-06"], "close": [10.0, 11.0, 12.0]})
    knots = pd.DataFrame({"trade_date": ["2024-04-30"], "intrinsic": [8.0]})
    out = align_history(prices, knots)
    assert pd.isna(out.loc[0, "intrinsic"])
    assert out.loc[1, "intrinsic"] == 8.0
    assert out.loc[2, "intrinsic"] == 8.0


def test_equity_reinvestment_rate_uses_net_capex_nwc_and_net_debt():
    rate = equity_reinvestment_rate(net_income=100.0, net_capex=30.0, delta_nwc=20.0, net_debt_issued=10.0)
    assert rate == pytest.approx(0.40)
    assert fundamental_growth(rate, 0.25) == pytest.approx(0.10)
    assert equity_reinvestment_rate(0.0, 30.0, 20.0, 10.0) is None
    assert equity_reinvestment_rate(100.0, None, 20.0, 10.0) is None


def test_missing_sales_to_capital_does_not_produce_official_value():
    inputs = derive_base_inputs(_complete(sales_to_capital=None), _industry(), 0.10, ValuationConfig())
    assert inputs.sales_to_capital is None
    assert not inputs.complete
    assert inputs.to_operating() is None
    item = next(item for item in inputs.pending if item.field == "sales_to_capital")
    assert item.proposed is None
    assert item.status == STATUS_PENDING


def test_negative_conversion_is_not_extrapolated():
    from valuation.model import OperatingInputs, value_operating

    result = value_operating(
        OperatingInputs(
            revenue_base=100.0,
            noa_base=50.0,
            sales_to_capital=2.0,
            margin_start=0.20,
            margin_terminal=0.05,
            growth_start=0.20,
            perpetuity_growth=0.025,
            forecast_years=7,
            discount_rate=0.10,
            excess_cash=0.0,
            interest_debt=0.0,
            minority_interest=0.0,
            shares=10.0,
        )
    )
    conversions = result.projection["fcfe"] / result.projection["net_income"]
    assert conversions.iloc[0] < conversions.iloc[-1]
    assert (conversions < 0).sum() == 0
    assert result.per_share == pytest.approx(result.equity_value / 10.0)


def test_missing_noa_does_not_invent_equity():
    inputs = derive_base_inputs(
        _complete(noa=None, excess_cash=None, book_equity=None, roe_reason="没有读到资产负债表，归属母公司股东权益无法计算。"),
        _industry(),
        0.10,
        ValuationConfig(),
    )
    assert inputs.noa is None
    assert not inputs.complete
    item = next(item for item in inputs.pending if item.field == "noa")
    assert "净经营资产" in item.reason


def test_fallback_is_used_only_after_approval(tmp_path):
    path = tmp_path / "fallback_approvals.json"
    fundamentals = _complete(sales_to_capital=None)
    blocked = derive_base_inputs(fundamentals, _industry(), 0.10, ValuationConfig(), approvals_path=path)
    assert blocked.sales_to_capital is None
    assert not blocked.complete

    path.write_text(
        json.dumps({"approvals": [{"ts_code": "600519.SH", "field": "sales_to_capital", "value": 2.0}]}),
        encoding="utf-8",
    )
    released = derive_base_inputs(fundamentals, _industry(), 0.10, ValuationConfig(), approvals_path=path)
    assert released.sales_to_capital == pytest.approx(2.0)
    assert released.complete
    item = next(item for item in released.fallbacks if item.field == "sales_to_capital")
    assert item.status == STATUS_APPROVED
    assert item.approved_value == pytest.approx(2.0)


def test_fcff_matches_residual_operating_income():
    config = ValuationConfig(forecast_years=4, perpetuity_growth=0.025)
    fundamentals = _complete(revenue_ttm=100.0, noa=40.0, sales_to_capital=2.5, nopat_margin=0.18, shares=10.0, excess_cash=5.0, interest_debt=8.0, minority_interest=1.0)
    inputs = derive_base_inputs(fundamentals, None, 0.10, config)
    result = value_operating(inputs.to_operating())
    assert result.terminal_warning is None or "不一致" not in result.terminal_warning
    assert result.per_share == pytest.approx(result.equity_value / 10.0)
    assert math.isfinite(result.per_share)


def test_short_history_marks_all_scenarios_uncalculable():
    fundamentals = _complete(revenue_growth_samples=2, revenue_growth_median=0.10, revenue_growth_p25=0.02, revenue_growth_p75=0.18)
    base = derive_base_inputs(fundamentals, _industry(), 0.10, ValuationConfig())
    scenarios = derive_scenarios(base, fundamentals, ValuationConfig(), _industry())
    assert scenarios["base"].growth_start is None
    assert not scenarios["base"].complete
    assert scenarios["bear"].growth_start is None
    assert not scenarios["bear"].complete


def test_balance_sheet_roe_is_used_and_missing_reinvestment_is_not_invented():
    income = _annual_statement(
        "600519.SH",
        [
            ("2022-12-31", "2023-04-01", 100.0, 10.0),
            ("2023-12-31", "2024-04-01", 110.0, 12.0),
            ("2024-12-31", "2025-04-01", 121.0, 13.0),
        ],
        ["total_revenue", "n_income_attr"],
    )
    cashflow = _annual_statement(
        "600519.SH",
        [
            ("2022-12-31", "2023-04-01", 8.0, 2.0),
            ("2023-12-31", "2024-04-01", 9.0, 2.0),
            ("2024-12-31", "2025-04-01", 10.0, 2.0),
        ],
        ["ocf", "capex"],
    )
    balance = _annual_statement(
        "600519.SH",
        [
            ("2022-12-31", "2023-04-01", 100.0),
            ("2023-12-31", "2024-04-01", 120.0),
            ("2024-12-31", "2025-04-01", 140.0),
        ],
        ["equity"],
    )
    instruments = pd.DataFrame(
        {"ts_code": ["600519.SH"], "list_date": [pd.Timestamp("2001-08-27")], "delist_date": [pd.NaT], "list_status": ["L"], "industry": ["白酒"], "name": ["贵州茅台"]}
    )
    daily_basic = pd.DataFrame({"ts_code": ["600519.SH"], "trade_date": [pd.Timestamp("2025-04-30")], "close": [20.0], "total_mv": [2000.0]})
    fundamentals = company_fundamentals("600519.SH", income, cashflow, instruments, daily_basic, balance)
    # 2024 ROE = 13 / ((120+140)/2) = 0.1；2023 ROE = 12 / ((100+120)/2) = 0.10909
    assert fundamentals.roe_for_growth == pytest.approx(13.0 / 130.0)
    assert fundamentals.roe_median == pytest.approx(pd.Series([12.0 / 110.0, 13.0 / 130.0]).median())
    assert fundamentals.equity_reinvestment_rate is None
    assert "净资本开支" in fundamentals.reinvestment_reason
    assert "2.5%" in fundamentals.reinvestment_reason
    inputs = derive_base_inputs(fundamentals, None, 0.10, ValuationConfig())
    assert inputs.growth_start is None
    assert inputs.noa is None
    assert not inputs.complete


def test_blank_interest_debt_is_zero_and_base_can_be_valued():
    income = _annual_statement(
        "600519.SH",
        [
            ("2021-12-31", "2022-04-01", 100.0, 20.0, 18.0, 1.0, 4.0, 20.0),
            ("2022-12-31", "2023-04-01", 110.0, 22.0, 20.0, 1.0, 4.4, 22.0),
            ("2023-12-31", "2024-04-01", 121.0, 24.0, 22.0, 1.0, 4.8, 24.0),
            ("2024-12-31", "2025-04-01", 133.1, 26.0, 24.0, 1.0, 5.2, 26.0),
        ],
        ["total_revenue", "n_income_attr", "operate_profit", "fin_exp", "income_tax", "total_profit"],
    )
    balance = _annual_statement(
        "600519.SH",
        [
            ("2021-12-31", "2022-04-01", 80.0, 10.0),
            ("2022-12-31", "2023-04-01", 80.0, 10.0),
            ("2023-12-31", "2024-04-01", 80.0, 10.0),
            ("2024-12-31", "2025-04-01", 80.0, 10.0),
        ],
        ["equity", "cash"],
    )
    instruments = pd.DataFrame(
        {"ts_code": ["600519.SH"], "list_date": [pd.Timestamp("2001-08-27")], "delist_date": [pd.NaT], "list_status": ["L"], "industry": ["白酒"], "name": ["贵州茅台"]}
    )
    daily_basic = pd.DataFrame({"ts_code": ["600519.SH"], "trade_date": [pd.Timestamp("2025-04-30")], "close": [20.0], "total_mv": [2000.0]})
    cashflow = _annual_statement("600519.SH", [("2024-12-31", "2025-04-01", None, None)], ["debt_issued", "debt_repaid"])
    fundamentals = company_fundamentals("600519.SH", income, cashflow, instruments, daily_basic, balance)
    assert fundamentals.interest_debt == pytest.approx(0.0)
    assert fundamentals.noa is not None and fundamentals.noa > 0
    inputs = derive_base_inputs(fundamentals, None, 0.10, ValuationConfig())
    assert inputs.complete
    assert value_derived(inputs).per_share is not None


def _annual_statement(code: str, rows: list[tuple], value_columns: list[str]) -> pd.DataFrame:
    records = []
    for row in rows:
        end, ann, *values = row
        record = {
            "ts_code": code,
            "end_date": pd.Timestamp(end),
            "ann_date": pd.Timestamp(ann),
            "report_type": "1",
            "comp_type": "1",
        }
        for name, value in zip(value_columns, values, strict=True):
            record[name] = value
        records.append(record)
    return pd.DataFrame(records)


def test_component_cash_flow_produces_fundamental_growth():
    income = _annual_statement(
        "600941.SH",
        [("2023-12-31", "2024-04-01", 100.0, 10.0), ("2024-12-31", "2025-04-01", 110.0, 20.0)],
        ["total_revenue", "n_income_attr"],
    )
    cashflow = _annual_statement(
        "600941.SH",
        [("2023-12-31", "2024-04-01", 8.0, 1.0, 0.0, 0.0, 0.0, 0.0), ("2024-12-31", "2025-04-01", 10.0, 4.0, 1.0, 3.0, 2.0, 1.0)],
        ["capex", "depreciation", "disposal", "delta_nwc", "debt_issued", "debt_repaid"],
    )
    balance = _annual_statement(
        "600941.SH",
        [("2023-12-31", "2024-04-01", 80.0), ("2024-12-31", "2025-04-01", 120.0)],
        ["equity"],
    )
    instruments = pd.DataFrame(
        {"ts_code": ["600941.SH"], "list_date": [pd.Timestamp("1997-10-23")], "delist_date": [pd.NaT], "list_status": ["L"], "industry": ["电信运营"], "name": ["中国移动"]}
    )
    daily_basic = pd.DataFrame({"ts_code": ["600941.SH"], "trade_date": [pd.Timestamp("2025-04-30")], "close": [100.0], "total_mv": [1000.0]})
    fundamentals = company_fundamentals("600941.SH", income, cashflow, instruments, daily_basic, balance)
    # 净资本开支 = 10 − 4 − 1 = 5；再投资率 = (5 + 3 − 1) / 20 = 0.35；ROE = 20 / 100 = 0.20
    assert fundamentals.equity_reinvestment_rate == pytest.approx(0.35)
    assert fundamentals.roe_for_growth == pytest.approx(0.20)


def test_reinvestment_columns_produce_fundamental_growth():
    income = _annual_statement(
        "600519.SH",
        [("2023-12-31", "2024-04-01", 100.0, 10.0), ("2024-12-31", "2025-04-01", 110.0, 20.0)],
        ["total_revenue", "n_income_attr"],
    )
    cashflow = _annual_statement(
        "600519.SH",
        [("2023-12-31", "2024-04-01", 1.0, 1.0, 1.0), ("2024-12-31", "2025-04-01", 4.0, 3.0, 1.0)],
        ["net_capex", "delta_nwc", "net_debt_issued"],
    )
    balance = _annual_statement(
        "600519.SH",
        [("2023-12-31", "2024-04-01", 80.0), ("2024-12-31", "2025-04-01", 120.0)],
        ["equity"],
    )
    instruments = pd.DataFrame(
        {"ts_code": ["600519.SH"], "list_date": [pd.Timestamp("2001-08-27")], "delist_date": [pd.NaT], "list_status": ["L"], "industry": ["白酒"], "name": ["贵州茅台"]}
    )
    daily_basic = pd.DataFrame({"ts_code": ["600519.SH"], "trade_date": [pd.Timestamp("2025-04-30")], "close": [10.0], "total_mv": [1000.0]})
    fundamentals = company_fundamentals("600519.SH", income, cashflow, instruments, daily_basic, balance)
    # 再投资率 = (4 + 3 − 1) / 20 = 0.30；ROE = 20 / ((80+120)/2) = 0.20；g = 0.06
    assert fundamentals.equity_reinvestment_rate == pytest.approx(0.30)
    assert fundamentals.roe_for_growth == pytest.approx(0.20)
    assert fundamental_growth(fundamentals.equity_reinvestment_rate, fundamentals.roe_for_growth) == pytest.approx(0.06)


def test_no_balance_sheet_does_not_invent_equity():
    income = visible_frame(_income_frame(), pd.Timestamp("2024-09-01"))
    cashflow = pd.DataFrame(columns=["ts_code", "ann_date", "end_date", "ocf", "capex", "report_type", "comp_type"])
    instruments = pd.DataFrame(
        {"ts_code": ["600519.SH"], "list_date": [pd.Timestamp("2001-08-27")], "delist_date": [pd.NaT], "list_status": ["L"], "industry": ["白酒"], "name": ["贵州茅台"]}
    )
    daily_basic = pd.DataFrame({"ts_code": ["600519.SH"], "trade_date": [pd.Timestamp("2024-08-30")], "close": [20.0], "total_mv": [2.2e10]})
    fundamentals = company_fundamentals("600519.SH", income, cashflow, instruments, daily_basic, None)
    assert fundamentals.roe_median is None
    assert fundamentals.roe_for_growth is None
    assert "股东权益" in fundamentals.roe_reason
    assert "编造" in fundamentals.roe_reason


def test_incomplete_report_writes_null_per_share(tmp_path):
    from valuation.scenario import render_report, run_valuation, write_outputs

    class _Provider:
        def get_income_statements(self, periods):
            return _income_frame()

        def get_cash_flows(self, periods):
            return pd.DataFrame(columns=["ts_code", "ann_date", "end_date", "ocf", "capex", "report_type", "comp_type"])

        def get_balance_sheets(self, periods):
            return pd.DataFrame(columns=["ts_code", "ann_date", "end_date", "equity", "report_type", "comp_type"])

        def get_instruments(self, asof):
            return pd.DataFrame(
                {"ts_code": ["600519.SH"], "list_date": [pd.Timestamp("2001-08-27")], "delist_date": [pd.NaT], "list_status": ["L"], "industry": ["白酒"], "name": ["贵州茅台"]}
            )

        def get_daily_basic(self, asof):
            return pd.DataFrame({"ts_code": ["600519.SH"], "trade_date": [pd.Timestamp("2024-08-30")], "close": [20.0], "total_mv": [2.2e10]})

        def get_stock_ohlc(self, code, start, end):
            return _daily([10.0 + 0.01 * i for i in range(80)])

        def get_index_daily(self, code, start, end):
            return _daily([10.0 + 0.01 * i for i in range(80)])

    report = run_valuation(_Provider(), "600519.SH", "2024-09-01", ValuationConfig(), approvals_path=tmp_path / "missing.json")
    assert report.scenarios["base"].per_share is None
    assert report.pending
    text = render_report(report)
    assert "无法计算" in text
    assert "fallback_approvals.json" in text or "missing.json" in text
    assert "4.86" not in text
    write_outputs(report, tmp_path / "out")
    payload = json.loads((tmp_path / "out" / "assumptions.json").read_text(encoding="utf-8"))
    assert payload["scenarios"]["base"]["per_share"] is None
    assert payload["status"] == "incomplete"
    assert payload["fallbacks"]
    assert pd.read_parquet(tmp_path / "out" / "forecast.parquet").empty


def test_history_skips_a_failed_announcement_and_ignores_unconsolidated_reports():
    income = pd.DataFrame(
        {
            "ts_code": ["600900.SH"] * 4,
            "ann_date": ["2021-04-30", "2023-08-30", "2024-04-30", "2025-04-30"],
            "end_date": ["2020-12-31", "2023-06-30", "2023-12-31", "2024-12-31"],
            "report_type": ["1", "2", "1", "1"],
        }
    )
    prices = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-04-29", "2024-05-06", "2025-04-30", "2026-11-16"]),
            "close": [10.0, 12.0, 13.0, 30.49],
        }
    )

    class _Provider:
        def get_income_statements(self, periods):
            return income

        def get_stock_ohlc(self, code, start, end):
            dates = pd.to_datetime(prices["trade_date"])
            return prices.loc[dates.between(start, end)].reset_index(drop=True)

    seen: list[pd.Timestamp] = []

    def valuer(day):
        seen.append(day)
        if day == pd.Timestamp("2024-04-30"):
            raise ValueError("缺少 shares，无法估值")
        return {
            pd.Timestamp("2021-04-30"): 8.0,
            pd.Timestamp("2025-04-30"): 18.0,
            pd.Timestamp("2026-11-16"): 18.19,
        }[day]

    history = build_history(_Provider(), "600900.SH", "2026-11-16", valuer=valuer)
    assert pd.Timestamp("2023-08-30") not in seen
    assert list(history["intrinsic"]) == [8.0, 8.0, 18.0, 18.19]
    assert announcement_dates(income, "600900.SH", "2026-11-16").tolist() == [
        pd.Timestamp("2021-04-30"),
        pd.Timestamp("2024-04-30"),
        pd.Timestamp("2025-04-30"),
    ]


def test_cagr_returns_none_when_ending_value_is_non_positive():
    from valuation.assumptions import cagr

    assert cagr(100.0, -50.0, 5) is None
    assert cagr(100.0, 0.0, 5) is None


def test_value_operating_matches_reoi_at_yuan_scale():
    from valuation.model import OperatingInputs, value_operating

    result = value_operating(
        OperatingInputs(
            revenue_base=1.035816e12,
            noa_base=1.16516574e12,
            sales_to_capital=0.9787180135977464,
            margin_start=0.12437861801656058,
            margin_terminal=0.06130468548284024,
            growth_start=0.07687309484358118,
            perpetuity_growth=0.025,
            forecast_years=7,
            discount_rate=0.06,
            excess_cash=2.3e11,
            interest_debt=0.0,
            minority_interest=4.5e9,
            shares=2.1702251e10,
        )
    )
    assert result.terminal_warning is None or "不一致" not in result.terminal_warning
    assert math.isfinite(result.per_share)


def test_run_all_valuations_matches_single_run(tmp_path):
    from valuation.scenario import run_all_valuations, run_valuation

    income = _annual_statement(
        "600519.SH",
        [
            ("2021-12-31", "2022-04-01", 100.0, 20.0, 18.0, 1.0, 4.0, 20.0),
            ("2022-12-31", "2023-04-01", 110.0, 22.0, 20.0, 1.0, 4.4, 22.0),
            ("2023-12-31", "2024-04-01", 121.0, 24.0, 22.0, 1.0, 4.8, 24.0),
            ("2024-12-31", "2025-04-01", 133.1, 26.0, 24.0, 1.0, 5.2, 26.0),
        ],
        ["total_revenue", "n_income_attr", "operate_profit", "fin_exp", "income_tax", "total_profit"],
    )
    balance = _annual_statement(
        "600519.SH",
        [
            ("2021-12-31", "2022-04-01", 80.0, 10.0),
            ("2022-12-31", "2023-04-01", 80.0, 10.0),
            ("2023-12-31", "2024-04-01", 80.0, 10.0),
            ("2024-12-31", "2025-04-01", 80.0, 10.0),
        ],
        ["equity", "cash"],
    )
    cashflow = pd.DataFrame(columns=["ts_code", "ann_date", "end_date", "ocf", "capex", "report_type", "comp_type"])
    instruments = pd.DataFrame(
        {"ts_code": ["600519.SH"], "list_date": [pd.Timestamp("2001-08-27")], "delist_date": [pd.NaT], "list_status": ["L"], "industry": ["白酒"], "name": ["贵州茅台"]}
    )
    daily_basic = pd.DataFrame({"ts_code": ["600519.SH"], "trade_date": [pd.Timestamp("2025-04-30")], "close": [20.0], "total_mv": [2000.0]})
    daily = _daily([10.0 + 0.01 * i for i in range(400)])
    daily["ts_code"] = "600519.SH"

    class _Provider:
        def get_income_statements(self, periods):
            return income

        def get_cash_flows(self, periods):
            return cashflow

        def get_balance_sheets(self, periods):
            return balance

        def get_instruments(self, asof):
            return instruments

        def get_daily_basic(self, asof):
            return daily_basic

        def get_ohlc(self, start, end):
            return daily

        def get_stock_ohlc(self, code, start, end):
            return daily

        def get_index_daily(self, code, start, end):
            return _daily([10.0 + 0.01 * i for i in range(400)])

    provider = _Provider()
    single = run_valuation(provider, "600519.SH", pd.Timestamp("2025-04-30"), approvals_path=tmp_path / "missing.json")
    summary = run_all_valuations(provider, pd.Timestamp("2025-04-30"), tmp_path / "out", approvals_path=tmp_path / "missing.json")
    assert summary.total == 1
    assert summary.succeeded == 1
    payload = json.loads((tmp_path / "out" / "valuation_600519_SH" / "assumptions.json").read_text(encoding="utf-8"))
    assert payload["scenarios"]["base"]["per_share"] == pytest.approx(single.scenarios["base"].per_share)


# ---------------------------------------------------------------------------
# 机构级 FCFF-WACC 重构专项测试
# ---------------------------------------------------------------------------


def test_hamada_beta_and_market_value_wacc():
    from valuation.discount import compute_wacc, relever_beta, unlever_beta

    beta_u = unlever_beta(1.2, 0.25, 0.5)
    assert beta_u == pytest.approx(1.2 / (1.0 + 0.75 * 0.5))
    assert relever_beta(beta_u, 0.25, 0.5) == pytest.approx(1.2)

    w = compute_wacc(
        risk_free=0.02,
        risk_free_date="2026-12-13",
        erp=0.055,
        erp_source="Damodaran",
        erp_date="2026-01",
        beta_raw=1.1,
        marginal_tax_rate=0.25,
        market_equity=800.0,
        interest_debt=200.0,
        actual_borrowing_rate=0.04,
        industry_d_to_e=0.30,
        perpetuity_growth=0.025,
    )
    assert w.weight_equity == pytest.approx(0.8)
    assert w.weight_debt == pytest.approx(0.2)
    assert w.target_d_to_e == pytest.approx(0.30)
    assert w.aftertax_cost_of_debt == pytest.approx(0.04 * 0.75)
    assert w.wacc == pytest.approx(w.weight_equity * w.cost_of_equity + w.weight_debt * w.aftertax_cost_of_debt)
    assert w.spread_ok


def test_terminal_implied_roic_catches_foxconn_industrial_counterexample():
    """提示词中的工业富联反例：NOPAT=1272.2亿，FCFF=780.6亿，WACC=8.02%，g=2.5% → RR=38.6%，ROIC=6.47% < WACC。"""
    from valuation.model import check_terminal_implied_roic

    rr, roic, destroying = check_terminal_implied_roic(
        nopat_n=1272.2e8,
        fcff_n=780.6e8,
        wacc=0.0802,
        perpetuity_growth=0.025,
    )
    assert rr == pytest.approx(0.3864, abs=1e-3)
    assert roic == pytest.approx(0.0647, abs=1e-3)
    assert destroying is True


def test_institutional_fcff_engine_three_statement_balance_and_three_tv_methods():
    from valuation.model import (
        InstitutionalDcfInputs,
        geometric_decay_path,
        linear_decay_path,
        reverse_dcf_institutional,
        sensitivity_growth_ebit,
        sensitivity_wacc_g,
        stub_fraction_from_asof,
        value_institutional_fcff,
    )

    geo = geometric_decay_path(0.20, 0.025, 5)
    assert geo[0] == pytest.approx(0.20)
    assert geo[-1] == pytest.approx(0.025)
    lin = linear_decay_path(0.20, 0.025, 5)
    assert lin[0] == pytest.approx(0.20)
    assert lin[-1] == pytest.approx(0.025)
    assert stub_fraction_from_asof(pd.Timestamp("2026-12-31")) == pytest.approx(1.0)
    assert 0.4 < stub_fraction_from_asof(pd.Timestamp("2026-06-30")) < 0.6

    inputs = InstitutionalDcfInputs(
        revenue_base=1000.0e8,
        growth_start=0.15,
        perpetuity_growth=0.025,
        forecast_years=7,
        wacc=0.085,
        effective_tax_rate=0.15,
        ebit_margin_start=0.18,
        ebit_margin_terminal=0.16,
        gross_margin_start=0.35,
        gross_margin_terminal=0.33,
        sell_exp_ratio=0.06,
        admin_exp_ratio=0.05,
        rd_exp_ratio=0.06,
        fix_assets_base=300.0e8,
        composite_depr_rate=0.10,
        intang_amort_base=10.0e8,
        inflation_rate=0.02,
        sales_to_capital=2.5,
        dso=45.0,
        dio=60.0,
        dpo=50.0,
        nwc_base=120.0e8,
        steady_roic=0.15,
        peer_ev_ebitda=12.0,
        peer_ev_ebit=15.0,
        mid_year_convention=True,
        stub_fraction=1.0,
        interest_debt=100.0e8,
        cash=150.0e8,
        trad_asset=20.0e8,
        minority_interest=15.0e8,
        preferred_perpetual=5.0e8,
        estimated_liab=2.0e8,
        non_operating_assets=30.0e8,
        diluted_shares=10.0e8,
        book_equity_base=500.0e8,
    )
    res = value_institutional_fcff(inputs)

    # 三表配平检验
    assert res.three_statement_balanced
    assert res.max_balance_gap < 1e-4
    # 年中折现检验：第 1 年折现期为 0.5
    assert res.projection.iloc[0]["discount_period"] == pytest.approx(0.5)
    # 终值三法齐全，主口径为方法 C
    assert res.terminal.primary_method == "C"
    assert res.terminal.tv_a_gordon > 0
    assert res.terminal.tv_b_multiple is not None and res.terminal.tv_b_multiple > 0
    assert res.terminal.tv_c_reinvestment > 0
    assert res.terminal.roic_gt_wacc
    assert res.terminal.spread_ge_2pct
    # EV → 股权价值桥精确核对
    expected_eq = (
        res.bridge.enterprise_value
        - 100.0e8
        + 150.0e8
        + 20.0e8
        - 15.0e8
        - 5.0e8
        - 2.0e8
        + 30.0e8
    )
    assert res.bridge.equity_value == pytest.approx(expected_eq)
    assert res.per_share == pytest.approx(expected_eq / 10.0e8)

    # 双敏感性矩阵
    s1 = sensitivity_wacc_g(inputs)
    s2 = sensitivity_growth_ebit(inputs)
    assert s1.shape == (9, 5)
    assert s2.shape == (5, 5)
    assert s1.loc[0.085, 0.025] == pytest.approx(res.per_share)
    assert s2.loc[0.18, 0.15] == pytest.approx(res.per_share)

    # 反向 DCF：在现价等于基准每股价值时精确反解 WACC 与起始增速
    rev = reverse_dcf_institutional(inputs, res.per_share, res)
    assert rev.implied_wacc_converged
    assert rev.implied_wacc == pytest.approx(inputs.wacc, abs=1e-4)
    assert rev.implied_growth_converged
    assert rev.implied_growth_start == pytest.approx(inputs.growth_start, abs=1e-4)
    assert "现价" in rev.conclusion and "这是否合理取决于" in rev.conclusion


def test_institutional_end_to_end_report_checklist_and_web_compat(tmp_path):
    from valuation.scenario import render_report, run_valuation, write_outputs
    import web.charts as charts
    import web.load as web_load

    income = _annual_statement(
        "601138.SH",
        [
            ("2021-12-31", "2022-04-01", 4000e8, 3400e8, 60e8, 80e8, 100e8, 10e8, 15e8, 360e8, 10e8, 12e8, 50e8, 350e8, 300e8, 1.50, 1.48, 2e8, -5e8),
            ("2022-12-31", "2023-04-01", 4400e8, 3740e8, 66e8, 88e8, 110e8, 11e8, 16e8, 395e8, 10e8, 12e8, 55e8, 385e8, 330e8, 1.65, 1.62, 3e8, -4e8),
            ("2023-12-31", "2024-04-01", 4800e8, 4080e8, 72e8, 96e8, 120e8, 12e8, 18e8, 430e8, 10e8, 13e8, 60e8, 420e8, 360e8, 1.80, 1.76, 4e8, -6e8),
            ("2024-12-31", "2025-04-01", 5300e8, 4505e8, 80e8, 106e8, 132e8, 13e8, 20e8, 480e8, 12e8, 14e8, 66e8, 468e8, 402e8, 2.01, 1.97, 5e8, -8e8),
        ],
        [
            "total_revenue", "oper_cost", "sell_exp", "admin_exp", "rd_exp", "biz_tax_surchg", "oth_income",
            "operate_profit", "fin_exp", "int_exp", "income_tax", "total_profit", "n_income_attr",
            "basic_eps", "diluted_eps", "assets_disp_income", "asset_impair_loss",
        ],
    )
    balance = _annual_statement(
        "601138.SH",
        [
            ("2021-12-31", "2022-04-01", 1200e8, 300e8, 20e8, 180e8, 10e8, 20e8, 500e8, 400e8, 450e8, 400e8, 50e8, 5e8, 2e8),
            ("2022-12-31", "2023-04-01", 1350e8, 340e8, 25e8, 190e8, 12e8, 22e8, 550e8, 440e8, 490e8, 440e8, 55e8, 5e8, 2e8),
            ("2023-12-31", "2024-04-01", 1500e8, 380e8, 30e8, 200e8, 14e8, 25e8, 600e8, 480e8, 530e8, 480e8, 60e8, 5e8, 2e8),
            ("2024-12-31", "2025-04-01", 1680e8, 420e8, 35e8, 210e8, 16e8, 28e8, 660e8, 530e8, 580e8, 520e8, 65e8, 5e8, 2e8),
        ],
        [
            "equity", "cash", "trad_asset", "interest_debt", "lease_liab", "minority_interest",
            "accounts_receiv", "inventories", "accounts_pay", "fix_assets", "lt_eqt_invest", "oth_eqt_tools_p_shr", "estimated_liab",
        ],
    )
    cashflow = _annual_statement(
        "601138.SH",
        [
            ("2021-12-31", "2022-04-01", 380e8, 90e8, 40e8, 5e8),
            ("2022-12-31", "2023-04-01", 410e8, 100e8, 44e8, 6e8),
            ("2023-12-31", "2024-04-01", 450e8, 110e8, 48e8, 7e8),
            ("2024-12-31", "2025-04-01", 500e8, 120e8, 52e8, 8e8),
        ],
        ["ocf", "capex", "depreciation", "amort_intang"],
    )
    instruments = pd.DataFrame(
        {"ts_code": ["601138.SH"], "list_date": [pd.Timestamp("2018-06-08")], "delist_date": [pd.NaT], "list_status": ["L"], "industry": ["通信设备"], "name": ["工业富联"]}
    )
    daily_basic = pd.DataFrame({"ts_code": ["601138.SH"], "trade_date": [pd.Timestamp("2025-04-30")], "close": [25.0], "total_mv": [5000e8]})
    daily = _daily([10.0 + 0.01 * i for i in range(400)])

    class _Provider:
        def get_income_statements(self, periods):
            return income
        def get_cash_flows(self, periods):
            return cashflow
        def get_balance_sheets(self, periods):
            return balance
        def get_instruments(self, asof):
            return instruments
        def get_daily_basic(self, asof):
            return daily_basic
        def get_stock_ohlc(self, code, start, end):
            return daily
        def get_index_daily(self, code, start, end):
            return daily

    report = run_valuation(_Provider(), "601138.SH", pd.Timestamp("2025-04-30"), approvals_path=tmp_path / "missing.json")
    assert report.wacc_breakdown is not None
    assert report.reverse_dcf_detail is not None
    assert len(report.quality_checks) == 26
    assert report.scenarios["bear"].inputs.ebit_margin_terminal < report.scenarios["base"].inputs.ebit_margin_terminal
    assert report.scenarios["bear"].per_share < report.scenarios["base"].per_share < report.scenarios["bull"].per_share

    out_dir = tmp_path / "601138.SH_20250430"
    write_outputs(report, out_dir)
    assert (out_dir / "sensitivity_ops.parquet").exists()

    md = render_report(report)
    for section in ("1. 数据源表", "2. 核心假设表", "3. 逐年预测表", "4. WACC 推导表", "5. 终值三法对比表", "6. EV → 普通股股权价值桥", "7. 内部一致三情景", "8. 反向 DCF 结论", "9. 交付前质量检查清单", "10. 一句话结论"):
        assert section in md

    # Web 端读取与渲染兼容测试
    view = web_load._read_valuation(out_dir)
    assert not view.sensitivity_ops.empty
    process_text = charts.calculation_process(view.assumptions, view.forecast, view.scenarios)
    assert "机构级 FCFF ↔ WACC" in process_text
    assert "反向 DCF" in process_text


