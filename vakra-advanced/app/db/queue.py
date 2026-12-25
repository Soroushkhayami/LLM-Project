import aiosqlite

from pathlib import Path
from uuid import uuid4
from datetime import datetime, timezone, timedelta


DB_PATH = Path(__file__).resolve().parents[2] / "data" / "jobs.db"

LEASE_SECONDS = 600
MAX_ATTEMPTS = 3


def utc_now():
    return datetime.now(timezone.utc)


async def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA journal_mode=WAL")
        await db.execute("PRAGMA busy_timeout=5000")

        await db.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                prompt TEXT NOT NULL,
                status TEXT NOT NULL,
                result TEXT,
                created_at TEXT NOT NULL
            )
        """)

        cursor = await db.execute("PRAGMA table_info(jobs)")
        columns = {row[1] for row in await cursor.fetchall()}

        migrations = {
            "claim_token": "TEXT",
            "lease_expires_at": "TEXT",
            "attempts": "INTEGER NOT NULL DEFAULT 0",
        }

        for name, definition in migrations.items():
            if name not in columns:
                await db.execute(
                    f"ALTER TABLE jobs ADD COLUMN {name} {definition}"
                )

        await db.commit()


async def add_job(prompt: str):
    job_id = str(uuid4())

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA busy_timeout=5000")

        await db.execute("""
            INSERT INTO jobs (id, prompt, status, created_at)
            VALUES (?, ?, 'pending', ?)
        """, (job_id, prompt, utc_now().isoformat()))

        await db.commit()

    return {"id": job_id, "status": "pending"}


async def get_job(job_id: str):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        cursor = await db.execute("""
            SELECT id, prompt, status, result,
                   created_at, attempts
            FROM jobs
            WHERE id = ?
        """, (job_id,))

        row = await cursor.fetchone()
        return dict(row) if row else None


async def claim_job():
    now = utc_now()
    now_text = now.isoformat()
    expires = (now + timedelta(seconds=LEASE_SECONDS)).isoformat()
    token = str(uuid4())

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        await db.execute("PRAGMA busy_timeout=5000")

        # Serialize competing claim transactions.
        await db.execute("BEGIN IMMEDIATE")

        # Mark exhausted, expired jobs as failed.
        await db.execute("""
            UPDATE jobs
            SET status = 'failed',
                result = 'Maximum attempts reached',
                claim_token = NULL,
                lease_expires_at = NULL
            WHERE status = 'processing'
              AND lease_expires_at <= ?
              AND attempts >= ?
        """, (now_text, MAX_ATTEMPTS))

        # Claim one pending or expired job atomically.
        cursor = await db.execute("""
            UPDATE jobs
            SET status = 'processing',
                claim_token = ?,
                lease_expires_at = ?,
                attempts = attempts + 1
            WHERE id = (
                SELECT id
                FROM jobs
                WHERE (
                    status = 'pending'
                    OR (
                        status = 'processing'
                        AND lease_expires_at <= ?
                    )
                )
                AND attempts < ?
                ORDER BY created_at ASC, id ASC
                LIMIT 1
            )
            RETURNING id, prompt, status,
                      claim_token, lease_expires_at, attempts
        """, (token, expires, now_text, MAX_ATTEMPTS))

        row = await cursor.fetchone()
        await db.commit()

        return dict(row) if row else None


async def complete_job(job_id: str, result: str, token: str):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        await db.execute("PRAGMA busy_timeout=5000")

        cursor = await db.execute("""
            UPDATE jobs
            SET status = 'completed',
                result = ?,
                claim_token = NULL,
                lease_expires_at = NULL
            WHERE id = ?
              AND status = 'processing'
              AND claim_token = ?
              AND lease_expires_at > ?
            RETURNING id, status, result
        """, (result, job_id, token, utc_now().isoformat()))

        row = await cursor.fetchone()
        await db.commit()

        return dict(row) if row else None


async def heartbeat_job(job_id: str, token: str):
    now = utc_now()
    expires = (
        now + timedelta(seconds=LEASE_SECONDS)
    ).isoformat()

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        await db.execute("PRAGMA busy_timeout=5000")

        cursor = await db.execute("""
            UPDATE jobs
            SET lease_expires_at = ?
            WHERE id = ?
              AND status = 'processing'
              AND claim_token = ?
              AND lease_expires_at > ?
            RETURNING id, status, lease_expires_at
        """, (
            expires,
            job_id,
            token,
            now.isoformat()
        ))

        row = await cursor.fetchone()
        await db.commit()

        return dict(row) if row else None
