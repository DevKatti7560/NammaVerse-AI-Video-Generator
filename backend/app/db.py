"""SQLite persistence for generation jobs."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Optional

from app.config import DB_PATH

ACTIVE_STATUSES = ("queued", "running")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Create tables if they do not exist and recover stale active jobs after restart."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                prompt TEXT NOT NULL,
                style TEXT NOT NULL,
                duration_seconds INTEGER NOT NULL,
                language TEXT NOT NULL,
                voice_mode TEXT NOT NULL,
                aspect_ratio TEXT NOT NULL,
                subtitles INTEGER NOT NULL,
                video_provider TEXT NOT NULL,
                tts_provider TEXT NOT NULL,
                status TEXT NOT NULL,
                stage TEXT NOT NULL,
                progress INTEGER NOT NULL DEFAULT 0,
                estimated_cost_usd REAL NOT NULL DEFAULT 0.0,
                error_message TEXT,
                setup_hint TEXT,
                output_filename TEXT,
                story_json TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        # If the server restarted mid-job, mark orphaned active jobs as failed honestly.
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            UPDATE jobs
            SET status = 'failed',
                stage = 'Interrupted',
                error_message = 'Server restarted before job completed.',
                updated_at = ?
            WHERE status IN ('queued', 'running')
            """,
            (now,),
        )
        conn.commit()


def create_job(record: dict) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO jobs (
                id, prompt, style, duration_seconds, language, voice_mode,
                aspect_ratio, subtitles, video_provider, tts_provider,
                status, stage, progress, estimated_cost_usd,
                error_message, setup_hint, output_filename, story_json,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["id"],
                record["prompt"],
                record["style"],
                record["duration_seconds"],
                record["language"],
                record["voice_mode"],
                record["aspect_ratio"],
                1 if record["subtitles"] else 0,
                record["video_provider"],
                record["tts_provider"],
                record["status"],
                record["stage"],
                record["progress"],
                record["estimated_cost_usd"],
                record.get("error_message"),
                record.get("setup_hint"),
                record.get("output_filename"),
                record.get("story_json"),
                now,
                now,
            ),
        )
        conn.commit()
    return get_job(record["id"])  # type: ignore[return-value]


def get_job(job_id: str) -> Optional[dict]:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return _row_to_dict(row) if row else None


def list_jobs(limit: int = 10) -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [_row_to_dict(r) for r in rows]


def count_active_jobs() -> int:
    with _connect() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM jobs WHERE status IN ('queued', 'running')"
        ).fetchone()
        return int(row["cnt"]) if row else 0


def update_job(job_id: str, **fields) -> Optional[dict]:
    if not fields:
        return get_job(job_id)
    fields["updated_at"] = datetime.now(timezone.utc).isoformat()
    columns = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [job_id]
    with _connect() as conn:
        conn.execute(f"UPDATE jobs SET {columns} WHERE id = ?", values)
        conn.commit()
    return get_job(job_id)


def _row_to_dict(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["subtitles"] = bool(data["subtitles"])
    output_filename = data.get("output_filename")
    data["video_url"] = f"/api/videos/{output_filename}" if output_filename else None
    return data
