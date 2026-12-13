"""创业板 ETF / 纳指 ETF / 上证指数动量轮动策略本地回测验证脚本。

直接复用 ptrade/etf_momentum_rotation.py 的纯决策函数，基于仓库数据源拉取
2014-01-02 至今的前复权日线数据，对比多种「近一个月涨幅」窗口口径与原图逐年表现。
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import pandas as pd

from core.metrics import performance
from core.tushare_provider import TushareProvider
from ptrade.etf_momentum_rotation import (
    CHINEXT_ETF,
    COMMISSION_RATIO,
    MIN_MOMENTUM,
    NASDAQ_ETF,
    SH_INDEX,
    compute_momentum,
    select_target,
    to_research,
)
from ptrade.plugins.triple_defense import TripleDefenseConfig, TripleDefensePlugin

# 原图 2014-01-02 至 2025-12-19 参考数据（年化 27.28%，含 1 天期逆回购）
SCREENSHOT_BENCHMARK: dict[int, dict[str, float]] = {
    2014: {"trades": 21, "win_rate": 0.5714, "ret": 0.1356, "avg_days": 10.05},
    2015: {"trades": 13, "win_rate": 0.5385, "ret": 1.0167, "avg_days": 18.23},
    2016: {"trades": 19, "win_rate": 0.4211, "ret": -0.0117, "avg_days": 10.11},
    2017: {"trades": 12, "win_rate": 0.8333, "ret": 0.1796, "avg_days": 22.50},
    2018: {"trades": 17, "win_rate": 0.4118, "ret": 0.1052, "avg_days": 12.41},
    2019: {"trades": 28, "win_rate": 0.5714, "ret": 0.3186, "avg_days": 9.89},
    2020: {"trades": 14, "win_rate": 0.5714, "ret": 0.6858, "avg_days": 17.71},
    2021: {"trades": 24, "win_rate": 0.5417, "ret": 0.2045, "avg_days": 11.38},
    2022: {"trades": 10, "win_rate": 0.4000, "ret": -0.0006, "avg_days": 13.70},
    2023: {"trades": 11, "win_rate": 0.3636, "ret": 0.2504, "avg_days": 20.45},
    2024: {"trades": 14, "win_rate": 0.5714, "ret": 0.3509, "avg_days": 20.36},
    2025: {"trades": 19, "win_rate": 0.4211, "ret": 0.3454, "avg_days": 15.63},
}


@dataclass(frozen=True)
class TradeRecord:
    code: str
    entry_date: pd.Timestamp
    exit_date: pd.Timestamp
    entry_price: float
    exit_price: float
    net_return: float
    holding_trading_days: int
    holding_calendar_days: int


@dataclass(frozen=True)
class BacktestResult:
    equity: pd.DataFrame
    trades: list[TradeRecord]
    metrics: dict[str, float]
    annual: pd.DataFrame
    stop_counts: dict[str, int] = field(default_factory=dict)


def build_adjusted_ohlc(daily: pd.DataFrame, adj: pd.DataFrame) -> pd.DataFrame:
    """用复权因子将 ETF 日线开高低收转为连续复权 OHLC 表。"""
    if daily.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close"])
    cols = [c for c in ("trade_date", "open", "high", "low", "close") if c in daily.columns]
    df = daily[cols].copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df = df.dropna(subset=["trade_date", "close"]).drop_duplicates("trade_date").sort_values("trade_date")
    if adj is not None and not adj.empty:
        factor = adj[["trade_date", "adj_factor"]].copy()
        factor["trade_date"] = pd.to_datetime(factor["trade_date"])
        factor = factor.dropna(subset=["trade_date", "adj_factor"]).drop_duplicates("trade_date")
        df = df.merge(factor, on="trade_date", how="left")
        df["adj_factor"] = df["adj_factor"].ffill().bfill().fillna(1.0)
    else:
        df["adj_factor"] = 1.0
    out = pd.DataFrame(index=df["trade_date"])
    for col in ("open", "high", "low", "close"):
        if col in df.columns:
            out[col] = df[col].astype(float).to_numpy() * df["adj_factor"].astype(float).to_numpy()
        else:
            out[col] = df["close"].astype(float).to_numpy() * df["adj_factor"].astype(float).to_numpy()
    return out.sort_index()


def build_adjusted_series(daily: pd.DataFrame, adj: pd.DataFrame) -> pd.Series:
    """用复权因子将 ETF 日线收盘价转为连续复权价格序列。"""
    ohlc = build_adjusted_ohlc(daily, adj)
    if ohlc.empty:
        return pd.Series(dtype=float)
    return ohlc["close"]


def load_rotation_data(
    provider: TushareProvider,
    start: pd.Timestamp,
    end: pd.Timestamp,
    chinext_code: str = CHINEXT_ETF,
    nasdaq_code: str = NASDAQ_ETF,
    index_code: str = SH_INDEX,
) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """拉取并对齐三标的复权收盘价面板，以及 ETF 的复权 OHLC 表。"""
    fetch_start = pd.Timestamp(start).normalize() - pd.Timedelta(days=60)
    fetch_end = pd.Timestamp(end).normalize()

    cyb_daily = provider.get_fund_daily(to_research(chinext_code), fetch_start, fetch_end)
    cyb_adj = provider.get_fund_adj(to_research(chinext_code), fetch_start, fetch_end)
    ndx_daily = provider.get_fund_daily(to_research(nasdaq_code), fetch_start, fetch_end)
    ndx_adj = provider.get_fund_adj(to_research(nasdaq_code), fetch_start, fetch_end)
    sh_daily = provider.get_index_daily(to_research(index_code), fetch_start, fetch_end)

    cyb_ohlc = build_adjusted_ohlc(cyb_daily, cyb_adj)
    ndx_ohlc = build_adjusted_ohlc(ndx_daily, ndx_adj)
    sh_df = sh_daily[["trade_date", "close"]].copy()
    sh_df["trade_date"] = pd.to_datetime(sh_df["trade_date"])
    sh_s = (
        sh_df.dropna(subset=["trade_date", "close"])
        .drop_duplicates("trade_date")
        .set_index("trade_date")["close"]
        .astype(float)
        .sort_index()
    )

    panel = pd.concat(
        {
            chinext_code: cyb_ohlc["close"],
            nasdaq_code: ndx_ohlc["close"],
            index_code: sh_s,
        },
        axis=1,
        sort=True,
    ).dropna()
    return panel.sort_index(), {chinext_code: cyb_ohlc, nasdaq_code: ndx_ohlc}


def load_rotation_prices(
    provider: TushareProvider,
    start: pd.Timestamp,
    end: pd.Timestamp,
    chinext_code: str = CHINEXT_ETF,
    nasdaq_code: str = NASDAQ_ETF,
    index_code: str = SH_INDEX,
) -> pd.DataFrame:
    """拉取并对齐三标的复权收盘价，列名为 PTrade 代码。"""
    panel, _ = load_rotation_data(provider, start, end, chinext_code, nasdaq_code, index_code)
    return panel


def _reference_index(
    dates: pd.DatetimeIndex,
    idx: int,
    window_mode: Literal["trading_days", "calendar_days", "calendar_month"],
    lookback: int,
) -> int | None:
    if window_mode == "trading_days":
        ref_idx = idx - lookback
        return ref_idx if ref_idx >= 0 else None
    cur_date = dates[idx]
    if window_mode == "calendar_days":
        target_date = cur_date - pd.Timedelta(days=lookback)
    else:
        target_date = cur_date - pd.DateOffset(months=lookback)
    pos = int(dates.searchsorted(target_date, side="right")) - 1
    return pos if pos >= 0 else None


def run_rotation_backtest(
    prices: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    window_mode: Literal["trading_days", "calendar_days", "calendar_month"] = "trading_days",
    lookback: int = 20,
    min_momentum: float = MIN_MOMENTUM,
    commission_ratio: float = COMMISSION_RATIO,
    annual_cash_yield: float = 0.0,
    chinext_code: str = CHINEXT_ETF,
    nasdaq_code: str = NASDAQ_ETF,
    index_code: str = SH_INDEX,
    plugin: TripleDefensePlugin | None = None,
    ohlc_map: dict[str, pd.DataFrame] | None = None,
) -> BacktestResult:
    """运行日频收盘近似 14:50 调仓回测，支持挂载 TripleDefensePlugin。"""
    panel = prices.sort_index()
    dates = panel.index
    start_ts = pd.Timestamp(start).normalize()
    end_ts = pd.Timestamp(end).normalize()

    if plugin is not None:
        plugin.reset()

    equity = 1.0
    holding: str | None = None
    holding_exposure = 0.0
    entry_date: pd.Timestamp | None = None
    entry_price = 0.0
    entry_idx = -1
    prev_date: pd.Timestamp | None = None
    prev_prices: dict[str, float] = {}

    records: list[dict[str, object]] = []
    trades: list[TradeRecord] = []

    for idx, dt in enumerate(dates):
        if dt < start_ts or dt > end_ts:
            continue

        row = {
            chinext_code: float(panel.iat[idx, panel.columns.get_loc(chinext_code)]),
            nasdaq_code: float(panel.iat[idx, panel.columns.get_loc(nasdaq_code)]),
            index_code: float(panel.iat[idx, panel.columns.get_loc(index_code)]),
        }

        # 1. 按今日收盘价更新前一日持仓市值与现金部分利息
        if prev_date is not None:
            cal_days = max(0, (dt - prev_date).days)
            cash_growth = 1.0 + annual_cash_yield * (cal_days / 365.0) if annual_cash_yield > 0 else 1.0
            if holding is not None and holding_exposure > 0:
                etf_growth = row[holding] / prev_prices[holding]
                equity *= (1.0 - holding_exposure) * cash_growth + holding_exposure * etf_growth
            else:
                equity *= cash_growth

        # 2. 计算近一个月涨幅并生成原始目标持仓
        ref_idx = _reference_index(dates, idx, window_mode, lookback)
        if ref_idx is None:
            raw_target = None
        else:
            returns = {}
            for code in (chinext_code, nasdaq_code, index_code):
                ref_price = float(panel.iat[ref_idx, panel.columns.get_loc(code)])
                returns[code] = compute_momentum(ref_price, row[code])
            raw_target = select_target(
                returns,
                chinext_code=chinext_code,
                nasdaq_code=nasdaq_code,
                index_code=index_code,
                min_momentum=min_momentum,
            )

        # 3. 插件风控干预：三层止损 + 冷却/重置 + 亏损上限反推仓位
        target = raw_target
        stop_reason: str | None = None
        new_exposure = 1.0
        new_support: float | None = None

        if plugin is not None and plugin.config.enabled:
            should_exit, stop_reason = plugin.evaluate_holding(row[holding]) if holding is not None else (False, None)
            if should_exit:
                target = None
            else:
                target = plugin.filter_target(raw_target)

            if target is not None and target != holding:
                if ohlc_map is not None and target in ohlc_map:
                    hist = ohlc_map[target].loc[ohlc_map[target].index < dt].tail(plugin.config.support_lookback)
                    new_support = plugin.compute_support_level(
                        hist["open"].tolist(),
                        hist["close"].tolist(),
                        row[target],
                    )
                new_exposure = plugin.target_exposure(row[target], new_support)

        # 4. 执行调仓（先卖后买，双边万 0.5 佣金）
        if target != holding:
            if holding is not None and entry_date is not None:
                equity *= 1.0 - holding_exposure * commission_ratio
                gross_ret = row[holding] / entry_price - 1.0
                net_ret = (1.0 + gross_ret) * (1.0 - commission_ratio) ** 2 - 1.0
                trades.append(
                    TradeRecord(
                        code=holding,
                        entry_date=entry_date,
                        exit_date=dt,
                        entry_price=entry_price,
                        exit_price=row[holding],
                        net_return=net_ret,
                        holding_trading_days=idx - entry_idx,
                        holding_calendar_days=(dt - entry_date).days,
                    )
                )
                if plugin is not None and plugin.config.enabled:
                    plugin.on_close(stop_reason)

            if target is not None and new_exposure > 0:
                equity *= 1.0 - new_exposure * commission_ratio
                holding = target
                holding_exposure = new_exposure
                entry_date = dt
                entry_price = row[target]
                entry_idx = idx
                if plugin is not None and plugin.config.enabled:
                    plugin.on_open(target, entry_price, new_support)
            else:
                holding = None
                holding_exposure = 0.0
                entry_date = None
                entry_price = 0.0
                entry_idx = -1

        records.append({"trade_date": dt, "equity": equity, "holding": holding or "CASH"})
        prev_date = dt
        prev_prices = row

    # 回测期末若仍持仓，记入一笔期末平仓用于年度统计参考
    if holding is not None and entry_date is not None and prev_date is not None:
        end_price = prev_prices[holding]
        net_ret = (end_price / entry_price) * (1.0 - commission_ratio) - 1.0
        trades.append(
            TradeRecord(
                code=holding,
                entry_date=entry_date,
                exit_date=prev_date,
                entry_price=entry_price,
                exit_price=end_price,
                net_return=net_ret,
                holding_trading_days=max(1, len(records) - 1 - (entry_idx - dates.searchsorted(start_ts))),
                holding_calendar_days=(prev_date - entry_date).days,
            )
        )

    equity_df = pd.DataFrame(records)
    metrics = performance(equity_df[["trade_date", "equity"]]) if not equity_df.empty else {}
    annual_df = summarize_annual(equity_df, trades)
    stops = dict(plugin.stop_counts) if plugin is not None else {}
    return BacktestResult(equity=equity_df, trades=trades, metrics=metrics, annual=annual_df, stop_counts=stops)


def summarize_annual(equity_df: pd.DataFrame, trades: list[TradeRecord]) -> pd.DataFrame:
    """按自然年统计收益率、交易次数、胜率和平均持仓交易日。"""
    if equity_df.empty:
        return pd.DataFrame(columns=["year", "trades", "win_rate", "annual_return", "avg_hold_days"])

    df = equity_df.copy()
    df["year"] = pd.to_datetime(df["trade_date"]).dt.year
    rows: list[dict[str, object]] = []
    prev_end_equity = 1.0

    for year, grp in df.groupby("year", sort=True):
        end_equity = float(grp["equity"].iloc[-1])
        ann_ret = end_equity / prev_end_equity - 1.0
        prev_end_equity = end_equity

        year_trades = [t for t in trades if t.entry_date.year == int(year)]
        n_trades = len(year_trades)
        win_rate = sum(1 for t in year_trades if t.net_return > 0) / n_trades if n_trades else 0.0
        avg_days = sum(t.holding_trading_days for t in year_trades) / n_trades if n_trades else 0.0
        rows.append(
            {
                "year": int(year),
                "trades": n_trades,
                "win_rate": win_rate,
                "annual_return": ann_ret,
                "avg_hold_days": avg_days,
            }
        )
    return pd.DataFrame(rows)


def _fit_score(annual: pd.DataFrame) -> float:
    """计算与原图 2014-2025 逐年收益率的平均绝对误差（越小越贴合）。"""
    diffs = []
    for _, row in annual.iterrows():
        yr = int(row["year"])
        if yr in SCREENSHOT_BENCHMARK:
            diffs.append(abs(float(row["annual_return"]) - SCREENSHOT_BENCHMARK[yr]["ret"]))
    return sum(diffs) / len(diffs) if diffs else float("inf")


def export_web_artifacts(
    prices: pd.DataFrame,
    result_latest: BacktestResult,
    result_align: BacktestResult,
    *,
    lookback_label: str,
    out_dir: str | Path = "web/backtests/etf_rotation",
) -> Path:
    """导出供 web/app.py 只读展示的回测曲线、年度对比与摘要文件。"""
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)

    eq = result_latest.equity.copy()
    eq["trade_date"] = pd.to_datetime(eq["trade_date"])
    eq["drawdown"] = eq["equity"] / eq["equity"].cummax() - 1.0

    # 对齐三标的基准净值（均以回测首日为 1.0）
    sub_prices = prices.reindex(eq["trade_date"]).ffill()
    for col, nav_col in (
        (CHINEXT_ETF, "cyb_nav"),
        (NASDAQ_ETF, "ndx_nav"),
        (SH_INDEX, "sh_nav"),
    ):
        series = sub_prices[col].astype(float)
        first = float(series.iloc[0])
        eq[nav_col] = (series / first).to_numpy()

    eq.to_parquet(target / "equity.parquet", index=False)

    annual = result_latest.annual.copy()
    annual["ref_trades"] = annual["year"].map(lambda y: SCREENSHOT_BENCHMARK.get(int(y), {}).get("trades"))
    annual["ref_win_rate"] = annual["year"].map(lambda y: SCREENSHOT_BENCHMARK.get(int(y), {}).get("win_rate"))
    annual["ref_return"] = annual["year"].map(lambda y: SCREENSHOT_BENCHMARK.get(int(y), {}).get("ret"))
    annual["ref_avg_days"] = annual["year"].map(lambda y: SCREENSHOT_BENCHMARK.get(int(y), {}).get("avg_days"))
    annual.to_parquet(target / "annual.parquet", index=False)

    holding_counts = eq["holding"].value_counts().to_dict()
    total_days = int(len(eq))
    summary = {
        "strategy": "创业板/纳指 ETF 动量轮动（14:50 定时，空仓持现金）",
        "lookback_label": lookback_label,
        "start_date": str(eq["trade_date"].iloc[0].date()),
        "end_date": str(eq["trade_date"].iloc[-1].date()),
        "align_end_date": str(result_align.equity["trade_date"].iloc[-1].date()),
        "commission_ratio": COMMISSION_RATIO,
        "min_momentum": MIN_MOMENTUM,
        "latest_metrics": result_latest.metrics,
        "align_metrics": result_align.metrics,
        "total_trades": len(result_latest.trades),
        "holding_ratio": {
            key: round(int(val) / total_days, 4) if total_days else 0.0
            for key, val in holding_counts.items()
        },
    }
    (target / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description="验证创业板/纳指 ETF 动量轮动回测")
    parser.add_argument("--start", default="20140102", help="回测起始日 YYYYMMDD")
    parser.add_argument("--align-end", default="20251219", help="对齐截图截止日 YYYYMMDD")
    parser.add_argument("--end", default="", help="最新回测截止日 YYYYMMDD（默认今天）")
    parser.add_argument("--repo-yield", type=float, default=0.02, help="逆回购参考年化利率（用于对照）")
    parser.add_argument("--export-web", action="store_true", help="导出回测结果到 web/backtests/etf_rotation")
    args = parser.parse_args()

    start_ts = pd.Timestamp(args.start)
    align_end_ts = pd.Timestamp(args.align_end)
    end_ts = pd.Timestamp(args.end) if args.end else pd.Timestamp.today().normalize()

    provider = TushareProvider()
    prices, ohlc_map = load_rotation_data(provider, start_ts, end_ts)
    print(f"已加载三标的复权行情：{prices.index.min().date()} ~ {prices.index.max().date()}，共 {len(prices)} 个交易日\n")

    candidates: list[tuple[str, Literal["trading_days", "calendar_days", "calendar_month"], int]] = [
        ("20个交易日", "trading_days", 20),
        ("21个交易日", "trading_days", 21),
        ("22个交易日", "trading_days", 22),
        ("30个自然日", "calendar_days", 30),
        ("1个自然月", "calendar_month", 1),
    ]

    print(f"=== 一、不同「近一个月」窗口口径对照（{start_ts.date()} ~ {align_end_ts.date()}，纯现金空仓，万0.5佣金） ===")
    print(f"{'口径':<12} {'年化收益':>9} {'最大回撤':>9} {'夏普':>7} {'卡玛':>7} {'总交易次':>8} {'逐年收益MAE':>11}")
    best_label = ""
    best_spec = candidates[0]
    best_score = float("inf")
    results_align: dict[str, BacktestResult] = {}

    for label, mode, lb in candidates:
        res = run_rotation_backtest(
            prices,
            start_ts,
            align_end_ts,
            window_mode=mode,
            lookback=lb,
            annual_cash_yield=0.0,
        )
        results_align[label] = res
        mae = _fit_score(res.annual)
        if mae < best_score:
            best_score = mae
            best_label = label
            best_spec = (label, mode, lb)
        m = res.metrics
        print(
            f"{label:<12} {m['cagr']*100:>8.2f}% {m['max_drawdown']*100:>8.2f}% "
            f"{m['sharpe']:>7.2f} {m['calmar']:>7.2f} {len(res.trades):>8d} {mae*100:>10.2f}%"
        )

    print(f"\n最贴合截图的口径：{best_label}（逐年收益 MAE = {best_score*100:.2f}%）")

    # 用最贴合口径跑叠加逆回购参考对照 + 全区间至最新日期
    _, best_mode, best_lb = best_spec
    res_cash = results_align[best_label]
    res_repo = run_rotation_backtest(
        prices,
        start_ts,
        align_end_ts,
        window_mode=best_mode,
        lookback=best_lb,
        annual_cash_yield=args.repo_yield,
    )
    res_latest = run_rotation_backtest(
        prices,
        start_ts,
        end_ts,
        window_mode=best_mode,
        lookback=best_lb,
        annual_cash_yield=0.0,
    )

    print(
        f"\n=== 二、空仓纯现金 vs 叠加 {args.repo_yield*100:.1f}% 逆回购估算（{start_ts.date()} ~ {align_end_ts.date()}，{best_label}） ==="
    )
    print(
        f"纯现金空仓：年化 {res_cash.metrics['cagr']*100:.2f}% | 最大回撤 {res_cash.metrics['max_drawdown']*100:.2f}% "
        f"| 夏普 {res_cash.metrics['sharpe']:.2f} | 卡玛 {res_cash.metrics['calmar']:.2f}"
    )
    print(
        f"含逆回购估算：年化 {res_repo.metrics['cagr']*100:.2f}% | 最大回撤 {res_repo.metrics['max_drawdown']*100:.2f}% "
        f"| 夏普 {res_repo.metrics['sharpe']:.2f} | 卡玛 {res_repo.metrics['calmar']:.2f}（原图年化 27.28%）"
    )

    print(f"\n=== 三、2014~2025 逐年明细对比（{best_label}，纯现金空仓 vs 原图） ===")
    print(
        f"{'年份':<6} {'实测次数':>6} {'原图次数':>6} {'实测胜率':>8} {'原图胜率':>8} "
        f"{'实测收益':>9} {'原图收益':>9} {'实测均持':>8} {'原图均持':>8}"
    )
    for _, row in res_cash.annual.iterrows():
        yr = int(row["year"])
        ref = SCREENSHOT_BENCHMARK.get(yr)
        if ref is None:
            continue
        print(
            f"{yr:<6} {int(row['trades']):>6d} {int(ref['trades']):>6d} "
            f"{row['win_rate']*100:>7.2f}% {ref['win_rate']*100:>7.2f}% "
            f"{row['annual_return']*100:>8.2f}% {ref['ret']*100:>8.2f}% "
            f"{row['avg_hold_days']:>7.2f}d {ref['avg_days']:>7.2f}d"
        )

    latest_end = res_latest.equity["trade_date"].iloc[-1].date() if not res_latest.equity.empty else end_ts.date()
    print(f"\n=== 四、延伸至最新交易日（{start_ts.date()} ~ {latest_end}，{best_label}，纯现金空仓） ===")
    print(
        f"年化 {res_latest.metrics['cagr']*100:.2f}% | 最大回撤 {res_latest.metrics['max_drawdown']*100:.2f}% "
        f"| 夏普 {res_latest.metrics['sharpe']:.2f} | 卡玛 {res_latest.metrics['calmar']:.2f}"
    )
    extra_years = res_latest.annual[res_latest.annual["year"] >= 2025]
    for _, row in extra_years.iterrows():
        print(
            f"  {int(row['year'])}年：次数={int(row['trades'])} 胜率={row['win_rate']*100:.2f}% "
            f"收益={row['annual_return']*100:.2f}% 平均持仓={row['avg_hold_days']:.2f}交易日"
        )

    print(f"\n=== 五、「三防线风控盾（TripleDefensePlugin）」A/B 对照评估（{best_label}，纯现金空仓） ===")
    ab_configs: list[tuple[str, TripleDefensePlugin | None]] = [
        ("基准：原动量轮动（无插件）", None),
        (
            "插件A：三防线 + 信号重置（满仓风险5%）",
            TripleDefensePlugin(
                TripleDefenseConfig(
                    enabled=True,
                    max_risk_pct=0.05,
                    right_fail_pct=0.025,
                    hard_stop_pct=0.05,
                    support_lookback=best_lb,
                    reentry_mode="signal_reset",
                )
            ),
        ),
        (
            "插件B：三防线 + 5日冷却（满仓风险5%）",
            TripleDefensePlugin(
                TripleDefenseConfig(
                    enabled=True,
                    max_risk_pct=0.05,
                    right_fail_pct=0.025,
                    hard_stop_pct=0.05,
                    support_lookback=best_lb,
                    reentry_mode="cooldown",
                    cooldown_days=5,
                )
            ),
        ),
        (
            "插件C：三防线 + 亏损上限2.5%反推仓位",
            TripleDefensePlugin(
                TripleDefenseConfig(
                    enabled=True,
                    max_risk_pct=0.025,
                    right_fail_pct=0.025,
                    hard_stop_pct=0.05,
                    support_lookback=best_lb,
                    reentry_mode="signal_reset",
                )
            ),
        ),
    ]

    print(
        f"{'方案':<34} {'14-25年化':>9} {'最大回撤':>9} {'夏普':>6} {'卡玛':>6} "
        f"{'26样本外':>9} {'交易次':>6} {'L1/L2/L3止损':>14}"
    )
    for label, plug in ab_configs:
        r_full = run_rotation_backtest(
            prices,
            start_ts,
            end_ts,
            window_mode=best_mode,
            lookback=best_lb,
            plugin=plug,
            ohlc_map=ohlc_map,
        )
        r_1425 = run_rotation_backtest(
            prices,
            start_ts,
            align_end_ts,
            window_mode=best_mode,
            lookback=best_lb,
            plugin=plug,
            ohlc_map=ohlc_map,
        )
        m14 = r_1425.metrics
        y26 = r_full.annual.loc[r_full.annual["year"] == 2026, "annual_return"]
        ret_2026 = float(y26.iloc[0]) if not y26.empty else 0.0
        sc = r_1425.stop_counts
        stop_str = (
            f"{sc.get('L1_right_fail_next_day', 0)}/{sc.get('L2_support_break', 0)}/{sc.get('L3_hard_5pct', 0)}"
            if sc
            else "-"
        )
        print(
            f"{label:<34} {m14['cagr']*100:>8.2f}% {m14['max_drawdown']*100:>8.2f}% "
            f"{m14['sharpe']:>6.2f} {m14['calmar']:>6.2f} {ret_2026*100:>8.2f}% "
            f"{len(r_1425.trades):>6d} {stop_str:>14}"
        )

    if args.export_web:
        out_path = export_web_artifacts(
            prices,
            res_latest,
            res_cash,
            lookback_label=best_label,
        )
        print(f"\n已导出 Web 展示数据至：{out_path}")


if __name__ == "__main__":
    main()
