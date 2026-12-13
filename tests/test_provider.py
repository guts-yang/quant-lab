"""字段归一、指数成分时点、以及不访问券商接口的缓存降级。"""

import builtins

import pandas as pd
import pytest

from core.pit import latest_visible
from core.provider import (
    annual_indicators,
    normalize_balance_sheet,
    normalize_cash_flow,
    normalize_daily_basic,
    normalize_dividends,
    normalize_factor_indicator,
    normalize_indicator,
    normalize_instruments,
    recent_period_ends,
    select_index_snapshot,
)
from core.tushare_provider import TushareProvider, _is_permission, _is_rate_limit


def test_balance_sheet_uses_actual_announcement_and_parent_equity():
    raw = pd.DataFrame(
        {
            "ts_code": ["000001.SZ"],
            "ann_date": ["20240420"],
            "f_ann_date": ["20240820"],
            "end_date": ["20231231"],
            "goodwill": [None],
            "total_hldr_eqy_exc_min_int": [10],
            "total_assets": [50],
            "total_liab": [40],
            "report_type": [1],
            "comp_type": [2.0],
        }
    )
    out = normalize_balance_sheet(raw)
    assert out.loc[0, "ann_date"] == pd.Timestamp("2024-08-20")
    assert out.loc[0, "equity"] == 10
    assert out.loc[0, "report_type"] == "1"
    assert out.loc[0, "comp_type"] == "2"


def test_interest_debt_sums_disclosed_components_and_ignores_blanks():
    raw = pd.DataFrame(
        {
            "ts_code": ["600519.SH"],
            "ann_date": ["20250417"],
            "f_ann_date": ["20250417"],
            "end_date": ["20241231"],
            "total_hldr_eqy_exc_min_int": [100.0],
            "money_cap": [20.0],
            "trad_asset": [None],
            "st_borr": [None],
            "lt_borr": [3.0],
            "bond_payable": [None],
            "non_cur_liab_due_1y": [1.0],
            "minority_int": [None],
            "report_type": [1],
            "comp_type": [1],
        }
    )
    out = normalize_balance_sheet(raw)
    assert out.loc[0, "interest_debt"] == pytest.approx(4.0)
    assert out.loc[0, "cash"] == pytest.approx(20.0)
    assert pd.isna(out.loc[0, "minority_interest"])
    assert latest_visible(out, "2024-06-01", allowed_report_types={"1", "5"}).empty


def test_cash_flow_keeps_reinvestment_inputs():
    raw = pd.DataFrame(
        {
            "ts_code": ["600941.SH"],
            "ann_date": ["20260428"],
            "f_ann_date": ["20260428"],
            "end_date": ["20251231"],
            "report_type": ["1"],
            "comp_type": ["1"],
            "n_cashflow_act": [100.0],
            "c_pay_acq_const_fiolta": [40.0],
            "depr_fa_coga_dpba": [12.0],
            "n_recp_disp_fiolta": [2.0],
            "c_recp_borrow": [8.0],
            "proc_issue_bonds": [None],
            "c_prepay_amt_borr": [3.0],
            "decr_inventories": [1.0],
            "decr_oper_payable": [4.0],
            "incr_oper_payable": [2.0],
        }
    )
    out = normalize_cash_flow(raw)
    assert out.loc[0, "capex"] == 40
    assert out.loc[0, "depreciation"] == 12
    assert out.loc[0, "disposal"] == 2
    assert out.loc[0, "debt_issued"] == 8
    assert out.loc[0, "debt_repaid"] == 3
    assert out.loc[0, "delta_nwc"] == -7


def test_cash_flow_leaves_incomplete_reinvestment_blank():
    raw = pd.DataFrame(
        {
            "ts_code": ["600941.SH"],
            "ann_date": ["20260428"],
            "end_date": ["20251231"],
            "n_cashflow_act": [100.0],
            "c_pay_acq_const_fiolta": [40.0],
            "decr_inventories": [1.0],
            "decr_oper_payable": [None],
            "incr_oper_payable": [2.0],
            "c_recp_borrow": [None],
            "proc_issue_bonds": [None],
        }
    )
    out = normalize_cash_flow(raw)
    assert pd.isna(out.loc[0, "delta_nwc"])
    assert pd.isna(out.loc[0, "debt_issued"])
    assert pd.isna(out.loc[0, "depreciation"])


