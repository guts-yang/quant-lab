"""Fama-French 五因子模型的合成数据测试。不访问网络。"""

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

from research.macro import (
    STATUS_EXCLUDED,
    STATUS_MISSING,
    claim_status,
    interval_return,
    market_beta,
    residual_return,
    turnover_deviation,
    turnover_share,
)


def _prices(start: str, closes: list[float]) -> pd.DataFrame:
    dates = pd.bdate_range(start, periods=len(closes))
    return pd.DataFrame({"trade_date": dates, "close": closes})


def test_interval_return_stays_empty_without_both_ends():
    prices = _prices("2026-01-05", [10.0, 11.0, 12.0])
    assert interval_return(prices, "2026-01-05", "2026-01-07") == 12.0 / 10.0 - 1.0
    assert interval_return(prices, "2025-12-01", "2026-01-07") is None
    assert interval_return(pd.DataFrame(), "2026-01-05", "2026-01-07") is None


def test_short_sample_leaves_beta_and_turnover_deviation_empty():
    stock = _prices("2026-01-05", [10.0 + i * 0.1 for i in range(20)])
    index = _prices("2026-01-05", [100.0 + i * 0.2 for i in range(20)])
    assert market_beta(stock, index) is None
    shares = pd.Series([0.01, 0.012, 0.011], index=pd.bdate_range("2026-01-05", periods=3))
    assert turnover_deviation(shares, "2026-01-07") is None
    assert turnover_share(10.0, None) is None
    assert turnover_share(10.0, 0.0) is None


def test_residual_is_not_named_alpha_and_missing_factor_returns_stay_empty():
    assert residual_return(0.10, 0.04) == 0.10 - 0.04
    assert residual_return(0.10, None) is None
    from research import macro

    source = open(macro.__file__, encoding="utf-8").read()
    assert "残差" in source
    assert "alpha" not in source.split("def residual_return", 1)[1].split("def ", 1)[0]


def test_factor_guide_is_on_disk_and_readable_by_the_page():
    root = Path(__file__).resolve().parents[1]
    text = (root / "docs" / "valuation" / "fama_french.md").read_text(encoding="utf-8")
    assert "账面市值比" in text
    assert "残差不是 alpha" in text
    assert "拿到一家公司时怎么分析" in text
    assert "拿到一个行业时怎么分析" in text
    board = (root / "web" / "macro_board.py").read_text(encoding="utf-8")
    assert "fama_french.md" in board
    assert "$$" in text
    assert "\\[" not in text
    assert "st.latex" in board


def test_factor_cases_keep_residual_separate_from_alpha():
    root = Path(__file__).resolve().parents[1]
    snapshot = json.loads((root / "web" / "factor_cases.json").read_text(encoding="utf-8"))
    text = (root / "docs" / "valuation" / "fama_french_cases.md").read_text(encoding="utf-8")
    board = (root / "web" / "macro_board.py").read_text(encoding="utf-8")
    names = [case["name"] for case in snapshot["cases"]]
    assert names == ["工业富联", "沪电股份", "东方海洋", "电科网安", "天融信"]
    assert snapshot["factor_returns"] == {"SMB": None, "HML": None, "RMW": None, "CMA": None}
    risk_free = snapshot["risk_free"]
    assert risk_free["curve_date"] == "2026-12-29"
    assert risk_free["tenor_3m"] == 0.009314
    assert risk_free["tenor_1y"] == 0.010369
    assert risk_free["tenor_10y"] == 0.015313
    assert risk_free["interval_return"] == 0.013322
    assert "中债国债收益率曲线" in risk_free["source"]
    for case in snapshot["cases"]:
        assert case["alpha"] is None
        assert case["residual"] is not None
        assert case["income_report_date"] <= snapshot["asof"]
        assert case["balance_report_date"] <= snapshot["asof"]
        assert case["market_cap_date"] == snapshot["market_cap_date"]
    assert "$$" in text
    assert "\\[" not in text
    assert "残差不是 alpha" in text
    assert "物理意义" in text
    assert "这个模型的意义" in text
    assert "对价值判断有什么影响" in text
    assert "0.9314%" in text
    assert "factor_cases.json" in board
    assert "st.latex" in board
    from research.factor_cases import company_markdown

    walkthrough = company_markdown(snapshot, snapshot["cases"][0])
    assert "残差不是 alpha" in walkthrough
    assert "不能读成五因子 alpha" in walkthrough


def test_claim_without_source_or_date_is_excluded():
    assert claim_status("", "2026-12-01") == STATUS_EXCLUDED
    assert claim_status("公司公告", "") == STATUS_EXCLUDED
    assert claim_status("公司公告", "2026-12-01") == "可验证"
    assert STATUS_MISSING == "缺数据"


def test_factor_cases_import_when_streamlit_puts_web_first():
    root = Path(__file__).resolve().parents[1]
    assert not (root / "web" / "research").exists()
    script = """
import sys
from pathlib import Path
root = Path(sys.argv[1]).resolve()
web = root / "web"
sys.path = [str(web), str(root)] + [p for p in sys.path if p not in {"", str(root), str(web)}]
import research.factor_cases as factor_cases
loaded = Path(factor_cases.__file__).resolve()
assert loaded == (root / "research" / "factor_cases.py").resolve(), loaded
assert hasattr(factor_cases, "model_brief")
"""
    subprocess.run([sys.executable, "-c", script, str(root)], check=True)


def test_macro_board_loads_when_web_research_shadows_package():
    root = Path(__file__).resolve().parents[1]
    shadow = root / "web" / "research"
    created = False
    if not shadow.exists():
        shadow.mkdir()
        (shadow / "readme.txt").write_text("artifact", encoding="utf-8")
        created = True
    script = """
import sys
from pathlib import Path
root = Path(sys.argv[1]).resolve()
web = root / "web"
sys.path = [str(web)] + [p for p in sys.path if p not in {"", str(root), str(web)}]
import macro_board
assert macro_board._IMPORT_ERROR is None, macro_board._IMPORT_ERROR
assert macro_board.model_brief
assert Path(macro_board._factor_cases.__file__).resolve() == (root / "research" / "factor_cases.py").resolve()
"""
    try:
        subprocess.run([sys.executable, "-c", script, str(root)], check=True)
    finally:
        if created:
            (shadow / "readme.txt").unlink(missing_ok=True)
            shadow.rmdir()
