# backend/approval_store.py
import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, Optional, Set

DB_PATH = Path(__file__).resolve().parent / "approvals.db"
DEFAULT_TTL_SECONDS = 600  # 10 minutes
_INITIALIZED_DBS: Set[str] = set()


def _get_conn() -> sqlite3.Connection:
    db_key = str(Path(DB_PATH).resolve())
    conn = sqlite3.connect(DB_PATH, timeout=5.0)
    if db_key not in _INITIALIZED_DBS:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS pending_approvals (
                approval_id TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL,
                expires_at REAL NOT NULL
            )
            """
        )
        conn.commit()
        _INITIALIZED_DBS.add(db_key)
    return conn


def _serialize_choice_message(choice_msg: Any) -> Dict[str, Any]:
    """Converts OpenAI ChatCompletionMessage or dict into JSON-safe dict."""
    if isinstance(choice_msg, dict):
        return choice_msg

    serialized: Dict[str, Any] = {
        "role": getattr(choice_msg, "role", "assistant"),
        "content": getattr(choice_msg, "content", None),
    }
    tool_calls = getattr(choice_msg, "tool_calls", None)
    if tool_calls:
        serialized["tool_calls"] = [
            {
                "id": tc.id,
                "type": getattr(tc, "type", "function"),
                "function": {
                    "name": tc.function.name,
                    "arguments": tc.function.arguments,
                },
            }
            for tc in tool_calls
        ]
    return serialized


def save_approval(
    approval_id: str,
    data: Dict[str, Any],
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
) -> None:
    """Persists a pending approval record with an expiration timestamp."""
    now = time.time()
    serializable = dict(data)
    if "choice_message" in serializable:
        serializable["choice_message"] = _serialize_choice_message(
            serializable["choice_message"]
        )

    with _get_conn() as conn:
        conn.execute("DELETE FROM pending_approvals WHERE expires_at <= ?", (now,))
        conn.execute(
            """
            INSERT OR REPLACE INTO pending_approvals (approval_id, payload_json, expires_at)
            VALUES (?, ?, ?)
            """,
            (approval_id, json.dumps(serializable), now + ttl_seconds),
        )
        conn.commit()


def get_approval(approval_id: str) -> Optional[Dict[str, Any]]:
    """Retrieves an unexpired approval record without deleting it."""
    now = time.time()
    with _get_conn() as conn:
        cursor = conn.execute(
            "SELECT payload_json, expires_at FROM pending_approvals WHERE approval_id = ?",
            (approval_id,),
        )
        row = cursor.fetchone()
        if row and row[1] <= now:
            conn.execute("DELETE FROM pending_approvals WHERE approval_id = ?", (approval_id,))
            conn.commit()
            return None

    if not row:
        return None
    return json.loads(row[0])


def delete_approval(approval_id: str) -> None:
    """Deletes an approval record by ID."""
    with _get_conn() as conn:
        conn.execute("DELETE FROM pending_approvals WHERE approval_id = ?", (approval_id,))
        conn.commit()


def pop_approval(approval_id: str) -> Optional[Dict[str, Any]]:
    """Atomically retrieves and deletes an unexpired approval record."""
    now = time.time()
    with _get_conn() as conn:
        cursor = conn.execute(
            "SELECT payload_json, expires_at FROM pending_approvals WHERE approval_id = ?",
            (approval_id,),
        )
        row = cursor.fetchone()
        conn.execute("DELETE FROM pending_approvals WHERE approval_id = ?", (approval_id,))
        conn.commit()

    if not row:
        return None

    payload_json, expires_at = row
    if expires_at <= now:
        return None

    return json.loads(payload_json)
