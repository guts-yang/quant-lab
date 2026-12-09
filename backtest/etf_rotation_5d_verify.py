"""「5日低频换仓 + 每日避险出场」ETF 动量轮动策略的维护与回测验证脚本。

直接读取 config/account.yaml（或通过 --account 指定其他券商配置）中的本金与 ETF 佣金，
复用 ptrade/etf_momentum_rotation_5d.py 的纯决策函数进行回测，并与日频版对照。
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass

import pandas as pd

from backtest.etf_rotation_verify import load_rotation_prices
from core.account import DEFAULT_ACCOUNT_PATH, FeeSchedule, load_account, order_cost
from core.metrics import performance
from core.tushare_provider import TushareProvider
from ptrade.etf_momentum_rotation import (
    CHINEXT_ETF,
    LOOKBACK_DAYS,
    MIN_MOMENTUM,
    NASDAQ_ETF,
    SH_INDEX,
    compute_momentum,
    select_target,
)
from ptrade.etf_momentum_rotation_5d import REBALANCE_INTERVAL, decide_5d_target


@dataclass(frozen=True)
class Rotation5dResult:
    equity: pd.DataFrame
    metrics: dict[str, float]
    orders: int
    total_fees: float
    final_capital: float


def run_5d_backtest(
    prices: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    capital: float,
    schedule: FeeSchedule,
    lookback_days: int = LOOKBACK_DAYS,
    interval: int = REBALANCE_INTERVAL,
    min_momentum: float = MIN_MOMENTUM,
    chinext_code: str = CHINEXT_ETF,
    nasdaq_code: str = NASDAQ_ETF,
    index_code: str = SH_INDEX,
) -> Rotation5dResult:
    """按实际账户资金与费用模型运行 5 日低频轮动回测。"""
    panel = prices.sort_index()
    dates = panel.index
    start_ts = pd.Timestamp(start).normalize()
    end_ts = pd.Timestamp(end).normalize()

    equity = float(capital)
    holding: str | None = None
    prev_px: dict[str, float] | None = None
    last_rebalance_day: int | None = None
    orders = 0
    total_fees = 0.0
    records: list[dict[str, object]] = []

    for idx, dt in enumerate(dates):
        if dt < start_ts or dt > end_ts:
            continue

        row = {
            chinext_code: float(panel.iat[idx, panel.columns.get_loc(chinext_code)]),
            nasdaq_code: float(panel.iat[idx, panel.columns.get_loc(nasdaq_code)]),
            index_code: float(panel.iat[idx, panel.columns.get_loc(index_code)]),
        }

        if holding is not None and prev_px is not None:
            equity *= row[holding] / prev_px[holding]

        ref_idx = idx - lookback_days
        if ref_idx < 0:
            desired = None
        else:
            returns = {
                code: compute_momentum(float(panel.iat[ref_idx, panel.columns.get_loc(code)]), row[code])
                for code in (chinext_code, nasdaq_code, index_code)
            }
            desired = select_target(
                returns,
                chinext_code=chinext_code,
                nasdaq_code=nasdaq_code,
                index_code=index_code,
                min_momentum=min_momentum,
            )

        target, last_rebalance_day = decide_5d_target(
            day_index=idx,
            desired=desired,
            current_holding=holding,
            last_rebalance_day=last_rebalance_day,
            interval=interval,
        )

        if target != holding:
            if holding is not None:
                fee = order_cost(equity, schedule, "sell")
                equity = max(0.0, equity - fee)
                total_fees += fee
                orders += 1
            if target is not None:
                fee = order_cost(equity, schedule, "buy")
                equity = max(0.0, equity - fee)
                total_fees += fee
                orders += 1
            holding = target

        records.append({"trade_date": dt, "equity": equity, "holding": holding or "CASH"})
        prev_px = row

    eq_df = pd.DataFrame(records)
    metrics = performance(eq_df[["trade_date", "equity"]]) if not eq_df.empty else {}
    return Rotation5dResult(
        equity=eq_df,
        metrics=metrics,
        orders=orders,
        total_fees=total_fees,
        final_capital=equity,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="5日低频换仓 + 每日避险出场 ETF 轮动回测维护脚本")
    parser.add_argument("--account", default=str(DEFAULT_ACCOUNT_PATH), help="账户费用 YAML 路径")
    parser.add_argument("--start", default="20140102", help="回测起始日 YYYYMMDD")
    parser.add_argument("--end", default="", help="回测截止日 YYYYMMDD（默认今天）")
    parser.add_argument("--interval", type=int, default=REBALANCE_INTERVAL, help="允许开仓/互换的交易日间隔")
    args = parser.parse_args()

    account = load_account(args.account)
    etf_fee = account.schedule("etf")
    start_ts = pd.Timestamp(args.start)
    end_ts = pd.Timestamp(args.end) if args.end else pd.Timestamp.today().normalize()

    prices = load_rotation_prices(TushareProvider(), start_ts, end_ts)
    res_5d = run_5d_backtest(
        prices,
        start_ts,
        end_ts,
        capital=account.capital,
        schedule=etf_fee,
        interval=args.interval,
    )
    res_1d = run_5d_backtest(
        prices,
        start_ts,
        end_ts,
        capital=account.capital,
        schedule=etf_fee,
        interval=1,
    )

    print(
        f"账户：{account.broker} | 本金：{account.capital:.0f} {account.currency} | "
        f"ETF 实际费率：{etf_fee.commission.applied_rate * 100:.4f}%（最低 {etf_fee.commission.minimum:g} 元）"
    )
    print(f"回测区间：{start_ts.date()} ~ {res_5d.equity['trade_date'].iloc[-1].date()}\n")
    print(f"{'规则':<28} {'年化收益':>9} {'最大回撤':>9} {'夏普':>7} {'委托笔数':>8} {'累计佣金':>10} {'期末资金':>11}")
    for label, res in (
        ("日频换仓（对照）", res_1d),
        (f"{args.interval}日低频换仓+每日避险", res_5d),
    ):
        m = res.metrics
        print(
            f"{label:<28} {m['cagr']*100:>8.2f}% {m['max_drawdown']*100:>8.2f}% "
            f"{m['sharpe']:>7.2f} {res.orders:>8d} {res.total_fees:>10.0f} {res.final_capital:>11.0f}"
        )


if __name__ == "__main__":
    main()
