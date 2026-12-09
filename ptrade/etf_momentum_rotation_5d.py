"""创业板 ETF / 纳指 ETF / 上证指数「5日低频换仓 + 每日避险出场」PTrade 分钟级策略。

在 PTrade 客户端把本文件作为策略，频率选分钟级（1m）。
与日频轮动版（etf_momentum_rotation.py）的区别：
- 每日 14:50 仍计算三标的近 21 个交易日前复权涨幅；
- 转空仓（上证指数领涨，或三者最大涨幅 <= 0.1%）当天 14:50 立即清仓，不延迟；
- 新开仓或两只 ETF 之间互换，每隔 REBALANCE_INTERVAL（默认 5）个交易日才允许执行一次，
  大幅减少震荡市来回磨损与佣金支出。
"""

from __future__ import annotations

import math

from ptrade.etf_momentum_rotation import (
    CASH_BUFFER,
    CHINEXT_ETF,
    COMMISSION_RATIO,
    LOOKBACK_DAYS,
    LOT_SIZE,
    MIN_COMMISSION,
    MIN_MOMENTUM,
    NASDAQ_ETF,
    REBALANCE_TIME,
    SH_INDEX,
    SLIPPAGE,
    TRADABLE_ETFS,
    compute_momentum,
    plan_rotation_orders,
    round_etf_price,
    select_target,
)

REBALANCE_INTERVAL = 5


def decide_5d_target(
    day_index: int,
    desired: str | None,
    current_holding: str | None,
    last_rebalance_day: int | None,
    interval: int = REBALANCE_INTERVAL,
) -> tuple[str | None, int | None]:
    """5日低频换仓 + 每日避险出场决策。

    返回 (当日目标持仓, 更新后的 last_rebalance_day)。
    - 满 interval 个交易日（或首次触发）：允许按 desired 新开仓、互换或空仓，并更新计数。
    - 非调仓日：若 desired 为 None（触发避险），当天立即转空仓；否则维持 current_holding 不动。
    """
    if last_rebalance_day is None or (day_index - last_rebalance_day) >= interval:
        return desired, day_index
    if desired is None:
        return None, last_rebalance_day
    return current_holding, last_rebalance_day


def initialize(context):
    g.chinext_etf = CHINEXT_ETF
    g.nasdaq_etf = NASDAQ_ETF
    g.sh_index = SH_INDEX
    g.tradable = (g.chinext_etf, g.nasdaq_etf)
    g.lookback_days = LOOKBACK_DAYS
    g.min_momentum = MIN_MOMENTUM
    g.rebalance_interval = REBALANCE_INTERVAL
    g.day_index = 0
    g.last_rebalance_day = None
    g.last_order_day = ""

    set_benchmark(g.sh_index)
    set_universe([g.chinext_etf, g.nasdaq_etf, g.sh_index])
    set_commission(commission_ratio=COMMISSION_RATIO, min_commission=MIN_COMMISSION, type="ETF")
    set_slippage(slippage=SLIPPAGE)
    run_daily(context, rebalance_at_1450, time=REBALANCE_TIME)


def handle_data(context, data):
    """分钟级策略由 run_daily 在 14:50 定时触发，盘中其余分钟不操作。"""
    return


def after_trading_end(context, data):
    log.info(
        "收盘权益=%.2f 可用现金=%.2f"
        % (float(context.portfolio.portfolio_value), float(context.portfolio.cash))
    )


def rebalance_at_1450(context):
    today = context.blotter.current_dt
    day_key = today.strftime("%Y%m%d")
    if g.last_order_day == day_key:
        return

    g.day_index += 1
    codes = (g.chinext_etf, g.nasdaq_etf, g.sh_index)
    prices = {}
    returns = {}
    for code in codes:
        current_price = _latest_price(code)
        ref_close = _reference_close(code, g.lookback_days)
        if current_price is not None:
            prices[code] = current_price
        returns[code] = compute_momentum(ref_close, current_price)

    desired = select_target(
        returns,
        chinext_code=g.chinext_etf,
        nasdaq_code=g.nasdaq_etf,
        index_code=g.sh_index,
        min_momentum=g.min_momentum,
    )

    positions = {
        code: int(getattr(pos, "amount", 0) or 0)
        for code, pos in context.portfolio.positions.items()
    }
    held_etfs = [code for code in g.tradable if positions.get(code, 0) > 0]
    current_holding = held_etfs[0] if held_etfs else None

    target, g.last_rebalance_day = decide_5d_target(
        day_index=g.day_index,
        desired=desired,
        current_holding=current_holding,
        last_rebalance_day=g.last_rebalance_day,
        interval=g.rebalance_interval,
    )

    log.info(
        "%s(第%s日) 14:50 创=%s 纳=%s 上证=%s | 原始=%s -> 执行=%s (上次调仓日=%s)"
        % (
            day_key,
            g.day_index,
            _fmt_pct(returns.get(g.chinext_etf)),
            _fmt_pct(returns.get(g.nasdaq_etf)),
            _fmt_pct(returns.get(g.sh_index)),
            desired or "CASH",
            target or "CASH",
            g.last_rebalance_day,
        )
    )

    tradable_prices = {code: prices[code] for code in g.tradable if code in prices}
    limits = check_limit(list(tradable_prices)) if tradable_prices else {}

    orders = plan_rotation_orders(
        target_code=target,
        positions=positions,
        prices=tradable_prices,
        cash=float(context.portfolio.cash),
        limit_state=limits,
        commission_ratio=COMMISSION_RATIO,
        min_commission=MIN_COMMISSION,
        tradable_codes=g.tradable,
    )

    for code, target_shares in orders:
        price = tradable_prices.get(code)
        if price is None or price <= 0:
            continue
        order_target(code, int(target_shares), limit_price=round_etf_price(price))
        log.info("委托 %s 目标份数=%s 限价=%.3f" % (code, target_shares, round_etf_price(price)))

    g.last_order_day = day_key


def _latest_price(code: str) -> float | None:
    try:
        snap = get_snapshot(code)
        if isinstance(snap, dict):
            item = snap.get(code, snap)
            if isinstance(item, dict):
                for key in ("last_px", "close_px", "close"):
                    val = item.get(key)
                    if val is not None and float(val) > 0:
                        return float(val)
    except Exception:
        pass

    for freq in ("1m", "1d"):
        try:
            hist = get_history(1, freq, "close", code, fq="pre", include=True)
            if hist is not None and len(hist) > 0:
                val = float(hist["close"].iloc[-1])
                if math.isfinite(val) and val > 0:
                    return val
        except Exception:
            continue
    return None


def _reference_close(code: str, lookback_days: int) -> float | None:
    try:
        hist = get_history(lookback_days, "1d", "close", code, fq="pre", include=False)
        if hist is None or len(hist) < lookback_days:
            return None
        val = float(hist["close"].iloc[0])
        return val if math.isfinite(val) and val > 0 else None
    except Exception:
        return None


def _fmt_pct(value: float | None) -> str:
    if value is None or not math.isfinite(value):
        return "N/A"
    return "%.2f%%" % (value * 100.0)
