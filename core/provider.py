"""与数据供应商无关的表结构，以及 Tushare 字段到这些表的映射。"""

from __future__ import annotations

from typing import Protocol, Sequence

import pandas as pd

HS300 = "000300.SH"
CSI1000 = "000852.SH"

BALANCE_COLUMNS = [
    "ts_code",
    "ann_date",
    "end_date",
    "goodwill",
    "equity",
    "total_assets",
    "total_liab",
    "cash",
    "trad_asset",
    "interest_debt",
    "lease_liab",
    "minority_interest",
    "accounts_receiv",
    "notes_receiv",
    "inventories",
    "prepayment",
    "oth_receiv",
    "accounts_pay",
    "notes_pay",
    "contract_liab",
    "adv_receipts",
    "payroll_payable",
    "taxes_payable",
    "oth_payable",
    "fix_assets",
    "cip",
    "intan_assets",
    "r_and_d",
    "use_right_assets",
    "oth_eqt_tools_p_shr",
    "estimated_liab",
    "lt_eqt_invest",
    "hfs_assets",
    "report_type",
    "comp_type",
]
INDICATOR_COLUMNS = ["ts_code", "ann_date", "end_date", "profit_dedt"]
# 利润表和现金流量表都是年内累计值（YTD），TTM 和单季换算在 valuation 层做。
INCOME_COLUMNS = [
    "ts_code",
    "ann_date",
    "end_date",
    "total_revenue",
    "oper_cost",
    "sell_exp",
    "admin_exp",
    "rd_exp",
    "biz_tax_surchg",
    "oth_income",
    "n_income",
    "n_income_attr",
    "minority_gain",
    "basic_eps",
    "diluted_eps",
    "operate_profit",
    "fin_exp",
    "int_exp",
    "income_tax",
    "total_profit",
    "assets_disp_income",
    "asset_impair_loss",
    "credit_impa_loss",
    "non_oper_income",
    "non_oper_exp",
    "report_type",
    "comp_type",
]
_DEBT_SOURCES = ("st_borr", "lt_borr", "bond_payable", "non_cur_liab_due_1y", "lease_liab")
CASHFLOW_COLUMNS = [
    "ts_code",
    "ann_date",
    "end_date",
    "ocf",
    "capex",
    "depreciation",
    "amort_intang",
    "lt_amort",
    "disposal",
    "debt_issued",
    "debt_repaid",
    "delta_nwc",
    "report_type",
    "comp_type",
]
FACTOR_INDICATOR_COLUMNS = [
    "ts_code",
    "ann_date",
    "end_date",
    "q_dtprofit",
    "q_sales_yoy",
    "roe",
    "roic",
    "grossprofit_margin",
]
BAR_COLUMNS = ["ts_code", "trade_date", "amount"]
PRICE_COLUMNS = ["ts_code", "trade_date", "open", "pre_close"]
OHLC_COLUMNS = ["ts_code", "trade_date", "open", "high", "low", "close"]
CLOSE_COLUMNS = ["ts_code", "trade_date", "close"]
FUND_ADJ_COLUMNS = ["ts_code", "trade_date", "adj_factor"]
ADJ_COLUMNS = ["ts_code", "trade_date", "adj_factor"]
INDEX_DAILY_COLUMNS = ["ts_code", "trade_date", "close"]
# total_mv 已换成元。Tushare daily_basic 原始单位是万元。
DAILY_BASIC_COLUMNS = ["ts_code", "trade_date", "close", "total_mv"]
DIVIDEND_COLUMNS = ["ts_code", "ex_date", "cash_div_tax"]
INSTRUMENT_COLUMNS = ["ts_code", "name", "list_date", "delist_date", "list_status", "industry"]
NAME_COLUMNS = ["ts_code", "name", "start_date", "end_date"]
SUSPEND_COLUMNS = ["ts_code", "trade_date", "suspend_timing", "suspend_type"]
INDEX_MEMBER_COLUMNS = ["index_code", "ts_code", "trade_date", "weight"]

# 1 一般工商业，2 银行，3 保险，4 证券。负债表结构不同。
FINANCIAL_COMP_TYPES = {"2", "3", "4"}


