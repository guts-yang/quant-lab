"""沪深300 五因子回归的合成数据测试。不访问网络。"""

import json
from pathlib import Path

import pandas as pd
import pytest

from core.provider import normalize_adj_factor, normalize_close
from research.ff_hs300 import (
    adjusted_closes,
    build_screen_rows,
    factor_returns,
    fit_five_factor,
    weekly_returns,
    weekly_risk_free,
)


def test_adjusted_close_multiplies_factor():
    closes = pd.DataFrame(
        {"ts_code": ["000001.SZ"], "trade_date": ["2026-01-09"], "close": [10.0]}
    )
    factors = pd.DataFrame(
        {"ts_code": ["000001.SZ"], "trade_date": ["2026-01-09"], "adj_factor": [1.5]}
    )
    out = adjusted_closes(closes, factors)
    assert out.loc[0, "adj_close"] == 15.0
    assert normalize_close(closes).loc[0, "close"] == 10.0
    assert normalize_adj_factor(factors).loc[0, "adj_factor"] == 1.5


def test_weekly_return_uses_friday_week_end():
    prices = pd.DataFrame(
        {
            "ts_code": ["000001.SZ", "000001.SZ", "000001.SZ"],
            "trade_date": ["2026-01-09", "2026-01-16", "2026-01-23"],
            "adj_close": [10.0, 11.0, 12.1],
        }
    )
    weekly = weekly_returns(prices)
    assert list(weekly["weekly_return"].round(6))[1:] == [0.1, 0.1]


def test_alpha_stays_empty_without_factor_series():
    weekly = pd.DataFrame(
        {
            "week": pd.date_range("2026-01-09", periods=45, freq="W-FRI"),
            "weekly_return": [0.01] * 45,
        }
    )
    fit = fit_five_factor(weekly, pd.DataFrame(), 0.0002)
    assert fit["alpha"] is None
    assert fit["n_weeks"] == 0


def test_regression_recovers_known_alpha_and_does_not_rename_residual():
    weeks = pd.date_range("2025-01-03", periods=45, freq="W-FRI")
    factors = pd.DataFrame(
        {
            "week": weeks,
            "mkt_excess": [0.01 if i % 2 == 0 else -0.004 for i in range(45)],
            "smb": [0.002 if i % 3 == 0 else -0.001 for i in range(45)],
            "hml": [0.0015 if i % 4 == 0 else -0.0005 for i in range(45)],
            "rmw": [0.001 if i % 5 == 0 else -0.0004 for i in range(45)],
            "cma": [0.0008 if i % 6 == 0 else -0.0003 for i in range(45)],
        }
    )
    rf = 0.0002
    alpha = 0.003
    stock = factors.copy()
    stock["weekly_return"] = (
        rf
        + alpha
        + 1.2 * factors["mkt_excess"]
        + 0.4 * factors["smb"]
        - 0.2 * factors["hml"]
        + 0.1 * factors["rmw"]
        + 0.3 * factors["cma"]
    )
    fit = fit_five_factor(stock, factors, rf)
    assert fit["alpha"] == pytest.approx(alpha, abs=1e-9)
    assert fit["beta_mkt"] == pytest.approx(1.2, abs=1e-9)
    assert "residual" not in fit

    members = pd.DataFrame({"ts_code": ["000001.SZ"], "weight": [1.2]})
    prices = pd.DataFrame(
        {
            "ts_code": ["000001.SZ", "000001.SZ"],
            "trade_date": ["2025-12-29", "2026-12-29"],
            "adj_close": [10.0, 11.0],
        }
    )
    rows = build_screen_rows(
        members,
        {"000001.SZ": "平安银行"},
        prices,
        stock.assign(ts_code="000001.SZ"),
        factors,
        start="2025-12-29",
        end="2026-12-29",
        annual_rf=0.013322,
    )
    assert rows[0]["alpha"] is not None
    assert "residual" not in rows[0]
    assert rows[0]["excess_return"] == pytest.approx(0.1 - 0.013322)


def test_factor_return_blank_when_groups_are_too_small():
    weekly = pd.DataFrame(
        {
            "ts_code": ["000001.SZ"],
            "week": [pd.Timestamp("2026-01-16")],
            "weekly_return": [0.01],
        }
    )
    chars = {
        pd.Timestamp("2025-12-31"): pd.DataFrame(
            {
                "ts_code": ["000001.SZ"],
                "total_mv": [100.0],
                "bm": [0.5],
                "op": [0.1],
                "inv": [0.02],
            }
        )
    }
    out = factor_returns(weekly, chars, weekly_risk_free(0.013322))
    assert out.loc[0, "smb"] is None
    assert out.loc[0, "hml"] is None


def test_published_table_keeps_alpha_separate_from_residual():
    root = Path(__file__).resolve().parents[1]
    board = (root / "web" / "macro_board.py").read_text(encoding="utf-8")
    assert "ff_hs300.json" in board
    assert "残差不是 alpha" in board
    path = root / "web" / "ff_hs300.json"
    if path.exists():
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload["alpha_note"].startswith("alpha 是五因子回归")
        for row in payload["rows"]:
            assert "residual" not in row
            assert "alpha" in row
