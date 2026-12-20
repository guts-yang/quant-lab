"""The news domain exposes eight public operations and one client-only route."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_news_public_contracts_and_common_null_semantics():
    rest_index = (ROOT / "docs/api/news/README.md").read_text(encoding="utf-8")
    for page in [
        "article-detail",
        "news-flash",
        "news-notice",
        "topic-hot-list",
        "anomaly-analysis",
        "stock-timeline-list",
    ]:
        assert page + ".md" in rest_index
    notice = (ROOT / "docs/api/news/news-notice.md").read_text(encoding="utf-8")
    assert "GET /api/news/notice/list" in notice
    assert "GET /api/news/notice/detail" in notice
    common = (ROOT / "docs/api/README.md").read_text(encoding="utf-8")
    assert "代码" in common and "`null`" in common
    skill = (ROOT / "skills/hithink-finance/SKILL.md").read_text(encoding="utf-8")
    assert "快讯" in skill and "专题" in skill
    assert "新闻公告原文、研报" not in skill


def test_timeline_uses_thscode_in_generated_contracts():
    for relative in (
        "docs/api/news/stock-timeline-list.md",
        "skills/hithink-finance/references/api/news/stock-timeline-list.md",
    ):
        text = (ROOT / relative).read_text(encoding="utf-8")
        assert "| `thscode` | string | 是 |" in text
        assert "| `market_id` |" not in text
        assert "| `code` | string |" not in text
    reference = (
        ROOT
        / "hithink-finance-cli/skills/hithink-finance-cli/references/news-stock-timeline-list.md"
    ).read_text(encoding="utf-8")
    assert "--thscode" in reference
    assert "--market-id" not in reference and "--code " not in reference
