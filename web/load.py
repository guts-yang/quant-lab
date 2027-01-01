"""读取本机估值发布物。这里不连接数据源。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd


@dataclass(frozen=True)
class ValuationView:
    name: str
    code: str
    asof: str
    report: str
    scenarios: pd.DataFrame
    sensitivity: pd.DataFrame
    forecast: pd.DataFrame
    assumptions: dict
    history: pd.DataFrame
    sensitivity_ops: pd.DataFrame = field(default_factory=pd.DataFrame)


def valuation_root() -> Path:
    return Path(__file__).resolve().parent / "valuations"


def list_valuations(root: str | Path | None = None) -> list[ValuationView]:
    base = Path(root) if root is not None else valuation_root()
    if not base.exists():
        return []
    return [_read_valuation(path) for path in sorted(item for item in base.iterdir() if item.is_dir())]


def _read_valuation(path: Path) -> ValuationView:
    assumptions = _json(path / "assumptions.json")
    code, _, asof = path.name.rpartition("_")
    return ValuationView(
        name=path.name,
        code=str(assumptions.get("ts_code") or code),
        asof=str(assumptions.get("asof") or asof),
        report=_text(path / "report.md"),
        scenarios=_table(path / "scenarios.parquet"),
        sensitivity=_table(path / "sensitivity.parquet"),
        forecast=_table(path / "forecast.parquet"),
        assumptions=assumptions,
        history=_table(path / "history.parquet"),
        sensitivity_ops=_table(path / "sensitivity_ops.parquet"),
    )


def _json(path: Path) -> dict:
    if not path.exists():
        return {}
    loaded = json.loads(path.read_text(encoding="utf-8"))
    return loaded if isinstance(loaded, dict) else {}


def _text(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def _table(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    return pd.read_parquet(path)
