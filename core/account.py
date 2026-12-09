"""读取 config/account.yaml 里各账户的资金和佣金。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ACCOUNT_PATH = _ROOT / "config" / "account.yaml"


@dataclass(frozen=True)
class Commission:
    """cap 是公示上限。rate 为空时按上限收费。"""

    cap: float
    minimum: float
    rate: float | None = None

    def __post_init__(self) -> None:
        if self.cap < 0 or self.minimum < 0:
            raise ValueError("佣金上限和最低佣金不能为负")
        if self.rate is not None and self.rate < 0:
            raise ValueError("实际佣金率不能为负")
        if self.rate is not None and self.rate > self.cap:
            raise ValueError(f"实际佣金率 {self.rate} 高于公示上限 {self.cap}")

    @property
    def applied_rate(self) -> float:
        if self.rate is None:
            return self.cap
        return self.rate


@dataclass(frozen=True)
class FeeSchedule:
    name: str
    currency: str
    commission: Commission
    stamp_tax: float = 0.0
    transfer_fee: float = 0.0
    settlement_fee: float = 0.0
    settlement_cap: float | None = None

    def __post_init__(self) -> None:
        if min(self.stamp_tax, self.transfer_fee, self.settlement_fee) < 0:
            raise ValueError(f"{self.name} 的费率不能为负")
        if self.settlement_cap is not None and self.settlement_cap < 0:
            raise ValueError(f"{self.name} 的结算费上限不能为负")


@dataclass(frozen=True)
class Account:
    name: str
    broker: str
    as_of: str
    capital: float
    currency: str
    source: str
    fees: dict[str, FeeSchedule]

    def schedule(self, name: str) -> FeeSchedule:
        try:
            return self.fees[name]
        except KeyError as exc:
            known = "、".join(sorted(self.fees))
            raise KeyError(f"没有 {name} 的费用。现有品种：{known}") from exc


def load_accounts(path: str | Path | None = None) -> dict[str, Account]:
    """返回 account.yaml 里的全部账户，键是账户名。"""
    file_path = Path(path) if path is not None else DEFAULT_ACCOUNT_PATH
    payload = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
    block = payload.get("accounts")
    if not isinstance(block, dict) or not block:
        raise ValueError(f"{file_path} 需要在 accounts 下写入至少一个账户")
    return {str(name): _account(str(name), item or {}) for name, item in block.items()}


def load_account(name: str = "山西证券", path: str | Path | None = None) -> Account:
    accounts = load_accounts(path)
    try:
        return accounts[name]
    except KeyError as exc:
        known = "、".join(accounts)
        raise KeyError(f"没有账户 {name}。现有账户：{known}") from exc


def order_cost(notional: float, schedule: FeeSchedule, side: str) -> float:
    """一笔委托的佣金、过户费、结算费和印花税。side 取 buy 或 sell。"""
    if side not in {"buy", "sell"}:
        raise ValueError(f"未知方向 {side}")
    gross = abs(float(notional))
    commission = max(schedule.commission.minimum, gross * schedule.commission.applied_rate)
    settlement = gross * schedule.settlement_fee
    if schedule.settlement_cap is not None:
        settlement = min(settlement, schedule.settlement_cap)
    stamp = gross * schedule.stamp_tax if side == "sell" else 0.0
    return commission + gross * schedule.transfer_fee + settlement + stamp


def _account(name: str, item: dict) -> Account:
    fees = {
        str(fee_name): _schedule(str(fee_name), fee or {})
        for fee_name, fee in (item.get("fees") or {}).items()
    }
    return Account(
        name=name,
        broker=str(item.get("broker") or name),
        as_of=str(item.get("as_of") or ""),
        capital=float(item.get("capital") or 0.0),
        currency=str(item.get("currency") or "CNY"),
        source=str(item.get("source") or ""),
        fees=fees,
    )


def _schedule(name: str, item: dict) -> FeeSchedule:
    commission = item.get("commission") or {}
    rate = commission.get("rate")
    cap = item.get("settlement_cap")
    return FeeSchedule(
        name=name,
        currency=str(item.get("currency") or "CNY"),
        commission=Commission(
            cap=float(commission.get("cap") or 0.0),
            minimum=float(commission.get("minimum") or 0.0),
            rate=None if rate is None else float(rate),
        ),
        stamp_tax=float(item.get("stamp_tax") or 0.0),
        transfer_fee=float(item.get("transfer_fee") or 0.0),
        settlement_fee=float(item.get("settlement_fee") or 0.0),
        settlement_cap=None if cap is None else float(cap),
    )