def test_annual_indicators_drop_interim_reports():
    raw = pd.DataFrame(
        {
            "ts_code": ["000001.SZ", "000001.SZ"],
            "ann_date": ["20240430", "20241030"],
            "end_date": ["20231231", "20240930"],
            "profit_dedt": [-1.0, 5.0],
        }
    )
    annual = annual_indicators(normalize_indicator(raw))
    assert list(annual["end_date"]) == [pd.Timestamp("2023-12-31")]
    assert list(annual["profit_dedt"]) == [-1.0]


def test_daily_basic_skips_session_before_close_is_published(tmp_path, monkeypatch):
    calls: list[str] = []

    class _Pro:
        def daily_basic(self, trade_date: str, fields: str) -> pd.DataFrame:
            calls.append(trade_date)
            if trade_date == "20261116":
                return pd.DataFrame(columns=["ts_code", "trade_date", "close", "total_mv"])
            return pd.DataFrame(
                {
                    "ts_code": ["688256.SH"],
                    "trade_date": [trade_date],
                    "close": [100.0],
                    "total_mv": [200.0],
                }
            )

    provider = TushareProvider(cache_dir=tmp_path, pause_seconds=0, pro=_Pro())
    monkeypatch.setattr(
        provider,
        "_open_dates",
        lambda start, end: [pd.Timestamp("2026-11-13"), pd.Timestamp("2026-11-16")],
    )
    frame = provider.get_daily_basic(pd.Timestamp("2026-11-16"))
    assert list(frame["ts_code"]) == ["688256.SH"]
    assert frame.loc[0, "total_mv"] == 2_000_000
    assert calls == ["20261116", "20261113"]
    assert not (tmp_path / "daily_basic" / "20261116.parquet").exists()
    assert (tmp_path / "daily_basic" / "20261113.parquet").exists()


def test_daily_basic_market_value_is_stored_in_yuan():
    raw = pd.DataFrame(
        {
            "ts_code": ["000001.SZ"],
            "trade_date": ["20241231"],
            "close": [10.0],
            "total_mv": [1.5],
            "pe_ttm": [5.0],
        }
    )
    out = normalize_daily_basic(raw)
    assert out.loc[0, "total_mv"] == 15000
    assert "pe_ttm" not in out.columns


def test_factor_indicators_keep_quarterly_rows():
    raw = pd.DataFrame(
        {
            "ts_code": ["000001.SZ"],
            "ann_date": ["20241030"],
            "end_date": ["20240930"],
            "q_dtprofit": [8.0],
            "q_sales_yoy": [12.0],
            "roe": [9.0],
            "roic": [7.0],
            "grossprofit_margin": [30.0],
        }
    )
    out = normalize_factor_indicator(raw)
    assert list(out["end_date"]) == [pd.Timestamp("2024-09-30")]
    assert list(out["q_dtprofit"]) == [8.0]


def test_dividends_keep_implemented_cash_with_ex_date():
    raw = pd.DataFrame(
        {
            "ts_code": ["000001.SZ", "000001.SZ", "000002.SZ"],
            "div_proc": ["预案", "实施", "实施"],
            "ex_date": ["20240601", "20240620", None],
            "cash_div_tax": [0.2, 0.5, 0.4],
        }
    )
    out = normalize_dividends(raw)
    assert list(out["ts_code"]) == ["000001.SZ"]
    assert out.loc[0, "cash_div_tax"] == 0.5
    assert out.loc[0, "ex_date"] == pd.Timestamp("2024-06-20")


def test_instruments_keep_industry():
    raw = pd.DataFrame(
        {
            "ts_code": ["000001.SZ"],
            "list_date": ["19910403"],
            "delist_date": [None],
            "list_status": ["L"],
            "industry": ["银行"],
            "name": ["平安银行"],
        }
    )
    out = normalize_instruments(raw)
    assert out.loc[0, "industry"] == "银行"
    assert out.loc[0, "name"] == "平安银行"


def test_recent_period_ends_stop_at_asof():
    assert recent_period_ends("2024-12-31", n=2) == ["20241231", "20240930"]
    assert recent_period_ends("2024-12-30", n=1) == ["20240930"]


