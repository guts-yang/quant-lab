"""山西证券 sxsc_tushare 适配。拉取结果写入 data/cache，重复运行不重复请求。"""

from __future__ import annotations

import json
import logging
import os
import time
from collections import deque
from collections.abc import Callable, Sequence
from pathlib import Path

import pandas as pd

from core.provider import (
    ADJ_COLUMNS,
    BALANCE_COLUMNS,
    BAR_COLUMNS,
    CASHFLOW_COLUMNS,
    CLOSE_COLUMNS,
    DAILY_BASIC_COLUMNS,
    DIVIDEND_COLUMNS,
    FACTOR_INDICATOR_COLUMNS,
    FUND_ADJ_COLUMNS,
    INCOME_COLUMNS,
    INDICATOR_COLUMNS,
    INSTRUMENT_COLUMNS,
    NAME_COLUMNS,
    INDEX_DAILY_COLUMNS,
    OHLC_COLUMNS,
    PRICE_COLUMNS,
    SUSPEND_COLUMNS,
    annual_indicators,
    filter_periods,
    normalize_balance_sheet,
    normalize_adj_factor,
    normalize_bars,
    normalize_cash_flow,
    normalize_close,
    normalize_daily_basic,
    normalize_dividends,
    normalize_factor_indicator,
    normalize_fund_adj,
    normalize_income_statement,
    normalize_index_daily,
    normalize_indicator,
    normalize_instruments,
    normalize_name_history,
    normalize_ohlc,
    normalize_prices,
    normalize_suspensions,
    select_index_snapshot,
)

logger = logging.getLogger(__name__)

_BALANCE_FIELDS = (
    "ts_code,ann_date,f_ann_date,end_date,report_type,comp_type,"
    "goodwill,total_hldr_eqy_exc_min_int,total_assets,total_liab,"
    "money_cap,trad_asset,minority_int,st_borr,lt_borr,bond_payable,non_cur_liab_due_1y,"
    "accounts_receiv,notes_receiv,inventories,prepayment,oth_receiv,"
    "accounts_pay,notes_payable,contract_liab,adv_receipts,payroll_payable,taxes_payable,oth_payable,"
    "fix_assets,cip,intan_assets,r_and_d,"
    "oth_eqt_tools_p_shr,estimated_liab,lt_eqt_invest,hfs_assets"
)
_INDICATOR_FIELDS = "ts_code,ann_date,end_date,profit_dedt"
_INCOME_FIELDS = (
    "ts_code,ann_date,f_ann_date,end_date,report_type,comp_type,"
    "total_revenue,oper_cost,sell_exp,admin_exp,rd_exp,biz_tax_surchg,oth_b_income,"
    "n_income,n_income_attr_p,minority_gain,basic_eps,diluted_eps,"
    "operate_profit,fin_exp,int_exp,income_tax,total_profit,"
    "nca_disploss,assets_impair_loss,non_oper_income,non_oper_exp"
)
_CASHFLOW_FIELDS = (
    "ts_code,ann_date,f_ann_date,end_date,report_type,comp_type,"
    "n_cashflow_act,c_pay_acq_const_fiolta,n_recp_disp_fiolta,"
    "depr_fa_coga_dpba,amort_intang_assets,lt_amort_deferred_exp,"
    "c_recp_borrow,proc_issue_bonds,c_prepay_amt_borr,"
    "decr_inventories,decr_oper_payable,incr_oper_payable"
)
_FACTOR_INDICATOR_FIELDS = (
    "ts_code,ann_date,end_date,q_dtprofit,q_sales_yoy,roe,roic,grossprofit_margin"
)
_DIVIDEND_FIELDS = "ts_code,ex_date,cash_div_tax,div_proc"
_PERMISSION_MARKERS = ("权限", "积分", "接口不存在", "未知的数据源", "TOKEN无效")
_RATE_MARKERS = ("每分钟", "最多访问", "访问频率", "too many", "timeout", "超时")
_TRANSIENT_MARKERS = ("502", "503", "504", "bad gateway", "connection", "timed out")
# 券商网关对单个接口的上限是每小时 4000 次。提前停在 3200，给重试和其他进程留余量。
HOURLY_CALL_CAP = 4000
HOURLY_CALL_BUDGET = 3200
_HOURLY_WINDOW_SECONDS = 3600.0


