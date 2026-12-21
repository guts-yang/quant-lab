"""PulseN 交易统计分析模块：胜率、盈亏比、期望值、最大回撤、执行率与多维分组统计。"""

from __future__ import annotations

import pandas as pd

from pulseN.models import AnalyticsSummary, TradeExecution


def _summarize_group(df: pd.DataFrame) -> dict[str, float | int]:
    total = len(df)
    if total == 0:
        return {
            "交易笔数": 0,
            "胜率": 0.0,
            "盈亏比": 0.0,
            "期望值": 0.0,
            "总盈亏": 0.0,
            "平均持仓天数": 0.0,
        }
    wins = df.loc[df["pnl"] > 0, "pnl"]
    losses = df.loc[df["pnl"] < 0, "pnl"]
    win_rate = len(wins) / total
    avg_win = float(wins.mean()) if not wins.empty else 0.0
    avg_loss = abs(float(losses.mean())) if not losses.empty else 0.0
    pl_ratio = (avg_win / avg_loss) if avg_loss > 0 else (avg_win if avg_win > 0 else 0.0)
    expectancy = win_rate * avg_win - (1.0 - win_rate) * avg_loss
    return {
        "交易笔数": total,
        "胜率": round(win_rate, 4),
        "盈亏比": round(pl_ratio, 2),
        "期望值": round(expectancy, 2),
        "总盈亏": round(float(df["pnl"].sum()), 2),
        "平均持仓天数": round(float(df["holding_days"].mean()), 2),
    }


def compute_analytics(
    executions: list[TradeExecution],
    *,
    initial_equity: float = 100000.0,
) -> AnalyticsSummary:
    """计算交易核心统计指标、净值/回撤曲线与多维分组统计表。"""
    closed = [e for e in executions if e.pnl is not None]
    if not closed:
        empty_curve = pd.DataFrame(columns=["trade_time", "pnl", "equity", "drawdown"])
        return AnalyticsSummary(
            total_trades=0,
            win_rate=0.0,
            profit_loss_ratio=0.0,
            expectancy=0.0,
            avg_win=0.0,
            avg_loss=0.0,
            max_drawdown=0.0,
            avg_holding_days=0.0,
            stop_execution_rate=0.0,
            plan_adherence_rate=0.0,
            total_pnl=0.0,
            equity_curve=empty_curve,
            grouped_stats={},
        )

    df = pd.DataFrame(
        [
            {
                "trade_time": e.trade_time,
                "symbol": e.symbol,
                "pnl": float(e.pnl or 0.0),
                "holding_days": float(e.holding_days),
                "strategy_tag": e.strategy_tag or "未分类",
                "market_regime": e.market_regime or "未知",
                "sector": e.sector or "未分类",
                "stop_loss_type": e.stop_loss_type or "未指定",
                "session_tag": e.session_tag or "未指定",
                "followed_plan": bool(e.followed_plan),
                "stop_executed": e.stop_executed,
            }
            for e in closed
        ]
    ).sort_values("trade_time").reset_index(drop=True)

    total_trades = len(df)
    wins = df.loc[df["pnl"] > 0, "pnl"]
    losses = df.loc[df["pnl"] < 0, "pnl"]

    win_rate = len(wins) / total_trades
    avg_win = float(wins.mean()) if not wins.empty else 0.0
    avg_loss = abs(float(losses.mean())) if not losses.empty else 0.0
    pl_ratio = (avg_win / avg_loss) if avg_loss > 0 else (avg_win if avg_win > 0 else 0.0)
    expectancy = win_rate * avg_win - (1.0 - win_rate) * avg_loss
    avg_holding = float(df["holding_days"].mean())
    plan_adherence = float(df["followed_plan"].mean())

    stop_applicable = df.loc[df["stop_executed"].notna(), "stop_executed"]
    stop_exec_rate = float(stop_applicable.astype(bool).mean()) if not stop_applicable.empty else 1.0

    equity_series = initial_equity + df["pnl"].cumsum()
    running_peak = equity_series.cummax().clip(lower=initial_equity)
    drawdown_series = (equity_series - running_peak) / running_peak
    max_drawdown = abs(float(drawdown_series.min())) if not drawdown_series.empty else 0.0

    equity_curve = pd.DataFrame(
        {
            "trade_time": df["trade_time"],
            "pnl": df["pnl"],
            "equity": equity_series.round(2),
            "drawdown": drawdown_series.round(4),
        }
    )

    group_columns = {
        "按战法": "strategy_tag",
        "按市场环境": "market_regime",
        "按板块": "sector",
        "按止损类型": "stop_loss_type",
        "按交易时段": "session_tag",
    }
    grouped_stats: dict[str, pd.DataFrame] = {}
    for label, col in group_columns.items():
        rows = []
        for grp_name, grp_df in df.groupby(col, sort=True):
            rows.append({"分组": str(grp_name), **_summarize_group(grp_df)})
        grouped_stats[label] = pd.DataFrame(rows)

    return AnalyticsSummary(
        total_trades=total_trades,
        win_rate=round(win_rate, 4),
        profit_loss_ratio=round(pl_ratio, 2),
        expectancy=round(expectancy, 2),
        avg_win=round(avg_win, 2),
        avg_loss=round(avg_loss, 2),
        max_drawdown=round(max_drawdown, 4),
        avg_holding_days=round(avg_holding, 2),
        stop_execution_rate=round(stop_exec_rate, 4),
        plan_adherence_rate=round(plan_adherence, 4),
        total_pnl=round(float(df["pnl"].sum()), 2),
        equity_curve=equity_curve,
        grouped_stats=grouped_stats,
    )
