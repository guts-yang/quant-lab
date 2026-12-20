"""Development-only contracts for the public documentation and root Skill."""

from __future__ import annotations

from collections import Counter
import re
from pathlib import Path

from .contract_doc_inventory import inventory


REPO_ROOT = Path(__file__).resolve().parents[2]
PUBLIC_MARKDOWN = tuple(
    path
    for path in REPO_ROOT.rglob("*.md")
    if not {
        ".agents",
        ".codex",
        ".git",
        ".venv",
        ".workbuddy",
        "dist",
        "internal",
        "node_modules",
        "out",
        "sdd-docs",
    }.intersection(path.parts)
)


def read(relative_path: str) -> str:
    return (REPO_ROOT / relative_path).read_text(encoding="utf-8")


def test_root_skills_separate_api_wiki_and_mcp_tool_routing() -> None:
    skills_root = REPO_ROOT / "skills"
    skill_directories = {
        path.name
        for path in skills_root.iterdir()
        if path.is_dir() and not path.name.startswith(".")
    }

    assert skill_directories == {"hithink-finance", "hithink-finance-mcp"}
    skill = read("skills/hithink-finance/SKILL.md")
    assert "name: hithink-finance" in skill

    references = REPO_ROOT / "skills" / "hithink-finance" / "references"
    assert {path.name for path in references.glob("*.md")} == {
        "api-key-onboarding.md",
        "api.md",
        "client-only-capabilities.md",
        "cli.md",
    }
    assert {
        path.name
        for path in references.iterdir()
        if path.is_dir() and any(path.iterdir())
    } == {
        "api",
    }
    mcp_root = skills_root / "hithink-finance-mcp"
    assert "name: hithink-finance-mcp" in (mcp_root / "SKILL.md").read_text(
        encoding="utf-8"
    )
    assert (mcp_root / "references/mcp.md").is_file()
    assert (mcp_root / "references/mcp/meta/tickers-search.md").is_file()
    assert not list((references / "mcp").rglob("*.md"))


def test_upstream_api_contract_has_one_canonical_source_and_skill_mirror() -> None:
    canonical_root = REPO_ROOT / "docs" / "api"
    mirror_root = REPO_ROOT / "skills" / "hithink-finance" / "references" / "api"
    canonical_contracts = {
        record["id"] for record in inventory() if record["kind"] == "rest"
    }
    mirrored_contracts = [
        endpoint
        for path in mirror_root.rglob("*.md")
        if path.name != "market-dumps.md"
        for endpoint in re.findall(
            r"^`?(GET /api/[a-z0-9/-]+)`?$",
            path.read_text(encoding="utf-8"),
            re.M,
        )
    ]
    assert Counter(mirrored_contracts) == Counter(
        {item: 1 for item in canonical_contracts}
    )
    canonical_files = {
        path.relative_to(canonical_root).as_posix(): path
        for path in canonical_root.rglob("*.md")
    }
    mirrored_files = {
        path.relative_to(mirror_root).as_posix(): path
        for path in mirror_root.rglob("*.md")
    }
    assert canonical_files.keys() == mirrored_files.keys()

    def link_identity(document: Path) -> str:
        def replace(match: re.Match) -> str:
            filename, separator, fragment = match[1].partition("#")
            target = (document.parent / filename).resolve()
            if target.is_relative_to(mirror_root.resolve()):
                target = canonical_root / target.relative_to(mirror_root.resolve())
            return f"]({target.as_posix()}{separator}{fragment})"

        return re.sub(
            r"\]\((?!https?://|#)([^)]+)\)",
            replace,
            document.read_text(encoding="utf-8"),
        )

    assert all(
        link_identity(canonical_files[name]) == link_identity(mirrored_files[name])
        for name in canonical_files
    )


def test_temporary_special_data_capabilities_are_not_public() -> None:
    combined = "\n".join(path.read_text(encoding="utf-8") for path in PUBLIC_MARKDOWN)

    assert "/api/a-share/special-data/temporary-" not in combined
    assert "get_a_share_special_data_temporary_" not in combined


def test_obsolete_local_llms_contracts_and_legacy_skill_names_are_absent() -> None:
    obsolete_contracts = [
        path
        for path in REPO_ROOT.rglob("*")
        if path.is_file()
        and path.name.lower().replace("_", "-")
        in {"llm.txt", "llms.txt", "llm-full.txt", "llms-full.txt"}
        and ".git" not in path.parts
        and "internal" not in path.parts
        and "sdd-docs" not in path.parts
        and "node_modules" not in path.parts
    ]
    assert obsolete_contracts == []

    combined = "\n".join(path.read_text(encoding="utf-8") for path in PUBLIC_MARKDOWN)
    for legacy_skill in (
        "skills/financial-api",
        "skills/fuyao-financial-api",
        "skills/fuyao-financial-mcp",
        "skills/hithink-finance-cli-setup",
    ):
        assert legacy_skill not in combined

    assert "https://fuyao.aicubes.cn/llms-full.txt" in combined
    skill_files = [
        path
        for path in (REPO_ROOT / "skills" / "hithink-finance").rglob("*")
        if path.is_file() and path.suffix in {".md", ".yaml"}
    ]
    skill_text = "\n".join(path.read_text(encoding="utf-8") for path in skill_files)
    assert "llms-full" not in skill_text


def test_python_docs_describe_python_usage_not_duplicate_upstream_contracts() -> None:
    fuyao_docs = REPO_ROOT / "python" / "toolkit" / "fuyao" / "docs"
    assert not fuyao_docs.exists()

    python_readme = read("python/toolkit/fuyao/README.md")
    assert "fuyao_client.py" in python_readme
    assert "fuyao.py" in python_readme
    assert "docs/api/" in python_readme
    assert "## 响应字段" not in python_readme


def test_public_entry_docs_recommend_one_cross_mode_api_key_contract() -> None:
    canonical = "HITHINK_FINANCE_API_KEY"
    entry_docs = (
        "README.md",
        "docs/mcp.md",
        "hithink-finance-cli/README.md",
        "python/README.md",
        "python/toolkit/README.md",
        "python/toolkit/fuyao/README.md",
        "python/examples/README.md",
    )

    for document in entry_docs:
        assert canonical in read(document), document

    assert "${API_KEY}" not in read("README.md")


def test_public_markdown_relative_links_resolve() -> None:
    link_pattern = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")
    missing: list[str] = []

    for document in PUBLIC_MARKDOWN:
        for raw_target in link_pattern.findall(document.read_text(encoding="utf-8")):
            target = raw_target.strip().split("#", 1)[0]
            if not target or "://" in target or target.startswith("mailto:"):
                continue
            target = target.strip("<>").replace("%20", " ")
            if not (document.parent / target).resolve().exists():
                missing.append(f"{document.relative_to(REPO_ROOT)} -> {raw_target}")

    assert missing == []