def test_index_snapshot_uses_latest_print_on_or_before_asof():
    weights = pd.DataFrame(
        {
            "index_code": ["000300.SH", "000300.SH", "000300.SH"],
            "con_code": ["000001.SZ", "000002.SZ", "000001.SZ"],
            "trade_date": ["20241031", "20241031", "20241129"],
            "weight": [1.0, 2.0, 3.0],
        }
    )
    snap = select_index_snapshot(weights, "2024-11-15")
    assert set(snap["ts_code"]) == {"000001.SZ", "000002.SZ"}
    assert set(snap["trade_date"]) == {pd.Timestamp("2024-10-31")}


class _FakePro:
    def __init__(self) -> None:
        self.vip_calls = 0
        self.code_calls: list[str] = []

    def balancesheet_vip(self, **kwargs: object) -> pd.DataFrame:
        self.vip_calls += 1
        raise Exception("抱歉，您没有接口访问权限")

    def balancesheet(self, ts_code: str, fields: str | None = None) -> pd.DataFrame:
        self.code_calls.append(ts_code)
        return pd.DataFrame(
            {
                "ts_code": [ts_code],
                "ann_date": ["20241030"],
                "f_ann_date": ["20241030"],
                "end_date": ["20240930"],
                "report_type": ["1"],
                "comp_type": ["1"],
                "goodwill": [0],
                "total_hldr_eqy_exc_min_int": [100],
                "total_assets": [200],
                "total_liab": [50],
            }
        )

    def stock_basic(self, exchange: str = "", list_status: str = "L", fields: str | None = None) -> pd.DataFrame:
        if list_status != "L":
            return pd.DataFrame()
        return pd.DataFrame(
            {
                "ts_code": ["000001.SZ", "000002.SZ"],
                "list_date": ["19910403", "19910129"],
                "delist_date": [None, None],
                "list_status": ["L", "L"],
            }
        )


def test_missing_token_names_sxsc_env(monkeypatch):
    monkeypatch.delenv("SXSC_TUSHARE_TOKEN", raising=False)
    monkeypatch.setattr("core.tushare_provider._load_dotenv", lambda: None)
    provider = TushareProvider()
    with pytest.raises(RuntimeError, match="SXSC_TUSHARE_TOKEN"):
        provider._api()


def test_injected_pro_skips_sdk_import(monkeypatch):
    real_import = builtins.__import__

    def guarded(name, *args, **kwargs):
        if name == "sxsc_tushare":
            raise AssertionError("injected pro should not import sxsc_tushare")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    sentinel = object()
    provider = TushareProvider(pro=sentinel)
    assert provider._api() is sentinel


@pytest.mark.parametrize(
    "message",
    ["没有接口访问权限", "接口不存在", "未知的数据源", "抱歉，您输入的TOKEN无效"],
)
def test_broker_refusal_is_permission(message):
    assert _is_permission(message)


def test_hourly_cap_is_a_rate_limit():
    message = "抱歉，您每小时最多访问该接口4000次，权限的具体详情访问：https://tushare.pro/document/1?doc_id=108。"
    assert _is_rate_limit(message)
    assert not _is_permission(message)


def test_hourly_budget_pauses_before_the_gateway_cap(monkeypatch, tmp_path):
    sleeps: list[float] = []
    clock = {"now": 1_000_000.0}
    monkeypatch.setattr("core.tushare_provider.time.sleep", lambda seconds: sleeps.append(seconds))
    monkeypatch.setattr("core.tushare_provider.time.time", lambda: clock["now"])

    class _Pro:
        def daily(self, **kwargs: object) -> pd.DataFrame:
            return pd.DataFrame()

    provider = TushareProvider(
        cache_dir=tmp_path,
        pause_seconds=0,
        pro=_Pro(),
        hourly_call_budget=2,
        hourly_window_seconds=3600,
    )
    provider._query("daily")
    clock["now"] += 1
    provider._query("daily")
    reloaded = TushareProvider(
        cache_dir=tmp_path,
        pause_seconds=0,
        pro=_Pro(),
        hourly_call_budget=2,
        hourly_window_seconds=3600,
    )
    assert len(reloaded._hourly_history["daily"]) == 2
    clock["now"] += 10
    provider._query("daily")
    assert sleeps == [pytest.approx(3589.0)]


