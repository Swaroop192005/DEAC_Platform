"""
DEAC Platform — SQLite Data Store
Handles: sessions, message history, metadata cache, navigation cache, audit log, user preferences.
"""

import json
import sqlite3
import logging
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from backend.config.settings import get_settings
from backend.models import (
    Session, ConversationContext, Message,
    ReportSchema, NavigationTree, ColumnSchema, ColumnType, NavigationNode,
)

logger = logging.getLogger(__name__)
settings = get_settings()

# ─────────────────────────────────────────────────────────────────────────────
# Schema DDL
# ─────────────────────────────────────────────────────────────────────────────

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS sessions (
    session_id  TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL,
    context     TEXT NOT NULL DEFAULT '{}',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
    role        TEXT NOT NULL CHECK(role IN ('user','assistant','system')),
    content     TEXT NOT NULL,
    metadata    TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, created_at);

CREATE TABLE IF NOT EXISTS metadata_cache (
    report_id   TEXT PRIMARY KEY,
    schema_json TEXT NOT NULL,
    fetched_at  TEXT NOT NULL,
    ttl_seconds INTEGER NOT NULL DEFAULT 3600
);

CREATE TABLE IF NOT EXISTS navigation_cache (
    cache_key   TEXT PRIMARY KEY DEFAULT 'nav_tree',
    tree_json   TEXT NOT NULL,
    fetched_at  TEXT NOT NULL,
    ttl_seconds INTEGER NOT NULL DEFAULT 1800
);

CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  TEXT NOT NULL,
    user_id     TEXT NOT NULL,
    report_id   TEXT,
    plan_hash   TEXT,
    duckdb_sql  TEXT,
    row_count   INTEGER,
    duration_ms REAL,
    status      TEXT NOT NULL DEFAULT 'success',
    error_msg   TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_log(user_id, created_at);

