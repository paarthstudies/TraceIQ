"""
TraceIQ Telemetry Persistence Storage Module.

Provides SQLite default persistence (./traceiq_data/traceiq.db) with
TRACEIQ_DATABASE_URL environment override for PostgreSQL / custom databases.
Stores completed trace summaries, step latencies, token counts, and costs.
"""

from datetime import datetime, timedelta, timezone
import json
import logging
import os
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Optional, Union

from traceiq.config import get_config
from traceiq.schemas import RAGTraceRecord

logger = logging.getLogger("traceiq.storage")


class TraceStorage:
    """Handles storage, querying, and retrieval of trace telemetry."""

    def __init__(self, database_url: Optional[str] = None) -> None:
        config = get_config()
        self.database_url = database_url or os.getenv("TRACEIQ_DATABASE_URL")
        self.is_sqlite = True
        self.db_path: Optional[Path] = None

        if self.database_url and (
            self.database_url.startswith("postgresql://")
            or self.database_url.startswith("postgres://")
        ):
            self.is_sqlite = False
        elif self.database_url and self.database_url.startswith("sqlite:///"):
            # Strip sqlite:/// prefix
            clean_path = self.database_url[len("sqlite:///"):]
            self.db_path = Path(clean_path).resolve()
        else:
            # Default to ./traceiq_data/traceiq.db at workspace root
            workspace_root = Path(__file__).resolve().parent.parent
            data_dir = workspace_root / "traceiq_data"
            data_dir.mkdir(parents=True, exist_ok=True)
            self.db_path = data_dir / "traceiq.db"

        self.init_db()

    def _get_connection(self) -> sqlite3.Connection:
        """Create and configure a thread-safe SQLite connection."""
        if not self.is_sqlite or not self.db_path:
            raise NotImplementedError("PostgreSQL connection requires SQLAlchemy engine.")

        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        # Enable WAL mode for high concurrency
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def init_db(self) -> None:
        """Create tables and indexes if they do not exist."""
        if self.is_sqlite and self.db_path:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            with self._get_connection() as conn:
                conn.execute("""
                CREATE TABLE IF NOT EXISTS traces (
                    trace_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    project_name TEXT NOT NULL,
                    session_id TEXT,
                    user_id TEXT,
                    query TEXT NOT NULL,
                    retrieval_query TEXT,
                    answer TEXT,
                    contexts TEXT,
                    model TEXT,
                    status TEXT NOT NULL,
                    error TEXT,
                    total_latency_ms REAL NOT NULL,
                    step_latencies TEXT,
                    input_tokens INTEGER,
                    output_tokens INTEGER,
                    total_tokens INTEGER,
                    input_cost_usd REAL DEFAULT 0.0,
                    output_cost_usd REAL DEFAULT 0.0,
                    total_cost_usd REAL DEFAULT 0.0,
                    sources TEXT,
                    metadata TEXT
                );
                """)
                # Auto-migrate existing DBs that predate the 'contexts' column
                cols = {row["name"] for row in conn.execute("PRAGMA table_info(traces);").fetchall()}
                if "contexts" not in cols:
                    conn.execute("ALTER TABLE traces ADD COLUMN contexts TEXT;")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_traces_created_at ON traces(created_at);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_traces_project ON traces(project_name);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_traces_session ON traces(session_id);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_traces_status ON traces(status);")

                conn.execute("""
                CREATE TABLE IF NOT EXISTS evals (
                    eval_id TEXT PRIMARY KEY,
                    trace_id TEXT,
                    created_at TEXT NOT NULL,
                    project_name TEXT NOT NULL,
                    query TEXT NOT NULL,
                    answer TEXT,
                    contexts TEXT,
                    ground_truth TEXT,
                    deterministic_passed INTEGER NOT NULL,
                    deterministic_pass_rate REAL NOT NULL,
                    deterministic_checks TEXT,
                    faithfulness REAL,
                    answer_relevancy REAL,
                    context_precision REAL,
                    context_recall REAL,
                    hallucination REAL,
                    ragas_status TEXT NOT NULL,
                    ragas_errors TEXT,
                    eval_latency_ms REAL DEFAULT 0.0
                );
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS idx_evals_created_at ON evals(created_at);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_evals_trace_id ON evals(trace_id);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_evals_project ON evals(project_name);")

                conn.execute("""
                CREATE TABLE IF NOT EXISTS baselines (
                    baseline_name TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    project_name TEXT NOT NULL,
                    dataset_path TEXT,
                    payload TEXT NOT NULL
                );
                """)

                conn.execute("""
                CREATE TABLE IF NOT EXISTS regression_runs (
                    run_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    baseline_name TEXT NOT NULL,
                    project_name TEXT NOT NULL,
                    passed INTEGER NOT NULL,
                    payload TEXT NOT NULL
                );
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS idx_reg_runs_created_at ON regression_runs(created_at);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_reg_runs_baseline ON regression_runs(baseline_name);")
                conn.commit()

    def save_trace(self, record: Union[RAGTraceRecord, Dict[str, Any]]) -> str:
        """Insert or replace a completed trace record."""
        data: Dict[str, Any]
        if isinstance(record, RAGTraceRecord):
            data = record.model_dump()
        else:
            data = dict(record)

        trace_id = data.get("trace_id") or f"trace_{int(datetime.now(timezone.utc).timestamp() * 1000)}"
        created_at = data.get("created_at") or datetime.now(timezone.utc).isoformat()
        project_name = data.get("project_name") or "pdf-qna-assistant"

        step_latencies_json = json.dumps(data.get("step_latencies") or {})
        contexts_json = json.dumps(data.get("contexts") or [])
        sources_json = json.dumps(data.get("sources") or [])
        metadata_json = json.dumps(data.get("metadata") or {})

        if self.is_sqlite:
            with self._get_connection() as conn:
                conn.execute("""
                INSERT OR REPLACE INTO traces (
                    trace_id, created_at, project_name, session_id, user_id,
                    query, retrieval_query, answer, contexts, model, status, error,
                    total_latency_ms, step_latencies, input_tokens, output_tokens, total_tokens,
                    input_cost_usd, output_cost_usd, total_cost_usd, sources, metadata
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    trace_id,
                    created_at,
                    project_name,
                    data.get("session_id"),
                    data.get("user_id"),
                    data.get("query", ""),
                    data.get("retrieval_query"),
                    data.get("answer"),
                    contexts_json,
                    data.get("model"),
                    data.get("status", "success"),
                    data.get("error"),
                    float(data.get("total_latency_ms", 0.0)),
                    step_latencies_json,
                    data.get("input_tokens"),
                    data.get("output_tokens"),
                    data.get("total_tokens"),
                    float(data.get("input_cost_usd", 0.0)),
                    float(data.get("output_cost_usd", 0.0)),
                    float(data.get("total_cost_usd", 0.0)),
                    sources_json,
                    metadata_json,
                ))
                conn.commit()
            return trace_id

        raise NotImplementedError("PostgreSQL save requires SQLAlchemy engine.")

    def get_recent_traces(
        self, limit: int = 20, project_name: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Fetch the most recent traces sorted by creation time descending."""
        if not self.is_sqlite:
            return []

        query = "SELECT * FROM traces"
        params: List[Any] = []

        if project_name:
            query += " WHERE project_name = ?"
            params.append(project_name)

        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        with self._get_connection() as conn:
            cursor = conn.execute(query, params)
            rows = cursor.fetchall()
            return [self._row_to_dict(row) for row in rows]

    def get_traces_in_window(
        self, window: str = "24h", project_name: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Fetch all traces within a time window ('1h', '24h', '7d', 'all')."""
        if not self.is_sqlite:
            return []

        now = datetime.now(timezone.utc)
        cutoff: Optional[datetime] = None

        win = window.lower().strip()
        if win == "1h":
            cutoff = now - timedelta(hours=1)
        elif win == "24h":
            cutoff = now - timedelta(hours=24)
        elif win == "7d":
            cutoff = now - timedelta(days=7)
        elif win == "all":
            cutoff = None
        else:
            cutoff = now - timedelta(hours=24)

        query = "SELECT * FROM traces"
        conditions: List[str] = []
        params: List[Any] = []

        if cutoff is not None:
            conditions.append("created_at >= ?")
            params.append(cutoff.isoformat())

        if project_name:
            conditions.append("project_name = ?")
            params.append(project_name)

        if conditions:
            query += " WHERE " + " AND ".join(conditions)

        query += " ORDER BY created_at ASC"

        with self._get_connection() as conn:
            cursor = conn.execute(query, params)
            rows = cursor.fetchall()
            return [self._row_to_dict(row) for row in rows]

    def get_trace_by_id(self, trace_id: str) -> Optional[Dict[str, Any]]:
        """Fetch a single trace by its trace_id."""
        if not self.is_sqlite:
            return None
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM traces WHERE trace_id = ?", (trace_id,)
            ).fetchone()
            return self._row_to_dict(row) if row else None

    def get_trace_count(self) -> int:
        """Return total count of persisted traces."""
        if not self.is_sqlite:
            return 0
        with self._get_connection() as conn:
            cursor = conn.execute("SELECT COUNT(*) FROM traces")
            return cursor.fetchone()[0]

    def save_eval(self, record: Union[Any, Dict[str, Any]]) -> str:
        """Insert or replace an evaluation record in the evals table."""
        data = record.model_dump() if hasattr(record, "model_dump") else dict(record)
        eval_id = data.get("eval_id") or f"eval_{int(datetime.now(timezone.utc).timestamp() * 1000)}"
        created_at = data.get("created_at") or datetime.now(timezone.utc).isoformat()
        project_name = data.get("project_name") or "pdf-qna-assistant"

        contexts_json = json.dumps(data.get("contexts") or [])
        checks_json = json.dumps(data.get("deterministic_checks") or {})
        errors_json = json.dumps(data.get("ragas_errors") or {})

        if self.is_sqlite:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO evals (
                        eval_id, trace_id, created_at, project_name, query, answer,
                        contexts, ground_truth, deterministic_passed, deterministic_pass_rate,
                        deterministic_checks, faithfulness, answer_relevancy,
                        context_precision, context_recall, hallucination,
                        ragas_status, ragas_errors, eval_latency_ms
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        eval_id,
                        data.get("trace_id"),
                        created_at,
                        project_name,
                        data.get("query", ""),
                        data.get("answer"),
                        contexts_json,
                        data.get("ground_truth"),
                        1 if data.get("deterministic_passed", True) else 0,
                        float(data.get("deterministic_pass_rate", 1.0)),
                        checks_json,
                        data.get("faithfulness"),
                        data.get("answer_relevancy"),
                        data.get("context_precision"),
                        data.get("context_recall"),
                        data.get("hallucination"),
                        data.get("ragas_status", "skipped"),
                        errors_json,
                        float(data.get("eval_latency_ms", 0.0)),
                    ),
                )
                conn.commit()
            return eval_id
        raise NotImplementedError("PostgreSQL save_eval requires SQLAlchemy engine.")

    def _window_cutoff(self, window: str) -> Optional[datetime]:
        now = datetime.now(timezone.utc)
        win = window.lower().strip()
        if win == "1h":
            return now - timedelta(hours=1)
        if win == "24h":
            return now - timedelta(hours=24)
        if win == "7d":
            return now - timedelta(days=7)
        if win == "all":
            return None
        return now - timedelta(hours=24)

    def get_evals_in_window(
        self, window: str = "24h", project_name: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Fetch all evaluation records within a time window."""
        if not self.is_sqlite:
            return []

        cutoff = self._window_cutoff(window)
        query = "SELECT * FROM evals"
        conditions: List[str] = []
        params: List[Any] = []

        if cutoff is not None:
            conditions.append("created_at >= ?")
            params.append(cutoff.isoformat())
        if project_name:
            conditions.append("project_name = ?")
            params.append(project_name)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY created_at DESC"

        with self._get_connection() as conn:
            rows = conn.execute(query, params).fetchall()
            return [self._eval_row_to_dict(row) for row in rows]

    def get_recent_evals(
        self, limit: int = 20, project_name: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Fetch the most recent evaluation records."""
        if not self.is_sqlite:
            return []
        query = "SELECT * FROM evals"
        params: List[Any] = []
        if project_name:
            query += " WHERE project_name = ?"
            params.append(project_name)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self._get_connection() as conn:
            rows = conn.execute(query, params).fetchall()
            return [self._eval_row_to_dict(row) for row in rows]

    def get_eval_count(self) -> int:
        """Return total count of persisted evaluations."""
        if not self.is_sqlite:
            return 0
        with self._get_connection() as conn:
            return conn.execute("SELECT COUNT(*) FROM evals").fetchone()[0]

    def save_baseline(self, snapshot: Union[Any, Dict[str, Any]]) -> str:
        """Insert or replace a named baseline snapshot."""
        data = snapshot.model_dump() if hasattr(snapshot, "model_dump") else dict(snapshot)
        name = data["baseline_name"]
        created_at = data.get("created_at") or datetime.now(timezone.utc).isoformat()
        project_name = data.get("project_name") or "pdf-qna-assistant"
        dataset_path = data.get("dataset_path")
        payload_json = json.dumps(data)

        if self.is_sqlite:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO baselines (
                        baseline_name, created_at, project_name, dataset_path, payload
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (name, created_at, project_name, dataset_path, payload_json),
                )
                conn.commit()
            return name
        raise NotImplementedError("PostgreSQL save_baseline requires SQLAlchemy engine.")

    def get_baseline(self, baseline_name: str) -> Optional[Dict[str, Any]]:
        """Retrieve a named baseline snapshot dict, or None if not found."""
        if not self.is_sqlite:
            return None
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT payload FROM baselines WHERE baseline_name = ?", (baseline_name,)
            ).fetchone()
            if not row:
                return None
            return json.loads(row["payload"])

    def save_regression_run(self, result: Union[Any, Dict[str, Any]]) -> str:
        """Persist a regression run result."""
        data = result.model_dump() if hasattr(result, "model_dump") else dict(result)
        run_id = data["run_id"]
        created_at = data.get("created_at") or datetime.now(timezone.utc).isoformat()
        baseline_name = data["baseline_name"]
        project_name = data.get("project_name") or "pdf-qna-assistant"
        passed = 1 if data.get("passed", False) else 0
        payload_json = json.dumps(data)

        if self.is_sqlite:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO regression_runs (
                        run_id, created_at, baseline_name, project_name, passed, payload
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (run_id, created_at, baseline_name, project_name, passed, payload_json),
                )
                conn.commit()
            return run_id
        raise NotImplementedError("PostgreSQL save_regression_run requires SQLAlchemy engine.")

    def get_regression_runs(
        self, limit: int = 20, baseline_name: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Retrieve recent regression run results."""
        if not self.is_sqlite:
            return []
        query = "SELECT payload FROM regression_runs"
        params: List[Any] = []
        if baseline_name:
            query += " WHERE baseline_name = ?"
            params.append(baseline_name)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self._get_connection() as conn:
            rows = conn.execute(query, params).fetchall()
            return [json.loads(r["payload"]) for r in rows]

    def get_regression_run_count(self) -> int:
        """Return total count of persisted regression runs."""
        if not self.is_sqlite:
            return 0
        with self._get_connection() as conn:
            return conn.execute("SELECT COUNT(*) FROM regression_runs").fetchone()[0]

    def clear_all(self) -> None:
        """Clear all records from traces, evals, baselines, and regression_runs (primarily for tests)."""
        if self.is_sqlite:
            with self._get_connection() as conn:
                conn.execute("DELETE FROM traces;")
                conn.execute("DELETE FROM evals;")
                conn.execute("DELETE FROM baselines;")
                conn.execute("DELETE FROM regression_runs;")
                conn.commit()

    def _eval_row_to_dict(self, row: sqlite3.Row) -> Dict[str, Any]:
        """Convert an eval database row into a dictionary with deserialized JSON fields."""
        d = dict(row)
        d["deterministic_passed"] = bool(d.get("deterministic_passed"))
        for col, default in (("contexts", []), ("deterministic_checks", {}), ("ragas_errors", {})):
            raw = d.get(col)
            if raw:
                try:
                    d[col] = json.loads(raw)
                except Exception:
                    d[col] = default
            else:
                d[col] = default
        return d

    def _row_to_dict(self, row: sqlite3.Row) -> Dict[str, Any]:
        """Convert a database row into a dictionary with deserialized JSON fields."""
        d = dict(row)
        if d.get("step_latencies"):
            try:
                d["step_latencies"] = json.loads(d["step_latencies"])
            except Exception:
                d["step_latencies"] = {}
        else:
            d["step_latencies"] = {}

        if d.get("contexts"):
            try:
                d["contexts"] = json.loads(d["contexts"])
            except Exception:
                d["contexts"] = []
        else:
            d["contexts"] = []

        if d.get("sources"):
            try:
                d["sources"] = json.loads(d["sources"])
            except Exception:
                d["sources"] = []
        else:
            d["sources"] = []

        if d.get("metadata"):
            try:
                d["metadata"] = json.loads(d["metadata"])
            except Exception:
                d["metadata"] = {}
        else:
            d["metadata"] = {}

        return d


_GLOBAL_STORAGE: Optional[TraceStorage] = None


def get_storage(database_url: Optional[str] = None) -> TraceStorage:
    """Return the global TraceStorage instance."""
    global _GLOBAL_STORAGE
    if _GLOBAL_STORAGE is None:
        _GLOBAL_STORAGE = TraceStorage(database_url=database_url)
    return _GLOBAL_STORAGE