def test_balance_sheet_vip_permission_falls_back_to_cached_per_code(tmp_path):
    pro = _FakePro()
    provider = TushareProvider(cache_dir=tmp_path, pause_seconds=0, pro=pro)
    first = provider.get_balance_sheets(["20240930"])
    second = provider.get_balance_sheets(["20240930"])

    assert pro.vip_calls == 1
    assert pro.code_calls == ["000001.SZ", "000002.SZ"]
    assert set(first["ts_code"]) == {"000001.SZ", "000002.SZ"}
    assert list(first["equity"]) == [100, 100]
    assert set(second["ts_code"]) == {"000001.SZ", "000002.SZ"}


def test_institutional_dcf_fields_normalize_lease_working_capital_and_one_offs():
    from core.provider import normalize_income_statement

    bs_raw = pd.DataFrame(
        {
            "ts_code": ["601138.SH"],
            "ann_date": ["20260420"],
            "end_date": ["20251231"],
            "total_hldr_eqy_exc_min_int": [1500.0],
            "money_cap": [400.0],
            "trad_asset": [50.0],
            "st_borr": [100.0],
            "lt_borr": [80.0],
            "lease_liab": [20.0],
            "accounts_receiv": [300.0],
            "inventories": [200.0],
            "accounts_pay": [250.0],
            "fix_assets": [600.0],
            "use_right_assets": [25.0],
            "lt_eqt_invest": [40.0],
            "oth_eqt_tools_p_shr": [10.0],
            "estimated_liab": [5.0],
            "report_type": [1],
            "comp_type": [1],
        }
    )
    bs = normalize_balance_sheet(bs_raw)
    assert bs.loc[0, "interest_debt"] == pytest.approx(200.0)  # 100 + 80 + 20 lease_liab
    assert bs.loc[0, "lease_liab"] == pytest.approx(20.0)
    assert bs.loc[0, "accounts_receiv"] == pytest.approx(300.0)
    assert bs.loc[0, "fix_assets"] == pytest.approx(600.0)
    assert bs.loc[0, "lt_eqt_invest"] == pytest.approx(40.0)

    inc_raw = pd.DataFrame(
        {
            "ts_code": ["601138.SH"],
            "ann_date": ["20260420"],
            "end_date": ["20251231"],
            "total_revenue": [5000.0],
            "oper_cost": [4200.0],
            "sell_exp": [100.0],
            "admin_exp": [120.0],
            "rd_exp": [150.0],
            "biz_tax_surchg": [20.0],
            "oth_income": [30.0],
            "operate_profit": [440.0],
            "fin_exp": [10.0],
            "int_exp": [15.0],
            "income_tax": [60.0],
            "total_profit": [430.0],
            "n_income": [370.0],
            "n_income_attr_p": [360.0],
            "minority_gain": [10.0],
            "basic_eps": [1.80],
            "diluted_eps": [1.75],
            "assets_disp_income": [5.0],
            "asset_impair_loss": [-8.0],
            "non_oper_income": [3.0],
            "non_oper_exp": [2.0],
            "report_type": [1],
            "comp_type": [1],
        }
    )
    inc = normalize_income_statement(inc_raw)
    assert inc.loc[0, "oper_cost"] == pytest.approx(4200.0)
    assert inc.loc[0, "rd_exp"] == pytest.approx(150.0)
    assert inc.loc[0, "int_exp"] == pytest.approx(15.0)
    assert inc.loc[0, "diluted_eps"] == pytest.approx(1.75)
    assert inc.loc[0, "assets_disp_income"] == pytest.approx(5.0)

    cf_raw = pd.DataFrame(
        {
            "ts_code": ["601138.SH"],
            "ann_date": ["20260420"],
            "end_date": ["20251231"],
            "n_cashflow_act": [450.0],
            "c_pay_acq_const_fiolta": [120.0],
            "depr_fa_coga_dpba": [60.0],
            "amort_intang_assets": [10.0],
            "lt_amort_deferred_exp": [5.0],
            "report_type": [1],
            "comp_type": [1],
        }
    )
    cf = normalize_cash_flow(cf_raw)
    assert cf.loc[0, "depreciation"] == pytest.approx(60.0)
    assert cf.loc[0, "amort_intang"] == pytest.approx(10.0)
    assert cf.loc[0, "lt_amort"] == pytest.approx(5.0)

