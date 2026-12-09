"""创业板 ETF / 纳指 ETF / 上证指数三标的动量轮动的 PTrade 分钟级策略。

在 PTrade 客户端把本文件作为策略，频率选分钟级（1m）。
每日 14:50 定时比较三个标的近一个月前复权涨幅：
- 创业板 ETF（159915.SZ）涨幅最大且 > 0.1%：满仓创业板 ETF
- 纳指 ETF（默认 513100.SS，可按实盘溢价率替换）涨幅最大且 > 0.1%：满仓纳指 ETF
- 其他情况（上证指数最大，或三者最大涨幅 <= 0.1%）：清仓持有现金

上海代码在 PTrade 中使用 .SS 后缀（研究侧使用 .SH）。ETF 交易免印花税，
最小报价变动单位为 0.001 元，默认按万 0.5 佣金、100 份整手下单。
"""

from __future__ import annotations

import math

CHINEXT_ETF = "159915.SZ"
NASDAQ_ETF = "513100.SS"
SH_INDEX = "000001.SS"
TRADABLE_ETFS = (CHINEXT_ETF, NASDAQ_ETF)

LOOKBACK_DAYS = 21
MIN_MOMENTUM = 0.001
REBALANCE_TIME = "14:50"
COMMISSION_RATIO = 0.00005
MIN_COMMISSION = 0.2
SLIPPAGE = 0.0005
LOT_SIZE = 100
CASH_BUFFER = 0.001


def to_ptrade(code: str) -> str:
    """研究侧代码转 PTrade 代码（.SH -> .SS）。"""
    text = str(code).strip().upper()
    if text.endswith(".SH"):
        return text[:-3] + ".SS"
    return text


def to_research(code: str) -> str:
    """PTrade 代码转研究侧代码（.SS -> .SH）。"""
    text = str(code).strip().upper()
    if text.endswith(".SS"):
        return text[:-3] + ".SH"
    return text


def round_etf_price(price: float) -> float:
    """ETF 限价保留三位小数，避免柜台因最小变动价位拒单。"""
    return round(float(price) + 1e-9, 3)


def compute_momentum(ref_close: float | None, current_price: float | None) -> float | None:
    """计算近一个月涨幅：(当前价 / 基准收盘价) - 1。"""
    if ref_close is None or current_price is None:
        return None
    ref = float(ref_close)
    cur = float(current_price)
    if not (math.isfinite(ref) and math.isfinite(cur)) or ref <= 0 or cur <= 0:
        return None
    return cur / ref - 1.0


def select_target(
    returns: dict[str, float | None],
    chinext_code: str = CHINEXT_ETF,
    nasdaq_code: str = NASDAQ_ETF,
    index_code: str = SH_INDEX,
    min_momentum: float = MIN_MOMENTUM,
) -> str | None:
    """根据三标的近一个月涨幅选择目标持仓，其余情况返回 None（空仓持现金）。"""
    cyb = returns.get(chinext_code)
    ndx = returns.get(nasdaq_code)
    sh = returns.get(index_code)
    if cyb is None or ndx is None or sh is None:
        return None
    if not (math.isfinite(cyb) and math.isfinite(ndx) and math.isfinite(sh)):
        return None
    best = max(cyb, ndx, sh)
    if best <= min_momentum:
        return None
    if cyb > ndx and cyb > sh:
        return chinext_code
    if ndx > cyb and ndx > sh:
        return nasdaq_code
    return None


def etf_lot_shares(
    cash: float,
    price: float,
    commission_ratio: float = COMMISSION_RATIO,
    min_commission: float = MIN_COMMISSION,
    lot_size: int = LOT_SIZE,
    cash_buffer: float = CASH_BUFFER,
) -> int:
    """在预留佣金与滑点缓冲后，计算可买的最大整手 ETF 份数。"""
    if price <= 0 or cash <= 0 or lot_size <= 0:
        return 0
    usable = max(0.0, float(cash) * (1.0 - cash_buffer) - float(min_commission))
    effective_price = float(price) * (1.0 + float(commission_ratio))
    if usable <= 0 or effective_price <= 0:
        return 0
    return int(usable / effective_price // lot_size) * lot_size


def plan_rotation_orders(
    target_code: str | None,
    positions: dict[str, int],
    prices: dict[str, float],
    cash: float,
    limit_state: dict[str, int] | None = None,
    commission_ratio: float = COMMISSION_RATIO,
    min_commission: float = MIN_COMMISSION,
    tradable_codes: tuple[str, ...] = TRADABLE_ETFS,
) -> list[tuple[str, int]]:
    """生成先卖后买的轮动调仓计划，返回 [(代码, 目标份数), ...]。

    - 若目标 ETF 已持有且无其他 ETF 持仓，不重复调仓。
    - 涨停（1/2）不买，跌停（-1/-2）不卖。
    """
    limits = limit_state or {}
    held = {code: int(amount) for code, amount in positions.items() if int(amount) > 0 and code in tradable_codes}

    orders: list[tuple[str, int]] = []
    projected_cash = float(cash)

    # 先卖出非目标 ETF，释放资金
    for code in sorted(held):
        if code == target_code:
            continue
        if limits.get(code, 0) in (-1, -2):
            continue
        price = float(prices.get(code, 0.0) or 0.0)
        if price > 0:
            gross = held[code] * price
            fee = max(gross * commission_ratio, min_commission)
            projected_cash += max(0.0, gross - fee)
        orders.append((code, 0))

    if target_code is None or target_code not in tradable_codes:
        return orders

    current_shares = held.get(target_code, 0)
    if current_shares > 0:
        return orders

    if limits.get(target_code, 0) in (1, 2):
        return orders

    target_price = float(prices.get(target_code, 0.0) or 0.0)
    target_shares = etf_lot_shares(
        projected_cash,
        target_price,
        commission_ratio=commission_ratio,
        min_commission=min_commission,
    )
    if target_shares > 0:
        orders.append((target_code, target_shares))
    return orders


def initialize(context):
    g.chinext_etf = CHINEXT_ETF
    g.nasdaq_etf = NASDAQ_ETF
    g.sh_index = SH_INDEX
    g.tradable = (g.chinext_etf, g.nasdaq_etf)
    g.lookback_days = LOOKBACK_DAYS
    g.min_momentum = MIN_MOMENTUM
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

    codes = (g.chinext_etf, g.nasdaq_etf, g.sh_index)
    prices = {}
    returns = {}
    for code in codes:
        current_price = _latest_price(code)
        ref_close = _reference_close(code, g.lookback_days)
        if current_price is not None:
            prices[code] = current_price
        returns[code] = compute_momentum(ref_close, current_price)

    target = select_target(
        returns,
        chinext_code=g.chinext_etf,
        nasdaq_code=g.nasdaq_etf,
        index_code=g.sh_index,
        min_momentum=g.min_momentum,
    )
    log.info(
        "%s 14:50 近%s日涨幅: 创=%s 纳=%s 上证=%s -> 目标=%s"
        % (
            day_key,
            g.lookback_days,
            _fmt_pct(returns.get(g.chinext_etf)),
            _fmt_pct(returns.get(g.nasdaq_etf)),
            _fmt_pct(returns.get(g.sh_index)),
            target or "CASH",
        )
    )

    positions = {
        code: int(getattr(pos, "amount", 0) or 0)
        for code, pos in context.portfolio.positions.items()
    }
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

    # 先卖后买：若实盘换仓需要等待卖单成交释放资金，可将卖出与买入拆成 14:50 与 14:51 两个定时任务。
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