CREATE TABLE IF NOT EXISTS user_preferences (
    user_id         TEXT PRIMARY KEY,
    preferred_chart TEXT DEFAULT 'bar',
    default_limit   INTEGER DEFAULT 10,
    preferences     TEXT DEFAULT '{}'
);
"""


# ─────────────────────────────────────────────────────────────────────────────
# Connection Management
# ─────────────────────────────────────────────────────────────────────────────

class SQLiteStore:
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = Path(db_path or settings.SQLITE_DB_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(str(self.db_path), detect_types=sqlite3.PARSE_DECLTYPES)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self):
        with self._conn() as conn:
            conn.executescript(SCHEMA_SQL)
        logger.info(f"SQLite store initialized at {self.db_path}")

    # ─────────────────────────────────────────────────────────────────────────
    # Session Management
    # ─────────────────────────────────────────────────────────────────────────

    def create_session(self, session: Session) -> Session:
        now = datetime.utcnow().isoformat()
        with self._conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO sessions (session_id, user_id, context, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    session.session_id,
                    session.user_id,
                    session.context.model_dump_json(),
                    now, now,
                ),
            )
        session.created_at = datetime.fromisoformat(now)
        session.updated_at = datetime.fromisoformat(now)
        return session

    def get_session(self, session_id: str) -> Optional[Session]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
        if not row:
            return None
        return Session(
            session_id=row["session_id"],
            user_id=row["user_id"],
            context=ConversationContext(**json.loads(row["context"])),
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    def update_session_context(self, session_id: str, context: ConversationContext):
        now = datetime.utcnow().isoformat()
        with self._conn() as conn:
            conn.execute(
                "UPDATE sessions SET context = ?, updated_at = ? WHERE session_id = ?",
                (context.model_dump_json(), now, session_id),
            )

    def delete_expired_sessions(self):
        cutoff = (
            datetime.utcnow() - timedelta(seconds=settings.SESSION_TTL_SECONDS)
        ).isoformat()
        with self._conn() as conn:
            conn.execute("DELETE FROM sessions WHERE updated_at < ?", (cutoff,))

    # ─────────────────────────────────────────────────────────────────────────
    # Message History
    # ─────────────────────────────────────────────────────────────────────────

    def add_message(self, message: Message) -> Message:
        now = datetime.utcnow().isoformat()
        with self._conn() as conn:
            cursor = conn.execute(
                "INSERT INTO messages (session_id, role, content, metadata, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    message.session_id,
                    message.role,
                    message.content,
                    json.dumps(message.metadata) if message.metadata else None,
                    now,
                ),
            )
            message.id = cursor.lastrowid
        message.created_at = datetime.fromisoformat(now)
        return message

    def get_messages(self, session_id: str, limit: Optional[int] = None) -> list[Message]:
        query = "SELECT * FROM messages WHERE session_id = ? ORDER BY created_at ASC"
        params: tuple = (session_id,)
        if limit:
            query = (
                "SELECT * FROM (SELECT * FROM messages WHERE session_id = ? "
                "ORDER BY created_at DESC LIMIT ?) ORDER BY created_at ASC"
            )
            params = (session_id, limit)
        with self._conn() as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            Message(
                id=r["id"],
                session_id=r["session_id"],
                role=r["role"],
                content=r["content"],
                metadata=json.loads(r["metadata"]) if r["metadata"] else None,
                created_at=datetime.fromisoformat(r["created_at"]),
            )
            for r in rows
        ]

    # ─────────────────────────────────────────────────────────────────────────
    # Metadata Cache
    # ─────────────────────────────────────────────────────────────────────────

    def cache_report_schema(self, schema: ReportSchema):
        now = datetime.utcnow().isoformat()
        with self._conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO metadata_cache (report_id, schema_json, fetched_at, ttl_seconds) "
                "VALUES (?, ?, ?, ?)",
                (
                    schema.report_id,
                    schema.model_dump_json(),
                    now,
                    settings.METADATA_CACHE_TTL_SECONDS,
                ),
            )

    def get_cached_schema(self, report_id: str) -> Optional[ReportSchema]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM metadata_cache WHERE report_id = ?", (report_id,)
            ).fetchone()
        if not row:
            return None
        fetched_at = datetime.fromisoformat(row["fetched_at"])
        ttl = row["ttl_seconds"]
        if (datetime.utcnow() - fetched_at).total_seconds() > ttl:
            self._invalidate_schema_cache(report_id)
            return None
        return ReportSchema(**json.loads(row["schema_json"]))

    def _invalidate_schema_cache(self, report_id: str):
        with self._conn() as conn:
            conn.execute("DELETE FROM metadata_cache WHERE report_id = ?", (report_id,))

    def delete_cached_schema(self, report_id: str):
        """Public method to evict a specific report schema from the cache."""
        self._invalidate_schema_cache(report_id)
        logger.info(f"[{report_id}] Schema cache evicted.")

    def get_all_cached_report_ids(self) -> list[str]:
        with self._conn() as conn:
            rows = conn.execute("SELECT report_id FROM metadata_cache").fetchall()
        return [r["report_id"] for r in rows]

    # ─────────────────────────────────────────────────────────────────────────
    # Navigation Cache
    # ─────────────────────────────────────────────────────────────────────────

    def cache_navigation(self, tree: NavigationTree):
        now = datetime.utcnow().isoformat()
        with self._conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO navigation_cache (cache_key, tree_json, fetched_at, ttl_seconds) "
                "VALUES ('nav_tree', ?, ?, ?)",
                (tree.model_dump_json(), now, settings.NAVIGATION_CACHE_TTL_SECONDS),
            )

    def get_cached_navigation(self) -> Optional[NavigationTree]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM navigation_cache WHERE cache_key = 'nav_tree'"
            ).fetchone()
        if not row:
            return None
        fetched_at = datetime.fromisoformat(row["fetched_at"])
        if (datetime.utcnow() - fetched_at).total_seconds() > row["ttl_seconds"]:
            return None
        return NavigationTree(**json.loads(row["tree_json"]))

    # ─────────────────────────────────────────────────────────────────────────
    # Audit Log
    # ─────────────────────────────────────────────────────────────────────────

    def log_query_execution(
        self,
        session_id: str,
        user_id: str,
        report_id: Optional[str],
        plan_hash: Optional[str],
        duckdb_sql: Optional[str],
        row_count: Optional[int],
        duration_ms: Optional[float],
        status: str = "success",
        error_msg: Optional[str] = None,
    ):
        now = datetime.utcnow().isoformat()
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO audit_log "
                "(session_id, user_id, report_id, plan_hash, duckdb_sql, "
                "row_count, duration_ms, status, error_msg, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session_id, user_id, report_id, plan_hash, duckdb_sql,
                    row_count, duration_ms, status, error_msg, now,
                ),
            )


# ─────────────────────────────────────────────────────────────────────────────
# Singleton
# ─────────────────────────────────────────────────────────────────────────────

_store: Optional[SQLiteStore] = None


def get_store() -> SQLiteStore:
    global _store
    if _store is None:
        _store = SQLiteStore()
    return _store