class TusharePermissionError(PermissionError):
    """券商拒绝了该接口。"""


class TushareProvider:
    def __init__(
        self,
        token: str | None = None,
        cache_dir: str | Path = "data/cache",
        pause_seconds: float = 0.35,
        pro: object | None = None,
        env: str = "prd",
        hourly_call_budget: int = HOURLY_CALL_BUDGET,
        hourly_window_seconds: float = _HOURLY_WINDOW_SECONDS,
    ) -> None:
        self._token = token
        self.cache_dir = Path(cache_dir)
        self.pause_seconds = pause_seconds
        self._pro = pro
        self._env = env
        self.hourly_call_budget = hourly_call_budget
        self.hourly_window_seconds = hourly_window_seconds
        self._hourly_history: dict[str, deque[float]] = {}
        self._load_hourly_history()

    def get_instruments(self, asof: pd.Timestamp) -> pd.DataFrame:
        asof = pd.Timestamp(asof).normalize()
        basic = self._stock_basic()
        listed = basic["list_date"].isna() | basic["list_date"].le(asof)
        return basic.loc[listed].reset_index(drop=True)

    def get_name_history(self) -> pd.DataFrame:
        path = self.cache_dir / "namechange.parquet"
        cached = _read_fresh(path, max_age_days=7)
        if cached is not None:
            return cached

        frames: list[pd.DataFrame] = []
        this_year = pd.Timestamp.today().year
        for year in range(1990, this_year + 1):
            raw = self._query(
                "namechange",
                start_date=f"{year}0101",
                end_date=f"{year}1231",
                fields="ts_code,name,start_date,end_date,ann_date,change_reason",
            )
            if not raw.empty:
                frames.append(raw)
            time.sleep(self.pause_seconds)
        history = normalize_name_history(_concat(frames))
        history = history.drop_duplicates(["ts_code", "name", "start_date", "end_date"])
        _write(history, path)
        return history

    def get_suspensions(self, trade_date: pd.Timestamp) -> pd.DataFrame:
        trade_date = pd.Timestamp(trade_date).normalize()
        key = trade_date.strftime("%Y%m%d")
        path = self.cache_dir / "suspend" / f"{key}.parquet"
        cached = _read(path)
        if cached is not None:
            return cached
        raw = self._query("suspend_d", suspend_type="S", trade_date=key)
        frame = normalize_suspensions(raw)
        _write(frame, path)
        return frame

    def get_daily_bars(self, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        start = pd.Timestamp(start).normalize()
        end = pd.Timestamp(end).normalize()
        frames: list[pd.DataFrame] = []
        for trade_date in self._open_dates(start, end):
            key = pd.Timestamp(trade_date).strftime("%Y%m%d")
            path = self.cache_dir / "daily" / f"{key}.parquet"
            cached = _read(path)
            if cached is None:
                raw = self._query("daily", trade_date=key, fields="ts_code,trade_date,amount")
                cached = normalize_bars(raw)
                _write(cached, path)
                time.sleep(self.pause_seconds)
            frames.append(cached)
        return _concat(frames, BAR_COLUMNS)

    def get_index_members(self, index_code: str, asof: pd.Timestamp) -> pd.DataFrame:
        asof = pd.Timestamp(asof).normalize()
        start = asof - pd.Timedelta(days=120)
        weights = self.get_index_weights(index_code, start, asof)
        return select_index_snapshot(weights, asof)

    def get_index_weights(self, index_code: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """按月取指数权重。单次停在 300 行时，拆成更短的窗口，避免沪深300被截断。"""
        start = pd.Timestamp(start).normalize()
        end = pd.Timestamp(end).normalize()
        frames: list[pd.DataFrame] = []
        cursor = start
        while cursor <= end:
            month_end = min(end, cursor + pd.offsets.MonthEnd(0))
            frames.append(self._index_weight_window(index_code, cursor, month_end))
            cursor = month_end + pd.Timedelta(days=1)
        if not frames:
            return pd.DataFrame()
        return pd.concat(frames, ignore_index=True)

    def _index_weight_window(self, index_code: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        path = self.cache_dir / "index_weight" / f"{index_code}_{start:%Y%m%d}_{end:%Y%m%d}.parquet"
        cached = _read(path)
        if cached is None:
            cached = self._query(
                "index_weight",
                index_code=index_code,
                start_date=start.strftime("%Y%m%d"),
                end_date=end.strftime("%Y%m%d"),
            )
            _write(cached if cached is not None else pd.DataFrame(), path)
            time.sleep(self.pause_seconds)
        if cached is None or cached.empty:
            return pd.DataFrame()
        dates = pd.to_datetime(cached["trade_date"], errors="coerce") if "trade_date" in cached.columns else pd.Series(dtype="datetime64[ns]")
        if len(cached) == 300 and dates.nunique(dropna=True) > 1 and (end - start).days > 7:
            mid = start + (end - start) / 2
            left = self._index_weight_window(index_code, start, mid.normalize())
            right = self._index_weight_window(index_code, mid.normalize() + pd.Timedelta(days=1), end)
            return pd.concat([left, right], ignore_index=True)
        return cached

    def get_balance_sheets(self, periods: Sequence[str]) -> pd.DataFrame:
        return self._financials(
            periods,
            vip_api="balancesheet_vip",
            code_api="balancesheet",
            fields=_BALANCE_FIELDS,
            cache_name="balancesheet",
            normalize=normalize_balance_sheet,
            columns=BALANCE_COLUMNS,
        )

    def get_indicators(self, periods: Sequence[str]) -> pd.DataFrame:
        frame = self._financials(
            periods,
            vip_api="fina_indicator_vip",
            code_api="fina_indicator",
            fields=_INDICATOR_FIELDS,
            cache_name="fina_indicator",
            normalize=normalize_indicator,
            columns=INDICATOR_COLUMNS,
        )
        return annual_indicators(frame)

    def get_income_statements(self, periods: Sequence[str]) -> pd.DataFrame:
        return self._financials(
            periods,
            vip_api="income_vip",
            code_api="income",
            fields=_INCOME_FIELDS,
            cache_name="income",
            normalize=normalize_income_statement,
            columns=INCOME_COLUMNS,
        )

    def get_cash_flows(self, periods: Sequence[str]) -> pd.DataFrame:
        return self._financials(
            periods,
            vip_api="cashflow_vip",
            code_api="cashflow",
            fields=_CASHFLOW_FIELDS,
            cache_name="cashflow",
            normalize=normalize_cash_flow,
            columns=CASHFLOW_COLUMNS,
        )

    def get_factor_indicators(self, periods: Sequence[str]) -> pd.DataFrame:
        return self._financials(
            periods,
            vip_api="fina_indicator_vip",
            code_api="fina_indicator",
            fields=_FACTOR_INDICATOR_FIELDS,
            cache_name="fina_factor",
            normalize=normalize_factor_indicator,
            columns=FACTOR_INDICATOR_COLUMNS,
        )

    def get_closes(self, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """按交易日缓存全市场未复权收盘价。"""
        return self._by_trade_date(
            start,
            end,
            folder="close_daily",
            api="daily",
            fields="ts_code,trade_date,close",
            normalize=normalize_close,
            columns=CLOSE_COLUMNS,
        )

    def get_adj_factors(self, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """按交易日缓存全市场复权因子。"""
        return self._by_trade_date(
            start,
            end,
            folder="adj_factor",
            api="adj_factor",
            fields="ts_code,trade_date,adj_factor",
            normalize=normalize_adj_factor,
            columns=ADJ_COLUMNS,
        )

    def get_daily_basic_history(self, dates: list[pd.Timestamp]) -> pd.DataFrame:
        frames = [self._daily_basic_on(pd.Timestamp(day).normalize()) for day in dates]
        frames = [frame for frame in frames if frame is not None and not frame.empty]
        if not frames:
            return pd.DataFrame(columns=DAILY_BASIC_COLUMNS)
        return pd.concat(frames, ignore_index=True)

    def get_daily_basic(self, asof: pd.Timestamp) -> pd.DataFrame:
        """不晚于 asof、且已经有收盘和市值的最近交易日。"""
        asof = pd.Timestamp(asof).normalize()
        sessions = self._open_dates(asof - pd.Timedelta(days=15), asof)
        for session in reversed(sessions):
            frame = self._daily_basic_on(session)
            if not frame.empty:
                return frame
        return pd.DataFrame(columns=DAILY_BASIC_COLUMNS)

    def _daily_basic_on(self, session: pd.Timestamp) -> pd.DataFrame:
        key = pd.Timestamp(session).strftime("%Y%m%d")
        path = self.cache_dir / "daily_basic" / f"{key}.parquet"
        cached = _read(path)
        if cached is not None and not cached.empty:
            return cached
        raw = self._query("daily_basic", trade_date=key, fields="ts_code,trade_date,close,total_mv")
        frame = normalize_daily_basic(raw)
        if frame.empty:
            return frame
        _write(frame, path)
        return frame

    def get_dividends(self, ts_codes: Sequence[str]) -> pd.DataFrame:
        codes = list(dict.fromkeys(str(code) for code in ts_codes))
        frames: list[pd.DataFrame] = []
        folder = self.cache_dir / "dividend" / "by_code"
        memory = getattr(self, "_dividend_memory", None)
        if memory is None:
            memory = {}
            self._dividend_memory = memory
        for index, code in enumerate(codes, start=1):
            path = folder / f"{code}.parquet"
            cached = memory.get(code)
            if cached is None:
                cached = _read(path)
            if cached is None:
                raw = self._query("dividend", ts_code=code, fields=_DIVIDEND_FIELDS)
                cached = normalize_dividends(raw)
                _write(cached, path)
                time.sleep(self.pause_seconds)
            memory[code] = cached
            frames.append(cached)
            if codes and (index % 200 == 0 or index == len(codes)):
                logger.info("dividend 已覆盖 %s/%s", index, len(codes))
        return _concat(frames, DIVIDEND_COLUMNS)

    def get_daily_prices(self, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        start = pd.Timestamp(start).normalize()
        end = pd.Timestamp(end).normalize()
        frames: list[pd.DataFrame] = []
        for trade_date in self._open_dates(start, end):
            key = pd.Timestamp(trade_date).strftime("%Y%m%d")
            path = self.cache_dir / "daily_price" / f"{key}.parquet"
            cached = _read(path)
            if cached is None:
                raw = self._query("daily", trade_date=key, fields="ts_code,trade_date,open,pre_close")
                cached = normalize_prices(raw)
                _write(cached, path)
                time.sleep(self.pause_seconds)
            frames.append(cached)
        return _concat(frames, PRICE_COLUMNS)

    def get_ohlc(self, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        start = pd.Timestamp(start).normalize()
        end = pd.Timestamp(end).normalize()
        frames: list[pd.DataFrame] = []
        for trade_date in self._open_dates(start, end):
            key = pd.Timestamp(trade_date).strftime("%Y%m%d")
            path = self.cache_dir / "ohlc" / f"{key}.parquet"
            cached = _read(path)
            if cached is None:
                raw = self._query("daily", trade_date=key, fields="ts_code,trade_date,open,high,low,close")
                cached = normalize_ohlc(raw)
                _write(cached, path)
                time.sleep(self.pause_seconds)
            frames.append(cached)
        return _concat(frames, OHLC_COLUMNS)

    def get_stock_ohlc(self, ts_code: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """按代码和年份缓存。历史年份不再变，当年缓存只留一天。"""
        start = pd.Timestamp(start).normalize()
        end = pd.Timestamp(end).normalize()
        code = str(ts_code)
        this_year = pd.Timestamp.today().year
        frames: list[pd.DataFrame] = []
        for year in range(start.year, end.year + 1):
            path = self.cache_dir / "ohlc_code" / f"{code}_{year}.parquet"
            cached = _read_fresh(path, max_age_days=1) if year >= this_year else _read(path)
            if cached is None:
                raw = self._query(
                    "daily",
                    ts_code=code,
                    start_date=f"{year}0101",
                    end_date=f"{year}1231",
                    fields="ts_code,trade_date,open,high,low,close",
                )
                cached = normalize_ohlc(raw)
                _write(cached, path)
                time.sleep(self.pause_seconds)
            frames.append(cached)
        frame = _concat(frames, OHLC_COLUMNS)
        if frame.empty:
            return frame
        dates = pd.to_datetime(frame["trade_date"], errors="coerce")
        return frame.loc[dates.between(start, end)].reset_index(drop=True)

    def get_index_daily(self, index_code: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        start = pd.Timestamp(start).normalize()
        end = pd.Timestamp(end).normalize()
        path = self.cache_dir / "index_daily" / f"{index_code}_{start:%Y%m%d}_{end:%Y%m%d}.parquet"
        cached = _read(path)
        if cached is not None:
            return cached
        raw = self._query(
            "index_daily",
            ts_code=index_code,
            start_date=start.strftime("%Y%m%d"),
            end_date=end.strftime("%Y%m%d"),
            fields="ts_code,trade_date,close",
        )
        frame = normalize_index_daily(raw)
        _write(frame, path)
        return frame

    def get_fund_daily(self, ts_code: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """按代码和年份缓存场内 ETF 日线行情。"""
        start = pd.Timestamp(start).normalize()
        end = pd.Timestamp(end).normalize()
        code = str(ts_code)
        this_year = pd.Timestamp.today().year
        frames: list[pd.DataFrame] = []
        for year in range(start.year, end.year + 1):
            path = self.cache_dir / "fund_daily" / f"{code}_{year}.parquet"
            cached = _read_fresh(path, max_age_days=1) if year >= this_year else _read(path)
            if cached is None:
                raw = self._query(
                    "fund_daily",
                    ts_code=code,
                    start_date=f"{year}0101",
                    end_date=f"{year}1231",
                    fields="ts_code,trade_date,open,high,low,close",
                )
                cached = normalize_ohlc(raw)
                _write(cached, path)
                time.sleep(self.pause_seconds)
            frames.append(cached)
        frame = _concat(frames, OHLC_COLUMNS)
        if frame.empty:
            return frame
        dates = pd.to_datetime(frame["trade_date"], errors="coerce")
        return frame.loc[dates.between(start, end)].sort_values("trade_date").reset_index(drop=True)

    def get_fund_adj(self, ts_code: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """按代码和年份缓存场内 ETF 复权因子。"""
        start = pd.Timestamp(start).normalize()
        end = pd.Timestamp(end).normalize()
        code = str(ts_code)
        this_year = pd.Timestamp.today().year
        frames: list[pd.DataFrame] = []
        for year in range(start.year, end.year + 1):
            path = self.cache_dir / "fund_adj" / f"{code}_{year}.parquet"
            cached = _read_fresh(path, max_age_days=1) if year >= this_year else _read(path)
            if cached is None:
                raw = self._query(
                    "fund_adj",
                    ts_code=code,
                    start_date=f"{year}0101",
                    end_date=f"{year}1231",
                    fields="ts_code,trade_date,adj_factor",
                )
                cached = normalize_fund_adj(raw)
                _write(cached, path)
                time.sleep(self.pause_seconds)
            frames.append(cached)
        frame = _concat(frames, FUND_ADJ_COLUMNS)
        if frame.empty:
            return frame
        dates = pd.to_datetime(frame["trade_date"], errors="coerce")
        return frame.loc[dates.between(start, end)].sort_values("trade_date").reset_index(drop=True)

    def _by_trade_date(
        self,
        start: pd.Timestamp,
        end: pd.Timestamp,
        *,
        folder: str,
        api: str,
        fields: str,
        normalize,
        columns: list[str],
    ) -> pd.DataFrame:
        start = pd.Timestamp(start).normalize()
        end = pd.Timestamp(end).normalize()
        frames: list[pd.DataFrame] = []
        dates = self._open_dates(start, end)
        for index, trade_date in enumerate(dates, start=1):
            key = pd.Timestamp(trade_date).strftime("%Y%m%d")
            path = self.cache_dir / folder / f"{key}.parquet"
            cached = _read(path)
            if cached is None:
                raw = self._query(api, trade_date=key, fields=fields)
                cached = normalize(raw)
                _write(cached, path)
                time.sleep(self.pause_seconds)
            frames.append(cached)
            if dates and (index % 40 == 0 or index == len(dates)):
                logger.info("%s 已覆盖 %s/%s", api, index, len(dates))
        return _concat(frames, columns)

    def _financials(
        self,
        periods: Sequence[str],
        *,
        vip_api: str,
        code_api: str,
        fields: str,
        cache_name: str,
        normalize: Callable[[pd.DataFrame], pd.DataFrame],
        columns: list[str],
    ) -> pd.DataFrame:
        period_list = [str(period) for period in periods]
        cached, missing = self._read_period_cache(cache_name, period_list, columns)
        if not missing:
            return _concat(cached, columns)
        try:
            fetched: list[pd.DataFrame] = []
            for period in missing:
                raw = self._query(vip_api, period=period, fields=fields)
                frame = normalize(raw)
                _write(frame, self._period_path(cache_name, period))
                fetched.append(frame)
                time.sleep(self.pause_seconds)
        except (TusharePermissionError, AttributeError) as exc:
            logger.info("%s 不可用（%s），改为按股票代码拉取并缓存", vip_api, exc)
            history = self._financials_by_code(code_api, fields, cache_name, normalize, columns)
            sliced = filter_periods(history, period_list)
            for period in period_list:
                _write(filter_periods(sliced, [period]), self._period_path(cache_name, period))
            return sliced
        return _concat([*cached, *fetched], columns)

    def _financials_by_code(
        self,
        code_api: str,
        fields: str,
        cache_name: str,
        normalize: Callable[[pd.DataFrame], pd.DataFrame],
        columns: list[str],
    ) -> pd.DataFrame:
        codes = self._stock_basic()["ts_code"].astype(str).tolist()
        frames: list[pd.DataFrame] = []
        folder = self.cache_dir / cache_name / "by_code"
        for index, code in enumerate(codes, start=1):
            path = folder / f"{code}.parquet"
            cached = _read(path)
            if cached is None or not set(columns) <= set(cached.columns):
                raw = self._query(code_api, ts_code=code, fields=fields)
                cached = normalize(raw)
                _write(cached, path)
                time.sleep(self.pause_seconds)
            frames.append(cached)
            if index % 200 == 0 or index == len(codes):
                logger.info("%s 已覆盖 %s/%s", code_api, index, len(codes))
        return _concat(frames, columns)

    def _stock_basic(self) -> pd.DataFrame:
        path = self.cache_dir / "stock_basic.parquet"
        cached = _read_fresh(path, max_age_days=1)
        if cached is not None and {"industry", "name"} <= set(cached.columns):
            return cached
        frames: list[pd.DataFrame] = []
        for status in ("L", "D", "P"):
            raw = self._query(
                "stock_basic",
                exchange="",
                list_status=status,
                fields="ts_code,name,list_date,delist_date,list_status,industry",
            )
            if not raw.empty:
                frames.append(raw)
            time.sleep(self.pause_seconds)
        basic = normalize_instruments(_concat(frames)).drop_duplicates("ts_code", keep="last")
        _write(basic, path)
        return basic

    def _open_dates(self, start: pd.Timestamp, end: pd.Timestamp) -> list[pd.Timestamp]:
        path = self.cache_dir / "trade_cal" / f"{start:%Y%m%d}_{end:%Y%m%d}.parquet"
        cached = _read(path)
        if cached is None:
            raw = self._query(
                "trade_cal",
                exchange="SSE",
                start_date=start.strftime("%Y%m%d"),
                end_date=end.strftime("%Y%m%d"),
                is_open="1",
            )
            if raw.empty or "cal_date" not in raw.columns:
                cached = pd.DataFrame(columns=["cal_date"])
            else:
                cached = pd.DataFrame({"cal_date": pd.to_datetime(raw["cal_date"])})
            _write(cached, path)
        if cached.empty:
            return []
        return sorted(pd.to_datetime(cached["cal_date"]).tolist())

    def _read_period_cache(
        self,
        cache_name: str,
        periods: list[str],
        columns: list[str],
    ) -> tuple[list[pd.DataFrame], list[str]]:
        cached: list[pd.DataFrame] = []
        missing: list[str] = []
        for period in periods:
            frame = _read(self._period_path(cache_name, period))
            if frame is None or not set(columns) <= set(frame.columns):
                missing.append(period)
            else:
                cached.append(frame)
        return cached, missing

    def _period_path(self, cache_name: str, period: str) -> Path:
        return self.cache_dir / cache_name / "period" / f"{period}.parquet"

    def _api(self) -> object:
        if self._pro is None:
            _load_dotenv()
            token = self._token or os.environ.get("SXSC_TUSHARE_TOKEN", "")
            if not token:
                raise RuntimeError(
                    "缺少 SXSC_TUSHARE_TOKEN。复制 .env.example 为 .env 后填入山西证券 token，或直接设置环境变量。"
                )
            try:
                import sxsc_tushare as sx
            except ImportError as exc:
                raise RuntimeError(
                    "未安装 sxsc_tushare。在仓库根目录执行 pip install -e . 。这不是公开版 tushare。"
                ) from exc
            sx.set_token(token)
            self._pro = sx.get_api(env=self._env)
        return self._pro

    def _hourly_path(self) -> Path:
        return self.cache_dir / "hourly_calls.json"

    def _load_hourly_history(self) -> None:
        path = self._hourly_path()
        if not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        now = time.time()
        window = self.hourly_window_seconds
        for api, stamps in raw.items():
            history: deque[float] = deque()
            for stamp in stamps:
                try:
                    value = float(stamp)
                except (TypeError, ValueError):
                    continue
                if now - value < window:
                    history.append(value)
            if history:
                self._hourly_history[str(api)] = history

    def _save_hourly_history(self) -> None:
        path = self._hourly_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {api: list(stamps) for api, stamps in self._hourly_history.items() if stamps}
        path.write_text(json.dumps(payload), encoding="utf-8")

    def _reserve_hourly_call(self, api_name: str) -> None:
        """同一接口在滚动一小时内达到阈值后先等待，避免触发券商的 4000 次上限。"""
        budget = self.hourly_call_budget
        if budget <= 0:
            return
        window = self.hourly_window_seconds
        now = time.time()
        history = self._hourly_history.setdefault(api_name, deque())
        while history and now - history[0] >= window:
            history.popleft()
        if len(history) >= budget:
            wait = window - (now - history[0])
            if wait > 0:
                logger.warning(
                    "%s 已到每小时阈值 %s/%s，暂停 %.0f 秒",
                    api_name,
                    budget,
                    HOURLY_CALL_CAP,
                    wait,
                )
                started = now
                time.sleep(wait)
                now = max(time.time(), started + wait)
            while history and now - history[0] >= window:
                history.popleft()
        history.append(now)
        self._save_hourly_history()

    def _query(self, api_name: str, **kwargs: object) -> pd.DataFrame:
        last_error: Exception | None = None
        for attempt in range(6):
            self._reserve_hourly_call(api_name)
            try:
                result = getattr(self._api(), api_name)(**kwargs)
            except (TusharePermissionError, AttributeError):
                raise
            except Exception as exc:
                text = str(exc)
                hourly = "每小时" in text
                if hourly and attempt < 2:
                    logger.warning("%s 达到每小时上限，65 分钟后继续", api_name)
                    time.sleep(3900)
                    last_error = exc
                    continue
                if (_is_rate_limit(text) or _is_transient(text)) and attempt < 5:
                    time.sleep(min(60.0, 2**attempt + self.pause_seconds))
                    last_error = exc
                    continue
                if _is_permission(text):
                    raise TusharePermissionError(text) from exc
                raise
            if result is None:
                return pd.DataFrame()
            return result
        raise RuntimeError(f"{api_name} 连续请求失败") from last_error


def _is_permission(message: str) -> bool:
    if _is_rate_limit(message):
        return False
    return any(marker in message for marker in _PERMISSION_MARKERS)


def _is_rate_limit(message: str) -> bool:
    lowered = message.lower()
    return any(marker in message or marker in lowered for marker in _RATE_MARKERS)


def _is_transient(message: str) -> bool:
    lowered = message.lower()
    return any(marker in message or marker in lowered for marker in _TRANSIENT_MARKERS)


def _load_dotenv() -> None:
    candidates = [Path.cwd() / ".env", Path(__file__).resolve().parent.parent / ".env"]
    for path in candidates:
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            text = line.strip()
            if not text or text.startswith("#") or "=" not in text:
                continue
            key, value = text.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _read(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    return pd.read_parquet(path)


def _read_fresh(path: Path, max_age_days: float) -> pd.DataFrame | None:
    if not path.exists():
        return None
    age_seconds = time.time() - path.stat().st_mtime
    if age_seconds >= max_age_days * 86400:
        return None
    return pd.read_parquet(path)


def _write(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(path, index=False)


def _concat(frames: list[pd.DataFrame], columns: list[str] | None = None) -> pd.DataFrame:
    usable = [frame for frame in frames if frame is not None and not frame.empty]
    if not usable:
        return pd.DataFrame(columns=columns or [])
    return pd.concat(usable, ignore_index=True)
