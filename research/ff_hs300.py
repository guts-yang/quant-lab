"""沪深300 五因子回归。因子收益来自全 A 股，alpha 是回归截距，残差不改名。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from factors.fundamental.common import CONSOLIDATED_REPORTS, announced_history
from research.macro import book_to_market, investment_growth, profitability

MIN_WEEKS = 40
FACTOR_COLUMNS = ("mkt_excess", "smb", "hml", "rmw", "cma")


def adjusted_closes(closes: pd.DataFrame | None, factors: pd.DataFrame | None) -> pd.DataFrame:
    """复权收盘价 = 未复权收盘价 × 复权因子。缺任一端的行丢掉。"""
    if closes is None or factors is None or closes.empty or factors.empty:
        return pd.DataFrame(columns=["ts_code", "trade_date", "adj_close"])
    left = closes.copy()
    right = factors.copy()
    left["trade_date"] = pd.to_datetime(left["trade_date"], errors="coerce")
    right["trade_date"] = pd.to_datetime(right["trade_date"], errors="coerce")
    left["close"] = pd.to_numeric(left["close"], errors="coerce")
    right["adj_factor"] = pd.to_numeric(right["adj_factor"], errors="coerce")
    merged = left.merge(right, on=["ts_code", "trade_date"], how="inner")
    merged = merged.dropna(subset=["close", "adj_factor"])
    merged = merged.loc[(merged["close"] > 0) & (merged["adj_factor"] > 0)]
    merged["adj_close"] = merged["close"] * merged["adj_factor"]
    return merged.loc[:, ["ts_code", "trade_date", "adj_close"]].reset_index(drop=True)


def weekly_returns(adj_closes: pd.DataFrame | None) -> pd.DataFrame:
    """每周最后一个交易日的复权收盘价，再算周收益。不足两端则没有该周。"""
    if adj_closes is None or adj_closes.empty:
        return pd.DataFrame(columns=["ts_code", "week", "adj_close", "weekly_return"])
    frame = adj_closes.copy()
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce")
    frame["adj_close"] = pd.to_numeric(frame["adj_close"], errors="coerce")
    frame = frame.dropna(subset=["ts_code", "trade_date", "adj_close"])
    frame["week"] = frame["trade_date"].dt.to_period("W-FRI").dt.end_time.dt.normalize()
    last = frame.sort_values("trade_date").groupby(["ts_code", "week"], as_index=False).tail(1)
    last = last.sort_values(["ts_code", "week"])
    last["weekly_return"] = last.groupby("ts_code")["adj_close"].pct_change()
    return last.loc[:, ["ts_code", "week", "trade_date", "adj_close", "weekly_return"]].reset_index(drop=True)


def weekly_risk_free(annual_rate: float | None) -> float | None:
    if annual_rate is None or annual_rate <= -1:
        return None
    return float((1.0 + float(annual_rate)) ** (1.0 / 52.0) - 1.0)


def month_end_sessions(trade_dates: pd.Series | list) -> list[pd.Timestamp]:
    dates = pd.to_datetime(pd.Series(list(trade_dates)), errors="coerce").dropna().sort_values()
    if dates.empty:
        return []
    frame = pd.DataFrame({"trade_date": dates})
    frame["month"] = frame["trade_date"].dt.to_period("M")
    ends = frame.groupby("month", as_index=False)["trade_date"].max()
    return [pd.Timestamp(value).normalize() for value in ends["trade_date"]]


def characteristics_on(
    asof: pd.Timestamp,
    market: pd.DataFrame,
    balances: pd.DataFrame,
    incomes: pd.DataFrame,
) -> pd.DataFrame:
    """形成日已经公告的年报特征。市值用形成日总市值。"""
    asof = pd.Timestamp(asof).normalize()
    caps = _market_on(market, asof)
    balance = _latest_annual(balances, asof)
    prior = _prior_annual_assets(balances, asof, balance)
    income = _latest_annual(incomes, asof)
    frame = caps.merge(balance, on="ts_code", how="left").merge(prior, on="ts_code", how="left")
    frame = frame.merge(income, on="ts_code", how="left", suffixes=("", "_income"))
    rows = []
    for record in frame.itertuples(index=False):
        equity = _num(getattr(record, "equity", None))
        assets = _num(getattr(record, "total_assets", None))
        assets_then = _num(getattr(record, "prior_assets", None))
        income_attr = _num(getattr(record, "n_income_attr", None))
        market_value = _num(getattr(record, "total_mv", None))
        rows.append(
            {
                "ts_code": record.ts_code,
                "total_mv": market_value,
                "bm": book_to_market(equity, market_value),
                "op": profitability(income_attr, equity),
                "inv": investment_growth(assets, assets_then),
            }
        )
    return pd.DataFrame(rows)


def factor_returns(
    weekly: pd.DataFrame,
    characteristics: dict[pd.Timestamp, pd.DataFrame],
    weekly_rf: float | None,
) -> pd.DataFrame:
    """按上月末特征分组，计算其后各周的因子收益。缺一组时该周对应因子留空。"""
    if weekly is None or weekly.empty or not characteristics or weekly_rf is None:
        return pd.DataFrame(columns=["week", "mkt", "mkt_excess", "smb", "hml", "rmw", "cma"])
    formations = sorted(characteristics)
    weeks = sorted(pd.to_datetime(weekly["week"]).dropna().unique())
    rows = []
    for week in weeks:
        week = pd.Timestamp(week).normalize()
        formed = [day for day in formations if day < week]
        if not formed:
            continue
        chars = characteristics[formed[-1]]
        sample = weekly.loc[weekly["week"].eq(week), ["ts_code", "weekly_return"]]
        merged = chars.merge(sample, on="ts_code", how="inner").dropna(subset=["weekly_return", "total_mv"])
        merged = merged.loc[merged["total_mv"] > 0]
        mkt = _weighted_return(merged)
        smb_bm, hml = _two_by_three(merged, "bm", high_minus_low=True)
        smb_op, rmw = _two_by_three(merged, "op", high_minus_low=True)
        smb_inv, cma_raw = _two_by_three(merged, "inv", high_minus_low=True)
        smb_parts = [value for value in (smb_bm, smb_op, smb_inv) if value is not None]
        rows.append(
            {
                "week": week,
                "formation": formed[-1],
                "mkt": mkt,
                "mkt_excess": None if mkt is None else mkt - float(weekly_rf),
                "smb": None if not smb_parts else float(sum(smb_parts) / len(smb_parts)),
                "hml": hml,
                "rmw": rmw,
                "cma": None if cma_raw is None else -float(cma_raw),
            }
        )
    return pd.DataFrame(rows)


def fit_five_factor(
    stock_weekly: pd.DataFrame,
    factors: pd.DataFrame,
    weekly_rf: float | None,
    *,
    min_weeks: int = MIN_WEEKS,
) -> dict:
    """五因子回归。样本不足或因子缺失时 alpha 留空。"""
    empty = {
        "alpha": None,
        "beta_mkt": None,
        "beta_smb": None,
        "beta_hml": None,
        "beta_rmw": None,
        "beta_cma": None,
        "r_squared": None,
        "n_weeks": 0,
    }
    if stock_weekly is None or factors is None or stock_weekly.empty or factors.empty or weekly_rf is None:
        return empty
    left = stock_weekly.loc[:, ["week", "weekly_return"]].copy()
    right = factors.loc[:, ["week", *FACTOR_COLUMNS]].copy()
    left["week"] = pd.to_datetime(left["week"])
    right["week"] = pd.to_datetime(right["week"])
    merged = left.merge(right, on="week", how="inner").dropna()
    empty["n_weeks"] = int(len(merged))
    if len(merged) < min_weeks:
        return empty
    y = merged["weekly_return"].to_numpy(dtype=float) - float(weekly_rf)
    x = np.column_stack([np.ones(len(merged)), merged.loc[:, list(FACTOR_COLUMNS)].to_numpy(dtype=float)])
    if np.linalg.matrix_rank(x) < x.shape[1]:
        return empty
    coef, *_ = np.linalg.lstsq(x, y, rcond=None)
    fitted = x @ coef
    ss_res = float(np.sum((y - fitted) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    return {
        "alpha": float(coef[0]),
        "beta_mkt": float(coef[1]),
        "beta_smb": float(coef[2]),
        "beta_hml": float(coef[3]),
        "beta_rmw": float(coef[4]),
        "beta_cma": float(coef[5]),
        "r_squared": None if ss_tot <= 0 else 1.0 - ss_res / ss_tot,
        "n_weeks": int(len(merged)),
    }


def interval_adjusted_return(adj_closes: pd.DataFrame, code: str, start: object, end: object) -> float | None:
    series = adj_closes.loc[adj_closes["ts_code"].eq(code), ["trade_date", "adj_close"]].copy()
    if series.empty:
        return None
    series["trade_date"] = pd.to_datetime(series["trade_date"])
    series = series.dropna().sort_values("trade_date")
    start_ts = pd.Timestamp(start).normalize()
    end_ts = pd.Timestamp(end).normalize()
    before_start = series.loc[series["trade_date"] <= start_ts]
    before_end = series.loc[series["trade_date"] <= end_ts]
    if before_start.empty or before_end.empty:
        return None
    first = float(before_start["adj_close"].iloc[-1])
    last = float(before_end["adj_close"].iloc[-1])
    if first <= 0:
        return None
    return last / first - 1.0


def build_screen_rows(
    members: pd.DataFrame,
    names: dict[str, str],
    adj_closes: pd.DataFrame,
    weekly: pd.DataFrame,
    factors: pd.DataFrame,
    *,
    start: object,
    end: object,
    annual_rf: float | None,
) -> list[dict]:
    weekly_rf = weekly_risk_free(annual_rf)
    rows = []
    if members is None or members.empty:
        return rows
    for record in members.itertuples(index=False):
        code = str(record.ts_code)
        stock_weekly = weekly.loc[weekly["ts_code"].eq(code)]
        fit = fit_five_factor(stock_weekly, factors, weekly_rf)
        stock_return = interval_adjusted_return(adj_closes, code, start, end)
        excess = None if stock_return is None or annual_rf is None else stock_return - float(annual_rf)
        rows.append(
            {
                "ts_code": code,
                "name": names.get(code, ""),
                "weight": _num(getattr(record, "weight", None)),
                "stock_return": stock_return,
                "excess_return": excess,
                "alpha": fit["alpha"],
                "beta_mkt": fit["beta_mkt"],
                "beta_smb": fit["beta_smb"],
                "beta_hml": fit["beta_hml"],
                "beta_rmw": fit["beta_rmw"],
                "beta_cma": fit["beta_cma"],
                "r_squared": fit["r_squared"],
                "n_weeks": fit["n_weeks"],
            }
        )
    rows.sort(key=lambda row: (row["alpha"] is None, -(row["alpha"] or 0.0), row["ts_code"]))
    return rows


def _market_on(market: pd.DataFrame, asof: pd.Timestamp) -> pd.DataFrame:
    if market is None or market.empty:
        return pd.DataFrame(columns=["ts_code", "total_mv"])
    frame = market.copy()
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce")
    frame["total_mv"] = pd.to_numeric(frame["total_mv"], errors="coerce")
    visible = frame.loc[frame["trade_date"].notna() & frame["trade_date"].le(asof)]
    if visible.empty:
        return pd.DataFrame(columns=["ts_code", "total_mv"])
    latest = visible["trade_date"].max()
    snap = visible.loc[visible["trade_date"].eq(latest), ["ts_code", "total_mv"]]
    return snap.drop_duplicates("ts_code", keep="last")


def _latest_annual(reports: pd.DataFrame, asof: pd.Timestamp) -> pd.DataFrame:
    history = announced_history(reports, asof, allowed_report_types=CONSOLIDATED_REPORTS)
    if history is None or history.empty:
        return pd.DataFrame(columns=["ts_code"])
    end = pd.to_datetime(history["end_date"], errors="coerce")
    annual = history.loc[end.dt.month.eq(12) & end.dt.day.eq(31)].copy()
    if annual.empty:
        return pd.DataFrame(columns=["ts_code"])
    annual = annual.sort_values("end_date").groupby("ts_code", as_index=False).tail(1)
    return annual


def _prior_annual_assets(reports: pd.DataFrame, asof: pd.Timestamp, latest: pd.DataFrame) -> pd.DataFrame:
    history = announced_history(reports, asof, allowed_report_types=CONSOLIDATED_REPORTS)
    if history is None or history.empty or latest is None or latest.empty:
        return pd.DataFrame(columns=["ts_code", "prior_assets"])
    end = pd.to_datetime(history["end_date"], errors="coerce")
    annual = history.loc[end.dt.month.eq(12) & end.dt.day.eq(31), ["ts_code", "end_date", "total_assets"]].copy()
    rows = []
    latest_end = latest.set_index("ts_code")["end_date"] if "end_date" in latest.columns else pd.Series(dtype="datetime64[ns]")
    for code, end_date in latest_end.items():
        prior_end = pd.Timestamp(end_date) - pd.DateOffset(years=1)
        hit = annual.loc[annual["ts_code"].eq(code) & pd.to_datetime(annual["end_date"]).eq(prior_end)]
        if hit.empty:
            continue
        rows.append({"ts_code": code, "prior_assets": hit["total_assets"].iloc[-1]})
    return pd.DataFrame(rows, columns=["ts_code", "prior_assets"])


def _two_by_three(frame: pd.DataFrame, column: str, *, high_minus_low: bool) -> tuple[float | None, float | None]:
    usable = frame.dropna(subset=[column, "total_mv", "weekly_return"])
    usable = usable.loc[usable["total_mv"] > 0]
    if len(usable) < 6:
        return None, None
    size_cut = float(usable["total_mv"].median())
    low_cut = float(usable[column].quantile(0.3))
    high_cut = float(usable[column].quantile(0.7))
    small = usable["total_mv"] <= size_cut
    low = usable[column] <= low_cut
    high = usable[column] >= high_cut
    mid = ~low & ~high
    groups = {
        "sl": usable.loc[small & low],
        "sm": usable.loc[small & mid],
        "sh": usable.loc[small & high],
        "bl": usable.loc[~small & low],
        "bm": usable.loc[~small & mid],
        "bh": usable.loc[~small & high],
    }
    returns = {name: _weighted_return(group) for name, group in groups.items()}
    if any(value is None for value in returns.values()):
        return None, None
    smb = (returns["sl"] + returns["sm"] + returns["sh"]) / 3.0 - (returns["bl"] + returns["bm"] + returns["bh"]) / 3.0
    spread = (returns["sh"] + returns["bh"]) / 2.0 - (returns["sl"] + returns["bl"]) / 2.0
    if not high_minus_low:
        spread = -spread
    return float(smb), float(spread)


def _weighted_return(frame: pd.DataFrame) -> float | None:
    if frame is None or frame.empty:
        return None
    weights = pd.to_numeric(frame["total_mv"], errors="coerce")
    values = pd.to_numeric(frame["weekly_return"], errors="coerce")
    valid = weights.notna() & values.notna() & (weights > 0)
    if not valid.any():
        return None
    return float(np.average(values[valid], weights=weights[valid]))


def _num(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:
        return None
    return number
