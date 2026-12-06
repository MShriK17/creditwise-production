"""SQLite audit trail logger for real-time underwriting predictions."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.config import AUDIT_DB_PATH


class PredictionAuditLogger:
    """Persists every underwriting request and decision for governance and drift checks."""

    def __init__(self, db_path: Path = AUDIT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS prediction_audit (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        created_at TEXT NOT NULL,
                        application_id TEXT NOT NULL,
                        decision TEXT NOT NULL,
                        approval_probability REAL NOT NULL,
                        risk_band TEXT NOT NULL,
                        model_version TEXT NOT NULL,
                        latency_ms REAL NOT NULL,
                        policy_flags_json TEXT NOT NULL,
                        payload_json TEXT NOT NULL
                    )
                    """
                )

    def log(
        self,
        *,
        application_id: str,
        decision: str,
        approval_probability: float,
        risk_band: str,
        model_version: str,
        latency_ms: float,
        policy_flags: list[str],
        payload: dict[str, Any],
    ) -> None:
        with closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO prediction_audit (
                        created_at, application_id, decision, approval_probability,
                        risk_band, model_version, latency_ms, policy_flags_json, payload_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        datetime.now(timezone.utc).isoformat(),
                        application_id,
                        decision,
                        approval_probability,
                        risk_band,
                        model_version,
                        latency_ms,
                        json.dumps(policy_flags),
                        json.dumps(payload),
                    ),
                )

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT created_at, application_id, decision, approval_probability, risk_band, model_version, latency_ms "
                "FROM prediction_audit ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
