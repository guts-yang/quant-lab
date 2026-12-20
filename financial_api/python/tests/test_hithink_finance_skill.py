"""Verify Skill mirrors can be checked from a public checkout."""

from pathlib import Path
import shutil
import subprocess
import sys


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_public_checkout_can_check_skill_without_internal_sync_state(
    tmp_path: Path,
) -> None:
    for relative in (
        "docs/api",
        "docs/mcp",
        "skills/hithink-finance",
        "skills/hithink-finance-mcp",
    ):
        shutil.copytree(
            REPO_ROOT / relative,
            tmp_path / relative,
            ignore=shutil.ignore_patterns("*.zip", "__pycache__"),
        )
    shutil.copyfile(REPO_ROOT / "docs/mcp.md", tmp_path / "docs/mcp.md")
    script = tmp_path / "scripts/sync_skill_contracts.py"
    script.parent.mkdir()
    shutil.copyfile(REPO_ROOT / "scripts/sync_skill_contracts.py", script)
    assert not (tmp_path / ".agents").exists()

    result = subprocess.run(
        [sys.executable, str(script), "--check"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
