"""Structured audit log backed by SQLite.

Every attribution decision and every appeal is one row. The schema is wide enough
to hold both individual signal scores and appeal reasoning so a reviewer can see a
full decision (and its dispute) from a single query.
"""
import sqlite3
import json
from datetime import datetime, timezone

DB_PATH = "provenance.db"


def _conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with _conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_log (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                event            TEXT NOT NULL,           -- 'classification' | 'appeal'
                content_id       TEXT NOT NULL,
                creator_id       TEXT,
                timestamp        TEXT NOT NULL,
                text             TEXT,
                attribution      TEXT,                    -- likely_ai | uncertain | likely_human
                confidence       REAL,
                llm_score        REAL,
                stylo_score      REAL,
                signals_used     TEXT,                    -- JSON list
                status           TEXT,                    -- classified | under_review
                appeal_reasoning TEXT
            )
            """
        )


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def log_classification(record: dict):
    """record keys: content_id, creator_id, text, attribution, confidence,
    llm_score, stylo_score, signals_used (list)."""
    with _conn() as conn:
        conn.execute(
            """
            INSERT INTO audit_log
              (event, content_id, creator_id, timestamp, text, attribution,
               confidence, llm_score, stylo_score, signals_used, status, appeal_reasoning)
            VALUES ('classification', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'classified', NULL)
            """,
            (
                record["content_id"],
                record.get("creator_id"),
                _now(),
                record.get("text"),
                record.get("attribution"),
                record.get("confidence"),
                record.get("llm_score"),
                record.get("stylo_score"),
                json.dumps(record.get("signals_used", [])),
            ),
        )


def log_appeal(content_id: str, creator_reasoning: str):
    """Find the original classification, copy its scores into a new appeal row,
    flip the original row's status to under_review. Returns the original row or None."""
    with _conn() as conn:
        original = conn.execute(
            "SELECT * FROM audit_log WHERE content_id=? AND event='classification' "
            "ORDER BY id DESC LIMIT 1",
            (content_id,),
        ).fetchone()
        if original is None:
            return None

        conn.execute(
            "UPDATE audit_log SET status='under_review' WHERE content_id=?",
            (content_id,),
        )
        conn.execute(
            """
            INSERT INTO audit_log
              (event, content_id, creator_id, timestamp, text, attribution,
               confidence, llm_score, stylo_score, signals_used, status, appeal_reasoning)
            VALUES ('appeal', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'under_review', ?)
            """,
            (
                content_id,
                original["creator_id"],
                _now(),
                original["text"],
                original["attribution"],
                original["confidence"],
                original["llm_score"],
                original["stylo_score"],
                original["signals_used"],
                creator_reasoning,
            ),
        )
        return dict(original)


def get_status(content_id: str):
    with _conn() as conn:
        row = conn.execute(
            "SELECT status FROM audit_log WHERE content_id=? ORDER BY id DESC LIMIT 1",
            (content_id,),
        ).fetchone()
        return row["status"] if row else None


def recent_entries(limit: int = 20):
    with _conn() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        if d.get("signals_used"):
            try:
                d["signals_used"] = json.loads(d["signals_used"])
            except (json.JSONDecodeError, TypeError):
                pass
        out.append(d)
    return out