def _blank_frame(columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame(columns=columns)


def _to_datetime(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, errors="coerce")


def _to_number(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


def _code(value: object) -> str | None:
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    if text in {"", "<NA>", "nan", "None", "NaT"}:
        return None
    if text.endswith(".0"):
        text = text[:-2]
    return text


def _number_column(frame: pd.DataFrame, name: str) -> pd.Series:
    if name not in frame.columns:
        return pd.Series(pd.NA, index=frame.index, dtype="Float64")
    return _to_number(frame[name])


def _availability(frame: pd.DataFrame) -> pd.Series:
    """实际公告日优先。f_ann_date 缺失时退回 ann_date。"""
    ann = _to_datetime(frame["ann_date"]) if "ann_date" in frame.columns else pd.Series(pd.NaT, index=frame.index)
    if "f_ann_date" not in frame.columns:
        return ann
    actual = _to_datetime(frame["f_ann_date"])
    return actual.where(actual.notna(), ann)


def normalize_balance_sheet(raw: pd.DataFrame | None) -> pd.DataFrame:
    """负债表归一。equity 用归母净资产，避免和少数股东权益混在一起。"""
    if raw is None or raw.empty:
        return _blank_frame(BALANCE_COLUMNS)
    equity_name = "total_hldr_eqy_exc_min_int" if "total_hldr_eqy_exc_min_int" in raw.columns else "equity"
    out = pd.DataFrame(
        {
            "ts_code": raw["ts_code"].astype(str),
            "ann_date": _availability(raw),
            "end_date": _to_datetime(raw["end_date"]),
            "goodwill": _number_column(raw, "goodwill"),
            "equity": _number_column(raw, equity_name),
            "total_assets": _number_column(raw, "total_assets"),
            "total_liab": _number_column(raw, "total_liab"),
            "cash": _number_column(raw, "money_cap"),
            "trad_asset": _number_column(raw, "trad_asset"),
            "interest_debt": _sum_present(raw, list(_DEBT_SOURCES)),
            "lease_liab": _number_column(raw, "lease_liab"),
            "minority_interest": _number_column(raw, "minority_int"),
            "accounts_receiv": _number_column(raw, "accounts_receiv"),
            "notes_receiv": _number_column(raw, "notes_receiv"),
            "inventories": _number_column(raw, "inventories"),
            "prepayment": _number_column(raw, "prepayment"),
            "oth_receiv": _number_column(raw, "oth_receiv"),
            "accounts_pay": _number_column(raw, "accounts_pay"),
            "notes_pay": _number_column(raw, "notes_payable") if "notes_payable" in raw.columns else _number_column(raw, "notes_pay"),
            "contract_liab": _number_column(raw, "contract_liab"),
            "adv_receipts": _number_column(raw, "adv_receipts"),
            "payroll_payable": _number_column(raw, "payroll_payable"),
            "taxes_payable": _number_column(raw, "taxes_payable"),
            "oth_payable": _number_column(raw, "oth_payable"),
            "fix_assets": _number_column(raw, "fix_assets"),
            "cip": _number_column(raw, "cip"),
            "intan_assets": _number_column(raw, "intan_assets"),
            "r_and_d": _number_column(raw, "r_and_d"),
            "use_right_assets": _number_column(raw, "use_right_assets"),
            "oth_eqt_tools_p_shr": _number_column(raw, "oth_eqt_tools_p_shr"),
            "estimated_liab": _number_column(raw, "estimated_liab"),
            "lt_eqt_invest": _number_column(raw, "lt_eqt_invest"),
            "hfs_assets": _number_column(raw, "hfs_assets"),
            "report_type": raw["report_type"].map(_code) if "report_type" in raw.columns else None,
            "comp_type": raw["comp_type"].map(_code) if "comp_type" in raw.columns else None,
        }
    )
    return out.reset_index(drop=True)


def normalize_income_statement(raw: pd.DataFrame | None) -> pd.DataFrame:
    """利润表归一。收入用 total_revenue，利润用归母净利润，估值口径和排雷的扣非口径分开。"""
    if raw is None or raw.empty:
        return _blank_frame(INCOME_COLUMNS)
    out = pd.DataFrame(
        {
            "ts_code": raw["ts_code"].astype(str),
            "ann_date": _availability(raw),
            "end_date": _to_datetime(raw["end_date"]),
            "total_revenue": _number_column(raw, "total_revenue"),
            "oper_cost": _number_column(raw, "oper_cost"),
            "sell_exp": _number_column(raw, "sell_exp"),
            "admin_exp": _number_column(raw, "admin_exp"),
            "rd_exp": _number_column(raw, "rd_exp"),
            "biz_tax_surchg": _number_column(raw, "biz_tax_surchg"),
            "oth_income": _number_column(raw, "oth_b_income") if "oth_b_income" in raw.columns else _number_column(raw, "oth_income"),
            "n_income": _number_column(raw, "n_income"),
            "n_income_attr": _number_column(raw, "n_income_attr_p"),
            "minority_gain": _number_column(raw, "minority_gain"),
            "basic_eps": _number_column(raw, "basic_eps"),
            "diluted_eps": _number_column(raw, "diluted_eps"),
            "operate_profit": _number_column(raw, "operate_profit"),
            "fin_exp": _number_column(raw, "fin_exp"),
            "int_exp": _number_column(raw, "int_exp"),
            "income_tax": _number_column(raw, "income_tax"),
            "total_profit": _number_column(raw, "total_profit"),
            "assets_disp_income": _number_column(raw, "assets_disp_income"),
            "asset_impair_loss": _number_column(raw, "assets_impair_loss") if "assets_impair_loss" in raw.columns else _number_column(raw, "asset_impair_loss"),
            "credit_impa_loss": _number_column(raw, "credit_impa_loss"),
            "non_oper_income": _number_column(raw, "non_oper_income"),
            "non_oper_exp": _number_column(raw, "non_oper_exp"),
            "report_type": raw["report_type"].map(_code) if "report_type" in raw.columns else None,
            "comp_type": raw["comp_type"].map(_code) if "comp_type" in raw.columns else None,
        }
    )
    return out.reset_index(drop=True)


def normalize_cash_flow(raw: pd.DataFrame | None) -> pd.DataFrame:
    """现金流量表归一。capex 取购建长期资产支付的现金。

    净资本开支还要折旧和处置收回。营运资本变动用间接法附注：
    存货减少、经营性应收减少、经营性应付增加都是现金来源，取相反数才是营运资本增加。
    净债务发行用取得借款、发行债券和偿还债务。缺一列就留空，不把空值写成 0。
    """
    if raw is None or raw.empty:
        return _blank_frame(CASHFLOW_COLUMNS)
    out = pd.DataFrame(
        {
            "ts_code": raw["ts_code"].astype(str),
            "ann_date": _availability(raw),
            "end_date": _to_datetime(raw["end_date"]),
            "ocf": _number_column(raw, "n_cashflow_act"),
            "capex": _number_column(raw, "c_pay_acq_const_fiolta"),
            "depreciation": _number_column(raw, "depr_fa_coga_dpba"),
            "amort_intang": _number_column(raw, "amort_intang_assets"),
            "lt_amort": _number_column(raw, "lt_amort_deferred_exp"),
            "disposal": _number_column(raw, "n_recp_disp_fiolta"),
            "debt_issued": _sum_present(raw, ["c_recp_borrow", "proc_issue_bonds"]),
            "debt_repaid": _number_column(raw, "c_prepay_amt_borr"),
            "delta_nwc": _working_capital_increase(raw),
            "report_type": raw["report_type"].map(_code) if "report_type" in raw.columns else None,
            "comp_type": raw["comp_type"].map(_code) if "comp_type" in raw.columns else None,
        }
    )
    return out.reset_index(drop=True)


def _sum_present(frame: pd.DataFrame, names: list[str]) -> pd.Series:
    """把出现过的数值相加。一行里这些字段全空时保持空值。"""
    parts = pd.DataFrame({name: _number_column(frame, name) for name in names})
    total = parts.sum(axis=1, min_count=1)
    return total.astype("Float64")


def _working_capital_increase(frame: pd.DataFrame) -> pd.Series:
    """间接法三项齐了才计算营运资本增加额。"""
    names = ["decr_inventories", "decr_oper_payable", "incr_oper_payable"]
    parts = pd.DataFrame({name: _number_column(frame, name) for name in names})
    cash_released = parts.sum(axis=1, min_count=len(names))
    return (-cash_released).astype("Float64")


def normalize_indicator(raw: pd.DataFrame | None) -> pd.DataFrame:
    """财务指标归一。年报过滤交给 annual_indicators，缓存里保留各报告期。"""
    if raw is None or raw.empty:
        return _blank_frame(INDICATOR_COLUMNS)
    out = pd.DataFrame(
        {
            "ts_code": raw["ts_code"].astype(str),
            "ann_date": _availability(raw),
            "end_date": _to_datetime(raw["end_date"]),
            "profit_dedt": _number_column(raw, "profit_dedt"),
        }
    )
    return out.reset_index(drop=True)


def normalize_factor_indicator(raw: pd.DataFrame | None) -> pd.DataFrame:
    """季度财务指标。不过滤年报，缓存目录也和排雷用的 fina_indicator 分开。"""
    if raw is None or raw.empty:
        return _blank_frame(FACTOR_INDICATOR_COLUMNS)
    out = pd.DataFrame(
        {
            "ts_code": raw["ts_code"].astype(str),
            "ann_date": _availability(raw),
            "end_date": _to_datetime(raw["end_date"]),
            "q_dtprofit": _number_column(raw, "q_dtprofit"),
            "q_sales_yoy": _number_column(raw, "q_sales_yoy"),
            "roe": _number_column(raw, "roe"),
            "roic": _number_column(raw, "roic"),
            "grossprofit_margin": _number_column(raw, "grossprofit_margin"),
        }
    )
    return out.reset_index(drop=True)


def normalize_daily_basic(raw: pd.DataFrame | None) -> pd.DataFrame:
    """总市值从万元换成元，后面 EP、BP 直接用利润和净资产相除。"""
    if raw is None or raw.empty:
        return _blank_frame(DAILY_BASIC_COLUMNS)
    return pd.DataFrame(
        {
            "ts_code": raw["ts_code"].astype(str),
            "trade_date": _to_datetime(raw["trade_date"]),
            "close": _number_column(raw, "close"),
            "total_mv": _number_column(raw, "total_mv") * 10000,
        }
    ).reset_index(drop=True)


def normalize_dividends(raw: pd.DataFrame | None) -> pd.DataFrame:
    """只留已经实施、并且有除息日的现金分红，避免预案和实施各算一次。"""
    if raw is None or raw.empty:
        return _blank_frame(DIVIDEND_COLUMNS)
    frame = raw.copy()
    if "div_proc" in frame.columns:
        progress = frame["div_proc"].astype("string")
        frame = frame.loc[progress.str.contains("实施", na=False)]
    if frame.empty:
        return _blank_frame(DIVIDEND_COLUMNS)
    out = pd.DataFrame(
        {
            "ts_code": frame["ts_code"].astype(str),
            "ex_date": _to_datetime(frame["ex_date"]),
            "cash_div_tax": _number_column(frame, "cash_div_tax"),
        }
    )
    out = out.dropna(subset=["ex_date"])
    return out.reset_index(drop=True)


def normalize_close(raw: pd.DataFrame | None) -> pd.DataFrame:
    """全市场收盘价。复权在因子收益里另乘复权因子，这里保持未复权。"""
    if raw is None or raw.empty:
        return _blank_frame(CLOSE_COLUMNS)
    return pd.DataFrame(
        {
            "ts_code": raw["ts_code"].astype(str),
            "trade_date": _to_datetime(raw["trade_date"]),
            "close": _number_column(raw, "close"),
        }
    ).reset_index(drop=True)


def normalize_adj_factor(raw: pd.DataFrame | None) -> pd.DataFrame:
    if raw is None or raw.empty:
        return _blank_frame(ADJ_COLUMNS)
    return pd.DataFrame(
        {
            "ts_code": raw["ts_code"].astype(str),
            "trade_date": _to_datetime(raw["trade_date"]),
            "adj_factor": _number_column(raw, "adj_factor"),
        }
    ).reset_index(drop=True)


def normalize_ohlc(raw: pd.DataFrame | None) -> pd.DataFrame:
    """高低收用于 ATR。开盘价用来处理跳空跌破止损。"""
    if raw is None or raw.empty:
        return _blank_frame(OHLC_COLUMNS)
    return pd.DataFrame(
        {
            "ts_code": raw["ts_code"].astype(str),
            "trade_date": _to_datetime(raw["trade_date"]),
            "open": _number_column(raw, "open"),
            "high": _number_column(raw, "high"),
            "low": _number_column(raw, "low"),
            "close": _number_column(raw, "close"),
        }
    ).reset_index(drop=True)


def normalize_index_daily(raw: pd.DataFrame | None) -> pd.DataFrame:
    if raw is None or raw.empty:
        return _blank_frame(INDEX_DAILY_COLUMNS)
    return pd.DataFrame(
        {
            "ts_code": raw["ts_code"].astype(str),
            "trade_date": _to_datetime(raw["trade_date"]),
            "close": _number_column(raw, "close"),
        }
    ).reset_index(drop=True)


def normalize_prices(raw: pd.DataFrame | None) -> pd.DataFrame:
    if raw is None or raw.empty:
        return _blank_frame(PRICE_COLUMNS)
    return pd.DataFrame(
        {
            "ts_code": raw["ts_code"].astype(str),
            "trade_date": _to_datetime(raw["trade_date"]),
            "open": _number_column(raw, "open"),
            "pre_close": _number_column(raw, "pre_close"),
        }
    ).reset_index(drop=True)


def annual_indicators(frame: pd.DataFrame) -> pd.DataFrame:
    """只留 12 月 31 日报告期，作为「最近一年扣非净利润」。"""
    if frame is None or frame.empty:
        return _blank_frame(INDICATOR_COLUMNS)
    end = pd.to_datetime(frame["end_date"], errors="coerce")
    annual = frame.loc[end.dt.month.eq(12) & end.dt.day.eq(31)].copy()
    return annual.reset_index(drop=True)


def normalize_bars(raw: pd.DataFrame | None) -> pd.DataFrame:
    if raw is None or raw.empty:
        return _blank_frame(BAR_COLUMNS)
    return pd.DataFrame(
        {
            "ts_code": raw["ts_code"].astype(str),
            "trade_date": _to_datetime(raw["trade_date"]),
            "amount": _number_column(raw, "amount"),
        }
    ).reset_index(drop=True)


def normalize_fund_adj(raw: pd.DataFrame | None) -> pd.DataFrame:
    if raw is None or raw.empty:
        return _blank_frame(FUND_ADJ_COLUMNS)
    return pd.DataFrame(
        {
            "ts_code": raw["ts_code"].astype(str),
            "trade_date": _to_datetime(raw["trade_date"]),
            "adj_factor": _number_column(raw, "adj_factor"),
        }
    ).reset_index(drop=True)


def normalize_instruments(raw: pd.DataFrame | None) -> pd.DataFrame:
    if raw is None or raw.empty:
        return _blank_frame(INSTRUMENT_COLUMNS)
    delist = raw["delist_date"] if "delist_date" in raw.columns else pd.Series(pd.NaT, index=raw.index)
    status = raw["list_status"] if "list_status" in raw.columns else pd.Series(pd.NA, index=raw.index)
    if "industry" in raw.columns:
        industry = raw["industry"].astype("string").str.strip()
    else:
        industry = pd.Series(pd.NA, index=raw.index, dtype="string")
    if "name" in raw.columns:
        name = raw["name"].astype("string").str.strip()
    else:
        name = pd.Series(pd.NA, index=raw.index, dtype="string")
    return pd.DataFrame(
        {
            "ts_code": raw["ts_code"].astype(str),
            "name": name,
            "list_date": _to_datetime(raw["list_date"]),
            "delist_date": _to_datetime(delist),
            "list_status": status.map(_code),
            "industry": industry,
        }
    ).reset_index(drop=True)


def normalize_name_history(raw: pd.DataFrame | None) -> pd.DataFrame:
    if raw is None or raw.empty:
        return _blank_frame(NAME_COLUMNS)
    end = raw["end_date"] if "end_date" in raw.columns else pd.Series(pd.NaT, index=raw.index)
    return pd.DataFrame(
        {
            "ts_code": raw["ts_code"].astype(str),
            "name": raw["name"].astype("string").str.strip(),
            "start_date": _to_datetime(raw["start_date"]),
            "end_date": _to_datetime(end),
        }
    ).reset_index(drop=True)


def normalize_suspensions(raw: pd.DataFrame | None) -> pd.DataFrame:
    if raw is None or raw.empty:
        return _blank_frame(SUSPEND_COLUMNS)
    timing = raw["suspend_timing"] if "suspend_timing" in raw.columns else pd.Series(pd.NA, index=raw.index)
    kind = raw["suspend_type"] if "suspend_type" in raw.columns else pd.Series(pd.NA, index=raw.index)
    trade_date = raw["trade_date"] if "trade_date" in raw.columns else pd.Series(pd.NaT, index=raw.index)
    return pd.DataFrame(
        {
            "ts_code": raw["ts_code"].astype(str),
            "trade_date": _to_datetime(trade_date),
            "suspend_timing": timing.map(_code),
            "suspend_type": kind.map(_code),
        }
    ).reset_index(drop=True)


def select_index_snapshot(weights: pd.DataFrame | None, asof: pd.Timestamp) -> pd.DataFrame:
    """指数权重取不晚于 asof 的最近一个发布日。"""
    if weights is None or weights.empty:
        return _blank_frame(INDEX_MEMBER_COLUMNS)
    frame = weights.copy()
    if "con_code" in frame.columns and "ts_code" not in frame.columns:
        frame = frame.rename(columns={"con_code": "ts_code"})
    frame["trade_date"] = _to_datetime(frame["trade_date"])
    asof = pd.Timestamp(asof).normalize()
    visible = frame[frame["trade_date"].notna() & frame["trade_date"].le(asof)]
    if visible.empty:
        return _blank_frame(INDEX_MEMBER_COLUMNS)
    latest = visible["trade_date"].max()
    snap = visible[visible["trade_date"].eq(latest)]
    return pd.DataFrame(
        {
            "index_code": snap["index_code"].astype(str) if "index_code" in snap.columns else pd.NA,
            "ts_code": snap["ts_code"].astype(str),
            "trade_date": snap["trade_date"],
            "weight": _number_column(snap, "weight"),
        }
    ).reset_index(drop=True)


def recent_period_ends(asof: pd.Timestamp, n: int = 8) -> list[str]:
    """不晚于 asof 的季度报告期，新的在前。公告日对齐仍由 pit 负责。"""
    asof = pd.Timestamp(asof).normalize()
    quarter_ends = ((12, 31), (9, 30), (6, 30), (3, 31))
    found: list[pd.Timestamp] = []
    year = asof.year
    while len(found) < n and year >= asof.year - 6:
        for month, day in quarter_ends:
            period = pd.Timestamp(year=year, month=month, day=day)
            if period <= asof:
                found.append(period)
            if len(found) >= n:
                break
        year -= 1
    return [item.strftime("%Y%m%d") for item in found]


def filter_periods(frame: pd.DataFrame, periods: Sequence[str]) -> pd.DataFrame:
    if frame is None or frame.empty:
        return frame
    wanted = {pd.Timestamp(period).normalize() for period in periods}
    end = pd.to_datetime(frame["end_date"], errors="coerce").dt.normalize()
    return frame.loc[end.isin(wanted)].reset_index(drop=True)


class DataProvider(Protocol):
    def get_instruments(self, asof: pd.Timestamp) -> pd.DataFrame:
        """ts_code、list_date、delist_date、industry。不含当前证券简称。"""
        ...

    def get_name_history(self) -> pd.DataFrame:
        """namechange 区间：ts_code、name、start_date、end_date。"""
        ...

    def get_suspensions(self, trade_date: pd.Timestamp) -> pd.DataFrame:
        """当日停牌记录，含 suspend_timing，用来区分全天停牌和盘中停牌。"""
        ...

    def get_daily_bars(self, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """日线里只保留成交额，供流动性分位。"""
        ...

    def get_index_members(self, index_code: str, asof: pd.Timestamp) -> pd.DataFrame:
        """不晚于 asof 的最近一期指数成分。排雷本身不用。"""
        ...

    def get_balance_sheets(self, periods: Sequence[str]) -> pd.DataFrame:
        """归一后的资产负债表，periods 为 YYYYMMDD 报告期。"""
        ...

    def get_indicators(self, periods: Sequence[str]) -> pd.DataFrame:
        """已公告年报的扣非净利润。"""
        ...

    def get_income_statements(self, periods: Sequence[str]) -> pd.DataFrame:
        """归一后的利润表（年内累计值），periods 为 YYYYMMDD 报告期。"""
        ...

    def get_cash_flows(self, periods: Sequence[str]) -> pd.DataFrame:
        """归一后的现金流量表（年内累计值），periods 为 YYYYMMDD 报告期。"""
        ...

    def get_factor_indicators(self, periods: Sequence[str]) -> pd.DataFrame:
        """季度财务指标，供截面因子使用。不替代 get_indicators。"""
        ...

    def get_daily_basic(self, asof: pd.Timestamp) -> pd.DataFrame:
        """不晚于 asof 的最近交易日市值和收盘价。total_mv 单位是元。"""
        ...

    def get_dividends(self, ts_codes: Sequence[str]) -> pd.DataFrame:
        """每股税后现金分红和除息日。"""
        ...

    def get_daily_prices(self, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """开盘价和昨收，用于财报披露后的跳空。"""
        ...

    def get_ohlc(self, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """开高低收。供 ATR 和止损，不替代成交额。"""
        ...

    def get_stock_ohlc(self, ts_code: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """单只股票的开高低收。供估值算 beta，避免拉全市场日线。"""
        ...

    def get_index_daily(self, index_code: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """指数收盘价，供均线仓位。"""
        ...
