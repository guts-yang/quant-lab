"""ETF 动量轮动四大降回撤插件横向 A/B 回测对比脚本。

支持单独挂载或组合挂载：
1. VolTargetPlugin（波动率目标仓位）
2. TrailingStopPlugin（高点回撤移动止盈）
3. SafeHavenPlugin（黄金/国债避险资产轮动）
4. SmoothTrendPlugin（斜率×R² / 多周期动量共振）
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from backtest.etf_rotation_verify import build_adjusted_series
from core.metrics import performance
from core.tushare_provider import TushareProvider
from ptrade.etf_momentum_rotation import (
    CHINEXT_ETF,
    COMMISSION_RATIO,
    LOOKBACK_DAYS,
    MIN_MOMENTUM,
    NASDAQ_ETF,
    SH_INDEX,
    compute_momentum,
    select_target,
    to_research,
)
from ptrade.plugins import (
    BOND_ETF,
    GOLD_ETF,
    SafeHavenConfig,
    SafeHavenPlugin,
    SmoothTrendConfig,
    SmoothTrendPlugin,
    TrailingStopConfig,
    TrailingStopPlugin,
    VolTargetConfig,
    VolTargetPlugin,
)


@dataclass(frozen=True)
class PluginRunResult:
    equity: pd.DataFrame
    metrics: dict[str, float]
    trades: int
    ret_2026: float
    crash_2024_oct: float


def load_extended_prices(
    provider: TushareProvider,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.DataFrame:
    """加载创业板、纳指、上证指数、黄金 ETF、5 年期国债 ETF 的对齐复权收盘价。"""
    fetch_start = pd.Timestamp(start).normalize() - pd.Timedelta(days=60)
    fetch_end = pd.Timestamp(end).normalize()

    series_map: dict[str, pd.Series] = {}
    for code in (CHINEXT_ETF, NASDAQ_ETF, GOLD_ETF, BOND_ETF):
        daily = provider.get_fund_daily(to_research(code), fetch_start, fetch_end)
        adj = provider.get_fund_adj(to_research(code), fetch_start, fetch_end)
        series_map[code] = build_adjusted_series(daily, adj)

    sh_daily = provider.get_index_daily(to_research(SH_INDEX), fetch_start, fetch_end)
    sh_df = sh_daily[["trade_date", "close"]].copy()
    sh_df["trade_date"] = pd.to_datetime(sh_df["trade_date"])
    series_map[SH_INDEX] = (
        sh_df.dropna(subset=["trade_date", "close"])
        .drop_duplicates("trade_date")
        .set_index("trade_date")["close"]
        .astype(float)
        .sort_index()
    )

    return pd.concat(series_map, axis=1, sort=True).dropna().sort_index()


def run_with_plugins(
    prices: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    lookback: int = LOOKBACK_DAYS,
    min_momentum: float = MIN_MOMENTUM,
    commission_ratio: float = COMMISSION_RATIO,
    smooth_trend: SmoothTrendPlugin | None = None,
    safe_haven: SafeHavenPlugin | None = None,
    trailing_stop: TrailingStopPlugin | None = None,
    vol_target: VolTargetPlugin | None = None,
) -> PluginRunResult:
    panel = prices.sort_index()
    dates = panel.index
    start_ts = pd.Timestamp(start).normalize()
    end_ts = pd.Timestamp(end).normalize()
    col_idx = {col: panel.columns.get_loc(col) for col in panel.columns}

    if trailing_stop is not None:
        trailing_stop.reset()

    equity = 1.0
    holding: str | None = None
    exposure = 0.0
    prev_prices: dict[str, float] = {}
    trades = 0
    records: list[dict[str, object]] = []

    for idx, dt in enumerate(dates):
        if dt < start_ts or dt > end_ts:
            continue

        row = {col: float(panel.iat[idx, c_i]) for col, c_i in col_idx.items()}

        # 1. 更新当日权益
        if prev_prices and holding is not None and exposure > 0:
            etf_growth = row[holding] / prev_prices[holding]
            equity *= (1.0 - exposure) + exposure * etf_growth

        # 2. 计算原 21 日涨幅
        ref_idx = idx - lookback
        returns: dict[str, float | None] = {}
        if ref_idx >= 0:
            for col in col_idx:
                ref_p = float(panel.iat[ref_idx, col_idx[col]])
                returns[col] = compute_momentum(ref_p, row[col])
            raw_target = select_target(
                returns,
                chinext_code=CHINEXT_ETF,
                nasdaq_code=NASDAQ_ETF,
                index_code=SH_INDEX,
                min_momentum=min_momentum,
            )
        else:
            raw_target = None

        target = raw_target

        # 3. 插件 4：平滑趋势过滤（斜率×R² 或多周期共振）
        if smooth_trend is not None and smooth_trend.config.enabled:
            win_len = max(smooth_trend.config.lookback, smooth_trend.config.short_lookback + 1)
            win_start = max(0, idx - win_len + 1)
            windows = {
                code: panel.iloc[win_start : idx + 1, col_idx[code]].tolist()
                for code in (CHINEXT_ETF, NASDAQ_ETF, SH_INDEX)
            }
            target = smooth_trend.select_target(
                windows,
                raw_target,
                chinext_code=CHINEXT_ETF,
                nasdaq_code=NASDAQ_ETF,
                index_code=SH_INDEX,
            )

        # 4. 插件 2：高点回撤移动止盈（仅作用于当前持仓）
        stopped_today = False
        if trailing_stop is not None and trailing_stop.config.enabled:
            if holding is not None and trailing_stop.evaluate_holding(row[holding]):
                target = None
                stopped_today = True
            else:
                target = trailing_stop.filter_target(target)

        # 5. 插件 3：避险资产轮动（在空仓时替代现金，或全池竞争）
        if safe_haven is not None and safe_haven.config.enabled:
            target = safe_haven.resolve_target(target, returns)

        # 6. 插件 1：波动率目标仓位
        if target is None:
            new_exposure = 0.0
        elif vol_target is not None and vol_target.config.enabled:
            vol_win = vol_target.config.vol_window + 1
            win_start = max(0, idx - vol_win + 1)
            close_hist = panel.iloc[win_start : idx + 1, col_idx[target]].tolist()
            cur_exp = exposure if target == holding else None
            new_exposure = vol_target.target_exposure(close_hist, current_exposure=cur_exp)
        else:
            new_exposure = 1.0

        # 7. 执行调仓与佣金扣减
        if target != holding:
            if holding is not None and exposure > 0:
                equity *= 1.0 - exposure * commission_ratio
                if trailing_stop is not None and trailing_stop.config.enabled:
                    trailing_stop.on_close(stopped=stopped_today)
            if target is not None and new_exposure > 0:
                equity *= 1.0 - new_exposure * commission_ratio
                trades += 1
                if trailing_stop is not None and trailing_stop.config.enabled:
                    trailing_stop.on_open(target, row[target])
            holding = target
            exposure = new_exposure
        elif holding is not None and abs(new_exposure - exposure) > 1e-9:
            equity *= 1.0 - abs(new_exposure - exposure) * commission_ratio
            exposure = new_exposure

        records.append({"trade_date": dt, "equity": equity, "holding": holding or "CASH", "exposure": exposure})
        prev_prices = row

    eq_df = pd.DataFrame(records)
    metrics = performance(eq_df[["trade_date", "equity"]]) if not eq_df.empty else {}

    # 计算 2026 年收益
    eq_df["year"] = pd.to_datetime(eq_df["trade_date"]).dt.year
    y25 = eq_df.loc[eq_df["year"] == 2025, "equity"]
    y26 = eq_df.loc[eq_df["year"] == 2026, "equity"]
    ret_2026 = float(y26.iloc[-1] / y25.iloc[-1] - 1.0) if (not y25.empty and not y26.empty) else 0.0

    # 计算 2024-10-08 ~ 2024-10-17 急杀区间回撤
    oct_sub = eq_df[(eq_df["trade_date"] >= "2024-10-08") & (eq_df["trade_date"] <= "2024-10-17")]
    crash_oct = float(oct_sub["equity"].min() / oct_sub["equity"].iloc[0] - 1.0) if len(oct_sub) >= 2 else 0.0

    return PluginRunResult(
        equity=eq_df,
        metrics=metrics,
        trades=trades,
        ret_2026=ret_2026,
        crash_2024_oct=crash_oct,
    )


def main() -> None:
    provider = TushareProvider()
    start_ts = pd.Timestamp("20140102")
    align_end = pd.Timestamp("20251219")
    full_end = pd.Timestamp("20261211")
    prices = load_extended_prices(provider, start_ts, full_end)
    print(f"已加载 5 标的复权行情：{prices.index.min().date()} ~ {prices.index.max().date()}，共 {len(prices)} 个交易日\n")

    scenarios: list[tuple[str, dict[str, object]]] = [
        ("基准：原 21 日动量轮动（无插件）", {}),
        ("插件1A：波动率目标仓位（target_vol=22%）", {"vol_target": VolTargetPlugin(VolTargetConfig(target_vol=0.22))}),
        ("插件1B：波动率目标仓位（target_vol=18%）", {"vol_target": VolTargetPlugin(VolTargetConfig(target_vol=0.18))}),
        ("插件2A：高点回撤移动止盈（-8% 信号重置）", {"trailing_stop": TrailingStopPlugin(TrailingStopConfig(drawdown_pct=0.08))}),
        ("插件2B：高点回撤移动止盈（-10% 信号重置）", {"trailing_stop": TrailingStopPlugin(TrailingStopConfig(drawdown_pct=0.10))}),
        ("插件3A：避险资产轮动（空仓切黄金/国债）", {"safe_haven": SafeHavenPlugin(SafeHavenConfig(mode="fallback"))}),
        ("插件3B：避险资产轮动（4标的同池竞争）", {"safe_haven": SafeHavenPlugin(SafeHavenConfig(mode="pool"))}),
        ("插件4A：平滑趋势过滤（斜率×R²）", {"smooth_trend": SmoothTrendPlugin(SmoothTrendConfig(mode="slope_r2"))}),
        ("插件4B：平滑趋势过滤（10日+21日共振）", {"smooth_trend": SmoothTrendPlugin(SmoothTrendConfig(mode="multi_horizon"))}),
        (
            "组合参考：避险空仓替代 + 波动率目标22%",
            {
                "safe_haven": SafeHavenPlugin(SafeHavenConfig(mode="fallback")),
                "vol_target": VolTargetPlugin(VolTargetConfig(target_vol=0.22)),
            },
        ),
        (
            "组合参考：避险4池竞争 + 波动率目标22%",
            {
                "safe_haven": SafeHavenPlugin(SafeHavenConfig(mode="pool")),
                "vol_target": VolTargetPlugin(VolTargetConfig(target_vol=0.22)),
            },
        ),
    ]

    print("=== 四大插件 2014~2026 横向回测对比（万0.5佣金） ===")
    print(
        f"{'方案':<38} {'14-26年化':>9} {'最大回撤':>9} {'夏普':>6} {'卡玛':>6} "
        f"{'26样本外':>9} {'24年10月急杀':>11} {'开仓次':>6}"
    )
    for name, kwargs in scenarios:
        res = run_with_plugins(prices, start_ts, full_end, **kwargs)
        m = res.metrics
        print(
            f"{name:<38} {m['cagr']*100:>8.2f}% {m['max_drawdown']*100:>8.2f}% "
            f"{m['sharpe']:>6.2f} {m['calmar']:>6.2f} {res.ret_2026*100:>8.2f}% "
            f"{res.crash_2024_oct*100:>10.2f}% {res.trades:>6d}"
        )

    print("\n=== 同期 2014-01-02 ~ 2025-12-19 区间指标 ===")
    print(f"{'方案':<38} {'14-25年化':>9} {'最大回撤':>9} {'夏普':>6} {'卡玛':>6}")
    for name, kwargs in scenarios:
        res = run_with_plugins(prices, start_ts, align_end, **kwargs)
        m = res.metrics
        print(
            f"{name:<38} {m['cagr']*100:>8.2f}% {m['max_drawdown']*100:>8.2f}% "
            f"{m['sharpe']:>6.2f} {m['calmar']:>6.2f}"
        )


if __name__ == "__main__":
    main()
