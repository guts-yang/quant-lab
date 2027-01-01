"""把已经算好的估值成品复制到网页目录。不访问网络，不读取券商 token。"""

from __future__ import annotations

import argparse
import json
import shutil
from collections.abc import Sequence
from pathlib import Path

SECRET_NAMES = {".env"}
SENSITIVE_KEYS = ("token", "password", "secret", "account")
VALUATION_FILES = (
    "report.md",
    "scenarios.parquet",
    "sensitivity.parquet",
    "sensitivity_ops.parquet",
    "assumptions.json",
    "forecast.parquet",
    "history.parquet",
)


def default_web_root() -> Path:
    return Path(__file__).resolve().parents[1] / "web"


def publish_site(source: str | Path, web_root: str | Path | None = None) -> list[Path]:
    """复制估值结果。源目录里出现 .env 时拒绝发布。"""
    root = Path(source)
    site = Path(web_root) if web_root is not None else default_web_root()
    _refuse_secrets([root])
    copied: list[Path] = []
    if root.exists():
        for child in sorted(path for path in root.iterdir() if path.is_dir() and path.name != "cache"):
            if _is_valuation(child):
                copied.append(_copy_valuation(child, site / "valuations"))
    return copied


def _is_valuation(path: Path) -> bool:
    return (path / "assumptions.json").exists() and (path / "scenarios.parquet").exists()


def _copy_valuation(source: Path, root: Path) -> Path:
    assumptions = _sanitize(_read_json(source / "assumptions.json"))
    code = str(assumptions.get("ts_code") or source.name.removeprefix("valuation_").replace("_", "."))
    asof = str(assumptions.get("asof") or "unknown")
    destination = root / f"{code}_{asof}"
    destination.mkdir(parents=True, exist_ok=True)
    for relative in VALUATION_FILES:
        origin = source / relative
        if not origin.exists():
            continue
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if origin.suffix == ".json":
            _write_json(target, _sanitize(_read_json(origin)))
        else:
            shutil.copy2(origin, target)
    return destination


def _refuse_secrets(paths: Sequence[Path]) -> None:
    for path in paths:
        if not path.exists():
            continue
        candidates = [path] if path.is_file() else path.rglob("*")
        for candidate in candidates:
            if candidate.name in SECRET_NAMES:
                raise RuntimeError(f"发布范围包含密钥文件：{candidate}")


def _sanitize(value: object) -> object:
    if isinstance(value, dict):
        cleaned = {}
        for key, item in value.items():
            if any(part in str(key).lower() for part in SENSITIVE_KEYS):
                continue
            cleaned[key] = _sanitize(item)
        return cleaned
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    return value


def _read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    loaded = json.loads(path.read_text(encoding="utf-8"))
    return loaded if isinstance(loaded, dict) else {}


def _write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="把本机估值结果复制到网页目录")
    parser.add_argument("--from", dest="source", default="data/research", help="估值成品根目录")
    parser.add_argument("--web", default=None, help="网页根目录，默认 web/")
    args = parser.parse_args(list(argv) if argv is not None else None)
    written = publish_site(args.source, args.web)
    for path in written:
        print(path)


if __name__ == "__main__":
    main()
