"""分型、笔、中枢重叠区间与单日缠论位置查询测试。不访问网络。"""

import pandas as pd

from strategy.chan.structure import extract_price_structure, inspect_bar_position


def _synthetic_wave(periods: int = 120) -> pd.DataFrame:
    dates = pd.bdate_range("2024-01-02", periods=periods)
    prices = [
        20.0 + (i % 12) * (1.0 if (i // 12) % 2 == 0 else -1.0) + (i // 24) * 1.2
        for i in range(periods)
    ]
    return pd.DataFrame(
        {
            "ts_code": ["600519.SH"] * periods,
            "trade_date": dates,
            "open": [round(p, 2) for p in prices],
            "high": [round(p + 0.9, 2) for p in prices],
            "low": [round(max(p - 0.9, 0.5), 2) for p in prices],
            "close": [round(p + 0.2, 2) for p in prices],
            "volume": [10000.0] * periods,
            "turnover": [100000.0] * periods,
        }
    )


def test_extract_price_structure_separates_confirmed_and_active_bi():
    frame = _synthetic_wave()
    structure = extract_price_structure(frame)

    assert structure.ts_code == "600519.SH"
    assert structure.raw_bar_count == len(frame)
    assert not structure.fractals.empty
    assert len(structure.bis) >= 4
    # 前序笔均为已确认，最后一笔为延伸中
    assert structure.bis.iloc[:-1]["confirmed"].all()
    assert not bool(structure.bis.iloc[-1]["confirmed"])
    assert structure.bis.iloc[-1]["status_label"] == "延伸中"
    # 存在笔中枢且 ZD < ZG
    bi_centers = structure.centers.loc[structure.centers["level"].eq("bi")]
    assert not bi_centers.empty
    assert (bi_centers["zd"] <= bi_centers["zg"]).all()


def test_inspect_bar_position_reports_fractal_bi_and_center_zone():
    frame = _synthetic_wave()
    structure = extract_price_structure(frame)

    fx_day = structure.fractals.iloc[0]["trade_date"]
    pos_fx = inspect_bar_position(structure, fx_day)
    assert pos_fx["found"] is True
    assert pos_fx["fractal"] is not None
    assert pos_fx["fractal"]["kind"] in ("top", "bottom")
    assert pos_fx["bi"] is not None
    assert "收" in pos_fx["summary_text"]

    # 选取中枢形成后的最后一个交易日，应能判定相对中枢位置
    last_day = structure.bars["trade_date"].iloc[-1]
    pos_last = inspect_bar_position(structure, last_day)
    assert pos_last["found"] is True
    assert pos_last["bi_center"] is not None
    assert pos_last["bi_center"]["zone_status"] in (
        "中枢上沿(ZG)之上",
        "中枢重叠区间[ZD, ZG]内",
        "中枢下沿(ZD)之下",
    )


def test_extract_price_structure_handles_short_or_empty_input():
    empty = extract_price_structure(pd.DataFrame())
    assert empty.raw_bar_count == 0
    assert empty.bis.empty
    assert inspect_bar_position(empty, "2024-01-02")["found"] is False
