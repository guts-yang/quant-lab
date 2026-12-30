"""缠论分型确认滞后和买卖点锁定。不访问网络。"""

import pandas as pd

from chan import analyze_bars
from strategy.chan import confirmed_events, locked_signals, same_events, to_chan_bars


def test_second_buy_defends_its_low_and_waits_for_a_later_bi():
    point = {"type": 2, "dt": "2024-01-05", "price": 9.5, "b1_price": 9.0, "basis": "回调"}
    day = pd.Timestamp("2024-01-05")
    assert locked_signals([point], set(), side="buy") == []
    ready = locked_signals([point], {day}, side="buy")
    assert ready[0]["kind"] == "buy2"
    assert ready[0]["defend_price"] == 9.5
    assert ready[0]["tradable"] is True
    ignored = locked_signals([{"type": 1, "dt": "2024-01-05", "price": 8.0}], {day}, side="buy")
    assert ignored == []


def test_third_buy_defends_the_center_low():
    point = {"type": 3, "dt": "2024-01-05", "price": 12.0, "zs_zd": 10.5, "basis": "回抽"}
    ready = locked_signals([point], {pd.Timestamp("2024-01-05")}, side="buy")
    assert ready[0]["kind"] == "buy3"
    assert ready[0]["defend_price"] == 10.5


def test_contained_bar_is_merged_before_fractals():
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])
    frame = pd.DataFrame(
        {
            "ts_code": ["000001.SZ"] * 3,
            "trade_date": dates,
            "open": [10.0, 10.5, 10.0],
            "high": [12.0, 11.0, 11.5],
            "low": [8.0, 9.0, 9.2],
            "close": [11.0, 10.2, 10.4],
            "volume": [1000.0, 1000.0, 1000.0],
        }
    )
    bars = to_chan_bars(frame)
    assert len(bars) == 3
    result = analyze_bars(bars, bi_standard="81")
    assert len(result.new_bars) < len(bars)


def test_third_buy_confirmation_is_later_than_the_bi_endpoint_and_stable():
    frame = _zigzag()
    events = confirmed_events(frame)
    buys = events.loc[events["kind"].eq("buy3")]
    assert len(buys) == 1
    buy = buys.iloc[0]
    assert buy["confirm_date"] > buy["structure_date"]
    early = confirmed_events(frame.loc[frame["trade_date"].le(buy["structure_date"])])
    assert early.loc[early["kind"].eq("buy3")].empty
    at_confirm = confirmed_events(frame.loc[frame["trade_date"].le(buy["confirm_date"])])
    assert same_events(events, at_confirm, buy["confirm_date"])
    later = buy["confirm_date"] + pd.Timedelta(days=3)
    assert same_events(events, confirmed_events(frame.loc[frame["trade_date"].le(later)]), buy["confirm_date"])


def test_events_require_membership_on_or_before_confirmation():
    frame = _zigzag()
    events = confirmed_events(frame)
    confirm = events.loc[events["kind"].eq("buy3"), "confirm_date"].iloc[0]
    missed = confirmed_events(frame, pd.DataFrame({"ts_code": ["000001.SZ"], "asof": [confirm + pd.Timedelta(days=1)]}))
    assert missed.loc[missed["kind"].eq("buy3")].empty
    kept = confirmed_events(frame, pd.DataFrame({"ts_code": ["000001.SZ"], "asof": [confirm]}))
    assert len(kept.loc[kept["kind"].eq("buy3")]) == 1


def _zigzag() -> pd.DataFrame:
    points = [30, 22, 28, 24, 40, 33, 38, 35]
    closes: list[float] = []
    steps = 6
    for start, end in zip(points, points[1:]):
        segment = [start + (end - start) * i / (steps - 1) for i in range(steps)]
        closes.extend(segment if not closes else segment[1:])
    first = pd.Timestamp("2024-01-02")
    rows = []
    for index, close in enumerate(closes):
        rows.append(
            {
                "ts_code": "000001.SZ",
                "trade_date": first + pd.Timedelta(days=index),
                "open": close,
                "high": close + 0.05,
                "low": close - 0.05,
                "close": close,
                "volume": 1000.0,
            }
        )
    return pd.DataFrame(rows)
