"""MCP identity, REST correspondence and executable availability boundaries."""

import json
from pathlib import Path
import re

from .contract_doc_inventory import inventory

ROOT = Path(__file__).resolve().parents[2]
STATE = {"entries": inventory()}


def test_tool_identity_and_public_rest_mapping():
    rest = {r["endpoint"]: r for r in STATE["entries"] if r["kind"] == "rest"}
    tools = [r for r in STATE["entries"] if r["kind"] == "mcp"]
    assert len(tools) == len({r["id"] for r in tools})
    for tool in tools:
        text = (ROOT / tool["output"]).read_text(encoding="utf-8")
        if tool["status"] == "planned":
            assert "待上线，当前不可调用" in text
            continue
        assert f"工具名：`{tool['id']}`" in text
        assert "## 参数" in text and "## 返回" in text
        assert rest[tool["endpoint"]]["access"] == "public"
        assert rest[tool["endpoint"]]["output"].split("/")[-1] in text


def test_connection_examples_match_public_mcp_services():
    domains = {"meta", "a-share", "a-share-index", "fund", "futures", "options"}
    for entry in ("docs/mcp.md", "skills/hithink-finance-mcp/references/mcp.md"):
        text = (ROOT / entry).read_text(encoding="utf-8")
        example = re.search(r"```json\n(.*?)\n```", text, re.S)
        assert example is not None, entry
        config = json.loads(example[1])
        assert set(config["mcpServers"]) == {f"hithink-finance-{domain}" for domain in domains}
        assert set(re.findall(r"https://fuyao\.aicubes\.cn/mcp/([\w-]+)", text)) == domains
        for domain in domains:
            service = config["mcpServers"][f"hithink-finance-{domain}"]
            assert service["type"] == "http"
            assert service["url"] == f"https://fuyao.aicubes.cn/mcp/{domain}"
            assert service["headers"] == {"X-api-key": "${HITHINK_FINANCE_API_KEY}"}


def test_hong_kong_ipo_and_news_are_routed_via_rest():
    for doc_root in ("docs/mcp", "skills/hithink-finance-mcp/references/mcp"):
        for domain in ("hk-share", "news"):
            assert not any((ROOT / doc_root / domain).rglob("*.md"))
    tools = [r for r in STATE["entries"] if r["kind"] == "mcp"]
    assert all(
        not tool["endpoint"].startswith(("/api/hk-share/", "/api/news/"))
        for tool in tools
    )
    assert any(tool["endpoint"] == "/api/fund/news/article-list" for tool in tools)
