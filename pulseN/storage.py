"""PulseN 本地 SQLite 版本化存储层（默认写入 data/pulsen.db，已由根 .gitignore 忽略）。"""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

from pulseN.models import (
    DailyReview,
    EventSeverity,
    ExecutionState,
    PlanStatus,
    RuleEvent,
    StopLossType,
    TakeProfitType,
    TradeExecution,
    TradePlan,
    now_shanghai_iso,
)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT / "data" / "pulsen.db"


class PulseNStorage:
    """轻量本地 SQLite 仓储：保留计划、事件、成交与复盘报告的完整历史版本。"""

    def __init__(self, db_path: Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS trade_plans (
                    plan_id TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS trade_plan_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rule_events (
                    event_id TEXT PRIMARY KEY,
                    rule_id TEXT NOT NULL,
                    rule_version TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    plan_id TEXT,
                    category TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    execution_state TEXT NOT NULL,
                    priority INTEGER NOT NULL,
                    trigger_time TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS trade_executions (
                    exec_id TEXT PRIMARY KEY,
                    plan_id TEXT,
                    symbol TEXT NOT NULL,
                    side TEXT NOT NULL,
                    trade_time TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS daily_reviews (
                    review_id TEXT PRIMARY KEY,
                    trade_date TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                """
            )

    @staticmethod
    def _serialize(obj: Any) -> str:
        raw = asdict(obj)
        return json.dumps(raw, ensure_ascii=False, default=str)

    # ------------------------------------------------------------------
    # Plans (with full version history)
    # ------------------------------------------------------------------

    def save_plan(self, plan: TradePlan) -> TradePlan:
        now = now_shanghai_iso()
        with self._connect() as conn:
            if not plan.plan_id:
                plan.plan_id = f"pln_{uuid.uuid4().hex[:10]}"
                plan.version = 1
                plan.created_at = now
            else:
                row = conn.execute(
                    "SELECT version FROM trade_plans WHERE plan_id = ?", (plan.plan_id,)
                ).fetchone()
                plan.version = int(row["version"]) + 1 if row else max(plan.version, 1)
            plan.updated_at = now
            payload = self._serialize(plan)
            conn.execute(
                """
                INSERT INTO trade_plans (plan_id, symbol, version, status, updated_at, payload_json)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(plan_id) DO UPDATE SET
                    symbol = excluded.symbol,
                    version = excluded.version,
                    status = excluded.status,
                    updated_at = excluded.updated_at,
                    payload_json = excluded.payload_json
                """,
                (plan.plan_id, plan.symbol, plan.version, plan.status.value, now, payload),
            )
            conn.execute(
                """
                INSERT INTO trade_plan_versions (plan_id, version, created_at, payload_json)
                VALUES (?, ?, ?, ?)
                """,
                (plan.plan_id, plan.version, now, payload),
            )
        return plan

    @staticmethod
    def _row_to_plan(payload_json: str) -> TradePlan:
        data = json.loads(payload_json)
        data["stop_loss_type"] = StopLossType(data["stop_loss_type"])
        data["take_profit_type"] = TakeProfitType(data["take_profit_type"])
        data["status"] = PlanStatus(data["status"])
        return TradePlan(**data)

    def list_plans(self, *, symbol: str | None = None) -> list[TradePlan]:
        with self._connect() as conn:
            if symbol:
                rows = conn.execute(
                    "SELECT payload_json FROM trade_plans WHERE symbol = ? ORDER BY updated_at DESC",
                    (symbol,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT payload_json FROM trade_plans ORDER BY updated_at DESC"
                ).fetchall()
        return [self._row_to_plan(r["payload_json"]) for r in rows]

    def list_plan_versions(self, plan_id: str) -> list[TradePlan]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM trade_plan_versions WHERE plan_id = ? ORDER BY version DESC",
                (plan_id,),
            ).fetchall()
        return [self._row_to_plan(r["payload_json"]) for r in rows]

    # ------------------------------------------------------------------
    # Rule Events
    # ------------------------------------------------------------------

    def save_rule_events(self, events: list[RuleEvent]) -> None:
        if not events:
            return
        with self._connect() as conn:
            for evt in events:
                payload = self._serialize(evt)
                conn.execute(
                    """
                    INSERT OR REPLACE INTO rule_events
                    (event_id, rule_id, rule_version, symbol, plan_id, category, severity, execution_state, priority, trigger_time, payload_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        evt.event_id,
                        evt.rule_id,
                        evt.rule_version,
                        evt.symbol,
                        evt.plan_id,
                        evt.category,
                        evt.severity.value,
                        evt.execution_state.value,
                        evt.priority,
                        evt.trigger_time,
                        payload,
                    ),
                )

    @staticmethod
    def _row_to_event(payload_json: str) -> RuleEvent:
        data = json.loads(payload_json)
        data["severity"] = EventSeverity(data["severity"])
        data["execution_state"] = ExecutionState(data["execution_state"])
        return RuleEvent(**data)

    def list_rule_events(self, *, symbol: str | None = None, limit: int = 100) -> list[RuleEvent]:
        with self._connect() as conn:
            if symbol:
                rows = conn.execute(
                    "SELECT payload_json FROM rule_events WHERE symbol = ? ORDER BY trigger_time DESC LIMIT ?",
                    (symbol, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT payload_json FROM rule_events ORDER BY trigger_time DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [self._row_to_event(r["payload_json"]) for r in rows]

    def update_rule_event_state(self, event_id: str, new_state: ExecutionState) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM rule_events WHERE event_id = ?", (event_id,)
            ).fetchone()
            if not row:
                return False
            evt = self._row_to_event(row["payload_json"])
            evt.execution_state = new_state
            payload = self._serialize(evt)
            conn.execute(
                "UPDATE rule_events SET execution_state = ?, payload_json = ? WHERE event_id = ?",
                (new_state.value, payload, event_id),
            )
        return True

    # ------------------------------------------------------------------
    # Trade Executions
    # ------------------------------------------------------------------

    def save_execution(self, execution: TradeExecution) -> TradeExecution:
        if not execution.exec_id:
            execution.exec_id = f"trd_{uuid.uuid4().hex[:10]}"
        payload = self._serialize(execution)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO trade_executions
                (exec_id, plan_id, symbol, side, trade_time, payload_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (execution.exec_id, execution.plan_id, execution.symbol, execution.side, execution.trade_time, payload),
            )
        return execution

    def list_executions(self, *, symbol: str | None = None) -> list[TradeExecution]:
        with self._connect() as conn:
            if symbol:
                rows = conn.execute(
                    "SELECT payload_json FROM trade_executions WHERE symbol = ? ORDER BY trade_time DESC",
                    (symbol,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT payload_json FROM trade_executions ORDER BY trade_time DESC"
                ).fetchall()
        return [TradeExecution(**json.loads(r["payload_json"])) for r in rows]

    # ------------------------------------------------------------------
    # Daily Reviews (versioned by trade_date)
    # ------------------------------------------------------------------

    def save_daily_review(self, review: DailyReview) -> DailyReview:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT MAX(version) AS max_ver FROM daily_reviews WHERE trade_date = ?",
                (review.trade_date,),
            ).fetchone()
            next_ver = int(row["max_ver"] or 0) + 1
            review.version = next_ver
            payload = self._serialize(review)
            conn.execute(
                """
                INSERT INTO daily_reviews (review_id, trade_date, version, created_at, payload_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (review.review_id, review.trade_date, review.version, review.created_at, payload),
            )
        return review

    def list_daily_reviews(self, *, limit: int = 30) -> list[DailyReview]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM daily_reviews ORDER BY trade_date DESC, version DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [DailyReview(**json.loads(r["payload_json"])) for r in rows]

    def export_json(self) -> str:
        bundle = {
            "exported_at": now_shanghai_iso(),
            "plans": [asdict(p) for p in self.list_plans()],
            "rule_events": [asdict(e) for e in self.list_rule_events(limit=500)],
            "executions": [asdict(t) for t in self.list_executions()],
            "daily_reviews": [asdict(r) for r in self.list_daily_reviews(limit=100)],
        }
        return json.dumps(bundle, ensure_ascii=False, indent=2, default=str)
