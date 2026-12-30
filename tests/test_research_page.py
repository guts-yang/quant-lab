"""研究页只保留用户指定的标签，DCF 案例只用已发布数字。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_research_page_keeps_requested_tabs():
    text = (ROOT / "web" / "app.py").read_text(encoding="utf-8")
    assert '["ETF 轮动", "DCF估值", "缠论分型与价格结构", "PulseN", "Fama-French 五因子模型"]' in text
    for gone in ("候选持仓", "为什么没入选", "交易清单", "这些数字怎么来的", '"缠论"', '"分型与价格结构"'):
        assert gone not in text
    assert "600941.SH" in text
    assert "92.35" in text
    assert "306.70" in text
    assert "无法计算" in text
    board = (ROOT / "web" / "chan_board.py").read_text(encoding="utf-8")
    assert "缠论分型与价格结构" in board
    assert "顶底分型" in board
    assert "中枢" in board
