from __future__ import annotations

import importlib.util
from pathlib import Path

MONOREPO_ROOT = Path(__file__).resolve().parents[2]
PYTHON_ROOT = MONOREPO_ROOT / "python"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_python_is_the_only_python_project_root() -> None:
    assert (PYTHON_ROOT / "pyproject.toml").is_file()
    assert (PYTHON_ROOT / "marketdb" / "__init__.py").is_file()
    assert (PYTHON_ROOT / "toolkit" / "README.md").is_file()
    assert not (MONOREPO_ROOT / "pyproject.toml").exists()
    assert not (MONOREPO_ROOT / "marketdb").exists()
    assert not (MONOREPO_ROOT / "toolkit").exists()


def test_bootstrap_resolves_monorepo_assets_from_python_subproject() -> None:
    bootstrap = _load_module("bootstrap_monorepo_contract", PYTHON_ROOT / "bootstrap.py")

    assert bootstrap.PYTHON_ROOT == PYTHON_ROOT
    assert bootstrap.REPO_ROOT == MONOREPO_ROOT
    assert bootstrap.PARQUET_DIR == MONOREPO_ROOT / "refer-to" / "data"
    assert bootstrap.ENV_PATH == MONOREPO_ROOT / ".env"


def test_inspiration_builder_is_python_tool_for_root_gallery() -> None:
    builder_path = PYTHON_ROOT / "tools" / "inspirations" / "build_index.py"
    builder = _load_module("inspirations_monorepo_contract", builder_path)

    assert builder.default_inspirations_root() == MONOREPO_ROOT / "examples" / "inspirations"
